<#
.SYNOPSIS
    One-time local PostgreSQL setup for ArthaLens.
.DESCRIPTION
    1. Finds psql.exe on your Windows machine.
    2. Generates a strong random password for a dedicated least-privilege database user (`arthalens_app`).
    3. Connects as `postgres` (prompts securely for your postgres superuser password).
    4. Creates/updates the `arthalens_app` role, `arthalens` database, and `arthalens_test` database.
    5. Writes `backend/.env` in clean UTF-8 (no BOM) and verifies the `arthalens_app` login.
#>

$ErrorActionPreference = "Stop"

# Locate psql.exe
$psqlCmd = Get-Command psql -ErrorAction SilentlyContinue
if ($psqlCmd) {
    $psqlPath = $psqlCmd.Source
} else {
    $candidates = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\psql.exe", "D:\PostgreSQL\*\bin\psql.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending
    if (-not $candidates) {
        Write-Error "Could not find psql.exe. Please verify PostgreSQL is installed."
    }
    $psqlPath = $candidates[0].FullName
}

Write-Host "Using PostgreSQL client: $psqlPath" -ForegroundColor Cyan

# Generate a cryptographically random 24-character alphanumeric password for arthalens_app
$chars = "abcdefghijkmnopqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789"
$bytes = New-Object byte[] 24
[System.Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($bytes)
$appPassword = -join ($bytes | ForEach-Object { $chars[$_ % $chars.Length] })

# Single-quoted template prevents PowerShell from expanding PostgreSQL $$ delimiters
$roleSqlTemplate = @'
DO $setup$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = 'arthalens_app') THEN
        CREATE ROLE arthalens_app LOGIN PASSWORD '__APP_PASSWORD__';
    ELSE
        ALTER ROLE arthalens_app WITH LOGIN PASSWORD '__APP_PASSWORD__';
    END IF;
END
$setup$;
'@
$roleSql = $roleSqlTemplate.Replace('__APP_PASSWORD__', $appPassword)

Write-Host ""
Write-Host "You will now be asked for your 'postgres' superuser password (the one you chose during installation)." -ForegroundColor Yellow
Write-Host "Nothing is sent over the network or logged." -ForegroundColor Gray
Write-Host ""

$securePw = Read-Host -AsSecureString "Enter PostgreSQL 'postgres' password"
$bstr = [System.Runtime.InteropServices.Marshal]::SecureStringToBSTR($securePw)
try {
    $env:PGPASSWORD = [System.Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)

    # 1. Create or update role
    $roleSql | & $psqlPath -h localhost -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create or update role 'arthalens_app'. Check that your 'postgres' password is correct."
    }
    Write-Host "Configured role: arthalens_app" -ForegroundColor Green

    # 2. Create main and test databases if missing
    $existingDbs = & $psqlPath -h localhost -p 5432 -U postgres -d postgres -tAc "SELECT datname FROM pg_database WHERE datname IN ('arthalens', 'arthalens_test');"
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to query existing databases."
    }

    if ($existingDbs -notcontains "arthalens") {
        & $psqlPath -h localhost -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE arthalens OWNER arthalens_app;" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to create database 'arthalens'." }
        Write-Host "Created database: arthalens" -ForegroundColor Green
    } else {
        & $psqlPath -h localhost -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 -c "ALTER DATABASE arthalens OWNER TO arthalens_app;" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to set owner on 'arthalens'." }
        Write-Host "Database 'arthalens' already exists (owner verified)." -ForegroundColor Green
    }

    if ($existingDbs -notcontains "arthalens_test") {
        & $psqlPath -h localhost -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 -c "CREATE DATABASE arthalens_test OWNER arthalens_app;" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to create database 'arthalens_test'." }
        Write-Host "Created database: arthalens_test" -ForegroundColor Green
    } else {
        & $psqlPath -h localhost -p 5432 -U postgres -d postgres -v ON_ERROR_STOP=1 -c "ALTER DATABASE arthalens_test OWNER TO arthalens_app;" | Out-Null
        if ($LASTEXITCODE -ne 0) { throw "Failed to set owner on 'arthalens_test'." }
        Write-Host "Database 'arthalens_test' already exists (owner verified)." -ForegroundColor Green
    }
}
finally {
    [System.Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

# 3. Verify login as arthalens_app before writing .env
$env:PGPASSWORD = $appPassword
try {
    $verifiedDb = & $psqlPath -h localhost -p 5432 -U arthalens_app -d arthalens -tAc "SELECT current_database();"
    if ($LASTEXITCODE -ne 0 -or $verifiedDb.Trim() -ne "arthalens") {
        throw "Verification login as 'arthalens_app' failed."
    }
    Write-Host "Verified login as 'arthalens_app' to database '$($verifiedDb.Trim())'." -ForegroundColor Green
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}

# 4. Write backend/.env in clean UTF-8 (no BOM)
$repoRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $repoRoot "backend\.env"
$envContent = @"
ENVIRONMENT=development

DB_HOST=localhost
DB_PORT=5432
DB_NAME=arthalens
DB_TEST_NAME=arthalens_test
DB_USER=arthalens_app
DB_PASSWORD=$appPassword

CORS_ORIGINS=http://localhost:3000
"@

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($envPath, $envContent, $utf8NoBom)

Write-Host ""
Write-Host "Success! Local configuration written to backend/.env (ignored by Git)." -ForegroundColor Green
