"""Sessiz mod: ac/kapa sozleri, mesaj onceligi, yazisma alaninin yalniz bu modda acik olmasi."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
HOME = tempfile.mkdtemp(prefix="jarvis-test-quiet-")


class Quiet(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="jarvis-test-quiet-")
        os.makedirs(os.path.join(self.home, "state"))
        p = mock.patch.dict(os.environ, {"JARVIS_HOME": self.home})
        p.start()
        self.addCleanup(p.stop)
        import importlib
        from jarvis import core, quiet
        importlib.reload(core)
        self.quiet = importlib.reload(quiet)

    def test_sozler(self):
        q = self.quiet
        for t in ("sessiz moda geç", "Sessiz modu aç.", "rahatsız etme moduna geç", "beni rahatsız etme", "sessize al"):
            self.assertEqual(q.voice_intent(t), "on", t)
        for t in ("sessiz moddan çık", "sessiz modu kapat", "artık konuşabilirsin", "normal moda dön"):
            self.assertEqual(q.voice_intent(t), "off", t)
        for t in ("sessiz bir kafe öner", "telefonu sessize aldım mı", "", "toplantı moduna geç"):
            self.assertIsNone(q.voice_intent(t), t)

    def test_durum_kalicidir_ve_dogru_metin_doner(self):
        q = self.quiet
        self.assertFalse(q.is_on())
        self.assertIn("açık", q.set_on(True))
        self.assertTrue(q.is_on())
        self.assertIn("zaten", q.set_on(True))
        self.assertIn("kapandı", q.set_on(False))

    def test_yalniz_acil_mesaj_sesli_gelir(self):
        q = self.quiet
        self.assertTrue(q.is_urgent("approval"))
        self.assertTrue(q.is_urgent("cc", urgent=True))
        self.assertTrue(q.is_urgent("cc", "Oturum durdu\nSORU: Devam edeyim mi?"))
        self.assertFalse(q.is_urgent("away", "Saatlik kontrol"))
        self.assertFalse(q.is_urgent("meeting", "Toplantı kaydı hazır"))

    def test_yazisma_alani_yalniz_sessiz_modda_mesaj_alir(self):
        q = self.quiet
        ok, why = q.chat_push("Deneme mesajı")
        self.assertFalse(ok)
        self.assertEqual(q.chat_take(), [])
        q.set_on(True)
        self.assertEqual(q.chat_push("  Deneme   mesajı ")[0], True)
        self.assertFalse(q.chat_push("x" * 1300)[0])
        self.assertEqual(q.chat_take(), ["Deneme mesajı"])
        self.assertEqual(q.chat_take(), [])
        q.chat_add("jarvis", "Deneme cevabı")
        self.assertEqual([(r["who"], r["text"]) for r in q.chat_rows()], [("ben", "Deneme mesajı"), ("jarvis", "Deneme cevabı")])

    def test_bekletilen_mesaj_mod_kapaninca_kuyruga_doner(self):
        q = self.quiet
        from jarvis import core, notify
        q.set_on(True)
        q.hold({"ts": "x", "kind": "away", "text": "[JARVIS] Deneme", "urgent": False})
        self.assertIn("1 mesaj", q.set_on(False))
        self.assertEqual(len(core.read_jsonl(core.p("state", notify.QUEUE))), 1)


if __name__ == "__main__":
    unittest.main()
