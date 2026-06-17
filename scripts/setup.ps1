<#
  phone-suite setup — gets a freshly-cloned copy ready to run.

  Dead simple: double-click scripts\setup.bat, or run:
      powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

  Safe to run repeatedly. It:
    - installs Python 3.13 and Node.js LTS via winget if they're missing
    - installs uv (Python runner) and pnpm (web runner) if missing
    - puts everything on your PATH for current and future terminals
    - installs all Python + web dependencies
    - creates .env from .env.example
    - checks for the SQL Server ODBC driver (only needed for MSSQL)
#>

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot   # project root (parent of scripts\)
Set-Location $repo

function Ok($m)   { Write-Host "  [ok]   $m" -ForegroundColor Green }
function Info($m) { Write-Host "  [..]   $m" -ForegroundColor Cyan }
function Warn($m) { Write-Host "  [warn] $m" -ForegroundColor Yellow }
function Fail($m) { Write-Host "  [FAIL] $m" -ForegroundColor Red; exit 1 }
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor White }

function Have($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Update-SessionPath {
    # Re-read PATH from the registry so newly-installed tools are found now.
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user"
}

function Add-UserPath($dir) {
    if (-not $dir -or -not (Test-Path $dir)) { return }
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($u -notlike "*$dir*") {
        [Environment]::SetEnvironmentVariable("Path", "$dir;$u", "User")
        Ok "added to PATH: $dir"
    }
    $env:Path = "$dir;$env:Path"
}

function Winget-Install($id, $label) {
    if (-not (Have winget)) {
        Fail "$label is missing and winget isn't available. Install $label manually, then re-run this script."
    }
    Info "installing $label via winget (this can take a minute)..."
    winget install -e --id $id --silent --accept-package-agreements --accept-source-agreements
    Update-SessionPath
}

Write-Host "phone-suite setup" -ForegroundColor Magenta
Write-Host "project: $repo"

# --- Python ---------------------------------------------------------------
Step "Python 3.11+"
if (-not (Have python)) {
    Winget-Install "Python.Python.3.13" "Python"
    if (-not (Have python)) {
        Fail "Python installed but not on PATH yet. Close this window, open a new one, and re-run."
    }
}
Ok "found $((python --version) 2>&1)"

# --- uv -------------------------------------------------------------------
Step "uv (Python runner)"
if (-not (Have uv)) {
    Info "installing uv via pip..."
    python -m pip install --user --quiet uv
    $scripts = (python -c "import site,os;print(os.path.join(site.getuserbase(),'Scripts'))").Trim()
    Add-UserPath $scripts
}
if (Have uv) { Ok "found uv $((uv --version))" } else { Fail "uv install failed." }

# --- Node -----------------------------------------------------------------
Step "Node.js 20+"
if (-not (Have node)) {
    Winget-Install "OpenJS.NodeJS.LTS" "Node.js"
    if (-not (Have node)) {
        Fail "Node installed but not on PATH yet. Close this window, open a new one, and re-run."
    }
}
Ok "found node $((node --version))"

# --- pnpm -----------------------------------------------------------------
Step "pnpm (web runner)"
if (-not (Have pnpm)) {
    Info "installing pnpm via npm..."
    npm install -g pnpm | Out-Null
    $npmDir = (npm config get prefix).Trim()
    Add-UserPath $npmDir
}
if (Have pnpm) { Ok "found pnpm $((pnpm --version))" } else { Fail "pnpm install failed." }

# --- dependencies ---------------------------------------------------------
Step "Python dependencies (uv sync)"
uv sync
if ($LASTEXITCODE -ne 0) { Fail "uv sync failed (see output above)." }
Ok "Python deps installed"

Step "Web dependencies (pnpm install)"
pnpm --dir web install
if ($LASTEXITCODE -ne 0) { Fail "pnpm install failed (see output above)." }
Ok "web deps installed"

# --- .env -----------------------------------------------------------------
Step "Configuration (.env)"
if (Test-Path ".env") {
    Ok ".env already exists (left unchanged)"
} else {
    Copy-Item ".env.example" ".env"
    Ok "created .env from .env.example (set keys here or in the Settings page)"
}

# --- SQL Server ODBC driver (optional) ------------------------------------
Step "SQL Server ODBC driver (optional)"
$drivers = @()
try {
    $drivers = Get-ItemProperty "HKLM:\SOFTWARE\ODBC\ODBCINST.INI\ODBC Drivers" -ErrorAction Stop |
        Get-Member -MemberType NoteProperty | Select-Object -ExpandProperty Name
} catch { }
if ($drivers -match "ODBC Driver 1[78] for SQL Server") {
    Ok "found: $(($drivers | Where-Object { $_ -match 'SQL Server' }) -join ', ')"
} else {
    Warn "No SQL Server ODBC driver found (only needed for Microsoft SQL Server)."
    Warn "Get 'ODBC Driver 18 for SQL Server': https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server"
    Warn "(SQLite and PostgreSQL work without it.)"
}

Write-Host "`n  Setup complete." -ForegroundColor Green
Write-Host @"

Start the app:
  - Easiest: double-click  scripts\start.bat   (opens backend + frontend)
  - Or, in two terminals:
      uv run uvicorn api.main:app --reload      # backend  -> http://localhost:8000
      pnpm --dir web dev                        # frontend -> http://localhost:5173

Then open http://localhost:5173 . Validation works immediately; add Twilio/Claude
keys in the Settings tab to enable lookups and calling.

CLI help:  uv run pn guide
"@ -ForegroundColor White
