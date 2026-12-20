"""Jarvis'in Claude Code'a gitmeden, kendi basina ve aninda yaptigi Mac isleri. Hepsi LLM'siz, dar ve geri alinabilir:
durum okuma, uygulama acma, adres acma, ses duzeyi, ekrani kilitleme. Dosya silme, komut calistirma yok."""
import os
import re
import shutil
import subprocess

from . import core


def _extra_disks():
    """Proje kok klasoru harici diskteyse o disk de raporlanir."""
    parts = core.dev_root().split("/")
    return [(parts[2], "/Volumes/" + parts[2])] if len(parts) > 2 and parts[1] == "Volumes" else []


def _run(args, timeout=8):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except Exception:  # noqa: BLE001
        return ""


def status():
    lines = []
    batt = _run(["/usr/bin/pmset", "-g", "batt"])
    m = re.search(r"(\d+)%;\s*([a-zA-Z ]+);", batt)
    if m:
        lines.append("Pil: yuzde %s, %s" % (m.group(1), {"charging": "sarj oluyor", "discharging": "pilde", "charged": "dolu",
                                                        "AC attached": "prizde"}.get(m.group(2).strip(), m.group(2).strip())))
    for name, path in [("Mac diski", os.path.expanduser("~"))] + _extra_disks():
        try:
            u = shutil.disk_usage(path)
            lines.append("%s: %d GB bos, yuzde %d dolu" % (name, u.free / 1e9, 100 * u.used / u.total))
        except OSError:
            lines.append("%s: takili degil" % name)
    wifi = _run(["/usr/sbin/ipconfig", "getsummary", "en0"])
    m = re.search(r"\bSSID : (.+)", wifi)
    if m and "redacted" not in m.group(1):
        lines.append("Wi-Fi: %s" % m.group(1).strip())
    up = _run(["/usr/bin/uptime"])
    m = re.search(r"up\s+(.+?),\s+\d+ user", up)
    load = re.search(r"load averages?: ([\d.,]+)", up)
    lines.append("Acik kalma: %s, yuk: %s" % (m.group(1) if m else "?", load.group(1) if load else "?"))
    top = _run(["/bin/ps", "-Aceo", "pcpu,comm", "-r"]).splitlines()[1:4]
    lines.append("En cok islemci kullanan: " + ", ".join("%s (%%%s)" % (" ".join(t.split()[1:]), t.split()[0]) for t in top if t.split()))
    apps = _run(["/usr/bin/osascript", "-e", 'tell application "System Events" to get name of (processes where background only is false)'])
    if apps:
        lines.append("Acik uygulamalar: " + apps[:300])
    vol = _run(["/usr/bin/osascript", "-e", "output volume of (get volume settings)"])
    if vol:
        lines.append("Ses duzeyi: %s" % vol)
    return 0, "\n".join(lines)


def _apps():
    out = {}
    for root in ("/Applications", "/System/Applications", os.path.expanduser("~/Applications"), "/Applications/Utilities",
                 "/System/Applications/Utilities"):
        try:
            for n in os.listdir(root):
                if n.endswith(".app"):
                    out.setdefault(n[:-4].lower(), os.path.join(root, n))
        except OSError:
            pass
    return out


def open_app(name):
    q = " ".join((name or "").lower().split())
    apps = _apps()
    hits = [k for k in apps if k == q] or [k for k in apps if q and q in k]
    if len(hits) != 1:
        return 1, ("Uygulama bulunamadi: %s" % name) if not hits else "Birden fazla eslesme: " + ", ".join(sorted(hits)[:6])
    subprocess.run(["/usr/bin/open", apps[hits[0]]], timeout=10)
    return 0, "Actim: %s" % os.path.basename(apps[hits[0]])[:-4]


def open_url(url):
    if not re.match(r"^https?://[^\s]{1,400}$", url or ""):
        return 2, "Yalniz http ve https adresi acilir."
    subprocess.run(["/usr/bin/open", url], timeout=10)
    return 0, "Tarayicida actim."


def volume(level):
    if level in ("mute", "sessiz"):
        _run(["/usr/bin/osascript", "-e", "set volume output muted true"])
        return 0, "Sesi kapattim."
    try:
        v = max(0, min(100, int(level)))
    except (TypeError, ValueError):
        return 2, "Ses duzeyi 0 ile 100 arasinda bir sayi olmali."
    _run(["/usr/bin/osascript", "-e", "set volume output muted false", "-e", "set volume output volume %d" % v])
    return 0, "Ses duzeyi %d." % v


def lock():
    subprocess.run(["/usr/bin/pmset", "displaysleepnow"], timeout=10)
    return 0, "Ekrani kapattim."
