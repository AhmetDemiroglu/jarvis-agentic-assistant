# Yerel Türkçe TTS sunucuları

İki motor, aynı HTTP sözleşmesi. Sunucular yalnız `127.0.0.1` dinler ve ses çalmaz.

| Motor | Port | Çıkış | Başlatma |
|---|---|---|---|
| Chatterbox Multilingual V3 (MLX) | 7741 | 24 kHz mono 16 bit | `<onbellek>/jarvis-tts/chatterbox/venv/bin/python <repo>/voice/tts_servers/chatterbox_server.py` |
| FreyaTTS-small (PyTorch, mps) | 7742 | 48 kHz mono 16 bit | `<onbellek>/jarvis-tts/freya/venv/bin/python <repo>/voice/tts_servers/freya_server.py` |

Ortak seçenekler: `--port N`, `--no-warmup`. Chatterbox'ta `--cache-limit-mb` (varsayılan 1024), Freya'da `--device mps|cpu` vardır.
Model yüklenip deneme sentezi bitince stdout'a tek satır `ready` yazılır. Günlük stderr'e gider. SIGTERM ile kapanır.

## Sözleşme

- `GET /health`: `{"ok", "engine", "sample_rate", "voices", "params", "model", "max_chars", "busy"}`. `params` her alanın varsayılanını ve aralığını verir.
- `POST /tts`: gövde `{"text": "...", ...parametreler}`, yanıt `audio/wav`. Yanıt başlıkları: `X-Audio-Seconds`, `X-Synth-Seconds`, `X-Chunks`.
- Sınırlar: gövde en fazla 8 KB, `text` 1-900 karakter, bilinmeyen alan 400 döner. Hata yanıtı `{"ok": false, "error": "..."}` biçimindedir.
- İstekler sırayla işlenir. `/health` sentez sürerken de yanıt verir.

Chatterbox parametreleri: `exaggeration` (0.5), `cfg_weight` (0.5), `temperature` (0.8), `repetition_penalty` (1.2), `seed`, `language` (`tr`), `voice`.
Freya parametreleri: `steps` (32), `seed` (9).

```bash
curl -s -X POST http://127.0.0.1:7742/tts --data-binary '{"text":"Merhaba."}' -o /tmp/deneme.wav
```

## Chatterbox referans sesi

`voice`, `<onbellek>/jarvis-tts/chatterbox/voices/` içindeki bir `.wav` dosyasının adıdır. Klasör bilerek boştur.
`voice` verilmezse modelin kendi varsayılan sesi kullanılır. MLX deposu bu sesi taşımadığı için `ResembleAI/chatterbox` deposundaki
`conds.pt`, `default_conds.safetensors` dosyasına çevrildi.

## Bilinen sınırlar

- Chatterbox bir çağrıda yaklaşık 40 sn ses üretebilir. Sunucu uzun metni cümle sınırından 260 karakterlik parçalara böler.
- Chatterbox MLX çıkışında PerTh filigranı yoktur (resmi PyTorch paketi ekler).
- Freya ses klonlamaz, `voices` boştur. Konuşmacıyı `seed` belirler. Gürültü CPU'da çekilir, böylece mps çıkışı CPU çıkışıyla aynıdır.
- Üst kaynak varsayılan olarak CUDA'da çalışır ve CUDA üreteci farklı bir gürültü dizisi verir. `seed=9` sesinin üst kaynağın Leyla sesiyle aynı olduğu dinlenerek doğrulanmalıdır.
- Freya'nın 92 simgelik sözlüğünde olmayan karakterler (ör. `!`, tırnak, parantez) sunucuda eşlenir ya da atılır.
- FreyaTTS'in pip paketi yoktur. Kaynak `<onbellek>/jarvis-tts/freya/FreyaTTS` klonundan (commit `146d36c`) yüklenir.
- `voxcpm` 2.0.3, torch 2.16 ile açılmıyor (`torch.jit.script` yok). Freya ortamında torch 2.9.1 sabitlendi.

## Akış (streaming)

İki motor da metni parça parça sentezler: Chatterbox cümle, Freya yan cümle (en fazla 11 sözcük) düzeyinde. Parçalar hazır oldukça
gönderilebilir, ancak bu sürümde yanıt tek wav dosyasıdır. İlk sesi erken almak için çağıran taraf metni cümle cümle gönderebilir.

## Sürümler ve lisanslar

- Paket listeleri: `<onbellek>/jarvis-tts/<motor>/requirements.lock.txt`
- Modeller: `mlx-community/chatterbox-multilingual-v3@03565773`, `mlx-community/S3TokenizerV2@e0c9886f` (model kartında lisans belirtilmemiş),
  `freyavoice/freya-tts-small@fd42f4f2`, `openbmb/VoxCPM2@7936080b` (yalnız `audiovae.pth`). Hepsi `HF_HOME=<onbellek>/huggingface` altında.
- Chatterbox (MIT): `<onbellek>/jarvis-tts/chatterbox/LICENSE-chatterbox.txt`
- FreyaTTS (Apache-2.0): `<onbellek>/jarvis-tts/freya/FreyaTTS/LICENSE`
