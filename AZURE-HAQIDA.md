# movie-time-bot: Azure'dagi holati (2026-12-12 zaxirasi)

## Qanday ishlagan edi
- servis: movietime-admin.service
    User=azureuser
    WorkingDirectory=/home/azureuser/movie-time-bot
    ExecStart=/home/azureuser/movie-time-bot/venv/bin/python admin_bot/bot.py
- servis: movietime-user.service
    User=azureuser
    WorkingDirectory=/home/azureuser/movie-time-bot
    ExecStart=/home/azureuser/movie-time-bot/venv/bin/python user_bot/bot.py

## Baza
PostgreSQL: mt_db (to'liq dump: ../_server/postgres/pg_dumpall.sql.gz, qisman: _baza/movietime_db_sep.sql)

## Sirlar (git'ga QO'SHMANG)
- .env

## Qayta tiklash (venv zaxiraga olinmagan)
    python3 -m venv .venv && .venv/bin/pip install -r requirements.freeze.txt
