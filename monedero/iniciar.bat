@echo off
title Monedero
rem Arranca el Monedero en http://localhost:8765 (y en la red local en ese puerto).
rem Otro puerto:  iniciar.bat 9000
rem La primera vez crea el entorno de Python e instala las dependencias.
pushd "%~dp0"

set PUERTO=%1
if "%PUERTO%"=="" set PUERTO=8765

if not exist ".venv\Scripts\python.exe" (
  echo Creando entorno de Python...
  python -m venv .venv || goto :error
)
echo Comprobando dependencias...
".venv\Scripts\python.exe" -m pip install -q -r requirements.txt || goto :error

rem Si otro programa ya usa el puerto, avisamos en vez de fallar con un error confuso
netstat -ano | findstr /R /C:":%PUERTO% .*LISTENING" >nul
if not errorlevel 1 (
  echo.
  echo El puerto %PUERTO% ya lo esta usando otro programa.
  echo Cierra ese programa o arranca con otro puerto, por ejemplo:  iniciar.bat 9000
  goto :error
)

echo.
echo Monedero arrancado en http://localhost:%PUERTO%   (Ctrl+C para parar)
echo Para usar la camara desde el movil hace falta HTTPS: ver README.md
echo.
start "" "http://localhost:%PUERTO%"
".venv\Scripts\waitress-serve.exe" --listen=0.0.0.0:%PUERTO% --threads=8 --call app:create_app
popd
exit /b 0

:error
echo.
echo Se ha producido un error. Revisa los mensajes de arriba.
popd
pause
exit /b 1
