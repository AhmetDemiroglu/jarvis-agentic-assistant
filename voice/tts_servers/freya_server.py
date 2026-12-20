#!/usr/bin/env python3
"""FreyaTTS-small (PyTorch, mps) icin yerel TTS sunucusu.

Calistirma:
    <onbellek>/jarvis-tts/freya/venv/bin/python freya_server.py [--port 7742]

Sozlesme:
    GET  /health -> 200 JSON
    POST /tts    -> audio/wav (mono, 16 bit PCM, 48000 Hz). Govde: {"text": "...", ...parametreler}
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
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

# Gercek stdout yalniz `ready` icin saklanir. Kutuphanelerin print ciktilari stderr'e akar.
_READY_OUT = os.fdopen(os.dup(1), "w")
os.dup2(2, 1)
sys.stdout = sys.stderr

import argparse
import io
import json
import queue
import signal
import threading
import time
import types
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

ENGINE = "freya-tts-small"
MODEL_REPO = "freyavoice/freya-tts-small"
MODEL_REVISION = "fd42f4f23a4f477f24138eb487ff0226b9e56913"
VAE_REPO = "openbmb/VoxCPM2"  # yalniz audiovae.pth
# FreyaTTS'in pip paketi yok. Kaynak, 146d36c commit'ine sabitlenmis yerel klondan yuklenir.
FREYA_SRC = os.path.join(CACHE_DIR, "jarvis-tts", "freya", "FreyaTTS")

HOST = "127.0.0.1"
MAX_BODY = 8 * 1024
MAX_CHARS = 900
LEYLA = 9  # freyatts.model.LEYLA_SEED

PARAMS = {
    "steps": {"type": "int", "default": 32, "min": 4, "max": 64,
              "note": "Euler ODE adimi, az adim daha hizli ama daha dusuk kalite"},
    "seed": {"type": "int", "default": LEYLA, "min": 0, "max": 2**31 - 1,
             "note": "gurultu tohumu sesi belirler, 9 ust kaynagin varsayilani (LEYLA_SEED), baska deger baska konusmaci"},
}

# Modelin 92 simgelik karakter sozlugunde olmayan yaygin isaretlerin karsiliklari.
CHAR_MAP = {
    "!": ".", "…": ",", "(": ",", ")": ",", "[": ",", "]": ",", "\"": "", "“": "", "”": "", "«": "", "»": "",
    "‘": "'", "`": "'", "–": "-", "—": "-", "\n": " ", "\t": " ",
    "î": "i", "û": "u", "ô": "o", "é": "e", "Â": "A", "Î": "İ", "Û": "U", "Ğ": "ğ", "q": "k",
}


def _cached(repo, revision, files):
    """Dosyalar Hugging Face onbelleginde hazir mi? (huggingface_hub iceri aktarilmadan bakilir.)"""
    base = Path(os.environ["HF_HOME"]) / "hub" / ("models--" + repo.replace("/", "--")) / "snapshots"
    if not base.is_dir():
        return False
    snaps = [base / revision] if revision else list(base.iterdir())
    return any(all((s / f).is_file() for f in files) for s in snaps)


def log(msg):
    sys.stderr.write(f"[freya] {msg}\n")
    sys.stderr.flush()


class BadRequest(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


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
    """Model ve uretim. Butun sentez cagrilari ana is parcaciginda yapilir."""

    def __init__(self, device):
        import torch
        from huggingface_hub import snapshot_download

        sys.path.insert(0, FREYA_SRC)
        path = snapshot_download(MODEL_REPO, revision=MODEL_REVISION,
                                 allow_patterns=["config.json", "model.safetensors"])
        from freyatts import FreyaTTS

        if device == "mps" and not torch.backends.mps.is_available():
            log("mps yok, cpu kullaniliyor")
            device = "cpu"
        self.device = device
        self.tts = FreyaTTS.from_pretrained(path, device=device)
        self.sample_rate = int(self.tts.sample_rate)
        self.vocab = set(self.tts.char_to_id)

        # Ses, baslangic gurultusunden gelir. Ust kaynak gurultuyu cihazin kendi ureteciyle ceker,
        # mps ureteci ise cpu ile ayni diziyi vermez. Gurultu burada cpu'da cekilip cihaza tasinir,
        # boylece mps ciktisi cpu ciktisiyla ayni olur (olculdu: korelasyon 1,0).
        @torch.no_grad()
        def sample(model, text_ids, T, steps=32, cmask=None, seed=LEYLA):
            B = text_ids.shape[0]
            ctx = model.text_encode(text_ids)
            gen = torch.Generator(device="cpu").manual_seed(int(LEYLA if seed is None else seed))
            x = torch.randn(B, T, model.feat, generator=gen).to(text_ids.device)
            for i in range(steps):
                t = torch.full((B,), i / steps, device=x.device)
                x = x + model(x, t, ctx, None, cmask) / steps
            return x

        self.tts.model.sample = types.MethodType(sample, self.tts.model)

    def voices(self):
        return []  # secilebilir ses yok, konusmaciyi `seed` belirler

    def clean(self, text):
        out = []
        for ch in text:
            ch = CHAR_MAP.get(ch, ch)
            for c in ch:
                # rakamlari ve yabanci sozcukleri ust kaynagin normalize() adimi cevirir
                out.append(c if c in self.vocab else " ")
        return " ".join("".join(out).split())

    def synth(self, text, p):
        text = self.clean(text)
        if not text:
            raise ValueError("metinde seslendirilebilir karakter yok")
        wav, _, chunks = self.tts._synth(text, steps=p["steps"], seed=p["seed"])
        return np.asarray(wav, dtype=np.float32).reshape(-1), len(chunks)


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
            "model": f"{MODEL_REPO}@{MODEL_REVISION}", "device": eng.device, "max_chars": MAX_CHARS,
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
    ap = argparse.ArgumentParser(description="FreyaTTS-small TTS sunucusu")
    ap.add_argument("--port", type=int, default=7742)
    ap.add_argument("--device", default="mps", choices=["mps", "cpu"])
    ap.add_argument("--no-warmup", action="store_true", help="acilista deneme sentezi yapma")
    args = ap.parse_args()

    # Onbellek tamsa acilista aga cikilmaz. Bu atama huggingface_hub iceri aktarilmadan once yapilmali.
    if (_cached(MODEL_REPO, MODEL_REVISION, ["model.safetensors", "config.json"])
            and _cached(VAE_REPO, None, ["audiovae.pth"])):
        os.environ["HF_HUB_OFFLINE"] = "1"
    else:
        log("model onbellekte yok, Hugging Face'ten indirilecek")

    t0 = time.time()
    engine = Engine(args.device)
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

    # Sentez sirayla, ana is parcaciginda yapilir.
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
