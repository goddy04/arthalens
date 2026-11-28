<#
.SYNOPSIS
    Creates a timestamped local backup of the ArthaLens PostgreSQL database.
#>

$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$envPath = Join-Path $repoRoot "backend\.env"
if (-not (Test-Path $envPath)) {
    Write-Error "backend/.env not found. Run scripts/setup_db.ps1 first."
}

$envMap = @{}
Get-Content $envPath | ForEach-Object {
    if ($_ -match "^\s*([^#][^=]+)=(.*)$") {
        $envMap[$matches[1].Trim()] = $matches[2].Trim()
    }
}

$pgDump = Get-ChildItem "C:\Program Files\PostgreSQL\*\bin\pg_dump.exe", "D:\PostgreSQL\*\bin\pg_dump.exe" -ErrorAction SilentlyContinue | Sort-Object FullName -Descending | Select-Object -First 1
if (-not $pgDump) {
    Write-Error "Could not find pg_dump.exe."
}

$backupDir = Join-Path $repoRoot "backups"
New-Item -ItemType Directory -Force -Path $backupDir | Out-Null
$timestamp = Get-Date -Format "yyyyMMdd_HHmmss"
$outFile = Join-Path $backupDir "arthalens_$timestamp.dump"

$env:PGPASSWORD = $envMap["DB_PASSWORD"]
try {
    & $pgDump.FullName -h $envMap["DB_HOST"] -p $envMap["DB_PORT"] -U $envMap["DB_USER"] -F c -f $outFile $envMap["DB_NAME"]
    Write-Host "Backup saved to: $outFile" -ForegroundColor Green
}
finally {
    Remove-Item Env:\PGPASSWORD -ErrorAction SilentlyContinue
}
