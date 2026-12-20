"""Konusmaci ayrimi: tek mikrofondan gelen kayitta kimin ne zaman konustugunu bulur (yuz yuze toplanti icin).
Yerel calisir (sherpa-onnx: pyannote bolutleme + konusmaci izi + kumeleme), disari veri gitmez, model cagrisi yoktur.
Kullanim: diarize.py <16 kHz tek kanal 16 bit ham ses>
Cikti: JSON {"segments": [[baslangic, bitis, konusmaci], ...], "speakers": {"0": {"dur": saniye, "emb": [ses izi]}, ...}}
Ses izi, o konusmacinin en uzun bolumlerinden (en fazla 40 sn) cikarilir: kullaniciyi sonraki toplantilarda tanimak icindir.
"""
import json
import os
import sys

import numpy as np
import sherpa_onnx


def model_dir():
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
    from jarvis import core
    return core.cache_dir("jarvis-models")


def build(threshold=0.5, threads=4):
    d = model_dir()
    seg = os.path.join(d, "sherpa-onnx-pyannote-segmentation-3-0", "model.onnx")
    emb = os.path.join(d, "speaker-campplus.onnx")
    if not (os.path.exists(seg) and os.path.exists(emb)):
        raise SystemExit("model yok: scripts/setup-voice.sh")
    cfg = sherpa_onnx.OfflineSpeakerDiarizationConfig(
        segmentation=sherpa_onnx.OfflineSpeakerSegmentationModelConfig(
            pyannote=sherpa_onnx.OfflineSpeakerSegmentationPyannoteModelConfig(model=seg), num_threads=threads),
        embedding=sherpa_onnx.SpeakerEmbeddingExtractorConfig(model=emb, num_threads=threads),
        clustering=sherpa_onnx.FastClusteringConfig(num_clusters=-1, threshold=threshold),
        min_duration_on=0.3, min_duration_off=0.5)
    if not cfg.validate():
        raise SystemExit("ayar gecersiz")
    return sherpa_onnx.OfflineSpeakerDiarization(cfg)


def embed(audio, spans, threads=4):
    ex = sherpa_onnx.SpeakerEmbeddingExtractor(sherpa_onnx.SpeakerEmbeddingExtractorConfig(
        model=os.path.join(model_dir(), "speaker-campplus.onnx"), num_threads=threads))
    st, used = ex.create_stream(), 0.0
    for a, b in sorted(spans, key=lambda s: s[0] - s[1]):       # en uzun bolumler once
        if used >= 40.0:
            break
        st.accept_waveform(16000, audio[int(a * 16000):int(b * 16000)])
        used += b - a
    st.input_finished()
    return [round(float(x), 5) for x in ex.compute(st)] if used >= 1.5 and ex.is_ready(st) else []


def run(path, threshold=0.5):
    audio = np.fromfile(path, dtype=np.int16).astype(np.float32) / 32768.0
    res = build(threshold).process(audio).sort_by_start_time()
    segs = [[round(r.start, 2), round(r.end, 2), int(r.speaker)] for r in res]
    speakers = {}
    for spk in sorted({s[2] for s in segs}):
        spans = [(s[0], s[1]) for s in segs if s[2] == spk]
        speakers[str(spk)] = {"dur": round(sum(b - a for a, b in spans), 1), "emb": embed(audio, spans)}
    return {"segments": segs, "speakers": speakers}


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1])))
