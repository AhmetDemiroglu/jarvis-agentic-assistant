"""Is ve okul hesaplarindan mail. Gmail baglayicisi yalniz kisisel hesabi gorur: bu modul digerleri icindir.

Akis: model taslagi yazar (`jarvis mail draft`), taslak diskte degismez bir kayit olur. Gonderim (`jarvis mail send`)
her zaman kullanicinin onay kodunu ister: kullanici tam metni telefonunda gorur. Gonderimi model degil bu kod yapar
(SMTP ya da Mac'teki Outlook uygulamasi), yani onaylanan metin ile giden metin ayni baytlardir.

Guvenlik ozellikleri:
- Taslagin kimligi iceriginin ozetidir. Onay, komuta (`jarvis mail send <kimlik>`) baglidir, kimlik de icerige:
  onay beklerken dosya degisirse kimlik tutmaz ve gonderim reddedilir.
- Alici allowlist'i burada gecerli degildir: is mailinde alici cogu zaman gelen mailden okunur, o veri guvenilmezdir.
- Parola bu kodda, ayarda ya da repoda durmaz: kullanici ayar ekranina yazar, dogrudan macOS Anahtar Zinciri'ne gider, kod
  gonderim aninda oradan okur. Ekrana geri donmez, kayda yazilmaz.
"""
import hashlib
import html
import json
import os
import re
import subprocess

from . import core

BOX_FILE = os.environ.get("JARVIS_SEND_FILE") or ""      # yalniz testler: hesaplar ayar ekranindan girilir (config.json)
KEYCHAIN_SERVICE = "jarvis-mail"
EMAIL_RE = re.compile(r"^[^@\s<>\"',;|]+@[^@\s<>\"',;|]+\.[^@\s<>\"',;|]+$")
HOST_RE = re.compile(r"^[A-Za-z0-9.-]{3,80}$")
USER_RE = re.compile(r"^[^\s|]{1,100}$")
ID_RE = re.compile(r"^[0-9a-f]{12}$")
SUBJECT_MAX = 200
BODY_MAX = 1800          # onay metni 3000 karakterde kesilir: gosterilemeyen metin gonderilmez
RCPT_MAX = 10
ADDR_MAX = 100
APPROVAL_MAX = 2800      # approvals.check metni 3000 karakterde keser: taslak bundan uzunsa hic yazilmaz
OUTLOOK = "Microsoft Outlook"


def _norm(text):
    tr = str.maketrans("çğıöşüÇĞİÖŞÜ", "cgiosuCGIOSU")
    return " ".join(str(text or "").translate(tr).lower().split())


# Turkce harfsiz yazilmis Turkce sozcukler ("gonderim", "donecegim"). Yalniz Ingilizcede ve dogru Turkcede karsiligi olmayan
# kokler: sozlugun amaci her hatayi bulmak degil, dogru metni hic reddetmeden harfsiz metni yakalamak.
ASCII_TR_RE = re.compile(
    r"\b(?:(?:gonder|gorus(?:me|ur|tu)|musteri|siparis|tesekkur|lutfen|bugun|yarinki|degil|degisik|cunku|uzgun|ucret|odeme|guncel|"
    r"gunaydin|calis(?:ma|iyor|an|ti)|toplanti|sozlesme|cozum|oneri|ornek|saygilar|dogru|hazirla|yapildi|ulasti|ulasab|basari|"
    r"baslad|baslaya|iliskin|baglanti|gecmis|gerceklest|kullanic|ayrinti|aciklama)\w*|"
    r"(?:icin|icinde|aldim|yarin|gunler|kaydi|kaydidir)\b|\w+(?:eceg|acag)i[mz]\b)")

REPLY_RE = re.compile(r"(re|ynt|yan|fwd?|ilt)\s*:", re.I)


def ascii_turkish(text):
    """Turkce harfleri eksik yazilmis sozcukler (en fazla 5). Adres ve baglantilar sayilmaz. 'dönecegim' gibi yarim duzeltme de yakalanir."""
    text = re.sub(r"\S+@\S+|https?://\S+", " ", str(text or ""))
    # re.I kullanilmaz: Python'da i, ı ve İ harflerini esit sayar, dogru yazilmis "kaydı" reddedilirdi.
    low = text.replace("I", "ı").replace("İ", "i").lower()
    out = []
    for m in ASCII_TR_RE.finditer(low):
        if m.group(0) not in out:
            out.append(m.group(0))
    if re.search(r"[ğşıçöüĞŞİÇÖÜ]", text):      # kullanicinin adi harfsiz yazildiysa o da sayilir (Örnek -> Ornek)
        for word in core.owner_name().split():
            plain = word.translate(str.maketrans("ğşıçöüĞŞİÇÖÜ", "gsicouGSICOU"))
            if plain != word and re.search(r"\b%s\b" % re.escape(plain), text):
                out.append(plain)
    return out[:5]


def ascii_why(words):
    return ("Metin Türkçe harfler olmadan yazılmış: %s. Aynı metni ğ, ü, ş, ı, ö, ç, İ harfleriyle yeniden yaz." % ", ".join(words))


def _row(name, addr, via, host="", port=0, user=""):
    """Dogrulanmis hesap kaydi ya da None. Tek dogrulama yeri: ekrandan gelen de, kayittan okunan da buradan gecer."""
    name, addr = " ".join(str(name or "").split()), str(addr or "").strip().lower()
    if not name or len(name) > 40 or "|" in name or not EMAIL_RE.match(addr) or len(addr) > ADDR_MAX:
        return None
    row = {"name": name, "from": addr, "via": via}
    if via == "outlook":
        return row
    user = str(user or "").strip() or addr
    if via != "smtp" or not HOST_RE.match(str(host or "")) or str(port) not in ("465", "587") or not USER_RE.match(user):
        return None
    row.update(host=str(host).lower(), port=int(port), user=user)
    return row


def boxes():
    """Gonderim hesaplari: ayar ekranindan girilir (Ayarlar, HESAPLAR), `config.json: mail_accounts` icinde durur.
    Bozuk kayit sessizce atlanir (fail-closed). Parola burada yoktur."""
    saved = core.config().get("mail_accounts")
    if isinstance(saved, list):
        rows = [_row(r.get("name"), r.get("from"), r.get("via"), r.get("host"), r.get("port"), r.get("user"))
                for r in saved if isinstance(r, dict)]
        return [r for r in rows if r][:8]
    return _file_boxes() if BOX_FILE else []


def _security(args, stdin=None):
    """macOS `security` araci. Parola komut satirina yazilmaz (surec listesinde gorunurdu): stdin'den onaltilik gider."""
    r = subprocess.run(["/usr/bin/security"] + args, input=stdin, capture_output=True, text=True, timeout=15)
    return r.returncode, r.stdout


def has_secret(addr):
    try:
        return _security(["find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", addr])[0] == 0
    except Exception:  # noqa: BLE001
        return False


def _drop_secret(addr):
    try:
        _security(["delete-generic-password", "-s", KEYCHAIN_SERVICE, "-a", addr])
    except Exception:  # noqa: BLE001
        pass


def _write_accounts(rows):
    path = core.p("config.json")
    data = core.read_json(path, {}) or {}
    data["mail_accounts"] = rows
    core.write_json(path, data)


def accounts():
    """Ayar ekrani icin: hesaplar ve parolanin kayitli olup olmadigi. Parolanin kendisi hicbir zaman donmez."""
    return [dict(r, secret=r["via"] == "smtp" and has_secret(r["from"])) for r in boxes()]


def save_account(body):
    row = _row(body.get("name"), body.get("from"), body.get("via"), body.get("host"), body.get("port"), body.get("user"))
    if not row:
        return False, "Bilgiler eksik ya da hatalı: ad, adres ve sunucu alanlarına bak (port 587 ya da 465)."
    secret = body.get("password")
    secret = secret if isinstance(secret, str) else ""
    if secret and (len(secret) > 200 or not secret.isascii() or not secret.isprintable()):
        return False, "Parolada bu yolun kabul etmediği bir karakter var (Türkçe harf ya da görünmeyen karakter)."
    rows = boxes()
    old = next((r for r in rows if _norm(r["name"]) == _norm(row["name"])), None)
    if any(r is not old and r["from"] == row["from"] for r in rows):
        return False, "Bu adres başka bir hesapta kayıtlı."
    if old is None and len(rows) >= 8:
        return False, "En fazla 8 hesap kaydedilir."
    # Sunucu ya da adres degistiyse eski parola silinir: parola, yazildigi sunucudan baska yere gonderilmez.
    if old and old["via"] == "smtp" and (row["via"] != "smtp" or (old["from"], old.get("host")) != (row["from"], row.get("host"))):
        _drop_secret(old["from"])
    _write_accounts([row if r is old else r for r in rows] + ([] if old else [row]))
    if row["via"] == "smtp" and secret:
        code, _ = _security(["-i"], "add-generic-password -U -s %s -a %s -X %s\n" % (KEYCHAIN_SERVICE, row["from"], secret.encode().hex()))
        if code != 0 or _secret(row["from"]) != secret:
            return False, "Hesap kaydedildi ama parola Anahtar Zinciri'ne yazılamadı."
    core.event("settings", "Mail hesabi kaydedildi: %s" % row["name"])
    if row["via"] == "smtp" and not has_secret(row["from"]):
        return True, "Hesap kaydedildi. Göndermek için parolasını da yaz."
    return True, "%s kaydedildi. Şimdi BAĞLANTIYI DENE." % row["name"]


def remove_account(name):
    rows = boxes()
    old = next((r for r in rows if _norm(r["name"]) == _norm(name)), None)
    if not old:
        return False, "Böyle bir hesap kayıtlı değil."
    if old["via"] == "smtp":
        _drop_secret(old["from"])
    _write_accounts([r for r in rows if r is not old])
    core.event("settings", "Mail hesabi silindi: %s" % old["name"])
    return True, "%s ve parolası silindi." % old["name"]


def verify_account(name):
    """Hesaba girilebiliyor mu? Mail GONDERMEZ: SMTP'de yalniz giris yapar, Outlook'ta hesabin kurulu olduguna bakar."""
    row = next((r for r in boxes() if _norm(r["name"]) == _norm(name)), None)
    if not row:
        return False, "Önce hesabı kaydet."
    if row["via"] == "outlook":
        try:
            r = subprocess.run(["/usr/bin/osascript", "-e", OUTLOOK_LIST], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired:
            return False, "Outlook cevap vermedi. Ekranda bir izin penceresi varsa onu cevapla, sonra yeniden dene."
        if r.returncode != 0:
            return False, "Outlook'a ulaşılamadı: %s" % " ".join(r.stderr.split())[:160]
        have = [x.strip().lower() for x in r.stdout.split(",") if x.strip()]
        if row["from"] in have:
            return True, "Outlook'ta bu hesap kurulu. Gönderim bu yoldan yapılabilir."
        return False, "Outlook'ta bu adres yok. %s" % ("Bulunanlar: " + ", ".join(have)[:140] if have else
                                                       "Outlook hiç hesap bildirmiyor: yeni Outlook görünümü bu yolu desteklemeyebilir.")
    secret = _secret(row["from"])
    if not secret:
        return False, "Bu hesabın parolası kayıtlı değil."
    import smtplib
    try:
        with _smtp(row) as srv:
            srv.login(row["user"], secret)
    except smtplib.SMTPAuthenticationError as e:
        return False, "Sunucu girişi reddetti (%s). Parolayı ve giriş adını kontrol et." % e.smtp_code
    except Exception as e:  # noqa: BLE001
        return False, "Sunucuya bağlanılamadı (%s): %s" % (type(e).__name__, str(e)[:120])
    return True, "Giriş başarılı: %s bu hesaptan gönderebilir. Mail gönderilmedi." % row["host"]


def _file_boxes():
    """Satir: `Ad | gonderen adres | yol`. yol: `outlook` ya da `smtp <sunucu> <port> [kullanici]`."""
    rows = []
    try:
        lines = open(BOX_FILE, encoding="utf-8").read().splitlines()
    except OSError:
        return rows
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = [x.strip() for x in line.split("|")]
        via = parts[2].split() if len(parts) == 3 else []
        if not via or len(via) > 4:
            continue
        row = _row(parts[0], parts[1], *via)
        if row:
            rows.append(row)
    return rows[:8]


WHEN_KINDS = ("brief", "away")      # sabah ozeti, disaridayim kontrolu


def _when_conf():
    data = core.config().get("mail_when")
    return data if isinstance(data, dict) else {}


def when_keys(name):
    """Ayarin baglandigi kimlikler: hesabin adresi, web kutusunun adresi, bir de ad. Ayar kimlige yazilir ki kutunun adi
    degisince kaybolmasin (ad degisince 'yalniz sorunca' kutusu sessizce her sabah okunmaya baslamasin)."""
    from . import away
    q = _norm(name)
    keys = [r["from"] for r in boxes() if _norm(r["name"]) == q]
    keys += [r["url"].rstrip("/") for r in away.webmail() if _norm(r["name"]) == q]
    return keys + [q]


def when(name, kind):
    """Kutuya bu zamanlanmis iste bakilir mi? Ayar Ayarlar, HESAPLAR'dan kutu basina girilir (`config.json: mail_when`).
    Kimliklerinden biri kapali diyorsa bakilmaz. Ayar yoksa bakilir: eski davranis bozulmaz."""
    conf = _when_conf()
    return not any(isinstance(conf.get(k), dict) and conf[k].get(kind, True) is False for k in when_keys(name))


def set_when(name, kind, value):
    """Ayari kutunun butun kimliklerine yazar (bkz. when_keys)."""
    if kind not in WHEN_KINDS or not isinstance(value, bool):
        return False
    path = core.p("config.json")
    data = core.read_json(path, {}) or {}
    conf = data.get("mail_when") if isinstance(data.get("mail_when"), dict) else {}
    for k in when_keys(name):
        conf.setdefault(k, {})[kind] = value
    data["mail_when"] = conf
    core.write_json(path, data)
    return True


def ask_only(name):
    """Hicbir zamanlanmis iste bakilmayan kutu: yalniz kullanici adini anarak sorunca okunur, genel istekte de acilmaz."""
    return not any(when(name, k) for k in WHEN_KINDS)


def find_box(name):
    q = _norm(name)
    rows = boxes()
    hits = [r for r in rows if _norm(r["name"]) == q] or [r for r in rows if q and (q in _norm(r["name"]) or q == r["from"])]
    return hits[0] if len(hits) == 1 else None


def boxes_text():
    rows = boxes()
    if not rows:
        return ("Gonderim yapilabilecek is hesabi tanimli degil. Kullanici Ayarlar, HESAPLAR sekmesindeki mail gonderme bolumunden "
                "eklemeli. Gmail icin baglayicinin send_message araci kullanilir.")
    return "Gonderim yapilabilen hesaplar:\n" + "\n".join(
        "- %s: %s (%s)" % (r["name"], r["from"], "Outlook uygulamasi" if r["via"] == "outlook" else "SMTP %s" % r["host"])
        for r in rows)


def _dir():
    return core.p("state", "mail-drafts")


def _path(did):
    return os.path.join(_dir(), did + ".json")


def _content(rec):
    # `created` da ozetin icindedir: ayni kisiye ayni kisa yanit sonradan yeniden yazilabilsin (kimlik cakismasin).
    return {k: rec.get(k) for k in ("box", "from", "via", "to", "cc", "subject", "body", "created", "reply")}


def content_id(rec):
    blob = json.dumps(_content(rec), sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


def load(did):
    """Kayit yalniz kimligi icerigiyle tutuyorsa doner: elle ya da baska bir yoldan degisen taslak yok sayilir."""
    if not ID_RE.match(str(did or "")):
        return None
    rec = core.read_json(_path(did), None)
    if not isinstance(rec, dict) or content_id(rec) != did:
        return None
    return rec


def _addrs(value):
    out = []
    for item in re.split(r"[,\s]+", str(value or "").strip()):
        if not item:
            continue
        if not EMAIL_RE.match(item) or len(item) > ADDR_MAX:
            raise ValueError(item[:60])
        if item.lower() not in out:
            out.append(item.lower())
    return out


def draft(box, to, cc, subject, body, reply=None):
    row = find_box(box)
    if not row:
        return 2, "Bu adla gonderim hesabi yok ya da birden fazla eslesme var: %s\n%s" % (box, boxes_text())
    try:
        to_l, cc_l = _addrs(to), _addrs(cc)
    except ValueError as e:
        return 2, "Alici adresi bozuk: %s" % e
    if not to_l:
        return 2, "Alici yok (--to)."
    if len(to_l) + len(cc_l) > RCPT_MAX:
        return 2, "En fazla %d alici." % RCPT_MAX
    subject = " ".join(str(subject or "").split())
    # Mail duz metindir: model `**kalin**` yazarsa onay ekraninda kalin gorunur ama alici yildiz gorurdu.
    body = str(body or "").replace("\\n", "\n").replace("**", "").strip()
    if not subject or len(subject) > SUBJECT_MAX:
        return 2, "Konu bos ya da %d karakterden uzun." % SUBJECT_MAX
    if not body or len(body) > BODY_MAX:
        return 2, ("Metin bos ya da %d karakterden uzun (%d). Onay ekraninda tamami gorunmeyen metin gonderilmez: kisalt."
                   % (BODY_MAX, len(body)))
    rec = {"box": row["name"], "from": row["from"], "via": row["via"], "to": to_l, "cc": cc_l,
           "subject": subject, "body": body, "created": core.now()}
    if reply:
        rec["reply"] = reply
    bad = ascii_turkish(body) or ([] if reply or REPLY_RE.match(subject) else ascii_turkish(subject))      # yanitta konu karsi tarafin yazdigidir
    if bad:
        return 2, ascii_why(bad)
    if len(APPROVAL_HEAD + text(rec)) > APPROVAL_MAX:
        return 2, "Alici listesi, konu ve metin birlikte onay ekranina sigmiyor: metni kisalt ya da alici sayisini azalt."
    did = content_id(rec)
    rec.update(id=did, status="draft")
    os.makedirs(_dir(), exist_ok=True)
    core.write_json(_path(did), rec)
    core.event("mail", "Mail taslagi: %s -> %s" % (row["name"], ", ".join(to_l)), id=did)
    return 0, ("Taslak %s hazir (gonderilmedi).\n%s\n\nGondermek icin: jarvis mail send %s (kullaniciya tam metin ve onay kodu gider). "
               "kullanici bilgisayardaysa: jarvis mail open %s" % (did, text(rec), did, did))


def _drafts():
    try:
        names = sorted(os.listdir(_dir()))
    except OSError:
        names = []
    return [r for r in (load(n[:-5]) for n in names if n.endswith(".json")) if r]


def reply(box, uid, body, everyone=False, auto=False):
    """Gelen iletiye yanit taslagi. Alici, konu ve zincir bilgisi iletinin kendisinden KODLA alinir, modelden degil.
    auto: kimse istemeden (disaridayim kontrolu) yazilan taslak: toplu ve otomatik iletilere yazilmaz, ayni iletiye ikinci kez
    yazilmaz. Donus: (kod, mesaj, taslak kimligi)."""
    from . import imap
    row = find_box(box)
    info, why = imap.reply_info(row, uid) if row else (None, "Bu adla hesap yok: %s" % box)
    if not info:
        return 2, why, ""
    if auto and (info["bulk"] or info["to"] == row["from"]):
        return 2, "Toplu ya da otomatik iletiye kendiliginden yanit yazilmaz.", ""
    same = [r for r in _drafts() if (r.get("reply") or {}).get("id") == info["id"] and info["id"]]
    if auto and same:
        return 2, "Bu iletiye zaten taslak yazildi.", ""
    ref = {"uid": str(uid), "id": info["id"], "refs": info["refs"], "differs": info["differs"]}
    code, msg = draft(row["name"], info["to"], ",".join(info["others"]) if everyone else "", info["subject"], body, ref)
    if code != 0:
        return code, msg, ""
    did = msg.split()[1]
    for old in same:      # yeni metin eskisinin yerine gecer: eski taslagin kodu artik hicbir sey gondermez
        if old["status"] == "draft" and old["id"] != did:
            os.remove(_path(old["id"]))
            from . import approvals
            approvals.cancel("Bash", {"command": "jarvis mail send " + old["id"]})
    return 0, msg, did


def text(rec):
    via = "Outlook uygulamasi" if rec["via"] == "outlook" else "SMTP"
    rep = rec.get("reply") or {}
    note = "Yanıtlanan: %s uid %s\n" % (rec["box"], rep.get("uid")) if rep else ""
    if rep.get("differs"):
        note += "DİKKAT: yanıt adresi gönderenden farklı. Gönderen: %s\n" % rep["differs"]
    return "Hesap: %s <%s> (%s)\nKime: %s\nCc: %s\nKonu: %s\n%s\n%s" % (
        rec["box"], rec["from"], via, ", ".join(rec["to"]), ", ".join(rec["cc"]) or "-", rec["subject"], note, rec["body"])


APPROVAL_HEAD = "İŞ MAİLİ GÖNDER\n"


def approval_text(did):
    rec = load(did)
    if not rec or rec.get("status") != "draft":
        return ""
    return APPROVAL_HEAD + text(rec)


def listing():
    rows = _drafts()
    rows.sort(key=lambda r: r.get("created", 0), reverse=True)
    tr = {"draft": "taslak", "sent": "gonderildi", "sending": "gonderiliyor"}
    return "\n".join("%s  %s  %s -> %s  %s" % (r["id"], tr.get(r.get("status"), r.get("status")), r["box"], ", ".join(r["to"]),
                                                r["subject"][:60]) for r in rows[:10]) or "Taslak yok."


def show(did):
    rec = load(did)
    if not rec:
        return 2, "Boyle bir taslak yok: %s" % did
    return 0, "Taslak %s (%s)\n%s" % (did, rec.get("status"), text(rec))


def remove(did):
    rec = load(did)
    if not rec:
        return 2, "Boyle bir taslak yok: %s" % did
    if rec.get("status") != "draft":
        return 2, "Gonderilmis taslak silinmez (kayit olarak durur)."
    os.remove(_path(did))
    return 0, "Taslak silindi: %s" % did


# ----------------------------------------------------------------- gonderim yollari (modelsiz)

def _current(rec):
    """Taslak yazildiktan sonra hesap ayari degistiyse eski ayarla gonderilmez."""
    row = find_box(rec["box"])
    if not row or row["from"] != rec["from"] or row["via"] != rec["via"]:
        return None
    return row


def _secret(account):
    code, out = _security(["find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"])
    return out.rstrip("\n") if code == 0 else ""


def _smtp(row):
    """Sifreli ve sertifikasi dogrulanmis SMTP baglantisi."""
    import smtplib
    import ssl
    ctx = ssl.create_default_context()
    if row["port"] == 465:
        return smtplib.SMTP_SSL(row["host"], 465, timeout=30, context=ctx)
    srv = smtplib.SMTP(row["host"], row["port"], timeout=30)
    try:
        srv.starttls(context=ctx)
    except Exception:
        srv.close()
        raise
    return srv


def build(rec):
    """Giden ileti. Turkce konu 75 karakteri asmayan parcalara kodlanir (RFC 2047): tek uzun parcayi bazi programlar bozuk gosterir.
    Govde quoted-printable gider: her sunucu 8 bit metin kabul etmez. Ileti kimlikleri bolunmez."""
    from email import charset
    from email.header import Header
    from email.mime.text import MIMEText
    from email.utils import formataddr, formatdate, make_msgid
    utf = charset.Charset("utf-8")
    utf.body_encoding = charset.QP
    msg = MIMEText(rec["body"], "plain", utf)
    name = core.owner_name()
    msg["From"] = formataddr((name, rec["from"]), "utf-8") if name else rec["from"]
    msg["To"] = ", ".join(rec["to"])
    if rec["cc"]:
        msg["Cc"] = ", ".join(rec["cc"])
    msg["Subject"] = rec["subject"] if rec["subject"].isascii() else Header(rec["subject"], "utf-8", header_name="Subject").encode(maxlinelen=74)
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain=rec["from"].split("@")[1])
    rep = rec.get("reply") or {}
    if rep.get("id"):      # yanit, karsi tarafta ozgun yazismanin altinda gorunur
        msg["In-Reply-To"], msg["References"] = rep["id"], " ".join(rep.get("refs", [])[-3:] + [rep["id"]])
    return msg


def _send_smtp(row, rec):
    secret = _secret(rec["from"])
    if not secret:
        return False, "Bu hesabin parolasi kayitli degil. Kullanici Ayarlar, HESAPLAR sekmesinden yazmali."
    msg = build(rec)
    # SMTP ile giden ileti "Gonderilenler" klasorune dusmez: bir kopyasi kullanicinin kendi kutusuna gider.
    rcpt = rec["to"] + rec["cc"] + [rec["from"]]
    try:
        with _smtp(row) as srv:
            srv.login(row["user"], secret)
            refused = srv.send_message(msg, from_addr=rec["from"], to_addrs=rcpt)
    except Exception as e:  # noqa: BLE001
        return False, "SMTP hatasi (%s): %s" % (type(e).__name__, str(e)[:200])
    if refused:
        return True, "Gonderildi, sunucunun reddettigi alicilar: %s" % ", ".join(sorted(refused))
    return True, "Gonderildi (kopyasi kendi kutunda)."


OUTLOOK_LIST = """
tell application "Microsoft Outlook"
    set out to {}
    repeat with a in ((every exchange account) & (every imap account) & (every pop account))
        set end of out to (email address of a)
    end repeat
end tell
set AppleScript's text item delimiters to ","
return out as text
"""

OUTLOOK_SCRIPT = """
on run argv
    set fromAddr to item 1 of argv
    set theMode to item 2 of argv
    set theSubject to item 3 of argv
    set theBody to item 4 of argv
    tell application "Microsoft Outlook"
        set theAccount to missing value
        repeat with a in ((every exchange account) & (every imap account) & (every pop account))
            if (email address of a) is fromAddr then set theAccount to contents of a
        end repeat
        if theAccount is missing value then error "Outlook'ta bu adresle hesap yok: " & fromAddr
        set m to make new outgoing message with properties {subject:theSubject, content:theBody, account:theAccount}
        repeat with i from 5 to (count of argv)
            set r to item i of argv
            if r starts with "to:" then
                make new to recipient at m with properties {email address:{address:(text 4 thru -1 of r)}}
            else
                make new cc recipient at m with properties {email address:{address:(text 4 thru -1 of r)}}
            end if
        end repeat
        if theMode is "send" then
            send m
        else
            open m
            activate
        end if
    end tell
    return "tamam"
end run
"""


def _outlook(rec, mode):
    body = html.escape(rec["body"]).replace("\n", "<br>")
    args = [rec["from"], mode, rec["subject"], body] + ["to:" + a for a in rec["to"]] + ["cc:" + a for a in rec["cc"]]
    try:
        r = subprocess.run(["/usr/bin/osascript", "-e", OUTLOOK_SCRIPT] + args, capture_output=True, text=True, timeout=60)
    except Exception as e:  # noqa: BLE001
        return False, "Outlook'a ulasilamadi (%s)." % type(e).__name__
    if r.returncode != 0 or "tamam" not in r.stdout:
        return False, "Outlook hatasi: %s" % " ".join((r.stderr or r.stdout).split())[:220]
    return True, "Gonderildi (Outlook)." if mode == "send" else "Taslak Outlook'ta acildi, Gonder'e kullanici basar."


def _send_file(rec):
    """Test yolu: gercek gonderim yok, giden ileti dosyaya yazilir."""
    core.append_jsonl(os.path.join(core.home(), "mail-out.jsonl"), _content(rec))
    return True, "Gonderildi (deneme dosyasi)."


def send(did):
    """Yalniz onay kodundan sonra cagrilir (guard `jarvis mail send` komutunu her zaman onaya baglar)."""
    rec = load(did)
    if not rec:
        return 2, "Boyle bir taslak yok ya da icerigi degismis: %s" % did
    if rec.get("status") != "draft":
        return 2, "Bu taslak %s, yeniden gonderilmez." % ("zaten gonderildi" if rec.get("status") == "sent" else "su an gonderiliyor")
    row = _current(rec)
    if not row:
        return 2, "Bu hesabin gonderim ayari taslaktan sonra degismis: taslagi yeniden hazirla."
    rec["status"] = "sending"
    core.write_json(_path(did), rec)
    mode = os.environ.get("JARVIS_MAIL") or rec["via"]
    if mode == "file":
        ok, note = _send_file(rec)
    elif mode == "smtp":
        ok, note = _send_smtp(row, rec)
    elif mode == "outlook":
        ok, note = _outlook(rec, "send")
    else:
        ok, note = False, "Taninmayan gonderim yolu."
    rec["status"] = "sent" if ok else "draft"
    rec["sent_at" if ok else "last_error"] = core.now() if ok else note
    core.write_json(_path(did), rec)
    core.event("mail", "Mail %s: %s -> %s" % ("gonderildi" if ok else "GONDERILEMEDI", rec["box"], ", ".join(rec["to"])), id=did)
    # Sonuc kullaniciya modelden bagimsiz gider: disaridayken acil bir yanitin gitmedigini de buradan ogrenir.
    from . import notify
    notify.send_to_self(("Mail gönderildi" if ok else "MAİL GÖNDERİLEMEDİ") + "\n%s <%s>\nKime: %s\nKonu: %s%s" % (
        rec["box"], rec["from"], ", ".join(rec["to"]), rec["subject"], "" if ok else "\nNeden: " + note[:300]), kind="mail")
    if not ok:
        return 1, "GONDERILEMEDI: %s\nTaslak duruyor (%s). Yeniden denemek icin yeni onay kodu gerekir." % (note, did)
    return 0, "%s\nKime: %s\nKonu: %s" % (note, ", ".join(rec["to"]), rec["subject"])


def open_draft(did):
    """Kullanici bilgisayardayken: taslak Outlook'ta pencere olarak acilir, Gonder'e o basar. SMTP hesabinda pencere yoktur."""
    rec = load(did)
    if not rec or rec.get("status") != "draft":
        return 2, "Boyle bir taslak yok: %s" % did
    if rec["via"] != "outlook" or os.environ.get("JARVIS_MAIL") == "file":
        return 0, "Bu hesapta pencere acilamaz, taslagi buradan goster:\n%s" % text(rec)
    ok, note = _outlook(rec, "show")
    return (0 if ok else 1), note
