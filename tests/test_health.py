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


if __name__ == "__main__":
    unittest.main()
