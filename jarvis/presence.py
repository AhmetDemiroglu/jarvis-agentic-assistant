"""Varlik durumu (kamera): kim geldi, yabanciya kisit. Kamera sureci voice/presence.py'dir, bu modul yalniz
durum dosyasini okur ve yazar (guard ve HUD ic diskten, kamerasiz okur).

Yuz tanima bir nezaket kapisidir, guvenlik siniri degildir: web kamerasi fotografi gercek yuzden ayiramaz.
Riskli isler yine iMessage onay koduyla acilir."""
from . import core

DEFAULTS = {"enabled": True, "idle_minutes": 10, "greet": True, "lock_strangers": True, "live_control": True, "watch": "motion",
            "threshold": 0.42, "absence_minutes": 3, "greet_cooldown_minutes": 10, "stranger_minutes": 30, "lat": 41.01, "lon": 28.98, "city": "Istanbul"}


def conf():
    c = dict(DEFAULTS)
    c.update(core.config().get("presence") or {})
    return c


def state():
    return core.read_json(core.p("state", "presence.json"), {}) or {}


def face_file():
    return core.p("security", "face.npy")


def locked():
    """Son gorulen kisi taninmadiysa ve bu yeniyse True: sesli kanalda ozel ve kritik isler kapanir."""
    c = conf()
    if not c["enabled"] or not c["lock_strangers"]:
        return False
    st = state()
    return st.get("who") == "stranger" and core.now() - float(st.get("ts", 0)) < float(c["stranger_minutes"]) * 60


def look(wait=8.0):
    """Kameraya simdi bir kez baktirir ve sonucu bekler. Donus: (kim, benzerlik) ya da (None, 0) kamera cevap vermediyse.
    kim: owner | stranger | unknown (yuz gorulmedi)."""
    import time
    t0 = core.now()
    command(check=True)
    end = time.time() + wait
    while time.time() < end:
        time.sleep(0.25)
        lc = state().get("last_check") or {}
        if float(lc.get("ts", 0)) >= t0:
            return lc.get("who"), float(lc.get("score", 0))
    return None, 0.0


def look_text():
    c = conf()
    if not c["enabled"]:
        return "Kamera kapali: kimin konustugunu goremem."
    if not state().get("enrolled"):
        return "Yuz tanitilmamis: kamerada kimseyi taniyamam."
    who, score = look()
    if who == "owner":
        return "Kamera simdi bakti: kullanici yuzunden TANINDI (benzerlik %.2f, esik %.2f)." % (score, float(c["threshold"]))
    if who == "stranger":
        return "Kamera simdi bakti: bir yuz var ama kullanici olarak TANINMADI (benzerlik %.2f, esik %.2f)." % (score, float(c["threshold"]))
    if who == "unknown":
        return "Kamera simdi bakti: kadrajda yuz yok, kimin konustugu belirsiz."
    return "Kamera su an cevap vermedi (baska bir is yapiyor olabilir). Biraz sonra yeniden dene."


def command(**cmd):
    core.write_json(core.p("state", "presence-cmd.json"), cmd)
