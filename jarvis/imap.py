"""Is ve okul kutularini IMAP ile okur. Tarayici gerekmez: web oturumu zaman asimina ugrasa da kayitli parolayla girilir.

Yalniz okur: kutu salt okunur acilir (EXAMINE) ve iletiler PEEK ile alinir, yani okundu isareti bile degismez.
Parola, gonderim hesabinin Anahtar Zinciri'ndeki parolasidir ve yalniz ayni kurumun IMAP sunucusuna gider (imap_host).
Donen metin yabancilarin yazdigi VERIDIR: guard bu komutlari yalniz mail-reader alt ajanina acar.
"""
import email
import email.policy
import email.utils
import html
import re
import time

from . import core, mail

MAX_LIST = 15
PREVIEW = 300
BODY_CHARS = 5000
FETCH_BYTES = 200000      # buyuk ekli iletide yalniz bas tarafi indirilir: metin bolumu basta durur


def imap_host(row):
    """Parola baska bir kuruma gitmemeli: sunucu, gonderim sunucusunun adindan turetilir. smtp.x -> imap.x, mail.x -> mail.x.
    Microsoft 365 IMAP'te parolayla girisi kabul etmez (LOGINDISABLED): o kutu tarayicidan okunur."""
    host = str(row.get("host") or "")
    if row.get("via") != "smtp" or not host or host.endswith(("office365.com", "outlook.com")):
        return ""
    return "imap." + host[5:] if host.startswith("smtp.") else host


def boxes():
    """IMAP ile okunabilen hesaplar: sunucusu belli ve parolasi kayitli olanlar."""
    return [r for r in mail.boxes() if imap_host(r) and mail.has_secret(r["from"])]


def covers(url):
    """Bu web posta adresi zaten IMAP ile okunan bir hesabin mi? (webmail.ornek.com <-> ad@ornek.com)"""
    m = re.match(r"^https://([^/:]+)", str(url or ""))
    host = m.group(1).lower() if m else ""
    for r in boxes():
        dom = r["from"].split("@")[1]
        if host == dom or host.endswith("." + dom):
            return True
    return False


def _connect(row):
    import imaplib
    import ssl
    c = imaplib.IMAP4_SSL(imap_host(row), 993, ssl_context=ssl.create_default_context(), timeout=20)
    try:
        c.login(row["user"], mail._secret(row["from"]))
        typ, _ = c.select("INBOX", readonly=True)
        if typ != "OK":
            raise OSError("gelen kutusu acilamadi")
    except Exception:
        _close(c)
        raise
    return c


def _close(c):
    try:
        c.logout()
    except Exception:  # noqa: BLE001
        pass


def _why(e):
    if type(e).__name__ == "error" or "AUTH" in str(e).upper() or "LOGIN" in str(e).upper():
        return "giris reddedildi, parola degismis olabilir (Ayarlar, HESAPLAR)"
    return "sunucuya ulasilamadi (%s)" % type(e).__name__


def _since(ts):
    months = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()      # IMAP tarihi her zaman Ingilizce ay adi ister
    t = time.localtime(ts)
    return "%d-%s-%d" % (t.tm_mday, months[t.tm_mon - 1], t.tm_year)


def _uids(c, minutes, unread, own=""):
    """Yeni olandan eskiye uid listesi. IMAP SINCE yalniz gun cozunurlugundedir, dakika INTERNALDATE ile elenir."""
    import imaplib
    crit = ["UNSEEN"] if unread else []
    if unread and own:      # Jarvis'in gonderdigi iletinin kendi kutuna dusen kopyasi yeni mail degildir
        crit += ["NOT", "FROM", own]
    cut = core.now() - minutes * 60 if minutes else 0
    if cut:
        crit += ["SINCE", _since(cut - 86400)]      # sunucu saat dilimi farkina karsi bir gun pay
    typ, data = c.uid("SEARCH", None, *(crit or ["ALL"]))
    if typ != "OK":
        raise OSError("arama basarisiz")
    ids = [u.decode() for u in (data[0] or b"").split()]
    ids.sort(key=int, reverse=True)
    if not cut or not ids:
        return ids
    typ, data = c.uid("FETCH", ",".join(ids[:200]), "(INTERNALDATE)")
    if typ != "OK":
        raise OSError("tarih okunamadi")
    keep = set()
    for item in data:
        line = item[0] if isinstance(item, tuple) else item
        m = re.search(rb"UID (\d+)", line or b"")
        when = imaplib.Internaldate2tuple(line) if m else None
        if m and (when is None or time.mktime(when) >= cut):
            keep.add(m.group(1).decode())
    return [u for u in ids if u in keep]


def _fetch(c, uid, size):
    typ, data = c.uid("FETCH", uid, "(FLAGS BODY.PEEK[]<0.%d>)" % size)
    raw = next((d for d in data or [] if isinstance(d, tuple)), None)
    if typ != "OK" or not raw:
        return None, False
    flags = b" ".join(d[0] if isinstance(d, tuple) else d for d in data if d)
    return email.message_from_bytes(raw[1], policy=email.policy.default), b"\\Seen" in flags


def _head(msg, name):
    try:
        return " ".join(str(msg.get(name) or "").split())[:300]
    except Exception:  # noqa: BLE001
        return "(okunamadi)"


def _when(msg):
    try:
        return time.strftime("%Y-%m-%d %H:%M", time.localtime(email.utils.parsedate_to_datetime(str(msg.get("Date"))).timestamp()))
    except Exception:  # noqa: BLE001
        return "tarih okunamadi"


def _plain(markup):
    markup = re.sub(r"(?is)<(script|style|head)\b.*?(</\1>|$)", " ", markup)
    markup = re.sub(r"(?i)<br\s*/?>|</(p|div|tr|li|h\d)>", "\n", markup)
    return html.unescape(re.sub(r"(?s)<[^>]*>", " ", markup))


def _body(msg):
    """(metin, ek adlari). Once duz metin, yoksa HTML'den cevrilir."""
    plain, rich, files = "", "", []
    for part in msg.walk():
        if part.is_multipart():
            continue
        if part.get_filename() or part.get_content_disposition() == "attachment":
            files.append(" ".join(str(part.get_filename() or "adsiz").split())[:80])
            continue
        kind = part.get_content_type()
        if kind not in ("text/plain", "text/html"):
            continue
        try:
            text = part.get_content()
        except Exception:  # noqa: BLE001 - bilinmeyen karakter kumesi
            text = (part.get_payload(decode=True) or b"").decode("utf-8", "replace")
        if kind == "text/plain":
            plain += text + "\n"
        else:
            rich += _plain(text) + "\n"
    text = plain if plain.strip() else rich
    lines = [" ".join(x.split()) for x in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), files


def _pick(name):
    rows = boxes()
    if mail._norm(name) in ("hepsi", "tumu", ""):
        return [r for r in rows if not mail.ask_only(r["name"])]    # yalniz adiyla sorulunca okunan kutu genel istekte acilmaz
    row = mail.find_box(name)
    return [r for r in rows if row and r["from"] == row["from"]]


def inbox(name="hepsi", minutes=0, unread=True):
    """Gelen kutusu listesi: hesap, uid, gonderen, konu, tarih, onizleme."""
    rows = _pick(name)
    skipped = [r["name"] for r in boxes() if r not in rows and mail._norm(name) in ("hepsi", "tumu", "")]
    note = ("\nNot: %s yalniz kullanici adini anarak sorunca okunur, bu istekte okunmadi." % ", ".join(skipped)) if skipped else ""
    if not rows:
        if skipped:
            return 0, note.strip()
        return 2, "IMAP ile okunan boyle bir hesap yok: %s. Okunabilenler: %s" % (
            name, ", ".join(r["name"] for r in boxes()) or "yok")
    out, bad = [], 0
    for row in rows:
        c = None
        try:
            c = _connect(row)
            ids = _uids(c, minutes, unread, row["from"])
            out.append("== %s <%s>: %d %s ileti%s" % (row["name"], row["from"], len(ids), "okunmamis" if unread else "",
                                                    " (son %d dk)" % minutes if minutes else ""))
            for uid in ids[:MAX_LIST]:
                msg, seen = _fetch(c, uid, 30000)
                if msg is None:
                    continue
                text, files = _body(msg)
                out.append("- uid %s | %s | %s | Kimden: %s | Konu: %s%s\n  %s" % (
                    uid, _when(msg), "okundu" if seen else "okunmadi", _head(msg, "From"), _head(msg, "Subject") or "(konu yok)",
                    " | Ek var" if files else "", " ".join(text.split())[:PREVIEW]))
            if len(ids) > MAX_LIST:
                out.append("  (%d ileti daha var)" % (len(ids) - MAX_LIST))
        except Exception as e:  # noqa: BLE001
            bad += 1
            out.append("== %s: OKUNAMADI, %s" % (row["name"], _why(e)))
        finally:
            if c:
                _close(c)
    return (1 if bad == len(rows) else 0), "\n".join(out) + note


def read(name, uid):
    """Tek iletinin metni. Okundu isareti degismez."""
    rows = _pick(name)
    if len(rows) != 1 or not re.match(r"^\d{1,10}$", str(uid)):
        return 2, "Kullanim: jarvis mail read <hesap> <uid>"
    c = None
    try:
        c = _connect(rows[0])
        msg, _ = _fetch(c, str(uid), FETCH_BYTES)
        if msg is None:
            return 2, "Bu uid ile ileti yok: %s" % uid
        text, files = _body(msg)
        return 0, "Hesap: %s\nKimden: %s\nYanit adresi: %s\nKime: %s\nCc: %s\nTarih: %s\nKonu: %s\nEkler: %s\n\n%s%s" % (
            rows[0]["name"], _head(msg, "From"), _head(msg, "Reply-To") or "(gonderenle ayni)", _head(msg, "To"), _head(msg, "Cc") or "-",
            _when(msg), _head(msg, "Subject"), ", ".join(files) or "-", text[:BODY_CHARS],
            "\n(metin %d karakterde kesildi)" % BODY_CHARS if len(text) > BODY_CHARS else "")
    except Exception as e:  # noqa: BLE001
        return 1, "%s OKUNAMADI: %s" % (rows[0]["name"], _why(e))
    finally:
        if c:
            _close(c)


def check(minutes, kind="away"):
    """Modelsiz on kontrol: [(hesap, yeni okunmamis uid listesi ya da None, hata)]. Yeni ileti yoksa model hic cagrilmaz.
    Bu iste bakilmamasi ayarlanan kutu (Ayarlar, HESAPLAR) hic acilmaz."""
    res = []
    for row in [r for r in boxes() if mail.when(r["name"], kind)]:
        c = None
        try:
            c = _connect(row)
            res.append((row, _uids(c, minutes, True, row["from"]), ""))
        except Exception as e:  # noqa: BLE001
            res.append((row, None, _why(e)))
        finally:
            if c:
                _close(c)
    return res


NOREPLY_RE = re.compile(r"no-?_?\.?reply|do-?_?not-?_?reply|mailer-daemon|postmaster|bounce|newsletter|notification", re.I)
MSGID_RE = re.compile(r"<[^<>\s]{1,200}>")


def _emails(msg, name):
    out = []
    try:
        pairs = email.utils.getaddresses([str(v) for v in msg.get_all(name) or []])
    except Exception:  # noqa: BLE001
        pairs = []
    for _, a in pairs:
        a = a.strip().lower()
        if mail.EMAIL_RE.match(a) and len(a) <= mail.ADDR_MAX and a not in out:
            out.append(a)
    return out


def reply_info(row, uid):
    """Yanit icin gereken basliklar. Ileti metni donmez: ana ajan icerigi bu yoldan goremez. Donus: (bilgi | None, neden)."""
    if not imap_host(row) or not mail.has_secret(row["from"]):
        return None, ("%s kutusu IMAP ile okunmuyor: yanit icin `jarvis mail draft --box ... --to ... --subject ... --body ...` kullan."
                      % row["name"])
    if not re.match(r"^\d{1,10}$", str(uid)):
        return None, "uid bir sayi olmali."
    c = None
    try:
        c = _connect(row)
        msg, _ = _fetch(c, str(uid), 60000)
    except Exception as e:  # noqa: BLE001
        return None, "%s OKUNAMADI: %s" % (row["name"], _why(e))
    finally:
        if c:
            _close(c)
    if msg is None:
        return None, "Bu uid ile ileti yok: %s" % uid
    sender, back = _emails(msg, "From"), _emails(msg, "Reply-To")
    to = (back or sender)[:1]
    if not to:
        return None, "Iletide yanitlanabilir bir adres yok."
    subject = _head(msg, "Subject") or "(konu yok)"
    if not re.match(r"(?i)^(re|ynt|yan)\s*:", subject):
        subject = "Re: " + subject
    ids = MSGID_RE.findall(_head(msg, "Message-ID"))
    bulk = bool(NOREPLY_RE.search(" ".join(sender + to)) or msg.get("List-Unsubscribe") or msg.get("List-Id")
                or _head(msg, "Precedence").lower() in ("bulk", "list", "junk")
                or _head(msg, "Auto-Submitted").lower() not in ("", "no"))
    return {"to": to[0], "others": [a for a in _emails(msg, "To") + _emails(msg, "Cc") if a not in (to[0], row["from"])][:mail.RCPT_MAX - 1],
            "subject": subject[:mail.SUBJECT_MAX], "id": ids[0] if ids else "",
            "refs": MSGID_RE.findall(str(msg.get("References") or ""))[-10:],
            "differs": sender[0] if back and sender and back[0] != sender[0] else "", "bulk": bulk,
            "from": _head(msg, "From")[:120], "when": _when(msg), "preview": " ".join(_body(msg)[0].split())[:500]}, ""
