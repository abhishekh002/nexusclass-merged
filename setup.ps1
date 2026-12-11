param([string]$Python = 'python')
$ErrorActionPreference = 'Stop'
Set-Location -LiteralPath $PSScriptRoot
$nxInterpreter = Join-Path $PSScriptRoot '.venv/Scripts/python.exe'
if (-not (Test-Path -LiteralPath $nxInterpreter)) {
    & $Python -m venv .venv
    if ($LASTEXITCODE -ne 0) { throw 'Could not create the Python environment. Pass a Python installation with -Python.' }
}
& $nxInterpreter -m pip install -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed. See the pip output above.' }
# The requirements install the Windows VAD wheel and Resemblyzer dependencies.
& $nxInterpreter -m pip install --no-deps resemblyzer==0.1.4
if ($LASTEXITCODE -ne 0) { throw 'Could not install the voice-embedding package.' }
Write-Host 'Install complete. Configure .env or .secrets/secrets.toml and run run.ps1.'
