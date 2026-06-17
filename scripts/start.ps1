<#
  Start phone-suite: launches the backend and frontend in two new windows.
  Run after scripts\setup.ps1. Usage:
      powershell -ExecutionPolicy Bypass -File scripts\start.ps1
#>

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot
Set-Location $repo

function Have($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

if (-not (Have uv) -or -not (Have pnpm)) {
    Write-Host "uv or pnpm not found. Run scripts\setup.ps1 first (and open a new terminal)." -ForegroundColor Yellow
    exit 1
}

Write-Host "Starting backend (http://localhost:8000) and frontend (http://localhost:5173)..." -ForegroundColor Green

Start-Process powershell -ArgumentList @(
    "-NoExit", "-Command",
    "Set-Location '$repo'; uv run uvicorn api.main:app --reload"
)
Start-Process powershell -ArgumentList @(
    "-NoExit", "-Command",
    "Set-Location '$repo'; pnpm --dir web dev"
)

Start-Sleep -Seconds 3
Start-Process "http://localhost:5173"
Write-Host "Two windows opened. Close them to stop the app." -ForegroundColor White
