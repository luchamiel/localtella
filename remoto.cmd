@echo off
rem LocalTella desde el movil: tunel de Cloudflare hacia este PC + web en Vercel.
rem Antes: arranca LocalTella con arrancar.cmd y deja el PC encendido.
cd /d "%~dp0"
where cloudflared >nul 2>nul || if not exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" (
  echo Instalando cloudflared...
  winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements || (pause & exit /b 1)
)
.venv\Scripts\python.exe -m app.remoto
pause
