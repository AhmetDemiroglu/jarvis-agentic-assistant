#!/usr/bin/env python3
"""Chatterbox Multilingual V3 (MLX) icin yerel TTS sunucusu.

Calistirma:
    <onbellek>/jarvis-tts/chatterbox/venv/bin/python chatterbox_server.py [--port 7741]

Sozlesme:
    GET  /health -> 200 JSON
    POST /tts    -> audio/wav (mono, 16 bit PCM, 24000 Hz). Govde: {"text": "...", ...parametreler}
Yalniz 127.0.0.1 dinler. Model acilista bir kez yuklenir, sonra stdout'a tek satir `ready` yazilir.
Baska hicbir sey stdout'a yazilmaz, gunluk stderr'e gider.
"""
import os
import sys

# Hugging Face onbellegi harici diskte kalir. Bu atamalar HF iceri aktarilmadan once yapilmali.
CACHE_DIR = os.environ.get("JARVIS_CACHE_DIR") or os.path.join(os.path.expanduser("~"), ".jarvis", "cache")   # listener verir
os.environ.setdefault("HF_HOME", os.path.join(CACHE_DIR, "huggingface"))
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")

# Gercek stdout yalniz `ready` icin saklanir. Kutuphanelerin print ciktilari stderr'e akar.
_READY_OUT = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
sys.stdout = sys.stderr

import argparse
import io
import json
import queue
import re
import signal
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

ENGINE = "chatterbox-multilingual-v3-mlx"
MODEL_REPO = "mlx-community/chatterbox-multilingual-v3"
MODEL_REVISION = "03565773edd72e949572557597af8063bb49a18a"
S3TOK_REPO = "mlx-community/S3TokenizerV2"
ROOT = Path(CACHE_DIR) / "jarvis-tts" / "chatterbox"
VOICES_DIR = ROOT / "voices"
# ResembleAI/chatterbox deposundaki conds.pt dosyasinin (modelin kendi varsayilan sesi) safetensors kopyasi.
DEFAULT_CONDS = ROOT / "default_conds.safetensors"

HOST = "127.0.0.1"
MAX_BODY = 8 * 1024
MAX_CHARS = 900
# T3 bir cagrida en fazla 1000 konusma belirteci uretir (25 belirtec/sn, yaklasik 40 sn ses).
# Uzun metin cumle sinirindan bolunur, parcalar arasina kisa sessizlik konur.
CHUNK_CHARS = 260
GAP_SECONDS = 0.15

LANGUAGES = ["ar", "da", "de", "el", "en", "es", "fi", "fr", "he", "hi", "it", "ja", "ko", "ms",
             "nl", "no", "pl", "pt", "ru", "sv", "sw", "tr", "zh"]

PARAMS = {
    "exaggeration": {"type": "float", "default": 0.5, "min": 0.0, "max": 2.0,
                     "note": "duygu vurgusu, belgelenen aralik 0-1"},
    "cfg_weight": {"type": "float", "default": 0.5, "min": 0.0, "max": 1.0,
                   "note": "dusuk deger daha yavas ve sakin konusma"},
    "temperature": {"type": "float", "default": 0.8, "min": 0.05, "max": 2.0},
    "repetition_penalty": {"type": "float", "default": 1.2, "min": 1.0, "max": 3.0},
    "seed": {"type": "int", "default": None, "min": 0, "max": 2**31 - 1,
             "note": "verilirse ayni metin ayni sesi uretir"},
    "language": {"type": "str", "default": "tr", "choices": LANGUAGES},
    "voice": {"type": "str", "default": None,
              "note": "voices klasorundeki wav dosyasinin adi, yoksa modelin varsayilan sesi"},
}


def _cached(repo, revision, files):
    """Dosyalar Hugging Face onbelleginde hazir mi? (huggingface_hub iceri aktarilmadan bakilir.)"""
    base = Path(os.environ["HF_HOME"]) / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots"
    if not base.is_dir():
        return False
    snaps = [base / revision] if revision else list(base.iterdir())
    return any(all((s / f).is_file() for f in files) for s in snaps)


def log(msg):
    sys.stderr.write(f"[chatterbox] {msg}\n")
    sys.stderr.flush()


class BadRequest(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def split_text(text, limit=CHUNK_CHARS):
    """Metni cumle sinirlarindan, her parca `limit` karakteri asmayacak bicimde boler."""
    text = " ".join(text.split())
    sentences = [s for s in re.split(r"(?<=[.!?…])\s+", text) if s]
    pieces = []
    for s in sentences:
        while len(s) > limit:
            cut = max(s.rfind(", ", 0, limit), s.rfind("; ", 0, limit), s.rfind(": ", 0, limit))
            if cut < limit // 3:
                cut = s.rfind(" ", 0, limit)
            if cut <= 0:
                cut = limit - 1
            pieces.append(s[: cut + 1].strip())
            s = s[cut + 1:].strip()
        if s:
            pieces.append(s)
    chunks, cur = [], ""
    for p in pieces:
        if cur and len(cur) + 1 + len(p) > limit:
            chunks.append(cur)
            cur = p
        else:
            cur = (cur + " " + p).strip()
    if cur:
        chunks.append(cur)
    return chunks


def to_wav(samples, sample_rate):
    pcm = (np.clip(samples, -1.0, 1.0) * 32767.0).astype("<i2")
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sample_rate)
        w.writeframes(pcm.tobytes())
    return buf.getvalue()


class Engine:
    """Model ve uretim. Butun MLX cagrilari ana is parcaciginda yapilir."""

    def __init__(self):
        import mlx.core as mx
        from huggingface_hub import snapshot_download
        from mlx_audio.tts.models.chatterbox.chatterbox import Conditionals
        from mlx_audio.tts.models.chatterbox.t3.cond_enc import T3Cond
        from mlx_audio.tts.utils import load_model

        self.mx = mx
        patterns = ["model.safetensors", "tokenizer.json", "config.json", "conds.safetensors", "Cangjie5_TC.json"]
        path = snapshot_download(MODEL_REPO, revision=MODEL_REVISION, allow_patterns=patterns)
        self.model = load_model(path)
        self.sample_rate = int(self.model.sample_rate)

        data = mx.load(str(DEFAULT_CONDS))
        gen = {k[4:]: v for k, v in data.items() if k.startswith("gen.")}
        gen["prompt_feat_len"] = mx.array([gen["prompt_feat"].shape[1]])
        self.default_conds = Conditionals(
            T3Cond(speaker_emb=data["t3.speaker_emb"],
                   cond_prompt_speech_tokens=data["t3.cond_prompt_speech_tokens"],
                   emotion_adv=data["t3.emotion_adv"]),
            gen,
        )
        self.voice_cache = {}

    def voices(self):
        if not VOICES_DIR.is_dir():
            return []
        return sorted(p.name for p in VOICES_DIR.iterdir() if p.is_file() and p.suffix.lower() == ".wav")

    def conds_for(self, voice, exaggeration):
        if voice is None:
            return self.default_conds
        path = VOICES_DIR / voice
        key = (voice, path.stat().st_mtime_ns)
        if key not in self.voice_cache:
            self.voice_cache.clear()
            self.voice_cache[key] = self.model.prepare_conditionals(str(path), self.sample_rate, exaggeration)
        return self.voice_cache[key]

    def synth(self, text, p):
        if p["seed"] is not None:
            self.mx.random.seed(p["seed"])
        conds = self.conds_for(p["voice"], p["exaggeration"])
        chunks = split_text(text)
        gap = np.zeros(int(GAP_SECONDS * self.sample_rate), dtype=np.float32)
        parts = []
        for chunk in chunks:
            for result in self.model.generate(
                text=chunk, conds=conds, lang_code=p["language"],
                exaggeration=p["exaggeration"], cfg_weight=p["cfg_weight"],
                temperature=p["temperature"], repetition_penalty=p["repetition_penalty"],
                verbose=False,
            ):
                parts.append(np.asarray(result.audio, dtype=np.float32).reshape(-1))
            parts.append(gap)
        audio = np.concatenate(parts[:-1]) if len(parts) > 1 else np.zeros(1, dtype=np.float32)
        return audio, len(chunks)


def parse_request(body, engine):
    try:
        data = json.loads(body.decode("utf-8"))
    except Exception:
        raise BadRequest(400, "govde gecerli UTF-8 JSON degil")
    if not isinstance(data, dict):
        raise BadRequest(400, "govde bir JSON nesnesi olmali")
    unknown = sorted(set(data) - set(PARAMS) - {"text"})
    if unknown:
        raise BadRequest(400, f"bilinmeyen alan: {', '.join(unknown)}")
    text = data.get("text")
    if not isinstance(text, str) or not text.strip():
        raise BadRequest(400, "text bos olamaz")
    text = text.strip()
    if len(text) > MAX_CHARS:
        raise BadRequest(413, f"text en fazla {MAX_CHARS} karakter olabilir")

    p = {}
    for name, spec in PARAMS.items():
        value = data.get(name, spec["default"])
        if value is None:
            p[name] = None
            continue
        if spec["type"] == "float":
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise BadRequest(400, f"{name} sayi olmali")
            value = float(value)
        elif spec["type"] == "int":
            if isinstance(value, bool) or not isinstance(value, int):
                raise BadRequest(400, f"{name} tam sayi olmali")
        elif not isinstance(value, str):
            raise BadRequest(400, f"{name} metin olmali")
        if "min" in spec and not (spec["min"] <= value <= spec["max"]):
            raise BadRequest(400, f"{name} {spec['min']} ile {spec['max']} arasinda olmali")
        if "choices" in spec and value not in spec["choices"]:
            raise BadRequest(400, f"{name} desteklenmiyor: {value}")
        p[name] = value

    voice = p["voice"]
    if voice is not None:
        if voice != os.path.basename(voice) or "/" in voice or "\\" in voice or voice.startswith("."):
            raise BadRequest(400, "voice yalniz dosya adi olabilir")
        if not voice.lower().endswith(".wav"):
            raise BadRequest(400, "voice bir .wav dosyasi olmali")
        if not (VOICES_DIR / voice).is_file():
            raise BadRequest(404, f"voice bulunamadi: {voice}")
    return text, p


class Handler(BaseHTTPRequestHandler):
    server_version = "jarvis-tts/1"
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, body, ctype="application/json", extra=None):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        if status >= 400:
            self.close_connection = True
        self._send(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _local(self):
        if self.client_address[0] != "127.0.0.1":
            self._json(403, {"ok": False, "error": "yalniz 127.0.0.1"})
            return False
        return True

    def do_GET(self):
        if not self._local():
            return
        if self.path.split("?")[0] != "/health":
            return self._json(404, {"ok": False, "error": "bulunamadi"})
        eng = self.server.engine
        self._json(200, {
            "ok": True, "engine": ENGINE, "sample_rate": eng.sample_rate,
            "voices": eng.voices(), "params": PARAMS,
            "model": f"{MODEL_REPO}@{MODEL_REVISION}", "max_chars": MAX_CHARS,
            "busy": self.server.busy.is_set(),
        })

    def do_POST(self):
        if not self._local():
            return
        if self.path.split("?")[0] != "/tts":
            return self._json(404, {"ok": False, "error": "bulunamadi"})
        try:
            length = int(self.headers.get("Content-Length", ""))
        except ValueError:
            return self._json(411, {"ok": False, "error": "Content-Length gerekli"})
        if length > MAX_BODY:
            return self._json(413, {"ok": False, "error": "govde 8 KB sinirini asiyor"})
        if length <= 0:
            return self._json(400, {"ok": False, "error": "govde bos"})
        body = self.rfile.read(length)
        try:
            text, params = parse_request(body, self.server.engine)
        except BadRequest as e:
            return self._json(e.status, {"ok": False, "error": e.message})

        job = {"text": text, "params": params, "done": threading.Event()}
        self.server.jobs.put(job)
        job["done"].wait()
        if "error" in job:
            return self._json(500, {"ok": False, "error": job["error"]})
        self._send(200, job["wav"], "audio/wav", {
            "X-Sample-Rate": str(self.server.engine.sample_rate),
            "X-Audio-Seconds": f"{job['audio_seconds']:.3f}",
            "X-Synth-Seconds": f"{job['synth_seconds']:.3f}",
            "X-Chunks": str(job["chunks"]),
        })


def main():
    ap = argparse.ArgumentParser(description="Chatterbox Multilingual V3 (MLX) TTS sunucusu")
    ap.add_argument("--port", type=int, default=7741)
    ap.add_argument("--cache-limit-mb", type=int, default=1024,
                    help="MLX tampon onbelleginin ust siniri (MB), 0 sinirsiz")
    ap.add_argument("--no-warmup", action="store_true", help="acilista deneme sentezi yapma")
    args = ap.parse_args()

    # Onbellek tamsa acilista aga cikilmaz. Bu atama huggingface_hub iceri aktarilmadan once yapilmali.
    if (_cached(MODEL_REPO, MODEL_REVISION, ["model.safetensors", "tokenizer.json", "config.json"])
            and _cached(S3TOK_REPO, None, ["model.safetensors", "config.json"])):
        os.environ["HF_HUB_OFFLINE"] = "1"
    else:
        log("model onbellekte yok, Hugging Face'ten indirilecek")

    t0 = time.time()
    engine = Engine()
    if args.cache_limit_mb > 0:
        engine.mx.set_cache_limit(args.cache_limit_mb * 1024 * 1024)
    t_load = time.time() - t0
    if not args.no_warmup:
        defaults = {k: v["default"] for k, v in PARAMS.items()}
        engine.synth("Merhaba.", defaults)
    log(f"model yuklendi: {t_load:.1f} sn, isinma: {time.time() - t0 - t_load:.1f} sn")

    httpd = ThreadingHTTPServer((HOST, args.port), Handler)
    httpd.daemon_threads = True
    httpd.engine = engine
    httpd.jobs = queue.Queue()
    httpd.busy = threading.Event()
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    stop = threading.Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())

    _READY_OUT.write("ready\n")
    _READY_OUT.flush()
    log(f"dinleniyor: http://{HOST}:{args.port}")

    # Sentez sirayla, modeli yukleyen ana is parcaciginda yapilir.
    while not stop.is_set():
        try:
            job = httpd.jobs.get(timeout=0.5)
        except queue.Empty:
            continue
        httpd.busy.set()
        t = time.time()
        try:
            audio, chunks = engine.synth(job["text"], job["params"])
            job["wav"] = to_wav(audio, engine.sample_rate)
            job["chunks"] = chunks
            job["audio_seconds"] = len(audio) / engine.sample_rate
            job["synth_seconds"] = time.time() - t
            log(f"tts {len(job['text'])} karakter, {chunks} parca, "
                f"{job['audio_seconds']:.2f} sn ses, {job['synth_seconds']:.2f} sn")
        except Exception as e:  # istek hatasi sunucuyu dusurmez
            job["error"] = f"{type(e).__name__}: {e}"
            log(f"hata: {job['error']}")
        finally:
            httpd.busy.clear()
            job["done"].set()
    httpd.shutdown()


if __name__ == "__main__":
    main()
