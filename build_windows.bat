@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Chua co Python trong .venv. Hay khoi dong ban ma nguon truoc.
  pause
  exit /b 1
)
".venv\Scripts\python.exe" -c "import PyInstaller" >nul 2>&1
if errorlevel 1 (
  echo Cai cong cu dong goi lan dau. Buoc nay can Internet; ung dung sau khi dong goi van chay offline.
  ".venv\Scripts\python.exe" -m pip install -r requirements-build.txt
  if errorlevel 1 (
    echo Khong cai duoc PyInstaller. Hay cai thu cong trong .venv va chay lai.
    pause
    exit /b 1
  )
)
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --distpath dist --workpath build offline_aac.spec
if errorlevel 1 (
  echo Dong goi that bai. Kiem tra log PyInstaller o tren.
  pause
  exit /b 1
)
if exist "models" robocopy "models" "dist\OfflineAAC\models" /E /NFL /NDL /NJH /NJS /NC /NS >nul
if not exist "dist\OfflineAAC\config" mkdir "dist\OfflineAAC\config"
copy /Y "config\settings.yaml" "dist\OfflineAAC\config\settings.yaml" >nul
copy /Y "PORTABLE_README.txt" "dist\OfflineAAC\HUONG_DAN_SU_DUNG.txt" >nul
(
  echo @echo off
  echo cd /d "%%~dp0"
  echo start "" "OfflineAAC.exe"
) > "dist\OfflineAAC\Bat dau AAC.bat"
echo Da tao ban portable tai dist\OfflineAAC
echo Neu muon mang sang may khac, copy ca thu muc nay; model Vosk/Piper nam trong models.
pause
