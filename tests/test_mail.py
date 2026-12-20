"""Is hesabindan mail: taslak, onay ve gonderim. Gercek gonderim yoktur: JARVIS_MAIL=file giden iletiyi dosyaya yazar."""
import json
import os
import subprocess

from test_guard import Base, REPO

BIN = os.path.join(REPO, "bin", "jarvis")


class WorkMail(Base):
    def setUp(self):
        super().setUp()
        self.boxfile = os.path.join(self.home, "gonderim.txt")
        with open(self.boxfile, "w") as f:
            f.write("# yorum\nOrnek Is | ben@ornek-is.com | smtp mail.ornek-is.com 587\n"
                    "Ornek Okul | ben@okul.example | outlook\nBozuk | adres-degil | outlook\nParolali | x@y.com | smtp h.com 25\n")

    def env(self, role=None):
        e = super().env(role)
        e.update({"JARVIS_SEND_FILE": self.boxfile, "JARVIS_MAIL": "file"})
        return e

    def cli(self, *args):
        e = self.env()
        e.pop("JARVIS_ROLE")
        r = subprocess.run(["/usr/bin/python3", BIN, "mail"] + list(args), capture_output=True, text=True, env=e, timeout=30)
        return r.returncode, r.stdout + r.stderr

    def draft(self, body="Merhaba,\\nyarın 10:00 uygun.", to="musteri@firma.com"):
        code, out = self.cli("draft", "--box", "ornek is", "--to", to, "--subject", "Re: Toplanti", "--body", body)
        self.assertEqual(code, 0, out)
        return out.split()[1]

    def sent(self):
        p = os.path.join(self.home, "mail-out.jsonl")
        return [json.loads(x) for x in open(p)] if os.path.exists(p) else []

    def test_yalniz_gecerli_satirlar_hesap_sayilir(self):
        code, out = self.cli("boxes")
        self.assertIn("Ornek Is", out)
        self.assertIn("Ornek Okul", out)
        self.assertNotIn("Bozuk", out)
        self.assertNotIn("Parolali", out)     # 25. port (sifresiz) kabul edilmez

    def test_taslak_gonderilmez_ve_satir_sonu_cozulur(self):
        did = self.draft()
        code, out = self.cli("show", did)
        self.assertIn("Merhaba,\nyarın 10:00 uygun.", out)
        self.assertEqual(self.sent(), [])

    def test_gonderim_her_zaman_kod_ister_ve_tam_metni_gosterir(self):
        did = self.draft()
        cmd = {"command": "jarvis mail send %s" % did}
        why = self.deny("Bash", cmd)
        self.assertIn("onay", why.lower())
        text = self.pending()[0]["text"]
        for part in ("ben@ornek-is.com", "musteri@firma.com", "Re: Toplanti", "yarın 10:00 uygun."):
            self.assertIn(part, text)
        self.say(self.pending()[0]["code"])
        self.allow("Bash", cmd)
        self.assertEqual(self.sent(), [])      # hook yalniz izin verir, gonderimi komut yapar
        code, out = self.cli("send", did)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.sent()[0]["to"], ["musteri@firma.com"])
        self.assertEqual(self.sent()[0]["body"], "Merhaba,\nyarın 10:00 uygun.")

    def test_turkce_harfsiz_metin_reddedilir(self):
        from jarvis import mail
        from unittest import mock
        from jarvis import core
        for t in ("Deneme kaydi: Sirket dis gonderim", "inceleyip bugün size dönecegim", "Tesekkurler, iyi gunler"):
            self.assertTrue(mail.ascii_turkish(t), t)
        with mock.patch.object(core, "owner_name", lambda: "Deniz Aksöz"):
            self.assertTrue(mail.ascii_turkish("Sayın Deniz Aksoz"))
        for t in ("Deneme kaydı: Sirket dış gönderim", "TOPLANTI YARIN, SİPARİŞ ONAYI", "Müşteri toplantısı için mailinizi aldım, döneceğim.",
                  "Thank you for your order, I will get back to you today. Deniz Aksoz", "Die Rechnung für Müller ist bezahlt.",
                  "bak: https://a.com/siparis ve musteri@firma.com"):
            self.assertEqual(mail.ascii_turkish(t), [], t)
        args = ["draft", "--box", "ornek is", "--to", "a@b.com", "--subject", "Konu", "--body"]
        code, out = self.cli(*(args + ["Bugun donecegim"]))
        self.assertNotEqual(code, 0)
        self.assertIn("donecegim", out)
        self.assertEqual(self.cli(*(args + ["Bugün döneceğim"]))[0], 0)
        gmail = "mcp__claude_ai_Gmail__"
        self.deny(gmail + "create_draft", {"to": ["a@b.com"], "subject": "Siparis", "body": "Merhaba"})
        self.allow(gmail + "create_draft", {"to": ["a@b.com"], "subject": "Re: Siparis", "body": "Sipariş için teşekkürler"})

    def test_allowlistteki_aliciya_da_kod_sorulur(self):
        did = self.draft(to="ortak@ornek.com")
        self.deny("Bash", {"command": "jarvis mail send %s" % did})
        self.assertEqual(len(self.pending()), 1)

    def test_onaydan_sonra_degisen_taslak_gonderilmez(self):
        did = self.draft()
        path = os.path.join(self.home, "state", "mail-drafts", did + ".json")
        rec = json.load(open(path))
        rec["to"] = ["sizinti@kotu.com"]
        json.dump(rec, open(path, "w"))
        code, out = self.cli("send", did)
        self.assertNotEqual(code, 0)
        self.assertEqual(self.sent(), [])
        self.deny("Bash", {"command": "jarvis mail send %s" % did})
        self.assertEqual(self.pending(), [])   # bozulmus taslak icin onay istegi bile acilmaz

    def test_en_buyuk_taslagin_tamami_onay_mesajinda_gorunur(self):
        to = ",".join("alici%d@%s.com" % (i, "x" * 40) for i in range(6))
        body = ("kelime " * 250).strip() + " SONSOZ"
        code, out = self.cli("draft", "--box", "ornek is", "--to", to, "--subject", "K" * 200, "--body", body)
        self.assertEqual(code, 0, out)
        did = out.split()[1]
        self.deny("Bash", {"command": "jarvis mail send %s" % did})
        rec = self.pending()[0]
        self.assertIn("SONSOZ", rec["text"])
        self.assertIn("SONSOZ", self.outbox())
        self.assertIn(rec["code"], self.outbox())
        # Sigmayan taslak hic yazilmaz: on alici ve uzun adreslerle metin onay ekranini asar.
        big = ",".join("alici%d@%s.com" % (i, "y" * 80) for i in range(10))
        self.assertNotEqual(self.cli("draft", "--box", "ornek is", "--to", big, "--subject", "K" * 200, "--body", "x" * 1800)[0], 0)
        self.assertNotEqual(self.cli("draft", "--box", "ornek is", "--to", "a@%s.com" % ("z" * 120), "--subject", "s", "--body", "x")[0], 0)

    def test_sonuc_kullaniciya_modelsiz_bildirilir(self):
        did = self.draft()
        self.assertEqual(self.cli("send", did)[0], 0)
        self.assertIn("Mail gönderildi", self.outbox())
        e = self.env()
        e.pop("JARVIS_ROLE")
        e["JARVIS_MAIL"] = "bilinmeyen-yol"
        did2 = self.draft(body="ikinci")
        r = subprocess.run(["/usr/bin/python3", BIN, "mail", "send", did2], capture_output=True, text=True, env=e, timeout=30)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("GÖNDERİLEMEDİ", self.outbox())
        self.assertEqual(self.cli("show", did2)[0], 0)      # taslak duruyor

    def test_ayni_yanit_sonradan_yeniden_yazilabilir(self):
        did = self.draft()
        self.assertEqual(self.cli("send", did)[0], 0)
        self.fake_now = (self.fake_now or __import__("time").time()) + 60
        did2 = self.draft()
        self.assertNotEqual(did, did2)
        self.assertEqual(self.cli("send", did2)[0], 0)

    def test_isci_ve_zamanlanmis_rol_komutu_dogrudan_da_calistiramaz(self):
        did = self.draft()
        for role in ("worker", "brief"):
            e = self.env(role)
            r = subprocess.run(["/usr/bin/python3", BIN, "mail", "send", did], capture_output=True, text=True, env=e, timeout=30)
            self.assertNotEqual(r.returncode, 0, r.stdout)
        self.assertEqual(self.sent(), [])

    def test_ayni_taslak_iki_kez_gonderilmez(self):
        did = self.draft()
        self.assertEqual(self.cli("send", did)[0], 0)
        self.assertNotEqual(self.cli("send", did)[0], 0)
        self.assertEqual(len(self.sent()), 1)
        self.deny("Bash", {"command": "jarvis mail send %s" % did})

    def test_hesap_ayari_degisirse_eski_taslak_gonderilmez(self):
        did = self.draft()
        with open(self.boxfile, "w") as f:
            f.write("Ornek Is | ben@ornek-is.com | smtp baska-sunucu.com 587\nOrnek Is 2 | b@c.com | outlook\n")
        self.assertEqual(self.cli("send", did)[0], 0)      # ayni hesap, ayni yol: sunucu kullanicinin dosyasindan okunur
        did2 = self.draft(body="ikinci")
        with open(self.boxfile, "w") as f:
            f.write("Ornek Is | baskasi@ornek-is.com | smtp mail.ornek-is.com 587\n")
        self.assertNotEqual(self.cli("send", did2)[0], 0)
        self.assertEqual(len(self.sent()), 1)

    def test_uzun_metin_bozuk_alici_ve_bilinmeyen_hesap_reddedilir(self):
        self.assertNotEqual(self.cli("draft", "--box", "ornek is", "--to", "a@b.com", "--subject", "s", "--body", "x" * 1801)[0], 0)
        self.assertNotEqual(self.cli("draft", "--box", "ornek is", "--to", "adres-degil", "--subject", "s", "--body", "x")[0], 0)
        self.assertNotEqual(self.cli("draft", "--box", "yok", "--to", "a@b.com", "--subject", "s", "--body", "x")[0], 0)
        self.assertNotEqual(self.cli("draft", "--box", "ornek", "--to", "a@b.com", "--subject", "s", "--body", "x")[0], 0)  # iki hesap

    def test_taslak_ve_okuma_komutlari_kodsuz_gecer(self):
        did = self.draft()
        self.allow("Bash", {"command": 'jarvis mail draft --box "ornek is" --to a@b.com --subject "Konu" --body "Deniz\'in notu\\nikinci satir"'})
        for c in ("boxes", "list", "show %s" % did, "open %s" % did, "rm %s" % did):
            self.allow("Bash", {"command": "jarvis mail " + c})
        self.deny("Bash", {"command": "jarvis mail send yok"})
        self.deny("Bash", {"command": "jarvis mail send %s --force" % did})
        self.deny("Bash", {"command": "jarvis mail sil"})

    def test_zamanlanmis_is_ve_alt_ajanlar_mail_gonderemez(self):
        did = self.draft()
        cmd = {"command": "jarvis mail send %s" % did}
        self.deny("Bash", cmd, role="brief")
        self.deny("Bash", cmd, agent="mail-reader")
        self.deny("Bash", cmd, agent="browser")
        self.assertEqual(self.pending(), [])

    def test_ses_de_isteyebilir_ama_kod_telefondan_gelir(self):
        did = self.draft()
        self.deny("Bash", {"command": "jarvis mail send %s" % did}, role="voice")
        self.assertEqual(len(self.pending()), 1)
