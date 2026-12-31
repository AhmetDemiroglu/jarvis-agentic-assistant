"""Guc tusu: Jarvis'i bekleme durumuna alir ve geri acar.

Kapaliyken ses dinleyici, kamera, konusma tanima ve mesaj dinleyici calismaz. Arka plan isleri de durur: bildirim
gonderimi, hatirlatma, disaridayim kontrolu, saglik kontrolu, sabah ozeti. Yalniz arayuz sureci ayakta kalir, cunku acma
tusu oradadir. Gonderilecek bildirimler silinmez: kuyrukta bekler, acilinca gider. Calisan alt oturumlara dokunulmaz.

Durum kalicidir: Mac yeniden baslasa da kapali kalir. Arayuzdeki tus ve `jarvis start` acar. Modele acik bir komutu yoktur:
kapatma ve acma yalniz kullanicinin elindedir.

Roller (mesaj dinleyici, ses) gozetmenin altinda calisir ve kapaninca yeniden acilir. Bu yuzden kapatma iki adimdir: bayrak
yazilir, surecler kapatilir. Yeniden acilan rol acilista bayragi gorur ve bekler (wait_on). Tmux ve LaunchAgent'lara
dokunulmaz: `jarvis stop` arayuz surecini de kapatirdi, geri acacak tus kalmazdi.
"""
import os
import re
import subprocess
import time

from . import core

STT_PORT = 7734       # voice/listener.py ile ayni: tanima sunucusu dinleyicinin cocugudur, dinleyici kapaninca yetim kalir


def _path():
    return core.p("state", "power.json")


def state():
    return core.read_json(_path(), {}) or {}


def is_off():
    return bool(state().get("off"))


def wait_on(poll=2.0):
    """Rol acilislari burada bekler: kapaliyken hicbir sey yuklenmez (mikrofon, kamera, model, mesaj kanali)."""
    while is_off():
        time.sleep(poll)


def _patterns():
    """Jarvis'in kendi ses surecleri. Desenler bu kopyanin yoluna baglidir: adinda ayni dosya gecen baska surec eslesmez."""
    v = re.escape(os.path.join(core.REPO, "voice"))
    return [r"ython[^ ]* %s/listener\.py$" % v,          # once dinleyici: cocuklarini yeniden acmasin
            r"ython[^ ]* %s/presence\.py$" % v,          # kamera
            r"^%s/bin/duplex( |$)" % v,                  # mikrofon yardimcilari
            r"ython[^ ]* %s/tts_servers/[a-z_]+\.py" % v,    # yerel ses motorlari
            r"whisper-server .*--port %d( |$)" % STT_PORT]


def _dispatcher_pid():
    """Kayitli surec gercekten mesaj dinleyici mi? Eski bir kayit baska bir surece denk gelmis olabilir."""
    try:
        pid = int(open(core.p("state", "dispatcher.pid")).read().strip())
        cmd = subprocess.run(["/bin/ps", "-o", "command=", "-p", str(pid)], capture_output=True, text=True, timeout=5).stdout
    except (OSError, ValueError, subprocess.SubprocessError):
        return None
    return pid if "--channels" in cmd or "_dispatcher" in cmd else None


def stop_roles():
    """Kapaliyken calismamasi gereken surecleri kapatir. Donus: kapatilan parca sayisi."""
    n = 0
    pid = _dispatcher_pid()
    if pid:
        try:
            os.kill(pid, 15)
            n += 1
        except OSError:
            pass
    try:
        os.unlink(core.p("state", "dispatcher.pid"))     # sonraki yoklama eski numarayi bir daha oldurmesin
    except OSError:
        pass
    for pat in _patterns():
        try:
            if subprocess.run(["/usr/bin/pkill", "-f", pat], capture_output=True, timeout=10).returncode == 0:
                n += 1
        except (OSError, subprocess.SubprocessError):
            pass
    return n


def enforce():
    """Arayuz dongusu kapaliyken araliklarla cagirir. Bir rol tam acilis aninda yakalanmis olabilir (bayragi okudu, sonra
    kapatma geldi): kapali, kapali kalir."""
    return stop_roles() if is_off() else 0


def turn_off(by=""):
    """Donus: (oldu mu, kullaniciya soylenecek soz)."""
    if is_off():
        return True, "Jarvis zaten kapalı."
    try:
        from . import meeting
        why = meeting.busy()
        if why == "kayit":
            # Kayit surerken kapatmak yarim dokum birakir: once kayit duzgun kapanmali.
            return False, "Toplantı kaydı sürüyor. Önce kaydı kapat, sonra Jarvis'i kapat."
        if why == "dokum":
            return False, "Toplantı dökümü hazırlanıyor. Hazır olunca mesaj gelir, sonra kapatabilirsin."
    except Exception:  # noqa: BLE001
        pass
    core.write_json(_path(), {"off": True, "ts": core.now(), "by": by})
    core.event("power", "Jarvis kapatildi (%s)" % (by or "bilinmiyor"))
    stop_roles()
    return True, "Jarvis kapalı: dinlemiyor, konuşmuyor, mesajlara bakmıyor."


def turn_on(by=""):
    if not is_off():
        return True, "Jarvis zaten açık."
    core.write_json(_path(), {"off": False, "ts": core.now(), "by": by})
    core.event("power", "Jarvis acildi (%s)" % (by or "bilinmiyor"))
    return True, "Jarvis açılıyor. Ses dinleyici yarım dakika içinde hazır olur."


def status_text():
    st = state()
    if not st.get("off"):
        return "Jarvis açık."
    return "Jarvis KAPALI (%s). Açmak için arayüzdeki tuş ya da `jarvis start`." % core.iso(st.get("ts"))[:16].replace("T", " ")
