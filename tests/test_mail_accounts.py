"""Ayar ekranindan girilen mail hesaplari. Anahtar Zinciri yerine bellekte bir sozluk kullanilir: gercek kayda dokunulmaz."""
import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, REPO)
from jarvis import core, hud, mail  # noqa: E402

PW = "Ornek-Parola 1\"'\\$x"


class MailAccounts(unittest.TestCase):
    def setUp(self):
        self.home, self.chain, self.calls = tempfile.mkdtemp(prefix="jarvis-mail-"), {}, []
        os.makedirs(os.path.join(self.home, "logs"))
        for p in (mock.patch.dict(os.environ, {"JARVIS_HOME": self.home}), mock.patch.object(mail, "_security", self.security),
                  mock.patch.object(mail, "BOX_FILE", "")):
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(shutil.rmtree, self.home, True)

    def security(self, args, stdin=None):
        self.calls.append(args)
        if args == ["-i"]:
            t = stdin.split()
            self.chain[t[t.index("-a") + 1]] = bytes.fromhex(t[t.index("-X") + 1]).decode()
            return 0, ""
        acc = args[args.index("-a") + 1]
        if args[0] == "delete-generic-password":
            return (0 if self.chain.pop(acc, None) else 44), ""
        return (0, self.chain[acc] + "\n") if acc in self.chain else (44, "")

    def save(self, **kw):
        body = {"action": "save", "name": "Ornek Is", "from": "Ben@ornek-is.com", "via": "smtp", "host": "mail.ornek-is.com",
                "port": "587", "user": "", "password": PW}
        body.update(kw)
        return hud.mail_action(body)

    def test_parola_yalniz_anahtar_zincirine_gider(self):
        ok, msg = self.save()
        self.assertTrue(ok, msg)
        self.assertEqual(self.chain, {"ben@ornek-is.com": PW})
        self.assertNotIn(PW, msg)
        self.assertNotIn(PW, json.dumps(self.calls))                       # komut satirinda gorunmez
        for root, _, files in os.walk(self.home):
            for f in files:
                raw = open(os.path.join(root, f), encoding="utf-8").read()
                self.assertNotIn("Ornek-Parola", raw, f)
                self.assertNotIn(PW.encode().hex(), raw, f)
        acc = hud._mail_accounts()
        self.assertEqual(acc, [{"name": "Ornek Is", "from": "ben@ornek-is.com", "via": "smtp", "host": "mail.ornek-is.com",
                                "port": 587, "user": "ben@ornek-is.com", "secret": True}])

    def test_parola_bos_birakilirsa_eskisi_durur(self):
        self.save()
        ok, _ = self.save(user="e123456", password="")
        self.assertTrue(ok)
        self.assertEqual(self.chain, {"ben@ornek-is.com": PW})
        self.assertEqual(mail.boxes()[0]["user"], "e123456")

    def test_sunucu_degisince_parola_silinir(self):
        self.save()
        self.save(host="baska.ornek.com", password="")
        self.assertEqual(self.chain, {}, "parola baska sunucuya gonderilmemeli")
        self.assertFalse(mail.accounts()[0]["secret"])
        self.assertFalse(mail.verify_account("Ornek Is")[0])

    def test_bozuk_bilgi_kaydedilmez(self):
        for bad in ({"from": "adres-degil"}, {"host": "kotu sunucu"}, {"host": ""}, {"port": "25"}, {"via": "baska"}, {"name": ""},
                    {"user": "iki kelime"}, {"password": "şifre"}, {"password": "a\nb"}, {"name": "a|b"}):
            ok, _ = self.save(**bad)
            self.assertFalse(ok, bad)
        self.assertEqual((mail.boxes(), self.chain), ([], {}))

    def test_outlook_hesabi_parola_istemez_ve_silme_temizler(self):
        ok, _ = self.save(name="Ornek Okul", **{"from": "ben@okul.example"}, via="outlook", host="", port="", password="")
        self.assertTrue(ok)
        self.save()
        self.assertEqual(len(mail.boxes()), 2)
        self.assertFalse(self.save(name="Kopya")[0], "ayni adres iki hesapta olmaz")
        self.assertTrue(hud.mail_action({"action": "remove", "name": "ornek is"})[0])
        self.assertEqual(([r["name"] for r in mail.boxes()], self.chain), (["Ornek Okul"], {}))

    def test_ayar_ekrani_parolayi_dondurmez(self):
        self.save()
        with mock.patch.object(hud, "eleven_voices", lambda *a: []):
            self.assertNotIn("Ornek-Parola", json.dumps(hud.settings(), default=str))


if __name__ == "__main__":
    unittest.main()
