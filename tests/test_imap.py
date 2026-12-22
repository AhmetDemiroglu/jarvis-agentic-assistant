"""Is kutularini IMAP ile okuma. Ag yok: sahte baglanti kullanilir."""
import os
import sys
import time
import unittest
from unittest import mock

from test_guard import Base, REPO

sys.path.insert(0, REPO)
from jarvis import away, cc, core, imap, mail  # noqa: E402

S4 = {"name": "Ornek", "from": "ben@ornek-is.com", "via": "smtp", "host": "mail.ornek-is.com", "port": 587, "user": "ben@ornek-is.com"}
OKUL = {"name": "Okul", "from": "ben@okul.example", "via": "smtp", "host": "smtp.okul.example", "port": 587, "user": "e1"}
M365 = {"name": "Bulut", "from": "ben@bulut.example", "via": "smtp", "host": "smtp.office365.com", "port": 587, "user": "ben@bulut.example"}

RAW = ("From: =?utf-8?q?M=C3=BC=C5=9Fteri?= <musteri@firma.com>\r\nReply-To: baska@firma.com\r\nTo: ben@ornek-is.com\r\n"
       "Subject: =?utf-8?q?Acil_sipari=C5=9F?=\r\nMessage-ID: <abc@firma.com>\r\nReferences: <ilk@firma.com>\r\nDate: Sun, 20 Dec 2026 10:00:00 +0300\r\nMIME-Version: 1.0\r\n"
       "Content-Type: multipart/mixed; boundary=b\r\n\r\n--b\r\nContent-Type: text/html; charset=utf-8\r\n\r\n"
       "<style>x{}</style><p>Merhaba&nbsp;Deniz</p><p>Yar\u0131n uygun mu?</p>\r\n--b\r\nContent-Type: application/pdf\r\n"
       "Content-Disposition: attachment; filename=teklif.pdf\r\n\r\nxx\r\n--b--\r\n").encode("utf-8")


class FakeBox:
    """uid 1 eski, uid 2 yeni."""
    def __init__(self):
        self.calls = []

    def uid(self, cmd, *a):
        self.calls.append((cmd,) + a)
        if cmd == "SEARCH":
            return "OK", [b"1 2"]
        if "INTERNALDATE" in a[1]:
            fmt = lambda ts: time.strftime("%d-", time.gmtime(ts)) + time.strftime("%b-%Y %H:%M:%S", time.gmtime(ts)) + " +0000"  # noqa: E731
            return "OK", [('%d (UID %d INTERNALDATE "%s")' % (i, i, fmt(time.time() - ago))).encode() for i, ago in ((1, 9000), (2, 60))]
        return "OK", [(b"2 (UID 2 FLAGS () BODY[]<0> {%d}" % len(RAW), RAW), b")"]

    def logout(self):
        pass


class Reading(unittest.TestCase):
    def setUp(self):
        self.box = FakeBox()
        for target, name, val in ((mail, "boxes", lambda: [S4, OKUL, M365]), (mail, "has_secret", lambda a: True),
                                  (mail, "_when_conf", lambda: {}),
                                  (imap, "_connect", lambda row: self.box)):
            p = mock.patch.object(target, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_parola_yalniz_ayni_kurumun_sunucusuna_gider(self):
        self.assertEqual(imap.imap_host(S4), "mail.ornek-is.com")
        self.assertEqual(imap.imap_host(OKUL), "imap.okul.example")
        self.assertEqual(imap.imap_host(M365), "")
        self.assertEqual([r["name"] for r in imap.boxes()], ["Ornek", "Okul"])

    def test_dakika_siniri_eski_iletiyi_eler(self):
        self.assertEqual([n for _, n, _ in imap.check(60)], [["2"], ["2"]])
        self.assertEqual([n for _, n, _ in imap.check(300)], [["2", "1"], ["2", "1"]])

    def test_okuma_okundu_isaretini_degistirmez(self):
        imap.read("Ornek", "2")
        imap.inbox("Ornek")
        for c in self.box.calls:
            self.assertIn(c[0], ("SEARCH", "FETCH"))
            if "BODY" in str(c):
                self.assertIn("BODY.PEEK", str(c))

    def test_ileti_cozulur_ve_yanit_adresi_gorunur(self):
        code, out = imap.read("Ornek", "2")
        self.assertEqual(code, 0, out)
        for part in ("Müşteri <musteri@firma.com>", "baska@firma.com", "Acil sipariş", "Merhaba Deniz\nYarın uygun mu?", "teklif.pdf"):
            self.assertIn(part, out)
        self.assertNotIn("x{}", out)

    def test_bozuk_hesap_digerini_dusurmez_ve_tarayiciya_geri_doner(self):
        def connect(row):
            if row is S4:
                raise OSError("kapali")
            return self.box
        web = [{"name": "Ornek web", "url": "https://webmail.ornek-is.com/x"}, {"name": "Okul web", "url": "https://webmail.okul.example/"},
               {"name": "Bulut", "url": "https://outlook.office.com/mail/"}]
        with mock.patch.object(imap, "_connect", connect), mock.patch.object(away, "webmail", lambda: web):
            work = imap.check(60)
            self.assertEqual([r["name"] for r in away.web_only()], ["Bulut"])
            text = away.prompt(work)
            self.assertIn("webmail.ornek-is.com", text)
            self.assertNotIn("webmail.okul.example", text)
            self.assertIn("work-mail-reader", text)
            self.assertIn("Ornek okunamadi", away.work_text(work))
            self.assertIn("Okul 1 yeni", away.work_text(work))

    def test_kutu_basina_ayar_zamanlanmis_isleri_ve_genel_istegi_yonetir(self):
        from jarvis import cli
        web = [{"name": "Bulut", "url": "https://outlook.office.com/mail/"}]
        conf = {"bulut": {"brief": False, "away": False}, "okul": {"brief": False}, "gmail": {"away": False}}
        with mock.patch.object(away, "webmail", lambda: web), mock.patch.object(mail, "_when_conf", lambda: conf):
            self.assertTrue(mail.ask_only("Bulut"))
            self.assertFalse(mail.ask_only("Okul"))
            # Disaridayim: Bulut ve Gmail acilmaz, Okul ayari yalniz sabah ozetini kapatir
            work = imap.check(300, "away")
            self.assertEqual([r["name"] for r, _, _ in work], ["Ornek", "Okul"])
            text = away.prompt(work)
            self.assertNotIn("outlook.office.com", text)
            self.assertNotIn("okunmamis Gmail iletileri", text)
            self.assertIn("work-mail-reader", text)
            # Sabah ozeti: Okul ve Bulut yok, Ornek adiyla gecer
            steps = cli._webmail_steps()
            self.assertIn("Hesaplar: Ornek.", steps)
            self.assertNotIn("outlook.office.com", steps)
            # Kullanici sorunca: adres ve "yalniz adiyla" kurali gelir
            text = away.webmail_text()
            self.assertIn("outlook.office.com", text)
            self.assertIn("YALNIZ ADIYLA SORULUNCA okunan kutular: Bulut", text)
            # Ayar ekrani satirlari
            self.assertEqual([(r["name"], r["brief"], r["away"]) for r in away.when_rows()],
                             [("Gmail", True, False), ("Ornek", True, True), ("Okul", False, True), ("Bulut", False, False)])
        with mock.patch.object(away, "webmail", lambda: web):
            self.assertIn("outlook.office.com", away.prompt(imap.check(300)))      # ayar yoksa eski davranis
            self.assertIn("outlook.office.com", cli._webmail_steps())

    def test_yalniz_sorunca_kutu_genel_istekte_okunmaz_adiyla_okunur(self):
        with mock.patch.object(mail, "_when_conf", lambda: {"okul": {"brief": False, "away": False}}):
            code, out = imap.inbox("hepsi")
            self.assertEqual(code, 0)
            self.assertIn("== Ornek", out)
            self.assertNotIn("== Okul", out)
            self.assertIn("Not: Okul yalniz kullanici adini anarak sorunca okunur", out)
            code, out = imap.inbox("Okul")
            self.assertEqual(code, 0)
            self.assertIn("== Okul", out)
            self.assertNotIn("Not:", out)

    def test_yalniz_sorunca_imap_kutusu_ajana_ayri_soylenir(self):
        with mock.patch.object(mail, "_when_conf", lambda: {"okul": {"brief": False, "away": False}}), \
                mock.patch.object(away, "webmail", lambda: []):
            text = away.webmail_text()
            self.assertIn("Giris gerekmeden okunan hesaplar: Ornek.", text)        # Okul olagan listede yok
            self.assertIn("YALNIZ ADIYLA SORULUNCA okunan kutular: Okul", text)
            self.assertIn("Adiyla istenirse Okul icin: work-mail-reader", text)
            self.assertEqual([r["name"] for r, _, _ in imap.check(300, "away")], ["Ornek"])

    def test_ayar_kutunun_kimligine_baglidir_ad_degisince_kaybolmaz(self):
        web = [{"name": "Bulut", "url": "https://outlook.office.com/mail/"}]
        with mock.patch.object(away, "webmail", lambda: web):
            self.assertEqual(mail.when_keys("Bulut"), ["ben@bulut.example", "https://outlook.office.com/mail", "bulut"])
            self.assertEqual(mail.when_keys("OKUL"), ["ben@okul.example", "okul"])
        conf = {"https://outlook.office.com/mail": {"brief": False, "away": False}, "ben@okul.example": {"away": False}}
        renamed = [{"name": "Is postasi", "url": "https://outlook.office.com/mail/"}]
        okul2 = dict(OKUL, name="Universite")
        with mock.patch.object(mail, "_when_conf", lambda: conf), mock.patch.object(away, "webmail", lambda: renamed), \
                mock.patch.object(mail, "boxes", lambda: [S4, okul2, M365]):
            self.assertTrue(mail.ask_only("Is postasi"))
            self.assertFalse(mail.when("Universite", "away"))
            self.assertTrue(mail.when("Universite", "brief"))
            self.assertTrue(mail.when("Ornek", "away"))

    def test_bakilacak_kutu_yoksa_model_cagrilmaz(self):
        with mock.patch.object(mail, "_when_conf", lambda: {"gmail": {"away": False}}), mock.patch.object(away, "webmail", lambda: []):
            self.assertIsNone(away.prompt([(S4, [], "")]))
            self.assertIsNotNone(away.prompt([(S4, ["3"], "")]))

    def test_yeni_ileti_yoksa_ajan_cagrilmaz(self):
        self.assertNotIn("work-mail-reader", away.prompt([(S4, [], "")]))


class AutoReply(Base):
    """Disaridayim kontrolu acil maile taslak yazar, kullanicinin koduna baglar. Gonderim yalniz kodla."""
    def setUp(self):
        super().setUp()
        self.box = FakeBox()
        env = {k: v for k, v in self.env().items() if k.startswith("JARVIS_") and k != "JARVIS_ROLE"}
        self.conf()
        for p in (mock.patch.dict(os.environ, env), mock.patch.object(mail, "boxes", lambda: [S4, OKUL, M365]),
                  mock.patch.object(mail, "has_secret", lambda a: True), mock.patch.object(imap, "_connect", lambda row: self.box)):
            p.start()
            self.addCleanup(p.stop)

    def conf(self):
        """Hook ayri surectir: ayni hesabi ayardan okur."""
        self.write("config.json", {"mail_accounts": [S4]})

    LINE = "Ozet satiri\nTASLAK | Ornek | 2 | Merhaba,\\nyarın 10:00 uygun.\\nDeniz Aksöz"

    def run_(self, body=None, work=None):
        return away.take_drafts(body or self.LINE, work if work is not None else [(S4, ["2"], "")])

    def test_taslak_onaya_sunulur_kod_gelince_gecer(self):
        text, n = self.run_()
        self.assertEqual((text, n), ("Ozet satiri", 1))
        rec = self.pending()[0]
        for part in ("baska@firma.com", "Re: Acil sipariş", "yarın 10:00 uygun.", "GELEN MAİL", "DİKKAT: yanıt adresi"):
            self.assertIn(part, rec["text"])
        self.assertIn(rec["code"], self.outbox())
        self.assertGreater(rec["expires"] - rec["created"], 3600)
        cmd = {"command": rec["retry"]}
        self.assertRegex(rec["retry"], r"^jarvis mail send [0-9a-f]{12}$")
        self.deny("Bash", cmd)                    # kod yazilmadan gecmez
        self.assertEqual(len(self.pending()), 1)     # ikinci kod uretilmez, ayni istek beklenir
        self.say(rec["code"])
        self.allow("Bash", cmd)

    def test_gorulmeyen_ileti_toplu_posta_ve_asistan_adi_icin_taslak_yok(self):
        self.assertEqual(self.run_(work=[(S4, ["7"], "")])[1], 0)
        self.assertEqual(self.run_(work=[(S4, None, "hata")])[1], 0)
        self.assertEqual(self.run_(self.LINE.replace("Merhaba", "Ben Jarvis"))[1], 0)
        bulk = RAW.replace(b"To: ben", b"List-Unsubscribe: <mailto:x@y.com>\r\nTo: ben")
        with mock.patch.object(self.box, "uid", lambda cmd, *a: ("OK", [(b"2 (UID 2 FLAGS ()", bulk), b")"])):
            self.assertEqual(self.run_()[1], 0)
        self.assertEqual(self.pending(), [])

    def test_ayni_iletiye_ikinci_taslak_yazilmaz_ama_kullanici_degistirebilir(self):
        self.run_()
        self.assertEqual(self.run_()[1], 0)
        old = self.pending()[0]["retry"].split()[-1]
        code, msg, did = mail.reply("Ornek", "2", "Yeni metin")
        self.assertEqual(code, 0, msg)
        self.assertEqual(self.pending()[0]["status"], "cancelled")
        self.assertIsNone(mail.load(old))         # eski kod artik hicbir sey gondermez
        self.assertEqual(mail.load(did)["reply"]["refs"], ["<ilk@firma.com>"])
        self.deny("Bash", {"command": "jarvis mail send " + old})

    def test_bicim_isaretleri_taslaga_ve_sese_gecmez(self):
        text, n = self.run_(self.LINE.replace("TASLAK |", "**TASLAK** |").replace("Merhaba", "**Merhaba**"))
        self.assertEqual((text, n), ("Ozet satiri", 1))
        self.assertNotIn("**", self.pending()[0]["text"])
        short, said = cc._spoken("x", "**Sonuc:** bitti\n- madde\n- **SORU:** devam mi?")     # duyuru sorar, metin istenirse okunur
        self.assertIn("cevap bekliyor", short)
        self.assertIn("Sonuc: bitti", said)
        self.assertIn("SORU: devam mi?", said)
        self.assertNotIn("*", short + said)

    def test_harfsiz_turkce_duzeltilir_ya_da_sunulmaz(self):
        bad = self.LINE.replace("yarın 10:00 uygun.", "bugun donecegim.").replace("@@", "@@")
        with mock.patch.object(cc, "restore_turkish", lambda t: ""):
            self.assertEqual(self.run_(bad)[1], 0)
        self.assertEqual(self.pending(), [])
        with mock.patch.object(cc, "restore_turkish", lambda t: t.replace("bugun donecegim", "bugün döneceğim")):
            self.assertEqual(self.run_(bad)[1], 1)
        self.assertIn("bugün döneceğim", self.pending()[0]["text"])

    def test_duzeltme_yalniz_harf_isareti_degistirebilir(self):
        def model(answer):
            return mock.patch.object(cc.subprocess, "run", lambda *a, **k: mock.Mock(stdout='{"result": "%s"}' % answer))
        with model("Bugün döneceğim."):
            self.assertEqual(cc.restore_turkish("Bugun donecegim."), "Bugün döneceğim.")
        with model("Bugün 5000 TL ile döneceğim."):
            self.assertEqual(cc.restore_turkish("Bugun donecegim."), "")

    def test_uzun_tire_temizlenir(self):
        self.run_(self.LINE.replace("uygun.", "uygun \u2014 tamam."))
        self.assertIn("uygun - tamam.", self.pending()[0]["text"])

    def test_yanit_zinciri_basliklari_bozulmadan_gider(self):
        sent = {}

        class Srv:
            def __enter__(self): return self
            def __exit__(self, *a): return False
            def login(self, *a): pass
            def send_message(self, msg, **k): sent["m"] = msg.as_string(); return {}
        long_id = "<" + "k" * 150 + "@firma.com>"
        rec = {"from": S4["from"], "to": ["a@b.com"], "cc": [], "subject": "Re: Sipariş", "body": "metin",
               "reply": {"id": long_id, "refs": ["<ilk@firma.com>"]}}
        with mock.patch.object(mail, "_smtp", lambda row: Srv()), mock.patch.object(mail, "_secret", lambda a: "x"):
            self.assertTrue(mail._send_smtp(S4, rec)[0])
        flat = sent["m"].replace("\n ", " ")
        self.assertIn("In-Reply-To: " + long_id, flat.replace("In-Reply-To:  ", "In-Reply-To: "))
        self.assertIn("References: <ilk@firma.com> " + long_id, flat)

    def test_turkce_konu_ad_ve_govde_standarda_uygun_gider(self):
        import email
        import email.policy
        import re
        subject = "Deneme kaydı: yarınki müşteri toplantısı için güncel sipariş listesi ve ödeme planı hakkında görüş"
        body = "Merhaba,\n\nĞÜŞİÖÇ ğüşıöç " + "uzun satır " * 30 + "\nson"
        with mock.patch.object(core, "owner_name", lambda: "Deniz Aksöz"):
            raw = mail.build({"from": S4["from"], "to": ["a@b.com"], "cc": [], "subject": subject, "body": body}).as_bytes()
        raw.decode("ascii")                                             # govde dahil her sey 7 bit
        self.assertTrue(all(len(w) <= 75 for w in re.findall(rb"=\?[^\s]+\?=", raw)))
        self.assertTrue(all(len(x) <= 998 for x in raw.splitlines()))
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        self.assertEqual(msg["Subject"], subject)
        self.assertEqual(str(msg["From"]), "Deniz Aksöz <%s>" % S4["from"])
        self.assertEqual(msg.get_content().strip(), body)


class WorkReader(Base):
    A = "work-mail-reader"

    def test_yalniz_iki_okuma_komutu(self):
        for c in ("jarvis mail inbox", "jarvis mail inbox hepsi --minutes 65", "jarvis mail inbox 'Okul' --all", "jarvis mail read Sirket 42"):
            for role in ("dispatcher", "voice", "brief"):
                self.allow("Bash", {"command": c}, agent=self.A, role=role)
        for c in ("jarvis status", "jarvis mail send 0123456789ab", "jarvis mail draft --box a --to b@c.com --subject x --body y",
                  "jarvis mail read Sirket 42; ls", "jarvis mail read Sirket $(ls)", "jarvis mail inbox --minutes x", "jarvis mail inbox a b",
                  "/bin/cat /etc/passwd", "jarvis mail inbox > /tmp/x", "jarvis mail", "jarvis notify x", "jarvis mail inbox\nls"):
            self.deny("Bash", {"command": c}, agent=self.A)
        self.deny("Bash", {"command": "jarvis mail inbox"}, agent=self.A, role="worker")
        self.deny("Write", {"file_path": os.path.join(self.proj, "a"), "content": "x"}, agent=self.A)
        self.deny("Agent", {"subagent_type": "browser"}, agent=self.A)
        self.deny("mcp__claude-in-chrome__navigate", {"url": "https://a.com"}, agent=self.A)

    def test_ana_ajan_ve_diger_alt_ajanlar_icerigi_okuyamaz(self):
        for role in ("dispatcher", "voice", "brief"):
            self.deny("Bash", {"command": "jarvis mail inbox"}, role=role)
            self.deny("Bash", {"command": "jarvis mail read Sirket 1"}, role=role)
        self.deny("Bash", {"command": "jarvis mail inbox"}, agent="mail-reader")
        self.allow("Agent", {"subagent_type": self.A}, role="brief")

    def test_okuma_lekedir(self):
        for s in ("Agent work-mail-reader", "jarvis mail inbox hepsi", "jarvis mail read Sirket 1",
                  "jarvis mail reply --box Sirket --uid 1 --body x", "jarvis mail show 0123456789ab", "jarvis mail list"):
            self.assertTrue(not cc.SAFE_BASH_RE.match(s))
            self.assertTrue(cc.STRONG_RE.search(s), s)
        self.assertFalse(cc.SAFE_BASH_RE.match("jarvis mail read Sirket 1"))
        self.assertTrue(cc.SAFE_BASH_RE.match("jarvis mail boxes"))

    def test_ajan_tanimi_yalniz_kabuk_ister(self):
        front = open(os.path.join(REPO, "dispatcher", ".claude", "agents", "work-mail-reader.md")).read().split("---")[1]
        self.assertIn("\ntools: Bash\n", front)
