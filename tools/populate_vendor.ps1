<#
.SYNOPSIS
    Fill vendor\tesseract with the Tesseract runtime and the eng/fil/ceb/osd language data.

.DESCRIPTION
    ArchiveScan OCR looks for Tesseract in vendor\tesseract first (in development and in the
    PyInstaller bundle), so the installer can ship a known Tesseract build without relying on
    the office PC having one.

    This script:
      1. copies the runtime part of an installed Tesseract 5 (tesseract.exe, its DLLs, doc\ and
         tessdata\ configs) - training tools, HTML manuals, Java viewers and the uninstaller are
         left out;
      2. downloads any missing language files from the official tesseract-ocr/tessdata
         repository (tag 4.1.0, the same models Linux distributions package);
      3. copies eng_id.traineddata (English trained on ID print, made with
         tools\id_training) and eng_print.traineddata (English trained on small print:
         bills and statements, made with tools\print_training) and their notices from
         resources\tessdata.

    Install Tesseract first with the UB Mannheim build:
        winget install --id UB-Mannheim.TesseractOCR -e

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File tools\populate_vendor.ps1
#>
param(
    [string]$TesseractDir = "C:\Program Files\Tesseract-OCR",
    [string[]]$Languages = @("eng", "fil", "ceb", "osd"),
    [string]$TessdataTag = "4.1.0"
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $PSScriptRoot
$dest = Join-Path $root "vendor\tesseract"
$exe = Join-Path $TesseractDir "tesseract.exe"

if (-not (Test-Path $exe)) {
    throw "Tesseract was not found at $TesseractDir. Install it first: winget install --id UB-Mannheim.TesseractOCR -e"
}

New-Item -ItemType Directory -Force $dest | Out-Null
New-Item -ItemType Directory -Force (Join-Path $dest "tessdata") | Out-Null

Write-Host "Copying Tesseract runtime from $TesseractDir"
Copy-Item $exe $dest -Force
Get-ChildItem $TesseractDir -Filter *.dll | Copy-Item -Destination $dest -Force
if (Test-Path (Join-Path $TesseractDir "doc")) {
    Copy-Item (Join-Path $TesseractDir "doc") $dest -Recurse -Force
}

$srcData = Join-Path $TesseractDir "tessdata"
foreach ($item in @("configs", "tessconfigs", "pdf.ttf")) {
    $p = Join-Path $srcData $item
    if (Test-Path $p) { Copy-Item $p (Join-Path $dest "tessdata") -Recurse -Force }
}

$tessdata = Join-Path $dest "tessdata"
foreach ($lang in $Languages) {
    $target = Join-Path $tessdata "$lang.traineddata"
    if (Test-Path $target) { continue }
    $installed = Join-Path $srcData "$lang.traineddata"
    if (Test-Path $installed) {
        Copy-Item $installed $target -Force
        continue
    }
    $url = "https://github.com/tesseract-ocr/tessdata/raw/$TessdataTag/$lang.traineddata"
    Write-Host "Downloading $url"
    Invoke-WebRequest -Uri $url -OutFile "$target.part" -UseBasicParsing
    if ((Get-Item "$target.part").Length -lt 100000) {
        Remove-Item "$target.part"
        throw "Download of $lang.traineddata looks wrong (file too small)."
    }
    Move-Item "$target.part" $target -Force
}

# English trained on ID print (tools\id_training) and on small print (tools\print_training),
# kept in the repository with their notices
New-Item -ItemType Directory -Force (Join-Path $dest "doc") | Out-Null
foreach ($model in @("eng_id", "eng_print")) {
    $file = Join-Path $root "resources\tessdata\$model.traineddata"
    if (-not (Test-Path $file)) {
        throw "resources\tessdata\$model.traineddata is missing (see tools\id_training and tools\print_training)."
    }
    Copy-Item $file $tessdata -Force
    Copy-Item (Join-Path $root "resources\tessdata\NOTICE-$model.txt") (Join-Path $dest "doc") -Force
}

Write-Host ""
Write-Host "vendor\tesseract is ready:"
& (Join-Path $dest "tesseract.exe") --version 2>&1 | Select-Object -First 1
$env:TESSDATA_PREFIX = $tessdata
& (Join-Path $dest "tesseract.exe") --list-langs 2>&1
