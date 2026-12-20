"""Mesaj kanali: iMessage ya da Telegram. Ayni anda TEK kanal etkindir (config.json: channel.active).

Telegram tarafi:
- Gelen mesaji resmi eklenti (plugin:telegram@claude-plugins-official) dispatcher oturumuna tasir.
- Bildirimi Jarvis kendisi Bot API ile yollar (LLM'siz). Bot kendi gonderdigini geri almaz: cift mesaj olmaz.
- Telegram bir token icin tek dinleyiciye izin verir ve gecmis tutmaz. Bu yuzden onay kodu, eklentinin dispatcher
  oturum kaydina yazdigi kanal satirlarindan okunur (yapisal alan: origin.kind == "channel"). Arac ciktisi icindeki
  benzer metin sayilmaz.
- Token yalniz ~/.jarvis/telegram/.env dosyasinda durur (0600). Hicbir yere kopyalanmaz, arayuze geri donmez.
"""
import json
import os
import re
import urllib.error
import urllib.request
import uuid

from . import core

PLUGIN = {"imessage": "plugin:imessage@claude-plugins-official", "telegram": "plugin:telegram@claude-plugins-official"}
TG_SERVER = "plugin:telegram:telegram"
TOKEN_RE = re.compile(r"^\d{6,12}:[A-Za-z0-9_-]{30,60}$")
OWNER_RE = re.compile(r"^\d{4,15}$")
TAG_RE = re.compile(r'^<channel source="plugin:telegram:telegram"((?: [a-z_0-9]+="[^"<>]*")*)>(.*)</channel>\s*$', re.S)
ATTR_RE = re.compile(r' ([a-z_0-9]+)="([^"<>]*)"')
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def tg_dir():
    """Eklentinin durum klasoru Jarvis'in kendi evindedir, varsayilan yerde (~/.claude/channels/telegram) DEGIL.
    Eklenti token'i buldugu her oturumda botu dinlemeye baslar ve onceki dinleyiciyi kapatir. Token varsayilan yerde
    dursaydi kullanicinin actigi baska bir Claude oturumu botu dispatcher'in elinden alirdi. Yolu yalniz dispatcher bilir
    (TELEGRAM_STATE_DIR), diger oturumlar token bulamaz ve eklenti kendiliginden kapanir."""
    return os.environ.get("JARVIS_TG_DIR") or core.p("telegram")


def _api():
    return os.environ.get("JARVIS_TG_API") or "https://api.telegram.org"


def active():
    c = core.config().get("channel")
    return "telegram" if isinstance(c, dict) and c.get("active") == "telegram" else "imessage"


def label(name=None):
    return "Telegram" if (name or active()) == "telegram" else "iMessage"


# ------------------------------------------------------------------ token ve sahip

def tg_token():
    try:
        for line in open(os.path.join(tg_dir(), ".env"), encoding="utf-8"):
            if line.startswith("TELEGRAM_BOT_TOKEN="):
                v = line.split("=", 1)[1].strip().strip("\"'")
                return v if TOKEN_RE.match(v) else ""
    except OSError:
        pass
    return ""


def tg_owner():
    data = core.read_json(core.p("security", "self.json"), None)
    v = data.get("telegram_owner") if isinstance(data, dict) else None
    return v if isinstance(v, str) and OWNER_RE.match(v) else ""


def _scrub(text, token):
    return str(text).replace(token, "***")[:160] if token else str(text)[:160]


def tg_call(method, params=None, files=None, token=None, timeout=20):
    """Bot API cagrisi. Donus: (tamam_mi, sonuc ya da hata metni). Hata metninde token gecmez."""
    token = token or tg_token()
    if not token:
        return False, "token yok"
    url = "%s/bot%s/%s" % (_api(), token, method)
    try:
        if files:
            boundary = uuid.uuid4().hex
            parts = []
            for k, v in (params or {}).items():
                parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n" % (boundary, k, v)).encode("utf-8"))
            for k, path in files.items():
                name = os.path.basename(path).replace('"', "")
                parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"; filename=\"%s\"\r\n"
                              "Content-Type: application/octet-stream\r\n\r\n" % (boundary, k, name)).encode("utf-8"))
                with open(path, "rb") as f:
                    parts.append(f.read())
                parts.append(b"\r\n")
            parts.append(("--%s--\r\n" % boundary).encode("utf-8"))
            req = urllib.request.Request(url, data=b"".join(parts),
                                         headers={"Content-Type": "multipart/form-data; boundary=%s" % boundary})
        else:
            req = urllib.request.Request(url, data=json.dumps(params or {}).encode("utf-8"),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as res:
            data = json.loads(res.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            data = json.loads(e.read().decode("utf-8"))
        except Exception:  # noqa: BLE001
            return False, "HTTP %d" % e.code
    except Exception as e:  # noqa: BLE001
        return False, _scrub(type(e).__name__ + ": " + str(getattr(e, "reason", "")), token)
    if isinstance(data, dict) and data.get("ok"):
        return True, data.get("result")
    return False, _scrub((data or {}).get("description", "bilinmeyen hata") if isinstance(data, dict) else "bozuk cevap", token)


def tg_me(token=None):
    ok, res = tg_call("getMe", token=token, timeout=10)
    return (True, {"username": res.get("username", ""), "name": res.get("first_name", "")}) if ok and isinstance(res, dict) else (False, res)


LABEL_RE = re.compile(r"^((?:[-•] )?)([A-ZÇĞİÖŞÜ][^:<>\n]{1,30}):(?=\s|$)")


def tg_html(text):
    """Duz bildirim metnini Telegram'in HTML bicimine cevirir: gozle taranabilsin diye (kullanici, 20 Aralik).
    Ilk satir kalin baslik olur. `**kalin**` ve satir basindaki `Etiket:` kalinlasir, madde imi noktaya doner,
    SORU ve UYARI satirlari isaretlenir, tek basina duran 6 haneli onay kodu dokununca kopyalanan koda doner.
    Telegram yazi rengi desteklemez: renk yerine kalin, egik, kod ve alinti kullanilir."""
    import html as _html
    out, first = [], True
    for raw in text.split("\n"):
        line = _html.escape(raw, quote=False)
        if not line.strip():
            out.append("")
            continue
        if first:
            first = False
            m = re.match(r"^\[JARVIS\]\s*(.*)$", line)
            head = m.group(1) if m else line
            out.append("<b>%s</b>" % re.sub(r"\*\*(.+?)\*\*", r"\1", head))
            continue
        if re.match(r"^\d{6}$", line.strip()):
            out.append("<code>%s</code>" % line.strip())
            continue
        line = re.sub(r"^(\s*)[-*] ", r"\1• ", line)
        line = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", line)
        line = re.sub(r"`([^`\n]+)`", r"<code>\1</code>", line)
        if re.match(r"^(• )?SORU:", line):
            line = "❓ <b>" + line + "</b>"
        elif re.match(r"^(• )?UYARI:", line):
            line = "⚠️ <b>" + line + "</b>"
        elif "<b>" not in line[:6]:
            line = LABEL_RE.sub(r"\1<b>\2:</b>", line, count=1)
        if re.match(r"^\(.*\)$", line):
            line = "<i>%s</i>" % line
        out.append(line)
    return "\n".join(out)


def _chunks(text, limit=3500):
    """Satir sinirindan boler: bicim etiketi ortadan kesilmesin."""
    parts, cur = [], ""
    for line in text.split("\n"):
        while len(line) > limit:
            parts.append(line[:limit])
            line = line[limit:]
        if cur and len(cur) + 1 + len(line) > limit:
            parts.append(cur)
            cur = line
        else:
            cur = (cur + "\n" + line) if cur else line
    return parts + ([cur] if cur else [])


def tg_send(text, silent=False):
    """silent: mesaj gelir ama telefon ses ve titresimle haber vermez (Bot API disable_notification)."""
    owner = tg_owner()
    if not owner:
        return False, "Telegram sahibi tanimli degil"
    last = (True, "")
    for n, part in enumerate(_chunks(text)):
        body = tg_html(part) if n == 0 else tg_html("\n" + part)[1:]      # baslik yalniz ilk parcada
        last = tg_call("sendMessage", {"chat_id": owner, "text": body, "parse_mode": "HTML", "disable_web_page_preview": True, "disable_notification": bool(silent)})
        if not last[0]:   # bicim reddedilirse mesaj kaybolmaz: duz metin olarak yeniden gider
            last = tg_call("sendMessage", {"chat_id": owner, "text": part, "disable_web_page_preview": True, "disable_notification": bool(silent)})
        if not last[0]:
            return False, last[1]
    return True, ""


def tg_send_file(path, caption=""):
    owner = tg_owner()
    if not owner:
        return False, "Telegram sahibi tanimli degil"
    photo = path.lower().endswith(IMAGE_EXT) and os.path.getsize(path) < 9 * 1024 * 1024
    ok, res = tg_call("sendPhoto" if photo else "sendDocument", {"chat_id": owner, "caption": caption[:900]},
                      files={"photo" if photo else "document": path}, timeout=60)
    if not ok and photo:   # olcusu uygun degilse belge olarak
        ok, res = tg_call("sendDocument", {"chat_id": owner, "caption": caption[:900]}, files={"document": path}, timeout=60)
    return ok, ("" if ok else res)


def set_token(value):
    """Token'i dogrular (getMe) ve eklentinin dosyasina yazar. Donus: (tamam_mi, bot adi ya da hata)."""
    if not isinstance(value, str) or not TOKEN_RE.match(value.strip()):
        return False, "Token biçimi yanlış. BotFather'ın verdiği satırın tamamını yapıştır."
    value = value.strip()
    ok, me = tg_me(value)
    if not ok:
        return False, "Telegram bu token'ı kabul etmedi: %s" % me
    d = tg_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    path = os.path.join(d, ".env")
    lines = []
    if os.path.exists(path):
        lines = [l for l in open(path, encoding="utf-8").read().splitlines() if not l.startswith("TELEGRAM_BOT_TOKEN=")]
    lines.append("TELEGRAM_BOT_TOKEN=%s" % value)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines) + "\n")
    os.chmod(path, 0o600)
    core.event("settings", "Telegram botu kaydedildi: @%s" % me["username"])
    return True, "@" + me["username"]


def find_sender():
    """Bota en son yazan kisi. Yalniz Telegram etkin DEGILKEN calisir: etkinken dinleyici eklentidir, ikinci okuyucu
    onun baglantisini dusurur. Donus: (tamam_mi, {"id", "name", "username"} ya da aciklama)."""
    if active() == "telegram":
        return False, "Telegram şu an etkin. Kimlik aramak için önce iMessage'a dön."
    if not tg_token():
        return False, "Önce 2. adımda bot token'ını kaydet."
    ok, res = tg_call("getUpdates", {"timeout": 0, "limit": 50, "allowed_updates": ["message"]}, timeout=15)
    if not ok:
        return False, "Telegram cevap vermedi: %s" % res
    for upd in reversed(res or []):
        msg = upd.get("message") or {}
        frm, chat = msg.get("from") or {}, msg.get("chat") or {}
        if chat.get("type") == "private" and not frm.get("is_bot") and frm.get("id"):
            name = " ".join(x for x in (frm.get("first_name"), frm.get("last_name")) if x)
            return True, {"id": str(frm["id"]), "name": name[:60], "username": str(frm.get("username") or "")[:40]}
    return False, "Bota yazılmış mesaj bulunamadı. Telegram'da botuna 'merhaba' yaz, sonra tekrar dene."


def set_owner(owner_id):
    """Komut verebilecek TEK Telegram hesabi. Eklentinin izin listesine de yalniz bu kimlik yazilir."""
    if not isinstance(owner_id, str) or not OWNER_RE.match(owner_id):
        return False, "Kimlik yalnız rakamlardan oluşur."
    path = core.p("security", "self.json")
    data = core.read_json(path, {}) or {}
    data["telegram_owner"] = owner_id
    core.write_json(path, data)
    d = tg_dir()
    os.makedirs(d, mode=0o700, exist_ok=True)
    acc = os.path.join(d, "access.json")
    with open(acc, "w", encoding="utf-8") as f:
        json.dump({"dmPolicy": "allowlist", "allowFrom": [owner_id], "groups": {}, "pending": {}}, f, indent=2)
    os.chmod(acc, 0o600)
    core.event("settings", "Telegram sahibi tanimlandi")
    return True, ""


# ------------------------------------------------------------------ gecis

def forget_failed(name):
    """Claude Code, baslatamadigi bir MCP sunucusunu ~/.claude/mcp-needs-auth-cache.json dosyasina yazar ve bir sure
    hic denemez. Kanal eklentisi, Mesajlar veritabanina erisimi olmayan bir kabuktan bir kez bile baslatilirsa
    (elle yapilan bir deneme) bu kayda girer ve dispatcher eklentisiz acilir: Jarvis mesajlari duymaz (20 Aralik).
    Dispatcher her acilista kendi kanal eklentisinin kaydini bu onbellekten siler. Dosya onbellektir, ayar degildir."""
    path = os.path.join(os.path.expanduser("~"), ".claude", "mcp-needs-auth-cache.json")
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        key = "plugin:%s:%s" % (name, name)
        if isinstance(data, dict) and key in data:
            data.pop(key)
            tmp = path + ".jarvis.tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(tmp, path)
            core.event("dispatcher", "%s eklentisi 'baslatilamadi' onbelleginden cikarildi" % label(name))
    except Exception:  # noqa: BLE001
        pass


def plugin_installed(name):
    data = core.read_json(os.path.join(os.path.expanduser("~"), ".claude", "plugins", "installed_plugins.json"), {}) or {}
    plugins = data.get("plugins") if isinstance(data, dict) else None
    return isinstance(plugins, dict) and bool(plugins.get("%s@claude-plugins-official" % name))


def missing(name):
    """Bu kanala gecmek icin eksik olanlar (bos liste: hazir)."""
    out = []
    if name == "telegram":
        if not plugin_installed("telegram"):
            out.append("Telegram eklentisi kurulu değil")
        if not tg_token():
            out.append("Bot token'ı girilmedi")
        if not tg_owner():
            out.append("Telegram hesabın tanıtılmadı")
    else:
        if not core.self_chat_ids():
            out.append("iMessage konuşması tanımlı değil")
    return out


def switch(name):
    """Etkin kanali degistirir. Bekleyen onaylar iptal edilir: eski kanalda yazilan kod yeni kanalda gecmez."""
    if name not in PLUGIN:
        return False, "Bilinmeyen kanal."
    miss = missing(name)
    if miss:
        return False, "Önce: " + ", ".join(miss) + "."
    if name == "telegram":
        ok, me = tg_me()
        if not ok:
            return False, "Bot cevap vermiyor: %s" % me
    path = core.p("config.json")
    data = core.read_json(path, {}) or {}
    data.setdefault("channel", {})["active"] = name
    core.write_json(path, data)
    d = core.p("state", "approvals")
    try:
        for fn in os.listdir(d):
            rec = core.read_json(os.path.join(d, fn), None)
            if isinstance(rec, dict) and rec.get("status") == "pending":
                rec["status"] = "cancelled"
                core.write_json(os.path.join(d, fn), rec)
    except OSError:
        pass
    core.event("settings", "Mesaj kanali: %s" % label(name))
    try:
        os.kill(int(open(core.p("state", "dispatcher.pid")).read().strip()), 15)
    except (OSError, ValueError):
        pass
    return True, ""


def status():
    """Arayuz icin durum. Token'in kendisi asla donmez."""
    tok = tg_token()
    last = ""
    if active() == "telegram":
        seen = tg_messages_since(core.now() - 86400)
        last = core.iso(max(t for t, _ in seen))[11:16] if seen else ""
    return {"active": active(), "tg_last": last, "tg_token": bool(tok), "tg_bot": (_bot_name() if tok else ""),
            "tg_owner": tg_owner(), "tg_plugin": plugin_installed("telegram"),
            "missing": {"telegram": missing("telegram"), "imessage": missing("imessage")}}


_bot = {"token": "", "name": "", "t": 0.0}


def _bot_name():
    tok = tg_token()
    if _bot["token"] != tok or (not _bot["name"] and core.now() - _bot["t"] > 120):
        ok, me = tg_me(tok)   # ag yoksa iki dakikada bir yeniden denenir: ayar ekrani beklemez
        _bot.update({"token": tok, "name": ("@" + me["username"]) if ok else "", "t": core.now()})
    return _bot["name"]


# ------------------------------------------------------------------ gelen mesajlar (onay kodu icin)

def _project_dir():
    enc = re.sub(r"[^A-Za-z0-9]", "-", core.DISPATCHER_DIR)
    return os.environ.get("JARVIS_TG_TRANSCRIPTS") or os.path.join(os.path.expanduser("~"), ".claude", "projects", enc)


def _epoch(stamp):
    import calendar
    import time
    try:
        return calendar.timegm(time.strptime(stamp[:19], "%Y-%m-%dT%H:%M:%S"))
    except (TypeError, ValueError):
        return 0.0


def parse_row(row, owner):
    """Dispatcher oturum kaydindaki TEK satir kullanicinin Telegram mesaji mi? Oyleyse (zaman, metin), degilse None.
    Kosullar: kullanici satiri, origin alani kanal ve Telegram eklentisi, icerik duz metin (arac sonucu liste olur),
    etiketteki user_id ve chat_id sahibin kimligi."""
    if not isinstance(row, dict) or row.get("type") != "user" or not owner:
        return None
    origin = row.get("origin")
    if not isinstance(origin, dict) or origin.get("kind") != "channel" or origin.get("server") != TG_SERVER:
        return None
    msg = row.get("message")
    content = msg.get("content") if isinstance(msg, dict) else None
    if not isinstance(content, str):
        return None
    m = TAG_RE.match(content)
    if not m:
        return None
    attrs = dict(ATTR_RE.findall(m.group(1)))
    if attrs.get("user_id") != owner or attrs.get("chat_id") != owner:
        return None
    ts = _epoch(row.get("timestamp"))
    return (ts, m.group(2).strip()) if ts else None


def tg_messages_since(since_ts):
    """Kullanicinin Telegram'dan yazdigi mesajlar. Okunamazsa bos liste (fail-closed)."""
    owner, out = tg_owner(), []
    if not owner:
        return out
    d = _project_dir()
    try:
        files = [os.path.join(d, f) for f in os.listdir(d) if f.endswith(".jsonl")]
    except OSError:
        return out
    for path in files:
        try:
            if os.path.getmtime(path) < since_ts - 60:
                continue
            with open(path, encoding="utf-8", errors="replace") as f:
                for line in f:
                    if '"channel"' not in line:
                        continue
                    try:
                        hit = parse_row(json.loads(line), owner)
                    except ValueError:
                        continue
                    if hit and hit[0] >= since_ts - 1 and hit[1]:
                        out.append(hit)
        except OSError:
            continue
    return out
