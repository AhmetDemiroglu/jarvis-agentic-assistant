#!/bin/sh
# Ses ve kamera icin tek seferlik kurulum: Python ortami, konusma tanima modeli, yuz modelleri, cift yonlu ses yardimcisi.
# Kullanim: scripts/setup-voice.sh            (repo kokunden)
# Onbellek klasoru: JARVIS_CACHE_DIR, yoksa ~/.jarvis/cache. Ayni klasoru ~/.jarvis/config.json icinde "cache_dir" olarak da yaz.
set -e
cd "$(dirname "$0")/.."
CACHE="${JARVIS_CACHE_DIR:-$HOME/.jarvis/cache}"
PY="${PYTHON:-python3.11}"
command -v "$PY" >/dev/null || { echo "Python 3.11 gerekli: brew install python@3.11"; exit 1; }
command -v whisper-server >/dev/null || { echo "whisper.cpp gerekli: brew install whisper-cpp"; exit 1; }

[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -r voice/requirements.txt
# Uyandirma sozu modeli (hey_jarvis) paketle gelmez, bir kez indirilir.
.venv/bin/python -c "import openwakeword.utils as u; u.download_models(['hey_jarvis'])"

mkdir -p "$CACHE/whisper" "$CACHE/jarvis-models"
get() { [ -s "$2" ] || { echo "indiriliyor: $(basename "$2")"; curl -L --fail --progress-bar -o "$2.part" "$1" && mv "$2.part" "$2"; }; }
get https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-large-v3-turbo.bin "$CACHE/whisper/ggml-large-v3-turbo.bin"
get https://github.com/opencv/opencv_zoo/raw/main/models/face_detection_yunet/face_detection_yunet_2023mar.onnx "$CACHE/jarvis-models/yunet.onnx"
get https://github.com/opencv/opencv_zoo/raw/main/models/face_recognition_sface/face_recognition_sface_2021dec.onnx "$CACHE/jarvis-models/sface.onnx"

# Yuz yuze toplantida konusmaci ayrimi (yerel, ~35 MB): bolutleme modeli ve konusmaci izi modeli.
REL=https://github.com/k2-fsa/sherpa-onnx/releases/download
SEG="$CACHE/jarvis-models/sherpa-onnx-pyannote-segmentation-3-0"
if [ ! -s "$SEG/model.onnx" ]; then
  get "$REL/speaker-segmentation-models/sherpa-onnx-pyannote-segmentation-3-0.tar.bz2" "$CACHE/jarvis-models/seg.tar.bz2"
  tar xjf "$CACHE/jarvis-models/seg.tar.bz2" -C "$CACHE/jarvis-models" && rm -f "$CACHE/jarvis-models/seg.tar.bz2"
fi
get "$REL/speaker-recongition-models/3dspeaker_speech_campplus_sv_zh_en_16k-common_advanced.onnx" "$CACHE/jarvis-models/speaker-campplus.onnx"

JARVIS_CACHE_DIR="$CACHE" sh voice/build-duplex.sh
JARVIS_CACHE_DIR="$CACHE" sh voice/build-meeting.sh
echo "Ses kurulumu hazir. Acmak icin: Ayarlar, SES sekmesi ya da KURULUM.md 6. adim."
