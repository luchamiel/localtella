@echo off
rem LocalTella: prepara el entorno la primera vez y arranca en http://127.0.0.1:5190
cd /d "%~dp0"
where ffmpeg >nul 2>nul || (echo Falta ffmpeg en el PATH. Instalalo con: winget install Gyan.FFmpeg & pause & exit /b 1)
where uv >nul 2>nul || (echo Falta uv. Instalalo con: winget install astral-sh.uv & pause & exit /b 1)
where npm >nul 2>nul || (echo Falta Node.js. Instalalo con: winget install OpenJS.NodeJS.LTS & pause & exit /b 1)
if not exist ".venv\Scripts\python.exe" (
  echo Primera vez: creando el entorno ^(tarda unos minutos^)...
  uv venv --python 3.12 .venv || (pause & exit /b 1)
)
uv pip install -q --python .venv\Scripts\python.exe -r requirements.txt || (pause & exit /b 1)
if not exist "remotion\node_modules\simple-icons" (
  echo Instalando Remotion para los rotulos...
  pushd remotion
  call npm install --silent
  popd
)
start "" http://127.0.0.1:5190
.venv\Scripts\python.exe -m uvicorn app.server:app --host 127.0.0.1 --port 5190
