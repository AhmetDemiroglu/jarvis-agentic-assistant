"""Sessiz mod (rahatsiz etme): Jarvis konusmaz ve dinlemez.

Ses cikmaz: konusma, hazir cumle, efekt, karsilama ve sesli duyuru yok. Dinleme de kapalidir: mikrofondan gelen ses
atilir, adi soylense de uyanmaz (ortam sesi, evdeki konusma, televizyon uyandiramaz). Onunla yalniz yaziyla konusulur:
arayuzde bu modda acilan yazisma alani ya da mesaj kanali (Telegram, iMessage). Mod sesle acilabilir, sesle kapatilamaz:
arayuzdeki tus, yazisma alani ya da mesajla kapanir. Toplanti kaydi bu moddan etkilenmez.

Telefona giden mesajlardan yalniz acil olanlar sesli bildirim olur (onay kodu, soru soran ya da bekleyen oturum,
hatirlatma): digerleri Telegram'da sessiz gelir, iMessage'da mod kapanana kadar bekletilir.
"""
import os
import re

from . import core

STATE = core.p("state", "quiet.json")
CHAT_LOG = core.p("state", "chat.jsonl")
CHAT_IN = core.p("state", "chat-in.jsonl")
HELD = core.p("state", "quiet-held.jsonl")
URGENT_KINDS = ("approval",)
ON_RE = re.compile(r"\b(sessiz|sessizlik|rahatsiz etme) modu(nu|na)? (gec|ac|al|gir|basla)\b|\bsessiz moda\b.*\b(gec|al|gir)\b"
                   r"|\brahatsiz etme\b$|\bbeni rahatsiz etme\b|\bsessize al\b")
OFF_RE = re.compile(r"\b(sessiz|sessizlik|rahatsiz etme) modu(nu|ndan)? (cik|kapat|bitir)\b|\bsessiz moddan cik\b"
                    r"|\b(sesli|normal) moda (gec|don)\b|\bartik konusabilirsin\b|\bsesini ac\b")


def _plain(text):
    t = text.lower()
    for a, b in (("ı", "i"), ("ş", "s"), ("ğ", "g"), ("ü", "u"), ("ö", "o"), ("ç", "c"), ("â", "a"), ("i̇", "i")):
        t = t.replace(a, b)
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", t).split())


def voice_intent(query):
    t = _plain(query)
    if not t or len(t.split()) > 8:
        return None
    if OFF_RE.search(t):
        return "off"
    return "on" if ON_RE.search(t) else None


def state():
    return core.read_json(STATE, {}) or {}


def is_on():
    return bool(state().get("on"))


def set_on(on, by=""):
    was = is_on()
    core.write_json(STATE, {"on": bool(on), "ts": core.now(), "by": by})
    if on and not was:
        core.event("quiet", "Sessiz mod acildi")
        return "Sessiz mod açık: konuşmuyorum, dinlemiyorum. Bana ekrandaki yazışma alanından ya da mesajla yaz. Acil olmayan mesajlar sessiz gelir."
    if not on and was:
        n = release_held()
        core.event("quiet", "Sessiz mod kapandi")
        return "Sessiz mod kapandı: yeniden dinliyorum." + (" Bekleyen %d mesaj şimdi geliyor." % n if n else "")
    return "Sessiz mod zaten %s." % ("açık" if on else "kapalı")


def status_text():
    return "Sessiz mod %s." % ("açık" if is_on() else "kapalı")


# ----------------------------------------------------------------- mesaj onceligi

def is_urgent(kind, text="", urgent=False):
    return bool(urgent) or kind in URGENT_KINDS or "SORU:" in (text or "").upper()


def hold(row):
    core.append_jsonl(HELD, row)


def release_held():
    """Mod kapaninca bekletilen mesajlar gonderim kuyruguna geri doner."""
    rows = core.read_jsonl(HELD)
    if not rows:
        return 0
    os.unlink(HELD)
    from . import notify
    notify.note_external("held", force=True)     # bekletilen bildirimler simdi geliyor: dispatcher icin yeni icerik
    for r in rows:
        core.append_jsonl(core.p("state", notify.QUEUE), r)
    return len(rows)


# ----------------------------------------------------------------- yazisma alani

def chat_add(who, text):
    text = " ".join(str(text or "").split())[:2000]
    if text:
        core.append_jsonl(CHAT_LOG, {"ts": core.now(), "who": who, "text": text})


def chat_rows(n=30, max_age=6 * 3600):
    return [r for r in core.read_jsonl(CHAT_LOG, n) if isinstance(r, dict) and core.now() - float(r.get("ts", 0)) < max_age]


def chat_push(text):
    """Arayuzden yazilan mesaj. Yalniz sessiz modda kabul edilir: mod kapaliyken arayuz komut kaynagi degildir."""
    text = " ".join(str(text or "").split())
    if not is_on():
        return False, "Yazışma alanı yalnız sessiz modda açık."
    if not 1 < len(text) <= 1200:
        return False, "Mesaj boş ya da çok uzun."
    chat_add("ben", text)
    core.append_jsonl(CHAT_IN, {"ts": core.now(), "text": text})
    return True, ""


def chat_take():
    """Dinleyici: bekleyen yazili mesajlari alir. 2 dakikadan eski mesaj islenmez (dinleyici kapaliyken yazilmis olabilir)."""
    if not os.path.exists(CHAT_IN):
        return []
    work = CHAT_IN + ".isleniyor"
    try:
        os.replace(CHAT_IN, work)
    except OSError:
        return []
    rows = core.read_jsonl(work)
    os.unlink(work)
    return [r["text"] for r in rows if isinstance(r, dict) and r.get("text") and core.now() - float(r.get("ts", 0)) < 120]
