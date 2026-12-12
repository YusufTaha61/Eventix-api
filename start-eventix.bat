@echo off
REM Starts Eventix API and all tools on Windows, then opens the web page.
title Eventix - Yusuf Taha Cebi 20222022788
cd /d "%~dp0"

REM 1) Make sure Docker is installed and running
where docker >nul 2>&1
if errorlevel 1 (
  echo Docker is not installed. Install Docker Desktop first:
  echo   https://www.docker.com/products/docker-desktop/
  echo   or run:  winget install -e --id Docker.DockerDesktop
  pause
  exit /b 1
)
docker info >nul 2>&1
if not errorlevel 1 goto dockerready
set "DD=%ProgramFiles%\Docker\Docker\Docker Desktop.exe"
if not exist "%DD%" set "DD=%LOCALAPPDATA%\Programs\Docker\Docker\Docker Desktop.exe"
if not exist "%DD%" (
  echo Docker Desktop is not running. Please start it from the Start menu, then run this file again.
  pause
  exit /b 1
)
echo Starting Docker Desktop...
start "" "%DD%"
set /a tries=0
:waitdocker
timeout /t 5 /nobreak >nul
set /a tries+=1
docker info >nul 2>&1
if not errorlevel 1 goto dockerready
if %tries% lss 36 goto waitdocker
echo Docker did not start within 3 minutes. Open Docker Desktop and check for errors.
pause
exit /b 1
:dockerready

REM 2) Get the latest code (skipped if git is missing)
git pull --quiet 2>nul

REM 3) Build and start all containers
echo Starting containers...
docker compose up -d --build
if errorlevel 1 (
  echo docker compose failed. See the messages above.
  pause
  exit /b 1
)

REM 4) Wait until the app answers /health
echo Waiting for the app...
:waitapp
timeout /t 2 /nobreak >nul
curl -s -o nul http://localhost:8000/health || goto waitapp

REM 5) Open the app and the Grafana dashboard
start "" http://localhost:8000
start "" http://localhost:3000/d/eventix
echo.
echo Eventix is running. Stop it with:  docker compose down
timeout /t 10
