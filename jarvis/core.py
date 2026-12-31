"""Jarvis cekirdek yardimcilari: yollar, ayar, denetim kaydi. Yalniz stdlib, Python 3.9 uyumlu."""
import datetime
import fcntl
import json
import os
import threading
import time

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
DISPATCHER_DIR = os.path.join(REPO, "dispatcher")

DEFAULT_CONFIG = {
    "dispatcher_model": "haiku",
    "owner_name": "",          # kullanicinin adi soyadi: hitap, selamlama ve giden is maillerinde gonderen adi
    "dev_root": "",            # projelerin durdugu kok klasor. Bos: ~/Dev
    "dev_subdirs": [],         # kok klasorun icinde, kendisi de proje barindiran alt klasorler (ornek ["Urunler"])
    "cache_dir": "",           # ses modelleri ve onbellek. Bos: ~/.jarvis/cache
    "key_files": [],           # ~/.jarvis/env disinda anahtar okunacak ek .env dosyalari
    "claude_settings": {"deny": [], "disabled_plugins": []},   # Jarvis oturumlarinda kapali tutulacak arac ve eklentiler
    "worker_models": ["haiku", "sonnet", "opus", "fable"],
    "daily_worker_sessions": 5,
    "worker_max_minutes": 45,
    "max_parallel_workers": 2,
    "scheduled_llm_jobs_per_day": 1,
    "morning_brief": {"enabled": True, "hour": 8, "minute": 30},
    "nightly_restart": {"hour": 4, "minute": 10},
    "voice": {"enabled": False, "provider": "gemini", "gemini_voice": "Algieba", "gemini_model": "gemini-3.8-flash-lite-tts",
              "style": "calm, warm, confident and charismatic personal assistant, natural conversational pace",
              "elevenlabs_voice_id": "", "say_voice": "Yelda", "followup_seconds": 12, "end_silence": 0.7,
              "names": "", "whisper_model": "ggml-large-v3-turbo.bin", "threshold": 0.5,
              "early_end": True, "sfx": True, "sfx_volume": 0.3, "elevenlabs_model": "eleven_flash_v2_5"},
    "hud": {"enabled": True, "port": 7733},
    # Toplanti modu: dokum dili (tr, en, auto), kayit sonu ozet, sesin saklanmasi, sessizlikte hatirlatma ve kendiliginden kapanma.
    "selfcare": {"enabled": True, "daily_limit": 2},      # ariza gorunce kendi kodunda teshis oturumu acar (yalniz okur)
    "meeting": {"language": "tr", "second_pass": True, "prompt": "", "summary": True, "keep_audio": True, "remind_minutes": 30, "auto_stop_silence_minutes": 180, "room_mic_seconds": 30},
    # Gemini ses fiyati, 1 milyon token basina USD. Kaynak: aistudio.google.com/docs/pricing (20 Aralik 2026'da okundu).
    # Ses cikisi saniyede 25 token sayilir. 1 Ocak 2027'den itibaren fiyatlar iki katina cikiyor ("y2027").
    # Chirp 3 HD aylik ucretsiz karakter. Kaynak: cloud.google.com/text-to-speech/pricing (20 Aralik 2026).
    "chirp_free_chars": 1000000,
    "tts_prices": {
        "gemini-3.8-flash-tts": {"text_per_m": 0.5, "audio_per_m": 9.0, "audio_tokens_per_s": 25,
                                 "y2027": {"text_per_m": 1.0, "audio_per_m": 18.0}},
        "gemini-3.8-flash-lite-tts": {"text_per_m": 0.5, "audio_per_m": 6.0, "audio_tokens_per_s": 25,
                                      "y2027": {"text_per_m": 1.0, "audio_per_m": 12.0}},
    },
    "approval_ttl_seconds": 600,
}


def home():
    """Calisma zamani klasoru. Testler JARVIS_HOME ile gecici klasor verir."""
    return os.environ.get("JARVIS_HOME") or os.path.join(os.path.expanduser("~"), ".jarvis")


def p(*parts):
    return os.path.join(home(), *parts)


def ensure_dirs():
    for d in ("logs", "state", "state/approvals", "state/sessions", "state/cc", "security", "profiles", "reports", "bin"):
        os.makedirs(p(d), mode=0o700, exist_ok=True)
    # makedirs ara klasore (evin kendisi) bu modu vermez: ayar, hafiza ve hesap adresleri baska kullaniciya acik kalmasin.
    try:
        if os.stat(home()).st_mode & 0o077:
            os.chmod(home(), 0o700)
    except OSError:
        pass


def read_json(path, default=None):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default
    except (ValueError, OSError):
        return default


def write_json(path, data):
    """Atomik yazim. Gecici dosyanin adi surece VE is parcacigina ozeldir: arayuz sureci cok is parcacikli calisir, ayni
    dosyaya ayni anda yazan iki is parcacigi tek gecici dosyayi paylasinca hedef yarim (bozuk) yazilabiliyordu."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def write_private(path, text):
    """Anahtar ve token dosyalari: dosya ilk andan itibaren yalniz sahibine aciktir (once yazip sonra chmod degil)."""
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    tmp = "%s.%d.%d.tmp" % (path, os.getpid(), threading.get_ident())
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def append_jsonl(path, row):
    os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
    line = json.dumps(row, ensure_ascii=False)
    with open(path, "a", encoding="utf-8") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        f.write(line + "\n")
        f.flush()      # satir kilit birakilmadan dosyaya iner: kilidi alan okuyucu (bildirim kuyrugu) yarim durum gormez
        fcntl.flock(f, fcntl.LOCK_UN)


def read_jsonl(path, limit=None):
    rows = []
    try:
        with open(path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return rows
    if limit:
        lines = lines[-limit:]
    for line in lines:
        try:
            rows.append(json.loads(line))
        except ValueError:
            continue
    return rows


def config():
    cfg = json.loads(json.dumps(DEFAULT_CONFIG))
    user = read_json(p("config.json"), {}) or {}
    for k, v in user.items():
        if isinstance(v, dict) and isinstance(cfg.get(k), dict):
            cfg[k].update(v)
        else:
            cfg[k] = v
    return cfg


def owner_name():
    return str(config().get("owner_name") or "").strip()


def owner_first():
    n = owner_name()
    return n.split()[0] if n else ""


def named(tpl):
    """'Buyur{}.' -> 'Buyur Deniz.' Ad tanimli degilse 'Buyur.'"""
    n = owner_first()
    return tpl.replace("{}", " " + n if n else "")


def voc():
    """Seslenme oneki: 'Deniz, ' ya da bos."""
    n = owner_first()
    return n + ", " if n else ""


def owner_line():
    """Istemlerde 'kullanici' diye gecen kisinin adi. Ad tanimli degilse bos."""
    n = owner_name()
    if not n:
        return ""
    return ("\n\nKULLANICININ ADI: %s. Bu kurallarda 'kullanici' diye gecen kisi odur. Ona '%s' diye adiyla hitap et, "
            "'kullanici' deme.\n" % (n, owner_first()))


def dev_root():
    return os.environ.get("JARVIS_DEV_ROOT") or str(config().get("dev_root") or "") or os.path.join(os.path.expanduser("~"), "Dev")


def dev_subdirs():
    env = os.environ.get("JARVIS_DEV_SUBDIRS")
    rows = env.split(",") if env else config().get("dev_subdirs")
    return [x for x in (rows if isinstance(rows, list) else []) if isinstance(x, str) and x and "/" not in x and not x.startswith(".")]


def cache_dir(*parts):
    base = os.environ.get("JARVIS_CACHE_DIR") or str(config().get("cache_dir") or "") or p("cache")
    return os.path.join(base, *parts)


def key_files():
    """Anahtarlarin okundugu dosyalar: once ~/.jarvis/env, sonra ayardaki ek dosyalar."""
    extra = config().get("key_files")
    voice = config().get("voice") or {}
    rows = [p("env")] + [x for x in (extra if isinstance(extra, list) else []) if isinstance(x, str) and x]
    rows += [x for x in (voice.get("key_file"), voice.get("elevenlabs_key_file")) if isinstance(x, str) and x]
    return list(dict.fromkeys(rows))


def dispatcher_settings(channel_plugins=True):
    """settings/dispatcher.json sablonundan Claude Code ayari (JSON metni). Yollar bu kurulumdan, ek ret ve kapali
    eklenti listesi ayardan gelir. Kanal eklentileri yalniz dispatcher'da aciktir."""
    with open(os.path.join(REPO, "settings", "dispatcher.json"), encoding="utf-8") as f:
        text = f.read()
    data = json.loads(text.replace("__REPO__", REPO).replace("__HOME__", os.path.expanduser("~")))
    extra = config().get("claude_settings") or {}
    perms = data.setdefault("permissions", {})
    perms["deny"] = list(dict.fromkeys(list(perms.get("deny") or []) + [x for x in extra.get("deny") or [] if isinstance(x, str)]))
    plugins = data.setdefault("enabledPlugins", {})
    for name in extra.get("disabled_plugins") or []:
        if isinstance(name, str):
            plugins[name] = False
    if not channel_plugins:
        plugins.update({"imessage@claude-plugins-official": False, "telegram@claude-plugins-official": False})
    return json.dumps(data)


def now():
    """Testler JARVIS_FAKE_NOW ile zamani sabitleyebilir."""
    fake = os.environ.get("JARVIS_FAKE_NOW")
    return float(fake) if fake else time.time()


def iso(ts=None):
    return datetime.datetime.fromtimestamp(ts if ts is not None else now()).strftime("%Y-%m-%dT%H:%M:%S")


def today(ts=None):
    return datetime.datetime.fromtimestamp(ts if ts is not None else now()).strftime("%Y-%m-%d")


def audit(session, tool, summary, decision, reason="", role=""):
    append_jsonl(p("logs", "audit.jsonl"), {
        "ts": iso(), "session": session or "", "role": role, "tool": tool,
        "summary": (summary or "")[:300], "decision": decision, "reason": (reason or "")[:300],
    })


def event(kind, text, **extra):
    row = {"ts": iso(), "kind": kind, "text": text[:500]}
    row.update(extra)
    append_jsonl(p("logs", "events.jsonl"), row)


def allowlist_emails():
    """Yalniz acik e-posta adresleri. Dosya yoksa ya da bozuksa bos kume (fail-closed)."""
    data = read_json(p("allowlist.json"), None)
    if not isinstance(data, dict):
        return set()
    emails = data.get("emails")
    if not isinstance(emails, list):
        return set()
    return {e.strip().lower() for e in emails if isinstance(e, str) and "@" in e}


def self_chat_ids():
    data = read_json(p("security", "self.json"), None)
    if not isinstance(data, dict):
        return []
    ids = data.get("chat_ids")
    return [c for c in ids if isinstance(c, str) and c] if isinstance(ids, list) else []


def owner_inbound():
    """Kullanicinin telefon numarasiyla yazdigi sohbetler: [(chat_guid, handle)]. YALNIZ gelen yon: buraya bildirim ve cevap
    gonderilmez. Telefon ayni konusmada bazen gmail adresinden, bazen numaradan gonderir; Mac ikincisini ayri sohbet sayar."""
    data = read_json(p("security", "self.json"), None)
    rows = data.get("inbound") if isinstance(data, dict) else None
    out = []
    for r in rows if isinstance(rows, list) else []:
        if isinstance(r, dict) and isinstance(r.get("chat"), str) and isinstance(r.get("handle"), str) and r["chat"] and r["handle"]:
            out.append((r["chat"], r["handle"]))
    return out
