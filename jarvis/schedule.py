"""Zamanlayici (LLM'siz): hatirlatmalar ve ileri tarihli oturum mesajlari. HUD sureci 30 saniyede bir bakar.
Ornek: "24 Aralik 10:00'da ASO oturumuna 'reklam kontrol' yaz" ya da "her hafta ici 09:00'da su hatirlatmayi yap"."""
import datetime
import os
import re
import secrets

from . import core

REPEATS = ("none", "daily", "weekdays", "weekly")
REPEAT_TR = {"none": "bir kez", "daily": "her gun", "weekdays": "hafta ici her gun", "weekly": "her hafta"}


def _path():
    return core.p("state", "schedule.json")


def items():
    data = core.read_json(_path(), []) or []
    return [x for x in data if isinstance(x, dict) and x.get("id")]


def _save(rows):
    core.write_json(_path(), rows)


def parse_when(text):
    """'2026-12-24 10:00', '24.12.2026 10:00', '10:00' (bugun, gectiyse yarin), '+90m', '+2h', '+3d' -> epoch ya da None."""
    t = (text or "").strip()
    now = datetime.datetime.fromtimestamp(core.now())
    m = re.match(r"^\+(\d{1,4})([mhd])$", t)
    if m:
        return core.now() + int(m.group(1)) * {"m": 60, "h": 3600, "d": 86400}[m.group(2)]
    m = re.match(r"^(\d{1,2}):(\d{2})$", t)
    if m:
        if int(m.group(1)) > 23 or int(m.group(2)) > 59:
            return None      # "25:70" sessizce 01:10 olmasin
        d = now.replace(hour=int(m.group(1)), minute=int(m.group(2)), second=0, microsecond=0)
        if d <= now:
            d += datetime.timedelta(days=1)
        return d.timestamp()
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M", "%d.%m.%Y %H:%M", "%Y-%m-%d"):
        try:
            d = datetime.datetime.strptime(t, fmt)
            if fmt == "%Y-%m-%d":
                d = d.replace(hour=9)
            return d.timestamp()
        except ValueError:
            continue
    return None


def add(when, text, repeat="none", session=None):
    ts = parse_when(when)
    text = " ".join((text or "").split())
    if ts is None:
        return 2, "Zaman anlasilmadi: %s. Ornek: 2026-12-24 10:00, 10:00, +90m" % when
    if repeat not in REPEATS:
        return 2, "Tekrar gecersiz. Secenekler: %s" % ", ".join(REPEATS)
    if not text or len(text) > 1000:
        return 2, "Metin bos ya da cok uzun."
    if ts < core.now() - 60 and repeat == "none":
        return 2, "Bu zaman gecmiste: %s" % core.iso(ts)[:16].replace("T", " ")
    rows = items()
    if len(rows) >= 100:
        return 1, "Cok fazla zamanlanmis is var (100). Once bazilarini sil."
    rec = {"id": secrets.token_hex(2), "when": ts, "text": text, "repeat": repeat, "created": core.now()}
    if session:
        from . import cc
        hits = cc.find(session)
        if len(hits) != 1:
            return 1, "Oturum bulunamadi ya da belirsiz: %s" % session
        rec.update({"session": hits[0]["session"], "session_title": hits[0]["title"]})
    rows.append(rec)
    _save(rows)
    core.event("schedule", "Zamanlandi: %s" % describe(rec)[:160])
    return 0, "Zamanlandi (%s): %s" % (rec["id"], describe(rec))


def describe(r):
    when = core.iso(r["when"])[:16].replace("T", " ")
    what = ("'%s' oturumuna yaz: %s" % (r.get("session_title") or r["session"][:8], r["text"])) if r.get("session") else r["text"]
    return "%s (%s) %s" % (when, REPEAT_TR.get(r.get("repeat"), "bir kez"), what)


def listing():
    rows = sorted(items(), key=lambda r: r["when"])
    return "\n".join("%s  %s" % (r["id"], describe(r)) for r in rows) or "Zamanlanmis is yok."


def remove(rid):
    rows = items()
    keep = [r for r in rows if r["id"] != rid]
    if len(keep) == len(rows):
        return 1, "Boyle bir kayit yok: %s" % rid
    _save(keep)
    return 0, "Silindi: %s" % rid


def _next(r):
    d = datetime.datetime.fromtimestamp(r["when"])
    while True:
        d += datetime.timedelta(days=7 if r["repeat"] == "weekly" else 1)
        if r["repeat"] == "weekdays" and d.weekday() >= 5:
            continue
        if d.timestamp() > core.now():
            return d.timestamp()


def tick():
    """Zamani gelenleri calistirir. Hatirlatma telefona yazilir (kullanici odadaysa sesli de soylenir).
    Oturum mesaji, zamanlandigi anda onaylanmis sayilir: gorev metni o an kayda gecmistir, sonradan degismez."""
    due = [dict(r) for r in items() if r["when"] <= core.now()]
    if not due:
        return
    # Once kayit ileri sarilir, sonra calistirilir: yavas bir is sirasinda eklenen yeni kayit kaybolmaz.
    rows = items()
    for r in rows:
        if r["when"] <= core.now():
            if r.get("repeat", "none") == "none":
                r["done"] = True
            else:
                r["when"] = _next(r)
    _save([r for r in rows if not r.get("done")])
    for r in due:
        ok = False
        try:
            ok = fire(r) is not False
        except Exception as e:  # noqa: BLE001
            core.event("schedule", "Zamanlanmis is basarisiz (%s): %s" % (r["id"], type(e).__name__))
        if not ok and r.get("session") and int(r.get("tries", 0)) < 5:
            # Oturum mesaji gonderilemedi (disk takili degil, giris dusmus): 10 dakika sonra yeniden dener.
            again = dict(r, when=core.now() + 600, tries=int(r.get("tries", 0)) + 1, repeat="none", id=r["id"] + "r")
            _save(items() + [again])


def fire(r):
    from . import cc, notify
    if r.get("session"):
        code, msg = cc.prepare(None, None, None, r["text"], r["session"], None)
        if code == 0:
            did = msg.split()[1]
            code, msg = cc.start_now(did)
        last = int(r.get("tries", 0)) >= 5
        if code == 0 or last or not r.get("tries"):
            notify.send_to_self("Zamanlanmış iş: '%s' oturumuna \"%s\" %s" % (
                r.get("session_title") or r["session"][:8], cc._mask(r["text"])[:200],
                "yazdım. Sonuç gelince bildiririm." if code == 0 else
                ("yazamadım, vazgeçtim: " if last else "yazamadım, 10 dakikada bir yeniden deneyeceğim: ") + msg[:200]), kind="schedule")
        core.event("schedule", "Oturum mesaji %s: %s" % ("gonderildi" if code == 0 else "gonderilemedi", r["id"]))
        return code == 0
    notify.send_to_self("Hatırlatma: %s" % cc._mask(r["text"]), kind="schedule", urgent=True)
    cc.announce(core.voc() + "hatırlatma: %s" % r["text"][:200], urgent=True)
    core.event("schedule", "Hatirlatma gonderildi: %s" % r["id"])
