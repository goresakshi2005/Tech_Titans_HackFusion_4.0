# The API on the local Docker database: fast, works offline. Its data is separate from Supabase.
#   powershell -ExecutionPolicy Bypass -File scripts\run_local.ps1
param([switch]$N8n)
& (Join-Path $PSScriptRoot "_run_api.ps1") -Database local -N8n:$N8n
