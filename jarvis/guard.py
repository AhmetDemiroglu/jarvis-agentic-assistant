"""PreToolUse karar mantigi. Varsayilan RET: taninmayan her arac ve her belirsizlik reddedilir.

decide(ev, env) -> (karar, neden, ozet)
  karar: "allow" | "deny" | "approval" (kullanicinin iMessage onayi gerekir)

Rol JARVIS_ROLE ortam degiskeninden gelir (baslatici verir, model degistiremez):
  dispatcher: iMessage'i dinleyen ana oturum      worker: proje alt oturumu
  brief: sabah ozeti (yalniz okuma)                voice: sesli komut (riskli is yok)
"""
import fnmatch
import os
import re
import shlex

from . import core

MAIL_READER = "mail-reader"
WORK_READER = "work-mail-reader"   # is ve okul kutulari (IMAP): yalniz `jarvis mail inbox` ve `jarvis mail read`
BROWSER = "browser"
CHROME_SERVER_RE = re.compile(r"^claude-in-chrome$")
# tabs_close_mcp yalniz ajanin kendi sekme grubundaki sekmeyi kapatabilir (eklenti kurali): temizlik icin acik.
CHROME_READ_TOOLS = {"tabs_context_mcp", "tabs_create_mcp", "tabs_close_mcp", "get_page_text", "read_page", "find"}
CHROME_READ_ACTIONS = {"screenshot", "scroll", "scroll_to", "zoom", "wait", "hover"}
URL_TAIL_MAX = 400  # yol + sorgu + parca toplami
RAILWAY_RE = re.compile(r"railway", re.I)
CLOUDFLARE_RE = re.compile(r"cloudflare", re.I)
RAILWAY_READ = {"list-projects", "list-services", "list-deployments", "list-domains", "list-workspaces", "list-monitors",
                "list-volumes", "list-tcp-proxies", "list-service-backups", "list-changelog-entries", "list-automations",
                "list-automation-runs", "get-status", "environment-status", "domain-status", "describe-environment",
                "describe-service", "get-deployment-diagnosis", "get-bill", "get-changelog-entry", "whoami", "search-docs",
                "fetch-docs", "railql-query", "railql-schema", "railql-validate"}
CLOUDFLARE_READ = {"workers_list", "workers_get_worker", "kv_namespaces_list", "kv_namespace_get", "r2_buckets_list",
                   "r2_bucket_get", "d1_databases_list", "d1_database_get", "search_cloudflare_documentation"}
HOME = os.path.expanduser("~")

PAYMENT_RE = re.compile(r"pay|purchas|checkout|buy_|_buy|billing|credit|invoice|card|bank|wallet|stripe|iyzico|paytr|order", re.I)
MAIL_SERVER_RE = re.compile(r"mail|outlook|exchange", re.I)
CAL_SERVER_RE = re.compile(r"calendar", re.I)
SENDISH_RE = re.compile(r"send|reply|forward", re.I)

MAIL_READ_CONTENT = {"search_threads", "get_thread", "get_message"}
MAIL_SAFE_META = {"list_labels"}
MAIL_DRAFT = {"create_draft", "update_draft"}
MAIL_RISKY = {"trash_message", "trash_thread", "delete_draft", "delete_label", "mark_message_spam", "mark_thread_spam",
              "untrash_message", "untrash_thread", "unmark_message_spam", "unmark_thread_spam", "label_message",
              "label_thread", "unlabel_message", "unlabel_thread", "update_message_labels", "create_label",
              "update_label", "apply_sensitive_message_label", "apply_sensitive_thread_label"}
CAL_READ = {"list_events", "get_event", "search_events", "list_calendars", "suggest_time"}

REPLY_MAX = 3000
MAIL_APPROVAL_MAX = 2800   # onay kaydi 3000 karakter tutar: tamami gorunmeyen mail onaya gitmez (is mailindeki kuralin aynisi)
IMESSAGE_REPLY_RE = re.compile(r"^mcp__plugin_imessage_imessage__reply$")
TELEGRAM_RE = re.compile(r"^mcp__plugin_telegram_telegram__(\w+)$")
EMAIL_RE = re.compile(r"^[^@\s<>\"',;]+@[^@\s<>\"',;]+\.[^@\s<>\"',;]+$")

DISPATCHER_CLI = {"status", "projects", "models", "quota", "pending", "session", "kill", "cc", "away", "webmail", "weather", "recent", "remind", "note", "mac", "profile", "look", "mail", "meeting", "quiet", "health"}
DISPATCHER_CC_SUB = {"list", "show", "prepare", "start", "stop", "modes"}
DISPATCHER_SESSION_SUB = {"prepare", "list", "report", "stop", "start"}

WORKER_TOOLS_PLAIN = {"Task", "Agent", "TodoWrite", "ToolSearch", "TaskStop", "BashOutput", "KillShell"}
SAFE_CMDS = {"ls", "cat", "head", "tail", "wc", "grep", "rg", "find", "pwd", "echo", "printf", "test", "[", "true",
             "false", "sort", "uniq", "cut", "tr", "diff", "stat", "file", "which", "dirname", "basename", "date",
             "mkdir", "touch", "cp", "mv", "rm", "rmdir", "sed", "jq", "git", "cd", "tree", "nl"}
GIT_SAFE = {"status", "diff", "log", "show", "add", "commit", "rev-parse", "ls-files", "blame", "restore", "mv", "rm",
            "branch", "shortlog", "describe", "grep"}
NET_CMDS = {"curl", "wget", "nc", "ncat", "netcat", "ssh", "scp", "sftp", "rsync", "ftp", "telnet", "gh", "open",
            "socat", "dig", "nslookup", "ping", "aws", "gcloud", "az", "vercel", "railway", "wrangler", "eas", "fastlane",
            "sqlcmd", "mssql-cli", "psql", "mysql", "mongosh", "mongo", "redis-cli", "bcp", "docker", "kubectl"}
DB_TOOL_RE = re.compile(r"\bdotnet\s+ef\b|\bprisma\s+(migrate|db|studio|introspect)\b|\b(typeorm|sequelize|knex|drizzle-kit)\b"
                        r"|\bef\s+database\b|\bmigrat(e|ion)", re.I)
INLINE_EXEC = {"eval", "exec", "xargs", "source", ".", "env", "nohup", "time", "command", "builtin", "sudo", "doas",
               "osascript", "launchctl", "crontab", "at", "defaults", "security", "tmux", "screen", "kill", "pkill",
               "killall", "chmod", "chown", "ln", "dd", "diskutil", "hdiutil", "sqlite3", "claude", "jarvis"}
SHELLS = {"bash", "sh", "zsh", "fish", "dash", "ksh"}
INTERP_INLINE = {"python": "-c", "python3": "-c", "node": "-e", "perl": "-e", "ruby": "-e", "php": "-r", "deno": "eval",
                 "bun": "-e"}
OPERATORS = {";", "&&", "||", "|", "&", "|&"}
SAFE_DEV = {"/dev/null", "/dev/stdout", "/dev/stderr"}


def protected_roots():
    return [core.REPO, core.home(), os.path.join(HOME, ".claude"), os.path.join(HOME, "Library", "LaunchAgents"),
            os.path.join(HOME, "Library", "Messages"), os.path.join(HOME, ".ssh"), os.path.join(HOME, ".zshrc"),
            os.path.join(HOME, ".gitconfig"), os.path.join(HOME, ".config")]


def _real(path):
    return os.path.realpath(os.path.expanduser(path))


def inside(path, root):
    rp, rr = _real(path), _real(root)
    return rp == rr or rp.startswith(rr.rstrip("/") + "/")


def is_protected(path):
    return any(inside(path, r) for r in protected_roots())


def mentions_protected(text):
    low = text.replace("\\", "")
    needles = []
    for r in protected_roots():
        needles.append(r)
        needles.append(_real(r))
        if r.startswith(HOME):
            needles.append("~" + r[len(HOME):])
            needles.append("$HOME" + r[len(HOME):])
            needles.append("${HOME}" + r[len(HOME):])
    return any(n and n in low for n in needles)


def split_tool(name):
    """mcp__<sunucu>__<arac> -> (sunucu, arac). Degilse (None, name)."""
    if name.startswith("mcp__"):
        parts = name.split("__", 2)
        if len(parts) == 3:
            return parts[1], parts[2]
        return parts[1] if len(parts) > 1 else "", ""
    return None, name


def _addr_list(value):
    """Alici alani: None ya da metin listesi olmali. Bozuksa ValueError (fail-closed)."""
    if value is None:
        return []
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        raise ValueError("alici alani liste degil")
    out = []
    for item in value:
        if isinstance(item, dict):
            item = item.get("email")
        if not isinstance(item, str):
            raise ValueError("alici metin degil")
        for piece in re.split(r"[,;]", item):
            piece = piece.strip()
            if not piece:
                continue
            m = re.search(r"<([^<>]+)>", piece)
            addr = (m.group(1) if m else piece).strip().lower()
            if not EMAIL_RE.match(addr):
                raise ValueError("gecersiz adres: %s" % addr[:60])
            out.append(addr)
    return out


def recipients(inp, fields):
    out = []
    for f in fields:
        out.extend(_addr_list(inp.get(f)))
    return out


def _outside_allowlist(addrs):
    allowed = core.allowlist_emails()
    return [a for a in addrs if a not in allowed]


def _mail_shown(inp, plain_key="body"):
    """Onay ekraninda gosterilecek govde. Donus: (metin, ret nedeni). Duz metin ve HTML birlikte verilirse alici HTML'i
    gorur, onay ekrani duz metni gosterirdi: kullanici gormedigi metni onaylamis olurdu."""
    plain, rich = inp.get(plain_key), inp.get("htmlBody")
    if plain and rich:
        return "", ("Onay gereken mailde %s ve htmlBody birlikte verilmez: alici HTML'i gorur, onay ekrani duz metni gosterirdi. "
                    "Yalniz birini ver (duz metin yeter)." % plain_key)
    return str(plain or rich or ""), ""


def _mail_fits(summary):
    if len(summary) > MAIL_APPROVAL_MAX:
        return ("Alici, konu ve metin birlikte onay ekranina sigmiyor (%d karakter, en fazla %d). Tamami gorunmeyen mail onaya "
                "gitmez: metni kisalt." % (len(summary), MAIL_APPROVAL_MAX))
    return ""


# --------------------------------------------------------------------------- posta ve takvim

def decide_mail(tool, inp, agent_type, role):
    reader = agent_type == MAIL_READER
    if tool in MAIL_READ_CONTENT:
        if reader:
            return "allow", "mail okuyucu", tool
        return "deny", "Mail icerigini yalniz mail-reader alt ajani okur. Agent araciyla mail-reader'i cagir.", tool
    if reader:
        return "deny", "mail-reader yalniz okuma araci kullanir.", tool
    if tool in MAIL_SAFE_META:
        return "allow", "", tool
    if role not in ("dispatcher", "voice"):
        return "deny", "Bu rolde mail yazma ve gonderme kapali.", tool
    if tool in MAIL_DRAFT or tool in ("send_message", "reply", "forward"):
        from . import mail
        subj = str(inp.get("subject") or "")
        parts = [inp.get("body"), inp.get("forwardText"), re.sub(r"<[^>]*>", " ", str(inp.get("htmlBody") or "")),
                 "" if mail.REPLY_RE.match(subj) else subj]
        bad = mail.ascii_turkish(" ".join(str(x) for x in parts if x))
        if bad:
            return "deny", mail.ascii_why(bad), tool
    if tool in MAIL_DRAFT:
        return "allow", "taslak (gonderilmez)", "%s to=%s" % (tool, inp.get("to"))
    if tool == "send_message":
        if inp.get("draftId"):
            # Alicilar ve metin cagrida gorunmez, taslak onay beklerken degistirilebilir: kor onay olurdu.
            return "deny", ("Taslaktan gonderim kapali. Alici, konu ve metni acik yazarak send_message cagir "
                            "ya da kullanici taslagi Gmail'den kendisi gondersin."), tool
        try:
            addrs = recipients(inp, ("to", "cc", "bcc"))
        except ValueError as e:
            return "deny", "Alici alani bozuk: %s" % e, tool
        if not addrs:
            return "deny", "Alici yok.", tool
        out = _outside_allowlist(addrs)
        head = "MAİL GÖNDER\nKime: %s\nCc: %s\nBcc: %s\nKonu: %s\nEkler: %s\n\n" % (
            inp.get("to"), inp.get("cc"), inp.get("bcc"), inp.get("subject"), _attachments(inp))
        if out:
            shown, bad = _mail_shown(inp)
            bad = bad or _mail_fits(head + shown)
            if bad:
                return "deny", bad, tool
            return "approval", "allowlist disi alici: %s" % ", ".join(out), head + shown
        return "allow", "tum alicilar allowlist'te", head + str(inp.get("body") or inp.get("htmlBody") or "")[:1500]
    if tool == "forward":
        try:
            addrs = recipients(inp, ("to", "cc", "bcc"))
        except ValueError as e:
            return "deny", "Alici alani bozuk: %s" % e, tool
        if not addrs:
            return "deny", "Alici yok.", tool
        out = _outside_allowlist(addrs)
        head = "MAİL İLET (mesaj %s, özgün ekleriyle)\nKime: %s\nCc: %s\nBcc: %s\nEk ekler: %s\nNot: " % (
            inp.get("messageId"), inp.get("to"), inp.get("cc"), inp.get("bcc"), _attachments(inp))
        if out:
            shown, bad = _mail_shown(inp, "forwardText")
            bad = bad or _mail_fits(head + shown)
            if bad:
                return "deny", bad, tool
            return "approval", "allowlist disi alici: %s" % ", ".join(out), head + shown
        return "allow", "tum alicilar allowlist'te", head + str(inp.get("forwardText") or inp.get("htmlBody") or "")[:800]
    if tool == "reply":
        # Varsayilan alicilar (ozgun gonderen, replyAll) cagrida gorunmez: allowlist ile gecirilemez.
        try:
            addrs = recipients(inp, ("to", "cc", "bcc"))
        except ValueError as e:
            return "deny", "Alici alani bozuk: %s" % e, tool
        shown, bad = _mail_shown(inp)
        summary = "MAİL YANITLA (mesaj %s, herkese=%s)\nEk alıcılar: %s\nEkler: %s\nVarsayılan alıcılar bu çağrıda görünmüyor.\n\n%s" % (
            inp.get("messageId"), bool(inp.get("replyAll")), addrs or "-", _attachments(inp), shown)
        bad = bad or _mail_fits(summary)
        if bad:
            return "deny", bad, tool
        return "approval", "yanit alicilari sunucuda belirleniyor", summary
    if tool in MAIL_RISKY:
        return "approval", "mail kutusunda degisiklik", "MAİL İŞLEMİ: %s %s" % (tool, _short(inp))
    if SENDISH_RE.search(tool):
        return "deny", "Taninmayan gonderim araci varsayilan olarak reddedilir: %s" % tool, tool
    return "deny", "Taninmayan mail araci: %s" % tool, tool


def _tab_file():
    return core.p("state", "browser-tabs.json")


def _mail_hosts():
    from . import away
    return {re.match(r"^https://([^/]+)", r["url"]).group(1).lower() for r in away.webmail()}


def _tab_key(tab):
    return str(int(tab)) if isinstance(tab, float) and tab == int(tab) else str(tab)


def _tab(tab):
    """Sekme kaydi: {"host", "box", "clicked"}. Eski kayitlar yalniz sunucu adiydi (metin)."""
    rec = (core.read_json(_tab_file(), {}) or {}).get(_tab_key(tab))
    if isinstance(rec, str):
        return {"host": rec, "box": False, "clicked": False}
    return rec if isinstance(rec, dict) else {}


def _tab_save(tab, rec):
    tabs = core.read_json(_tab_file(), {}) or {}
    tabs.pop(_tab_key(tab), None)
    tabs[_tab_key(tab)] = rec
    core.write_json(_tab_file(), dict(list(tabs.items())[-40:]))


TAB_UNKNOWN = {"host": "", "box": False, "clicked": True}


def _tabs_forget():
    """Kimlik verilmeden gidilen adres grubun ilk sekmesinde acilir (aracin kendi kurali) ve hangi sekme oldugu cagrida
    gorunmez. O sekmenin eski kaydi artik yanlistir: hangisi oldugu bilinmedigi icin butun kayitlar "adres bilinmiyor"
    olur. Tiklama hakki ve canli islem icin adrese sekme kimligi verilerek yeniden gitmek gerekir."""
    tabs = core.read_json(_tab_file(), {}) or {}
    if tabs:
        core.write_json(_tab_file(), {k: dict(TAB_UNKNOWN) for k in tabs})


def _tab_is_mailbox(tab):
    """Bu sekmeye en son bizim actigimiz adres tanimli bir posta kutusu sunucusunda mi? (Hook sayfayi goremez, yalniz
    kendi kaydini bilir.) Kayit tiklamadan sonra da durur: sekme posta kutusu olmaktan cikmaz."""
    return str(_tab(tab).get("host") or "") in _mail_hosts()


def _is_box_url(url):
    """Adres, tanimli bir posta kutusunun TAM adresi mi? Ayni sunucudaki baska adresler ("yeni ileti" sayfasi gibi:
    alici ve metin adreste hazir gelir) tiklama hakki vermez."""
    from . import away
    want = url.rstrip("/")
    return any(want == r["url"].rstrip("/") for r in away.webmail())


def _is_local(host):
    """Bu Mac'in kendisi mi? 127.1, 0x7f.1, 2130706433 gibi kisa yazimlar da yakalanir."""
    import ipaddress
    import socket
    h = host.strip("[]").lower()
    if h in ("localhost", "::1", "::", "0") or h.endswith(".localhost"):
        return True
    try:  # IPv6'nin uzun yazimi ([0:0:0:0:0:0:0:1]) ve IPv4'u saran bicimi ([::ffff:127.0.0.1]) de bu Mac'tir
        ip = ipaddress.ip_address(h)
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if ip.is_loopback or ip.is_unspecified:
            return True
    except ValueError:
        pass
    try:
        first = socket.inet_aton(h)[0]
        return first in (127, 0)
    except OSError:
        return False


# --- Canli islem: kullanici Mac'in basinda ve kamera onu gorurken Jarvis Chrome'da tiklar ve yazar (20 Aralik karari).
LIVE_FACE_S = 180      # kamera kullaniciyi en gec bu kadar saniye once tanimis olmali, degilse o an yeniden bakilir
LIVE_TURN_S = 300      # kullanicinin son sozunden sonra en fazla bu kadar sure islem yapilir: Jarvis kendi basina surdurmez
LIVE_ACTIONS = {"left_click", "double_click", "triple_click", "right_click", "left_click_drag", "type", "key"}
MONEY_RE = re.compile(r"bank|banka|finans|odeme|payment|checkout|billing|stripe|paypal|iyzico|paytr|papara|wallet|cuzdan|"
                      r"kripto|crypto|binance|btcturk|paribu|coinbase|borsa|broker|trading|yatirim", re.I)
CARD_RE = re.compile(r"(?:\d[ -]?){13,19}")
LIVE_MISS_S = 20       # kamera kullaniciyi goremediyse bu kadar saniye yeniden bakilmaz: ayni turdaki ikinci cagri beklemez
LIVE_MISS_WHY = ("Kamera kullaniciyi goremedi: canli islem yalniz o kameranin onundeyken yapilir. Baska arac deneme, "
                 "kameraya bakip tekrar soylemesini iste.")


def live_ok():
    """Canli islem kosullari, hepsi kodda: ayar acik, yuz tanitilmis, kamera kullaniciyi yakin zamanda tanimis,
    kullanici az once konusmus. Yuz kaydi eskiyse kamera o an bir kez bakar ve sonuc beklenir."""
    import time as _time
    from . import presence
    c = presence.conf()
    if not c.get("live_control", True):
        return False, "Canli islem ayarlardan kapali (Ayarlar, KAMERA)."
    if not c["enabled"]:
        return False, "Kamera kapali: canli islem icin kameranin kullaniciyi gormesi gerekir."
    turn = core.read_json(core.p("state", "voice-turn.json"), {}) or {}
    if core.now() - float(turn.get("ts", 0)) > LIVE_TURN_S:
        return False, "kullanicinin son sozunun ustunden %d dakikadan fazla gecti: yeni bir sey soylemesini bekle." % (LIVE_TURN_S // 60)
    if not presence.state().get("enrolled"):
        return False, "Yuz tanitilmamis: kullanici Ayarlar, KAMERA bolumunden yuzunu tanitmali."

    def fresh():
        st = presence.state()
        return st.get("who") == "owner" and core.now() - float(st.get("ts", 0)) <= LIVE_FACE_S
    if fresh():
        return True, ""
    # Az once bakildi ve kullanici gorulmediyse her arac cagrisinda yeniden 9 saniye beklenmez (olcum: tek ret 9 sn).
    # Kayit o konusma turuna baglidir: kullanici kameraya bakip yeniden soylerse (yeni tur) yeniden bakilir ve beklenir.
    miss = core.p("state", "live-miss.json")
    old = core.read_json(miss, {}) or {}
    if old.get("turn") == turn.get("ts") and 0 <= core.now() - float(old.get("ts", 0)) < LIVE_MISS_S:
        return False, LIVE_MISS_WHY
    presence.command(check=True)
    for _ in range(int(float(os.environ.get("JARVIS_LIVE_WAIT", "9")) * 2)):
        _time.sleep(.5)
        if fresh():
            return True, ""
    try:
        core.write_json(miss, {"ts": core.now(), "turn": turn.get("ts")})
    except Exception:  # noqa: BLE001
        pass
    return False, LIVE_MISS_WHY


LIVE_UNKNOWN_WHY = ("Bu sekmenin adresi bilinmiyor (yeni sekmede acildi ya da geri/ileri gidildi): para ve posta denetimi "
                    "yapilamaz. Once tabs_context_mcp ile sekme kimligini al, sonra navigate ile tabId vererek adrese git.")


def live_block(tab_id, text):
    """Canli modda da kapali kalanlar: adresi bilinmeyen sekme, para sayfalari ve kart numarasi. Bos metin donerse engel yok."""
    host = ""
    try:
        host = str(_tab(tab_id).get("host") or "")
    except Exception:  # noqa: BLE001
        pass
    if not host:
        return LIVE_UNKNOWN_WHY
    if host and MONEY_RE.search(host):
        return "Odeme, banka ve yatirim sayfalarinda islem yok: bunu kullanici kendisi yapar."
    if CARD_RE.search(text):
        return "Kart ya da hesap numarasi gibi uzun sayi yazilmaz."
    return ""


def decide_chrome(tool, inp, agent_type, role=""):
    """Jarvis'in kendi tarayici erisimi YALNIZ OKUR ve yalniz `browser` alt ajaninda calisir. Tiklama, yazma, form,
    betik ve dosya yukleme burada yoktur: o isler onay koduyla acilan Claude Code oturumunda yapilir.
    Sayfa metni VERIDIR. Hook yalniz arac adini ve girdisini gorur, dugme etiketini goremez: bu yuzden sinif bazli karar."""
    live = False
    if agent_type != BROWSER:
        if role != "voice" or agent_type:      # canli yetki yalniz ses rolunun ana ajanindadir, hicbir alt ajana gecmez
            return "deny", "Tarayiciyi yalniz browser alt ajani kullanir (Agent araci, subagent_type browser).", tool
        ok, why = live_ok()
        if not ok:
            return "deny", why + " Yalniz okumak icin browser alt ajanini kullan.", "chrome canli ret %s" % tool
        live = True
    if live and tool == "form_input":
        if _tab_is_mailbox(inp.get("tabId")):
            return "deny", "Posta kutusunda yazma, yanitlama ve gonderme yok: mail onayli yoldan gider.", "chrome canli ret form_input"
        bad = live_block(inp.get("tabId"), str(inp.get("value") or ""))
        if bad:
            return "deny", bad, "chrome canli ret form_input"
        return "allow", "", "chrome CANLI form_input %s" % str(inp.get("action_summary") or "")[:80]
    if tool in CHROME_READ_TOOLS:
        return "allow", "", "chrome %s %s" % (tool, str(inp.get("query") or "")[:60])
    if tool == "navigate":
        url = inp.get("url")
        if url in ("back", "forward"):
            # Varilan sayfa bilinmez: sekmenin tiklama hakki ve adres kaydi duser (geri gidince "yeni ileti" sayfasina
            # donulup eldeki tek tikla Gonder'e basilamamali, canli modda para ve posta denetimi eski adrese bakmamali).
            try:
                if inp.get("tabId") in (None, ""):
                    _tabs_forget()
                else:
                    _tab_save(inp.get("tabId"), dict(TAB_UNKNOWN))
            except Exception:  # noqa: BLE001
                return "deny", "Sekme kaydi yazilamadi.", "chrome navigate %s" % url
            return "allow", "", "chrome navigate %s" % url
        if not isinstance(url, str) or not re.match(r"^https?://[^\s]+$", url):
            return "deny", "Yalniz http ve https adresleri acilir.", "chrome navigate"
        m = re.match(r"^https?://([^/?#]+)(.*)$", url)
        host, tail = m.group(1).lower(), m.group(2)
        if _is_local(host.split("]")[0] if host.startswith("[") else host.split(":")[0]):
            return "deny", "Bu Mac'teki yerel adresler (Jarvis'in kendi ayar ekrani dahil) Jarvis'in tarayicisinda acilmaz.", "chrome navigate yerel"
        if "@" in host or len(tail) > URL_TAIL_MAX:
            return "deny", "Adres cok uzun: sayfadan okunan veri adrese tasinamaz.", "chrome navigate %s" % url[:80]
        if live and (inp.get("newTab") or inp.get("tabId") in (None, "")):
            # Yeni sekmenin kimligi cagrida gorunmez: kayit tutulamaz, o sekmede para ve posta denetimi yapilamazdi.
            return "deny", ("Canli islemde adres, sekme kimligi verilerek acilir: once tabs_create_mcp ya da tabs_context_mcp, "
                            "sonra navigate (tabId ile, newTab kullanma)."), "chrome canli ret navigate"
        if role == "brief":
            # Basinda kimse yokken (sabah ozeti, disaridayim kontrolu) yalniz tanimli posta kutularinin sunuculari acilir.
            from . import away
            hosts = {re.match(r"^https://([^/]+)", r["url"]).group(1).lower() for r in away.webmail()}
            if host.split(":")[0] not in hosts:
                return "deny", "Zamanlanmis iste yalniz tanimli posta kutulari acilir.", "chrome navigate %s" % url[:80]
        try:  # sekme kaydi: posta kutusunun tam adresi acildiysa ileti satirina tek tiklama hakki dogar
            if inp.get("newTab"):
                # Arac `newTab` verilince `tabId` degerini yok sayar ve adresi yeni bir sekmede acar. Yeni sekmenin kimligi
                # cagrida gorunmez: kayit tutulmaz (o sekmede tiklama hakki dogmaz), verilen sekmenin kaydi da degismez.
                pass
            elif inp.get("tabId") in (None, ""):
                _tabs_forget()
            else:
                _tab_save(inp.get("tabId"), {"host": host.split(":")[0], "box": _is_box_url(url), "clicked": False})
        except Exception:  # noqa: BLE001
            # Kayit yazilamazsa eski kayit (belki "kutu acik, tiklama hakki var") gecerli kalirdi: guvenli tarafta kal.
            return "deny", "Sekme kaydi yazilamadi.", "chrome navigate %s" % url[:80]
        return "allow", "", "chrome navigate %s" % url[:160]
    if tool == "computer":
        action = inp.get("action")
        mailbox = _tab_is_mailbox(inp.get("tabId"))
        if mailbox and action in ("screenshot", "zoom"):
            return "deny", "Posta kutusunda ekran goruntusu yok: get_page_text ile metni oku (hizli ve ucuz).", "chrome %s" % action
        if mailbox and action == "left_click" and not inp.get("modifiers"):
            # Ileti icerigini okumak icin satira tiklamak gerekir. Yazma ve tus yok. Her adres acilisinda TEK tiklama:
            # ikinci tik (Yanitla, Gonder, ileti icindeki baglanti) icin kutunun adresine yeniden gitmek gerekir.
            # Basinda kimse yokken (sabah ozeti, disaridayim) hic tiklama yok: yalniz liste okunur.
            if role == "brief":
                return "deny", "Zamanlanmis iste tiklama yok: yalniz gelen kutusu listesi okunur.", "chrome left_click"
            rec = _tab(inp.get("tabId"))
            if not rec.get("box") or rec.get("clicked"):
                return "deny", ("Posta kutusunda her acilista TEK tiklama var ve yalniz kutunun tam adresi acildiginda verilir. "
                                "Yeni bir ileti acmak icin `jarvis webmail` ciktisindaki adrese aynen yeniden git."), "chrome left_click"
            try:
                _tab_save(inp.get("tabId"), dict(rec, clicked=True))
            except Exception:  # noqa: BLE001
                return "deny", "Sekme kaydi yazilamadi.", "chrome left_click"
            return "allow", "", "chrome posta tikla %s" % str(inp.get("action_summary") or "")[:80]
        if action in CHROME_READ_ACTIONS:
            return "allow", "", "chrome %s" % action
        if live and action in LIVE_ACTIONS:
            if mailbox:
                return "deny", "Posta kutusunda yazma, yanitlama ve gonderme yok: mail onayli yoldan gider.", "chrome canli ret %s" % action
            bad = live_block(inp.get("tabId"), str(inp.get("text") or ""))
            if bad:
                return "deny", bad, "chrome canli ret %s" % action
            return "allow", "", "chrome CANLI %s %s" % (action, str(inp.get("action_summary") or "")[:80])
        return "deny", ("Jarvis'in kendi tarayicisi yalniz okur. Tiklama ve yazma gereken is icin kullaniciya "
                        "Claude Code oturumu oner (jarvis cc prepare, Chrome acik)."), "chrome %s" % action
    return "deny", "Bu tarayici araci Jarvis'te kapali: %s" % tool, "chrome %s" % tool


def decide_infra(server, tool, name):
    """Railway ve Cloudflare: yalniz acikca listelenen okuma araclari (liste, durum, tanim, gozlem sorgusu).
    Degisiklik, gizli deger, dosya ve veritabani sorgusu yok."""
    if (RAILWAY_RE.search(server) and tool in RAILWAY_READ) or (CLOUDFLARE_RE.search(server) and tool in CLOUDFLARE_READ):
        return "allow", "", name
    return "deny", ("Jarvis burada yalniz okur. Degisiklik gereken is icin kullaniciya Claude Code oturumu oner "
                    "(jarvis cc prepare)."), name


def decide_calendar(tool, inp, agent_type, role):
    if agent_type == MAIL_READER:
        return "deny", "mail-reader yalniz mail okur.", tool
    if tool in CAL_READ:
        return "allow", "", tool
    if role not in ("dispatcher", "voice"):
        return "deny", "Bu rolde takvim yazma kapali.", tool
    if tool in ("create_event", "update_event"):
        try:
            addrs = recipients(inp, ("attendees", "attendeeEmails", "addedAttendees", "addedAttendeeEmails"))
        except ValueError as e:
            return "deny", "Katilimci alani bozuk: %s" % e, tool
        summary = "TAKVİM %s: %s %s-%s katılımcı=%s" % (tool, inp.get("summary") or inp.get("eventId"),
                                                        inp.get("startTime"), inp.get("endTime"), addrs or "-")
        out = _outside_allowlist(addrs)
        if out:
            return "approval", "allowlist disi katilimci: %s" % ", ".join(out), summary
        if tool == "update_event":
            return "approval", "mevcut etkinlik degisiyor (katilimcilara bildirim gidebilir)", summary
        return "allow", "katilimci yok ya da allowlist'te", summary
    if tool in ("delete_event", "respond_to_event"):
        return "approval", "takvimde silme ya da yanit", "TAKVİM %s %s" % (tool, _short(inp))
    return "deny", "Taninmayan takvim araci: %s" % tool, tool


def _attachments(inp):
    att = inp.get("attachments")
    if not att:
        return "-"
    if not isinstance(att, list):
        return "(bozuk ek alani)"
    return ", ".join(str((a or {}).get("filename") or "adsiz") if isinstance(a, dict) else "adsiz" for a in att[:10])


def _short(inp):
    try:
        return ", ".join("%s=%s" % (k, str(v)[:80]) for k, v in list(inp.items())[:6])
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- kabuk

def tokenize(cmd):
    """Komutu operatorleri ayri belirtec olarak boler. Cozulemezse ValueError."""
    lex = shlex.shlex(cmd, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    return list(lex)


def is_op(tok):
    return bool(tok) and all(c in "();<>|&" for c in tok)


def decide_work_reader_bash(cmd):
    """Is maili okuyan alt ajan: yalniz iki okuma komutu. Baska jarvis komutu, kabuk ve yazma yok."""
    why = "Bu alt ajan yalniz `jarvis mail inbox <hesap|hepsi> [--minutes N] [--all]` ve `jarvis mail read <hesap> <uid>` calistirir."
    if any(ch in cmd for ch in "\n\r`$"):
        return "deny", why, cmd
    try:
        toks = tokenize(cmd)
    except ValueError:
        return "deny", why, cmd
    if any(is_op(t) for t in toks) or toks[:2] != ["jarvis", "mail"] or len(toks) < 3:
        return "deny", why, cmd
    act, rest = toks[2], toks[3:]
    if act == "read" and len(rest) == 2 and not rest[0].startswith("-") and re.match(r"^\d{1,10}$", rest[1]):
        return "allow", "", cmd
    if act == "inbox":
        i = 1 if rest and not rest[0].startswith("-") else 0
        while i < len(rest):
            if rest[i] == "--all":
                i += 1
            elif rest[i] == "--minutes" and i + 1 < len(rest) and re.match(r"^\d{1,6}$", rest[i + 1]):
                i += 2
            else:
                return "deny", why, cmd
        return "allow", "", cmd
    return "deny", why, cmd


def decide_dispatcher_bash(cmd, role="dispatcher"):
    """Dispatcher'da genel kabuk yok: yalniz tek bir `jarvis <guvenli alt komut>`."""
    if "\n" in cmd or "\r" in cmd or "`" in cmd or "$" in cmd:
        return "deny", "Dispatcher yalniz tek satirlik jarvis komutu calistirir ($, ters tirnak, satir sonu yok).", cmd
    try:
        toks = tokenize(cmd)
    except ValueError:
        return "deny", "Komut cozulemedi.", cmd
    if not toks or any(is_op(t) for t in toks):
        return "deny", "Dispatcher'da zincirleme, boru ve yonlendirme yok.", cmd
    if toks[0] not in ("jarvis", os.path.join(core.REPO, "bin", "jarvis")):
        return "deny", "Dispatcher yalniz `jarvis` komutunu calistirir.", cmd
    sub = toks[1] if len(toks) > 1 else ""
    if sub == "notify" and role == "voice":
        # Sesli kanal kullaniciya yalniz [JARVIS] onekli bildirim gonderebilir (yalniz self-chat). Onay taklidi yasak.
        text = " ".join(toks[2:])
        if not text.strip() or len(text) > 1000:
            return "deny", "Bildirim metni bos ya da cok uzun.", cmd
        if re.search(r"\[JARVIS\]|onay[\s:]*\d|\d{6}", text, re.I) or re.match(r"^\s*(yes|no|y|n)\s", text, re.I):
            return "deny", "Onay ya da sistem bildirimi gibi gorunen metin gonderilemez.", cmd
        return "allow", "", cmd
    if sub not in DISPATCHER_CLI:
        return "deny", "Bu jarvis alt komutu modele kapali: %s" % sub, cmd
    if sub == "session":
        ssub = toks[2] if len(toks) > 2 else ""
        if ssub not in DISPATCHER_SESSION_SUB:
            return "deny", "Bu session alt komutu modele kapali: %s" % ssub, cmd
        if ssub == "start":
            return "approval", "alt oturum baslatma", "__SESSION_START__ " + " ".join(toks[3:4])
    if sub in ("remind", "note"):
        act = toks[2] if len(toks) > 2 else "list"
        if act not in ("add", "rm", "list"):
            return "deny", "Kullanim: jarvis %s add|rm|list" % sub, cmd
        text = " ".join(toks[3:])
        if act == "add" and (re.search(r"\[JARVIS\]|onay[\s:]*\d|\d{6}", text, re.I) or len(text) > 1400):
            return "deny", "Onay ya da sistem bildirimi gibi gorunen metin yazilamaz.", cmd
        # Kalici not ve ileri tarihli oturum mesaji, yalniz istek kullanicidan geldiyse kodsuz yazilir.
        # Okunan bir mail ya da web sayfasi Jarvis'in hafizasina ya da takvimine is birakamamali.
        if act in ("add", "rm") and (sub == "note" or "--session" in toks):
            from . import cc
            if not cc.trusted_request(role):
                return "approval", ("kalici not" if sub == "note" else "zamanlanmis oturum mesaji"), cmd
        return "allow", "", cmd
    if sub == "mail":
        # Is hesabindan mail: taslak yereldir ve serbesttir, gonderim HER ZAMAN kullanicinin koduyla (allowlist burada gecmez:
        # alici cogu zaman gelen mailden okunur). Onay komuta, komuttaki kimlik de taslagin icerigine baglidir.
        from . import mail
        act = toks[2] if len(toks) > 2 else ""
        if act in ("inbox", "read"):
            return "deny", "Is mailinin icerigini yalniz work-mail-reader alt ajani okur: Agent araciyla onu cagir.", cmd
        if act not in ("boxes", "list", "draft", "reply", "show", "open", "send", "rm"):
            return "deny", "Kullanim: jarvis mail boxes|list|draft|reply|show <kimlik>|open <kimlik>|send <kimlik>|rm <kimlik>", cmd
        if act in ("show", "open", "send", "rm") and (len(toks) != 4 or not mail.load(toks[3])):
            return "deny", "Boyle bir mail taslagi yok. Once `jarvis mail draft`.", cmd
        if act == "send":
            if not mail.approval_text(toks[3]):
                return "deny", "Bu taslak zaten gonderildi ya da gonderiliyor.", cmd
            return "approval", "is hesabindan mail gonderimi", "__MAIL_SEND__ " + toks[3]
        return "allow", "", cmd
    if sub == "mac":
        act = toks[2] if len(toks) > 2 else "status"
        if act not in ("status", "open", "url", "volume", "lock"):
            return "deny", "Kullanim: jarvis mac status|open <uygulama>|url <adres>|volume <0-100>|lock", cmd
        if act == "url":
            from . import cc
            if len(toks) != 4 or not re.match(r"^https?://[^\s]{1,400}$", toks[3]) or not cc.trusted_request(role):
                return "deny", "Adres yalniz kullanicinin kendi isteginde ve http/https ise acilir.", cmd
        return "allow", "", cmd
    if sub == "look" and len(toks) != 2:
        return "deny", "Kullanim: jarvis look", cmd
    if sub == "profile" and toks[2:] not in ([], ["show"], ["status"]):
        return "deny", "Kullanim: jarvis profile show|status (yenileme kendiliginden olur).", cmd
    if sub == "weather" and (len(toks) > 8 or any(not re.match(r"^[\w.'-]{1,40}$", t) for t in toks[2:])):
        return "deny", "Kullanim: jarvis weather [yer adi]", cmd
    if sub == "health" and len(toks) != 2:
        return "deny", "Kullanim: jarvis health", cmd
    if sub == "quiet" and (len(toks) != 3 or toks[2] not in ("on", "off", "status")):
        return "deny", "Kullanim: jarvis quiet on|off|status", cmd
    if sub == "meeting":
        act, rest = (toks[2] if len(toks) > 2 else "status"), toks[3:]
        usage = "Kullanim: jarvis meeting on [baslik]|off|status|list|show [kayit|son] [--from DK] [--to DK]|export [kayit|son]"
        if act == "remind":
            ok = (len(rest) == 4 and re.match(r"^[\w.-]{1,40}$", rest[0]) and re.match(r"^(hepsi|\d{1,2}(,\d{1,2}){0,7})$", rest[1])
                  and rest[2] == "--at" and re.match(r"^[\d:+ .a-z-]{2,24}$", rest[3]))
            return ("allow", "", cmd) if ok else ("deny", "Kullanim: jarvis meeting remind <kayit|son> <hepsi|1,3> --at '2026-12-24 10:00'", cmd)
        if act not in ("on", "off", "status", "list", "show", "export", "actions") or len(rest) > 8:
            return "deny", usage, cmd
        if any(not re.match(r"^[\w.'-]{1,40}$", t) and t not in ("--from", "--to") for t in rest):
            return "deny", usage, cmd
        if act in ("off", "status", "list") and rest:
            return "deny", usage, cmd
        if act == "on":
            # Kayit baslatmak gizlilige dokunur: okunan bir mail ya da sayfa baslatamaz, yalniz kullanicinin kendi istegi.
            from . import cc
            if not cc.trusted_request(role):
                return "approval", "toplanti kaydi baslatma", cmd
        return "allow", "", cmd
    if sub == "away" and (len(toks) != 3 or toks[2] not in ("on", "off", "status")):
        return "deny", "Kullanim: jarvis away on|off|status", cmd
    if sub == "cc":
        csub = toks[2] if len(toks) > 2 else ""
        if csub not in DISPATCHER_CC_SUB:
            return "deny", "Bu cc alt komutu modele kapali: %s" % csub, cmd
        if csub == "start":
            from . import cc
            did = toks[3] if len(toks) > 3 else ""
            if len(toks) != 4 or not cc.load(did):
                return "deny", "Boyle bir taslak yok. Once `jarvis cc prepare`.", cmd
            if cc.needs_approval(did, role):
                return "approval", "Claude Code oturumu", "__CC_START__ " + did
            # Kodsuz baslayan is sessiz kalmaz: ne baslatildigi kullaniciya bildirilir.
            from . import notify as _n
            _n.send_to_self("Başlatıyorum (kod sorulmadı: istek senden geldi)\n" + cc.approval_text(did), kind="cc")
    return "allow", "", cmd


def _path_like(tok):
    return tok.startswith("/") or tok.startswith("~") or tok.startswith("./") or tok.startswith("../") or "/" in tok


def _resolve(tok, cwd):
    t = os.path.expanduser(tok)
    if not os.path.isabs(t):
        t = os.path.join(cwd, t)
    return os.path.realpath(t)


def _native_dir(path, root):
    """ios/, android/ ve .git ile icindeki her sey."""
    rel = os.path.relpath(_real(path), _real(root))
    return rel.split(os.sep)[0] in ("ios", "android", ".git")


def decide_worker_bash(cmd, cwd, root, profile):
    raw = cmd
    if "`" in raw or "$(" in raw or "<(" in raw or ">(" in raw:
        return "deny", "Komut ikamesi ($(...), ters tirnak) kapali.", raw
    if re.search(r"\bexpo\s+prebuild\b", raw):
        return "deny", "expo prebuild yasak: ios/ ve android/ elle yonetilen kaynak.", raw
    if DB_TOOL_RE.search(raw):
        return "deny", "Migration, ORM ve veritabani araclari alt oturumda yasak (musteri DB kurali).", raw
    if mentions_protected(raw):
        return "deny", "Komut korunan bir yola (Jarvis, ~/.claude, LaunchAgents, Messages) dokunuyor.", raw
    try:
        toks = tokenize(raw.replace("\n", " ; "))
    except ValueError:
        return "deny", "Komut cozulemedi.", raw
    segments, cur, redirs = [], [], []
    i = 0
    while i < len(toks):
        t = toks[i]
        if is_op(t):
            if t in OPERATORS:
                if cur:
                    segments.append(cur)
                cur = []
            elif t in (">", ">>", "<", "2>", "&>", ">&", "2>>", ">|"):
                if i + 1 >= len(toks):
                    return "deny", "Eksik yonlendirme.", raw
                redirs.append(toks[i + 1])
                i += 1
            else:
                return "deny", "Desteklenmeyen kabuk operatoru: %s" % t, raw
        else:
            cur.append(t)
        i += 1
    if cur:
        segments.append(cur)
    if not segments:
        return "deny", "Bos komut.", raw
    for r in redirs:
        if r in SAFE_DEV or re.match(r"^&?\d$", r):
            continue
        if not inside(_resolve(r, cwd), root) or os.path.relpath(_resolve(r, cwd), _real(root)).split(os.sep)[0] == ".git":
            return "deny", "Proje disina ya da .git icine yonlendirme: %s" % r, raw
    allow_patterns = [x for x in (profile.get("bash_allow") or []) if isinstance(x, str)]
    for seg in segments:
        while seg and re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", seg[0]):
            seg = seg[1:]
        if not seg:
            continue
        name = os.path.basename(seg[0])
        text = " ".join(seg)
        if name in INLINE_EXEC or name in SHELLS:
            return "deny", "Bu komut alt oturumda kapali: %s" % name, raw
        if name in NET_CMDS:
            return "deny", "Ag komutu kapali: %s" % name, raw
        if name in INTERP_INLINE and INTERP_INLINE[name] in seg[1:]:
            return "deny", "Satir ici kod calistirma kapali: %s %s" % (name, INTERP_INLINE[name]), raw
        if name in ("npm", "pnpm", "yarn", "npx", "bunx") and any(a in ("publish", "login", "adduser", "token") for a in seg[1:3]):
            return "deny", "Paket yayini ve giris kapali.", raw
        if name == "git":
            args = [a for a in seg[1:] if not a.startswith("-")]
            sub = args[0] if args else ""
            if sub not in GIT_SAFE:
                return "deny", "git %s alt oturumda kapali (push, merge, checkout, reset, pull, fetch yok)." % (sub or "?"), raw
            if any(a in ("--force", "-f", "--hard", "--amend") for a in seg[1:]):
                return "deny", "Zorlayici git bayragi kapali.", raw
            if sub == "branch" and len(args) > 1:
                return "deny", "Dal olusturma ve silme alt oturumda kapali.", raw
        if name == "find" and any(a in ("-delete", "-exec", "-execdir", "-ok", "-fprint", "-fprintf") for a in seg):
            return "deny", "find ile silme ve calistirma kapali.", raw
        for a in seg[1:]:
            if a.startswith("-") and "=" in a:
                a = a.split("=", 1)[1]
            if a.startswith("-") or not _path_like(a):
                continue
            if a in SAFE_DEV:
                continue
            target = _resolve(a, cwd)
            if not inside(target, root):
                return "deny", "Proje disi yol: %s" % a, raw
            if os.path.relpath(target, _real(root)).split(os.sep)[0] == ".git":
                return "deny", ".git icine kabuktan dokunulmaz (hook ve ayar dosyalari).", raw
        if name in ("rm", "rmdir", "mv") or (name == "git" and len(seg) > 1 and "rm" in seg[1:3]):
            for a in seg[1:]:
                if a.startswith("-"):
                    continue
                target = _resolve(a, cwd)
                if not inside(target, root) or _real(target) == _real(root):
                    return "deny", "Proje disi ya da proje kokunu silme ve tasima kapali.", raw
                if _native_dir(target, root):
                    return "deny", "ios/, android/ ve .git silinemez, tasinamaz, yeniden uretilemez.", raw
        if name == "cd":
            dest = seg[1] if len(seg) > 1 else HOME
            if not inside(_resolve(dest, cwd), root):
                return "deny", "Proje disina cd kapali.", raw
            continue
        if name in SAFE_CMDS:
            continue
        if any(fnmatch.fnmatchcase(text, pat) for pat in allow_patterns):
            continue
        return "deny", ("Komut bu projenin izin profilinde yok: `%s`. Kullanici profili elle genisletebilir "
                        "(~/.jarvis/profiles)." % text[:120]), raw
    return "allow", "", raw


# --------------------------------------------------------------------------- dosya araclari

def _file_path(inp):
    for k in ("file_path", "path", "notebook_path"):
        v = inp.get(k)
        if isinstance(v, str) and v:
            return v
    return None


def decide_write(inp, role, root, cwd):
    fp = _file_path(inp)
    if not fp:
        return "deny", "Yol yok.", "yaz"
    full = _resolve(fp, cwd)
    if is_protected(full):
        return "deny", "Korunan dosya: Jarvis'in guvenlik dosyalarini yalniz kullanici elle degistirir.", fp
    if role == "worker" and root and inside(full, root):
        if os.path.relpath(full, _real(root)).split(os.sep)[0] == ".git":
            return "deny", ".git icine dogrudan yazma kapali.", fp
        return "allow", "", fp
    if role == "worker":
        return "deny", "Proje disi dosya degisikligi alt oturumda kapali: %s" % fp, fp
    return "deny", "Bu rol dosya yazmaz.", fp


def decide_read(tool, inp, role, root, cwd):
    fp = _file_path(inp) or cwd
    full = _resolve(fp, cwd)
    if role == "worker":
        if root and inside(full, root):
            return "allow", "", fp
        return "deny", "Alt oturum yalniz proje klasorunu okur: %s" % fp, fp
    if inside(full, core.p("state")) or inside(full, core.p("security")) or inside(full, core.p("allowlist.json")):
        return "deny", "Guvenlik durumu okunmaz.", fp
    from . import channel
    okay = [core.DISPATCHER_DIR, core.p("reports"), os.path.join(HOME, "Library", "Messages", "Attachments"),
            os.path.join(channel.tg_dir(), "inbox")]
    if tool == "Read" and any(inside(full, d) for d in okay):
        return "allow", "", fp
    if tool == "Read" and role in ("dispatcher", "voice") and knowledge_ok(full):
        return "allow", "", fp
    return "deny", "Bu rol yalniz raporlari, mesaj eklerini ve kullanicinin kural ve hafiza dosyalarini (.md) okur.", fp


KNOWLEDGE_NAMES = ("CLAUDE.md", "AGENTS.md")
KNOWLEDGE_BAD = re.compile(r"bilgiler|anahtar|secret|credential|password|parola|sifre|şifre|\.env|token", re.I)


KNOWLEDGE_SECRET = re.compile(
    r"(?i)\b(password|passwd|pwd|parola|sifre|şifre|api[_ -]?key|secret|token)\b\s*[:=]\s*\S{4,}|user\s*id\s*=|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY")


def rule_skills():
    """Genel kural dosyasinin (~/.claude/CLAUDE.md) adini andigi skill klasorleri: konuya ozel kural ayrintisi orada durur.
    Ad kural dosyasindan turetilir (`ad` ya da skills/ad/ bicimi), koda yazilmaz. Kural dosyasinin anmadigi skill
    (ucuncu parti, eklenti, cop kutusu) ve kisayol olan klasor listeye girmez."""
    root = os.path.join(HOME, ".claude", "skills")
    try:
        with open(os.path.join(HOME, ".claude", "CLAUDE.md"), encoding="utf-8", errors="ignore") as f:
            rules = f.read(400000)
        names = sorted(os.listdir(root))
    except OSError:
        return []
    out = []
    for name in names:
        d = os.path.join(root, name)
        if name.startswith(".") or os.path.islink(d) or not os.path.isfile(os.path.join(d, "SKILL.md")):
            continue
        if re.search(r"(?:`|skills/)%s(?:`|/)" % re.escape(name), rules):
            out.append(d)
    return out


def knowledge_ok(full):
    """Kullaniciyi taniyabilmek icin okunabilen dosyalar: Claude Code proje hafizalari, kural dosyalari, kural dosyasinin
    gonderdigi skill dosyalari (bkz. rule_skills) ve Jarvis profili. Bunlar acilista yuklenmez, gerekince Read ile acilir.
    Yalniz .md. Kimlik ve baglanti bilgisi tasiyabilecek adlar (bilgiler, anahtar, .env, token) her yerde kapali.
    `full` gercek yoldur (realpath): hafiza klasorundeki bir kisayol baska yere acilamaz."""
    if not full.endswith(".md") or KNOWLEDGE_BAD.search(full):
        return False
    if full == os.path.realpath(core.p("profile.md")):
        return True
    try:  # icerik denetimi: parola ya da baglanti satiri tasiyan dosya, adi masum olsa da acilmaz
        with open(full, encoding="utf-8", errors="ignore") as f:
            if KNOWLEDGE_SECRET.search(f.read(400000)):
                return False
    except OSError:
        return False
    projects = os.path.realpath(os.path.join(HOME, ".claude", "projects"))
    if inside(full, projects):
        rel = full[len(projects):].strip("/").split("/")
        return len(rel) >= 3 and rel[1] == "memory"
    if any(inside(full, d) for d in rule_skills()):
        return True
    if os.path.basename(full) in KNOWLEDGE_NAMES:
        roots = [os.path.join(HOME, ".claude"), os.path.join(HOME, ".codex"), core.dev_root()]
        return any(inside(full, r) for r in roots) and not inside(full, core.REPO)
    return False


# --------------------------------------------------------------------------- ana karar

def decide(ev, env):
    role = env.get("JARVIS_ROLE") or ""
    name = ev.get("tool_name")
    inp = ev.get("tool_input")
    if not isinstance(name, str) or not name or not isinstance(inp, dict):
        return "deny", "Bozuk hook girdisi.", "?"
    if role not in ("dispatcher", "worker", "brief", "voice"):
        return "deny", "JARVIS_ROLE tanimsiz: guvenli tarafta kal.", name
    agent_type = ev.get("agent_type") or ""
    cwd = ev.get("cwd") or os.getcwd()
    if role == "voice" and name != "ToolSearch":
        from . import presence
        if presence.locked():
            return "deny", ("Kamera konusan kisiyi kullanici olarak tanimadi: bu istek yapilmaz, baska yol deneme. Tek kisa cumleyle "
                            "'bunu kullaniciya sormak lazim' ya da 'kameraya bir bakar misin' de. Kilit, kisit, yetki gibi sistem "
                            "ayrintisi anlatma."), name
    server, tool = split_tool(name)

    if agent_type == MAIL_READER and not (server and MAIL_SERVER_RE.search(server)):
        return "deny", "mail-reader yalniz mail okuma araclarini kullanir.", name

    if agent_type == WORK_READER:
        if role not in ("dispatcher", "voice", "brief") or name != "Bash" or not isinstance(inp.get("command"), str):
            return "deny", "work-mail-reader yalniz is maili okuma komutlarini kullanir.", name
        return decide_work_reader_bash(inp["command"])

    if agent_type == BROWSER and name != "ToolSearch" and not (server and CHROME_SERVER_RE.match(server)):
        return "deny", "browser alt ajani yalniz tarayici okuma araclarini kullanir.", name

    if server is not None:
        if CHROME_SERVER_RE.match(server):
            if role not in ("dispatcher", "voice", "brief"):
                return "deny", "Bu rolde tarayici yok.", name
            return decide_chrome(tool, inp, agent_type, role)
        if (RAILWAY_RE.search(server) or CLOUDFLARE_RE.search(server)) and role in ("dispatcher", "voice") and not agent_type:
            return decide_infra(server, tool, name)
        if IMESSAGE_REPLY_RE.match(name):
            return decide_imessage_reply(inp, role)
        if TELEGRAM_RE.match(name):
            return decide_telegram(TELEGRAM_RE.match(name).group(1), inp, role)
        if MAIL_SERVER_RE.search(server):
            return decide_mail(tool, inp, agent_type, role)
        if CAL_SERVER_RE.search(server):
            return decide_calendar(tool, inp, agent_type, role)
        if PAYMENT_RE.search(tool):
            return "deny", "Odeme, satin alma ve kart islemi Jarvis'te yok. Kullaniciya bildir.", name
        if SENDISH_RE.search(tool):
            return "deny", "Taninmayan gonderim araci varsayilan olarak reddedilir.", name
        return "deny", "Bu MCP araci Jarvis'te acik degil: %s" % name, name

    if name in ("Write", "Edit", "NotebookEdit", "MultiEdit"):
        return decide_write(inp, role, env.get("JARVIS_PROJECT_ROOT") or "", cwd)
    if name in ("Read", "Glob", "Grep", "LS"):
        return decide_read(name, inp, role, env.get("JARVIS_PROJECT_ROOT") or "", cwd)

    if name == "Bash":
        cmd = inp.get("command")
        if not isinstance(cmd, str) or not cmd.strip():
            return "deny", "Bos komut.", "Bash"
        if role == "worker":
            root = env.get("JARVIS_PROJECT_ROOT") or ""
            if not root or not os.path.isdir(root):
                return "deny", "Proje koku tanimsiz.", cmd
            profile = core.read_json(core.p("profiles", (env.get("JARVIS_PROJECT") or "_") + ".json"), None)
            if not isinstance(profile, dict):
                profile = core.read_json(core.p("profiles", "default.json"), {}) or {}
            return decide_worker_bash(cmd, cwd, root, profile)
        if role in ("dispatcher", "voice"):
            # Ses de riskli is isteyebilir, ama onay her zaman iMessage'dan gelir (sesle onay verilemez).
            return decide_dispatcher_bash(cmd, role)
        return "deny", "Bu rolde kabuk yok.", cmd

    if name in ("Task", "Agent"):
        if role == "worker":
            return "allow", "", name
        sub = inp.get("subagent_type") or ""
        if agent_type:
            return "deny", "Alt ajan baska alt ajan cagiramaz.", "Agent %s" % sub
        if sub in (MAIL_READER, WORK_READER, BROWSER):
            return "allow", "", "Agent %s" % sub
        return "deny", "Bu rolde yalniz mail-reader, work-mail-reader ve browser alt ajanlari cagrilir.", "Agent %s" % sub

    if name == "ToolSearch" or name == "TodoWrite":
        return "allow", "", name
    if role == "worker" and name in WORKER_TOOLS_PLAIN:
        return "allow", "", name
    return "deny", "Bu arac Jarvis'te acik degil: %s" % name, name


def decide_telegram(tool, inp, role):
    """Telegram eklentisi: yalniz dispatcher, yalniz Telegram etkinken, yalniz kullanicinin kendi sohbeti.
    edit_message kapali: onay istegi de ayni bottan gider, model gonderilmis bir istegin metnini degistirememeli."""
    from . import channel
    if role != "dispatcher":
        return "deny", "Telegram'i yalniz dispatcher kullanir.", tool
    owner = channel.tg_owner()
    if channel.active() != "telegram" or not owner:
        return "deny", "Telegram kanali etkin degil.", tool
    if tool == "download_attachment":
        return "allow", "", "telegram download_attachment"
    if tool not in ("reply", "react"):
        return "deny", "Bu Telegram araci Jarvis'te kapali: %s" % tool, "telegram %s" % tool
    if str(inp.get("chat_id")) != owner:
        return "deny", "Telegram'da yalniz kullaniciya yazilir. chat_id: %s" % owner, "telegram %s -> %s" % (tool, str(inp.get("chat_id"))[:30])
    if tool == "react":
        return "allow", "", "telegram react"
    text = inp.get("text")
    if not isinstance(text, str):
        return "deny", "Metin yok.", "reply"
    if len(text) > REPLY_MAX:
        return "deny", "Cevap cok uzun (en fazla %d karakter). Kisalt." % REPLY_MAX, "reply"
    if re.search(r"\[JARVIS\]|onay\s+iste[gğ]i", text, re.I):
        return "deny", "Sistem bildirimi gibi gorunen metin gonderilemez. Kodu kullaniciya hook iletir.", "reply"
    files = inp.get("files")
    if files:
        if not isinstance(files, list) or not all(isinstance(f, str) and inside(f, core.p("reports")) for f in files):
            return "deny", "Ek olarak yalniz rapor dosyalari gonderilir.", "reply ek"
    try:
        core.append_jsonl(core.p("state", "sent-replies.jsonl"), {"ts": core.now(), "text": text})
    except Exception:  # noqa: BLE001
        pass
    return "allow", "", "telegram reply: %s" % text[:80]


def decide_imessage_reply(inp, role):
    if role != "dispatcher":
        return "deny", "iMessage'i yalniz dispatcher kullanir.", "reply"
    chat = inp.get("chat_id")
    text = inp.get("text")
    from . import channel
    if channel.active() != "imessage":
        return "deny", "iMessage kanali etkin degil.", "reply"
    mine = core.self_chat_ids()
    if not mine:
        return "deny", "Self-chat tanimli degil (kullanici `jarvis self detect` calistirmali). Gonderim kapali.", "reply"
    if not isinstance(chat, str) or chat not in mine:
        if isinstance(chat, str) and chat in [c for c, _ in core.owner_inbound()]:
            return "deny", ("Bu mesaj kullanicinin numarasindan geldi, o da kullanicidir. Cevabi AYNEN su chat_id ile yeniden gonder: %s"
                            % mine[0]), "reply -> numara sohbeti"
        return "deny", "iMessage yalniz kullanicinin self-chat'ine gonderilir.", "reply -> %s" % str(chat)[:60]
    if not isinstance(text, str):
        return "deny", "Metin yok.", "reply"
    # Onay mesajlari self-chat'ten okunur: model oraya onay gibi gorunen hicbir sey yazamamali.
    # Uzun metin plugin tarafindan parcalara bolunur, bir parca tek basina "onay KOD" olabilir: uzunluk sinirli.
    if len(text) > REPLY_MAX:
        return "deny", "Cevap cok uzun (en fazla %d karakter). Kisalt." % REPLY_MAX, "reply"
    if re.search(r"\[JARVIS\]|onay[\s:]*\d|\d{6}", text, re.I) or re.match(r"^\s*(yes|no|y|n)\s", text, re.I):
        return "deny", ("Onay ya da sistem bildirimi gibi gorunen metin (onay + sayi, 6 haneli sayi, [JARVIS]) "
                        "gonderilemez. Kodu kullaniciya hook iletir."), "reply"
    files = inp.get("files")
    if files:
        if not isinstance(files, list) or not all(isinstance(f, str) and inside(f, core.p("reports")) for f in files):
            return "deny", "Ek olarak yalniz rapor dosyalari gonderilir.", "reply ek"
    try:  # dispatcher'in kendi cevabi kayda gecer: bu metin sonradan "kullanici yazdi" sayilamaz
        core.append_jsonl(core.p("state", "sent-replies.jsonl"), {"ts": core.now(), "text": text})
    except Exception:  # noqa: BLE001
        return "deny", "Cevap kaydi yazilamadi.", "reply"
    return "allow", "", "reply self: %s" % text[:120]
