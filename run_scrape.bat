@echo off
setlocal
cd /d C:\Users\kemal\Desktop\pricinghub

set LOG=data\task_run.log
echo [%date% %time%] gorev basladi >> %LOG%

set /a tries=0
:waitdocker
docker info >nul 2>&1
if %errorlevel%==0 goto ready
set /a tries+=1
if %tries% geq 30 (
    echo [%date% %time%] HATA: Docker 60 sn icinde acilmadi >> %LOG%
    exit /b 2
)
timeout /t 2 /nobreak >nul
goto waitdocker

:ready
echo [%date% %time%] Docker hazir >> %LOG%
docker compose run --rm app python -m scripts.scrape_all >> %LOG% 2>&1
set RC=%errorlevel%
echo [%date% %time%] cikis kodu=%RC% >> %LOG%
exit /b %RC%