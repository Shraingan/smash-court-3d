@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo 正在打包 极速羽球3D ...
".venv\Scripts\python.exe" -m PyInstaller --noconfirm --clean --windowed --name "极速羽球3D" ^
  --collect-all panda3d --collect-submodules direct --hidden-import direct.showbase.ShowBase ^
  --hidden-import direct.gui.DirectGui main.py
echo.
echo 完成：dist\极速羽球3D\极速羽球3D.exe
pause
