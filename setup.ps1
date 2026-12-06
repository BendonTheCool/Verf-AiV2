param([string]$PythonPath)
$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$venvPython = Join-Path $project '.venv\Scripts\python.exe'

if (-not (Test-Path -LiteralPath $venvPython)) {
    if (-not $PythonPath) {
        $pyLauncher = Get-Command py -ErrorAction SilentlyContinue
        $pythonCommand = Get-Command python -ErrorAction SilentlyContinue
        if ($pyLauncher) { $PythonPath = 'py' }
        elseif ($pythonCommand) { $PythonPath = $pythonCommand.Source }
        else { throw 'Python 3.10–3.12 is required. Install Python, then run this script again.' }
    }
    if (Get-Command uv -ErrorAction SilentlyContinue) {
        uv venv (Join-Path $project '.venv') --python $PythonPath
    } else {
        if ($PythonPath -eq 'py') { py -3 -m venv (Join-Path $project '.venv') }
        else { & $PythonPath -m venv (Join-Path $project '.venv') }
    }
}

$uv = Get-Command uv -ErrorAction SilentlyContinue
$torchReady = $false
if (Test-Path -LiteralPath $venvPython) {
    $torchStatus = & $venvPython -c "import torch; print(f'{torch.__version__}|{torch.version.cuda}')" 2>$null
    $torchReady = ($LASTEXITCODE -eq 0 -and $torchStatus -match '^2\.2\.2\+cu121\|12\.1$')
}
if (-not $torchReady) {
    if ($uv) {
        uv pip install --python $venvPython --reinstall 'torch==2.2.2' 'torchvision==0.17.2' --index-url 'https://download.pytorch.org/whl/cu121'
    } else {
        & $venvPython -m pip install --force-reinstall 'torch==2.2.2' 'torchvision==0.17.2' --index-url 'https://download.pytorch.org/whl/cu121'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Could not install the CUDA-enabled PyTorch packages.' }
}

if ($uv) {
    uv pip install --python $venvPython -r (Join-Path $project 'requirements.txt')
} else {
    & $venvPython -m pip install -r (Join-Path $project 'requirements.txt')
}
if ($LASTEXITCODE -ne 0) { throw 'Could not install project dependencies.' }

$models = Join-Path $project 'models'
New-Item -ItemType Directory -Force $models | Out-Null
$dfdcWeight = Join-Path $models 'dfdc_b7.pth'
$expectedDfdcHash = '9db77ab9318863e2f8ab287c8eb83c2232584b82dc2fb41f1d614ddd7900cccb'
if (-not (Test-Path -LiteralPath $dfdcWeight)) {
    Invoke-WebRequest -Uri 'https://github.com/selimsef/dfdc_deepfake_challenge/releases/download/0.0.1/final_111_DeepFakeClassifier_tf_efficientnet_b7_ns_0_36' -OutFile $dfdcWeight
}
$actualDfdcHash = (Get-FileHash -LiteralPath $dfdcWeight -Algorithm SHA256).Hash.ToLowerInvariant()
if ($actualDfdcHash -ne $expectedDfdcHash) { throw "DFDC model checkpoint checksum mismatch: $actualDfdcHash" }
Write-Host 'Verified DFDC EfficientNet-B7 checkpoint.'

Push-Location $project
try {
    & $venvPython (Join-Path $project 'verify_yunet.py')
    if ($LASTEXITCODE -ne 0) { throw 'Could not download or verify face-detection weights.' }
}
finally { Pop-Location }

Write-Host 'Setup complete. The local model weights are verified. Run .\start.ps1 to start Verif-AI.' -ForegroundColor Green
if (-not (Get-Command deno -ErrorAction SilentlyContinue) -and -not (Test-Path -LiteralPath (Join-Path $env:USERPROFILE '.deno\bin\deno.exe'))) {
    Write-Host 'YouTube link support needs Deno. Install it with: winget install DenoLand.Deno' -ForegroundColor Yellow
    Write-Host 'Then open a new terminal and restart Verif-AI.' -ForegroundColor Yellow
}
