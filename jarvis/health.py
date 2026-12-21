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
    q = _age(core.p("state", "send-queue.jsonl"))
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
        d = core.read_json(core.p("state", "duplex-failed.json"), {}) or {}
        if voice.get("duplex"):
            add("duplex", "Söz kesme", core.now() - float(d.get("ts", 0)) > 900, "Yankı giderici açılamadı: %s" % (d.get("why") or "")[:120])
    try:
        from . import presence
        if presence.conf()["enabled"] and voice.get("enabled"):
            import subprocess
            st = presence.state()
            run = subprocess.run(["/usr/bin/pgrep", "-f", "voice/presence.py"], capture_output=True).returncode == 0
            add("camera", "Kamera", run and st.get("camera", "ok") == "ok",
                "Kamera süreci çalışmıyor." if not run else "Kamera açılamıyor (%s): izin ya da kamera başka uygulamada." % st.get("camera"))
    except Exception:  # noqa: BLE001
        pass
    return out


def text():
    rows = checks()
    bad = [r for r in rows if not r[2]]
    head = "Sağlık: %d kontrol, %s" % (len(rows), ("%d sorun" % len(bad)) if bad else "hepsi yolunda")
    return head + "".join("\n- %s: %s" % (r[1], "tamam" if r[2] else r[3]) for r in rows)


def tick():
    """Arka plan dongusu cagirir. Yeni ve kalici sorunu bir kez, duzelmeyi bir kez bildirir."""
    st = core.read_json(STATE, {}) or {}
    fails, told = st.get("fails") or {}, st.get("told") or {}
    rows = checks()
    new, fixed = [], []
    for key, name, ok, fix in rows:
        if ok:
            fails.pop(key, None)
            if told.pop(key, None):
                fixed.append(name)
            continue
        fails[key] = int(fails.get(key, 0)) + 1
        if fails[key] >= 2 and key not in told:
            told[key] = core.now()
            new.append("- **%s:** %s" % (name, fix))
    core.write_json(STATE, {"ts": core.now(), "fails": fails, "told": told,
                            "rows": [{"name": r[1], "ok": r[2], "fix": r[3]} for r in rows]})
    from . import notify
    if new:
        notify.send_to_self("UYARI: Sağlık kontrolü %d sorun buldu\n%s" % (len(new), "\n".join(new)), kind="health", urgent=True)
        core.event("health", "Sorun: %d" % len(new))
    if fixed:
        notify.send_to_self("Düzeldi: %s" % ", ".join(fixed), kind="health")
    return len(new), len(fixed)
