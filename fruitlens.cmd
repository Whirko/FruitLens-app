@echo off
setlocal
pushd "%~dp0" || exit /b 1
if "%~1"=="" goto help
if /i "%~1"=="help" goto help
set "PYTHONUTF8=1"
py -3.12-64 -c "import sysconfig; assert sysconfig.get_platform() == 'win-amd64'" >nul 2>&1
if not errorlevel 1 (
    py -3.12-64 -m scripts.app %*
    goto done
)
python -c "import sys, sysconfig; assert sys.version_info[:2] == (3,12) and sysconfig.get_platform() == 'win-amd64'" >nul 2>&1
if not errorlevel 1 (
    python -m scripts.app %*
    goto done
)
echo Install Python 3.12 x64 with the Python launcher or add python.exe to PATH. 1>&2
popd
exit /b 1
:help
echo fruitlens.cmd start [--port PORT]
echo fruitlens.cmd install
echo fruitlens.cmd status
echo fruitlens.cmd stop
echo fruitlens.cmd help
popd
exit /b 0
:done
set "result=%errorlevel%"
popd
exit /b %result%
