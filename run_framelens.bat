@echo off
REM Chay FrameLens khong hien cua so console
cd /d "%~dp0"
where pyw >nul 2>nul && (start "" pyw -3 -m framelens & exit /b)
where pythonw >nul 2>nul && (start "" pythonw -m framelens & exit /b)
py -3 -m framelens
