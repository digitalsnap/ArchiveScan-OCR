<#
.SYNOPSIS
    Build ArchiveScan OCR: tests, PyInstaller folder, bundle self-test, Inno Setup installer.

.DESCRIPTION
    Run from anywhere:
        powershell -ExecutionPolicy Bypass -File build\build.ps1

    Output:
        dist\ArchiveScanOCR\ArchiveScanOCR.exe              (portable program folder)
        dist\installer\ArchiveScanOCR-Setup-<version>.exe   (installer)

    Needs: .venv with the dev extras (pip install -e .[dev]), vendor\tesseract filled by
    tools\populate_vendor.ps1, and Inno Setup 6 (winget install --id JRSoftware.InnoSetup -e).

.PARAMETER SkipTests
    Do not run ruff and pytest first.

.PARAMETER SkipInstaller
    Stop after the PyInstaller folder and its self-test.
#>
param(
    [switch]$SkipTests,
    [switch]$SkipInstaller
)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$py = Join-Path $root ".venv\Scripts\python.exe"

function Step([string]$text) { Write-Host "`n=== $text ===" -ForegroundColor Cyan }
function Check([string]$what) { if ($LASTEXITCODE -ne 0) { throw "$what failed (exit code $LASTEXITCODE)" } }

if (-not (Test-Path $py)) {
    throw "No virtual environment. Run: py -3.12 -m venv .venv; .venv\Scripts\python -m pip install -e .[dev]"
}

Step "Checking bundled Tesseract"
$vendor = Join-Path $root "vendor\tesseract"
if (-not (Test-Path (Join-Path $vendor "tesseract.exe"))) {
    throw "vendor\tesseract is empty. Run: powershell -ExecutionPolicy Bypass -File tools\populate_vendor.ps1"
}
foreach ($lang in "eng", "fil", "ceb", "osd") {
    if (-not (Test-Path (Join-Path $vendor "tessdata\$lang.traineddata"))) {
        throw "vendor\tesseract\tessdata\$lang.traineddata is missing. Run tools\populate_vendor.ps1"
    }
}
& (Join-Path $vendor "tesseract.exe") --version | Select-Object -First 1

Step "Checking the optional AI correction pack"
$aiPack = Join-Path $root "vendor\ai"
$hasAi = (Test-Path (Join-Path $aiPack "runtime\llama.dll")) -and
    [bool](Get-ChildItem (Join-Path $aiPack "model") -Filter "*.gguf" -ErrorAction SilentlyContinue)
if ($hasAi) {
    & $py -c "import importlib.util, sys; sys.exit(importlib.util.find_spec('llama_cpp') is None)"
    if ($LASTEXITCODE -ne 0) {
        throw "vendor\ai is filled but llama-cpp-python is not installed. Run: .venv\Scripts\python -m pip install -e .[ai] --extra-index-url https://abetlen.github.io/llama-cpp-python/whl/cpu"
    }
    Write-Host "vendor\ai is filled: the installer gets the AI correction component"
}
else { Write-Host "vendor\ai is empty: building without AI correction (tools\populate_ai.ps1 fills it)" }

Step "Preparing resources"
& $py tools\i18n.py release; Check "Compiling translations"
if (-not (Test-Path "resources\icons\archivescan.ico")) { & $py tools\make_icon.py; Check "Icon" }
if (-not (Test-Path "resources\lgu_template.docx")) { & $py tools\make_template.py; Check "Template" }
$version = (& $py -c "import app; print(app.__version__)").Trim(); Check "Reading version"
Write-Host "Version $version"

if (-not $SkipTests) {
    Step "Lint and tests"
    & $py -m ruff check .; Check "ruff"
    & $py -m pytest -q; Check "pytest"
}

Step "PyInstaller (one folder)"
& $py -m PyInstaller build\archivescan.spec --noconfirm --clean --log-level WARN `
    --workpath build\_work --distpath dist
Check "PyInstaller"
$exe = Join-Path $root "dist\ArchiveScanOCR\ArchiveScanOCR.exe"

Step "Self-test of the built program"
$testHome = Join-Path $env:TEMP "archivescan-build-selftest"
if (Test-Path $testHome) { Remove-Item -Recurse -Force $testHome }
$env:ARCHIVESCAN_HOME = $testHome
$testArgs = @("--self-test")
if ($hasAi) { $testArgs += "--ai-probe" }  # starts the language model once (about a minute)
$proc = Start-Process -FilePath $exe -ArgumentList $testArgs -Wait -PassThru
Remove-Item Env:ARCHIVESCAN_HOME
$reportPath = Join-Path $testHome "logs\self-test.json"
Get-Content $reportPath
if ($proc.ExitCode -ne 0) { throw "The built program failed its self-test (exit code $($proc.ExitCode))" }
$report = Get-Content $reportPath -Raw | ConvertFrom-Json
if (-not ($report.ai.word_lists -gt 100000)) {
    throw "The built program could not read the word lists for automatic correction"
}
if ($hasAi -and -not ($report.ai.installed -and $report.ai.probe.ok)) {
    throw "The built program could not start the language model through its helper process"
}
$size = (Get-ChildItem "dist\ArchiveScanOCR" -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("Program folder: {0:N0} MB" -f $size)

if ($SkipInstaller) { Write-Host "`nDone (installer skipped): $exe"; exit 0 }

Step "Inno Setup installer"
$iscc = @(
    "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe",
    "${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe",
    "$env:ProgramFiles\Inno Setup 6\ISCC.exe"
) | Where-Object { $_ -and (Test-Path $_) } | Select-Object -First 1
if (-not $iscc) {
    throw "Inno Setup 6 not found. Install it: winget install --id JRSoftware.InnoSetup -e"
}
& $iscc /Q "/DAppVersion=$version" build\installer.iss; Check "Inno Setup"
$setup = Join-Path $root "dist\installer\ArchiveScanOCR-Setup-$version.exe"
Write-Host ("`nDone: {0} ({1:N0} MB)" -f $setup, ((Get-Item $setup).Length / 1MB))
