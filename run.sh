#!/usr/bin/env bash
cd "$(dirname "$0")"
if [ ! -f .env ]; then
  cp .env.example .env
  echo "Đã tạo file .env từ .env.example. Hãy mở .env để điền GEMINI_API_KEY (hoặc nhập trực tiếp trên giao diện)."
fi
streamlit run app.py
