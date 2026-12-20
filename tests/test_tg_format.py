"""Telegram bildirim bicimi: duz metin HTML'e cevrilir, ozel karakterler bozulmaz, kod kopyalanabilir olur."""
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from jarvis import channel  # noqa: E402


class TgFormat(unittest.TestCase):
    def test_baslik_etiket_madde_ve_kod(self):
        out = channel.tg_html("[JARVIS] Saatlik kontrol:\n- **Gmail:** yeni mail yok\nKime: a@b.com\nSORU: Devam edeyim mi?\n123456\n(Not.)")
        self.assertEqual(out.split("\n"), ["<b>Saatlik kontrol:</b>", "• <b>Gmail:</b> yeni mail yok", "<b>Kime:</b> a@b.com",
                                           "❓ <b>SORU: Devam edeyim mi?</b>", "<code>123456</code>", "<i>(Not.)</i>"])

    def test_ozel_karakterler_kacirilir(self):
        out = channel.tg_html("Baslik\na < b & c > d <b>sahte</b>")
        self.assertIn("a &lt; b &amp; c &gt; d &lt;b&gt;sahte&lt;/b&gt;", out)

    def test_cumle_icindeki_sayi_kod_sayilmaz_ve_uzun_etiket_kalinlasmaz(self):
        out = channel.tg_html("Baslik\nKod 123456 bu satirda.\nBu cok uzun bir cumle oldugu icin etiket sayilmamali degil mi: evet")
        self.assertNotIn("<code>", out)
        self.assertEqual(out.count("<b>"), 1)

    def test_parcalar_satirdan_bolunur(self):
        parts = channel._chunks("\n".join("satir %d" % i for i in range(2000)))
        self.assertTrue(len(parts) > 1 and all(len(p) <= 3500 for p in parts))
        self.assertEqual("\n".join(parts).count("satir"), 2000)


if __name__ == "__main__":
    unittest.main()
