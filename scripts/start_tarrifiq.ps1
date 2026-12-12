# Start all TarrifIQ services (PC1 Backend :8000, PC2 AI :8100, Frontend :5173)
$Root = Split-Path -Parent $PSScriptRoot
$Py = Join-Path $Root ".venv\Scripts\python.exe"

Write-Host "Starting PC1 Core Backend on http://localhost:8000 ..." -ForegroundColor Cyan
Start-Process -FilePath $Py -ArgumentList "-m uvicorn app.main:app --app-dir backend --host 0.0.0.0 --port 8000" -WorkingDirectory $Root

Write-Host "Starting PC2 AI Service (Ollama + Hybrid RAG + LangGraph) on http://localhost:8100 ..." -ForegroundColor Cyan
Start-Process -FilePath $Py -ArgumentList "-m uvicorn pc2_ai.app.main:app --host 0.0.0.0 --port 8100" -WorkingDirectory $Root

Write-Host "Starting React Frontend on http://localhost:5173 ..." -ForegroundColor Cyan
Start-Process -FilePath "cmd.exe" -ArgumentList "/c cd /d `"$Root\frontend`" && npm run dev" -WorkingDirectory (Join-Path $Root "frontend")

Write-Host "All services launched. Open http://localhost:5173/copilot" -ForegroundColor Green
