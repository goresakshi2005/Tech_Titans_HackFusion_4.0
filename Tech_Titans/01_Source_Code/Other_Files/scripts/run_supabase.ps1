# The API on the database that DATABASE_URL in .env names (Supabase): shared, needs the internet.
#   powershell -ExecutionPolicy Bypass -File scripts\run_supabase.ps1
param([switch]$N8n)
& (Join-Path $PSScriptRoot "_run_api.ps1") -Database env -N8n:$N8n
