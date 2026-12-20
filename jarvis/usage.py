"""Kota: her LLM cagrisi usage.jsonl'e yazilir. Ozet LLM'siz hesaplanir."""
import json

from . import core


def by_model(model_usage):
    """Sonuc kaydindaki model dokumu (ana model ve alt ajanlar). Alt ajanin harcamasi ana satirin token sayilarinda
    gorunmez, yalniz toplam ucrete girer: dokum olmadan "kucuk modelle pahali is" nereden geliyor anlasilmiyordu."""
    out = {}
    for name, u in (model_usage.items() if isinstance(model_usage, dict) else []):
        if not isinstance(u, dict):
            continue
        out[str(name)[:40]] = {"in": int(u.get("inputTokens") or 0), "out": int(u.get("outputTokens") or 0),
                               "read": int(u.get("cacheReadInputTokens") or 0), "write": int(u.get("cacheCreationInputTokens") or 0),
                               "cost": round(float(u.get("costUSD") or 0), 4)}
    return out


def log(kind, session, model, usage, cost=None, duration=None, models=None):
    usage = usage if isinstance(usage, dict) else {}
    row = {
        "ts": core.iso(), "day": core.today(), "kind": kind, "session": session, "model": model,
        "input": int(usage.get("input_tokens") or 0), "output": int(usage.get("output_tokens") or 0),
        "cache_read": int(usage.get("cache_read_input_tokens") or 0),
        "cache_create": int(usage.get("cache_creation_input_tokens") or 0),
        "cost_usd": cost, "duration": round(duration, 1) if duration else None,
    }
    if by_model(models):
        row["models"] = by_model(models)
    core.append_jsonl(core.p("logs", "usage.jsonl"), row)


def summary(day=None):
    day = day or core.today()
    rows = [r for r in core.read_jsonl(core.p("logs", "usage.jsonl")) if r.get("day") == day]
    kinds = {}
    for r in rows:
        k = kinds.setdefault(r.get("kind", "?"), {"calls": 0, "input": 0, "output": 0, "cache_read": 0,
                                                  "cache_create": 0, "cost_usd": 0.0})
        k["calls"] += 1
        for f in ("input", "output", "cache_read", "cache_create"):
            k[f] += int(r.get(f) or 0)
        k["cost_usd"] += float(r.get("cost_usd") or 0)
    cfg = core.config()
    from . import sessions
    used, cap, run, par = sessions.limits_state()
    tot = {f: sum(int(k[f]) for k in kinds.values()) for f in ("input", "output", "cache_read", "cache_create")}
    return {"day": day, "kinds": kinds, "calls": len(rows),
            # Claude abonelikle calisir: asagidaki dolar, ayni kullanimin liste fiyati karsiligidir, cepten cikmaz.
            "claude": {"calls": len(rows), "tokens": tot, "list_usd": round(sum(float(k["cost_usd"]) for k in kinds.values()), 2)},
            "tts": tts_summary(day), "chirp": chirp_month(day),
            "worker_sessions": {"used": used, "limit": cap, "running": run, "parallel_limit": par},
            "scheduled": {"used": scheduled_used(day), "limit": int(cfg.get("scheduled_llm_jobs_per_day", 1))}}


# ----------------------------------------------------------------- ses uretimi: Claude aboneliginden AYRI kalem

def log_tts(provider, model, chars, seconds):
    """Her seslendirme kaydedilir. Gemini API anahtariyla (gercek ucret ya da ucretsiz kota), ElevenLabs krediyle calisir:
    ikisi de Claude aboneliginden bagimsizdir, bu yuzden ayri sayilir."""
    try:
        core.append_jsonl(core.p("logs", "tts.jsonl"), {"ts": core.iso(), "day": core.today(), "provider": provider,
                                                        "model": model, "chars": int(chars), "seconds": round(float(seconds), 1)})
    except Exception:  # noqa: BLE001
        pass


def tts_summary(day=None):
    day = day or core.today()
    out = {}
    for r in core.read_jsonl(core.p("logs", "tts.jsonl")):
        if r.get("day") != day:
            continue
        k = out.setdefault(r.get("provider", "?"), {"calls": 0, "chars": 0, "seconds": 0.0, "models": {}})
        k["calls"] += 1
        k["chars"] += int(r.get("chars") or 0)
        k["seconds"] += float(r.get("seconds") or 0)
        m = k["models"].setdefault(str(r.get("model")), {"chars": 0, "seconds": 0.0})
        m["chars"] += int(r.get("chars") or 0)
        m["seconds"] += float(r.get("seconds") or 0)
    prices = core.config().get("tts_prices") or {}
    g = out.get("gemini")
    if g:
        est, known = 0.0, True
        for name, m in g["models"].items():
            pr = prices.get(name)
            if not pr:
                known = False
                continue
            if day >= "2027-01-01" and pr.get("y2027"):
                pr = dict(pr, **pr["y2027"])
            # metin: ~4 karakter bir token sayilir (kaba), ses: saniye basina token sayisi fiyat kaydinda yazar
            est += m["chars"] / 4.0 / 1e6 * float(pr["text_per_m"]) + m["seconds"] * float(pr["audio_tokens_per_s"]) / 1e6 * float(pr["audio_per_m"])
        g["est_usd"] = round(est, 4) if known else None
    for k in out.values():
        k["seconds"] = round(k["seconds"], 1)
    return out


def chirp_month(day=None):
    """Chirp'in bu ayki kullanimi ve kalan ucretsiz karakteri. Google kalan kotayi API anahtariyla bildirmez, bu yuzden
    Jarvis'in kendi kaydindan hesaplanir (anahtarin projesini yalniz Jarvis kullanir). Karakter: harf, rakam, bosluk, noktalama."""
    month = (day or core.today())[:7]
    used = sum(int(r.get("chars") or 0) for r in core.read_jsonl(core.p("logs", "tts.jsonl"))
               if r.get("provider") == "chirp" and str(r.get("day", "")).startswith(month))
    free = int(core.config().get("chirp_free_chars", 1000000))
    return {"used": used, "free": free, "left": max(0, free - used)}


def _secret(name):
    import os
    if os.environ.get(name):
        return os.environ[name]
    for path in core.key_files():
        try:
            for line in open(path, encoding="utf-8", errors="ignore"):
                if line.startswith(name + "=") and len(line.strip()) > len(name) + 5:
                    return line.split("=", 1)[1].strip().strip("\"'")
        except OSError:
            continue
    return ""


def eleven_balance(max_age=900):
    """ElevenLabs hesabindaki kredi (karakter) durumu. 15 dakikada bir sorulur. Anahtar yoksa ya da hata olursa None."""
    import urllib.request
    path = core.p("state", "eleven-balance.json")
    old = core.read_json(path, {}) or {}
    if core.now() - float(old.get("ts", 0)) < max_age:
        return old.get("data")
    data, key = None, _secret("ELEVENLABS_API_KEY")
    if key:
        try:
            req = urllib.request.Request("https://api.elevenlabs.io/v1/user/subscription", headers={"xi-api-key": key})
            d = json.load(urllib.request.urlopen(req, timeout=8))
            data = {"used": int(d.get("character_count") or 0), "limit": int(d.get("character_limit") or 0),
                    "tier": str(d.get("tier") or ""), "reset": d.get("next_character_count_reset_unix")}
        except Exception:  # noqa: BLE001
            data = old.get("data")
    core.write_json(path, {"ts": core.now(), "data": data})
    return data


def scheduled_used(day=None):
    data = core.read_json(core.p("state", "scheduled.json"), {}) or {}
    return int(data.get(day or core.today(), 0))


def scheduled_take():
    """Zamanlanmis LLM isi icin gunluk hak al. Hak yoksa False."""
    day = core.today()
    data = core.read_json(core.p("state", "scheduled.json"), {}) or {}
    if int(data.get(day, 0)) >= int(core.config().get("scheduled_llm_jobs_per_day", 1)):
        return False
    core.write_json(core.p("state", "scheduled.json"), {day: int(data.get(day, 0)) + 1})
    return True


def text(day=None):
    s = summary(day)
    c = s["claude"]
    lines = ["Kota %s" % s["day"],
             "CLAUDE (aylik plan): %d cagri, cikti %d, onbellek yazma %d, okuma %d token. "
             "Liste fiyati karsiligi %.2f USD." % (c["calls"], c["tokens"]["output"], c["tokens"]["cache_create"],
                                                                      c["tokens"]["cache_read"], c["list_usd"])]
    for k, v in sorted(s["kinds"].items()):
        lines.append("- %s: %d cagri, cikti %d, onbellek yazma %d, okuma %d" % (k, v["calls"], v["output"], v["cache_create"], v["cache_read"]))
    g, e = s["tts"].get("gemini"), s["tts"].get("elevenlabs")
    if g:
        cost = "tahmini %.3f USD" % g["est_usd"] if g.get("est_usd") is not None else "fiyat kaydi yok, tutar hesaplanamadi"
        lines.append("GEMINI SES (API anahtari): %d seslendirme, %d karakter, %.0f sn ses, %s." % (g["calls"], g["chars"], g["seconds"], cost))
    if e:
        lines.append("ELEVENLABS (kredi): %d seslendirme, %d karakter." % (e["calls"], e["chars"]))
    for name in ("chirp", "chatterbox", "freya"):
        x = s["tts"].get(name)
        if x:
            extra = "bu ay kalan ucretsiz %d / %d karakter" % (s["chirp"]["left"], s["chirp"]["free"]) if name == "chirp" else "bu Mac'te, ucretsiz"
            lines.append("%s: %d seslendirme, %d karakter, %s." % (name.upper(), x["calls"], x["chars"], extra))
    if not s["tts"]:
        lines.append("SES: bugun ucretli seslendirme kaydi yok.")
    w = s["worker_sessions"]
    lines.append("Alt oturum: %d/%d bugun, %d calisiyor. Zamanlanmis is: %d/%d."
                 % (w["used"], w["limit"], w["running"], s["scheduled"]["used"], s["scheduled"]["limit"]))
    return "\n".join(lines)


def log_transcript(session_id, transcript_path, kind="dispatcher"):
    """Stop hook: transcript'te son kayittan sonraki assistant mesajlarinin kullanimini toplar."""
    offsets = core.read_json(core.p("state", "usage_offsets.json"), {}) or {}
    start = int(offsets.get(session_id, 0))
    seen, total, model, n = {}, {}, "", 0
    try:
        with open(transcript_path, "r", encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:
        return
    for line in lines[start:]:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        msg = row.get("message") if isinstance(row, dict) else None
        if row.get("type") == "assistant" and isinstance(msg, dict) and isinstance(msg.get("usage"), dict):
            seen[msg.get("id") or len(seen)] = msg["usage"]
            model = msg.get("model") or model
    for u in seen.values():
        n += 1
        for k in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
            total[k] = total.get(k, 0) + int(u.get(k) or 0)
    offsets = {session_id: len(lines)}
    core.write_json(core.p("state", "usage_offsets.json"), offsets)
    if n:
        log(kind, session_id, model, total)
