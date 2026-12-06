$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'The local environment is not set up yet. Run .\setup.ps1 first.'
}
# Serves Verif-AI through Streamlit on this computer only. Press Ctrl+C to stop.
Push-Location $project
try { & $python -m streamlit run streamlit_app.py --server.address 127.0.0.1 --server.port 8501 }
finally { Pop-Location }
