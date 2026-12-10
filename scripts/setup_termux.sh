#!/data/data/com.termux/files/usr/bin/bash
set -euo pipefail

echo "=== HAMED AI CODER / Termux setup ==="
pkg update -y
pkg install -y python git

# Termux manages pip itself; upgrading pip with pip is blocked and can break Python.
python -m pip install requests python-dotenv

mkdir -p memory
if [ ! -f .env ] && [ -f .env.example ]; then
  cp .env.example .env
  echo "فایل .env ساخته شد؛ کلید API را داخل آن وارد کن."
fi

echo
echo "نصب وابستگی‌های هسته چندایجنتی انجام شد."
echo "برای اجرای تیم:"
echo '  python multi_agent.py "درخواست خود را بنویس"'
echo "برای مشاهده تاریخچه:"
echo "  python multi_agent.py --history"
