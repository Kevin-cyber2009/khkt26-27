@echo off
setlocal
cd /d "%~dp0"
if not exist "dist\OfflineAAC\OfflineAAC.exe" (
  echo Chua co ban portable. Hay chay build_windows.bat truoc.
  pause
  exit /b 1
)
set "ISCC_PATH="
where ISCC.exe >nul 2>&1 && set "ISCC_PATH=ISCC.exe"
if not defined ISCC_PATH if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC_PATH=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC_PATH if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC_PATH=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC_PATH (
  echo Khong tim thay Inno Setup Compiler (ISCC.exe).
  echo Cai Inno Setup tren may build, sau do chay lai script nay.
  pause
  exit /b 1
)
if not exist "dist\installer" mkdir "dist\installer"
"%ISCC_PATH%" "installer\MoLoi.iss"
if errorlevel 1 (
  echo Tao bo cai that bai. Xem loi Inno Setup o tren.
  pause
  exit /b 1
)
echo Bo cai da duoc tao trong dist\installer.
pause
