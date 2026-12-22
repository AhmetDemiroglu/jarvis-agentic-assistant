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

    def test_ad_seslenme_konumundaysa_uyandirir(self):
        for t in ("Jarvis, bugün ne var?", "Hey Jarvis maillerime bak", "Carvis hava nasıl", "Cervis, durum ne?", "Caviz saat kaç",
                  "Ceviz, bugün ne var?", "Tamam Jarvis, şunu not al", "Peki o zaman Jarvis kota ne kadar",
                  "Maillerime bakar mısın Jarvis", "Ne izleyeceğim? Jarvis'in.", "Jarvis'in Deniz'e bir hikaye anlatsana.",
                  "Seri değil mi Jarvis. Jarvis neden uyumuyor?", "Bugün üç toplantı var. Jarvis dur, bir dakika, başka bir şey soracağım."):
            self.assertTrue(listener.is_named(t), t)

    def test_konusmanin_ortasinda_gecen_ad_uyandirmaz(self):
        # Televizyon, masal ve ev ici konusma yaziya dokulurken araya ad girebiliyor: seslenme degildir.
        for t in ("Şimdi size nasıl yapacağınızı göstereceğim. Jarvis, şeyleri yapabiliyorsunuz. Eğer bilmediğiniz bir şey varsa sorun.",
                  "Keşke senin gibi uyuyabilseydim Jarvis, kafam yastıktayken çok da haksız sayılmam.",
                  "Bunları da alıyorum. Ben alıyorum şöyle. Evet, Jarvis'in bu tipini çok seviyor.",
                  "Hoş geldiniz. Bir ağaca tırmandığını düşün. Bir ceviz aldığını düşün.",
                  "Oyuncak değilse? Bu başka bir şey. Jarvis falan oyun bu. Kartlı bir oyun. Şimdi oynayalım.",
                  "Yarın ceviz ağaçlarına doğru gideceğiz."):
            self.assertFalse(listener.is_named(t), t)
        self.assertTrue(listener.is_named("ortam sesi", peak=0.9))      # uyandirma modeli yine tek basina yeter

    def test_bir_sey_demedim_yanlis_uyanmayi_kapatir(self):
        for t in ("Bir şey demedim ben.", "Bir şey demedim, uyu sen.", "Hiçbir şey demedim", "Sana demedim.", "Yok, seninle konuşmuyorum"):
            self.assertTrue(listener.is_sleep(t), t)
        self.assertFalse(listener.is_sleep("Dün sana bir şey demedim mi bu toplantı hakkında neden hatırlatmadın peki"))

    def test_uzun_metin_cumle_ortasinda_kesilmez(self):
        text = "Birinci cümle burada biter. " * 60
        out = listener.cut_sentences(text, 400)
        self.assertLessEqual(len(out), 400 + 25)
        self.assertTrue(out.endswith("biter. Devamı telefonunda."), out[-60:])
        self.assertTrue(listener.cut_sentences(text, 400, tail="").endswith("biter."))
        self.assertEqual(listener.cut_sentences("Kısa metin.", 400), "Kısa metin.")

    def test_duyurudan_sonraki_cevap(self):
        import time
        self.assertIsNone(listener.offer_answer("evet"))                    # bekleyen duyuru yok
        listener.OFFER.update(detail="Üç dosya değişti. Testler geçti.", until=time.time() + 60, read=False)
        for t in ("Evet", "oku bakalım", "Tamam, anlat.", "özet geç", "tabii"):
            self.assertEqual(listener.offer_answer(t), "oku", t)
        for t in ("hayır", "gerek yok", "şimdi değil", "sonra bakarım", "Gerek yok. Teşekkürler."):
            self.assertEqual(listener.offer_answer(t), "gec", t)
        self.assertEqual(listener.offer_answer("hangi dosyalar değişti peki bu oturumda"), "soru")
        # "tamam" ile baslayan istek evet degildir: ozet yeniden okunmaz, istek beyne gider (22 Aralik kaydi)
        self.assertEqual(listener.offer_answer("Tamam oturuma sorunun çözüldüğünü iletir misin?"), "soru")
        listener.OFFER["read"] = True                                       # ozet bir kez okundu: bir daha okunmaz
        for t in ("tamam", "evet", "oku", "gerek yok"):
            self.assertEqual(listener.offer_answer(t), "soru", t)
        listener.OFFER["until"] = time.time() - 1
        self.assertIsNone(listener.offer_answer("evet"))                    # suresi gecen teklif sorulmamis sayilir

    def test_ayni_cumlenin_tekrari_uydurma_sayilir(self):
        self.assertTrue(listener.looped("Jarvis, bu arada. Jarvis, bu arada. Jarvis, bu arada. Jarvis, bu arada. Jarvis, bu arada."))
        self.assertFalse(listener.looped("Jarvis, bu arada. Maillerime bakar mısın?"))
        self.assertFalse(listener.looped("Evet. Evet."))


if __name__ == "__main__":
    unittest.main()
