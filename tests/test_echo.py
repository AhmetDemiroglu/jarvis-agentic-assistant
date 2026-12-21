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
        """gain: hoparlor sesinin mikrofona gelme gucu (0: kulaklik). Mikrofon ham olcektedir (kazanc yok)."""
        ir = np.concatenate([np.zeros(2400), self.ir])            # 150 ms gecikme: cikis ve giris tamponlari
        mic = np.convolve(self.far16, ir)[:len(self.far16)] * gain + self.rng.standard_normal(len(self.far16)) * 8
        if near_at is not None:
            a = int(near_at * 16000)
            mic[a:a + 16000] += self.rng.standard_normal(16000) * 600
        ec = echo.SoftEcho()
        ec.begin()
        ec.t0 = 0
        loud = []
        for i in range(0, len(mic) - 800, 800):
            ec.end = i
            ec.push_ref(self.far[i * 3 // 2:i * 3 // 2 + 1200], False)
            loud += [(ec.n / 16000.0, flag) for _, flag in ec.push_mic(mic[i:i + 800])]
        self.ec = ec
        return loud

    def streak(self, loud, lo, hi):
        best = cur = 0
        for t, flag in loud:
            cur = cur + 1 if (flag and lo <= t <= hi) else 0
            best = max(best, cur)
        return best

    def test_kulaklikta_sessizlik_tetiklemez_konusma_tetikler(self):
        self.assertEqual(self.streak(self.run_scene(0.0), 0, 6), 0)
        self.assertFalse(self.ec.strong())
        self.assertGreaterEqual(self.streak(self.run_scene(0.0, near_at=3.0), 3.0, 4.1), 4)

    def test_gecikme_olculur_ve_zayif_yankida_kullanici_fark_edilir(self):
        loud = self.run_scene(0.08, near_at=4.0)
        self.assertTrue(2000 <= self.ec.delay <= 3200, self.ec.delay)      # 150 ms gecikme ve yansimanin basi, 20 ms pay
        self.assertFalse(self.ec.strong())
        self.assertGreaterEqual(self.streak(loud, 4.0, 5.1), 4)
        self.assertLess(self.streak(loud, 0, 3.9), 4)

    def test_guclu_hoparlor_yankisinda_sesle_kesme_kapanir(self):
        # Mac'in kendi hoparloru: Jarvis'in sesi mikrofona kullanicininkinden cok guclu gelir. Ayirt edilemez,
        # yanlis tetiklememek icin hic denenmez (susturma kisayolu kalir).
        loud = self.run_scene(2.5, near_at=4.0)
        self.assertTrue(self.ec.strong())
        self.assertLess(self.streak(loud, 2.5, 6), 4)


if __name__ == "__main__":
    unittest.main()
