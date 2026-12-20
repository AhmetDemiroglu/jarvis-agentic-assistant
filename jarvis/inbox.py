"""Kullanicinin self-chat'e yazdigi mesajlari LLM'siz okur. Onay kodunu model degil bu kod dogrular.

Kaynak: JARVIS_INBOX_FILE (test ve simulasyon, jsonl: {"ts": epoch, "text": "..."}) ya da
~/Library/Messages/chat.db (salt okunur, Tam Disk Erisimi ister).
"""
import os
import sqlite3

from . import core

APPLE_EPOCH = 978307200
CHAT_DB = os.path.join(os.path.expanduser("~"), "Library", "Messages", "chat.db")


def parse_attributed_body(blob):
    """Yeni macOS metni attributedBody (typedstream) icinde tutar. Resmi iMessage plugin'indeki cozumun karsiligi."""
    if not blob:
        return None
    buf = bytes(blob)
    i = buf.find(b"NSString")
    if i < 0:
        return None
    i += len(b"NSString")
    while i < len(buf) and buf[i] != 0x2B:
        i += 1
    if i >= len(buf) - 1:
        return None
    i += 1
    b = buf[i]
    i += 1
    if b == 0x81:
        length = buf[i]
        i += 1
    elif b == 0x82:
        length = int.from_bytes(buf[i:i + 2], "little")
        i += 2
    elif b == 0x83:
        length = int.from_bytes(buf[i:i + 3], "little")
        i += 3
    else:
        length = b
    if i + length > len(buf):
        return None
    try:
        return buf[i:i + length].decode("utf-8")
    except UnicodeDecodeError:
        return None


def _open_db():
    return sqlite3.connect("file:%s?mode=ro" % CHAT_DB, uri=True, timeout=2)


def chat_db_readable():
    try:
        con = _open_db()
        con.execute("SELECT ROWID FROM message LIMIT 1").fetchone()
        con.close()
        return True, ""
    except Exception as e:  # noqa: BLE001
        return False, str(e)


def detect_self():
    """Kendi adreslerini ve self-chat GUID'lerini bulur (yalniz insan calistirir: jarvis self detect)."""
    con = _open_db()
    handles = set()
    for (addr,) in con.execute(
        "SELECT DISTINCT account FROM message WHERE is_from_me = 1 AND account IS NOT NULL AND account != '' LIMIT 50"
    ):
        a = addr[2:] if len(addr) > 2 and addr[1] == ":" else addr
        handles.add(a.lower())
    chat_ids = set()
    for h in handles:
        for (guid,) in con.execute(
            "SELECT c.guid FROM chat c WHERE c.style = 45 AND lower(c.chat_identifier) = ?", (h,)
        ):
            chat_ids.add(guid)
    con.close()
    return sorted(handles), sorted(chat_ids)


def messages_since(since_ts):
    """Self-chat'e since_ts'ten sonra dusen mesajlarin (ts, metin) listesi. Okunamazsa bos liste (fail-closed)."""
    path = os.environ.get("JARVIS_INBOX_FILE")
    if path:
        return [(float(r.get("ts", 0)), str(r.get("text", ""))) for r in core.read_jsonl(path)
                if float(r.get("ts", 0)) >= since_ts]
    from . import channel
    if channel.active() == "telegram":   # tek etkin kanal: iMessage'a yazilan kod Telegram etkinken gecmez
        return channel.tg_messages_since(since_ts)
    chats = core.self_chat_ids()
    if not chats:
        return []
    out = []
    try:
        con = _open_db()
        marks = ",".join("?" for _ in chats)
        apple_ns = int((since_ts - APPLE_EPOCH) * 1e9)
        rows = con.execute(
            "SELECT m.text, m.attributedBody, m.date FROM message m "
            "JOIN chat_message_join cmj ON cmj.message_id = m.ROWID "
            "JOIN chat c ON c.ROWID = cmj.chat_id "
            "WHERE c.guid IN (%s) AND m.date >= ? ORDER BY m.date DESC LIMIT 300" % marks,
            list(chats) + [apple_ns],
        ).fetchall()
        # Numara sohbeti: yalniz iMessage (Apple gondereni dogrular; SMS ve RCS'te gonderen sahte yazilabilir),
        # yalniz gelen satir ve yalniz kullanicinin numarasi.
        for chat, handle in core.owner_inbound():
            rows += con.execute(INBOUND_SQL, (chat, handle, apple_ns)).fetchall()
        con.close()
    except Exception:  # noqa: BLE001
        return []
    for text, body, date in rows:
        t = text if text is not None else parse_attributed_body(body)
        if t:
            out.append((date / 1e9 + APPLE_EPOCH, t))
    return out


INBOUND_SQL = (
    "SELECT m.text, m.attributedBody, m.date FROM message m "
    "JOIN chat_message_join cmj ON cmj.message_id = m.ROWID "
    "JOIN chat c ON c.ROWID = cmj.chat_id "
    "JOIN handle h ON h.ROWID = m.handle_id "
    "WHERE c.guid = ? AND c.style = 45 AND h.id = ? AND m.is_from_me = 0 AND m.service = 'iMessage' "
    "AND m.date >= ? ORDER BY m.date DESC LIMIT 300"
)


def find_owner_chat(number):
    """Numaranin chat.db'deki TAM handle yazimi ve birebir sohbet GUID'i. Yalniz iMessage ile gelmis satir varsa doner."""
    digits = "".join(ch for ch in number if ch.isdigit())[-10:]
    if len(digits) < 10:
        return []
    con = _open_db()
    rows = con.execute(
        "SELECT DISTINCT c.guid, h.id FROM message m JOIN handle h ON h.ROWID = m.handle_id "
        "JOIN chat_message_join cmj ON cmj.message_id = m.ROWID JOIN chat c ON c.ROWID = cmj.chat_id "
        "WHERE c.style = 45 AND m.is_from_me = 0 AND m.service = 'iMessage' AND h.id LIKE ?", ("%" + digits,)
    ).fetchall()
    con.close()
    return [{"chat": g, "handle": h} for g, h in rows]
