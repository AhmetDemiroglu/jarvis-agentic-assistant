"""Dinleyicinin modelsiz kurallari: uyku sozu, uydurma tekrar. Ses ortami gerekir (numpy, sounddevice)."""
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "voice"))
try:
    import listener
except Exception:      # sistem Python'unda ses paketleri yok: .venv ile kosulur
    listener = None


@unittest.skipIf(listener is None, "ses ortami yok: .venv/bin/python -m unittest tests.test_voice_rules")
class Rules(unittest.TestCase):
    def test_kisa_uyku_sozleri(self):
        for t in ("uyu", "Tamam, uyuyabilirsin.", "uykuya geçebilirsin", "kapanabilirsin", "sus", "iyi geceler"):
            self.assertTrue(listener.is_sleep(t), t)

    def test_uzun_cumlenin_sonundaki_uyku_sozu_uygulanir(self):
        self.assertTrue(listener.is_sleep("Kestiğim zaman beni, tamam süper, sorun yok yani, tamam uyuyabilirsin, uyu."))
        self.assertTrue(listener.is_sleep("Bu kadar yeter bugünlük, başka sorum yok, uykuya geçebilirsin"))

    def test_cumle_ortasindaki_uyku_sozu_uygulanmaz(self):
        for t in ("Dün gece çok az uyudum o yüzden bugün toplantıları öğleden sonraya alalım mı sence",
                  "Bebek uyu diyince hemen uyumuyor ne yapmam lazım bu konuda bir fikrin var mı",
                  "Bilgisayarı kapatmadan önce maillerime bakar mısın"):
            self.assertFalse(listener.is_sleep(t), t)

    def test_ayni_cumlenin_tekrari_uydurma_sayilir(self):
        self.assertTrue(listener.looped("Jarvis, bu arada. Jarvis, bu arada. Jarvis, bu arada. Jarvis, bu arada. Jarvis, bu arada."))
        self.assertFalse(listener.looped("Jarvis, bu arada. Maillerime bakar mısın?"))
        self.assertFalse(listener.looped("Evet. Evet."))


if __name__ == "__main__":
    unittest.main()
