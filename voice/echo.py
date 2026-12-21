"""Yazilimla yanki ayiklama: macOS'un ses isleme katmani calismadiginda (Mac hoparloru, Bluetooth kulaklik) soz kesme
yine calissin diye. Jarvis'in caldigi ses bilindigi icin mikrofondaki izi uyarlanir bir suzgecle (NLMS) cikarilir.
Kalan ses kullanicinindir. Saf numpy: test edilir, ek bagimlilik yok. Olcum: 1 sn ses icin ~0,05 sn islem.

Zaman hizasi: calinan ses, cikis akisina yazildigi andan baslayarak ornek sayisiyla yerlestirilir. Hoparlor ve mikrofon
gecikmesi (toplam 0-200 ms) suzgecin uzunluguyla karsilanir, ayrica tahmin edilmez.
"""
import time

import numpy as np

RATE = 16000
FRAME = 1280          # 80 ms: dinleyicinin kare boyu
FLOOR = 250.0         # bu duzeyin altindaki kalan ses konusma sayilmaz (mikrofon kazancindan sonra konusma binlerdedir)


class SoftEcho:
    def __init__(self, taps=3200, mu=0.3, margin=3.0):
        self.taps, self.mu, self.margin = taps, mu, margin
        self.w = np.zeros(taps)
        self.leak = []                 # kalan/calinan orani (son kareler): yanki ne kadar siziyor
        self.begin()

    def forget(self):
        """Ses aygiti degisti: oda ve gecikme degisir, ogrenilen suzgec gecersizdir."""
        self.w[:] = 0.0
        self.leak = []

    def begin(self):
        """Yeni bir konusma (bir ya da birkac cumle). Mikrofon bu andan itibaren sayilir."""
        self.t0 = time.time()
        self.ref = np.zeros(self.taps)         # basta suzgec boyu kadar sessizlik: pencere her zaman dolu olur
        self.end = 0                           # calinan sesin bittigi konum (ornek)
        self.n = 0                             # islenen mikrofon ornegi
        self.pending = np.zeros(0)
        self.out = np.zeros(0)
        self.hot = 0

    def push_ref(self, pcm24, first):
        """Cikisa yazilan ses (24 kHz, 16 bit). first: yeni bir cikis akisinin ilk parcasi (aradaki bosluk saatle olculur)."""
        x = np.asarray(pcm24, dtype=np.float64)
        m = len(x) * 2 // 3
        if m <= 0:
            return
        x16 = np.interp(np.arange(m) * 1.5, np.arange(len(x)), x)
        pos = max(self.end, int((time.time() - self.t0) * RATE)) if first else self.end
        need = self.taps + pos + m
        if need > len(self.ref):
            self.ref = np.concatenate([self.ref, np.zeros(need - len(self.ref) + RATE)])
        self.ref[self.taps + pos:self.taps + pos + m] = x16
        self.end = pos + m

    def push_mic(self, mic16):
        """Mikrofon ornekleri (16 kHz). Donus: [(kalan_kare, kullanici_konusuyor_olabilir_mi), ...] 80 ms'lik kareler."""
        d = np.concatenate([self.pending, np.asarray(mic16, dtype=np.float64)])
        whole = len(d) // FRAME * FRAME
        self.pending = d[whole:]
        frames = []
        for i in range(0, whole, FRAME):
            frames.append(self._frame(d[i:i + FRAME]))
        return frames

    def _frame(self, d):
        L, w, mu = self.taps, self.w, self.mu
        if len(self.ref) < self.n + FRAME + L:
            self.ref = np.concatenate([self.ref, np.zeros(self.n + FRAME + L - len(self.ref) + RATE)])
        ref = self.ref
        win = ref[self.n:self.n + FRAME + L]
        ref_rms = float(np.sqrt(np.mean(win ** 2)))
        e = np.empty(FRAME)
        if ref_rms < 1.0:              # su an (ve son 200 ms'de) calinan ses yok: yanki olamaz, suzgec calismaz
            e[:] = d
            self.n += FRAME
            return np.clip(e, -32767, 32767).astype(np.int16), float(np.sqrt(np.mean(d ** 2))) > FLOOR
        # Suzgec yalniz calinan ses yeterince gucluyken ogrenir: kisik seste (cumle sonu, nefes) adim buyur ve mikrofon
        # gurultusu suzgeci bozar (benzetimde goruldu: duraklamadan sonra Jarvis kendi sesini kullanici sandi).
        # Kullanici konusuyor gorunuyorsa da ogrenmez: suzgec onun sesine uymasin.
        freeze = self.hot >= 2 or ref_rms < 150.0
        base, reg = self.n, L * 2500.0
        for k in range(FRAME):
            xv = ref[base + k + 1:base + k + 1 + L]
            err = d[k] - w.dot(xv)
            e[k] = err
            if not freeze:
                w += (mu * err / (xv.dot(xv) + reg)) * xv
        self.n += FRAME
        res_rms = float(np.sqrt(np.mean(e ** 2)))
        ratio = res_rms / ref_rms
        usual = float(np.median(self.leak)) if len(self.leak) >= 5 else None
        # Kalan ses, bu calma duzeyinde alisilmis sizintinin belirgin ustundeyse kullanici konusuyor olabilir.
        # Olcu calinan sese oranlidir: Jarvis'in kendi yuksek heceleri esigi de yukseltir, kendi kendini kesmez.
        loud = usual is not None and res_rms > self.margin * usual * ref_rms + FLOOR
        self.hot = self.hot + 1 if loud else 0
        if not loud:
            self.leak = (self.leak + [ratio])[-40:]
        return np.clip(e, -32767, 32767).astype(np.int16), loud
