<#
.SYNOPSIS
    Fill vendor\ai with the optional language-model pack: llama.cpp CPU runtime + Qwen model.

.DESCRIPTION
    ArchiveScan OCR looks for the pack in vendor\ai (development) and in the installed "ai"
    folder (installer component "AI correction"). Run this once on the build PC.

    vendor\ai\runtime   official llama.cpp b12651 Windows CPU build: llama.dll, ggml*.dll
                        (every CPU variant, so old and new processors both work), libomp.dll.
                        Left out: the command-line tools, the multimodal library and
                        ggml-rpc.dll (network backend - the program has no network code).
    vendor\ai\model     qwen2.5-1.5b-instruct-q4_k_m.gguf (Apache-2.0)
    vendor\ai\licenses  licence texts for the above and for llama-cpp-python

    Both downloads are checked against pinned SHA-256 values. Without -Download the files
    are taken from -Source (default vendor\ai-candidates, where they were first saved).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File tools\populate_ai.ps1
    powershell -ExecutionPolicy Bypass -File tools\populate_ai.ps1 -Download
#>
param(
    [string]$Source = "",
    [switch]$Download
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

$root = Split-Path -Parent $PSScriptRoot
if (-not $Source) { $Source = Join-Path $root "vendor\ai-candidates" }
$dest = Join-Path $root "vendor\ai"

$RuntimeName = "llama.cpp-b12651.zip"
$RuntimeUrl = "https://github.com/ggml-org/llama.cpp/releases/download/b12651/llama-b12651-bin-win-cpu-x64.zip"
$RuntimeSha = "b2d794fa7587aba29f654d717ff9b73e31caeabf50a7766692903008bbe0855d"
$ModelName = "qwen2.5-1.5b-instruct-q4_k_m.gguf"
$ModelUrl = "https://huggingface.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF/resolve/main/$ModelName"
$ModelSha = "6a1a2eb6d15622bf3c96857206351ba97e1af16c30d7a74ee38970e434e9407e"

function Find-Or-Download([string]$name, [string]$url, [string]$sha) {
    $found = Get-ChildItem $Source -Recurse -Filter $name -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if ($found) { $path = $found.FullName }
    elseif ($Download) {
        New-Item -ItemType Directory -Force $Source | Out-Null
        $path = Join-Path $Source $name
        Write-Host "Downloading $url"
        Invoke-WebRequest -Uri $url -OutFile $path -UseBasicParsing
    }
    else { throw "$name not found under $Source. Run again with -Download." }
    $actual = (Get-FileHash $path -Algorithm SHA256).Hash.ToLower()
    if ($actual -ne $sha) { throw "$name has SHA-256 $actual, expected $sha" }
    Write-Host "Verified $name"
    return $path
}

$zip = Find-Or-Download $RuntimeName $RuntimeUrl $RuntimeSha
$model = Find-Or-Download $ModelName $ModelUrl $ModelSha

$runtime = Join-Path $dest "runtime"
$modelDir = Join-Path $dest "model"
$licenses = Join-Path $dest "licenses"
if (Test-Path $runtime) { Remove-Item $runtime -Recurse -Force }
New-Item -ItemType Directory -Force $runtime, $modelDir, $licenses | Out-Null

$unpacked = Join-Path ([IO.Path]::GetTempPath()) ("archivescan-llama-" + [Guid]::NewGuid())
Expand-Archive $zip $unpacked
try {
    $wanted = Get-ChildItem $unpacked -Recurse -File | Where-Object {
        $_.Name -in @("llama.dll", "ggml.dll", "ggml-base.dll", "libomp.dll") -or
        $_.Name -like "ggml-cpu-*.dll"
    }
    foreach ($file in $wanted) { Copy-Item $file.FullName $runtime -Force }
    Get-ChildItem $unpacked -Recurse -Filter "LICENSE*" | Copy-Item -Destination $licenses -Force
} finally {
    Remove-Item $unpacked -Recurse -Force
}
foreach ($name in @("llama.dll", "ggml.dll", "ggml-base.dll", "ggml-cpu-x64.dll")) {
    if (-not (Test-Path (Join-Path $runtime $name))) { throw "$name missing from $RuntimeName" }
}

if (-not (Test-Path (Join-Path $modelDir $ModelName))) {
    Copy-Item $model $modelDir -Force
}
Copy-Item (Join-Path $PSScriptRoot "ai_licenses\*") $licenses -Force
$bindings = Get-ChildItem (Join-Path $root ".venv\Lib\site-packages") -Directory `
    -Filter "llama_cpp_python-*.dist-info" -ErrorAction SilentlyContinue | Select-Object -First 1
if ($bindings) {
    $text = Get-ChildItem $bindings.FullName -Recurse -File -Filter "LICENSE*" | Select-Object -First 1
    if ($text) { Copy-Item $text.FullName (Join-Path $licenses "llama-cpp-python-LICENSE.md") }
}

$size = (Get-ChildItem $dest -Recurse -File | Measure-Object Length -Sum).Sum / 1MB
Write-Host ("vendor\ai ready: {0:N0} MB" -f $size)
