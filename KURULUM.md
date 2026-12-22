# Kurulum

Sıfırdan çalışan bir Jarvis için adımlar. 1-4 zorunludur ve yaklaşık 15 dakika sürer. Gerisi isteğe bağlıdır.
Her adımdan sonra `jarvis doctor` o satırı "hazir" gösterir. Bekleyen adımı numarasıyla söyler: `KURULUM #3 bekliyor`.

## 0. Ön koşullar (~5 dk)

- macOS (Apple Silicon üzerinde denendi).
- [Claude Code](https://code.claude.com) kurulu ve giriş yapılmış olmalı: `claude` komutu çalışmalı.
- Xcode Command Line Tools (`/usr/bin/python3` ve `swiftc` için): `xcode-select --install`
- Homebrew paketleri:

```bash
brew install tmux oven-sh/bun/bun ffmpeg git
```

Repoyu indir ve kur:

```bash
git clone https://github.com/AhmetDemiroglu/jarvis-agentic-assistant.git jarvis
```

```bash
cd jarvis && bin/jarvis install
```

`install` adını ve projelerinin durduğu klasörü sorar, `~/.jarvis` klasörünü, dört LaunchAgent dosyasını ve `~/.local/bin/jarvis` bağlantısını oluşturur. `~/.local/bin` PATH'inde değilse ekle.

Mesaj kanalı eklentisini kur (iMessage için):

```bash
cd dispatcher && claude plugin install imessage@claude-plugins-official --scope project
```

Sonra başlat:

```bash
jarvis start
```

## 1. tmux'a disk ve Messages erişimi ver (zorunlu, ~3 dk)

Jarvis oturum açılışında launchd ile başlar. launchd altındaki süreçler Messages veritabanını ve harici diskleri izin verilmeden okuyamaz.

1. `jarvis start` sonrasında bir izin penceresi açılırsa içeriğini oku. tmux'un erişim isteğiyse **İzin Ver** de.
2. tmux'un gerçek yolunu kopyala:

```bash
realpath "$(which tmux)" | pbcopy
```

3. Tam Disk Erişimi ekranını aç:

```bash
open "x-apple.systempreferences:com.apple.preference.security?Privacy_AllFiles"
```

4. `+` düğmesine bas, `Cmd+Shift+G` ile yolu yapıştır, tmux'u ekle, anahtarı aç.
5. Yeniden başlat ve 30 saniye sonra kontrol et:

```bash
jarvis restart
```

```bash
jarvis doctor
```

"launchd baglaminda disk erisimi" ve "chat.db" satırları hâlâ bekliyorsa pencerede adı geçen programı (bun olabilir) aynı ekrana ekle. Yolu: `realpath "$(which bun)"`.

Homebrew tmux'u güncellerse yol değişir ve bu adım yeniden gerekir.

## 2. İlk açılış onayı (zorunlu, ~1 dk)

Claude Code yeni klasörde bir kez "bu klasöre güveniyor musun" diye sorar. Bu soruyu yalnız sen yanıtlarsın.

```bash
jarvis attach
```

1. Güven sorusunu onayla.
2. Açılışta kanal eklentisinin bildirimi görünmeli (`plugin:imessage@claude-plugins-official`).
3. `Ctrl-b` sonra `d` ile çık. Oturum arkada çalışmaya devam eder.

## 3. Self-chat'i tanıt (zorunlu, ~1 dk)

Jarvis yalnız senin kendi kendine yazdığın sohbete cevap verir. Hangi sohbetin o olduğunu sen kaydedersin, model kaydedemez.

1. Messages'ta kendine bir mesaj at: `merhaba`.
2. Terminal'de:

```bash
jarvis self detect
```

"chat.db okunamiyor" derse Terminal'e de Tam Disk Erişimi ver (1. adımdaki ekran) ve komutu tekrarla.

Mesaj kanalı olarak Telegram kullanacaksan bu adım yerine 9. adımı uygula.

## 4. Messages otomasyon izni (zorunlu, ~1 dk)

```bash
jarvis notify-test
```

macOS "Messages'ı denetlemek istiyor" diye sorar: **Tamam**. Telefonuna `[JARVIS] Deneme bildirimi` gelmeli.
Jarvis'in ilk gerçek cevabında aynı pencere tmux için bir kez daha çıkabilir.

Bu noktada telefonundan kendine `durum` yazabilirsin.

## 5. Uyku ayarı (isteğe bağlı, sudo ister)

Jarvis çalışırken Mac kendiliğinden uyumaz (`caffeinate`, Jarvis'in kendi sürecine bağlı). Ekran yine kapanır. Ayar: AYARLAR, KOTA VE LİMİT,
"Jarvis çalışırken Mac uyumasın". `jarvis stop` ile engel de kalkar. macOS'un sınırları:

- **Kapak kapalı:** Mac uyur. Harici ekran, güç ve klavye bağlıysa (kapalı kapak modu) uyumaz.
- **Elle uyutma ve pil:** "Uyku" menüsü ya da güç düğmesi her zaman uyutur. Pil kritik seviyeye inince macOS uyur.
- **Uykudan uzaktan uyandırma yok:** Mac uyurken Telegram mesajı ona ulaşmaz. Ağdan uyandırma yalnız aynı ağdaki bir cihazdan çalışır.

Prizdeyken ekranın da kapanmasını istersen (enerji tasarrufu, Jarvis'i etkilemez):

```bash
sudo pmset -c displaysleep 15
```

**Uzun yokluk bildirimi.** Dışarıdayım modu kapalıyken 2 saat (ayarlanır) klavyeye ve fareye dokunulmazsa Jarvis bir kez mesaj atar ve iş
kutularına bakar. Kamera açılmaz, model çağrılmaz. Video ya da görüntülü görüşme açıkken, toplantı kaydında, kamera seni gördüyse ve gece
(23 ile 08 arası) yazmaz.

## 6. Ses ve kamera (isteğe bağlı, ~10 dk, yaklaşık 1,7 GB indirme)

```bash
brew install python@3.11 whisper-cpp
```

```bash
scripts/setup-voice.sh
```

Betik Python ortamını (`.venv`), Türkçe konuşma tanıma modelini, yüz tanıma modellerini ve yankı giderici yardımcıyı kurar.
Modeller `~/.jarvis/cache` altına iner. Başka bir yere inmesini istersen `JARVIS_CACHE_DIR` ile çalıştır ve aynı yolu `~/.jarvis/config.json` içinde `cache_dir` olarak yaz.

Sonra Jarvis penceresinde AYARLAR, SES sekmesinden sesli konuşmayı aç. macOS mikrofon izni sorar (tmux): **İzin Ver**.
Mac'in başında "Hey Jarvis" de, bip sesinden sonra konuş.

**Toplantı modu.** "Jarvis, toplantı moduna geç" dediğinde (ya da telefondan yazdığında, ya da AYARLAR'daki düğmeyle) konuşmanın iki tarafı
ayrı ayrı kaydedilir ve yazıya dökülür: senin sesin mikrofondan, karşı tarafın sesi bilgisayarda çalan sesten alınır. Ses, çıkış aygıtına
gitmeden önce alındığı için kulaklık takılıyken de çalışır. Kayıt sürerken Jarvis konuşmaz. Kapatmak için "Jarvis, toplantı bitti".
macOS ilk kullanımda "Yalnızca Sistem Sesi Kaydı" izni sorabilir (tmux): **İzin Ver**. İzin yoksa Jarvis bunu söyler ve yalnız senin sesini kaydeder.
Ses ve döküm yalnız bu Mac'te, `~/.jarvis/meetings` altında durur. Kayıt kapanınca döküm metni özet için Claude'a, özet de mesaj kanalına gider (`config.json` içinde `meeting.summary: false` ile kapanır). Kulağına tuttuğun telefon görüşmesi kaydedilemez: yalnız bu Mac'ten geçen
görüşmeler (Teams, Meet, Zoom, iPhone yansıtma, FaceTime). Görüşmeyi kaydettiğini karşı tarafa söylemek senin sorumluluğundadır.

Yüz yüze toplantıda (bilgisayardan ses gelmiyorsa) bütün sesler tek mikrofondan gelir. Kayıt kapanınca konuşmacılar ses izinden ayrılır ve
satırlar "Ben", "Kişi 1", "Kişi 2" diye yazılır. Bu ayrım bu Mac'te çalışır, model çağrısı yapmaz. Jarvis seni iki yoldan tanır: kaydı sesle
kapattıysan o sözü sen söylemişsindir, sonraki toplantılarda da kayıtlı ses izinle eşleştirir (`~/.jarvis/security/voice.json`, yalnız bu Mac'te).
Ayrım yapılamazsa satırlar "Konuşma" diye kalır.

Toplantı özetinde yapılacak iş varsa Jarvis bunları numaralı olarak yazar ve hatırlatma kurmayı sorar ("hepsini yarın 10'a kur").

**Jarvis'i susturmak.** Konuşurken sözünü kesmenin üç yolu var. Kulaklıkta ya da harici hoparlörde konuşman yeter.
Mac'in kendi hoparlöründe Jarvis'in sesi mikrofona senin sesinden çok daha güçlü gelir, sesle kesme güvenilir değildir:
orada **Command+J** kısayolunu kullan (Jarvis penceresi açıkken her uygulamadan çalışır). Jarvis penceresinde Esc de susturur. Susturulan Jarvis uykuya geçer: yeniden konuşmak için adıyla seslenirsin. Bu kısayol Jarvis açıkken diğer uygulamaların Command+J'sinin yerini alır.

**Sağlık kontrolü.** Jarvis 5 dakikada bir kendi parçalarını sınar (mikrofon, kamera, mesaj kanalı, konuşma tanıma, disk). Model çağırmaz.
Bir sorun iki kontrolde sürerse bir kez mesaj atar, düzelince bir kez daha haber verir. Elle: `jarvis health`.

**Sessiz mod.** "Jarvis, sessiz moda geç" dediğinde Jarvis hiç ses çıkarmaz: konuşma, efekt, karşılama ve sesli duyuru yok. Dinlemeye devam eder,
cevapları ekrana yazar. Pencerenin altında bir yazışma alanı açılır. Bu alan yalnız sessiz modda çalışır ve sesli komutla aynı korumadan geçer
(kamera seni görmüyorsa özel iş yapılmaz, onay kodu buradan verilemez). Telefona giden mesajlardan yalnız acil olanlar (onay kodu, soru soran ya da
bekleyen oturum, hatırlatma) sesli gelir: diğerleri Telegram'da sessiz gelir, iMessage'da mod kapanana kadar bekler.

Kamera ile tanıma için AYARLAR, KAMERA sekmesinden yüzünü tanıt. Yüz özeti yalnız bu Mac'te, `~/.jarvis/security` altında durur.

## 7. Ses motoru anahtarı (isteğe bağlı)

Anahtar yoksa macOS `say` konuşur. Daha doğal ses için AYARLAR, HESAPLAR sekmesinden Gemini, Google Cloud TTS ya da ElevenLabs anahtarını gir. Anahtar `~/.jarvis/env` dosyasına yazılır (yalnız sen okursun).

- Gemini: https://aistudio.google.com/apikey
- ElevenLabs: https://elevenlabs.io/app/settings/api-keys

Yerel ve ücretsiz motorlar (Chatterbox, Freya) için `voice/tts_servers/README.md` dosyasına bak.

## 8. Allowlist (isteğe bağlı)

Boş başlar: hiçbir adrese onaysız mail gitmez. Onaysız mail atılabilecek adres eklemek için:

```bash
jarvis allow add kisi@ornek.com
```

Listeyi görmek: `jarvis allow list`. Çıkarmak: `jarvis allow remove kisi@ornek.com`.

## 9. Telegram kanalı (isteğe bağlı, ~5 dk)

1. Telegram'da `@BotFather` ile konuş, `/newbot` yaz. Bota bir ad ve sonu `bot` ile biten bir kullanıcı adı ver. Token satırını kopyala.
2. BotFather'da `/setjoingroups` yaz, botunu seç, `Disable` de. Bot gruplara eklenemez.
3. AYARLAR, KANAL sekmesi: EKLENTİYİ KUR'a bas, token'ı yapıştır, TOKEN'I KAYDET.
4. Telegram'da kendi botunu aç, BAŞLAT'a bas, "merhaba" yaz. KANAL sekmesinde HESABIMI BUL, çıkan hesap seninse BU BENİM, TANIT.
5. TELEGRAM'A DENEME MESAJI ile dene, sonra TELEGRAM'A GEÇ. Geri dönmek için iMESSAGE'A GEÇ.

Token `~/.jarvis/telegram/.env` dosyasında durur. Terminalden: `jarvis channel status`, `jarvis channel use telegram`.

## 10. Mail ve takvim (isteğe bağlı)

- **Gmail ve Google Calendar:** claude.ai hesabında bağlayıcıları aç. `jarvis doctor` iki satırı da gösterir.
- **İş ve okul hesabı (IMAP ve SMTP):** AYARLAR, HESAPLAR sekmesinde "Başka hesap ekle" de. Ad, adres, sunucu ve parolayı gir, HESABI KAYDET, sonra BAĞLANTIYI DENE. Parola macOS Anahtar Zinciri'ne gider. Deneme yalnız giriş yapar, mail göndermez.
- **Tarayıcıda okunan kutular (Outlook web gibi):** aynı sekmede "Ad | https://adres" satırı ekle. Chrome'da o adrese bir kez giriş yap. Jarvis parola yazmaz, oturum düşerse sana söyler.
- **Kutulara ne zaman bakılsın:** aynı sekmede her kutunun satırında iki düğme var: SABAH (sabah özeti) ve DIŞARIDA (dışarıdayım kontrolü ve uzun yokluk bildirimi). İkisini de kapatırsan Jarvis o kutuya yalnız adını anarak sorduğunda bakar, "maillerime bak" gibi genel istekte açmaz. Microsoft 365 parolayla IMAP girişini kabul etmediği için Outlook kutuları tarayıcıdan okunur. Tarayıcıyla okuma yavaştır, bu kutuları yalnız sorunca okutmak işe yarar.

Bu hesaplardan gönderim her zaman telefonuna gelen onay koduyla yapılır.

## 11. Claude Code oturumları (isteğe bağlı)

- Projelerin `dev_root` altındaysa Jarvis klasör adıyla bulur. Kısa ad, takma ad ve izinli test komutları için `examples/projects.example.json` dosyasını `~/.jarvis/projects.json` olarak kopyalayıp düzenle, sonra `jarvis install`.
- "Hiçbir şey sorma" modunu kullanmak için uyarıyı bir kez sen kabul etmelisin:

```bash
claude --dangerously-skip-permissions
```

Uyarıyı kabul et, sonra `/exit` yaz. O zamana kadar varsayılan mod `auto` çalışır.

- Oturumlar Chrome kullanacaksa Claude in Chrome eklentisini kur ve sık kullandığın sitelere kalıcı izin ver.

## 12. Jarvis penceresi (isteğe bağlı)

HUD tarayıcıda `http://127.0.0.1:7733` adresinde açılır. Ayrı bir uygulama olarak istersen:

```bash
sh app/build.sh
```

`~/Applications/Jarvis.app` kurulur.

## Sorun giderme

- **`Ses: DINLEMIYOR`:** ekranda bekleyen bir macOS izin penceresi varsa cevapla. Düzelmezse `sudo killall coreaudiod`, bir dakika sonra `jarvis status`.
- **Jarvis mesajlara cevap vermiyor:** `jarvis doctor`. "kanal plugin'i" ya da "chat.db" satırı bekliyorsa 0. ve 1. adıma dön.
- **Kayıtlar:** `jarvis logs supervisor`, `jarvis logs audit`, `jarvis logs voice`.
