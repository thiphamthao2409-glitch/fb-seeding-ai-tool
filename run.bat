@echo off
cd /d "%~dp0"
if not exist .env (
    copy .env.example .env >nul
    echo Da tao file .env tu .env.example. Hay mo file .env va dien GEMINI_API_KEY cua ban!
)
streamlit run app.py
pause
