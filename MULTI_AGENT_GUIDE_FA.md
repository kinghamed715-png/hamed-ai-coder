# راه‌اندازی هسته چندایجنتی در Termux

این هسته برای اجرا روی گوشی اندرویدی با Termux طراحی شده است. VPS لازم نیست.
GitHub فقط برای نگهداری کد و اجرای بررسی‌های CI استفاده می‌شود؛ خود ایجنت‌ها روی گوشی اجرا می‌شوند.

## ۱. دریافت پروژه

اگر پروژه را قبلاً در Termux داری:

```bash
cd ~/hamed-ai-coder
git fetch origin
git checkout feature/multi-agent-core
git pull origin feature/multi-agent-core
```

اگر هنوز پروژه را دریافت نکرده‌ای:

```bash
pkg update -y
pkg install -y git python
git clone https://github.com/kinghamed715-png/hamed-ai-coder.git
cd hamed-ai-coder
git checkout feature/multi-agent-core
```

## ۲. نصب وابستگی‌ها

```bash
bash scripts/setup_termux.sh
```

یا به‌صورت دستی:

```bash
python -m pip install requests python-dotenv
mkdir -p memory
```

## ۳. تنظیم کلید API

فایل `.env` را در پوشه اصلی پروژه باز کن:

```bash
nano .env
```

مقادیر لازم:

```env
AI_PROVIDER=groq
AI_API_KEY=کلید_API_خودت
AI_MODEL=openai/gpt-oss-120b
AI_BASE_URL=https://api.groq.com/openai/v1
AGENT_MAX_PARALLEL=3
AGENT_TIMEOUT=120
```

کلید واقعی را در GitHub یا هیچ فایل commitشده‌ای قرار نده.

## ۴. اجرای تیم

```bash
python multi_agent.py "برای پروژه من برنامه اجرایی تهیه کن"
```

تاریخچه اجراها:

```bash
python multi_agent.py --history
```

## ۵. اجرای آزمون‌های محلی

```bash
python -m unittest discover -s tests -v
```

## نکات اجرایی اندروید

- برای شروع، `AGENT_MAX_PARALLEL=3` پیشنهاد می‌شود تا مصرف RAM و فشار شبکه کنترل شود.
- برای اجرای طولانی، محدودیت باتری Termux را از تنظیمات Android بردار و در صورت نیاز از `termux-wake-lock` استفاده کن.
- اجرای موازی یعنی چند درخواست مستقل به سرویس مدل؛ بنابراین هر ایجنت مصرف API جداگانه دارد.
- فعلاً این هسته فایل‌های پروژه یا فرمان‌های سیستم را خودکار تغییر نمی‌دهد.
- این نسخه از طریق CLI اجرا می‌شود؛ API محلی و پنل گرافیکی مراحل بعدی هستند.
