@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Dang tao moi truong Python lan dau...
  python -m venv .venv || (echo Khong tim thay Python. Cai Python 3 tu python.org roi chay lai. & pause & exit /b 1)
)
if not exist ".venv\cai-xong.txt" (
  echo Dang cai thu vien, cho vai phut...
  ".venv\Scripts\python.exe" -m pip install -r requirements.txt || (echo Cai thu vien loi. & pause & exit /b 1)
  echo ok> ".venv\cai-xong.txt"
)
echo App dang chay tai http://localhost:8765  (dong cua so nay de tat app)
".venv\Scripts\python.exe" webapp\app.py
pause
