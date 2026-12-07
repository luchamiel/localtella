@echo off
rem LocalTella desde el movil: tunel de Cloudflare hacia este PC + web en Vercel.
rem Si LocalTella no esta abierto, lo arranca. Deja el PC encendido.
cd /d "%~dp0"
where cloudflared >nul 2>nul || if not exist "%ProgramFiles(x86)%\cloudflared\cloudflared.exe" (
  echo Instalando cloudflared...
  winget install --id Cloudflare.cloudflared -e --accept-source-agreements --accept-package-agreements || (pause & exit /b 1)
)
if not exist ".venv\Scripts\python.exe" (
  echo Primera vez: abre arrancar.cmd, espera a que termine de instalar y vuelve a abrir remoto.cmd.
  pause & exit /b 1
)
.venv\Scripts\python.exe -m app.remoto
pause
