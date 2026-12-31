"""Veri vermeyen mikrofon akisi ana donguyu asili birakmaz. Gercek mikrofon acilmaz: akis sahtedir."""
import os
import sys
import threading
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "voice"))
try:
    import listener
    import numpy as np
except Exception:      # sistem Python'unda ses paketleri yok: .venv ile kosulur
    listener = None

N = 3840       # bir kare: 80 ms, 48 kHz


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


class Stream:
    """PortAudio gibi: hazir olandan fazlasi istenirse gercekte asili kalir, burada test duser."""

    def __init__(self, ready=0, step=0, value=0.1):
        self.ready, self.step, self.value, self.reads = ready, step, value, 0

    @property
    def read_available(self):
        self.ready += self.step
        return self.ready

    def read(self, n):
        assert n <= self.ready, "suresiz bekleyen okuma: %d istendi, %d hazir" % (n, self.ready)
        self.ready -= n
        self.reads += 1
        return np.full((n, 1), self.value, dtype=np.float32), False


@unittest.skipIf(listener is None, "ses ortami yok: .venv/bin/python -m unittest tests.test_mic_stall")
class Stall(unittest.TestCase):
    def setUp(self):
        self.clock, self.logs, self.opened = Clock(), [], []
        fake = mock.Mock(wraps=listener.time)
        fake.monotonic, fake.sleep, fake.time = self.clock, self.clock.sleep, self.clock
        real = listener.read_frames
        for p in (mock.patch.object(listener, "time", fake), mock.patch.object(listener, "log", self.logs.append),
                  mock.patch.object(listener, "cfg", {"mic_gain": 4.0}),
                  mock.patch.object(listener, "read_frames", lambda s, n, limit: real(s, n, limit, self.clock, self.clock.sleep))):
            p.start()
            self.addCleanup(p.stop)

    def mic(self, stream, after=None, recording=False):
        with mock.patch.object(listener.Mic, "_watch"), mock.patch.object(listener.Mic, "_open"):
            m = listener.Mic()
        m.b, m.recording = stream, recording

        def reopen(why, duplex=False):
            self.opened.append((self.clock.t, why))
            m.b = after() if after else Stream()
        m.reopen = reopen
        return m

    def test_hazir_kare_beklemeden_okunur(self):
        m = self.mic(Stream(ready=N * 3))
        t = self.clock.t
        out = m.read16()
        self.assertEqual((len(out), m.b.reads, self.clock.t), (listener.CHUNK, 1, t))
        self.assertAlmostEqual(int(out[0]), int(0.4 * 32767), delta=2)

    def test_parca_parca_gelen_ses_tam_kare_olur(self):
        m = self.mic(Stream(step=500))
        self.assertEqual(len(m.read16()), listener.CHUNK)
        self.assertGreater(m.b.reads, 1)
        self.assertEqual(self.opened, [])

    def test_veri_vermeyen_akis_yeniden_acilir_ve_duyma_surer(self):
        m = self.mic(Stream(), after=lambda: Stream(ready=N * 10))
        t = self.clock.t
        out = m.read16()
        self.assertFalse(out.any())
        self.assertFalse(m.raw.any(), "kayda eski kare yazilmaz")
        self.assertAlmostEqual(self.clock.t - t, m.READ_WAIT, delta=0.1)
        self.assertEqual(len(self.opened), 1)
        self.assertTrue(any("veri vermiyor" in x for x in self.logs))
        self.assertTrue(m.read16().any(), "yeni akis duyulur")

    def test_yarim_kalan_kare_de_asili_kalmaz(self):
        m = self.mic(Stream(ready=N - 1))
        m.read16()
        self.assertEqual(len(self.opened), 1)

    def test_olu_kalan_akis_seyrek_denenir_ama_dongu_hep_doner(self):
        m = self.mic(Stream())
        t = self.clock.t
        while self.clock.t - t < 60:
            before = self.clock.t
            m.read16()
            self.assertLess(self.clock.t - before, 4, "her cagri bekci sinirinin cok altinda doner")
        gaps = [b[0] - a[0] for a, b in zip(self.opened, self.opened[1:])]
        self.assertGreaterEqual(gaps[0], 4)
        self.assertTrue(all(g >= 15 for g in gaps[1:]), gaps)
        self.assertGreaterEqual(len(gaps), 3, "denemekten vazgecilmez")

    def test_kayitta_ucuncu_denemede_dahili_mikrofona_gecilir(self):
        m = self.mic(Stream(), recording=True)
        moved = []
        m.to_builtin = lambda why, kind: moved.append((self.clock.t, kind))
        t = self.clock.t
        while not moved and self.clock.t - t < 60:
            m.read16()
        self.assertEqual([k for _, k in moved], ["olu"])
        self.assertEqual(len(self.opened), 2)
        self.assertLess(moved[0][0] - t, 20)

    def test_gercek_saatle_de_doner(self):
        """Sahte saat yok: okuma ayri is parcaciginda, sinir icinde bitmezse test duser."""
        import time
        got = []

        def run():
            try:
                REAL(Stream(), N, 0.2, time.monotonic, time.sleep)
            except listener.StreamSilent:
                got.append(1)
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(3)
        self.assertEqual(got, [1])


REAL = listener.read_frames if listener else None


if __name__ == "__main__":
    unittest.main()
