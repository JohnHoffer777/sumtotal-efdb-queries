param(
    [Parameter(Mandatory = $true)]
    [string]$InputFile,

    [Parameter(Mandatory = $true)]
    [string]$OutputFile,

    [int]$LoginTimeoutSeconds = 15,
    [int]$QueryTimeoutSeconds = 600
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Import-DotEnv {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path)) { return }
    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed) -or $trimmed.StartsWith('#')) { continue }
        $separatorIndex = $trimmed.IndexOf('=')
        if ($separatorIndex -lt 1) { continue }
        $name = $trimmed.Substring(0, $separatorIndex).Trim()
        $value = $trimmed.Substring($separatorIndex + 1).Trim()
        if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
            $value = $value.Substring(1, $value.Length - 2)
        }
        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
}

function Get-BoolValue { param([string]$Value) return $Value -match '^(1|true|yes)$' }

Import-DotEnv -Path (Join-Path $PSScriptRoot '.env')

foreach ($required in 'SQL_SERVER', 'SQL_DATABASE', 'SQL_USERNAME', 'SQL_PASSWORD') {
    if ([string]::IsNullOrWhiteSpace([Environment]::GetEnvironmentVariable($required, 'Process'))) {
        throw "$required is missing from .env."
    }
}

$query = Get-Content -LiteralPath $InputFile -Raw
Add-Type -AssemblyName System.Data

$builder = New-Object System.Data.SqlClient.SqlConnectionStringBuilder
$builder['Data Source'] = $env:SQL_SERVER
$builder['Initial Catalog'] = $env:SQL_DATABASE
$builder['User ID'] = $env:SQL_USERNAME
$builder['Password'] = $env:SQL_PASSWORD
$builder['Connect Timeout'] = $LoginTimeoutSeconds
$builder['Encrypt'] = Get-BoolValue $env:SQL_ENCRYPT
$builder['TrustServerCertificate'] = Get-BoolValue $env:SQL_TRUST_SERVER_CERTIFICATE

$connection = New-Object System.Data.SqlClient.SqlConnection($builder.ConnectionString)
try {
    $connection.Open()
    $command = $connection.CreateCommand()
    $command.CommandText = $query
    $command.CommandTimeout = $QueryTimeoutSeconds
    $adapter = New-Object System.Data.SqlClient.SqlDataAdapter($command)
    $dataSet = New-Object System.Data.DataSet
    [void]$adapter.Fill($dataSet)

    $resultSets = @()
    for ($tableIndex = 0; $tableIndex -lt $dataSet.Tables.Count; $tableIndex++) {
        $table = $dataSet.Tables[$tableIndex]
        $rows = @()
        foreach ($row in $table.Rows) {
            $item = [ordered]@{}
            foreach ($column in $table.Columns) {
                $value = $row[$column.ColumnName]
                if ($value -is [DBNull]) { $item[$column.ColumnName] = $null }
                elseif ($value -is [DateTime]) { $item[$column.ColumnName] = $value.ToString('o') }
                elseif ($value -is [byte[]]) { $item[$column.ColumnName] = [Convert]::ToBase64String($value) }
                else { $item[$column.ColumnName] = $value }
            }
            $rows += [pscustomobject]$item
        }
        $resultSets += [pscustomobject]@{
            index = $tableIndex
            name = $table.TableName
            rowCount = $table.Rows.Count
            columns = @($table.Columns | ForEach-Object { $_.ColumnName })
            rows = $rows
        }
    }

    $payload = [pscustomobject]@{
        generatedAt = [DateTime]::UtcNow.ToString('o')
        resultSetCount = $resultSets.Count
        resultSets = $resultSets
    }
    $parent = Split-Path -Parent $OutputFile
    if ($parent -and -not (Test-Path -LiteralPath $parent)) {
        [void](New-Item -ItemType Directory -Path $parent)
    }
    $payload | ConvertTo-Json -Depth 10 | Set-Content -LiteralPath $OutputFile -Encoding utf8
}
finally {
    if ($connection.State -ne [System.Data.ConnectionState]::Closed) { $connection.Close() }
    $connection.Dispose()
}
