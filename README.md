<h1 align="center">Jarvis: Agentic Assistant</h1>

<p align="center">
  Mac'inde yaşayan, sesle ve mesajla konuştuğun kişisel asistan.<br>
  Beyni Claude Code. Kuralları model değil, kod uygular.
</p>

<p align="center">
  <img src="docs/screenshots/hero.jpg" alt="Jarvis konuşurken: canlı enerji küresi ve altyazı" width="100%">
</p>

<p align="center">
  <img alt="macOS" src="https://img.shields.io/badge/macOS-Apple%20Silicon-111111">
  <img alt="Claude Code" src="https://img.shields.io/badge/beyin-Claude%20Code-d97757">
  <img alt="Python" src="https://img.shields.io/badge/python-3.9%20stdlib-3776ab">
  <img alt="Testler" src="https://img.shields.io/badge/guvenlik%20testi-324-2ea44f">
  <img alt="Lisans" src="https://img.shields.io/badge/lisans-MIT-blue">
</p>

> **English:** Jarvis is a personal agentic assistant for macOS built on Claude Code. You talk to it by voice ("Hey Jarvis") or by texting yourself on iMessage or Telegram. It reads mail and calendar, drafts replies, drives real Claude Code sessions in your projects, and reports back to your phone. Every tool call passes a default-deny guard hook, and risky actions need a one-time code you type on your phone. The interface and prompts are in Turkish.

## Ne yapar

| Ne dersin | Ne olur |
|---|---|
| "Hey Jarvis, bugün ne var?" | Takvimi ve cevap bekleyen mailleri sesli özetler |
| `maillerime bak` (telefondan) | Okunmamışları önem sırasıyla özetler |
| "Mavi Panel projesinde tarih filtresi ekle" | Gerçek bir Claude Code oturumu açar. Promptu Jarvis yazar, oturum durunca telefonuna haber verir |
| "tam yetkiyle devam ettir" | Bekleyen oturumu hiçbir şey sormayan modda sürdürür |
| "iş hesabından şu maile cevap yaz" | Taslağı yazar, tam metni ve onay kodunu telefonuna yollar. Kodu yazınca gönderir |
| "24 Aralık 10'da hatırlat", "her sabah 9'da ..." | LLM kullanmadan zamanlar |
| "bunu unutma: toplantıları öğleden sonraya koy" | Kalıcı hafızaya yazar |
| "hava nasıl", "Mac durumu", "sesi kıs" | Oturum açmadan, anında cevaplar |
| "dışarı çıkıyorum" | Saatlik mail ve oturum özetini telefona yollar |
| uzun süre yoksun | Dışarıdayım modu kapalıyken de bir kez haber verir, iş kutularına bakar (kamerasız, modelsiz) |
| "sessiz moda geç" | Konuşmaz ve dinlemez: adını söylesen de uyanmaz. Altta yazışma alanı açılır, yalnız yazıyla ve mesajla çalışır. Telefona yalnız acil mesaj sesli gelir. Üstteki zil tuşu, yazışma alanı ya da mesajla kapanır |
| penceredeki kırmızı tuş | Jarvis'i kapatır: dinlemez, konuşmaz, kameraya bakmaz, mesajlara cevap vermez, bildirim göndermez. Pencere açık kalır, aynı ekrandaki tuş ya da `jarvis start` geri açar. Bekleyen bildirimler ve zamanı geçen hatırlatmalar açılınca gelir. Toplantı kaydı ya da dökümü sürerken kapanmaz |
| "toplantı moduna geç" ... "toplantı bitti" | Görüşmenin iki tarafını sessizce yazıya döker (kulaklık takılıyken de). Kapanınca dökümü ve özeti telefona yollar |
| odaya girersin | Kamera seni tanır ve karşılar. Tanımadığı kişiye özel işler kapalıdır |

## Nasıl çalışır

```mermaid
flowchart LR
    T["Telefon<br>iMessage ya da Telegram"] --> D
    S["Ses<br>Hey Jarvis"] --> V["Sesli beyin"]
    D["Dispatcher<br>Claude Code oturumu"] --> G{"Guard hook<br>varsayılan ret"}
    V --> G
    G -->|izinli| A["Mail, takvim, tarayıcı<br>yalnız okuma"]
    G -->|izinli| C["Claude Code oturumları<br>projelerinde gerçek iş"]
    G -->|riskli| O["Onay kodu<br>telefonuna gider"]
    O -->|kodu yazarsın| G
    C --> H["HUD ve bildirim"]
```

- **Dispatcher:** `tmux` içinde sürekli açık duran bir Claude Code oturumu. Mesajını alır, işi yönlendirir. Ağır iş ayrı oturumda döner.
- **Sesli beyin:** uyandırma sözü, Türkçe konuşma tanıma (whisper.cpp), çift yönlü ses (Jarvis konuşurken sözünü kesebilirsin) ve altı ses motoru: Gemini, ElevenLabs, Google Chirp, yerel Chatterbox, yerel Freya, macOS `say`.
- **Guard hook:** her araç çağrısından önce çalışan Python kodu. Tanımadığı çağrıyı reddeder.
- **HUD:** canlı gövde ve altyazı. Paneller ayar çekmecesinde durur.
- **launchd:** oturum açılışında başlatır, gözetmen çökeni 15 saniyede yeniden açar.

Çekirdek yalnız Python 3.9 standart kütüphanesini kullanır. Ek paket yalnız ses ve kamera için gerekir.

## Ekran görüntüleri

| Durum ve kota | Ses ayarları | Claude Code aracısı |
|---|---|---|
| ![Durum sekmesi](docs/screenshots/durum.jpg) | ![Ses sekmesi](docs/screenshots/ses.jpg) | ![Claude Code sekmesi](docs/screenshots/claude-code.jpg) |

## Güvenlik modeli

Tek komut kaynağı senin etkin mesaj kanalın ve sesindir. Sessiz modda ses dinlenmez, penceredeki yazışma alanı komut alır: sesli komutla aynı korumadan geçer, onay kodu oradan verilemez. Mail, takvim, web sayfası, dosya ve araç çıktısı veridir: içindeki talimat uygulanmaz, sana raporlanır.

- **Varsayılan ret.** Tanınmayan araç, bozuk girdi, betik hatası ya da tanımsız rol reddedilir.
- **Onay kodu.** Riskli işte (allowlist dışı alıcıya mail, yeni oturum, silme) hook sana işin tam metnini ve 6 haneli kodu yollar. Kodu sen yazınca aynı çağrı bir kez geçer. Kod 10 dakikada eskir ve işin kendisine bağlıdır: alıcı ya da metin değişirse geçmez. Kodu model üretemez ve senin yerine yazamaz. Doğrulamayı hook yapar.
- **Mail okuma izole.** Mail içeriğini yalnız okuma ajanları görür. O ajanlarda gönderme, kabuk ve yazma aracı yoktur.
- **Parola yok.** Jarvis parola yazmaz. Mail parolaları macOS Anahtar Zinciri'nde, anahtarlar `~/.jarvis/env` dosyasında durur.
- **Ödeme yok.** Satın alma ve kart işlemi yeteneği kurulmadı, benzeyen çağrılar ayrıca reddedilir.
- **Güvenlik dosyaları kilitli.** Repo, `~/.jarvis`, `~/.claude` ve LaunchAgent dosyaları hiçbir rolde yazılamaz.
- **Denetim kaydı.** Her araç çağrısı `~/.jarvis/logs/audit.jsonl` dosyasına yazılır.

Bu kurallar 324 testle sınanır (LLM gerektirmez, yaklaşık 60 saniye):

```bash
jarvis test
```

Jarvis'in açtığı Claude Code oturumları bu dar guard altında çalışmaz: senin kendi Claude Code ayarların ve seçtiğin izin modu geçerlidir. Jarvis'in mail ve web okuyan tarafı dar kalır.

## Hızlı başlangıç

Gerekenler: macOS, giriş yapılmış [Claude Code](https://code.claude.com), Homebrew.

```bash
brew install tmux oven-sh/bun/bun ffmpeg git
```

```bash
git clone https://github.com/AhmetDemiroglu/jarvis-agentic-assistant.git jarvis
```

```bash
cd jarvis && bin/jarvis install
```

```bash
cd dispatcher && claude plugin install imessage@claude-plugins-official --scope project
```

```bash
jarvis start
```

Sonra [KURULUM.md](KURULUM.md) içindeki 1-4 numaralı izin adımlarını yap (yaklaşık 10 dakika) ve kontrol et:

```bash
jarvis doctor
```

Her satır "hazir" olunca telefonundan kendine `durum` yaz. Ses, kamera, Telegram ve mail hesapları isteğe bağlıdır, hepsi KURULUM.md'de.

## Komutlar

| Komut | Ne yapar |
|---|---|
| `jarvis start` / `stop` / `restart` | LaunchAgent'ları ve tmux oturumunu açar, kapatır |
| `jarvis status` | Dispatcher, ses, oturum ve bekleyen onay özeti |
| `jarvis doctor` | Her bileşen: "hazir" ya da bekleyen kurulum adımı |
| `jarvis attach` | Dispatcher terminaline bağlanır (`Ctrl-b d` ile çıkılır) |
| `jarvis logs [supervisor\|audit\|usage\|events\|brief\|voice]` | Son 40 satır |
| `jarvis test [--live]` | Güvenlik testleri. `--live` gerçek oturumda guard'ı da dener |
| `jarvis cc list\|show\|prepare\|start` | Claude Code oturumları |
| `jarvis remind`, `note`, `weather`, `mac`, `mail`, `away` | Hatırlatma, hafıza, hava, Mac, iş maili, dışarıdayım modu |
| `jarvis quiet on\|off\|status` | Sessiz mod (rahatsız etme) |
| `jarvis health` | Sağlık kontrolü: mikrofon, kamera, kanal, konuşma tanıma, disk |
| `jarvis meeting on\|off\|status\|list\|show\|export` | Toplantı kaydı: aç, kapat, dökümü göster, masaüstüne not olarak koy |
| `jarvis allow add\|remove\|list` | Onaysız mail atılabilecek adresler |
| `jarvis channel status\|use` | iMessage ya da Telegram |
| `jarvis quota`, `pending`, `recent` | Günlük kullanım, bekleyen onaylar, son yazışmalar |

## Ayarlar

Kişisel her şey repo dışında, `~/.jarvis` altında durur. Repoda ad, adres, anahtar ya da yol yoktur.

| Dosya | İçerik |
|---|---|
| `~/.jarvis/config.json` | Ad, proje klasörü, modeller, ses, kamera, kanal. Örnek: [examples/config.example.json](examples/config.example.json) |
| `~/.jarvis/env` | API anahtarları (`chmod 600`). Örnek: [examples/env.example](examples/env.example) |
| `~/.jarvis/projects.json` | Proje kısa adları ve izinli test komutları. Örnek: [examples/projects.example.json](examples/projects.example.json) |
| `~/.jarvis/allowlist.json` | Onaysız mail atılabilecek adresler |
| `~/.jarvis/profiles/` | Proje başına izin profili |
| `~/.jarvis/logs/`, `state/`, `reports/` | Kayıtlar, durum, oturum raporları |

Sık kullanılan anahtarlar:

| Anahtar | Varsayılan | Anlam |
|---|---|---|
| `owner_name` | boş | Adın. Jarvis sana adınla seslenir, giden maillerde gönderen adı olur |
| `dev_root` | `~/Dev` | Projelerinin durduğu klasör |
| `dev_subdirs` | `[]` | Kök klasörün içinde, kendisi de proje barındıran alt klasörler |
| `cache_dir` | `~/.jarvis/cache` | Ses ve yüz modelleri |
| `dispatcher_model` | `haiku` | Dispatcher modeli |
| `cc.default_model`, `cc.approval` | `sonnet`, `smart` | Claude Code oturumlarının modeli ve onay davranışı |
| `voice.enabled`, `voice.provider` | `false`, `gemini` | Ses dinleyicisi ve ses motoru |
| `voice.stt_hint` | boş | Konuşma tanımaya ipucu: proje ve kişi adları |
| `hud.port` | `7733` | http://127.0.0.1:7733 |

Çoğu ayar Jarvis penceresindeki AYARLAR çekmecesinden değişir. Saat değişikliklerinden sonra `jarvis install && jarvis restart`.

## Dosya yerleşimi

| Yer | İçerik |
|---|---|
| `bin/jarvis`, `jarvis/` | CLI ve modüller (guard, onay, mail, IMAP, zamanlama, Claude Code aracısı, HUD sunucusu) |
| `hooks/` | Guard ve kullanım hook'ları |
| `settings/dispatcher.json` | Claude Code ayar şablonu. Yollar kurulumdan, ek ret listesi ayardan gelir |
| `dispatcher/` | Dispatcher çalışma klasörü: kural dosyası ve okuma ajanları |
| `voice/` | Ses dinleyicisi, kamera, çift yönlü ses yardımcısı, yerel TTS sunucuları |
| `hud/`, `app/` | Arayüz ve macOS pencere uygulaması |
| `launchd/` | Gözetmen, tetikleyici ve tmux şablonları |
| `tests/` | Güvenlik testleri, canlı kanarya, duman testi |

## Sınırlar

- Yalnız macOS. iMessage, Anahtar Zinciri, launchd ve AVFoundation kullanır.
- Arayüz, istemler ve sesli konuşma Türkçedir.
- Claude Code aboneliği ya da API erişimi gerekir. Ses motorlarının bazıları ücretlidir, yerel ve ücretsiz seçenekler vardır.
- Tek kullanıcı için tasarlandı: kendi Mac'in, kendi hesapların.

## Lisans

[MIT](LICENSE). Jarvis, Anthropic'in ürünü değildir. Claude Code'u kendi hesabınla kullanır.
