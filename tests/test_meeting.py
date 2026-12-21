"""Toplanti modu: ac/kapa sozleri, konusma parcasi secimi, dokum ve yanki ayiklama. Ses tanima sahtedir."""
import array
import math
import os
import shutil
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
HOME = tempfile.mkdtemp(prefix="jarvis-test-meeting-")
os.environ["JARVIS_HOME"] = HOME
from jarvis import core, meeting  # noqa: E402


def setUpModule():
    """Gecici klasor her test modulunun basinda yeniden kurulur. Baska bir test JARVIS_HOME'u sildiginde (test_guard
    siliyor) bu testler GERCEK ~/.jarvis klasorunde calisiyordu: gercek toplanti kayitlari siliniyor, gercek hatirlatma
    listesine deneme kaydi ekleniyordu (21 Aralik'ta fark edildi). Artik ortam burada kurulur ve asagida dogrulanir."""
    os.environ["JARVIS_HOME"] = HOME
    os.environ["JARVIS_NOTIFY"] = "file"


def tearDownModule():
    os.environ.pop("JARVIS_HOME", None)
    os.environ.pop("JARVIS_NOTIFY", None)
    shutil.rmtree(HOME, ignore_errors=True)


def wipe():
    """Yalniz gecici klasorun icindeki toplanti kayitlarini siler. Gercek klasore asla dokunmaz."""
    root = os.path.realpath(meeting.root())
    assert root.startswith(os.path.realpath(HOME) + os.sep), "test gercek klasorde calisiyor: %s" % root
    shutil.rmtree(root, ignore_errors=True)


def tone(seconds, amp=6000):
    return array.array("h", (int(amp * math.sin(i * 0.3)) for i in range(int(seconds * meeting.RATE))))


def quiet(seconds):
    return array.array("h", [0] * int(seconds * meeting.RATE))


def make(mid, mic, sys_parts):
    assert os.path.realpath(meeting.root()).startswith(os.path.realpath(HOME) + os.sep), "test gercek klasorde calisiyor"
    d = os.path.join(meeting.root(), mid)
    os.makedirs(d, exist_ok=True)
    parts = []
    for i, (t0, a) in enumerate(sys_parts):
        name = "sys-%02d.pcm" % (i + 1)
        with open(os.path.join(d, name), "wb") as f:
            f.write(a.tobytes())
        parts.append({"file": name, "t0": 1000.0 + t0})
    with open(os.path.join(d, "mic.pcm"), "wb") as f:
        f.write(mic.tobytes())
    core.write_json(os.path.join(d, "meta.json"), {"title": "", "started": 1000.0, "ended": 1060.0, "parts": parts})


class Intent(unittest.TestCase):
    def test_acma_sozleri(self):
        for t in ("toplantı moduna geç", "Kayıt moduna geç.", "toplantıyı kaydet", "görüşmeyi kayda al", "kaydı başlat", "not almaya başla"):
            self.assertEqual(meeting.voice_intent(t), "on", t)

    def test_kapama_sozleri(self):
        for t in ("toplantı bitti", "Toplantı modundan çık", "kaydı durdur", "kaydı kapat.", "görüşme bitti", "toplantıyı bitir"):
            self.assertEqual(meeting.voice_intent(t), "off", t)

    def test_adi_yanlis_taninan_kapatma_sozu_de_kabul_edilir(self):
        for t in ("Jarvis, toplantı bitti.", "Servis toplantıyı bitir.", "Çarvis kaydı kapat", "Hey Jarvis toplantıyı bitir"):
            self.assertTrue(meeting.off_command(t), t)
        for t in ("Toplantıyı bitir.", "Servis ekibi toplantıyı bitirince haber versin diye bekliyoruz", "Servis ne zaman gelecek?",
                  "Yarın toplantı bitti mi diye sor"):
            self.assertFalse(meeting.off_command(t), t)

    def test_baska_soz_mod_degistirmez(self):
        for t in ("yarınki toplantı saat kaçta", "toplantı notlarını göster", "bugün hava nasıl", "", "not al yarın örnek firmayı ara",
                  "dün toplantı bitti mi diye sormuştum ama cevap gelmedi sen bir bak bakalım"):
            self.assertIsNone(meeting.voice_intent(t), t)


class Window(unittest.TestCase):
    def test_duraklamada_keser(self):
        en = [0] * 5 + [500] * 20 + [0] * 12 + [500] * 10
        self.assertEqual(meeting.next_window(en, 120, False), (2, 27, 33))   # konusma 25. dilimde biter, 0,2 sn pay kalir

    def test_konusma_surerken_bekler_son_cagrida_alir(self):
        en = [0] * 5 + [500] * 20
        self.assertIsNone(meeting.next_window(en, 120, False))
        self.assertEqual(meeting.next_window(en, 120, True), (2, 25, 25))

    def test_sessizlik_tuketilir_ve_cok_kisa_ses_atilir(self):
        self.assertEqual(meeting.next_window([0] * 50, 120, False), (0, 0, 40))
        self.assertEqual(meeting.next_window([0] * 5 + [500] * 2 + [0] * 20, 120, False)[:2], (0, 0))

    def test_uzun_konusma_28_saniyede_bolunur(self):
        s, e, used = meeting.next_window([500] * 400, 120, False)
        self.assertTrue(s == 0 and 220 <= e <= 280 and used == e)


class Transcript(unittest.TestCase):
    def tearDown(self):
        wipe()

    def test_iki_iz_zaman_sirasiyla_ve_konusmaciyla_yazilir(self):
        make("m1", quiet(1) + tone(3) + quiet(20), [(0.0, quiet(8) + tone(4) + quiet(5))])
        said = iter(["Örnek sipariş yarın teslim edilecek.", "Deneme kaydı benden."])     # once karsi taraf dokulur
        n = meeting.transcribe_pending("m1", final=True, stt_fn=lambda a, lang: next(said))
        rows = meeting.lines("m1")
        self.assertEqual(n, 2)
        self.assertEqual([(r["who"], r["text"]) for r in rows], [("ben", "Deneme kaydı benden."), ("karsi", "Örnek sipariş yarın teslim edilecek.")])
        self.assertTrue(0.5 <= rows[0]["t"] <= 1.1 and 7.5 <= rows[1]["t"] <= 8.1)
        self.assertIn("[00:00] Ben: Deneme kaydı benden.", meeting.text("m1"))       # karsi taraf var: mikrofon kullanicidir
        self.assertEqual(meeting.transcribe_pending("m1", final=True, stt_fn=lambda a, lang: "tekrar"), 0)   # ayni ses iki kez dokulmez

    def test_parca_kayit_baslangicina_gore_kaydirilir(self):
        make("m2", quiet(30), [(20.0, quiet(1) + tone(3) + quiet(3))])
        meeting.transcribe_pending("m2", final=True, stt_fn=lambda a, lang: "Geç başlayan parça.")
        self.assertTrue(20.5 <= meeting.lines("m2")[0]["t"] <= 21.1)

    def test_hoparlorden_mikrofona_giren_karsi_taraf_ben_diye_yazilmaz(self):
        make("m3", quiet(2) + tone(4, 3000) + quiet(10), [(0.0, quiet(2) + tone(4) + quiet(10))])
        meeting.transcribe_pending("m3", final=True, stt_fn=lambda a, lang: "Teslim tarihini cuma yapalım.")
        self.assertEqual([r["who"] for r in meeting.lines("m3")], ["karsi"])

    def test_kulaklikta_ayni_anda_soylenen_farkli_soz_kalir_ve_kapatma_sozu_calisir(self):
        make("m3b", quiet(2) + tone(4, 3000) + quiet(10), [(0.0, quiet(2) + tone(4) + quiet(10))])
        said = iter(["Teslim tarihini cuma yapalım.", "Bence salı daha uygun olur."])
        meeting.transcribe_pending("m3b", final=True, stt_fn=lambda a, lang: next(said))
        self.assertEqual([r["who"] for r in meeting.lines("m3b")], ["karsi", "ben"])
        make("m3c", quiet(2) + tone(4, 3000) + quiet(10), [(0.0, quiet(2) + tone(4) + quiet(10))])
        said = iter(["Teslim tarihini cuma yapalım.", "Jarvis, toplantı bitti."])
        self.assertEqual(meeting.transcribe_pending("m3c", final=True, stt_fn=lambda a, lang: next(said)), -1)

    def test_hoparlorden_gelen_kapatma_sozu_kaydi_kapatmaz(self):
        make("m3d", quiet(2) + tone(4, 3000) + quiet(10), [(0.0, quiet(2) + tone(4) + quiet(10))])
        self.assertEqual(meeting.transcribe_pending("m3d", final=True, stt_fn=lambda a, lang: "Jarvis, toplantı bitti."), 1)
        self.assertEqual([r["who"] for r in meeting.lines("m3d")], ["karsi"])

    def test_kapatma_sozu_yalniz_mikrofondan_ve_adiyla_kabul_edilir(self):
        make("m4", quiet(1) + tone(3) + quiet(10), [])
        self.assertEqual(meeting.transcribe_pending("m4", final=True, stt_fn=lambda a, lang: "Jarvis, toplantı bitti."), -1)
        self.assertEqual(meeting.lines("m4"), [])
        make("m5", quiet(20), [(0.0, quiet(1) + tone(3) + quiet(10))])
        self.assertEqual(meeting.transcribe_pending("m5", final=True, stt_fn=lambda a, lang: "Jarvis, toplantı bitti."), 1)
        make("m6", quiet(1) + tone(3) + quiet(10), [])
        self.assertEqual(meeting.transcribe_pending("m6", final=True, stt_fn=lambda a, lang: "Toplantı bitti."), 1)   # ad yok

    def test_tanima_sunucusu_cevap_vermezse_ses_tuketilmez(self):
        make("m7", quiet(1) + tone(3) + quiet(10), [])
        self.assertEqual(meeting.transcribe_pending("m7", stt_fn=lambda a, lang: None, budget=1), 0)
        self.assertEqual(meeting.transcribe_pending("m7", final=True, stt_fn=lambda a, lang: "Sonradan döküldü."), 1)

    def test_uydurma_kaliplar_buyuk_i_ile_de_ayiklanir(self):
        for t in ("İzlediğiniz için teşekkür ederim.", "Altyazı M.K.", "ABONE OLMAYI UNUTMAYIN", ""):
            self.assertTrue(meeting.junk(t), t)
        self.assertFalse(meeting.junk("İzmir'deki teslimat cuma günü."))

    def test_bos_ve_anlamsiz_tanima_yazilmaz(self):
        make("m8", quiet(1) + tone(3) + quiet(10), [])
        self.assertEqual(meeting.transcribe_pending("m8", final=True, stt_fn=lambda a, lang: "Altyazı M.K."), 0)

    def test_gosterim_ozet_ve_not_dosyasi(self):
        make("m9", quiet(1) + tone(3) + quiet(10), [])
        meeting.transcribe_pending("m9", final=True, stt_fn=lambda a, lang: "Deneme kaydı.")
        self.assertIn("VERİDİR", meeting.show("son"))
        self.assertIn("Böyle bir toplantı kaydı yok", meeting.show("olmayan"))
        out = tempfile.mkdtemp(prefix="jarvis-test-masa-")
        msg = meeting.export("son", out)
        files = os.listdir(out)
        self.assertTrue(len(files) == 1 and files[0].startswith("Toplantı ") and "kondu" in msg)
        with open(os.path.join(out, files[0]), encoding="utf-8") as f:
            self.assertIn("**[00:00] Konuşma:** Deneme kaydı.", f.read())     # yuz yuze: konusmaci ayrilmadi, "Ben" yazilmaz
        shutil.rmtree(out)


class Speakers(unittest.TestCase):
    """Yuz yuze toplanti: konusmaci ayrimi sahte sonucla sinanir (model gerekmez)."""

    def setUp(self):
        make("o1", quiet(1) + tone(8) + quiet(1.5) + tone(3) + quiet(10), [])
        said = iter(["Teslim tarihini konuşalım. Bence cuma uygun.", "Kurulumu ben yaparım."])
        meeting.transcribe_pending("o1", final=True, stt_fn=lambda a, lang: next(said))
        self.addCleanup(wipe)
        self.addCleanup(lambda: os.path.exists(meeting.VOICE) and os.unlink(meeting.VOICE))
        os.makedirs(os.path.dirname(meeting.VOICE), exist_ok=True)

    def fake(self, emb0=(1.0, 0.0), emb1=(0.0, 1.0)):
        return lambda path: {"segments": [[1.0, 5.0, 0], [5.2, 9.0, 1], [10.5, 13.4, 1], [9.1, 9.5, 2]],
                             "speakers": {"0": {"dur": 4.0, "emb": list(emb0)}, "1": {"dur": 6.7, "emb": list(emb1)}, "2": {"dur": 0.4, "emb": []}}}

    def test_karisik_satir_bolunur_ve_kisiler_numaralanir(self):
        self.assertEqual(meeting.text("o1").count("Konuşma:"), 2)
        parts = iter(["Teslim tarihini konuşalım.", "Bence cuma uygun."])
        n = meeting.label_speakers("o1", run=self.fake(), stt_fn=lambda a, lang: next(parts))
        self.assertEqual(n, 2)       # 0,4 saniyelik sahte ucuncu konusmaci sayilmaz
        self.assertEqual([(r["spk"], r["text"]) for r in meeting.lines("o1")],
                         [("1", "Teslim tarihini konuşalım."), ("2", "Bence cuma uygun."), ("2", "Kurulumu ben yaparım.")])
        self.assertIn("Kişi 2: Kurulumu ben yaparım.", meeting.text("o1"))
        self.assertTrue(os.path.exists(os.path.join(meeting.root(), "o1", "transcript.ham.jsonl")))

    def test_kaydi_kapatan_soz_kullaniciyi_tanitir_ve_ses_izi_saklanir(self):
        m = meeting.meta("o1")
        m["off_at"] = [11.0, 12.5]
        meeting._save_meta("o1", m)
        meeting.label_speakers("o1", run=self.fake(), stt_fn=lambda a, lang: "Parça.")
        self.assertEqual([r["spk"] for r in meeting.lines("o1")], ["1", "ben", "ben"])
        self.assertEqual(core.read_json(meeting.VOICE)["emb"], [0.0, 1.0])

    def test_kayitli_ses_izi_sonraki_toplantida_kullaniciyi_bulur_benzemeyeni_bulmaz(self):
        core.write_json(meeting.VOICE, {"emb": [0.9, 0.1]})
        meeting.label_speakers("o1", run=self.fake(), stt_fn=lambda a, lang: "Parça.")
        self.assertEqual([r["spk"] for r in meeting.lines("o1")], ["ben", "1", "1"])

    def test_ses_izi_benzemiyorsa_kimse_ben_olmaz(self):
        core.write_json(meeting.VOICE, {"emb": [0.6, 0.6]})
        meeting.label_speakers("o1", run=self.fake(emb0=(1.0, -1.0), emb1=(-1.0, 1.0)), stt_fn=lambda a, lang: "Parça.")
        self.assertNotIn("ben", [r["spk"] for r in meeting.lines("o1")])

    def test_ayrim_yapilamazsa_dokum_oldugu_gibi_kalir(self):
        self.assertEqual(meeting.label_speakers("o1", run=lambda path: None), 0)
        self.assertEqual(meeting.text("o1").count("Konuşma:"), 2)


class SecondPass(unittest.TestCase):
    """Kayit sonu ikinci gecis: butun konusma baglamiyla yeniden dokulur, canli dokum saklanir."""

    def setUp(self):
        make("p1", quiet(1) + tone(6) + quiet(4) + tone(3) + quiet(6), [(0.0, quiet(12) + tone(4) + quiet(4))])
        said = iter(["Örnek sipariş.", "Kusura korkmayın.", "Tamam."])
        meeting.transcribe_pending("p1", final=True, stt_fn=lambda a, lang: next(said))
        self.addCleanup(wipe)

    def test_butun_dokum_canlinin_yerini_alir_ve_sessiz_yerdeki_metin_atilir(self):
        calls = []

        def long_fn(a, lang, prompt):
            calls.append(prompt)
            if len(calls) == 1:      # karsi taraf izi
                return [(12.0, 16.0, "Örnek sipariş cuma teslim edilecek."), (17.0, 19.0, "Altyazı M.K.")]
            return [(1.0, 7.0, "Kusura bakmayın, hat koptu."), (7.5, 10.5, "İzlediğiniz için teşekkür ederim."),
                    (11.0, 14.0, "Tamam, dinliyorum.")]
        self.assertEqual(meeting.retranscribe("p1", long_fn=long_fn), 3)
        rows = meeting.lines("p1")
        self.assertEqual([(r["who"], r["text"]) for r in rows],
                         [("ben", "Kusura bakmayın, hat koptu."), ("ben", "Tamam, dinliyorum."), ("karsi", "Örnek sipariş cuma teslim edilecek.")])
        self.assertTrue(os.path.exists(os.path.join(meeting.root(), "p1", "transcript.canli.jsonl")))

    def test_kelime_ortasindan_bolunen_parcalar_cumleye_birlesir(self):
        segs = [(0.0, 2.0, " Dün nasıl beraber uyuduk üç"), (2.0, 3.0, "ümüz?"), (3.1, 4.0, " Değil mi?"), (4.2, 5.0, " Çek"),
                (5.0, 5.6, "iyorum."), (9.0, 10.0, " Tamam")]
        self.assertEqual(meeting.sentences(segs), [(0.0, 3.0, "Dün nasıl beraber uyuduk üçümüz?"), (3.1, 4.0, "Değil mi?"),
                                                   (4.2, 5.6, "Çekiyorum."), (9.0, 10.0, "Tamam")])

    def test_ikinci_gecis_basarisizsa_canli_dokum_kalir(self):
        before = meeting.text("p1")
        self.assertEqual(meeting.retranscribe("p1", long_fn=lambda a, lang, prompt: None), -1)
        self.assertEqual(meeting.text("p1"), before)

    def test_kapatma_sozu_ikinci_geciste_de_dokume_girmez(self):
        fn = lambda a, lang, prompt: [(1.0, 7.0, "Teslimi konuşalım."), (11.0, 14.0, "Jarvis, toplantı bitti.")] if len(a) else []   # noqa: E731
        make("p2", quiet(1) + tone(6) + quiet(4) + tone(3) + quiet(6), [])
        meeting.transcribe_pending("p2", final=True, stt_fn=lambda a, lang: "x y z")
        self.assertEqual(meeting.retranscribe("p2", long_fn=fn), 1)
        self.assertEqual(meeting.meta("p2").get("off_at"), [11.0, 14.0])


class Actions(unittest.TestCase):
    SUMM = ("Teslim tarihi görüşmesi\n**Özet:** Kısa özet.\n**Kararlar:**\n- Teslim cuma\n**Yapılacaklar:**\n"
            "- Deniz: rapor ekranını kontrol et\n- Kurulumu salı başlat\n**Açık kalanlar:**\n- Bütçe belli değil")

    def setUp(self):
        make("a1", quiet(5), [])
        self.addCleanup(wipe)

    def test_yalniz_yapilacaklar_bolumu_alinir(self):
        self.assertEqual(meeting.parse_actions(self.SUMM), ["Deniz: rapor ekranını kontrol et", "Kurulumu salı başlat"])
        self.assertEqual(meeting.parse_actions("Başlık\n**Özet:** Yapılacak yok."), [])

    def test_secilen_isler_hatirlatmaya_doner(self):
        from jarvis import schedule
        m = meeting.meta("a1")
        m.update({"title": "Deneme", "actions": meeting.parse_actions(self.SUMM)})
        meeting._save_meta("a1", m)
        self.assertIn("2. Kurulumu salı başlat", meeting.actions_text("son"))
        code, msg = meeting.remind("son", "2", "+90m")
        self.assertEqual(code, 0, msg)
        self.assertIn("Deneme: Kurulumu salı başlat", schedule.listing())
        self.assertNotIn("rapor ekranını", schedule.listing())
        self.assertEqual(meeting.remind("son", "5", "+90m")[0], 2)
        self.assertEqual(meeting.remind("son", "bir", "+90m")[0], 2)
        self.assertEqual(meeting.remind("son", "hepsi", "anlamsiz")[0], 2)


class State(unittest.TestCase):
    def test_dinleyici_yokken_kayit_basladi_denmez(self):
        self.assertIn("başlamadı", meeting.turn_on("deneme"))
        self.assertFalse(meeting.is_on())
        self.assertIn("yok", meeting.turn_off())


if __name__ == "__main__":
    unittest.main()
