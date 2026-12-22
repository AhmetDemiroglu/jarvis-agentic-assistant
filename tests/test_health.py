"""Saglik kontrolu: kalici sorun bir kez bildirilir, duzelince bir kez haber verilir, her sey yolundayken mesaj gelmez."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))


class Health(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="jarvis-test-health-")
        os.makedirs(os.path.join(self.home, "state"))
        p = mock.patch.dict(os.environ, {"JARVIS_HOME": self.home, "JARVIS_NOTIFY": "file"})
        p.start()
        self.addCleanup(p.stop)
        import importlib
        from jarvis import core, health
        importlib.reload(core)
        self.core, self.health = core, importlib.reload(health)

    def sent(self):
        return [r["text"] for r in self.core.read_jsonl(self.core.p("state", "outbox.jsonl"))]

    def run_with(self, rows):
        with mock.patch.object(self.health, "checks", return_value=rows):
            return self.health.tick(repair=getattr(self, "repair", {}))

    def test_sorun_iki_kontrolde_surerse_bir_kez_bildirilir(self):
        bad = [("mic", "Mikrofon", False, "Mikrofon açılamadı."), ("disk", "Önbellek klasörü", True, "")]
        self.assertEqual(self.run_with(bad), (0, 0))        # tek seferlik takilma bildirilmez
        self.assertEqual(self.run_with(bad), (1, 0))
        self.assertEqual(self.run_with(bad), (0, 0))        # ayni sorun yeniden yazilmaz
        self.assertEqual(len(self.sent()), 1)
        self.assertIn("Mikrofon", self.sent()[0])

    def test_duzelince_bir_kez_haber_verir_ve_sorunsuzken_susar(self):
        bad = [("mic", "Mikrofon", False, "Mikrofon açılamadı.")]
        good = [("mic", "Mikrofon", True, "")]
        self.assertEqual(self.run_with(good), (0, 0))
        self.assertEqual(self.sent(), [])
        self.run_with(bad)
        self.run_with(bad)
        self.assertEqual(self.run_with(good), (0, 1))
        self.assertEqual(self.run_with(good), (0, 0))
        self.assertIn("Düzeldi: Mikrofon", self.sent()[-1])

    def test_once_kendisi_onarir_tutarsa_mesaj_atmaz(self):
        calls = []
        self.repair = {"mic": lambda: calls.append(1) or "ses dinleyiciyi yeniden başlattım"}
        bad, good = [("mic", "Mikrofon", False, "Mikrofon açılamadı.")], [("mic", "Mikrofon", True, "")]
        self.run_with(bad)
        self.assertEqual(self.run_with(bad), (0, 0))        # ikinci kontrolde onarim denenir, mesaj yok
        self.assertEqual(calls, [1])
        self.assertEqual(self.run_with(good), (0, 0))       # tuttu: kullaniciya yazilmaz
        self.assertEqual(self.sent(), [])

    def test_onarim_tutmazsa_ne_denedigini_soyleyerek_bir_kez_bildirir(self):
        calls = []
        self.repair = {"mic": lambda: calls.append(1) or "ses dinleyiciyi yeniden başlattım"}
        bad, good = [("mic", "Mikrofon", False, "Mikrofon açılamadı.")], [("mic", "Mikrofon", True, "")]
        for _ in range(3):
            self.assertEqual(self.run_with(bad), (0, 0))
        self.assertEqual(self.run_with(bad), (1, 0))
        self.assertEqual(self.run_with(bad), (0, 0))
        self.assertEqual(calls, [1])                        # ayni ariza icin bir kez denenir
        self.assertIn("Denedim: ses dinleyiciyi yeniden başlattım, düzelmedi.", self.sent()[0])
        self.assertEqual(self.run_with(good), (0, 1))
        self.assertIn("bildirmiştim", self.sent()[-1])

    def test_kamera_baska_uygulamadayken_yarim_saat_beklenir(self):
        self.repair = {}
        bad = [("camera", "Kamera", False, "Kamera açılamıyor.")]
        for _ in range(5):
            self.assertEqual(self.run_with(bad), (0, 0))
        self.assertEqual(self.run_with(bad), (1, 0))

    def test_gidip_gelen_ariza_alti_saat_icinde_yeniden_yazilmaz(self):
        self.repair = {}
        bad, good = [("mic", "Mikrofon", False, "Mikrofon açılamadı.")], [("mic", "Mikrofon", True, "")]
        self.run_with(bad)
        self.assertEqual(self.run_with(bad), (1, 0))
        self.assertEqual(self.run_with(good), (0, 1))
        for _ in range(3):                                   # ayni ariza uc kez daha gidip gelir
            self.run_with(bad)
            self.assertEqual(self.run_with(bad), (0, 0))
            self.assertEqual(self.run_with(good), (0, 0))
        self.assertEqual(len(self.sent()), 2)                # bir uyari, bir duzeldi: baska mesaj yok

    def test_susturulan_ariza_kalici_olursa_sure_dolunca_bildirilir(self):
        # Gidip gelen ariza susturulur. Sonra kalici olursa susma suresi (6 saat) dolunca yine de haber verilmeli:
        # onceden susturulan ariza bir daha hic bildirilmiyordu.
        self.repair = {}
        bad, good = [("mic", "Mikrofon", False, "Mikrofon açılamadı.")], [("mic", "Mikrofon", True, "")]
        self.run_with(bad)
        self.assertEqual(self.run_with(bad), (1, 0))
        self.assertEqual(self.run_with(good), (0, 1))
        self.run_with(bad)
        self.assertEqual(self.run_with(bad), (0, 0))         # yeniden bozuldu: susturuldu
        st = self.core.read_json(self.health.STATE)
        st["last"]["mic"] = st["last"]["mic"] - self.health.AGAIN - 60      # alti saat gecti, ariza suruyor
        self.core.write_json(self.health.STATE, st)
        self.assertEqual(self.run_with(bad), (1, 0))
        self.assertEqual(self.run_with(bad), (0, 0))         # ayni ariza icin her kontrolde yeniden yazilmaz

    def test_onarim_yalniz_jarvisin_kendi_surecini_hedefler(self):
        import re
        pat = self.health._proc_pattern("listener.py")
        mine = "/opt/python/Python.app/Contents/MacOS/Python %s" % os.path.join(self.core.REPO, "voice", "listener.py")
        self.assertTrue(re.search(pat, mine))
        self.assertTrue(re.search(pat, mine.replace("MacOS/Python", "bin/python3.11")))
        for other in ("vim voice/listener.py", "claude -p voice/listener.py dosyasini duzelt",
                      "/usr/bin/python3 /baska/yer/voice/listener.py", mine + " --deneme"):
            self.assertFalse(re.search(pat, other), other)

    def test_kaldirilan_kontrolun_eski_uyarisi_duzeldi_diye_yazilmaz(self):
        self.core.write_json(self.health.STATE, {"told": {"duplex": 1.0}, "fails": {"duplex": 8}})
        self.assertEqual(self.run_with([("barge", "Söz kesme: sesle (kulaklık)", True, "")]), (0, 0))
        self.assertEqual(self.sent(), [])
        self.assertEqual(self.core.read_json(self.health.STATE)["told"], {})

    def test_soz_kesme_hicbir_durumda_ariza_sayilmaz(self):
        os.makedirs(self.core.p("state"), exist_ok=True)
        import time
        for vh in ({"ok": True, "duplex": False, "barge": "yazilim"}, {"ok": True, "duplex": False, "barge": "kisayol"},
                   {"ok": True, "duplex": True, "barge": "sistem"}, {"ok": True, "duplex": False}):
            self.core.write_json(self.core.p("state", "voice-health.json"), vh)
            self.core.write_json(self.core.p("state", "voice.json"), {"ts": time.time(), "state": "idle"})
            self.core.write_json(self.core.p("config.json"), {"voice": {"enabled": True, "duplex": True}})
            rows = [r for r in self.health.checks() if r[0] in ("barge", "duplex")]
            self.assertEqual([(r[0], r[2]) for r in rows], [("barge", True)], vh)


if __name__ == "__main__":
    unittest.main()
