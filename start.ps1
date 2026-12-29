# Windows launcher using the installed CPython interpreter and project-local packages.
param([Parameter(ValueFromRemainingArguments=$true)][string[]]$Arguments)
$ErrorActionPreference = "Stop"
Set-Location -LiteralPath $PSScriptRoot
$env:UV_CACHE_DIR = Join-Path $PSScriptRoot ".cache\uv"
$env:PYTHONUTF8 = "1"
$pythonPath = uv python find --system --no-project 3.12
if ($LASTEXITCODE -ne 0) { throw "Install Python 3.12 with uv python install 3.12" }
$packages = Join-Path $PSScriptRoot ".venv\Lib\site-packages"
if (!(Test-Path -LiteralPath "$packages\langgraph\graph")) {
    uv pip install --python $pythonPath --target $packages -r requirements.txt
    if ($LASTEXITCODE -ne 0) { throw "Could not install the Python packages" }
}
$env:PYTHONPATH = "$packages;$PSScriptRoot"
if (!$Arguments) { $Arguments = @("serve") }
if ($Arguments[0] -eq "test") {
    & $pythonPath -m pytest -q -rs
    exit $LASTEXITCODE
}
if ($Arguments[0] -eq "evidence") {
    & $pythonPath -m scripts.evidence
    exit $LASTEXITCODE
}
& $pythonPath -m shramii @Arguments
exit $LASTEXITCODE
