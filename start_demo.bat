@echo off
rem 시연 시작: 저장소를 비우고, 서비스마다 창을 하나씩 열어 그 서비스의 수집기를 실행합니다.
rem   start_demo.bat                          webservice2 와 logservice1 실행
rem   start_demo.bat webservice1 dbservice1   원하는 서비스를 직접 지정
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set SERVICES=%*
if "%SERVICES%"=="" set SERVICES=webservice2 logservice1

where python >nul 2>nul
if errorlevel 1 goto NO_PYTHON

if defined SUPABASE_SERVICE_KEY goto KEY_OK
if exist ".streamlit\secrets.toml" goto KEY_OK
echo [주의] Supabase 키가 등록되어 있지 않습니다. 이대로 진행하면 이 노트북 안의 임시 저장소에만 쌓이고 웹앱에는 보이지 않습니다.
echo        README의 setx 두 줄을 먼저 실행한 뒤 이 창을 닫고 다시 시작하세요.
pause
:KEY_OK

python -c "import pandas, requests" >nul 2>nul
if errorlevel 1 python -m pip install pandas requests
if errorlevel 1 goto FAILED

if not exist services.toml python setup_services.py
if errorlevel 1 goto FAILED

echo.
echo 저장소를 비우고 재생 시계를 시작합니다...
python producer.py --reset
if errorlevel 1 goto FAILED

for %%S in (%SERVICES%) do start "수집기 - %%S" cmd /k python producer.py %%S

echo.
echo 서비스마다 창이 하나씩 열렸습니다: %SERVICES%
echo 창 하나에서 Ctrl+C 를 누르면 그 서비스의 수집기만 멈춥니다.
echo 이 창은 닫아도 됩니다.
pause
exit /b 0

:NO_PYTHON
echo 파이썬을 찾을 수 없습니다. 먼저 설치해 주세요:  winget install Python.Python.3.12
pause
exit /b 1

:FAILED
echo.
echo 시작하지 못했습니다. 위에 나온 오류 문구를 확인해 주세요.
pause
exit /b 1
