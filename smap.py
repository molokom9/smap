#!/usr/bin/env python3
"""
smap — Security Mapping & Assessment Tool
Qwile Software 2026
smap [command] [options] <target>
ТОЛЬКО для своих целей / bug bounty scope. НЕ эксплуатирует, только диагностирует.
"""

import os, sys, subprocess, ipaddress, socket, json, re, ssl, base64, shutil
from datetime import datetime
from urllib.parse import urlparse

# ===========================================================================
# BOOTSTRAP (Автозагрузка зависимостей)
# ===========================================================================
HERE = os.path.dirname(os.path.abspath(__file__))
VENV = os.path.join(HERE, ".venv")
def _venv_py(): return os.path.join(VENV, "bin", "python")
def _in_venv(): return os.path.realpath(sys.executable).startswith(os.path.realpath(VENV))
def _have_mods():
    try: __import__("requests"); __import__("dns"); return True
    except ImportError: return False
def _bootstrap():
    if _have_mods(): return
    if _in_venv():
        subprocess.check_call([sys.executable, "-m", "pip", "install", "-q", "requests", "dnspython"]); return
    if not os.path.isdir(VENV):
        print("[*] Первый запуск: создаю .venv и ставлю зависимости...")
        subprocess.check_call([sys.executable, "-m", "venv", VENV])
        subprocess.check_call([_venv_py(), "-m", "pip", "install", "-q", "--upgrade", "pip"])
        subprocess.check_call([_venv_py(), "-m", "pip", "install", "-q", "requests", "dnspython"])
    if os.environ.get("_OF_REEXEC") != "1":
        os.environ["_OF_REEXEC"] = "1"
        os.execv(_venv_py(), [_venv_py(), os.path.abspath(__file__)] + sys.argv[1:])
_bootstrap()
# ===========================================================================

import requests
import dns.resolver
from concurrent.futures import ThreadPoolExecutor
requests.packages.urllib3.disable_warnings()

# ===========================================================================
# CONSTANTS
# ===========================================================================
VERSION = "1.2.5"
TOOL = "smap"
AUTHOR = "Qwile Software"
YEAR = "2026"
UA = f"Mozilla/5.0 (X11; Linux x86_64) {TOOL}/{VERSION}"
TIMEOUT = 20
HISTORY_FILE = os.path.expanduser("~/.smap_history.json")

BANNER = r"""
   _____ __  __          _____
  / ____|  \/  |   /\   |  __ \
 | (___ | \  / |  /  \  | |__) |
  \___ \| |\/| | / /\ \ |  ___/
  ____) | |  | |/ ____ \| |
 |_____/|_|  |_/_/    \_\_|

  [+] Security Mapping & Assessment Tool
  [+] v{ver} · {author} (c) {year}
"""

# ===========================================================================
# COLORS (Hacker/Cyberpunk Style)
# ===========================================================================
class C:
    R="\033[0m"; B="\033[1m"; D="\033[2m"
    RED="\033[31m"; GRN="\033[32m"; YEL="\033[33m"; BLU="\033[34m"
    MAG="\033[35m"; CYN="\033[36m"; BGRN="\033[92m"; BYEL="\033[93m"
    BRED="\033[91m"; BCYN="\033[96m"; BWHT="\033[97m"
    _enabled = True

def disable_color():
    C._enabled = False
    for attr in dir(C):
        if not attr.startswith("_") and isinstance(getattr(C, attr), str):
            setattr(C, attr, "")

def clear_screen():
    """Надежная очистка экрана с помощью системной команды clear."""
    try:
        sys.stdout.flush()
        os.system('clear' if os.name == 'posix' else 'cls')
    except Exception:
        pass

def sec(t):
    print(f"\n{C.D}{'─'*70}{C.R}")
    print(f"{C.B}{C.BGRN} [+] {t}{C.R}")
    print(f"{C.D}{'─'*70}{C.R}")

def kv(k, v, color=None):
    color = color or C.R
    print(f"  {C.D}{k:<24}{C.R} {color}{v}{C.R}")

def li(s, color=None, indent=2):
    color = color or C.R
    print(" " * indent + f"{color}{s}{C.R}")

def err(s): print(f"{C.BRED}[!] {s}{C.R}")
def ok(s): print(f"{C.BGRN}[+] {s}{C.R}")
def info(s): print(f"{C.BCYN}[i] {s}{C.R}")

# ===========================================================================
# HISTORY & DIFF
# ===========================================================================
def save_history(target, score, label):
    """Сохраняет результат скана в локальную историю."""
    hist = []
    if os.path.exists(HISTORY_FILE):
        try:
            with open(HISTORY_FILE, "r") as f:
                hist = json.load(f)
        except Exception:
            pass
    hist.append({
        "time": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "target": target,
        "score": score,
        "label": label
    })
    try:
        with open(HISTORY_FILE, "w") as f:
            json.dump(hist[-50:], f, indent=2)
    except Exception:
        pass

def cmd_history(args):
    if not os.path.exists(HISTORY_FILE):
        info("История пуста."); return
    try:
        with open(HISTORY_FILE, "r") as f: hist = json.load(f)
    except Exception:
        err("Ошибка чтения истории."); return

    print(f"\n{C.BGRN}╔{'═'*78}╗{C.R}")
    print(f"{C.BGRN}║{C.R} {C.B}ИСТОРИЯ СКАНИРОВАНИЙ (последние 50){C.R}{' '*40} {C.BGRN}║{C.R}")
    print(f"{C.BGRN}╚{'═'*78}╝{C.R}")
    print(f"  {C.D}{'ДАТА':<20} {'ЦЕЛЬ':<35} {'РИСК':<10} {C.R}")
    print(f"  {C.D}{'─'*76}{C.R}")
    for h in reversed(hist):
        col = C.GRN if h["score"] <= 20 else C.BYEL if h["score"] <= 50 else C.BRED
        print(f"  {h['time']}  {h['target']:<35} {col}{h['score']}/100 ({h['label']}){C.R}")

def cmd_diff(args):
    if len(args) < 2:
        err("Использование: smap diff <old.json> <new.json>")
        return
    try:
        with open(args[0], "r") as f: old = json.load(f)
        with open(args[1], "r") as f: new = json.load(f)
    except Exception as e:
        err(f"Ошибка чтения JSON: {e}")
        return

    print(f"\n{C.BGRN}╔{'═'*68}╗{C.R}")
    print(f"{C.BGRN}║{C.R} {C.B}СРАВНЕНИЕ СКАНОВ{C.R}{' '*51} {C.BGRN}║{C.R}")
    print(f"{C.BGRN}╚{'═'*68}╝{C.R}")

    t1 = old.get("timestamp", "?")[:16]
    t2 = new.get("timestamp", "?")[:16]
    print(f"  {C.D}Было:  {t1}{C.R}")
    print(f"  {C.D}Стало: {t2}{C.R}\n")

    r_old = old.get("risk", {}).get("score", 0)
    r_new = new.get("risk", {}).get("score", 0)
    diff = r_new - r_old
    col = C.GRN if diff < 0 else C.BRED if diff > 0 else C.D
    print(f"  {C.B}РИСК:{C.R} {r_old} → {r_new} ({col}{diff:+d}{C.R})")

    p_old = set(old.get("ports", {}).get("open", []))
    p_new = set(new.get("ports", {}).get("open", []))
    added = p_new - p_old
    removed = p_old - p_new
    if added:
        print(f"\n  {C.BRED}🔴 Открылись новые порты:{C.R}")
        for p in sorted(added): print(f"    + {p}")
    if removed:
        print(f"\n  {C.BGRN}🟢 Закрылись порты:{C.R}")
        for p in sorted(removed): print(f"    - {p}")
    if not added and not removed:
        print(f"  {C.D}Порты: без изменений{C.R}")

    s_old = set(old.get("subdomains", []))
    s_new = set(new.get("subdomains", []))
    s_added = s_new - s_old
    if s_added:
        print(f"\n  {C.BYEL}🟡 Новые поддомены:{C.R}")
        for s in sorted(s_added): print(f"    + {s}")
    if not s_added:
        print(f"  {C.D}Поддомены: без изменений{C.R}")

    f_old = set(f["text"] for f in old.get("findings", []))
    f_new = set(f["text"] for f in new.get("findings", []))
    f_added = f_new - f_old
    f_removed = f_old - f_new
    if f_added:
        print(f"\n  {C.BRED}🔴 Новые уязвимости:{C.R}")
        for f in f_added: print(f"    + {f}")
    if f_removed:
        print(f"\n  {C.BGRN}🟢 Исправлено:{C.R}")
        for f in f_removed: print(f"    - {f}")

# ===========================================================================
# WHOIS
# ===========================================================================
def cmd_whois(args):
    if not args: err("Использование: smap whois <domain/ip>"); return
    target = args[0]

    if not shutil.which("whois"):
        err("Утилита 'whois' не установлена в системе.")
        info("Установите её: sudo apt install whois  (или brew install whois)")
        return

    print(f"\n{C.BGRN}[i]{C.R} Запрос WHOIS для {C.B}{target}{C.R}...\n")
    try:
        res = subprocess.run(["whois", target], capture_output=True, text=True, timeout=15)
        if res.returncode == 0:
            for line in res.stdout.splitlines():
                line = line.strip()
                if not line or line.startswith("%") or line.startswith("#"): continue
                if ":" in line:
                    k, v = line.split(":", 1)
                    print(f"  {C.D}{k.strip():<20}{C.R} {v.strip()}")
                else:
                    print(f"  {C.D}{line}{C.R}")
        else:
            err(f"Ошибка whois (код {res.returncode}): {res.stderr.strip()}")
    except subprocess.TimeoutExpired:
        err("Таймаут запроса whois (15 сек).")
    except Exception as e:
        err(f"Неизвестная ошибка: {e}")

# ===========================================================================
# TARGET PARSING & DNS
# ===========================================================================
def parse_target(s):
    s = s.strip(); explicit = None
    if s.startswith("https://"): explicit = "https"
    elif s.startswith("http://"): explicit = "http"
    if not explicit: s = "http://" + s
    p = urlparse(s); host = (p.hostname or "").strip()
    if not host: raise ValueError("Пустой host")
    try: ipaddress.ip_address(host); is_ip = True
    except ValueError: is_ip = False
    port = p.port or (443 if p.scheme == "https" else 80)
    return p.scheme or "http", host, port, is_ip, explicit

def domain_of(host):
    parts = host.split(".")
    if len(parts) >= 2: return ".".join(parts[-2:])
    return host

def dns_query(host, rtype):
    try: return [str(r).strip().strip('"') for r in dns.resolver.resolve(host, rtype, lifetime=5)]
    except Exception: return []

def resolve(host):
    ips = set()
    for t in ("A", "AAAA"):
        for ip in dns_query(host, t):
            try: ipaddress.ip_address(ip); ips.add(ip)
            except ValueError: pass
    return ips

def ptr(ip):
    try: return socket.gethostbyaddr(ip)[0]
    except Exception: return ""

# ===========================================================================
# SPF / DMARC / DKIM
# ===========================================================================
def dnssec_check(domain):
    try:
        r = dns.resolver.resolve(domain, "DNSKEY", lifetime=5)
        return f"DNSKEY есть ({len(list(r))} ключей)"
    except dns.resolver.NoAnswer: return "нет DNSKEY"
    except dns.resolver.NXDOMAIN: return "NXDOMAIN"
    except Exception: return "?"

def analyze_spf(spf_record):
    if not spf_record: return 0, [], "none", []
    parts = spf_record.lower().split()
    mechs = [p for p in parts if p != "v=spf1"]
    lookups = sum(1 for p in mechs if p.startswith(("include:","a","mx","ptr","exists:","redirect=")))
    policy = "none"
    for p in mechs:
        if p in ("-all","~all","?all","+all"): policy = p[1:]
    warns = []
    if lookups > 10: warns.append(f"lookups {lookups} > 10")
    if "+all" in mechs: warns.append("+all = разрешено всем")
    if "?all" in mechs: warns.append("?all = neutral")
    if "~all" in mechs: warns.append("~all = softfail")
    return lookups, mechs, policy, warns

def analyze_dmarc(dmarc_record):
    if not dmarc_record: return None
    d = dmarc_record.lower()
    policy = re.search(r"p=(none|quarantine|reject)", d)
    pct = re.search(r"pct=(\d+)", d)
    rua = "rua=" in d
    warns = []
    if policy and policy.group(1) == "none": warns.append("p=none — только мониторинг")
    if pct and pct.group(1) != "100": warns.append(f"pct={pct.group(1)} — не ко всем")
    if not rua: warns.append("нет rua= — отчёты не приходят")
    return {"policy": policy.group(1) if policy else "?", "pct": pct.group(1) if pct else "100",
            "rua": rua, "warnings": warns}

def check_dkim(domain):
    sels = ("default","google","mail","k1","s1","s2","dkim","selector1","selector2")
    return [s for s in sels if dns_query(f"{s}._domainkey.{domain}", "TXT")]

def caa_check(domain):
    try: return [str(x) for x in dns.resolver.resolve(domain, "CAA", lifetime=5)]
    except Exception: return []

# ===========================================================================
# SUBDOMAINS
# ===========================================================================
def _clean(names, domain):
    out = set()
    for n in names:
        n = str(n).strip().lower().lstrip("*.").strip(".")
        if n.endswith(domain) and " " not in n and ".." not in n and "@" not in n: out.add(n)
    return out

def _get_json(url, **kw):
    try:
        r = requests.get(url, timeout=TIMEOUT, headers={"User-Agent": UA}, **kw)
        if r.status_code != 200: return None
        t = r.text.strip()
        if not t.startswith(("[", "{")): return None
        return json.loads(t)
    except Exception: return None

def src_crtsh(d):
    out = set()
    for url in (f"https://crt.sh/?q=%25.{d}&output=json", f"https://crt.sh/?q={d}&output=json"):
        data = _get_json(url)
        if data:
            names = []
            for e in data: names += str(e.get("name_value", "")).splitlines()
            out |= _clean(names, d)
            if out: break
    return out

def src_alienvault(d):
    data = _get_json(f"https://otx.alienvault.com/api/v1/indicators/domain/{d}/passive_dns")
    if not data: return set()
    return _clean([r.get("hostname", "") for r in data.get("passive_dns", [])], d)

def src_anubis(d):
    data = _get_json(f"https://jldc.me/anubis/subdomains/{d}")
    return _clean(data, d) if isinstance(data, list) else set()

def src_rapiddns(d):
    try:
        r = requests.get(f"https://rapiddns.io/subdomain/{d}?full=1", timeout=TIMEOUT, headers={"User-Agent": UA})
        return _clean(re.findall(r"([a-zA-Z0-9_.*-]+\." + re.escape(d) + r")", r.text), d)
    except Exception: return set()

def src_hackertarget(d):
    try:
        r = requests.get(f"https://api.hackertarget.com/hostsearch/?q={d}", timeout=TIMEOUT, headers={"User-Agent": UA})
        if "error" in r.text.lower() or "API count" in r.text: return set()
        return _clean([l.split(",")[0] for l in r.text.splitlines() if "," in l], d)
    except Exception: return set()

def src_urlscan(d):
    data = _get_json(f"https://urlscan.io/api/v1/search/?q=domain:{d}&size=200")
    if not data: return set()
    subs = set()
    for r in data.get("results", []): subs |= _clean([r.get("page", {}).get("domain", "")], d)
    return subs

SOURCES = [("crt.sh",src_crtsh),("alienvault",src_alienvault),("anubis",src_anubis),
           ("rapiddns",src_rapiddns),("hackertarget",src_hackertarget),("urlscan.io",src_urlscan)]

def collect_subs(d, quiet=False):
    subs = set()
    if not quiet: print(f"  {C.D}источники:{C.R}")
    with ThreadPoolExecutor(max_workers=6) as ex:
        futs = {n: ex.submit(fn, d) for n, fn in SOURCES}
        for n, fut in futs.items():
            try: got = fut.result(timeout=200) or set()
            except Exception: got = set()
            if not quiet:
                print(f"    {C.D}{n:<14}{C.R} {(C.GRN if got else C.D)}+{len(got)}{C.R}")
            subs |= got
    subs.add(d)
    return subs

# ===========================================================================
# CDN & HTTP
# ===========================================================================
_cf_cache = None
def load_cf():
    global _cf_cache
    if _cf_cache is not None: return _cf_cache
    nets = []
    for url in ("https://www.cloudflare.com/ips-v4", "https://www.cloudflare.com/ips-v6"):
        try:
            r = requests.get(url, timeout=15, headers={"User-Agent": UA})
            for line in r.text.splitlines():
                if line.strip(): nets.append(ipaddress.ip_network(line.strip(), strict=False))
        except Exception: pass
    _cf_cache = nets
    return nets

def ip_in(ip, nets):
    try: a = ipaddress.ip_address(ip)
    except ValueError: return False
    return any(a in n for n in nets)

def detect_cdn(ips, hdrs):
    low = {k.lower() for k in hdrs}; srv = hdrs.get("Server", "").lower()
    if "cf-ray" in low or "cloudflare" in srv: return "Cloudflare"
    if "x-fastly-request-id" in low: return "Fastly"
    if "x-amz-cf-id" in low: return "AWS CloudFront"
    if "x-sucuri-id" in low: return "Sucuri"
    if "x-vercel-id" in low: return "Vercel"
    if "x-akamai" in " ".join(low): return "Akamai"
    return None

def http_probe(host, port, schemes=("https", "http")):
    for sch in schemes:
        url = f"{sch}://{host}:{port}/" if port not in (80, 443) else f"{sch}://{host}/"
        try:
            r = requests.get(url, timeout=15, verify=False, headers={"User-Agent": UA}, allow_redirects=True)
            final = urlparse(r.url); fsch = final.scheme
            fport = final.port or (443 if fsch == "https" else 80)
            return r.status_code, dict(r.headers), fsch, fport, r.text[:15000], r.url
        except Exception: continue
    return None, {}, None, None, "", None

def tls_info(host, port=443):
    try:
        ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
        with socket.create_connection((host, port), timeout=10) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as ss:
                cert = ss.getpeercert(); version = ss.version(); cipher = ss.cipher()
                if not cert: return {}
                issuer = dict(x[0] for x in cert.get("issuer", []))
                subject = dict(x[0] for x in cert.get("subject", []))
                return {
                    "issuer": f"{issuer.get('organizationName','?')} ({issuer.get('commonName','?')})",
                    "subject": subject.get("commonName", "?"),
                    "not_before": cert.get("notBefore"), "not_after": cert.get("notAfter"),
                    "san": [v for k, v in cert.get("subjectAltName", []) if k == "DNS"],
                    "version": version, "cipher": cipher[0] if cipher else "?",
                }
    except Exception: return {}

def murmur3_32(data, seed=0):
    c1, c2 = 0xcc9e2d51, 0x1b873593
    length = len(data); h1 = seed; rounded = length & ~3
    for i in range(0, rounded, 4):
        k1 = ((data[i] & 0xff) | ((data[i+1] & 0xff) << 8) | ((data[i+2] & 0xff) << 16) | (data[i+3] << 24))
        k1 = (k1 * c1) & 0xffffffff; k1 = ((k1 << 15) | (k1 >> 17)) & 0xffffffff; k1 = (k1 * c2) & 0xffffffff
        h1 ^= k1; h1 = ((h1 << 13) | (h1 >> 19)) & 0xffffffff; h1 = (h1 * 5 + 0xe6546b64) & 0xffffffff
    k1 = 0; tail = length & 3
    if tail >= 3: k1 ^= (data[rounded+2] & 0xff) << 16
    if tail >= 2: k1 ^= (data[rounded+1] & 0xff) << 8
    if tail >= 1:
        k1 ^= data[rounded] & 0xff; k1 = (k1 * c1) & 0xffffffff
        k1 = ((k1 << 15) | (k1 >> 17)) & 0xffffffff; k1 = (k1 * c2) & 0xffffffff; h1 ^= k1
    h1 ^= length; h1 ^= h1 >> 16; h1 = (h1 * 0x85ebca6b) & 0xffffffff
    h1 ^= h1 >> 13; h1 = (h1 * 0xc2b2ae35) & 0xffffffff; h1 ^= h1 >> 16
    return h1 - 0x100000000 if h1 >= 0x80000000 else h1

def favicon_hash(host, port, scheme):
    base = f"{scheme}://{host}:{port}" if port not in (80, 443) else f"{scheme}://{host}"
    for path in ("/favicon.ico", "/icon.png", "/apple-touch-icon.png", "/favicon.png"):
        try:
            r = requests.get(base + path, timeout=10, verify=False, headers={"User-Agent": UA})
            if r.status_code == 200 and r.content: return murmur3_32(base64.encodebytes(r.content))
        except Exception: pass
    return None

def http_methods(url):
    try:
        r = requests.options(url, timeout=10, verify=False, headers={"User-Agent": UA})
        a = r.headers.get("Allow") or r.headers.get("allow") or ""
        return [m.strip().upper() for m in a.split(",") if m.strip()]
    except Exception: return []

def cors_check(url):
    try:
        r = requests.get(url, timeout=10, verify=False, headers={"User-Agent": UA, "Origin": "https://evil.example"})
        return (r.headers.get("Access-Control-Allow-Origin", ""),
                r.headers.get("Access-Control-Allow-Credentials", ""))
    except Exception: return "", ""

def analyze_cookies(hdrs):
    raw = hdrs.get("Set-Cookie", hdrs.get("set-cookie", ""))
    if not raw: return []
    out = []
    for line in re.split(r",(?=[^;]+?)", raw):
        parts = [p.strip() for p in line.split(";")]
        if not parts or "=" not in parts[0]: continue
        name = parts[0].split("=")[0].strip()
        flags = {p.lower(): True for p in parts[1:]}
        out.append({"name": name, "secure": "secure" in flags,
                    "httponly": "httponly" in flags, "samesite": "samesite" in flags})
    return out

def nextjs_info(hdrs, body):
    info = {}; low = {k.lower(): v for k, v in hdrs.items()}
    if any(k.startswith("x-nextjs") for k in low):
        info["detected"] = True
        for k in ("x-nextjs-cache","x-nextjs-prerender","x-nextjs-stale-time","x-powered-by"):
            if k in low: info[k] = low[k]
    m = re.search(r'"buildId":"([^"]+)"', body or "")
    if m: info["buildId"] = m.group(1)
    return info

# ===========================================================================
# FILES & PORTS
# ===========================================================================
FILE_PATHS = [
    ".well-known/security.txt","robots.txt","sitemap.xml",
    ".git/config",".git/HEAD",".env",".env.local",".env.production",
    "server-status","phpinfo.php",".htaccess","web.config",
    "backup.zip","backup.tar.gz","backup.sql","db.sql","dump.sql",
    "wp-config.php.bak","config.php.bak","config.json","package.json",
    "docker-compose.yml","Dockerfile",".DS_Store",
]
DANGEROUS_FILES = {
    ".git/config",".git/HEAD",".env",".env.local",".env.production",
    "server-status","phpinfo.php","backup.zip","backup.tar.gz",
    "backup.sql","db.sql","dump.sql","wp-config.php.bak","config.php.bak",
    "docker-compose.yml",".DS_Store",
}

def check_files(host, port, scheme):
    base = f"{scheme}://{host}:{port}" if port not in (80, 443) else f"{scheme}://{host}"
    out = {}
    for p in FILE_PATHS:
        try:
            r = requests.get(f"{base}/{p}", timeout=6, verify=False, headers={"User-Agent": UA}, allow_redirects=False)
            out[p] = r.status_code
        except Exception: out[p] = None
    return out

def fetch_text(host, port, scheme, path):
    base = f"{scheme}://{host}:{port}" if port not in (80, 443) else f"{scheme}://{host}"
    try:
        r = requests.get(base + path, timeout=8, verify=False, headers={"User-Agent": UA})
        return r.text if r.status_code == 200 else ""
    except Exception: return ""

PORTS_TO_SCAN = [21,22,23,25,53,80,81,82,110,143,443,445,873,993,995,1433,1521,2049,2222,
    2375,2376,3000,3128,3306,3389,4444,5000,5432,5555,5601,5900,6379,7001,8000,8008,
    8080,8081,8082,8088,8443,8888,9000,9090,9200,9443,10000,11211,27017]

DANGEROUS_PORTS = {
    21:("FTP","plaintext"), 23:("Telnet","CRITICAL — plaintext"),
    135:("RPC","не наружу"), 139:("NetBIOS","не наружу"),
    445:("SMB","CRITICAL — EternalBlue"), 1433:("MSSQL","CRITICAL — БД"),
    1521:("Oracle","CRITICAL — БД"), 2375:("Docker API","CRITICAL — RCE без TLS"),
    2376:("Docker TLS","может быть без auth"), 3306:("MySQL","CRITICAL — БД"),
    3389:("RDP","HIGH — BlueKeep"), 5432:("PostgreSQL","CRITICAL — БД"),
    5900:("VNC","CRITICAL — без пароля"), 6379:("Redis","CRITICAL — RCE"),
    9200:("Elasticsearch","CRITICAL — утечка"), 11211:("Memcached","CRITICAL — DDoS"),
    27017:("MongoDB","CRITICAL — утечка"),
}
WEB_PORTS = (80,81,82,443,3000,5000,8000,8008,8080,8081,8082,8088,8443,8888,9000,10000)

def scan_ports(ip, ports=None, timeout=1.5, workers=40):
    if ports is None: ports = PORTS_TO_SCAN
    def check(p):
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM); s.settimeout(timeout)
        try:
            if s.connect_ex((ip, p)) == 0: return p
        except Exception: pass
        finally:
            try: s.close()
            except Exception: pass
        return None
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return sorted(p for p in ex.map(check, ports) if p)

def grab_banner(ip, port, timeout=2):
    try:
        s = socket.socket(); s.settimeout(timeout); s.connect((ip, port))
        if port in WEB_PORTS or port == 9200 or port == 5601:
            s.sendall(f"GET / HTTP/1.0\r\nHost: {ip}\r\nUser-Agent: {UA}\r\n\r\n".encode())
        data = b""
        try:
            while len(data) < 512:
                c = s.recv(512)
                if not c: break
                data += c
                if b"\r\n" in data: break
        except Exception: pass
        s.close()
        t = data.decode("utf-8", errors="ignore").strip()
        return t.split("\r\n")[0][:120] if t else ""
    except Exception: return ""

def internetdb(ip):
    try:
        r = requests.get(f"https://internetdb.shodan.io/{ip}", timeout=10)
        return r.json() if r.status_code == 200 else None
    except Exception: return None

# ===========================================================================
# FINGERPRINT / ADMIN
# ===========================================================================
ADMIN_SIGS = {
    "cPanel":["cpanel","cpsrvd"], "WHM":["whm"], "Webmin":["webmin"], "Plesk":["plesk"],
    "ISPmanager":["ispmanager"], "DirectAdmin":["directadmin"], "phpMyAdmin":["phpmyadmin"],
    "Adminer":["adminer"], "Grafana":["grafana"], "Kibana":["kibana"], "Jenkins":["jenkins"],
    "Portainer":["portainer"], "Jupyter":["jupyter"], "Tomcat":["tomcat manager"],
    "RouterOS":["routeros","mikrotik"], "GoAhead":["goahead"],
    "WordPress":["wp-login","wp-admin"], "Django":["django administration"],
}

def extract_title(html):
    m = re.search(r"<title[^>]*>(.*?)</title>", html or "", re.IGNORECASE|re.DOTALL)
    return m.group(1).strip()[:120] if m else ""

def detect_admin(hdrs, body):
    blob = " ".join([body.lower()] + [str(v).lower() for v in hdrs.values()])
    title = extract_title(body).lower()
    for name, sigs in ADMIN_SIGS.items():
        if any(s in blob or s in title for s in sigs): return name
    return None

def fingerprint(hdrs, body=""):
    low = {k.lower(): v for k, v in hdrs.items()}; fw = []
    if any(k.startswith("x-nextjs") for k in low): fw.append("Next.js")
    if "x-powered-by" in low: fw.append(f"PHP/{low['x-powered-by']}")
    if "x-aspnet-version" in low: fw.append("ASP.NET")
    if any("laravel_session" in k for k in low): fw.append("Laravel")
    if any("csrftoken" in k for k in low): fw.append("Django")
    srv = low.get("server","").lower()
    for t in ("nginx","apache","caddy","iis","litespeed","openresty"):
        if t in srv: fw.append(t)
    bl = (body or "").lower()
    if "__next_data__" in bl: fw.append("Next.js")
    if "wp-content" in bl: fw.append("WordPress")
    if "drupal" in bl: fw.append("Drupal")
    if "joomla" in bl: fw.append("Joomla")
    return fw or ["?"]

SEC_HEADERS = {
    "Strict-Transport-Security":"HSTS", "Content-Security-Policy":"CSP",
    "X-Frame-Options":"anti-clickjack", "X-Content-Type-Options":"nosniff",
    "Referrer-Policy":"referrer", "Permissions-Policy":"permissions",
    "Cross-Origin-Opener-Policy":"COOP", "Cross-Origin-Resource-Policy":"CORP",
    "Cross-Origin-Embedder-Policy":"COEP",
}

# ===========================================================================
# MAIN SCAN
# ===========================================================================
ALL_SECTIONS = {"subs","ip","dns","web","tls","favicon","ports","internetdb","files","risk","valuable"}

def run_scan(target_str, sections=None, opts=None, quiet=False):
    opts = opts or {}
    sections = set(sections or ALL_SECTIONS)
    results = {"target": target_str, "timestamp": datetime.now().isoformat()}

    try: scheme, host, port, is_ip, explicit = parse_target(target_str)
    except Exception as e:
        err(f"Не понял цель: {e}"); return results

    started = datetime.now(); mode = "IP" if is_ip else "DOMAIN"
    results.update({"host": host, "port": port, "mode": mode, "is_ip": is_ip})

    if not quiet:
        print(f"\n{C.B}{C.BGRN}╔{'═'*68}╗{C.R}")
        print(f"{C.B}{C.BGRN}║{C.R} {C.B}TARGET:{C.R} {target_str[:56]:<56} {C.BGRN}║{C.R}")
        print(f"{C.B}{C.BGRN}║{C.R} {C.B}MODE:{C.R}   {mode:<56} {C.BGRN}║{C.R}")
        print(f"{C.B}{C.BGRN}║{C.R} {C.B}HOST:{C.R}   {host:<10} port: {port:<6} scheme: {(explicit or 'auto'):<20} {C.BGRN}║{C.R}")
        print(f"{C.B}{C.BGRN}║{C.R} {C.B}START:{C.R}  {started.strftime('%Y-%m-%d %H:%M:%S'):<56} {C.BGRN}║{C.R}")
        print(f"{C.B}{C.BGRN}╚{'═'*68}╝{C.R}")

    findings = []
    def add(sev, color, text, hint=""):
        findings.append({"severity": sev, "color": color, "text": text, "hint": hint})

    ips = {host} if is_ip else resolve(host)
    if not ips:
        err("Домен не резолвится"); return results
    results["ips"] = sorted(ips)

    schemes = [explicit] if explicit else ["https", "http"]
    status, hdrs, used_scheme, final_port, body, final_url = http_probe(host, port, schemes)
    cdn = detect_cdn(ips, hdrs) if status else None
    results["cdn"] = cdn
    results["http"] = {"status": status, "scheme": used_scheme, "url": final_url}

    if not quiet and status:
        print(f"\n{C.BGRN}[i]{C.R} Отвечает: {final_url} — HTTP {status}")
        if cdn: print(f"{C.BGRN}[i]{C.R} CDN: {C.YEL}{cdn}{C.R}")
        else: print(f"{C.BGRN}[i]{C.R} CDN: {C.BRED}НЕ обнаружен{C.R}")
    elif not quiet:
        err("HTTP/HTTPS не отвечают")

    subs = {host}
    if "subs" in sections and not is_ip:
        if not quiet: sec("1. ПОДДОМЕНЫ")
        subs = collect_subs(domain_of(host), quiet)
        if not quiet: print(f"  {C.GRN}Всего хостов: {len(subs)}{C.R}")
        results["subdomains"] = sorted(subs)

    if "ip" in sections:
        if not quiet: sec("2. IP-АДРЕСА И PTR")
        cf_nets = load_cf()
        host_ips = {host: ips} if is_ip else {}
        if not is_ip:
            with ThreadPoolExecutor(max_workers=20) as ex:
                for h, ih in ex.map(lambda h: (h, resolve(h)), subs): host_ips[h] = ih
        all_ips, cf_ips, noncf_ips = set(), set(), set()
        for h, ih in sorted(host_ips.items()):
            if not ih:
                if not quiet: li(f"{h:<40} (не резолвится)", C.D)
                continue
            tags = []
            for ip in sorted(ih):
                all_ips.add(ip); p = ptr(ip)
                tag = f"{C.YEL}{ip}{C.R}" if ip_in(ip, cf_nets) else f"{C.BRED}{ip}{C.R}"
                if p: tag += f" {C.D}({p}){C.R}"
                tags.append(tag)
                (cf_ips if ip_in(ip, cf_nets) else noncf_ips).add(ip)
            if not quiet: print(f"  {C.B}{h:<34}{C.R} {', '.join(tags)}")
        if not is_ip and not quiet:
            print(f"\n  {C.D}IP: {len(all_ips)} | CF: {C.YEL}{len(cf_ips)}{C.R} | вне CF: {C.BRED}{len(noncf_ips)}{C.R}")
        results["all_ips"] = sorted(all_ips)
        results["noncf_ips"] = sorted(noncf_ips)
    else:
        all_ips = set(ips); noncf_ips = set(); cf_nets = load_cf()

    spf_record = dmarc_record = ""
    if "dns" in sections and not is_ip:
        if not quiet: sec("3. DNS: MX / NS / SPF / DMARC / DKIM")
        mx = dns_query(host, "MX"); ns = dns_query(host, "NS"); txt = dns_query(host, "TXT")
        spf_list = [t for t in txt if t.lower().startswith("v=spf1")]
        spf_record = spf_list[0] if spf_list else ""

        if not quiet:
            for m in mx: li(f"{C.CYN}MX{C.R}    {m}")
            if not mx: li("MX (нет)", C.D)
            for n in ns: li(f"{C.CYN}NS{C.R}    {n}")

        lookups, mechs, policy, warns = analyze_spf(spf_record)
        if not quiet:
            if spf_record:
                li(f"{C.CYN}SPF{C.R}   {spf_record}")
                li(f"lookups: {lookups}/10 | policy: {policy}", C.D)
                for w in warns: li(f"⚠  {w}", C.BYEL)
            else: li("SPF (нет)", C.BRED)

        dmarc_list = dns_query(f"_dmarc.{host}", "TXT")
        dmarc_record = dmarc_list[0] if dmarc_list else ""
        dm = analyze_dmarc(dmarc_record)
        if not quiet:
            if dmarc_record:
                li(f"{C.CYN}DMARC{C.R} {dmarc_record}")
                for w in dm["warnings"]: li(f"⚠  {w}", C.BYEL)
            else: li("DMARC (нет)", C.BRED)

            dkim = check_dkim(host)
            if dkim: li(f"{C.CYN}DKIM{C.R}  селекторы: {', '.join(dkim)}", C.GRN)
            else: li("DKIM   (не найден)", C.D)

            caa = caa_check(host)
            if caa:
                for c in caa: li(f"{C.CYN}CAA{C.R}   {c}")
            else: li("CAA    (нет)", C.D)
            li(f"{C.CYN}DNSSEC{C.R} {dnssec_check(host)}")
            for t in txt:
                if not t.startswith("v=spf1"): li(f"TXT    {t}", C.D)

        results["dns"] = {"mx": mx, "ns": ns, "spf": spf_record, "dmarc": dmarc_record,
                          "dkim": dkim if 'dkim' in locals() else [], "caa": caa if 'caa' in locals() else [], "txt": txt}

    admin = None; cookies = []; allow_methods = []; cors_acao = cors_acac = ""
    if "web" in sections:
        if not quiet: sec("4. HTTP-ЗАГОЛОВКИ, ФРЕЙМВОРК, КУКИ")
        if status:
            title = extract_title(body)
            fw = fingerprint(hdrs, body)
            admin = detect_admin(hdrs, body)

            if not quiet:
                kv("HTTP", f"{status} ({used_scheme})")
                kv("Server", hdrs.get("Server", hdrs.get("server", "—")))
                if title: kv("Title", title, C.BCYN)
                kv("Framework", ", ".join(fw), C.BCYN)
                if admin: li(f"⚠  АДМИН-ПАНЕЛЬ: {admin}", C.BRED)

            low = {k.lower(): v for k, v in hdrs.items()}
            found = [lbl for h, lbl in SEC_HEADERS.items() if h.lower() in low]
            missing = [lbl for h, lbl in SEC_HEADERS.items() if h.lower() not in low]

            if not quiet:
                kv("Security", ", ".join(found) or "—", C.GRN if len(found) >= 5 else C.YEL)
                if missing: kv("Missing", ", ".join(missing), C.BRED)

            cookies = analyze_cookies(hdrs)
            if not quiet and cookies:
                li("Cookies:", C.D)
                for c in cookies:
                    flags = []
                    if not c["secure"]: flags.append("без Secure")
                    if not c["httponly"]: flags.append("без HttpOnly")
                    if not c["samesite"]: flags.append("без SameSite")
                    li(f"{c['name']}: {', '.join(flags) if flags else 'все флаги'}",
                       C.BRED if flags else C.GRN, 4)
            elif not quiet: li("Cookies: нет", C.D)

            base_url = final_url or f"{used_scheme}://{host}"
            allow_methods = http_methods(base_url)
            if not quiet and allow_methods:
                dang = [m for m in allow_methods if m in ("PUT","DELETE","TRACE","CONNECT","PATCH")]
                li(f"HTTP-методы: {', '.join(allow_methods)}", C.BRED if dang else C.D)
                if dang: add(1, C.BRED, f"🟠 Опасные методы: {', '.join(dang)}", "запретить")

            cors_acao, cors_acac = cors_check(base_url)
            if not quiet and cors_acao:
                col = C.BRED if cors_acao == "*" and cors_acac.lower() == "true" else C.YEL if cors_acao == "*" else C.D
                li(f"CORS: {cors_acao}", col)
                if cors_acac: li(f"CORS: credentials: {cors_acac}", col, 4)

            if cors_acao == "*" and cors_acac.lower() == "true":
                add(1, C.BRED, "🔴 CORS: * + credentials", "заменить * на конкретный origin")
            elif cors_acao == "*":
                add(2, C.BYEL, "🟡 CORS: *", "если API с авторизацией — заменить")

            results["web"] = {"status": status, "server": hdrs.get("Server", ""), "frameworks": fw,
                              "security_found": found, "security_missing": missing,
                              "cookies": cookies, "methods": allow_methods,
                              "cors": {"acao": cors_acao, "acac": cors_acac}, "admin": admin}
        elif not quiet:
            li("нет ответа", C.BRED)

    t = {}
    if "tls" in sections:
        if not quiet: sec("5. TLS-СЕРТИФИКАТ")
        tls_port = final_port if (used_scheme == "https" and final_port) else port
        if used_scheme == "https" or tls_port in (443, 8443, 9443):
            t = tls_info(host, tls_port)
            if t:
                if not quiet:
                    kv("Issuer", t.get("issuer", "?"))
                    kv("Subject", t.get("subject", "?"))
                    kv("Valid", f"{t.get('not_before')} → {t.get('not_after')}")
                    kv("TLS", f"{t.get('version','?')} / {t.get('cipher','?')}",
                       C.GRN if (t.get("version") or "").startswith("TLSv1.3") else C.YEL)
                if "TLSv1.2" in (t.get("version") or "") or "TLSv1.1" in (t.get("version") or ""):
                    add(2, C.BYEL, f"🟡 TLS {t['version']} — устарел", "включить TLS 1.3")
                results["tls"] = t
            elif not quiet:
                li("(серт не прочитан)", C.D)
        else:
            if not quiet: li("(HTTPS не используется)", C.D)
            add(1, C.BRED, "🟠 HTTPS не используется", "Let's Encrypt + редирект")

    fh = None
    if "favicon" in sections:
        if not quiet: sec("6. FAVICON HASH")
        fh = favicon_hash(host, final_port or port, used_scheme or scheme) if status else None
        if fh is not None:
            if not quiet:
                kv("mmh3 hash", str(fh), C.BYEL)
                kv("Shodan", f"https://www.shodan.io/search?query=http.favicon.hash:{fh}", C.BCYN)
            results["favicon_hash"] = fh
        elif not quiet: li("(не найден)", C.D)

    open_ports = []
    if "ports" in sections:
        port_target = host if is_ip else (sorted(all_ips)[0] if (not cdn and all_ips) else None)
        if port_target:
            if not quiet:
                sec(f"7. ОТКРЫТЫЕ ПОРТЫ ({port_target})")
                print(f"  {C.D}скан {len(PORTS_TO_SCAN)} портов...{C.R}")
            open_ports = scan_ports(port_target, timeout=opts.get("port_timeout", 1.5))
            results["ports"] = {"target": port_target, "open": open_ports}
            if not quiet:
                if not open_ports:
                    li("ничего (firewall?)", C.GRN)
                else:
                    for p in open_ports:
                        banner = grab_banner(port_target, p); label = ""; col = C.GRN
                        if p in DANGEROUS_PORTS:
                            svc, reason = DANGEROUS_PORTS[p]
                            label = f"  {C.BRED}⚠  {svc} — {reason}{C.R}"; col = C.BRED
                        elif p in WEB_PORTS: label = f"  {C.D}web{C.R}"
                        elif p == 22: label = f"  {C.YEL}SSH{C.R}"
                        print(f"  {col}{p:<6}/tcp open{C.R}  {C.D}{banner[:70]}{C.R}{label}")
        elif cdn and not quiet:
            sec("7. ОТКРЫТЫЕ ПОРТЫ")
            li(f"за CDN ({cdn}) — скан edge бессмыслен", C.D)

    if "internetdb" in sections and all_ips:
        if not quiet: sec("8. SHODAN INTERNETDB")
        idb = {}
        for ip in sorted(all_ips)[:5]:
            db = internetdb(ip)
            if not db:
                if not quiet: li(f"{ip:<20} (нет данных)", C.D)
                continue
            if not quiet:
                ports = ",".join(map(str, db.get("ports", []))) or "—"
                hn = ",".join(db.get("hostnames", [])[:3]) or "—"
                vulns = db.get("vulns", [])
                print(f"  {ip:<20} {C.D}порты:{C.R}{ports:<30} {C.D}имена:{C.R}{hn:<28} "
                      f"{(C.BRED if vulns else C.D)}CVE:{len(vulns)}{C.R}")
                for v in vulns[:5]: li(v, C.BRED, 4)
            idb[ip] = db
        results["internetdb"] = idb

    wk = {}
    if "files" in sections and status:
        if not quiet: sec("9. ПУБЛИЧНЫЕ / ЗАБЫТЫЕ ФАЙЛЫ")
        wk = check_files(host, final_port or port, used_scheme or scheme)
        results["files"] = wk
        if not quiet:
            for p, code in wk.items():
                if code is None: li(f"{p:<24} (не проверено)", C.D)
                elif code == 200:
                    col = C.BRED if p in DANGEROUS_FILES else C.GRN
                    print(f"  {col}{p:<24} 200{C.R}" + (f"  {C.BRED}⚠  УТЕЧКА{C.R}" if p in DANGEROUS_FILES else ""))
                elif code in (401, 403): li(f"{p:<24} {code} (закрыто)", C.YEL)
                elif code == 404: li(f"{p:<24} 404", C.D)
                else: li(f"{p:<24} {code}", C.D)

    if "risk" in sections:
        if not quiet: sec("10. РИСК-СКОР И ОПАСНОСТЬ")
        score = 0; details = []
        def risk(pts, text):
            nonlocal score; score += pts; details.append((pts, text))
        for p in open_ports:
            if p in DANGEROUS_PORTS:
                svc, reason = DANGEROUS_PORTS[p]; risk(15, f"{p}/tcp {svc} — {reason}")
            elif p == 22: risk(5, "22/tcp SSH открыт")
            elif p == 3389: risk(12, "3389/tcp RDP открыт")
        for p, code in wk.items():
            if code == 200 and p in (".git/config",".git/HEAD",".env",".env.local",".env.production"):
                risk(20, f"/{p} — утечка секретов")
            elif code == 200 and p in ("backup.zip","backup.tar.gz","backup.sql","db.sql","dump.sql"):
                risk(20, f"/{p} — бэкап в открытом доступе")
            elif code == 200 and p in ("server-status","phpinfo.php"):
                risk(8, f"/{p} — утечка информации")
        if admin: risk(10, f"Админ-панель {admin} доступна")
        if not is_ip and cdn and noncf_ips: risk(15, f"IP вне CDN: {', '.join(sorted(noncf_ips))}")
        if not is_ip and not cdn: risk(8, "Сайт не за CDN — прямой доступ")
        if not is_ip:
            if not spf_record: risk(8, "Нет SPF")
            elif "+all" in spf_record: risk(15, "SPF +all")
            elif "?all" in spf_record: risk(6, "SPF ?all")
            if not dmarc_record: risk(8, "Нет DMARC")
            else:
                dm = analyze_dmarc(dmarc_record)
                if dm and dm["policy"] == "none": risk(5, "DMARC p=none")
        if not t and status: risk(10, "Нет HTTPS")
        elif t.get("version") == "TLSv1.2": risk(3, "TLS 1.2")
        if status:
            low = {k.lower(): v for k, v in hdrs.items()}
            missing = [lbl for h, lbl in SEC_HEADERS.items() if h.lower() not in low]
            if "CSP" in missing: risk(6, "Нет CSP")
            if "HSTS" in missing and used_scheme == "https": risk(3, "Нет HSTS")
            if "anti-clickjack" in missing: risk(2, "Нет X-Frame-Options")
        for c in cookies:
            if not c["secure"]: risk(3, f"Куки '{c['name']}' без Secure")
            if not c["httponly"]: risk(3, f"Куки '{c['name']}' без HttpOnly")
            if not c["samesite"]: risk(2, f"Куки '{c['name']}' без SameSite")
        if cors_acao == "*" and cors_acac.lower() == "true": risk(15, "CORS * + credentials")
        elif cors_acao == "*": risk(4, "CORS *")
        if allow_methods:
            d = [m for m in allow_methods if m in ("PUT","DELETE","TRACE")]
            if d: risk(5, f"Опасные методы: {', '.join(d)}")
        if not is_ip and not caa_check(host): risk(1, "Нет CAA")

        score = min(100, score)
        if score == 0: col, label = C.BGRN, "ОТЛИЧНО"
        elif score <= 20: col, label = C.GRN, "ХОРОШО"
        elif score <= 45: col, label = C.BYEL, "СРЕДНЕ"
        elif score <= 70: col, label = C.BRED, "ПЛОХО"
        else: col, label = C.BRED, "КРИТИЧНО"

        save_history(target_str, score, label)

        if not quiet:
            bars = int((score / 100) * 20)
            bar = "█" * bars + "░" * (20 - bars)
            print(f"\n  {C.B}РИСК: {col}{score}/100 {C.R}")
            print(f"  {C.B}[{col}{bar}{C.R}{C.B}]{C.R} — {col}{label}{C.R}")

            if details:
                print(f"\n  {C.D}Чем опасно:{C.R}")
                details.sort(key=lambda x: -x[0])
                for pts, text in details:
                    c = C.BRED if pts >= 15 else C.BYEL if pts >= 5 else C.D
                    print(f"    {c}+{pts:<3}{C.R} {text}")

        results["risk"] = {"score": score, "label": label,
                           "details": [{"points": p, "text": t} for p, t in details]}

    if "valuable" in sections:
        if not quiet: sec("11. ЦЕННОЕ (ГЛАВНОЕ)")
        if not findings:
            if not quiet: li("Критичного не найдено", C.BGRN)
        else:
            findings.sort(key=lambda x: x["severity"])
            for f in findings:
                if not quiet:
                    print(f"  {f['color']}{f['text']}{C.R}")
                    if f["hint"]: print(f"     {C.D}→ {f['hint']}{C.R}")
    results["findings"] = findings

    if not quiet:
        print(f"\n{C.D}Scan completed in {(datetime.now()-started).total_seconds():.1f}s{C.R}")
    results["duration_sec"] = round((datetime.now()-started).total_seconds(), 1)
    return results

# ===========================================================================
# UTILS FOR COMMANDS
# ===========================================================================
def _emit(results, opts):
    out = opts.get("output")
    as_json = opts.get("json")
    if as_json or (out and out.endswith(".json")):
        data = json.dumps(results, indent=2, ensure_ascii=False, default=str)
        if out:
            with open(out, "w") as f: f.write(data)
            ok(f"JSON сохранён: {out}")
        else:
            print(data)
    elif out:
        with open(out, "w") as f: f.write(str(results))
        ok(f"Сохранено: {out}")

def _common_opts(args):
    opts = {"json": False, "output": None, "no_color": False, "verbose": False,
            "port_timeout": 1.5, "only": None, "skip": None}
    positional = []
    i = 0
    while i < len(args):
        a = args[i]
        if a in ("-o","--output") and i+1 < len(args):
            opts["output"] = args[i+1]; i += 2
        elif a == "--json": opts["json"] = True; i += 1
        elif a == "--no-color": opts["no_color"] = True; i += 1
        elif a in ("-v","--verbose"): opts["verbose"] = True; i += 1
        elif a in ("-t","--timeout") and i+1 < len(args):
            try: opts["port_timeout"] = float(args[i+1])
            except Exception: pass
            i += 2
        elif a == "--only" and i+1 < len(args):
            opts["only"] = set(args[i+1].split(",")); i += 2
        elif a == "--skip" and i+1 < len(args):
            opts["skip"] = set(args[i+1].split(",")); i += 2
        else:
            positional.append(a); i += 1
    if opts["no_color"]: disable_color()
    return opts, positional

def _sections_from(opts, default):
    if opts["only"]: return opts["only"] & default
    if opts["skip"]: return default - opts["skip"]
    return default

# ===========================================================================
# COMMANDS WRAPPERS
# ===========================================================================
def cmd_scan(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите цель: smap scan <target>"); return
    secs = _sections_from(opts, ALL_SECTIONS)
    results = run_scan(pos[0], sections=secs, opts=opts)
    _emit(results, opts)

def cmd_quick(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите цель: smap quick <target>"); return
    quick = {"ip","web","tls","risk","valuable"}
    secs = _sections_from(opts, quick)
    results = run_scan(pos[0], sections=secs, opts=opts)
    _emit(results, opts)

def cmd_critical(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите цель: smap critical <target>"); return

    results = run_scan(pos[0], sections=ALL_SECTIONS, opts=opts, quiet=True)
    findings = results.get("findings", [])
    crit = [f for f in findings if f["severity"] in (0, 1)]

    clear_screen()
    print(BANNER.format(ver=VERSION, author=AUTHOR, year=YEAR))

    print(f"\n{C.BGRN}╔{'═'*68}╗{C.R}")
    print(f"{C.BGRN}║{C.R} {C.B}КРИТИЧЕСКИЕ УЯЗВИМОСТИ: {pos[0]:<42} {C.BGRN}║{C.R}")
    print(f"{C.BGRN}╚{'═'*68}╝{C.R}")

    if not crit:
        ok("Критических и высоких угроз не найдено. Хорошая работа!")
    else:
        print(f"\n  {C.BRED}Обнаружено {len(crit)} критических проблем:{C.R}")
        for f in crit:
            print(f"\n  {f['color']}{f['text']}{C.R}")
            if f['hint']: print(f"     {C.D}→ {f['hint']}{C.R}")

    risk = results.get("risk", {})
    if risk:
        score = risk.get("score", 0)
        col = C.BRED if score > 45 else C.BYEL if score > 20 else C.GRN
        print(f"\n  {C.B}ОБЩИЙ РИСК: {col}{score}/100 ({risk.get('label')}){C.R}\n")

    _emit(results, opts)

def cmd_clear(args):
    clear_screen()
    print(BANNER.format(ver=VERSION, author=AUTHOR, year=YEAR))

def cmd_dns(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите домен: smap dns <domain>"); return
    results = run_scan(pos[0], sections={"ip","dns"}, opts=opts)
    _emit(results, opts)

def cmd_web(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите цель: smap web <target>"); return
    results = run_scan(pos[0], sections={"ip","web","tls"}, opts=opts)
    _emit(results, opts)

def cmd_ports(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите цель: smap ports <target>"); return
    results = run_scan(pos[0], sections={"ip","ports","risk"}, opts=opts)
    _emit(results, opts)

def cmd_subs(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите домен: smap subs <domain>"); return
    results = run_scan(pos[0], sections={"subs","ip"}, opts=opts)
    _emit(results, opts)

def cmd_version(args):
    print(BANNER.format(ver=VERSION, author=AUTHOR, year=YEAR))
    print(f"  {C.D}{TOOL} {VERSION}  ·  {AUTHOR} (c) {YEAR}{C.R}\n")

def cmd_help(args):
    print(BANNER.format(ver=VERSION, author=AUTHOR, year=YEAR))
    print(f"{C.B}USAGE{C.R}")
    print(f"  {TOOL} <command> [options] <target>\n")
    print(f"  {TOOL} <target>            — полный скан (по умолчанию)\n")
    print(f"{C.B}COMMANDS{C.R}")
    cmds = [
        ("scan <target>", "Полный скан (все секции)"),
        ("critical <target>", "ТОЛЬКО критичные угрозы"),
        ("quick <target>", "Быстрый: IP + web + tls + риск"),
        ("report <target>", "Сгенерировать Markdown отчет"),
        ("diff <old.json> <new.json>", "Сравнить два скана (JSON)"),
        ("dns <domain>", "DNS: MX/NS/SPF/DMARC/DKIM/CAA/DNSSEC"),
        ("web <target>", "HTTP: заголовки, куки, CORS, методы, TLS"),
        ("ports <target>", "Скан портов + риск"),
        ("subs <domain>", "Только поддомены"),
        ("whois <target>", "WHOIS информация"),
        ("history", "Показать историю сканирований"),
        ("clear", "Очистить экран (оставить логотип)"),
        ("help", "Показать помощь"),
        ("version", "Версия и баннер"),
    ]
    for c, d in cmds:
        print(f"  {C.BGRN}{c:<28}{C.R} {d}")
    print(f"\n{C.B}OPTIONS{C.R}")
    options = [
        ("-o, --output FILE", "Сохранить результат в файл (.json → JSON)"),
        ("--json", "Вывод в JSON"),
        ("--no-color", "Отключить цвета"),
        ("-v, --verbose", "Подробнее"),
        ("-t, --timeout N", "Таймаут портов (сек, по умолч. 1.5)"),
        ("--only s1,s2", "Только указанные секции"),
        ("--skip s1,s2", "Исключить секции"),
        ("-h, --help", "Помощь"),
    ]
    for o, d in options:
        print(f"  {C.CYN}{o:<28}{C.R} {d}")
    print(f"\n{C.D}{AUTHOR} (c) {YEAR}  ·  ТОЛЬКО для своих целей{C.R}\n")

def cmd_report(args):
    opts, pos = _common_opts(args)
    if not pos: err("Укажите цель: smap report <target>"); return

    info("Запускаю полный скан для отчета...")
    results = run_scan(pos[0], sections=ALL_SECTIONS, opts=opts, quiet=True)

    out = opts.get("output") or f"smap_report_{pos[0].replace('://','_').replace('/','_')}.md"

    risk = results.get("risk", {})
    score = risk.get("score", 0)
    label = risk.get("label", "?")
    cdn = results.get("cdn") or "Нет"

    md = []
    md.append(f"# smap Отчет: {pos[0]}")
    md.append(f"**Дата:** {results.get('timestamp', '')[:19].replace('T', ' ')}")
    md.append(f"**Оценка риска:** {score}/100 ({label})\n")

    md.append("## 📌 Общая информация")
    md.append(f"- **Хост:** `{results.get('host')}`")
    md.append(f"- **IP:** `{', '.join(results.get('all_ips', []))}`")
    md.append(f"- **CDN:** {cdn}")
    md.append(f"- **Сервер:** `{results.get('web', {}).get('server', '?')}`\n")

    if results.get("ports", {}).get("open"):
        md.append("## 🔓 Открытые порты")
        md.append("| Порт | Сервис | Статус |")
        md.append("|------|--------|--------|")
        for p in results["ports"]["open"]:
            svc = DANGEROUS_PORTS.get(p, ("unknown", ""))[0]
            status = "⚠️ ОПАСНО" if p in DANGEROUS_PORTS else "OK"
            md.append(f"| {p} | {svc} | {status} |")
        md.append("")

    if results.get("subdomains"):
        md.append("## 🌐 Поддомены")
        for s in results["subdomains"]:
            md.append(f"- `{s}`")
        md.append("")

    md.append("## 🚨 Уязвимости и проблемы")
    if not results.get("findings"):
        md.append("_Критических проблем не обнаружено._")
    else:
        for f in results["findings"]:
            sev = "🔴 CRITICAL" if f["severity"] == 0 else "🟠 HIGH" if f["severity"] == 1 else "🟡 MEDIUM"
            md.append(f"### {sev}: {f['text']}")
            if f["hint"]: md.append(f"> **Решение:** {f['hint']}")
            md.append("")

    if results.get("risk", {}).get("details"):
        md.append("## 📊 Детали риска")
        for d in results["risk"]["details"]:
            md.append(f"- **+{d['points']}** {d['text']}")

    with open(out, "w", encoding="utf-8") as f:
        f.write("\n".join(md))
    ok(f"Markdown отчет сохранен: {out}")

COMMANDS = {
    "scan": cmd_scan, "critical": cmd_critical, "quick": cmd_quick,
    "dns": cmd_dns, "web": cmd_web, "ports": cmd_ports, "subs": cmd_subs,
    "history": cmd_history, "clear": cmd_clear,
    "report": cmd_report, "diff": cmd_diff, "whois": cmd_whois
}

# ===========================================================================
# MAIN
# ===========================================================================
def interactive():
    clear_screen()
    print(BANNER.format(ver=VERSION, author=AUTHOR, year=YEAR))
    print(f"{C.D}Введите 'help' для списка команд или цель для полного скана.{C.R}")
    while True:
        try:
            s = input(f"\n{C.BGRN}smap:~#{C.R} ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nПока."); return
        if not s: continue
        if s in ("exit","quit","q"): print("Пока."); return

        parts = s.split()
        try:
            if parts[0] in COMMANDS:
                COMMANDS[parts[0]](parts[1:])
            elif parts[0] in ("help","-h","--help"):
                cmd_help([])
            elif parts[0] in ("version","-v","--version"):
                cmd_version([])
            else:
                cmd_scan(parts)
        except Exception as e:
            err(f"Ошибка выполнения: {e}")

def main():
    args = sys.argv[1:]
    if not args:
        interactive(); return
    if args[0] in ("-h","--help","help"):
        cmd_help(args[1:]); return
    if args[0] in ("-v","--version","version"):
        cmd_version(args[1:]); return
    if args[0] in COMMANDS:
        COMMANDS[args[0]](args[1:]); return
    # Первый аргумент — цель, дефолтный scan
    cmd_scan(args)

if __name__ == "__main__":
    try: main()
    except KeyboardInterrupt:
        print(f"\n{C.YEL}[!] Прервано{C.R}"); sys.exit(130)
    except Exception as e:
        print(f"\n{C.BRED}[!] Ошибка: {e}{C.R}"); sys.exit(1)
