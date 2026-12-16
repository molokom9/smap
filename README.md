# smap — разведка и аудит своих сайтов

Консольная утилита для пассивного анализа веб-ресурсов: открытые порты, поддомены, DNS (SPF/DMARC/DKIM), HTTP-заголовки, TLS, cookies, CORS, «забытые» файлы. Выдаёт риск-скор 0–100 и подсказки по исправлению.

⚠️ Только для своих ресурсов / bug bounty scope. Ничего не эксплуатирует.
Установка (Linux)
bash

sudo apt install -y python3 python3-venv python3-pip whois
chmod +x smap.py
./smap.py help          # первый запуск сам создаст .venv и поставит зависимости

Запуск
bash

./smap.py scan example.com       # полный скан
./smap.py critical example.com   # только критичное
./smap.py quick example.com      # быстро
./smap.py ports example.com      # порты
./smap.py report example.com     # Markdown-отчёт
./smap.py scan example.com -o s.json   # сохранить JSON
./smap.py diff s1.json s2.json         # сравнить

smap v1.2.5 · Qwile Software © 2026
