# Зал — личный трекер тренировок

PWA для iPhone: тренировки, программа, питание, распорядок дня и акции из газеток Lidl / Biedronka.

- Приложение: `index.html` (GitHub Pages).
- Акции: `scripts/deals.py` каждое утро запускается в GitHub Actions (`.github/workflows/deals.yml`), читает страницы газеток через Gemini и сохраняет `deals.json`. Нужен секрет репозитория `GEMINI_API_KEY`.
- Личные данные хранятся только на телефоне (localStorage), в репозитории их нет.
