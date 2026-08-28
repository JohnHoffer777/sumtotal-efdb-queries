param(
    [Parameter(Mandatory = $true)]
    [string]$Query,

    [int]$LoginTimeoutSeconds = 15,

    [int]$QueryTimeoutSeconds = 120
)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'

function Import-DotEnv {
    param(
        [string]$Path
    )

    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }

    foreach ($line in Get-Content -LiteralPath $Path) {
        $trimmed = $line.Trim()
        if ([string]::IsNullOrWhiteSpace($trimmed) -or $trimmed.StartsWith('#')) {
            continue
        }

        $separatorIndex = $trimmed.IndexOf('=')
        if ($separatorIndex -lt 1) {
            continue
        }

        $name = $trimmed.Substring(0, $separatorIndex).Trim()
        $value = $trimmed.Substring($separatorIndex + 1).Trim()

        if (($value.StartsWith('"') -and $value.EndsWith('"')) -or ($value.StartsWith("'") -and $value.EndsWith("'"))) {
            $value = $value.Substring(1, $value.Length - 2)
        }

        [Environment]::SetEnvironmentVariable($name, $value, 'Process')
    }
}

function Get-BoolValue {
    param(
        [string]$Value
    )

    return $Value -match '^(1|true|yes)$'
}

Import-DotEnv -Path (Join-Path -Path $PSScriptRoot -ChildPath '.env')

if ([string]::IsNullOrWhiteSpace($env:SQL_SERVER)) {
    throw 'SQL_SERVER is missing from .env.'
}

if ([string]::IsNullOrWhiteSpace($env:SQL_DATABASE)) {
    throw 'SQL_DATABASE is missing from .env.'
}

if ([string]::IsNullOrWhiteSpace($env:SQL_USERNAME)) {
    throw 'SQL_USERNAME is missing from .env.'
}

Add-Type -AssemblyName System.Data

$builder = New-Object System.Data.SqlClient.SqlConnectionStringBuilder
$builder['Data Source'] = $env:SQL_SERVER
$builder['Initial Catalog'] = $env:SQL_DATABASE
$builder['User ID'] = $env:SQL_USERNAME
$builder['Password'] = $env:SQL_PASSWORD
$builder['Connect Timeout'] = $LoginTimeoutSeconds
$builder['Encrypt'] = Get-BoolValue -Value $env:SQL_ENCRYPT
$builder['TrustServerCertificate'] = Get-BoolValue -Value $env:SQL_TRUST_SERVER_CERTIFICATE

$connection = New-Object System.Data.SqlClient.SqlConnection($builder.ConnectionString)

try {
    $connection.Open()

    $command = $connection.CreateCommand()
    $command.CommandText = $Query
    if ($QueryTimeoutSeconds -gt 0) {
        $command.CommandTimeout = $QueryTimeoutSeconds
    }

    $adapter = New-Object System.Data.SqlClient.SqlDataAdapter($command)
    $dataSet = New-Object System.Data.DataSet
    [void]$adapter.Fill($dataSet)

    if ($dataSet.Tables.Count -eq 0) {
        [pscustomobject]@{
            columns = @()
            rows = @()
            rowCount = 0
        } | ConvertTo-Json -Depth 5 -Compress
        return
    }

    $table = $dataSet.Tables[0]
    $columns = @()
    foreach ($column in $table.Columns) {
        $columns += [string]$column.ColumnName
    }

    $rows = @()
    foreach ($row in $table.Rows) {
        $item = [ordered]@{}
        foreach ($column in $table.Columns) {
            $value = $row[$column.ColumnName]
            if ($value -is [DBNull]) {
                $item[$column.ColumnName] = $null
            }
            elseif ($value -is [DateTime]) {
                $item[$column.ColumnName] = $value.ToString('o')
            }
            else {
                $item[$column.ColumnName] = [string]$value
            }
        }
        $rows += [pscustomobject]$item
    }

    [pscustomobject]@{
        columns = $columns
        rows = $rows
        rowCount = $rows.Count
    } | ConvertTo-Json -Depth 6 -Compress
}
catch {
    [Console]::Error.WriteLine($_.Exception.Message)
    exit 1
}
finally {
    if ($connection.State -ne [System.Data.ConnectionState]::Closed) {
        $connection.Close()
    }
    $connection.Dispose()
}
