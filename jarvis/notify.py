"""Kullaniciya LLM'siz bildirim: etkin kanala gore iMessage self-chat ya da Telegram. Hedef bilinmiyorsa dosyaya dusurur."""
import fcntl
import json
import os
import subprocess

from . import core

# Metin ve sohbet kimligi argv ile gider, AppleScript kaynagina gomulmez (resmi plugin ile ayni yontem).
SEND_SCRIPT = """on run argv
  tell application "Messages" to send (item 1 of argv) to chat id (item 2 of argv)
end run"""
FILE_SCRIPT = """on run argv
  tell application "Messages" to send (POSIX file (item 1 of argv)) to chat id (item 2 of argv)
end run"""

PREFIX = "[JARVIS]"


QUEUE = "send-queue.jsonl"
NOTICES = "notices.jsonl"


def note_external(kind, force=False):
    """iMessage'da Jarvis'in kendi bildirimi de dispatcher'a mesaj olarak duser. Bildirim, dispatcher'in okumadigi bir
    icerik tasiyabilir (oturumun son mesaji, mail ozeti, hatirlatma metni): zamani kayda gecer, `cc._noticed_since`
    kullanicinin son mesajindan sonra boyle bir bildirim geldiyse isi kodsuz baslatmaz. Dispatcher'in kendi yazdigi
    bildirim (onay istegi, "baslatiyorum") zaten kendi baglamindandir, sayilmaz."""
    if os.environ.get("JARVIS_ROLE") == "dispatcher" and not force:
        return
    try:
        path = core.p("state", NOTICES)
        core.append_jsonl(path, {"ts": core.now(), "kind": kind})
        if os.path.getsize(path) > 100000:      # kayit kisa tutulur: yalniz son dakikalar okunur
            rows = core.read_jsonl(path, 200)
            tmp = "%s.%d.tmp" % (path, os.getpid())
            with open(tmp, "w", encoding="utf-8") as f:
                f.write("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows))
            os.replace(tmp, path)
    except Exception:  # noqa: BLE001
        pass


def send_to_self(text, kind="info", urgent=False):
    """Bildirimi kuyruga yazar. Gonderimi tek bir surec (gonderici) yapar: macOS otomasyon izni o surece verilmistir.
    Claude'un icinden cagrilan osascript izin alamayip takildigi icin dogrudan gonderilmez.
    Donus: (kuyruga_girdi_mi, aciklama)."""
    body = "%s %s" % (PREFIX, text)
    note_external(kind)
    if os.environ.get("JARVIS_NOTIFY") == "file":
        core.append_jsonl(core.p("state", "outbox.jsonl"),
                          {"ts": core.iso(), "kind": kind, "text": body, "sent": False, "note": "dosya modu"})
        return False, "dosya modu"
    why = _no_target()
    if why:
        core.append_jsonl(core.p("state", "outbox.jsonl"),
                          {"ts": core.iso(), "kind": kind, "text": body, "sent": False, "note": why})
        return False, why
    core.append_jsonl(core.p("state", QUEUE), {"ts": core.iso(), "kind": kind, "text": body, "urgent": bool(urgent)})
    return True, "kuyrukta"


def _no_target():
    from . import channel
    if channel.active() == "telegram":
        return "" if channel.tg_token() and channel.tg_owner() else "Telegram tanimli degil"
    return "" if core.self_chat_ids() else "self-chat tanimli degil"


def send_files(paths, caption=""):
    """Dosyalari (ekran goruntusu, rapor) kullaniciya yollar. Yalniz reports klasorundeki dosyalar gider."""
    root = os.path.realpath(core.p("reports"))
    good = [f for f in paths if os.path.realpath(f).startswith(root + os.sep) and os.path.isfile(f)][:6]
    note_external("file")
    if not good or os.environ.get("JARVIS_NOTIFY") == "file" or _no_target():
        core.append_jsonl(core.p("state", "outbox.jsonl"),
                          {"ts": core.iso(), "kind": "file", "text": "%s %s" % (caption, good), "sent": False, "note": "gonderilmedi"})
        return False
    core.append_jsonl(core.p("state", QUEUE), {"ts": core.iso(), "kind": "file", "text": caption, "files": good})
    return True


def drain_queue():
    """Gonderici: kuyruktaki bildirimleri sirayla yollar. HUD sureci 2 saniyede bir cagirir."""
    from . import power
    if power.is_off():       # Jarvis kapali: bildirim silinmez, kuyrukta bekler ve acilinca gider
        return 0
    path = core.p("state", QUEUE)
    try:
        if not os.path.getsize(path):
            return 0
    except OSError:
        return 0
    rows = []
    try:
        # Kuyruk yerinde okunur ve bosaltilir, yazanla ayni kilit altinda (core.append_jsonl). Onceki yontem dosyayi yeniden
        # adlandirip siliyordu: o sirada dosyayi acmis bir yazarin satiri silinen dosyaya dusup kayboluyordu.
        with open(path, "r+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            try:
                for line in f:
                    try:
                        row = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(row, dict):
                        rows.append(row)
                f.seek(0)
                f.truncate()
            finally:
                fcntl.flock(f, fcntl.LOCK_UN)
    except OSError:
        return 0
    for r in rows:
        try:
            if r.get("kind") == "file":
                _send_files_now(r.get("files") or [], r.get("text", ""))
            else:
                _send_now(r.get("text", ""), r.get("kind", "info"), bool(r.get("urgent")))
        except Exception as e:  # noqa: BLE001
            # Tek bir bildirimdeki hata kuyrugun kalanini dusurmez: kalanlar gonderilir, hata kayda gecer.
            try:
                core.append_jsonl(core.p("state", "outbox.jsonl"), {"ts": core.iso(), "kind": r.get("kind", "info"),
                                                                    "text": str(r.get("text", ""))[:500], "sent": False,
                                                                    "note": "gonderim hatasi: %s" % type(e).__name__})
                core.event("notify", "Bildirim gonderilemedi (%s)" % type(e).__name__)
            except Exception:  # noqa: BLE001
                pass
    return len(rows)


def _try_send(body, chat):
    try:
        res = subprocess.run(["/usr/bin/osascript", "-", body, chat], input=SEND_SCRIPT,
                             capture_output=True, text=True, timeout=15)
        return res.returncode == 0, ("" if res.returncode == 0 else (res.stderr.strip() or "osascript %d" % res.returncode))
    except subprocess.TimeoutExpired:
        return False, "zaman asimi"
    except Exception as e:  # noqa: BLE001
        return False, str(e)[:120]


def _send_files_now(files, caption):
    from . import channel
    done = 0
    if channel.active() != "telegram" and caption:
        # iMessage'da dosya self-chat'e duser ve dispatcher'a gelen mesaj gibi gorunur: once ne oldugunu soyleyen bildirim gider.
        _send_now("%s %s (%d dosya, birazdan gelir)" % (PREFIX, caption, len(files)), "file")
    for i, f in enumerate(files):
        if channel.active() == "telegram":
            ok, note = channel.tg_send_file(f, caption if i == 0 else "")
        else:
            chats = core.self_chat_ids()
            try:
                res = subprocess.run(["/usr/bin/osascript", "-", f, chats[0]], input=FILE_SCRIPT,
                                     capture_output=True, text=True, timeout=30) if chats else None
                ok, note = bool(res and res.returncode == 0), ("" if res and res.returncode == 0 else "gonderilemedi")
            except Exception as e:  # noqa: BLE001
                ok, note = False, str(e)[:80]
        done += 1 if ok else 0
        core.append_jsonl(core.p("state", "outbox.jsonl"),
                          {"ts": core.iso(), "kind": "file", "text": os.path.basename(f), "sent": ok, "note": note})
    return done


def _send_now(body, kind, urgent=False):
    from . import channel, quiet
    # Sessiz mod: acil olmayan mesaj Telegram'da bildirim sesi olmadan gelir, iMessage'da mod kapanana kadar bekler.
    calm = quiet.is_on() and not quiet.is_urgent(kind, body, urgent)
    if calm and channel.active() != "telegram":
        quiet.hold({"ts": core.iso(), "kind": kind, "text": body, "urgent": False})
        return False, "sessiz modda bekletildi"
    if channel.active() == "telegram":
        sent, note = channel.tg_send(body, silent=calm)
        core.append_jsonl(core.p("state", "outbox.jsonl"),
                          {"ts": core.iso(), "kind": kind, "text": body, "sent": sent, "note": note})
        return sent, note
    chats = core.self_chat_ids()
    sent, note = False, "self-chat tanimli degil"
    if chats:
        body = body.replace("**", "")     # iMessage bicim gostermez: kalin isaretleri yildiz olarak kalmasin
        sent, note = _try_send(body, chats[0])
        if not sent and note == "zaman asimi":
            # Messages betik cagrilarina cevap vermiyor (gozlendi: asili bir gonderim tum kuyrugu kilitliyor).
            # Uygulamayi arka planda yeniden baslatip bir kez daha dener.
            subprocess.run(["/usr/bin/killall", "Messages"], capture_output=True)
            import time
            time.sleep(2)
            subprocess.run(["/usr/bin/open", "-gja", "Messages"], capture_output=True)
            time.sleep(6)
            sent, note = _try_send(body, chats[0])
            core.event("notify", "Messages takildi, yeniden baslatildi: %s" % ("gonderildi" if sent else "yine basarisiz"))
    core.append_jsonl(core.p("state", "outbox.jsonl"),
                      {"ts": core.iso(), "kind": kind, "text": body, "sent": sent, "note": note})
    return sent, note
