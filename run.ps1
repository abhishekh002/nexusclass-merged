param(
    [ValidateRange(1,65535)][int]$Port = 8001,
    [string]$Python = (Join-Path $PSScriptRoot '.venv/Scripts/python.exe'),
    [string]$ConfigFile
)
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
if (-not (Get-Command $Python -ErrorAction SilentlyContinue)) {
    throw 'Python environment is missing. Run setup.ps1 or pass an existing interpreter with -Python.'
}
if ($ConfigFile) {
    $env:NEXUSCLASS_CONFIG_FILE = (Resolve-Path -LiteralPath $ConfigFile).Path
}
& $Python -m scripts.check_database_config
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }
Write-Host "Starting Nexusclass AI at http://127.0.0.1:$Port/"
& $Python -m uvicorn app.main:app --host 127.0.0.1 --port $Port
exit $LASTEXITCODE
