@echo off
rem LocalTella en el movil por un tunel privado (Tailscale).
rem El PC sigue haciendo todo el trabajo y los videos no salen de tu red privada.
rem Antes: arranca LocalTella con arrancar.cmd y deja el PC encendido.
cd /d "%~dp0"
set "TS=%ProgramFiles%\Tailscale\tailscale.exe"
if not exist "%TS%" (
  echo Instalando Tailscale...
  winget install --id Tailscale.Tailscale -e --accept-source-agreements --accept-package-agreements || (pause & exit /b 1)
)
"%TS%" status >nul 2>nul || (
  echo Inicia sesion en Tailscale. Usa la misma cuenta que pondras en el movil.
  "%TS%" up || (pause & exit /b 1)
)
"%TS%" serve --bg 5190 || (pause & exit /b 1)
echo.
echo Listo. En el movil: instala la app Tailscale, entra con la misma cuenta y abre la direccion https://... de aqui abajo.
echo.
"%TS%" serve status
echo.
echo Para cerrarlo: "%TS%" serve reset
pause
