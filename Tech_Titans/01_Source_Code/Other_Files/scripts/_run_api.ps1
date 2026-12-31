# Starts the API on port 8010 against the chosen database. Used by run_local.ps1 and run_supabase.ps1.
# No address or password is written here: "local" is the Docker database of docker-compose.yml,
# "env" is whatever DATABASE_URL the .env file holds.
param(
    [Parameter(Mandatory = $true)][ValidateSet("local", "env")][string]$Database,
    [switch]$N8n  # send notifications to n8n as .env says; without it they are only recorded
)
$ErrorActionPreference = "Stop"
$port = 8010
$api = Join-Path (Split-Path $PSScriptRoot -Parent) "apps\api"
$python = Join-Path $api ".venv\Scripts\python.exe"
if (-not (Test-Path $python)) { Write-Host "No Python environment at $python. See 'Run without Docker' in README.md."; exit 1 }

if ($Database -eq "local") {
    $running = docker ps --filter "name=hackfusion-db-1" --filter "status=running" --format "{{.Names}}" 2>$null
    if (-not $running) {
        Write-Host "The local database is not running. Start Docker Desktop, then: docker compose up -d db"
        exit 1
    }
    $env:DATABASE_URL = "postgresql+psycopg://nivaran:nivaran@localhost:5432/nivaran"
} else {
    Remove-Item Env:DATABASE_URL -ErrorAction SilentlyContinue
}
$env:PUBLIC_API_BASE_URL = "http://127.0.0.1:$port"
if (-not $N8n) { $env:WEBHOOK_MODE = "mock"; $env:N8N_NOTIFY_WEBHOOK_URL = "" }

# Stop an API that is already on the port, and nothing else.
$listener = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    $old = Get-Process -Id $listener.OwningProcess -ErrorAction SilentlyContinue
    if ($old -and $old.ProcessName -like "python*") {
        Write-Host "Stopping the API that is running on port $port."
        Stop-Process -Id $old.Id -Force
        Start-Sleep -Seconds 2
    } elseif ($old) {
        Write-Host "Port $port is in use by '$($old.ProcessName)', which is not this API. Close it and try again."
        exit 1
    }
}

Set-Location $api
$where = & $python -c "from sqlalchemy.engine import make_url; from app.config import settings; u = make_url(settings.DATABASE_URL); print(f'{u.host}:{u.port}/{u.database}')"
Write-Host ""
Write-Host "Database: $where"
Write-Host "API:      http://127.0.0.1:$port  (ready in about 30 seconds; Ctrl+C stops it)"
Write-Host ""
& $python -m uvicorn app.main:app --port $port --log-level warning
