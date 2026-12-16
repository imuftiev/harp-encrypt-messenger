# Backend Harp

Основной запуск выполняется из корня проекта командой `sh start.sh`. Docker Compose использует корневой `.env`. Backend при локальном запуске читает тот же файл.

Для локальной разработки установите зависимости через `poetry install --no-root`, настройте доступ к PostgreSQL в корневом `.env` и выполните `poetry run alembic upgrade head`, затем `poetry run uvicorn app:app --reload`. Подробности находятся в [корневом README](../README.md).
