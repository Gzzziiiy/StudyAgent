@echo off
chcp 65001 >nul
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo 未找到 .venv，请先按 README 安装依赖。
  pause
  exit /b 1
)
if not exist ".env" (
  copy ".env.example" ".env" >nul
  echo 已创建 .env，请填写 DEEPSEEK_API_KEY 后保存并关闭记事本。
  notepad ".env"
)
start "StudyAgent Server" ".venv\Scripts\python.exe" app.py
timeout /t 2 /nobreak >nul
start "" "http://127.0.0.1:5002"
exit /b 0
