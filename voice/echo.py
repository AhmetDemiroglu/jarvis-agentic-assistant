"""Yazilimla yanki ayiklama: macOS'un ses isleme katmani calismadiginda (Mac hoparloru, kulaklik) soz kesme yine
calissin diye. Jarvis'in caldigi ses bilindigi icin mikrofondaki izi uyarlanir bir suzgecle (NLMS) cikarilir.
Kalan ses kullanicinindir. Saf numpy: test edilir, ek bagimlilik yok. Islem yuku: 1 sn ses icin ~0,05 sn.

Olcum (21 Aralik, Mac'in kendi hoparloru ve mikrofonu, ses duzeyi %44):
  - Jarvis'in sesi mikrofona cok yuksek gelir (ham duzey 10.000 dolayi, tepe tam olcegin ustunde). Mikrofon kazanci
    uygulanmis ses kirpilir ve suzgec temizleyemez: suzgec HAM sesle calisir, kazanc kalan sese sonra uygulanir.
  - Calinan sesin mikrofona ulasmasi 181 ms surer (cikis 119 ms + giris). Gecikme her aygitta olculur (capraz ilinti),
    suzgec ondan sonraki 100 ms'yi kapsar. Gecikme hesaba katilmadan bastirma 8 dB'de kaliyordu, katilinca 18-23 dB.
"""
import time

import numpy as np

RATE = 16000
FRAME = 1280          # 80 ms: dinleyicinin kare boyu
FLOOR = 250.0         # kazanctan sonra bu duzeyin altindaki kalan ses konusma sayilmaz
LEAD = 320            # olculen gecikmeden 20 ms once baslanir: olcum hatasi ve erken yansima payi
SEARCH = 6400         # gecikme 0-400 ms arasinda aranir
LEARN = int(1.2 * RATE)   # gecikme olcumu icin gereken ses


class SoftEcho:
    def __init__(self, taps=1600, mu=0.5, margin=2.2, gain=4.0):
        self.taps, self.mu, self.margin, self.gain = taps, mu, margin, gain
        self.w = np.zeros(taps)
        self.delay = None              # ornek; None: bu aygitta henuz olculmedi
        self.couple = []               # mikrofon/calinan orani: hoparlor sesi mikrofona ne kadar guclu geliyor
        self.leak = []                 # kalan/calinan orani (son kareler): yanki ne kadar siziyor
        self.begin()

    def forget(self):
        """Ses aygiti degisti: oda ve gecikme degisir, ogrenilenler gecersizdir."""
        self.w[:] = 0.0
        self.delay, self.leak, self.couple = None, [], []

    def begin(self):
        """Yeni bir cikis akisi. Mikrofon ve calinan ses bu andan itibaren ornek sayisiyla hizalanir."""
        self.t0 = time.time()
        self.pad = self.taps + SEARCH
        self.ref = np.zeros(self.pad + RATE)   # basta sessizlik: gecmise bakan pencere her zaman dolu olur
        self.end = 0                           # calinan sesin bittigi konum (ornek)
        self.n = 0                             # islenen mikrofon ornegi
        self.pending = np.zeros(0)
        self.held = np.zeros(0)                # gecikme olculene kadar biriken mikrofon sesi
        self.hot = 0
        self.stats = []                        # tani: (zaman, calinan, mikrofon, kalan, alisilmis sizinti, yuksek mi)

    def push_ref(self, pcm24, first):
        """Cikisa yazilan ses (24 kHz, 16 bit). first: akisin ilk parcasi."""
        x = np.asarray(pcm24, dtype=np.float64)
        m = len(x) * 2 // 3
        if m <= 0:
            return
        x16 = np.interp(np.arange(m) * 1.5, np.arange(len(x)), x)
        pos = max(self.end, int((time.time() - self.t0) * RATE)) if first else self.end
        need = self.pad + pos + m
        if need > len(self.ref):
            self.ref = np.concatenate([self.ref, np.zeros(need - len(self.ref) + RATE)])
        self.ref[self.pad + pos:self.pad + pos + m] = x16
        self.end = pos + m

    def _measure(self):
        """Calinan sesin mikrofona kac ornek sonra ulastigini bulur. Yanki yoksa (kulaklik) 0 kalir."""
        a = self.held[:LEARN]
        b = self.ref[self.pad:self.pad + LEARN]
        if float(np.sqrt(np.mean(b ** 2))) < 150.0:
            return False                       # bu parcada calinan ses yok denecek kadar az: sonraki akista olculur
        span = LEARN - SEARCH
        score = lambda D: abs(float(np.dot(a[D:D + span], b[:span])))      # noqa: E731
        best = max(range(0, SEARCH, 16), key=score)
        best = max(range(max(0, best - 16), min(SEARCH, best + 17)), key=score)
        norm = float(np.sqrt(np.dot(a[best:best + span], a[best:best + span]) * np.dot(b[:span], b[:span]))) or 1.0
        self.delay = max(0, best - LEAD) if score(best) / norm > 0.2 else 0
        return True

    def push_mic(self, mic):
        """Ham mikrofon ornekleri (16 kHz, 16 bit olceginde, kazanc uygulanmamis).
        Donus: [(kalan_kare_int16, kullanici_konusuyor_olabilir_mi), ...]. Kalan kareye kazanc uygulanmistir."""
        d = np.asarray(mic, dtype=np.float64)
        if self.delay is None:
            self.held = np.concatenate([self.held, d])
            if len(self.held) < LEARN or self.end < LEARN:
                return []
            if not self._measure():
                self.n += len(self.held)       # olculemedi: bu ses atlanir, hiza korunur
                self.held = np.zeros(0)
                return []
            d, self.held = self.held, np.zeros(0)
        d = np.concatenate([self.pending, d])
        whole = len(d) // FRAME * FRAME
        self.pending = d[whole:]
        return [self._frame(d[i:i + FRAME]) for i in range(0, whole, FRAME)]

    def strong(self):
        """Hoparlor sesi mikrofona guclu mu geliyor? (kulaklikta ~0, Mac hoparlorunde 2'nin ustu)"""
        return len(self.couple) >= 8 and float(np.median(self.couple)) > 0.3

    def _out(self, e):
        return np.clip(e * self.gain, -32767, 32767).astype(np.int16)

    def _frame(self, d):
        L, w, mu = self.taps, self.w, self.mu
        base = self.pad + self.n - self.delay - L + 1      # ref[n-D-L+1 .. n-D] penceresinin basi
        if len(self.ref) < base + FRAME + L + 1:
            self.ref = np.concatenate([self.ref, np.zeros(base + FRAME + L + 1 - len(self.ref) + RATE)])
        ref = self.ref
        ref_rms = float(np.sqrt(np.mean(ref[base:base + FRAME + L] ** 2)))
        mic_rms = float(np.sqrt(np.mean(d ** 2)))
        if ref_rms < 1.0:              # su an calinan ses yok: yanki olamaz
            self.n += FRAME
            return self._out(d), mic_rms * self.gain > FLOOR
        # Suzgec yalniz calinan ses yeterince gucluyken ogrenir: kisik seste adim buyur, mikrofon gurultusu suzgeci bozar.
        # Kullanici konusuyor gorunuyorsa da ogrenmez: suzgec onun sesine uymasin.
        freeze = self.hot >= 2 or ref_rms < 150.0
        reg = L * 2500.0
        e = np.empty(FRAME)
        for k in range(FRAME):
            xv = ref[base + k:base + k + L]
            err = d[k] - w.dot(xv)
            e[k] = err
            if not freeze:
                w += (mu * err / (xv.dot(xv) + reg)) * xv
        self.n += FRAME
        res_rms = float(np.sqrt(np.mean(e ** 2)))
        if res_rms > 2.0 * mic_rms + 50.0:
            # Suzgec bozuldu (kalan ses mikrofondan yuksek olamaz): sifirlanir, yeniden ogrenir. Bu kare sayilmaz.
            w[:] = 0.0
            self.leak, self.hot = [], 0
            return self._out(d), False
        ratio = res_rms / ref_rms
        usual = float(np.median(self.leak)) if len(self.leak) >= 8 else None
        if ref_rms > 500.0 and self.hot == 0:
            self.couple = (self.couple + [mic_rms / ref_rms])[-60:]
        # Kalan ses, bu calma duzeyinde alisilmis sizintinin belirgin ustundeyse kullanici konusuyor olabilir.
        # Olcu calinan sese oranlidir: Jarvis'in kendi yuksek heceleri esigi de yukseltir, kendi kendini kesmez.
        # Yanki gucluyse (Mac'in kendi hoparloru: olcumde Jarvis'in sesi mikrofona kullanicinin sesinden ~10 kat guclu
        # geldi, 20 dB bastirmadan sonra bile ayirt edilemedi) sesle kesme denenmez: yanlis tetikleme olmasin.
        loud = (usual is not None and not self.strong()
                and res_rms > self.margin * usual * ref_rms + FLOOR / self.gain)
        self.hot = self.hot + 1 if loud else 0
        if not loud:
            self.leak = (self.leak + [ratio])[-40:]
        self.stats.append((round(self.n / float(RATE), 2), int(ref_rms), int(mic_rms), int(res_rms),
                           round(usual, 3) if usual is not None else None, loud))
        return self._out(e), loud
