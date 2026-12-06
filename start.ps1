$ErrorActionPreference = 'Stop'
$project = $PSScriptRoot
$python = Join-Path $project '.venv\Scripts\python.exe'
if (-not (Test-Path -LiteralPath $python)) {
    throw 'The local environment is not set up yet. Run .\setup.ps1 first.'
}
$existing = $null
try { $existing = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/status' -TimeoutSec 2 } catch {}
if ($existing) {
    $currentRoot = [System.IO.Path]::GetFullPath($project).TrimEnd('\')
    $serverRoot = if ($existing.project_root) { [System.IO.Path]::GetFullPath($existing.project_root).TrimEnd('\') } else { '' }
    if ($serverRoot -and $serverRoot -ieq $currentRoot) {
        Write-Host "Verif-AI is already running at http://127.0.0.1:8000 ($($existing.device))."
        return
    }
    $oldListener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    $processHint = if ($oldListener) { " Its process ID is $($oldListener.OwningProcess)." } else { '' }
    throw "Port 8000 is serving another or older project copy (server root: '$serverRoot').$processHint Stop that server with Ctrl+C in its terminal or Stop-Process -Id <PID>, then rerun .\start.ps1 from '$currentRoot'."
}
$listener = Get-NetTCPConnection -LocalPort 8000 -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
if ($listener) {
    throw "Port 8000 is already in use by process $($listener.OwningProcess). Stop that process or choose another port before starting Verif-AI."
}
$stdout = Join-Path $project 'server.log'
$stderr = Join-Path $project 'server-error.log'
Start-Process -FilePath $python -ArgumentList @('-m','uvicorn','server:app','--host','127.0.0.1','--port','8000') -WorkingDirectory $project -WindowStyle Hidden -RedirectStandardOutput $stdout -RedirectStandardError $stderr | Out-Null
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    try {
        $status = Invoke-RestMethod -Uri 'http://127.0.0.1:8000/api/status' -TimeoutSec 2
        Write-Host "Verif-AI is running at http://127.0.0.1:8000 ($($status.device))." -ForegroundColor Green
        return
    } catch {}
}
throw "Verif-AI did not start. See $stderr for details."
