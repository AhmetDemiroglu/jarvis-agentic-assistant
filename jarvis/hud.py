"""HUD: yalniz 127.0.0.1, yalniz GET, yalniz goruntuleme. Komut ya da onay alinmaz, onay kodu gosterilmez."""
import json
import os
import re
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import approvals, core, sessions, usage


def state():
    def access(name):
        return core.read_json(core.p("state", "access-%s.json" % name), None)
    pid = None
    try:
        pid = int(open(core.p("state", "dispatcher.pid")).read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        pid = None
    sess = []
    for r in sessions.all_sessions()[-10:]:
        sessions.refresh(r)
        sess.append({k: r.get(k) for k in ("id", "project", "model", "status", "branch", "started", "finished", "cost")})
    pend = [{"id": r["id"], "tool": r["tool"], "summary": r["text"].split("\n")[0][:120],
             "seconds_left": int(r["expires"] - core.now())} for r in approvals.pending()]
    return {
        "now": core.iso(),
        "dispatcher": {"running": bool(pid), "pid": pid, "model": core.config().get("dispatcher_model")},
        "access": {"disk": access("dispatcher"), "chatdb": access("chatdb")},
        "self_chat": bool(core.self_chat_ids()),
        "claude": (core.read_json(core.p("state", "accounts.json"), {}) or {}).get("claude"),
        "allowlist_count": len(core.allowlist_emails()),
        "sessions": list(reversed(sess)),
        "cc": _cc_rows(),
        "reminders": _reminders(),
        "notes": _notes_rows(),
        "pending": pend,
        "events": list(reversed(core.read_jsonl(core.p("logs", "events.jsonl"), 30))),
        "audit": list(reversed(core.read_jsonl(core.p("logs", "audit.jsonl"), 14))),
        "quota": dict(usage.summary(), eleven_balance=usage.eleven_balance()),
    }


GEMINI_VOICES = [["Algieba", "Algieba (yumuşak, erkek)"], ["Charon", "Charon (bilgilendirici, erkek)"],
                 ["Orus", "Orus (kararlı, erkek)"], ["Gacrux", "Gacrux (olgun)"], ["Sadaltager", "Sadaltager (bilge, erkek)"],
                 ["Rasalgethi", "Rasalgethi (bilgilendirici, erkek)"], ["Iapetus", "Iapetus (net, erkek)"],
                 ["Enceladus", "Enceladus (nefesli, erkek)"], ["Algenib", "Algenib (kalın, hırıltılı)"],
                 ["Schedar", "Schedar (dengeli, erkek)"], ["Achird", "Achird (dost canlısı)"],
                 ["Puck", "Puck (neşeli)"], ["Kore", "Kore (kararlı, kadın)"], ["Sulafat", "Sulafat (sıcak, kadın)"],
                 ["Aoede", "Aoede (ferah, kadın)"], ["Vindemiatrix", "Vindemiatrix (nazik, kadın)"]]
# 20 Aralik 2026'da gemini-3.8-flash-tts ile tek tek dogrulanan ek sesler (tarif yok: kulakla secilir).
GEMINI_VOICES += [[v, v] for v in ("Zephyr", "Fenrir", "Leda", "Callirrhoe", "Autonoe", "Umbriel", "Despina", "Erinome",
                                   "Laomedeia", "Achernar", "Alnilam", "Sadachbia")]
PROVIDERS = [["gemini", "Gemini (doğal, üslup verilebilir, API ücreti)"], ["elevenlabs", "ElevenLabs (en hızlı, kredi)"],
             ["chirp", "Google Chirp 3 HD (aylık ücretsiz kota, Cloud izni ister)"],
             ["chatterbox", "Chatterbox (bu Mac'te, ücretsiz, ton ayarlı)"], ["freya", "Freya (bu Mac'te, ücretsiz, en hızlı yerel)"],
             ["say", "macOS (robotik, ücretsiz)"]]


def eleven_voices(max_age=6 * 3600):
    """ElevenLabs hesabindaki sesler (kullanicinin kutuphanesine ekledikleri dahil), Turkce olanlar once. 6 saatte bir sorulur.
    Hesap okunamazsa sabit kisa liste doner."""
    import urllib.request
    path = core.p("state", "eleven-voices.json")
    old = core.read_json(path, {}) or {}
    if old.get("rows") and core.now() - float(old.get("ts", 0)) < max_age:
        return old["rows"]
    rows, key = [], usage._secret("ELEVENLABS_API_KEY")
    if key:
        try:
            req = urllib.request.Request("https://api.elevenlabs.io/v1/voices", headers={"xi-api-key": key})
            for v in json.load(urllib.request.urlopen(req, timeout=10)).get("voices", []):
                vid, lab = str(v.get("voice_id") or ""), v.get("labels") or {}
                if not re.match(r"^[A-Za-z0-9]{16,32}$", vid):
                    continue
                lang = str(lab.get("language") or "")
                tag = ", ".join(x for x in (lang, {"male": "erkek", "female": "kadın"}.get(lab.get("gender"), ""), str(lab.get("age") or "").replace("_", " ")) if x)
                rows.append([vid, ("%s (%s)" % (str(v.get("name") or vid)[:46], tag))[:70], lang])
            rows.sort(key=lambda r: (r[2] != "tr", r[1].lower()))
            rows = [r[:2] for r in rows]
        except Exception:  # noqa: BLE001
            rows = []
    rows = rows or old.get("rows") or ELEVEN_VOICES
    core.write_json(path, {"ts": core.now(), "rows": rows})
    return rows
ELEVEN_VOICES = [["HV5rAif1q1ITHdvxqyMw", "Alp (derin, sinematik)"], ["j82ax9yhzfYwq9lDvRWL", "Kadir (olgun, yumuşak)"],
                 ["ZsYcqahfiS2dy4J6XYC5", "Ahmet (sabit, derin)"], ["Q5n6GDIjpN0pLOlycRFT", "Yunus (karizmatik)"],
                 ["Zpbxhg6LG47cY8y5BJrf", "Celil (belgesel anlatıcı)"], ["aGv5jHWKBy8K5xKvYeSX", "Sael (İngiliz, kuru esprili)"],
                 ["ywzrmJ3AgYiLqAeZAGrq", "Yasemin (derin, sıcak, kadın)"], ["D2dHiTSPRx6l2bhKGmyJ", "Dilara (doğal, kadın)"]]
# Arayuzden degisebilen ayarlar. Her deger dogrulanir. Bypass modu, guard ve hook buradan ACILAMAZ/KAPANAMAZ.
MODELS = ("haiku", "sonnet", "opus", "fable")
SETTABLE = {
    "provider": lambda v: v in [x[0] for x in PROVIDERS],
    "chirp_voice": lambda v: v in [x[0] for x in GEMINI_VOICES],
    "chatterbox_exaggeration": lambda v: _num(v, 0, 2),
    "chatterbox_cfg": lambda v: _num(v, 0, 1),
    "freya_seed": lambda v: _num(v, 0, 99),
    "gemini_voice": lambda v: v in [x[0] for x in GEMINI_VOICES],
    "gemini_model": lambda v: v in ("gemini-3.8-flash-lite-tts", "gemini-3.8-flash-tts"),
    "elevenlabs_voice_id": lambda v: v in [x[0] for x in ELEVEN_VOICES] or v in [x[0] for x in eleven_voices()],
    "style": lambda v: isinstance(v, str) and len(v) <= 300,
    "names": lambda v: isinstance(v, str) and len(v) <= 200,
    "followup_seconds": lambda v: _num(v, 0, 60),
    "end_silence": lambda v: _num(v, 0.3, 2.5),
    "model": lambda v: v in MODELS,
    "mic_gain": lambda v: _num(v, 1, 12),
    "memory_minutes": lambda v: _num(v, 1, 120),
    "show_heard": lambda v: isinstance(v, bool),
    "early_end": lambda v: isinstance(v, bool),
    "sfx": lambda v: isinstance(v, bool),
    "sfx_set": lambda v: v in ("derin", "klasik"),
    "duplex": lambda v: isinstance(v, bool),
    "sfx_volume": lambda v: _num(v, 0.05, 1),
}
from . import cc as _ccmod  # noqa: E402
from . import channel as _channel  # noqa: E402
CC_MODES = tuple(_ccmod.MODES)
CC = {
    "default_model": lambda v: v in MODELS,
    "default_mode": lambda v: v in CC_MODES,
    "approval": lambda v: v in ("always", "risky", "smart"),
    "chrome": lambda v: isinstance(v, bool),
    "notify": lambda v: isinstance(v, bool),
    "watch_all": lambda v: isinstance(v, bool),
    "daily_limit": lambda v: _int(v, 1, 200),
}
PRESENCE = {
    "enabled": lambda v: isinstance(v, bool),
    "greet": lambda v: isinstance(v, bool),
    "lock_strangers": lambda v: isinstance(v, bool),
    "live_control": lambda v: isinstance(v, bool),
    "idle_minutes": lambda v: _int(v, 1, 240),
    "watch": lambda v: v in ("motion", "input"),
}
AWAY = {
    "enabled": lambda v: isinstance(v, bool),
    "interval_minutes": lambda v: _int(v, 15, 240),
    "max_per_day": lambda v: _int(v, 1, 48),
    "idle_notice_minutes": lambda v: _int(v, 0, 0) or _int(v, 30, 720),
    "keep_awake": lambda v: isinstance(v, bool),
}


def set_webmail(rows):
    from . import away
    if not isinstance(rows, list) or len(rows) > 8:
        return False
    clean = []
    for r in rows:
        if not isinstance(r, dict) or not isinstance(r.get("name"), str) or not away.URL_RE.match(str(r.get("url") or "")):
            return False
        name = r["name"].strip()[:40]
        if not name or re.search(r"[\r\n|]", name):
            return False
        clean.append({"name": name, "url": r["url"]})
    path = core.p("config.json")
    data = core.read_json(path, {}) or {}
    data["webmail"] = clean
    core.write_json(path, data)
    core.event("settings", "Web posta listesi degisti (%d adres)" % len(clean))
    return True


def mail_action(body):
    """Is ve okul hesabindan gonderim ayari. Parola dogrudan Anahtar Zinciri'ne gider, cevapta ve kayitta yer almaz."""
    from . import mail
    act = body.get("action")
    try:
        if act == "save":
            return mail.save_account(body)
        if act == "test":
            return mail.verify_account(body.get("name"))
        if act == "remove":
            return mail.remove_account(body.get("name"))
    except Exception as e:  # noqa: BLE001
        return False, "İşlem tamamlanamadı (%s)." % type(e).__name__
    return False, "Bilinmeyen işlem."


def _mail_accounts():
    from . import mail
    try:
        return mail.accounts()
    except Exception:  # noqa: BLE001
        return []


TOP = {
    "dispatcher_model": lambda v: v in MODELS,
    "daily_worker_sessions": lambda v: _int(v, 0, 50),
    "worker_max_minutes": lambda v: _int(v, 5, 240),
    "max_parallel_workers": lambda v: _int(v, 1, 6),
    "scheduled_llm_jobs_per_day": lambda v: _int(v, 0, 10),
    "approval_ttl_seconds": lambda v: _int(v, 60, 1800),
}
KEY_NAMES = ("GEMINI_API_KEY", "ELEVENLABS_API_KEY", "GOOGLE_TTS_API_KEY")
EMAIL = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+$")


def _num(v, lo, hi):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi


def _int(v, lo, hi):
    return isinstance(v, int) and not isinstance(v, bool) and lo <= v <= hi


def _key_present(name):
    for path in core.key_files():
        try:
            for line in open(path, encoding="utf-8", errors="ignore"):
                if line.startswith(name + "=") and len(line.strip()) > len(name) + 5:
                    return os.path.basename(path)
        except OSError:
            continue
    return ""


def profiles():
    out = []
    for pr in sessions.projects():
        data = core.read_json(core.p("profiles", pr["short"] + ".json"), {}) or {}
        out.append({"short": pr["short"], "name": pr["name"], "stack": pr.get("stack", ""),
                    "bash_allow": [x for x in data.get("bash_allow", []) if isinstance(x, str)]})
    return out


def set_location(lat, lon, place):
    """Jarvis uygulamasi (CoreLocation) bildirir. Iki ondaliga yuvarlanir: ilce duzeyi yeter, tam adres tutulmaz."""
    if not _num(lat, -90, 90) or not _num(lon, -180, 180):
        return False
    place = place if isinstance(place, str) else ""
    place = re.sub(r"[^\w ,.'-]", "", place)[:60]
    core.write_json(core.p("state", "location.json"), {"lat": round(float(lat), 2), "lon": round(float(lon), 2), "place": place, "ts": core.now()})
    return True


def _reminders():
    from . import schedule
    return [{"id": r["id"], "text": schedule.describe(r)} for r in sorted(schedule.items(), key=lambda r: r["when"])]


def _notes_rows():
    from . import notes
    return [r["text"] for r in notes.items()]


def plan_action(kind, body):
    from . import notes, schedule
    if kind == "remind" and body.get("action") == "rm":
        return schedule.remove(str(body.get("id")))[0] == 0
    if kind == "note" and body.get("action") == "add":
        return notes.add(str(body.get("text") or ""))[0] == 0
    if kind == "note" and body.get("action") == "rm" and isinstance(body.get("n"), int):
        return notes.remove(body["n"])[0] == 0
    return False


def _presence():
    from . import presence
    c, st = presence.conf(), presence.state()
    out = {k: c.get(k) for k in PRESENCE}
    out["state"] = {"enrolled": os.path.exists(presence.face_file()), "who": st.get("who"), "camera": st.get("camera"),
                    "enroll": st.get("enroll") or {}, "alive": core.now() - float(st.get("running", 0)) < 86400 * 30 and bool(st.get("running"))}
    return out


def face_action(action):
    from . import presence
    if action not in ("enroll", "forget"):
        return False
    if action == "enroll":
        st = presence.state()
        st["enroll"] = {"done": False, "step": "Kamera açılıyor", "count": 0, "progress": 0}
        core.write_json(core.p("state", "presence.json"), st)
    presence.command(**{action: True})
    core.event("settings", "Yuz %s istendi (arayuzden)" % ("tanitma" if action == "enroll" else "silme"))
    return True


def _away_conf():
    from . import away
    return {k: away.conf().get(k) for k in AWAY}


def _mail_when():
    from . import away
    try:
        return away.when_rows()
    except Exception:  # noqa: BLE001
        return []


def set_mail_when(name, kind, value):
    """Kutuya hangi zamanlanmis iste bakilacagi (Ayarlar, HESAPLAR). Yalniz listede gorunen kutu ve bilinen is kabul edilir."""
    from . import mail
    if kind not in mail.WHEN_KINDS or not isinstance(value, bool) or not isinstance(name, str):
        return False
    if mail._norm(name) not in {mail._norm(r["name"]) for r in _mail_when()}:
        return False
    if not mail.set_when(name, kind, value):
        return False
    core.event("settings", "%s: %s %s" % (name, "sabah ozeti" if kind == "brief" else "disaridayim", "acik" if value else "kapali"))
    return True


def _webmail():
    from . import away
    return away.webmail()


def _cc_conf():
    from . import cc
    return {k: cc.conf().get(k) for k in CC}


_cc_cache = {"t": 0.0, "rows": []}


def _cc_rows():
    from . import cc
    import time
    if time.time() - _cc_cache["t"] < 15:
        return _cc_cache["rows"]
    _cc_cache["t"] = time.time()
    try:
        _cc_cache["rows"] = [{"id": r["session"][:8], "project": os.path.basename(r["cwd"].rstrip("/")), "title": r["title"], "status": r["status"],
                 "ago": cc._ago(r["mtime"])} for r in cc.recent(10)]
    except Exception:  # noqa: BLE001
        _cc_cache["rows"] = []
    return _cc_cache["rows"]


def settings():
    cfg = core.config()
    v = cfg["voice"]
    return {"voice": {k: v.get(k) for k in SETTABLE},
            "top": {k: cfg.get(k) for k in TOP},
            "cc": _cc_conf(),
            "away": _away_conf(),
            "presence": _presence(),
            "webmail": _webmail(), "mail_when": _mail_when(), "mail": _mail_accounts(),
            "channel": _channel.status(),
            "brief": {"enabled": bool(cfg["morning_brief"].get("enabled")), "hour": cfg["morning_brief"].get("hour"),
                      "minute": cfg["morning_brief"].get("minute")},
            "voice_enabled": bool(v.get("enabled")),
            "allowlist": sorted(core.allowlist_emails()),
            "profiles": profiles(),
            "accounts": core.read_json(core.p("state", "accounts.json"), {}) or {},
            "keys": {n: _key_present(n) for n in KEY_NAMES},
            "options": {"gemini_voices": GEMINI_VOICES, "elevenlabs_voices": eleven_voices(), "models": list(MODELS),
                        "providers": PROVIDERS,
                        "gemini_models": [["gemini-3.8-flash-lite-tts", "Hızlı"], ["gemini-3.8-flash-tts", "En doğal (biraz yavaş)"]],
                        "cc_modes": _ccmod.MODE_LABELS}}


def apply_settings(changes, section="voice"):
    """Donus: (uygulananlar, reddedilenler). Yalniz beyaz listedeki anahtarlar, dogrulanmis degerlerle yazilir."""
    ok, bad = {}, []
    rules = {"voice": SETTABLE, "cc": CC, "away": AWAY, "presence": PRESENCE}.get(section, TOP)
    if not isinstance(changes, dict):
        return ok, ["govde"]
    for k, val in changes.items():
        if k in rules and rules[k](val):
            ok[k] = val
        else:
            bad.append(str(k))
    if ok:
        path = core.p("config.json")
        data = core.read_json(path, {}) or {}
        was_away = bool((data.get("away") or {}).get("enabled"))
        if section in ("voice", "cc", "away", "presence"):
            data.setdefault(section, {}).update(ok)
        else:
            data.update(ok)
        core.write_json(path, data)
        core.event("settings", "Ayar degisti: %s" % ", ".join(sorted(ok)))
        if section == "away" and "enabled" in ok and ok["enabled"] != was_away:
            # Sesle ve komutla acilinca yapilan hazirlik burada da yapilir: baslangic ani ve ilk kontrol zamani yazilir.
            # Yazilmazsa ilk kontrol "son kontrolden beri" gecen gunleri tarar, kamera da modu ilk goruste kapatir.
            from . import away
            away.set_enabled(ok["enabled"])
    return ok, bad


def set_toggle(name, value):
    if name not in ("brief", "voice") or not isinstance(value, bool):
        return False
    path = core.p("config.json")
    data = core.read_json(path, {}) or {}
    data.setdefault("morning_brief" if name == "brief" else "voice", {})["enabled"] = value
    core.write_json(path, data)
    core.event("settings", "%s %s" % ("Sabah ozeti" if name == "brief" else "Ses", "acildi" if value else "kapatildi"))
    return True


def set_allowlist(action, email):
    email = (email or "").strip().lower() if isinstance(email, str) else ""
    if action not in ("add", "remove") or not EMAIL.match(email):
        return False
    emails = set(core.allowlist_emails())
    emails.add(email) if action == "add" else emails.discard(email)
    core.write_json(core.p("allowlist.json"), {"emails": sorted(emails)})
    core.event("settings", "Allowlist: %s %s" % ("eklendi" if action == "add" else "cikarildi", email))
    return True


def set_profile(short, patterns):
    if short not in [p_["short"] for p_ in sessions.projects()] or not isinstance(patterns, list) or len(patterns) > 40:
        return False
    clean = []
    for x in patterns:
        if not isinstance(x, str) or not x.strip() or len(x) > 100 or "\n" in x:
            return False
        clean.append(x.strip())
    path = core.p("profiles", short + ".json")
    data = core.read_json(path, {}) or {}
    data["bash_allow"] = clean
    core.write_json(path, data)
    core.event("settings", "Proje izinleri degisti: %s (%d komut)" % (short, len(clean)))
    return True


def set_key(name, value):
    if name not in KEY_NAMES or not isinstance(value, str) or not re.match(r"^[A-Za-z0-9_\-]{20,200}$", value):
        return False
    path = core.p("env")
    lines = []
    if os.path.exists(path):
        lines = [l for l in open(path, encoding="utf-8").read().splitlines() if not l.startswith(name + "=")]
    lines.append("%s=%s" % (name, value))
    core.write_private(path, "\n".join(lines) + "\n")
    core.event("settings", "Anahtar kaydedildi: %s" % name)
    return True


def refresh_accounts():
    """Baglanti durumlarini arka planda olcer (claude mcp list ~15 sn surer)."""
    def work():
        acc = {"ts": core.iso(), "checking": False}
        acc.update(claude_auth())
        try:
            out = subprocess.run([sessions.claude_bin(), "mcp", "list"], capture_output=True, text=True, timeout=120,
                                 cwd=core.DISPATCHER_DIR).stdout
            lines = out.splitlines()
            for key, label in (("gmail", "Gmail"), ("calendar", "Google Calendar"), ("imessage", "imessage")):
                hit = [l for l in lines if label in l]
                acc[key] = "connected" if any("Connected" in l for l in hit) else ("needs_auth" if hit else "missing")
        except Exception as e:  # noqa: BLE001
            acc["error"] = type(e).__name__
        try:
            import urllib.request
            key = ""
            for path in core.key_files():
                if os.path.exists(path):
                    for line in open(path, encoding="utf-8", errors="ignore"):
                        if line.startswith("ELEVENLABS_API_KEY=") and not key:
                            key = line.split("=", 1)[1].strip().strip("\"'")
            if key:
                d = json.load(urllib.request.urlopen(urllib.request.Request(
                    "https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": key}), timeout=15))
                acc["elevenlabs"] = {"used": int(d.get("character_count") or 0), "limit": int(d.get("character_limit") or 0),
                                     "tier": str(d.get("tier") or "")[:40]}
        except Exception:  # noqa: BLE001
            pass
        acc["self_chat"] = bool(core.self_chat_ids())
        core.write_json(core.p("state", "accounts.json"), acc)
    cur = core.read_json(core.p("state", "accounts.json"), {}) or {}
    cur["checking"] = True
    core.write_json(core.p("state", "accounts.json"), cur)
    threading.Thread(target=work, daemon=True).start()


def claude_auth():
    """Claude girisinin durumu (claude auth status, hizli). Kimlik bilgisi donmez, yalniz durum."""
    try:
        d = json.loads(subprocess.run([sessions.claude_bin(), "auth", "status"], capture_output=True, text=True,
                                      timeout=20).stdout)
        return {"claude": bool(d.get("loggedIn")), "claude_plan": d.get("subscriptionType") or "",
                "claude_expires": str(d.get("loginExpiresAt") or "")[:10]}
    except Exception:  # noqa: BLE001
        return {"claude": False, "claude_plan": "", "claude_expires": ""}


def claude_login():
    """Terminal'de giris akisini acar. Girisi kullanici tamamlar, sonra dispatcher ve sesli beyin yeniden baslar."""
    path = core.p("bin", "claude-giris.command")
    with open(path, "w", encoding="utf-8") as f:
        f.write("#!/bin/sh\nexport PATH=\"/opt/homebrew/bin:$HOME/.local/bin:/usr/bin:/bin\"\n"
                "echo 'Jarvis: Claude girisi. Tarayicida acilan sayfadan girisi tamamla.'\n"
                "claude auth login\n"
                "[ -f \"$HOME/.jarvis/state/dispatcher.pid\" ] && kill -TERM \"$(cat \"$HOME/.jarvis/state/dispatcher.pid\")\" 2>/dev/null\n"
                "echo '{\"restart\": true}' > \"$HOME/.jarvis/state/voice-cmd.json\"\n"
                "echo; echo 'Bitti. Jarvis yeniden baglaniyor. Bu pencereyi kapatabilirsin.'\n")
    os.chmod(path, 0o755)
    subprocess.Popen(["/usr/bin/open", path])
    core.event("settings", "Claude giris penceresi acildi")
    return True


_found = {"id": "", "t": 0.0}


def channel_action(body):
    """KANAL sekmesi. Donus: (tamam_mi, mesaj, ek). Token cevapta asla geri donmez.
    Sahip kimligi elle yazilamaz: yalniz 'bul' adiminda Telegram'in bildirdigi kimlik, 5 dakika icinde onaylanabilir."""
    from . import notify
    act = body.get("action")
    if act == "token":
        ok, msg = _channel.set_token(body.get("value"))
        return ok, (("Bot kaydedildi: %s" % msg) if ok else msg), {}
    if act == "find":
        ok, res = _channel.find_sender()
        if not ok:
            return False, res, {}
        _found["id"], _found["t"] = res["id"], core.now()
        return True, "Bulundu.", {"found": res}
    if act == "owner":
        if not _found["id"] or core.now() - _found["t"] > 300 or body.get("id") != _found["id"]:
            return False, "Önce 'HESABIMI BUL' ile hesabını buldur.", {}
        ok, msg = _channel.set_owner(_found["id"])
        _found["id"] = ""
        return ok, ("Hesabın tanıtıldı." if ok else msg), {}
    if act == "install":
        from . import sessions
        try:
            res = subprocess.run([sessions.claude_bin(), "plugin", "install", "telegram@claude-plugins-official",
                                  "--scope", "project"],
                                 capture_output=True, text=True, timeout=180, cwd=core.DISPATCHER_DIR)
        except Exception as e:  # noqa: BLE001
            return False, "Kurulamadı: %s" % str(e)[:120], {}
        ok = _channel.plugin_installed("telegram")
        return ok, ("Eklenti kuruldu." if ok else "Kurulamadı: %s" % (res.stdout + res.stderr).strip()[-160:]), {}
    if act == "test":
        which = body.get("channel")
        if which == "telegram":
            ok, why = _channel.tg_send("%s Deneme bildirimi. Bu mesajı görüyorsan Telegram hazır." % notify.PREFIX)
        elif which == _channel.active():
            ok, why = notify._send_now("%s Deneme bildirimi." % notify.PREFIX, "test")
        else:
            ok, why = False, "Önce bu kanala geç."
        return ok, ("Gönderildi, telefonuna bak." if ok else "Gönderilemedi: %s" % why), {}
    if act == "switch":
        ok, why = _channel.switch(body.get("channel"))
        return ok, (("%s etkin. Jarvis 30 saniye içinde yeni kanalda dinlemeye başlar." % _channel.label(body.get("channel"))) if ok else why), {}
    return False, "Bilinmeyen işlem.", {}


def restart_dispatcher():
    try:
        os.kill(int(open(core.p("state", "dispatcher.pid")).read().strip()), 15)
        core.event("settings", "Dispatcher yeniden baslatildi (arayuzden)")
        return True
    except (OSError, ValueError):
        return False


_preview = {"jpg": b"", "t": 0.0}


class Handler(BaseHTTPRequestHandler):
    server_version = "JarvisHUD"

    def _send(self, code, body, ctype):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; connect-src 'self'")
        self.end_headers()
        self.wfile.write(body)

    def _local(self):
        port = self.server.server_address[1]
        return self.headers.get("Host") in ("127.0.0.1:%d" % port, "localhost:%d" % port)

    def do_POST(self):  # noqa: N802
        """Ayarlar, 'sesi dene', toplanti ve sessiz mod dugmeleri. Onay ve guvenlik ayari buradan verilemez.
        Komut yalniz sessiz moddaki yazisma alanindan verilebilir (/api/chat) ve sesli komutla ayni korumadan gecer."""
        port = self.server.server_address[1]
        origin = self.headers.get("Origin")
        if not self._local() or self.headers.get("X-Jarvis") != "1" or origin not in (None, "http://127.0.0.1:%d" % port):
            return self._send(403, b"yasak", "text/plain")
        from . import power
        if self.path != "/api/power" and power.is_off():
            # Kapaliyken arayuzden yalniz acma istegi kabul edilir: ayar, kayit ya da yazisma istegi bekleyip sonradan calismaz.
            return self._send(409, json.dumps({"ok": False, "msg": "Jarvis kapalı."}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/face-frame":
            # Yuz tanitma onizlemesi: yalniz bellekte, en fazla 5 sn gecerli. Diske yazilmaz.
            data = self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 200000))
            if data[:2] != b"\xff\xd8":
                return self._send(400, b"bozuk", "text/plain")
            _preview["jpg"], _preview["t"] = data, core.now()
            return self._send(200, b"ok", "text/plain")
        try:
            body = json.loads(self.rfile.read(min(int(self.headers.get("Content-Length") or 0), 16384)) or b"{}")
        except ValueError:
            return self._send(400, b"bozuk", "text/plain")
        done = None
        if self.path == "/api/settings":
            ok, bad = {}, []
            for section in ("voice", "top", "cc", "away", "presence"):
                if section in body:
                    o, b_ = apply_settings(body[section], section)
                    ok.update(o)
                    bad += b_
            if not any(k in body for k in ("voice", "top", "cc", "away", "presence")):
                ok, bad = apply_settings(body)
            return self._send(200 if not bad else 400, json.dumps({"ok": ok, "rejected": bad}).encode("utf-8"), "application/json")
        if self.path == "/api/channel":
            ok_, msg, extra = channel_action(body)
            return self._send(200 if ok_ else 400, json.dumps(dict(extra, ok=ok_, msg=msg), ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/power":
            # Guc tusu: Jarvis'i bekleme durumuna alir ya da geri acar. Guvenlik ayari degildir, onay da vermez.
            ok_, msg = power.turn_on(by="arayuz") if body.get("on") else power.turn_off(by="arayuz")
            if ok_ and not body.get("on"):
                try:
                    from . import absence
                    absence.release_awake()
                except Exception as e:  # noqa: BLE001
                    _loop_error('uyku engeli', e)
            return self._send(200 if ok_ else 409, json.dumps({"ok": ok_, "msg": msg}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/quiet":
            from . import quiet
            msg = quiet.set_on(bool(body.get("on")), by="arayuz")
            return self._send(200, json.dumps({"ok": True, "msg": msg}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/chat":
            # Yazisma alani yalniz sessiz modda komut kabul eder. Mesaj sesli komutla ayni yoldan gecer: ayni koruma,
            # ayni kamera kosulu. Onay kodu buradan verilemez: kodlar yalniz mesaj kanalindan okunur.
            from . import quiet
            ok_, msg = quiet.chat_push(body.get("text"))
            return self._send(200 if ok_ else 400, json.dumps({"ok": ok_, "msg": msg}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/meeting":
            from . import meeting
            msg = meeting.turn_on(by="arayuz") if body.get("on") else meeting.turn_off(by="arayuz")
            return self._send(200, json.dumps({"ok": True, "msg": msg}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/mail":
            ok_, msg = mail_action(body)
            return self._send(200 if ok_ else 400, json.dumps({"ok": ok_, "msg": msg}, ensure_ascii=False).encode("utf-8"),
                              "application/json; charset=utf-8")
        if self.path == "/api/stop":
            # Jarvis'i sustur: konusmayi keser. Mikrofona bagli degildir, her ses aygitinda calisir.
            core.write_json(core.p("state", "voice-stop.json"), {"ts": core.now()})
            done = True
        elif self.path == "/api/voice-test":
            core.write_json(core.p("state", "voice-cmd.json"), {"test": True})
            done = True
        elif self.path == "/api/sfx":
            from . import sfx
            done = sfx.play(str(body.get("name") or ""), force=True) is not None
        elif self.path in ("/api/remind", "/api/note"):
            done = plan_action(self.path[5:], body)
        elif self.path == "/api/location":
            done = set_location(body.get("lat"), body.get("lon"), body.get("place"))
        elif self.path == "/api/face":
            done = face_action(body.get("action"))
        elif self.path == "/api/webmail":
            done = set_webmail(body.get("rows"))
        elif self.path == "/api/mail-when":
            done = set_mail_when(body.get("name"), body.get("kind"), body.get("value"))
        elif self.path == "/api/toggle":
            done = set_toggle(body.get("name"), body.get("value"))
        elif self.path == "/api/allowlist":
            done = set_allowlist(body.get("action"), body.get("email"))
        elif self.path == "/api/profile":
            done = set_profile(body.get("short"), body.get("bash_allow"))
        elif self.path == "/api/key":
            done = set_key(body.get("name"), body.get("value"))
        elif self.path == "/api/accounts-refresh":
            refresh_accounts()
            done = True
        elif self.path == "/api/claude-login":
            done = claude_login()
        elif self.path == "/api/restart-dispatcher":
            done = restart_dispatcher()
        if done is not None:
            return self._send(200 if done else 400, json.dumps({"ok": bool(done)}).encode("utf-8"), "application/json")
        self._send(404, b"yok", "text/plain")

    def do_GET(self):  # noqa: N802
        if not self._local():
            return self._send(403, b"yasak", "text/plain")
        if self.path.startswith("/api/face-preview"):
            if _preview["jpg"] and core.now() - _preview["t"] < 5:
                return self._send(200, _preview["jpg"], "image/jpeg")
            _preview["jpg"] = b""
            return self._send(404, b"yok", "text/plain")
        if self.path == "/api/settings":
            return self._send(200, json.dumps(settings(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if self.path == "/api/state":
            return self._send(200, json.dumps(state(), ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if self.path == "/api/voice":
            v = core.read_json(core.p("state", "voice.json"), None)
            import time
            if not isinstance(v, dict) or time.time() - float(v.get("ts", 0)) > 4:
                v = {"state": "off", "level": 0, "heard": (v or {}).get("heard", ""), "reply": (v or {}).get("reply", "")}
            v["show_heard"] = bool(core.config()["voice"].get("show_heard"))
            try:
                from . import power
                v["off"] = power.is_off()
            except Exception:  # noqa: BLE001
                v["off"] = False
            try:
                from . import quiet
                v["quiet"] = quiet.is_on()
                v["chat"] = [{"who": r.get("who"), "text": r.get("text"), "ts": r.get("ts")} for r in quiet.chat_rows(30)] if v["quiet"] else []
            except Exception:  # noqa: BLE001
                v["quiet"], v["chat"] = False, []
            try:
                from . import meeting
                ms = meeting.status()
                v["meeting"] = {"rec": ms["rec"], "sys": ms["sys"], "seconds": ms["seconds"],
                                "mic_ago": ms.get("mic_ago"), "sys_ago": ms.get("sys_ago")}
            except Exception:  # noqa: BLE001
                v["meeting"] = {"rec": False}
            try:  # arayuz dosyasi degistiyse acik pencere kendini yeniler (uygulamayi kapatip acmak gerekmez)
                v["ui"] = int(os.path.getmtime(os.path.join(core.REPO, "hud", "index.html")))
            except OSError:
                v["ui"] = 0
            return self._send(200, json.dumps(v, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")
        if self.path in ("/", "/index.html"):
            with open(os.path.join(core.REPO, "hud", "index.html"), "rb") as f:
                return self._send(200, f.read(), "text/html; charset=utf-8")
        self._send(404, b"yok", "text/plain")

    def log_message(self, *args):
        pass


_chan = {"bad": 0}


def channel_watchdog():
    """Dispatcher calisiyor ama iMessage eklentisi (bun sureci) yoksa mesajlar ona ulasmaz ve Jarvis sessiz kalir.
    Iki ardisik kontrolde (yaklasik 1 dk) yoksa dispatcher kapatilir: gozetmen 15 sn icinde yeniden baslatir."""
    try:
        pid = int(open(core.p("state", "dispatcher.pid")).read().strip())
        os.kill(pid, 0)
    except (OSError, ValueError):
        _chan["bad"] = 0
        return
    kids = subprocess.run(["/usr/bin/pgrep", "-P", str(pid), "-lf", "."], capture_output=True, text=True).stdout
    # macOS ps'te etimes yok: surecin yasi pid dosyasinin degisim zamanindan olculur (dispatcher acilirken yazar).
    age = core.now() - os.path.getmtime(core.p("state", "dispatcher.pid"))
    from . import channel
    booted = (core.read_json(core.p("state", "channel.json"), {}) or {}).get("active") or "imessage"
    if booted in kids or age < 45:
        _chan["bad"] = 0
        return
    _chan["bad"] += 1
    if _chan["bad"] >= 2:
        _chan["bad"] = 0
        core.event("dispatcher", "%s eklentisi calismiyordu: dispatcher yeniden baslatildi" % channel.label(booted))
        from . import notify
        if core.now() - _chan.get("noted", 0) > 1800:    # ust uste arizada telefon mesaj yagmuruna tutulmaz
            _chan["noted"] = core.now()
            notify.send_to_self("Mesaj dinleyicim kısa süre kapalıydı, yeniden başlattım. Son yazdığın mesajı görmemiş olabilirim: "
                                "cevap gelmediyse tekrar yaz.", kind="info")
        os.kill(pid, 15)


_loop_errors = {}


def _loop_error(where, e):
    """Arka plan dongulerindeki hata sessizce yutulmaz: olay kaydina yazilir (ayni hata 10 dakikada bir kez)."""
    key = (where, type(e).__name__)
    try:
        if core.now() - _loop_errors.get(key, 0) < 600:
            return
        _loop_errors[key] = core.now()
        core.event("hud", "Arka plan isi hata verdi (%s): %s: %s" % (where, type(e).__name__, str(e)[:160]))
    except Exception:  # noqa: BLE001
        pass


_park = {"n": 0}


def _parked(who):
    """Guc tusu kapaliyken arka plan isleri calismaz: bildirim, hatirlatma, oturum izleme, saglik kontrolu, disaridayim.
    Gonderici dongusu kapaliyken ayrica yarim dakikada bir rollerin gercekten kapali oldugunu yoklar."""
    try:
        from . import power
        if not power.is_off():
            _park["n"] = 0
            return False
        if who == "sender":
            if _park["n"] % 15 == 0:
                from . import absence
                absence.release_awake()
                power.enforce()
            _park["n"] += 1
        return True
    except Exception as e:  # noqa: BLE001
        _loop_error('guc tusu', e)
        return False


def sender_loop():
    """iMessage bildirimlerini gonderen tek surec burasi (izin bu surec zincirine verildi)."""
    import time
    from . import cc, notify
    tick = 0
    while True:
        if _parked("sender"):
            time.sleep(2)
            continue
        try:
            notify.drain_queue()
        except Exception as e:  # noqa: BLE001
            _loop_error('bildirim kuyrugu', e)
        if tick % 15 == 0:     # ~30 sn: uyku engeli canli mi (Jarvis calisirken Mac kendiliginden uyumaz)
            try:
                from . import absence
                absence.keep_awake()
            except Exception as e:  # noqa: BLE001
                _loop_error('uyku engeli', e)
        if tick % 30 == 20:    # ~1 dk: uzun yokluk (kamerasiz, modelsiz)
            try:
                from . import absence
                absence.tick()
            except Exception as e:  # noqa: BLE001
                _loop_error('yokluk kontrolu', e)
        tick += 1
        if tick % 3 == 0:
            try:
                cc.watch_tick()
            except Exception as e:  # noqa: BLE001
                _loop_error('oturum izleme', e)
        if tick % 15 == 0:
            try:
                channel_watchdog()
            except Exception as e:  # noqa: BLE001
                _loop_error('kanal bekcisi', e)
        if tick % 15 == 0:
            try:
                from . import away
                if away.due():
                    away.spawn_check()
            except Exception as e:  # noqa: BLE001
                _loop_error('disaridayim kontrolu', e)
        if tick % 150 == 40:   # ~5 dakikada bir: parcalar calisiyor mu (yerel, model cagirmaz)
            try:
                from . import health
                health.tick()
            except Exception as e:  # noqa: BLE001
                _loop_error('saglik kontrolu', e)
        if tick % 15 == 5:     # yarim dakikada bir: bekleyen ariza kaydi varsa teshis oturumu acilir (cogu zaman bos doner)
            try:
                from . import selfcare
                selfcare.tick()
            except Exception as e:  # noqa: BLE001
                _loop_error('ariza teshisi', e)
        if tick % 150 == 75:   # ~5 dakikada bir bakar; uretim gunde en fazla bir kez ve yalniz kaynak degistiyse
            try:
                from . import profile
                if profile.due():
                    import sys as _sys
                    subprocess.Popen([_sys.executable, os.path.join(core.REPO, "bin", "jarvis"), "profile", "build"],
                                     stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                     start_new_session=True, env={k: v for k, v in os.environ.items() if k != "JARVIS_ROLE"})
            except Exception as e:  # noqa: BLE001
                _loop_error('profil uretimi', e)
        time.sleep(2)


def refresh_dispatcher():
    """Dispatcher mail ya da web okuduysa ve 3 dakikadir bostaysa temiz baglamla yeniden baslatilir (gozetmen acar).
    Boylece kullanicinin sonraki istegi kodsuz baslar. Bekleyen onay varken dokunulmaz."""
    from . import cc
    if approvals.pending() or not cc.needs_refresh("dispatcher"):
        return
    try:
        pid = int(open(core.p("state", "dispatcher.pid")).read().strip())
        os.kill(pid, 15)
        core.event("dispatcher", "Baglam temizlendi (mail ya da web okumasindan sonra bosta): dispatcher yenilendi")
    except (OSError, ValueError):
        pass


def starter_loop():
    """Oturum baslatma istekleri ayri is parcaciginda: uzun suren bir baslatma bildirim gondericisini bekletmez."""
    import time
    from . import cc
    n = 0
    while True:
        if _parked("starter"):
            time.sleep(2)
            continue
        try:
            cc.drain_starts()
        except Exception as e:  # noqa: BLE001
            _loop_error('oturum baslatma', e)
        n += 1
        if n % 40 == 0:  # ~30 sn: zamanlayici ve baglam yenileme
            try:
                from . import schedule
                schedule.tick()
            except Exception as e:  # noqa: BLE001
                _loop_error('zamanlayici', e)
            try:
                refresh_dispatcher()
            except Exception as e:  # noqa: BLE001
                _loop_error('baglam yenileme', e)
        time.sleep(0.7)


def serve():
    threading.Thread(target=sender_loop, daemon=True).start()
    threading.Thread(target=starter_loop, daemon=True).start()
    port = int(core.config()["hud"].get("port", 7733))
    ThreadingHTTPServer(("127.0.0.1", port), Handler).serve_forever()
