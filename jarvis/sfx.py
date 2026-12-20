"""Kisa arayuz sesleri. Hepsi burada matematikle uretilir (hazir paket, film sesi ya da indirilen dosya yok).
Yalniz standart kutuphane: hem ses motoru hem HUD sureci kullanir. Dosyalar bir kez uretilir, afplay ile calinir.

Sesler bilerek kisik ve kisadir: bir sey oldugunu duyurur, dikkat cekmez.
  heard  : sozun alindi (iki kisa yukselen nota)
  work   : is suruyor (alcak, seyrek nabiz, en fazla ~10 sn)
  notice : sesli duyurudan once (iki notali can)
  sleep  : sohbet penceresi kapandi (alcalan kisa ses)
  error  : bir sey olmadi (iki alcak nota)
"""
import math
import os
import struct
import subprocess
import wave

from . import core

SR = 44100
VERSION = 3
SETS = {"derin": "Derin (alçak, yumuşak)", "klasik": "Klasik (iki notalı)"}
NAMES = ("heard", "work", "notice", "sleep", "error")
LABELS = {"heard": "Duydum", "work": "Çalışıyor", "notice": "Duyuru", "sleep": "Pencere kapandı", "error": "Hata"}


def _buf(seconds):
    return [0.0] * int(SR * seconds)


def _note(buf, at, freq, dur, amp, tau, partials=((1.0, 1.0),), attack=0.006, freq_end=None):
    """Yumusak baslayan, ustel sonen nota. freq_end verilirse perde kayar."""
    start, n = int(at * SR), int(dur * SR)
    phase = [0.0] * len(partials)
    for i in range(n):
        if start + i >= len(buf):
            break
        t = i / SR
        f = freq if freq_end is None else freq + (freq_end - freq) * (i / n)
        env = min(1.0, t / attack) * math.exp(-t / tau) * min(1.0, (n - i) / (0.01 * SR))
        s = 0.0
        for k, (mult, gain) in enumerate(partials):
            phase[k] += 2 * math.pi * f * mult / SR
            s += gain * math.sin(phase[k])
        buf[start + i] += amp * env * s


def _echo(buf, taps=((0.085, 0.20), (0.17, 0.09))):
    """Iki kisik yanki: ses kuru ve oyuncak gibi durmasin."""
    out = list(buf)
    for delay, gain in taps:
        d = int(delay * SR)
        for i in range(d, len(buf)):
            out[i] += buf[i - d] * gain
    return out


def _noise(buf, at, dur, amp, cut0, cut1, attack=0.02, seed=7):
    """Suzulmus hisirti: kesim frekansi cut0'dan cut1'e kayar. Nefes ve ruzgar gibi, nota degil."""
    import random
    rng, start, n, y = random.Random(seed), int(at * SR), int(dur * SR), 0.0
    for i in range(n):
        if start + i >= len(buf):
            break
        q = i / n
        a = min(1.0, 2 * math.pi * (cut0 + (cut1 - cut0) * q) / SR)
        y += a * (rng.uniform(-1, 1) - y)                        # tek kutuplu alcak geciren
        env = min(1.0, (i / SR) / attack) * math.sin(math.pi * min(1.0, q)) ** 1.5
        buf[start + i] += amp * env * y * 3.0


def _make_deep(name):
    """Derin takim: zil ve nota yok. Alcak vurus, hisirti ve yavas acilan ton: telefon bildirimine benzemesin."""
    if name == "heard":            # kisa, alcak bir "tok"
        b = _buf(0.3)
        _note(b, 0.0, 190.0, 0.11, 0.6, 0.035, ((1, 1), (2, 0.2)), attack=0.004, freq_end=105.0)
        _noise(b, 0.0, 0.05, 0.10, 2400, 900, attack=0.002)
        return _echo(b, ((0.07, 0.12),))
    if name == "notice":           # yavas acilan iki sesli ton, vurus yok
        b = _buf(1.2)
        _note(b, 0.0, 174.6, 1.0, 0.34, 0.42, ((1, 1), (2, 0.18)), attack=0.16)
        _note(b, 0.05, 261.6, 1.0, 0.22, 0.40, ((1, 1), (1.004, 0.8)), attack=0.2)
        _noise(b, 0.0, 0.7, 0.05, 700, 2600, attack=0.2)
        return _echo(b, ((0.12, 0.18), (0.24, 0.08)))
    if name == "sleep":            # alcalan nefes
        b = _buf(0.8)
        _noise(b, 0.0, 0.6, 0.16, 2200, 260, attack=0.05)
        _note(b, 0.0, 150.0, 0.5, 0.26, 0.2, attack=0.06, freq_end=82.0)
        return _echo(b, ((0.1, 0.14),))
    if name == "error":            # iki boguk vurus
        b = _buf(0.6)
        _note(b, 0.0, 120.0, 0.13, 0.6, 0.05, ((1, 1), (2, 0.25)), attack=0.004, freq_end=92.0)
        _note(b, 0.17, 104.0, 0.2, 0.6, 0.07, ((1, 1), (2, 0.25)), attack=0.004, freq_end=74.0)
        return _echo(b, ((0.08, 0.1),))
    if name == "work":             # uzak, yavas bir nabiz ve nefes
        b = _buf(10.0)
        t, k = 0.0, 0
        while t < 9.0:
            _note(b, t, 82.4, 1.0, 0.34, 0.32, ((1, 1), (2, 0.1)), attack=0.08)
            _noise(b, t + 0.2, 0.9, 0.035, 500, 1500, attack=0.3, seed=k + 3)
            t, k = t + 1.5, k + 1
        n, fade = len(b), int(1.5 * SR)
        for i in range(fade):
            b[n - 1 - i] *= i / fade
        return b
    raise KeyError(name)


def _make(name, kind="derin"):
    if kind != "klasik":
        return _make_deep(name)
    if name == "heard":
        b = _buf(0.5)
        _note(b, 0.0, 1046.5, 0.09, 0.5, 0.045, ((1, 1), (2, 0.12)))
        _note(b, 0.075, 1568.0, 0.16, 0.45, 0.06, ((1, 1), (2, 0.10)))
        return _echo(b)
    if name == "notice":
        b = _buf(1.1)
        bell = ((1, 1), (2.01, 0.22), (3.0, 0.07))
        _note(b, 0.0, 880.0, 0.9, 0.42, 0.26, bell)
        _note(b, 0.13, 1318.5, 0.9, 0.36, 0.30, bell)
        return _echo(b)
    if name == "sleep":
        b = _buf(0.7)
        _note(b, 0.0, 784.0, 0.34, 0.42, 0.16, ((1, 1), (2, 0.08)), attack=0.03, freq_end=523.3)
        return _echo(b)
    if name == "error":
        b = _buf(0.7)
        dull = ((1, 1), (3, 0.14))
        _note(b, 0.0, 311.1, 0.14, 0.5, 0.09, dull)
        _note(b, 0.16, 233.1, 0.3, 0.5, 0.13, dull)
        return _echo(b)
    if name == "work":
        b = _buf(10.0)
        t, k = 0.0, 0
        while t < 9.2:
            _note(b, t, 196.0, 0.7, 0.30, 0.22, ((1, 1), (2, 0.15)), attack=0.02)
            if k % 2:
                _note(b, t + 0.55, 1568.0, 0.3, 0.06, 0.10)
            t, k = t + 1.1, k + 1
        n = len(b)
        fade = int(1.5 * SR)
        for i in range(fade):       # sona dogru kendiliginden soner
            b[n - 1 - i] *= i / fade
        return _echo(b)
    raise KeyError(name)


def kind():
    k = (core.config().get("voice") or {}).get("sfx_set") or "derin"
    return k if k in SETS else "derin"


def path(name):
    return core.p("state", "sfx", "%s-%s-v%d.wav" % (kind(), name, VERSION))


def ensure():
    os.makedirs(core.p("state", "sfx"), exist_ok=True)
    for name in NAMES:
        p = path(name)
        if os.path.exists(p):
            continue
        b = _make(name, kind())
        peak = max(1e-6, max(abs(x) for x in b))
        scale = (0.35 if name == "work" else 0.6) / peak * 32767
        tmp = p + ".tmp"
        with wave.open(tmp, "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(struct.pack("<%dh" % len(b), *[int(x * scale) for x in b]))
        os.replace(tmp, p)


def play(name, wait=False, force=False):
    """Calar ve sureci dondurur (kesmek icin stop). Kapaliysa ya da hata olursa sessizce None doner."""
    try:
        conf = core.config().get("voice") or {}
        if name not in NAMES or (not force and not conf.get("sfx", True)):
            return None
        from . import quiet
        if quiet.is_on():       # sessiz mod: deneme dugmesi dahil hicbir efekt calmaz
            return None
        ensure()
        vol = min(1.0, max(0.02, float(conf.get("sfx_volume", 0.3))))
        proc = subprocess.Popen(["/usr/bin/afplay", "-v", "%.2f" % vol, path(name)],
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if wait:
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.terminate()
        return proc
    except Exception:  # noqa: BLE001
        return None


def stop(proc):
    try:
        if proc is not None and proc.poll() is None:
            proc.terminate()
    except Exception:  # noqa: BLE001
        pass
