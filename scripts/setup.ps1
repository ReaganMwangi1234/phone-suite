<#
  phone-suite setup — installs everything needed to run the app.

  Safe to run repeatedly: it checks for each dependency and only installs
  what's missing. Run from anywhere:

      powershell -ExecutionPolicy Bypass -File scripts\setup.ps1

  What it does:
    - verifies Python 3.11+ and Node 20+ are installed (links if not)
    - installs uv (Python runner) and pnpm (web runner) if missing
    - adds their folders to your user PATH so new terminals find them
    - installs Python + web dependencies
    - creates .env from .env.example
    - checks for the SQL Server ODBC driver (needed only for MSSQL)
#>

$ErrorActionPreference = "Stop"
$repo = Split-Path -Parent $PSScriptRoot   # project root (parent of scripts\)
Set-Location $repo

function Ok($m)   { Write-Host "  [ok]   $m"   -ForegroundColor Green }
function Info($m) { Write-Host "  [..]   $m"   -ForegroundColor Cyan }
function Warn($m) { Write-Host "  [warn] $m"   -ForegroundColor Yellow }
function Step($m) { Write-Host "`n=== $m ===" -ForegroundColor White }

function Have($name) { return [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Add-UserPath($dir) {
    if (-not $dir -or -not (Test-Path $dir)) { return }
    $u = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($u -notlike "*$dir*") {
        [Environment]::SetEnvironmentVariable("Path", "$dir;$u", "User")
        Ok "added to PATH: $dir"
    }
    $env:Path = "$dir;$env:Path"   # also for this session
}

Write-Host "phone-suite setup" -ForegroundColor Magenta
Write-Host "project: $repo"

# --- Python ---------------------------------------------------------------
Step "Python"
if (Have python) {
    $pv = (python --version) 2>&1
    Ok "found $pv"
} else {
    Warn "Python not found. Install Python 3.11+ from https://www.python.org/downloads/ (check 'Add to PATH'), then re-run."
    exit 1
}

# --- uv -------------------------------------------------------------------
Step "uv (Python toolchain)"
if (Have uv) {
    Ok "found uv $((uv --version))"
} else {
    Info "installing uv via pip..."
    python -m pip install --user --quiet uv
    $scripts = (python -c "import site,os;print(os.path.join(site.getuserbase(),'Scripts'))").Trim()
    Add-UserPath $scripts
    if (Have uv) { Ok "installed uv" } else { Warn "uv installed but not on PATH yet — open a new terminal." }
}

# --- Node -----------------------------------------------------------------
Step "Node.js"
if (Have node) {
    Ok "found node $((node --version))"
} else {
    Warn "Node.js not found. Install Node 20+ from https://nodejs.org/ , then re-run."
    exit 1
}

# --- pnpm -----------------------------------------------------------------
Step "pnpm (web runner)"
if (Have pnpm) {
    Ok "found pnpm $((pnpm --version))"
} else {
    Info "installing pnpm via npm..."
    npm install -g pnpm | Out-Null
    $npmDir = (npm config get prefix).Trim()
    Add-UserPath $npmDir
    if (Have pnpm) { Ok "installed pnpm" } else { Warn "pnpm installed but not on PATH yet — open a new terminal." }
}

# --- dependencies ---------------------------------------------------------
Step "Python dependencies (uv sync)"
uv sync
Ok "Python deps installed"

Step "Web dependencies (pnpm install)"
pnpm --dir web install
Ok "web deps installed"

# --- .env -----------------------------------------------------------------
Step "Configuration (.env)"
if (Test-Path ".env") {
    Ok ".env already exists (left unchanged)"
} else {
    Copy-Item ".env.example" ".env"
    Ok "created .env from .env.example — fill in your keys (or use the Settings page)"
}

# --- SQL Server ODBC driver (optional, only for MSSQL) --------------------
Step "SQL Server ODBC driver (optional)"
$drivers = @()
try {
    $drivers = Get-ItemProperty "HKLM:\SOFTWARE\ODBC\ODBCINST.INI\ODBC Drivers" -ErrorAction Stop |
        Get-Member -MemberType NoteProperty | Select-Object -ExpandProperty Name
} catch { }
if ($drivers -match "ODBC Driver 1[78] for SQL Server") {
    Ok "found: $($drivers | Where-Object { $_ -match 'SQL Server' })"
} else {
    Warn "No SQL Server ODBC driver found. Needed ONLY if you use Microsoft SQL Server."
    Warn "Install 'ODBC Driver 18 for SQL Server': https://learn.microsoft.com/sql/connect/odbc/download-odbc-driver-for-sql-server"
    Warn "(SQLite and PostgreSQL work without it.)"
}

Write-Host "`nSetup complete." -ForegroundColor Green
Write-Host @"

Next steps (open a NEW terminal so PATH changes apply):
  1. Backend:   uv run uvicorn api.main:app --reload
  2. Frontend:  pnpm --dir web dev
  3. Open:      http://localhost:5173

CLI help:       uv run pn --help
"@ -ForegroundColor White
