<img width="2050" height="1166" alt="image" src="https://github.com/user-attachments/assets/8580e510-29a8-4ffc-a5ad-aaae4620b480" />


# smap

Консольная утилита для пассивной разведки и аудита собственных веб-ресурсов на Python
О проекте

smap — терминальный инструмент для анализа сайтов и серверов: показывает, что видно снаружи — открытые порты, поддомены, DNS-записи, HTTP-заголовки, TLS, cookies, CORS и «забытые» файлы. Ничего не эксплуатирует — только диагностирует и выдаёт риск-скор с подсказками по исправлению. Только для своих ресурсов / bug bounty scope.
Возможности

    Единый скан — поддомены, IP, DNS, HTTP, TLS, порты, favicon, файлы и риск-скор за один запуск

    Поддомены из 6 источников — crt.sh, AlienVault, Anubis, RapidDNS, HackerTarget, urlscan.io

    DNS-аудит — MX, NS, TXT, SPF, DMARC, DKIM, CAA, DNSSEC с разбором ошибок

    Веб-анализ — заголовки безопасности, фреймворки, cookies, CORS, HTTP-методы, админ-панели

    Скан портов — 50+ типовых портов с баннерами и пометкой опасных сервисов

    Отчёты и diff — Markdown-отчёт, JSON-вывод, сравнение двух сканов, история

# Быстрый старт

sudo apt install -y python3 python3-venv python3-pip whois
chmod +x smap.py
./smap.py help

# Первый запуск сам создаст .venv и поставит зависимости.
bash

./smap.py scan example.com       # полный скан
./smap.py critical example.com   # только критичное
./smap.py report example.com     # Markdown-отчёт

Скриншот
<p align="center"> <img width="800" alt="smap CLI" src="https://github.com/user-attachments/assets/PLACEHOLDER" /> </p>

Qwile Software © 2026 · Только для своих целей
