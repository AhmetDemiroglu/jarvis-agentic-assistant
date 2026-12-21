"""Uzun yokluk: hangi durumda bildirilir, hangisinde susulur. Sinyaller sahtedir (kamera ve model yok)."""
import os
import sys
import tempfile
import time
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


def at(hour):
    return time.mktime((2026, 12, 21, hour, 0, 0, 0, 0, -1))


class Decide(unittest.TestCase):
    def setUp(self):
        from jarvis import absence
        self.a = absence
        self.c = {"idle_notice_minutes": 120, "quiet_from": 23, "quiet_to": 8}

    def test_gunduz_uzun_yoklukta_bildirir(self):
        self.assertEqual(self.a.decide(3 * 3600, self.c, now=at(15)), (True, ""))

    def test_kisa_yoklukta_ve_gece_susar(self):
        self.assertFalse(self.a.decide(90 * 60, self.c, now=at(15))[0])
        self.assertFalse(self.a.decide(3 * 3600, self.c, now=at(1))[0])
        self.assertFalse(self.a.decide(4 * 3600, self.c, now=at(9))[0])     # 05'te baslayan yokluk: uyku

    def test_kullanicinin_orada_oldugunu_gosteren_iz_varsa_susar(self):
        for kw in ({"held": True}, {"meeting_on": True}, {"away_on": True}, {"seen": "kamera"}):
            self.assertFalse(self.a.decide(3 * 3600, self.c, now=at(15), **kw)[0], kw)
        self.assertFalse(self.a.decide(None, self.c, now=at(15))[0])


class Tick(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="jarvis-test-absence-")
        os.makedirs(os.path.join(self.home, "state"))
        p = mock.patch.dict(os.environ, {"JARVIS_HOME": self.home, "JARVIS_NOTIFY": "file"})
        p.start()
        self.addCleanup(p.stop)
        import importlib
        from jarvis import absence, core
        importlib.reload(core)
        self.core, self.a = core, importlib.reload(absence)

    def run_at(self, idle):
        with mock.patch.object(self.a, "idle_seconds", return_value=idle), \
             mock.patch.object(self.a, "display_held", return_value=False), \
             mock.patch.object(self.a, "decide", return_value=(idle >= 7200, "")), \
             mock.patch.object(self.a, "notice_text", return_value="Seni 2 saattir bilgisayar başında görmedim"):
            return self.a.tick()

    def sent(self):
        return self.core.read_jsonl(self.core.p("state", "outbox.jsonl"))

    def test_ayni_yokluk_icin_tek_bildirim_donunce_sifirlanir(self):
        self.assertIsNone(self.run_at(3600))
        self.assertIsNotNone(self.run_at(7300))
        self.assertIsNone(self.run_at(7360))        # ayni yokluk
        self.assertEqual(len(self.sent()), 1)
        self.assertIsNone(self.run_at(10))          # dondu
        self.assertIsNotNone(self.run_at(7300))     # yeni yokluk
        self.assertEqual(len(self.sent()), 2)


if __name__ == "__main__":
    unittest.main()
