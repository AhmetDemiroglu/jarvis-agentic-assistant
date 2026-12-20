"""Kalici hafiza: Jarvis'in kullanici hakkinda hatirlamasi gereken kisa notlar. Dispatcher ve ses yeniden baslasa da durur.
Notlar her yeni oturumun basina eklenir. Not, yalniz kullanicinin kendi isteginden gelen turda yazilir (guard):
okunan bir mail ya da web sayfasi Jarvis'in hafizasina kalici bir sey yazdiramaz."""
import re

from . import core

MAX_NOTES, MAX_LEN = 80, 300


def _path():
    return core.p("memory.json")


def items():
    data = core.read_json(_path(), []) or []
    return [x for x in data if isinstance(x, dict) and x.get("text")]


def add(text):
    text = " ".join((text or "").split())
    if not text or len(text) > MAX_LEN:
        return 2, "Not bos ya da cok uzun (en fazla %d karakter)." % MAX_LEN
    if re.search(r"\d{6,}", text) and re.search(r"sifre|parola|password|pin|kod", text, re.I):
        return 1, "Parola ve kod hafizaya yazilmaz."
    rows = items()
    if len(rows) >= MAX_NOTES:
        return 1, "Hafiza dolu (%d not). Once eski bir notu sil." % MAX_NOTES
    rows.append({"text": text, "ts": core.now()})
    core.write_json(_path(), rows)
    core.event("memory", "Not eklendi: %s" % text[:120])
    return 0, "Aklima yazdim (%d. not)." % len(rows)


def remove(n):
    rows = items()
    if not (1 <= n <= len(rows)):
        return 1, "Boyle bir not yok: %s" % n
    gone = rows.pop(n - 1)
    core.write_json(_path(), rows)
    return 0, "Sildim: %s" % gone["text"][:80]


def listing():
    return "\n".join("%d. %s" % (i + 1, r["text"]) for i, r in enumerate(items())) or "Hafizada not yok."


def for_prompt():
    rows = items()
    if not rows:
        return ""
    return ("\n\nKULLANICI HAKKINDA HATIRLADIKLARIN (kalici notlar, kullanicinin kendi soyledikleri):\n"
            + "\n".join("- " + r["text"] for r in rows[-MAX_NOTES:]))
