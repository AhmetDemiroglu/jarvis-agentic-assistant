"""Uzun yokluk bildirimi ve uyanik tutma.

Yokluk: disaridayim modu kapaliyken kullanici uzun sure bilgisayar basinda gorulmezse bir kez haber verir ve is
kutularina modelsiz bakar. Kamera acilmaz, model cagrilmaz. Sinyaller dakikada bir okunur, ikisi de ~10 ms:
  - klavye ve fare bosta kalma suresi (ioreg HIDIdleTime): asil sinyal
  - ekrani acik tutan bir uygulama var mi (pmset, PreventUserIdleDisplaySleep): video, sunum, goruntulu gorusme
    oynarken klavyeye dokunulmaz ama kullanici oradadir
Ayrica su durumlarda bildirim yapilmaz: toplanti kaydi acik, kamera son yoklukta kullaniciyi gordu, kullanici Jarvis'le
sesli ya da yazili konustu, gece saatleri (yokluk geceden baslayan uyku sayilir).

Uyanik tutma: Jarvis calisirken Mac kendiliginden uyumaz (caffeinate -is, Jarvis'in arayuz surecine bagli). Jarvis
durdurulursa engel kalkar. Kapak kapaninca, kullanici uyutunca ya da pil kritik seviyeye inince macOS yine uyur.
"""
import os
import subprocess
import time

from . import core

STATE = core.p("state", "absence.json")
DEFAULTS = {"quiet_from": 23, "quiet_to": 8}      # gece saatleri: bu aralikta yokluk uyku sayilir


def conf():
    from . import away
    c = dict(DEFAULTS)
    c.update(away.conf())
    return c


def idle_seconds():
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem", "-d", "4"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if '"HIDIdleTime"' in line:
                return int(line.split("=")[1].strip()) / 1e9
    except Exception:  # noqa: BLE001
        pass
    return None


def display_held():
    """Bir uygulama ekrani acik tutuyor mu (video, sunum, goruntulu gorusme)? Jarvis'in kendi kilidi ekran kilidi degildir."""
    try:
        out = subprocess.run(["/usr/bin/pmset", "-g", "assertions"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return False
    for line in out.splitlines():
        if "PreventUserIdleDisplaySleep" in line and "pid" in line and "caffeinate" not in line:
            return True
    return False


def _night(ts, c):
    h = time.localtime(ts).tm_hour
    a, b = int(c["quiet_from"]), int(c["quiet_to"])
    return (h >= a or h < b) if a > b else (a <= h < b)


def _seen_since(since):
    """Yoklugun basindan beri kullanicinin orada oldugunu gosteren bir iz var mi?"""
    try:
        from . import presence
        st = presence.state()
        if st.get("who") == "owner" and float(st.get("ts", 0)) > since:
            return "kamera"
    except Exception:  # noqa: BLE001
        pass
    turn = core.read_json(core.p("state", "voice-turn.json"), {}) or {}
    if float(turn.get("ts", 0)) > since:
        return "ses"
    return ""


def decide(idle, c, now=None, held=False, meeting_on=False, away_on=False, seen=""):
    """Saf karar: (bildir_mi, neden). Test edilir."""
    now = now or time.time()
    if idle is None:
        return False, "bosta kalma suresi okunamadi"
    if away_on:
        return False, "disaridayim modu acik"
    if meeting_on:
        return False, "toplanti kaydi acik"
    if held:
        return False, "ekrani acik tutan uygulama var"
    if seen:
        return False, "%s kullaniciyi gordu" % seen
    if idle < float(c["idle_notice_minutes"]) * 60:
        return False, "yeterince uzun degil"
    if _night(now, c) or _night(now - idle, c):
        return False, "gece saatleri"
    return True, ""


def tick():
    """Arayuz sureci dakikada bir cagirir. Ayni yokluk icin en fazla bir bildirim."""
    c = conf()
    st = core.read_json(STATE, {}) or {}
    idle = idle_seconds()
    if idle is None:
        return None
    since = time.time() - idle
    if idle < 300:                     # kullanici dondu: sonraki yokluk yeniden sayilir
        if st.get("noticed"):
            core.write_json(STATE, {})
        return None
    if st.get("noticed") and abs(float(st.get("since", 0)) - since) < 120:
        return None                    # bu yokluk icin zaten haber verildi
    if not c["idle_notice_minutes"]:
        return None
    from . import away, meeting
    ok, why = decide(idle, c, held=display_held(), meeting_on=meeting.is_on(), away_on=away.conf()["enabled"],
                     seen=_seen_since(since))
    if not ok:
        return None
    core.write_json(STATE, {"noticed": core.now(), "since": since})
    text = notice_text(idle)
    from . import notify
    notify.send_to_self(text, kind="absence")
    core.event("absence", "Uzun yokluk bildirimi: %d dk" % int(idle // 60))
    return text


def notice_text(idle):
    from . import away
    hours = idle / 3600.0
    when = ("%d saattir" % round(hours)) if hours >= 1.5 else ("%d dakikadır" % int(idle // 60))
    parts = ["Seni %s bilgisayar başında görmedim" % when]
    try:
        work = away.work_check()       # IMAP, modelsiz
        if work:
            parts.append(away.work_text(work).strip())
    except Exception:  # noqa: BLE001
        parts.append("İş kutularına bakamadım.")
    try:
        parts.append(away.sessions_part())
    except Exception:  # noqa: BLE001
        pass
    parts.append("SORU: Dışarıdaysan \"dışarıdayım\" yaz, saatlik raporu açayım. Başka bir iş varsa yaz, yapayım.")
    return "\n".join(p for p in parts if p)


# ----------------------------------------------------------------- uyanik tutma

_keeper = {"proc": None}


def keep_awake():
    """Jarvis calisirken Mac'in kendiliginden uyumasini engeller. Arayuz sureci her turda cagirir, tek surec tutulur.
    -i: bosta uyku (pilde de), -s: sistem uykusu (yalniz prizde). -w: bu surec kapaninca engel de kalkar."""
    p = _keeper["proc"]
    want = bool(conf()["keep_awake"])
    if not want:
        if p and p.poll() is None:
            p.terminate()
        _keeper["proc"] = None
        return False
    if p is None or p.poll() is not None:
        _keeper["proc"] = subprocess.Popen(["/usr/bin/caffeinate", "-is", "-w", str(os.getpid())], stdin=subprocess.DEVNULL,
                                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return True


def release_awake():
    """Jarvis kapatildiginda uyku engeli de kalkar: Mac yeniden kendiliginden uyuyabilir."""
    p, _keeper["proc"] = _keeper["proc"], None
    if p and p.poll() is None:
        p.terminate()


def awake_held():
    """Uyku engeli gercekten tutuluyor mu? (saglik kontrolu)"""
    try:
        out = subprocess.run(["/usr/bin/pmset", "-g", "assertions"], capture_output=True, text=True, timeout=5).stdout
    except Exception:  # noqa: BLE001
        return False
    return any("caffeinate" in l and "PreventUserIdleSystemSleep" in l for l in out.splitlines())
