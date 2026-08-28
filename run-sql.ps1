param(
    [string]$Server,

    [string]$Database,

    [string]$Username,

    [string]$Password,

    [string]$Query,

    [string]$InputFile,

    [string]$OutputFile,

    [switch]$AsCsv,

    [switch]$TrustServerCertificate,

    [switch]$Encrypt,

    [int]$LoginTimeoutSeconds = 15,

    [int]$QueryTimeoutSeconds = 0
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

Import-DotEnv -Path (Join-Path -Path $PSScriptRoot -ChildPath '.env')

$Server = if (-not [string]::IsNullOrWhiteSpace($Server)) { $Server } else { $env:SQL_SERVER }
$Database = if (-not [string]::IsNullOrWhiteSpace($Database)) { $Database } else { $env:SQL_DATABASE }
$Username = if (-not [string]::IsNullOrWhiteSpace($Username)) { $Username } else { $env:SQL_USERNAME }
$Password = if (-not [string]::IsNullOrWhiteSpace($Password)) { $Password } else { $env:SQL_PASSWORD }

if (-not $TrustServerCertificate.IsPresent -and $env:SQL_TRUST_SERVER_CERTIFICATE -match '^(1|true|yes)$') {
    $TrustServerCertificate = $true
}

if (-not $Encrypt.IsPresent -and $env:SQL_ENCRYPT -match '^(1|true|yes)$') {
    $Encrypt = $true
}

if ([string]::IsNullOrWhiteSpace($Server)) {
    throw 'Server was not provided. Set -Server or SQL_SERVER in .env.'
}

if ([string]::IsNullOrWhiteSpace($Database)) {
    throw 'Database was not provided. Set -Database or SQL_DATABASE in .env.'
}

if ([string]::IsNullOrWhiteSpace($Username)) {
    throw 'Username was not provided. Set -Username or SQL_USERNAME in .env.'
}

if ([string]::IsNullOrWhiteSpace($Query) -and [string]::IsNullOrWhiteSpace($InputFile)) {
    throw 'Provide either -Query or -InputFile.'
}

if (-not [string]::IsNullOrWhiteSpace($Query) -and -not [string]::IsNullOrWhiteSpace($InputFile)) {
    throw 'Use only one of -Query or -InputFile.'
}

if (-not [string]::IsNullOrWhiteSpace($InputFile) -and -not (Test-Path -LiteralPath $InputFile)) {
    throw "Input file not found: $InputFile"
}

$bstr = [IntPtr]::Zero

try {
    if ([string]::IsNullOrWhiteSpace($Password)) {
        $securePassword = Read-Host -Prompt "SQL password for $Username" -AsSecureString
        $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePassword)
        $plainPassword = [Runtime.InteropServices.Marshal]::PtrToStringBSTR($bstr)
    }
    else {
        $plainPassword = $Password
    }

    if (-not [string]::IsNullOrWhiteSpace($InputFile)) {
        $Query = Get-Content -LiteralPath $InputFile -Raw
    }

    Add-Type -AssemblyName System.Data

    $builder = New-Object System.Data.SqlClient.SqlConnectionStringBuilder
    $builder['Data Source'] = $Server
    $builder['Initial Catalog'] = $Database
    $builder['User ID'] = $Username
    $builder['Password'] = $plainPassword
    $builder['Connect Timeout'] = $LoginTimeoutSeconds
    $builder['Encrypt'] = $Encrypt.IsPresent
    $builder['TrustServerCertificate'] = $TrustServerCertificate.IsPresent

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
            return
        }

        $table = $dataSet.Tables[0]

        if (-not [string]::IsNullOrWhiteSpace($OutputFile)) {
            if ($AsCsv) {
                $table | Export-Csv -LiteralPath $OutputFile -NoTypeInformation
            }
            else {
                $table | Format-Table -AutoSize | Out-String -Width 4096 | Set-Content -LiteralPath $OutputFile
            }
        }
        elseif ($AsCsv) {
            $table | ConvertTo-Csv -NoTypeInformation
        }
        else {
            $table | Format-Table -AutoSize
        }
    }
    finally {
        if ($connection.State -ne [System.Data.ConnectionState]::Closed) {
            $connection.Close()
        }
        $connection.Dispose()
    }
}
finally {
    if ($bstr -ne [IntPtr]::Zero) {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}
