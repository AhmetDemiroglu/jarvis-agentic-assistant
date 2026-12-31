"""Guc tusu ve sessiz modun dinlemeyi kapatmasi.

Kapaliyken: roller acilista bekler, bildirim kuyrukta kalir, saglik kontrolu calismaz, sabah ozeti atlanir, arayuz yalniz
acma istegini kabul eder. Testler gercek surec kapatmaz: kapatma cagrilari sahtedir.
"""
import http.client
import importlib
import json
import os
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
sys.path.insert(0, REPO)


class Base(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.mkdtemp(prefix="jarvis-test-power-")
        os.makedirs(os.path.join(self.home, "state"))
        os.makedirs(os.path.join(self.home, "logs"))
        p = mock.patch.dict(os.environ, {"JARVIS_HOME": self.home, "JARVIS_NOTIFY": "file"})
        p.start()
        self.addCleanup(p.stop)
        from jarvis import core, power
        importlib.reload(core)
        self.core, self.power = core, importlib.reload(power)
        # Hicbir test gercek bir sureci kapatmaz.
        self.killed, self.pkills = [], []
        self.ps_out = ""

        def run(cmd, **kw):
            if cmd[0].endswith("pkill"):
                self.pkills.append(cmd[-1])
                return mock.Mock(returncode=1, stdout="")
            return mock.Mock(returncode=0, stdout=self.ps_out)
        for target, new in ((self.power.subprocess, run), (self.power.os, lambda pid, sig: self.killed.append((pid, sig)))):
            m = mock.patch.object(target, "run" if target is self.power.subprocess else "kill", new)
            m.start()
            self.addCleanup(m.stop)


class Switch(Base):
    def test_durum_kalicidir_ve_dogru_soz_doner(self):
        pw = self.power
        self.assertFalse(pw.is_off())
        ok, msg = pw.turn_off(by="arayuz")
        self.assertTrue(ok)
        self.assertIn("kapalı", msg)
        self.assertTrue(importlib.reload(pw).is_off(), "durum dosyada durur: surec yenilense de kapali kalir")
        self.assertIn("zaten", self.power.turn_off()[1])
        self.assertIn("KAPALI", self.power.status_text())
        ok, msg = self.power.turn_on(by="arayuz")
        self.assertTrue(ok)
        self.assertFalse(self.power.is_off())
        self.assertIn("zaten", self.power.turn_on()[1])

    def _meeting(self, state, ended=None, transcript=False, listener=True):
        from jarvis import meeting
        meeting = importlib.reload(meeting)
        self.core.write_json(meeting.STATE, state)
        if state.get("id"):
            d = os.path.join(meeting.root(), state["id"])
            os.makedirs(d, exist_ok=True)
            self.core.write_json(os.path.join(d, "meta.json"), {"started": time.time() - 600, **({"ended": ended} if ended else {})})
            if transcript:
                open(os.path.join(d, "transcript.md"), "w").close()
        if listener:
            self.core.write_json(self.core.p("state", "voice.json"), {"ts": time.time()})
        return meeting

    def test_toplanti_kaydi_surerken_kapanmaz(self):
        self._meeting({"on": True, "rec": True, "id": "20260101-100000"})
        ok, msg = self.power.turn_off(by="arayuz")
        self.assertFalse(ok)
        self.assertIn("kaydı", msg)
        self.assertFalse(self.power.is_off())
        self.assertEqual(self.pkills, [], "kayit surerken hicbir surec kapatilmaz")

    def test_kapatma_istegi_verilmis_ama_kayit_henuz_kapanmamisken_kapanmaz(self):
        # "Kaydi kapat" durumu hemen "kapali" yazar, dinleyici kaydi bir saniye icinde kapatir: arada guc tusu beklemeli.
        self._meeting({"on": False, "rec": True, "id": "20260101-100000"})
        self.assertFalse(self.power.turn_off()[0])

    def test_dokum_hazirlanirken_kapanmaz_hazir_olunca_kapanir(self):
        # Dokum sureci tanima sunucusunu kullanir: sunucu kapatilirsa dokum yarim kalir.
        m = self._meeting({"on": False, "rec": False, "id": "20260101-100000"}, ended=time.time() - 40)
        ok, msg = self.power.turn_off()
        self.assertFalse(ok)
        self.assertIn("dökümü", msg)
        open(os.path.join(m.root(), "20260101-100000", "transcript.md"), "w").close()
        self.assertTrue(self.power.turn_off()[0])

    def test_eski_ya_da_sahipsiz_kayit_durumu_kapatmayi_engellemez(self):
        # Guc tusu bir gizlilik dugmesidir: bozuk bir durum kaydi yuzunden sonsuza dek reddetmemeli.
        m = self._meeting({"on": True, "rec": True, "id": "20260101-100000"}, listener=False)
        self.assertEqual(m.busy(), "", "dinleyici calismiyorsa suren kayit yoktur")
        m = self._meeting({"on": False, "rec": False, "id": "20260101-100000"}, ended=time.time() - 7200)
        self.assertEqual(m.busy(), "", "iki saat once kapanmis ve dokumu cikmamis kayit beklenmez")
        self.assertTrue(self.power.turn_off()[0])

    def test_kapatma_ses_sureclerini_ve_mesaj_dinleyiciyi_kapatir(self):
        pid_file = self.core.p("state", "dispatcher.pid")
        with open(pid_file, "w") as f:
            f.write("4242")
        self.ps_out = "/usr/local/bin/claude --model haiku --settings {} --channels plugin:x --chrome\n"
        self.power.turn_off(by="arayuz")
        self.assertEqual(self.killed, [(4242, 15)])
        self.assertFalse(os.path.exists(pid_file), "eski numara bir daha oldurulmez")
        joined = " ".join(self.pkills)
        for part in ("listener", "presence", "duplex", "tts_servers", "whisper-server"):
            self.assertIn(part, joined)
        self.assertLess(joined.index("listener"), joined.index("presence"), "once dinleyici: cocuklarini yeniden acmasin")

    def test_baska_surece_denk_gelen_eski_kayit_oldurulmez(self):
        with open(self.core.p("state", "dispatcher.pid"), "w") as f:
            f.write("4242")
        self.ps_out = "/Applications/Safari.app/Contents/MacOS/Safari\n"
        self.power.turn_off(by="arayuz")
        self.assertEqual(self.killed, [])

    def test_desenler_yalniz_bu_kopyanin_sureclerini_hedefler(self):
        voice = os.path.join(self.core.REPO, "voice")
        for pat in self.power._patterns():
            self.assertTrue(voice.replace("-", r"\-").replace(".", r"\.") in pat or "whisper-server" in pat, pat)
        self.assertTrue(any("--port %d" % self.power.STT_PORT in p for p in self.power._patterns()))

    def test_yoklama_yalniz_kapaliyken_surec_kapatir(self):
        self.assertEqual(self.power.enforce(), 0)
        self.assertEqual(self.pkills, [])
        self.power.turn_off()
        n = len(self.pkills)
        self.power.enforce()
        self.assertGreater(len(self.pkills), n)

    def test_rol_acilisi_kapaliyken_bekler_acilinca_surer(self):
        self.power.wait_on(poll=0.01)          # acikken hemen doner
        self.power.turn_off()
        t = threading.Thread(target=self.power.wait_on, kwargs={"poll": 0.01}, daemon=True)
        t.start()
        time.sleep(0.1)
        self.assertTrue(t.is_alive(), "kapaliyken rol baslamaz")
        self.power.turn_on()
        t.join(2)
        self.assertFalse(t.is_alive())


class Gates(Base):
    def test_bildirim_silinmez_kuyrukta_bekler_acilinca_gider(self):
        from jarvis import notify
        sent = []
        real = notify._send_now
        notify._send_now = lambda body, kind, urgent=False: (sent.append(body) or True, "")
        self.addCleanup(setattr, notify, "_send_now", real)
        q = self.core.p("state", notify.QUEUE)
        self.core.append_jsonl(q, {"ts": self.core.iso(), "kind": "info", "text": "bekleyen", "urgent": False})
        self.power.turn_off()
        self.assertEqual(notify.drain_queue(), 0)
        self.assertEqual(sent, [])
        self.assertEqual(len(self.core.read_jsonl(q)), 1, "bildirim silinmez")
        self.power.turn_on()
        self.assertEqual(notify.drain_queue(), 1)
        self.assertEqual(sent, ["bekleyen"])

    def test_saglik_kontrolu_kapaliyken_ariza_saymaz_ve_onarmaz(self):
        from jarvis import health
        health = importlib.reload(health)
        fixed = []
        bad = [("listener", "Ses dinleyici", False, "Çalışmıyor.")]
        self.power.turn_off()
        with mock.patch.object(health, "checks", return_value=bad):
            for _ in range(3):
                self.assertIsNone(health.tick(repair={"listener": lambda: fixed.append(1) or "onardim"}))
        self.assertEqual(fixed, [])
        self.assertEqual(self.core.read_jsonl(self.core.p("state", "outbox.jsonl")), [])
        self.assertIn("kapalı", health.text())

    def test_sabah_ozeti_kapaliyken_atlanir(self):
        from jarvis import cli
        self.power.turn_off()
        with mock.patch.object(cli, "run_headless", side_effect=AssertionError("model cagrilmamali")), \
                mock.patch.object(cli, "out") as out:
            cli.cmd_brief(["--force"])
        self.assertIn("kapali", out.call_args[0][0])

    def test_roller_acilista_once_guc_durumuna_bakar(self):
        from jarvis import cli

        class Parked(Exception):
            pass
        with mock.patch.object(self.power, "wait_on", side_effect=Parked):
            self.assertRaises(Parked, cli.cmd__dispatcher, [])
            self.assertRaises(Parked, cli.cmd__voice, [])
        self.assertFalse(os.path.exists(self.core.p("state", "dispatcher.pid")), "bekleyen rol surec kaydi yazmaz")

    def test_durum_satiri_kapaliyi_ve_sessiz_modu_soyler(self):
        from jarvis import cli, quiet
        importlib.reload(quiet)
        cfg = dict(self.core.config())
        cfg["voice"] = dict(cfg["voice"], enabled=True)
        with mock.patch.object(self.core, "config", return_value=cfg):
            self.core.write_json(self.core.p("state", "voice.json"), {"ts": self.core.now(), "state": "idle"})
            self.assertEqual(cli.voice_health(), "dinliyor")
            quiet.set_on(True)
            self.assertIn("dinlemiyor", cli.voice_health())
            quiet.set_on(False)
            self.power.turn_off()
            self.assertIn("guc tusu", cli.voice_health())

    def test_arka_plan_dongusu_kapaliyken_durur_ve_rolleri_yoklar(self):
        from jarvis import absence, hud
        hud._park["n"] = 0
        self.assertFalse(hud._parked("sender"))
        self.power.turn_off()
        with mock.patch.object(self.power, "enforce") as enforce, mock.patch.object(absence, "release_awake") as release:
            for _ in range(16):
                self.assertTrue(hud._parked("sender"))
            self.assertTrue(hud._parked("starter"))
        self.assertEqual(enforce.call_count, 2, "ilk turda ve yarim dakikada bir")
        self.assertEqual(release.call_count, 2)
        self.power.turn_on()
        self.assertFalse(hud._parked("sender"))


class Hud(Base):
    def setUp(self):
        super().setUp()
        from http.server import ThreadingHTTPServer
        from jarvis import hud
        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), hud.Handler)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def call(self, method, path, body=None, headers=None):
        c = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        h = {"Host": "127.0.0.1:%d" % self.port, "X-Jarvis": "1", "Content-Type": "application/json"}
        h.update(headers or {})
        c.request(method, path, json.dumps(body).encode() if body is not None else None, h)
        r = c.getresponse()
        raw = r.read()
        c.close()
        try:
            return r.status, json.loads(raw)
        except ValueError:
            return r.status, raw

    def test_tus_kapatir_ve_acar_durum_arayuze_gider(self):
        self.assertFalse(self.call("GET", "/api/voice")[1]["off"])
        code, j = self.call("POST", "/api/power", {"on": False})
        self.assertEqual((code, j["ok"]), (200, True))
        self.assertTrue(self.power.is_off())
        self.assertTrue(self.call("GET", "/api/voice")[1]["off"])
        code, j = self.call("POST", "/api/power", {"on": True})
        self.assertEqual((code, j["ok"]), (200, True))
        self.assertFalse(self.power.is_off())

    def test_kapaliyken_arayuz_yalniz_acma_istegini_kabul_eder(self):
        from jarvis import quiet
        self.power.turn_off()
        for path, body in (("/api/quiet", {"on": True}), ("/api/chat", {"text": "merhaba orada misin"}),
                           ("/api/meeting", {"on": True}), ("/api/voice-test", {})):
            code, j = self.call("POST", path, body)
            self.assertEqual(code, 409, path)
            self.assertIn("kapalı", j["msg"])
        self.assertFalse(quiet.is_on())
        self.assertFalse(os.path.exists(self.core.p("state", "voice-cmd.json")))

    def test_tus_baska_kaynaktan_gelen_istekle_calismaz(self):
        code, _ = self.call("POST", "/api/power", {"on": False}, {"Origin": "https://ornek.com"})
        self.assertEqual(code, 403)
        code, _ = self.call("POST", "/api/power", {"on": False}, {"X-Jarvis": "0"})
        self.assertEqual(code, 403)
        self.assertFalse(self.power.is_off())

    def test_toplanti_kaydinda_tus_reddeder_ve_nedenini_soyler(self):
        from jarvis import meeting
        with mock.patch.object(meeting, "busy", return_value="kayit"):
            code, j = self.call("POST", "/api/power", {"on": False})
        self.assertEqual(code, 409)
        self.assertIn("kaydı", j["msg"])


class QuietIsDeaf(Base):
    def test_sessiz_mod_sozu_dinlemedigini_soyler(self):
        from jarvis import quiet
        quiet = importlib.reload(quiet)
        self.assertIn("dinlemiyorum", quiet.set_on(True))
        self.assertIn("dinliyorum", quiet.set_on(False))

    def test_dinleyicide_ses_taninmadan_once_atilir(self):
        # Ana dongu mikrofon ister, burada calistirilamaz: dallarin sirasi kaynakta denetlenir. Sessiz mod dali toplanti
        # kaydindan sonra (kayit mikrofonu almaya devam eder), konusma ve ad aramasindan once gelmelidir.
        src = open(os.path.join(REPO, "voice", "listener.py"), encoding="utf-8").read()
        rec, deaf, vad = src.index("rec.feed("), src.index("if QUIET[0]:\n                # Sessiz mod"), src.index("is_speech = vad.predict(frame")
        self.assertLess(rec, deaf)
        self.assertLess(deaf, vad)
        branch = src[deaf:vad]
        self.assertIn('publish("idle", 0.0)\n                continue', branch, "durum dosyasi yenilenir: saglik kontrolu dinleyiciyi olu saymaz")
        entering = branch.split("if deaf:")[0]
        for word in ("transcribe(", "wake.predict(", "brain.ask("):
            self.assertNotIn(word, entering)
        # Mod konusmanin ortasinda acilirsa yarim soz atilir: kalirsa mikrofon ve beyin bakimi mod boyunca durur.
        self.assertIn("seg, pre, speech_n", entering)
        self.assertIn("seg, pre, speech_n", branch.split("if deaf:")[1])


if __name__ == "__main__":
    unittest.main()


class VoiceWindow(unittest.TestCase):
    """tmux sunucusu yeniden baslayinca ses penceresi de geri gelir."""

    def _read(self, name):
        with open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "launchd", name)) as f:
            return f.read()

    def test_tmux_sunucusu_baslarken_ses_penceresini_de_acar(self):
        conf = self._read("tmux.conf")
        self.assertIn('run-shell -b "$HOME/.jarvis/bin/poke.sh voice-boot"', conf)
        self.assertLess(conf.index("new-session"), conf.index("voice-boot"))      # once oturum, sonra pencere

    def test_ses_kapaliysa_acilmaz_ve_iki_cagri_tek_pencere_acar(self):
        poke = self._read("poke.sh")
        boot = poke[poke.index("voice|voice-boot)"):]
        self.assertIn('"enabled"', boot)                                           # ayarda kapaliysa cikar
        self.assertLess(boot.index("until mkdir \"$L\""), boot.index("new-window"))        # kilit pencereden once alinir
        self.assertIn("grep -qx voice ||", boot)                                   # pencere varsa ikincisi acilmaz
