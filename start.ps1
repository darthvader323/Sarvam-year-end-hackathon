# Starts the backend (port 8000) and the web app (port 3000), each in its own window.
$root = $PSScriptRoot
if (-not (Test-Path "$root\backend\.venv")) {
    Write-Host "Setting up the backend (first run only)..."
    python -m venv "$root\backend\.venv"
    & "$root\backend\.venv\Scripts\python.exe" -m pip install -q -r "$root\backend\requirements.txt"
}
if (-not (Test-Path "$root\frontend\node_modules")) {
    Write-Host "Setting up the web app (first run only)..."
    npm --prefix "$root\frontend" install
}
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\backend'; .\.venv\Scripts\python.exe -m uvicorn main:app --port 8000"
Start-Process powershell -ArgumentList "-NoExit", "-Command", "Set-Location '$root\frontend'; npm run dev"
Write-Host "Open http://localhost:3000"
