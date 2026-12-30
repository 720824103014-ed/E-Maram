param(
    [Parameter(Mandatory = $true)]
    [string]$BackupDir
)

$ErrorActionPreference = "Stop"
$dbDump = Join-Path $BackupDir "db.dump"
$mediaTar = Join-Path $BackupDir "media.tar.gz"

if (-not (Test-Path $dbDump)) { throw "Missing $dbDump" }

$envMap = @{}
if (Test-Path ".env") {
    Get-Content ".env" | ForEach-Object {
        if ($_ -match "^\s*([^#=\s]+)\s*=\s*(.*)\s*$") {
            $envMap[$matches[1]] = $matches[2]
        }
    }
}
$pgUser = if ($envMap["POSTGRES_USER"]) { $envMap["POSTGRES_USER"] } else { "postgres" }
$pgDb = if ($envMap["POSTGRES_DB"]) { $envMap["POSTGRES_DB"] } else { "emaram" }

Write-Host "Restoring PostGIS database ($pgDb) from $dbDump..."
cmd /c "docker compose exec -T db pg_restore --clean --if-exists --no-owner -U $pgUser -d $pgDb < `"$dbDump`""
if ($LASTEXITCODE -ne 0) { throw "pg_restore failed" }

if (Test-Path $mediaTar) {
    Write-Host "Restoring media volume from $mediaTar..."
    cmd /c "docker compose exec -T backend tar -xzf - -C /app < `"$mediaTar`""
    if ($LASTEXITCODE -ne 0) { throw "media restore failed" }
}

Write-Host "Restore complete from $BackupDir"
