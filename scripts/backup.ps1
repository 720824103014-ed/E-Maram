param(
    [string]$OutRoot = "backups"
)

$ErrorActionPreference = "Stop"
$stamp = Get-Date -Format "yyyyMMdd-HHmmss"
$targetDir = Join-Path $OutRoot $stamp
New-Item -ItemType Directory -Force -Path $targetDir | Out-Null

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

$dbDump = Join-Path $targetDir "db.dump"
$mediaTar = Join-Path $targetDir "media.tar.gz"

Write-Host "Backing up PostGIS database ($pgDb) to $dbDump..."
cmd /c "docker compose exec -T db pg_dump -U $pgUser -d $pgDb -Fc > `"$dbDump`""
if ($LASTEXITCODE -ne 0) { throw "pg_dump failed" }

Write-Host "Backing up private media volume to $mediaTar..."
cmd /c "docker compose exec -T backend tar -czf - -C /app media > `"$mediaTar`""
if ($LASTEXITCODE -ne 0) { throw "media backup failed" }

Write-Host "Backup complete: $targetDir"
