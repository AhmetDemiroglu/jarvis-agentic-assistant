"""Yazilimla yanki ayiklama: Jarvis kendi sesini kullanici sanmaz, kullanici konusunca fark eder. numpy gerekir (ses ortami)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "voice"))
try:
    import numpy as np
    import echo
except ImportError:      # sistem Python'unda numpy yok: ses ortaminda (.venv) kosulur
    np = None


@unittest.skipIf(np is None, "numpy yok: .venv/bin/python -m unittest tests.test_echo")
class Echo(unittest.TestCase):
    def setUp(self):
        rng = np.random.default_rng(5)
        t = np.arange(24000 * 6) / 24000.0
        env = (np.sin(2 * np.pi * 2.5 * t) > -0.3) * 1.0          # heceli konusma gibi acilip kapanan ses
        self.far = (rng.standard_normal(len(t)) * 5000 * env).astype(np.int16)
        self.far16 = np.interp(np.arange(len(self.far) * 2 // 3) * 1.5, np.arange(len(self.far)), self.far.astype(float))
        ir = np.zeros(1600)
        ir[700:1300] = rng.standard_normal(600) * np.exp(-np.arange(600) / 150.0)
        self.ir = ir * 0.8 / np.sqrt((ir ** 2).sum())
        self.rng = rng

    def run_scene(self, gain, near_at=None):
        mic = np.convolve(self.far16, self.ir)[:len(self.far16)] * gain + self.rng.standard_normal(len(self.far16)) * 25
        if near_at is not None:
            a = int(near_at * 16000)
            mic[a:a + 16000] += self.rng.standard_normal(16000) * 1800
        ec = echo.SoftEcho()
        ec.begin()
        ec.t0 = 0
        loud = []
        for i in range(0, len(mic) - 800, 800):
            ec.end = i
            ec.push_ref(self.far[i * 3 // 2:i * 3 // 2 + 1200], False)
            loud += [(ec.n / 16000.0, flag) for _, flag in ec.push_mic(mic[i:i + 800])]
        return loud

    def streak(self, loud, lo, hi):
        best = cur = 0
        for t, flag in loud:
            cur = cur + 1 if (flag and lo <= t <= hi) else 0
            best = max(best, cur)
        return best

    def test_hoparlorde_kendi_sesi_kullanici_sayilmaz(self):
        self.assertLess(self.streak(self.run_scene(1.0), 0, 6), 4)

    def test_hoparlorde_kullanici_konusunca_fark_edilir(self):
        loud = self.run_scene(1.0, near_at=3.5)
        self.assertGreaterEqual(self.streak(loud, 3.5, 4.6), 4)
        self.assertLess(self.streak(loud, 0, 3.4), 4)

    def test_kulaklikta_yanki_yokken_sessizlik_tetiklemez_konusma_tetikler(self):
        self.assertEqual(self.streak(self.run_scene(0.0), 0, 6), 0)
        self.assertGreaterEqual(self.streak(self.run_scene(0.0, near_at=2.0), 2.0, 3.1), 4)


if __name__ == "__main__":
    unittest.main()
