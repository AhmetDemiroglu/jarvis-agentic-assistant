"""Saglik kontrolu: Jarvis'in parcalari calisiyor mu? Bozulan parcayi kullanici fark etmeden once haber verir.

Kontroller yereldir ve model cagirmaz (token harcamaz). Arka plan dongusu 5 dakikada bir calistirir. Bir sorun iki ardisik
kontrolde gorulurse bir kez bildirilir, duzelince bir kez daha haber verilir. Her sey yolundayken mesaj gelmez.
"""
import os
import shutil
import socket
import time

from . import core

STATE = core.p("state", "health.json")


def _age(path):
    try:
        return time.time() - os.path.getmtime(path)
    except OSError:
        return None


def _queue_age():
    """Bekleyen bildirim kac saniyedir gonderilemiyor? Kuyruk yerinde bosaltilir, dosya durur: bos dosya takilma degildir."""
    path = core.p("state", "send-queue.jsonl")
    try:
        return (time.time() - os.path.getmtime(path)) if os.path.getsize(path) else None
    except OSError:
        return None


def _port(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=1.5):
            return True
    except OSError:
        return False


def _pid_alive(path):
    try:
        os.kill(int(open(path).read().strip()), 0)
        return True
    except (OSError, ValueError):
        return False


def checks():
    """Donus: [(anahtar, ad, tamam_mi, ne yapmali)]. Kapali ozellik kontrol edilmez."""
    cfg = core.config()
    voice = cfg.get("voice") or {}
    out = []

    def add(key, name, ok, fix=""):
        out.append((key, name, bool(ok), "" if ok else fix))

    cache = core.cache_dir()
    add("disk", "Önbellek klasörü", os.path.isdir(cache), "Klasör yok: harici diskteyse disk takılı değil.")
    try:
        free = shutil.disk_usage(core.home()).free / 1e9
        add("space", "Boş alan", free > 3, "İç diskte %.1f GB kaldı: toplantı kayıtları yazılamayabilir." % free)
    except OSError:
        pass
    try:
        from . import absence
        if absence.conf()["keep_awake"]:
            add("awake", "Uyku engeli", absence.awake_held(), "Tutulmuyor: Mac boşta kalınca uyuyabilir. `jarvis restart`.")
    except Exception:  # noqa: BLE001
        pass
    add("dispatcher", "Mesaj dinleyici", _pid_alive(core.p("state", "dispatcher.pid")),
        "Çalışmıyor: gözetmen yeniden başlatmalı. Olmazsa `jarvis restart`.")
    q = _queue_age()
    add("queue", "Bildirim gönderimi", q is None or q < 180, "Bildirimler %d saniyedir gönderilemiyor." % int(q or 0))
    try:
        from . import channel
        if channel.active() == "telegram":
            ok, _ = channel.tg_call("getMe", timeout=6)
            add("telegram", "Telegram bağlantısı", ok, "Bot cevap vermiyor: internet ya da bot anahtarı.")
    except Exception:  # noqa: BLE001
        pass
    if voice.get("enabled"):
        a = _age(core.p("state", "voice.json"))
        alive = a is not None and a < 20
        add("listener", "Ses dinleyici", alive, "Çalışmıyor ya da takıldı: `jarvis restart`.")
        vh = core.read_json(core.p("state", "voice-health.json"), {}) or {}
        add("mic", "Mikrofon", vh.get("ok", True), vh.get("why") or "Mikrofon açılamadı.")
        if alive:
            add("stt", "Konuşma tanıma", _port(7734), "Tanıma sunucusu cevap vermiyor: dinleyici yeniden başlatmalı.")
        add("meeting", "Toplantı kaydı yardımcısı", os.path.exists(os.path.join(core.REPO, "voice", "bin", "meeting")),
            "Derlenmemiş: voice/build-meeting.sh")
        if alive:
            # Soz kesme ariza olarak bildirilmez. 21 Aralik'ta bu satir "yanki giderici devrede degil" diye uc kez uyari
            # yolladi. Sonuncusunda Jarvis kulakliktaydi: orada macOS yanki gidericisi bilerek kullanilmaz, soz kesme
            # yazilimla calisiyordu. Yani kontrol yanlis soruyu soruyordu ("yanki giderici acik mi") ve kullanicinin
            # yapabilecegi bir sey yoktu. Durum burada yalniz bilgi olarak gorunur.
            add("barge", "Söz kesme: " + BARGE.get(vh.get("barge") or ("sistem" if vh.get("duplex", True) else "kisayol"), "bilinmiyor"), True)
    try:
        from . import presence
        if presence.conf()["enabled"] and voice.get("enabled"):
            import subprocess
            st = presence.state()
            run = subprocess.run(["/usr/bin/pgrep", "-f", _proc_pattern("presence.py")], capture_output=True).returncode == 0
            add("camera", "Kamera", run and st.get("camera", "ok") == "ok",
                "Kamera süreci çalışmıyor." if not run else "Kamera açılamıyor (%s): izin ya da kamera başka uygulamada." % st.get("camera"))
    except Exception:  # noqa: BLE001
        pass
    return out


def text():
    from . import power
    if power.is_off():
        return "Sağlık: Jarvis kapalı, kontrol yapılmadı. " + power.status_text()
    rows = checks()
    bad = [r for r in rows if not r[2]]
    head = "Sağlık: %d kontrol, %s" % (len(rows), ("%d sorun" % len(bad)) if bad else "hepsi yolunda")
    return head + "".join("\n- %s: %s" % (r[1], "tamam" if r[2] else r[3]) for r in rows)


# ----------------------------------------------------------------- kendi kendini onarma

def _busy():
    """Dinleyiciyi su an yeniden baslatmak kullaniciyi keser mi? (toplanti kaydi, suren konusma)"""
    try:
        from . import meeting
        # Kayit suruyor ve dinleyici calisiyorsa dokunulmaz. Dinleyici donduysa kayit zaten yazilmiyordur: yeniden
        # baslatmak kaydi kurtarir (29 Aralik: donan dinleyici kayit acik diye 10 dakika yeniden baslatilmadi).
        age = _age(core.p("state", "voice.json"))
        if meeting.is_on() and age is not None and age < 20:
            return True
    except Exception:  # noqa: BLE001
        pass
    v = core.read_json(core.p("state", "voice.json"), {}) or {}
    return v.get("state") in ("listening", "thinking", "speaking") and time.time() - float(v.get("ts", 0)) < 5


def _proc_pattern(name):
    """Jarvis'in kendi sureci: `<python> <repo>/voice/<name>`. Yalniz dosya adina bakmak, komut satirinda o ad gecen baska
    bir sureci (o dosyayi acmis baska bir program, gorev metninde adi gecen bir oturum) da eslestirir ve kapatirdi."""
    import re
    return "ython[^ ]* %s$" % re.escape(os.path.join(core.REPO, "voice", name))


def _kill(name):
    import subprocess
    r = subprocess.run(["/usr/bin/pkill", "-f", _proc_pattern(name)], capture_output=True)
    return r.returncode == 0


def restart_listener():
    """Ses dinleyiciyi kapatir: gozetmen 15 saniyede yeniden baslatir. Mikrofon, tanima sunucusu ve yanki giderici yeniden acilir."""
    if _busy():
        return None
    try:
        os.unlink(core.p("state", "duplex-failed.json"))     # yanki giderici bir sonraki acilista yeniden denensin
    except OSError:
        pass
    return "ses dinleyiciyi yeniden başlattım" if _kill("listener.py") else None


def restart_camera():
    """Kamera surecini kapatir: dinleyici 30 saniye icinde yenisini acar."""
    return "kamera sürecini yeniden başlattım" if _kill("presence.py") else None


def restart_dispatcher():
    try:
        os.kill(int(open(core.p("state", "dispatcher.pid")).read().strip()), 15)
        return "mesaj dinleyiciyi yeniden başlattım"
    except (OSError, ValueError):
        return None        # surec zaten yok: gozetmen kendisi baslatir


def reset_awake():
    from . import absence
    absence._keeper["proc"] = None
    return "uyku engelini yeniden kurdum" if absence.keep_awake() else None


# Soz kesme (yanki giderici) burada onarilmaz: dinleyici onu kendisi yeniden dener (aygit degisince ve 30 dakikada bir).
REPAIR = {"listener": restart_listener, "mic": restart_listener, "stt": restart_listener,
          "camera": restart_camera, "awake": reset_awake}
REPAIR_MAX = 4          # gunde anahtar basina en fazla bu kadar onarim denemesi: bozuk parca surekli yeniden baslatilmaz
WAIT = {"camera": 6, "duplex": 8}    # kamera baska uygulamadayken acilamaz, yanki giderici bir kez yeniden denenir: ariza sayilmadan once beklenir


BARGE = {"sistem": "sesle (macOS yankı gidericisi)", "yazilim": "sesle (kulaklık)",
         "kisayol": "Command+J ile (bu hoparlörde sesle kesilemiyor)"}
AGAIN = 6 * 3600        # ayni parca icin ikinci uyari en erken bu kadar saniye sonra: gidip gelen ariza mesaj yagdirmaz


def _incident(key, fails, tried):
    """Kendi onaramadigi ariza: teshis oturumu icin kayit birakir (selfcare). Kayit yazilamazsa uyari yine gider."""
    try:
        from . import selfcare
        selfcare.note(key, kontrol_sayisi=int(fails), onarim_denendi=bool(tried))
    except Exception:  # noqa: BLE001
        pass


def tick(repair=None):
    """Arka plan dongusu cagirir. Sorun iki kontrolde surerse once kendisi onarmayi dener (varsa). Onarim tutarsa
    kullaniciya yazilmaz, yalniz olay kaydina gecer. Tutmazsa ne denedigini soyleyerek bir kez bildirir, duzelince
    hangi uyarinin kapandigini soyler. Her sey yolundayken mesaj gelmez."""
    from . import power
    if power.is_off():       # kapaliyken parcalar bilerek durur: ariza sayilmaz, onarilmaz
        return
    repair = REPAIR if repair is None else repair
    st = core.read_json(STATE, {}) or {}
    fails, told, tried = st.get("fails") or {}, st.get("told") or {}, st.get("tried") or {}
    last, hushed = st.get("last") or {}, st.get("hushed") or []       # son uyari zamani; sessizce isaretlenenler
    day = st.get("day") if (st.get("day") or {}).get("date") == core.today() else {"date": core.today()}
    rows = checks()
    new, fixed = [], []
    for key, name, ok, fix in rows:
        if ok:
            fails.pop(key, None)
            did = tried.pop(key, None)
            was = told.pop(key, None)
            if key in hushed:              # uyarisi yazilmamisti: duzeldigi de yazilmaz
                hushed.remove(key)
                was = None
            if was:
                fixed.append("%s (%s'de bildirmiştim%s)" % (name, time.strftime("%H:%M", time.localtime(float(was))),
                                                           ", " + did + " ve geçti" if did else ", kendiliğinden geçti"))
            elif did:
                core.event("health", "Kendim duzelttim: %s (%s)" % (name, did))
            continue
        fails[key] = n = int(fails.get(key, 0)) + 1
        first = max(2, int(WAIT.get(key, 2)))
        if n >= first and key not in tried and key not in told and key in repair and int(day.get(key, 0)) < REPAIR_MAX:
            try:
                did = repair[key]()
            except Exception:  # noqa: BLE001
                did = None
            if did:
                tried[key], day[key] = did, int(day.get(key, 0)) + 1
                fails[key] = first        # onarimdan sonra iki kontrol daha beklenir
                continue
        if key not in told and n >= first + (2 if key in tried else 0):
            told[key] = core.now()
            if core.now() - float(last.get(key, 0)) < AGAIN:
                # Bu parca icin kisa sure once uyari gitti (ariza gidip geliyor): ayni mesaj yeniden yazilmaz.
                hushed.append(key)
                core.event("health", "Yineleyen sorun, yeniden bildirilmedi: %s" % name)
                continue
            last[key] = core.now()
            new.append("- **%s:** %s%s" % (name, fix, (" Denedim: %s, düzelmedi." % tried[key]) if key in tried else ""))
            _incident(key, n, tried.get(key))
        elif key in hushed and core.now() - float(last.get(key, 0)) >= AGAIN:
            # Susturulan sorun hala suruyor ve susma suresi doldu: artik gidip gelen bir ariza degil, kalici. Bildirilir.
            hushed.remove(key)
            last[key] = core.now()
            new.append("- **%s:** %s%s" % (name, fix, (" Denedim: %s, düzelmedi." % tried[key]) if key in tried else ""))
            _incident(key, n, tried.get(key))
    live = {r[0] for r in rows}
    for d_ in (fails, told, tried):        # artik kontrol edilmeyen parcalarin eski kaydi kalmasin
        for k in [k for k in d_ if k not in live]:
            d_.pop(k)
    hushed = [k for k in hushed if k in told]
    core.write_json(STATE, {"ts": core.now(), "fails": fails, "told": told, "tried": tried, "day": day,
                            "last": last, "hushed": hushed,
                            "rows": [{"name": r[1], "ok": r[2], "fix": r[3]} for r in rows]})
    from . import notify
    if new:
        notify.send_to_self("UYARI: Sağlık kontrolü %d sorun buldu\n%s" % (len(new), "\n".join(new)), kind="health", urgent=True)
        core.event("health", "Sorun: %d" % len(new))
    if fixed:
        notify.send_to_self("Düzeldi: %s" % ", ".join(fixed), kind="health")
    return len(new), len(fixed)
