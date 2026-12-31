"""Onay akisi: riskli is, tam metni ve tek kullanimlik kodla kullaniciya sorulur.

Guvenlik ozellikleri:
- Onay, arac adi + girdinin tam ozetine (sha256) baglidir. Baska bir cagri icin gecmez.
- Kod tek kullanimliktir ve TTL (varsayilan 600 sn) sonunda gecersizdir.
- "onay KOD" metnini model degil bu kod dogrular: mesaj self-chat'te, istekten SONRA ve tam eslesmeyle aranir.
  Modelin kodu bilmesi ise yaramaz, cunku model self-chat'e "onay ..." yazamaz (guard reddeder).
"""
import contextlib
import fcntl
import hashlib
import json
import os
import re
import secrets

from . import core, inbox, notify


def action_hash(tool_name, tool_input):
    """Isi belirleyen alanlarin ozeti. Bash'te yalniz komut: model her denemede `description` alanini
    farkli yazabilir, bu onayi bosa dusurmemeli. Diger araclarda girdinin tamami sayilir."""
    if tool_name == "Bash" and isinstance(tool_input, dict):
        tool_input = {"command": " ".join(str(tool_input.get("command", "")).split())}
    blob = json.dumps({"tool": tool_name, "input": tool_input}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()


def _dir():
    return core.p("state", "approvals")


def _load_all():
    out = []
    try:
        names = sorted(os.listdir(_dir()))
    except OSError:
        return out
    for n in names:
        if n.endswith(".json"):
            rec = core.read_json(os.path.join(_dir(), n))
            if isinstance(rec, dict) and rec.get("id"):
                out.append(rec)
    return out


def _save(rec):
    core.write_json(os.path.join(_dir(), rec["id"] + ".json"), rec)


def pending(include_all=False):
    t = core.now()
    recs = _load_all()
    if include_all:
        return recs
    return [r for r in recs if r.get("status") == "pending" and r.get("expires", 0) > t]


def _code_pattern(code):
    # "onay 123456" ya da yalniz "123456": kod zaten tek kullanimlik ve rastgele, "onay" sozcugu guvenlik katmiyor.
    return re.compile(r"^\s*(?:onay\s+)?%s\s*[.!]?\s*$" % re.escape(code), re.IGNORECASE)


def _confirmed(rec):
    """Kullanici istekten sonra self-chat'e tam olarak 'onay KOD' yazdi mi?"""
    pat = _code_pattern(rec["code"])
    for ts, text in inbox.messages_since(rec["created"]):
        if ts <= rec["expires"] and pat.match(text) and not text.lstrip().startswith(notify.PREFIX):
            return True
    return False


@contextlib.contextmanager
def _lock():
    """Onay kaydi tek kullanimliktir: ayni cagri ayni anda iki kez gelirse (model tek mesajda iki arac cagrisi yazabilir)
    ikisi de "onaylandi" gorup gecemesin diye kontrol ve "kullanildi" yazimi tek kilit altinda yapilir."""
    os.makedirs(_dir(), mode=0o700, exist_ok=True)
    with open(core.p("state", "approvals.lock"), "a") as f:      # klasorun disinda: klasordeki her dosya bir onay kaydidir
        fcntl.flock(f, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(f, fcntl.LOCK_UN)


def check(tool_name, tool_input, text, session="", role="", ttl=None):
    """Donus: (izin_var_mi, modele_gidecek_aciklama).

    Ayni cagri icin onaylanmis kayit varsa bir kez gecirir. Yoksa istek acar ve kullaniciya bildirir.
    """
    core.ensure_dirs()
    with _lock():
        return _check(tool_name, tool_input, text, session, role, ttl)


def _check(tool_name, tool_input, text, session, role, ttl):
    h = action_hash(tool_name, tool_input)
    t = core.now()
    ttl = int(ttl or core.config().get("approval_ttl_seconds", 600))
    for rec in _load_all():
        if rec.get("hash") != h or rec.get("status") != "pending":
            continue
        if rec.get("expires", 0) <= t:
            rec["status"] = "expired"
            _save(rec)
            continue
        if _confirmed(rec):
            rec["status"] = "used"
            rec["used_at"] = t
            _save(rec)
            core.event("approval", "Onay kullanildi: %s" % rec["id"], id=rec["id"])
            return True, "kullanici onayladi (%s)." % rec["id"]
        left = int((rec["expires"] - t) / 60) + 1
        return False, ("Onay bekleniyor (istek %s, ~%d dk kaldi). Kod kullanicinin telefonunda, %s sohbetinde. Kullanici kodu "
                       "YALNIZ oraya yazar (ekrandaki yazisma alanindan ya da sesle onay verilmez). Yazinca AYNI cagriyi aynen "
                       "tekrarla. Kodu sen yazamazsin." % (rec["id"], left, _where()))
    rec = {
        "id": secrets.token_hex(3),
        "code": "%06d" % secrets.randbelow(1000000),
        "hash": h, "tool": tool_name, "text": text[:3000],
        "created": t, "expires": t + ttl, "status": "pending",
        "session": session, "role": role,
        "retry": (tool_input.get("command") if tool_name == "Bash" and isinstance(tool_input, dict) else tool_name),
    }
    _save(rec)
    msg = ("ONAY İSTEĞİ %s\n%s\n\nOnaylamak için %d dakika içinde yalnız şu kodu yaz:\n%s\n(Reddetmek için bir şey yazma.)"
           % (rec["id"], rec["text"], ttl // 60, rec["code"]))
    sent, note = notify.send_to_self(msg, kind="approval")
    core.event("approval", "Onay istendi: %s" % text[:200], id=rec["id"], sent=sent)
    where = _where()
    extra = "" if sent else " UYARI: %s bildirimi gonderilemedi (%s)." % (where, note)
    return False, ("Bu is kullanicinin onayini gerektiriyor. Istek %s acildi, tam metni ve kodu kullanicinin telefonuna %s ile "
                   "gonderildi.%s Kullaniciya kodu YALNIZ telefonundaki %s sohbetine yazmasini soyle: ekrandaki yazisma alanindan "
                   "ya da sesle onay verilmez. Kodu yazinca AYNI cagriyi aynen tekrarla. Kodu sen yazamazsin, baska yol deneme."
                   % (rec["id"], where, extra, where))


def _where():
    """Onay kodunun gittigi ve yazilacagi yerin adi (etkin mesaj kanali)."""
    try:
        from . import channel
        return channel.label()
    except Exception:  # noqa: BLE001
        return "mesaj"


def cancel(tool_name, tool_input):
    """Bekleyen istegi iptal eder (isin kendisi ortadan kalkti): `jarvis pending` eski cagriyi gostermesin."""
    h = action_hash(tool_name, tool_input)
    for rec in pending():
        if rec.get("hash") == h:
            rec["status"] = "cancelled"
            _save(rec)


def expire_old():
    t = core.now()
    for rec in _load_all():
        if rec.get("status") == "pending" and rec.get("expires", 0) <= t:
            rec["status"] = "expired"
            _save(rec)
