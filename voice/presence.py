"""Jarvis'in gozu. Uzun hareketsizlikten sonra kamerayi acar, hareket gorunce gelen kisiyi tanimaya calisir
ve ses surecine karsilama komutu birakir. Goruntu diske yazilmaz, disari gonderilmez: yalniz yuz ozeti
(sayi dizisi) ~/.jarvis/security/face.npy icinde durur.

Kamera izni bu surecin bagli oldugu tmux zincirine verilir. Izin yoksa surec cokmeden bekler."""
import json
import os
import subprocess
import sys
import time
import urllib.request

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.realpath(__file__))))
from jarvis import core, presence  # noqa: E402

MODELS = os.environ.get("JARVIS_FACE_MODELS") or core.cache_dir("jarvis-models")
LOG = core.p("logs", "presence.log")
CMD = core.p("state", "presence-cmd.json")
VOICE_CMD = core.p("state", "voice-cmd.json")
ENROLL_STEPS = [(0, "Kameraya düz bak"), (4, "Başını yavaşça sağa çevir"), (8, "Şimdi sola çevir"), (12, "Biraz yukarı bak"),
                (16, "Biraz aşağı bak"), (20, "Tekrar düz bak, hafifçe gülümse")]
ENROLL_SECONDS = 24
WMO = {0: "acik", 1: "az bulutlu", 2: "parcali bulutlu", 3: "kapali", 45: "sisli", 48: "sisli", 51: "ciseliyor", 53: "ciseliyor",
       55: "ciseliyor", 61: "hafif yagmurlu", 63: "yagmurlu", 65: "siddetli yagmurlu", 71: "hafif karli", 73: "karli", 75: "yogun karli",
       80: "saganak", 81: "saganak", 82: "siddetli saganak", 95: "gok gurultulu firtina", 96: "dolu", 99: "dolu"}


def log(text):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write("%s %s\n" % (core.iso(), text))


def idle_seconds():
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-c", "IOHIDSystem"], capture_output=True, text=True, timeout=5).stdout
        for line in out.splitlines():
            if '"HIDIdleTime"' in line:
                return int(line.split("=")[1].strip()) / 1e9
    except Exception:  # noqa: BLE001
        pass
    return 0.0


def screen_locked():
    """Ekran kilitliyse True. Kilit 'uzakta' demektir: hareketsizlik suresi beklenmeden nobete gecilir."""
    try:
        import Quartz
        d = Quartz.CGSessionCopyCurrentDictionary()
        return bool(d and d.get("CGSSessionScreenIsLocked"))
    except Exception:  # noqa: BLE001
        return False


def put_state(**kw):
    st = presence.state()
    st.update(kw)
    core.write_json(core.p("state", "presence.json"), st)


class Eye:
    def __init__(self):
        self.det = cv2.FaceDetectorYN.create(os.path.join(MODELS, "yunet.onnx"), "", (640, 360), 0.85, 0.3, 20)
        self.rec = cv2.FaceRecognizerSF.create(os.path.join(MODELS, "sface.onnx"), "")
        self.cap = None
        self.why = ""

    def _devices(self):
        """Ayri surecte kamera listesi, uid sirali: OpenCV de bu sirayla numaralar."""
        try:
            out = subprocess.run([sys.executable, os.path.join(os.path.dirname(os.path.realpath(__file__)), "camlist.py")],
                                 capture_output=True, text=True, timeout=10).stdout
            return json.loads(out.strip().splitlines()[-1])["devices"]
        except Exception:  # noqa: BLE001
            return []

    def _try(self, idx):
        cap = cv2.VideoCapture(idx, cv2.CAP_AVFOUNDATION)
        ok, frame = cap.isOpened(), None
        for _ in range(10 if ok else 0):  # ilk kareler bos gelebilir
            ok, frame = cap.read()
            if ok and frame is not None and frame.mean() > 2:
                return cap
            time.sleep(0.15)
        cap.release()
        return None

    def open(self):
        """Yalniz Mac'in kendi kamerasi acilir. Telefon (Continuity) ya da baska harici kamera hicbir zaman kullanilmaz."""
        if self.cap is not None:
            return True
        src = os.environ.get("JARVIS_CAM_FILE")
        if src:
            cap = cv2.VideoCapture(src)
            self.cap = cap if cap.isOpened() else None
            return self.cap is not None
        devs = self._devices()
        own = [i for i, d in enumerate(devs) if "BuiltIn" in d["type"] and not d["continuity"]]
        if not own:
            self.why = "Mac'in kendi kamerası bulunamadı (kapak kapalı olabilir)"
            return False
        cap = self._try(own[0])
        if cap is None:
            self.why = "Kamera açılamadı: izin verilmemiş ya da başka uygulama kullanıyor"
            return False
        # Numara guvenilir: OpenCV de kameralari uniqueID sirasiyla numaralar (ikili dosyada dogrulandi).
        self.cap, self.why = cap, "ok"
        return True

    def close(self):
        if self.cap is not None:
            self.cap.release()
            self.cap = None

    def frame(self):
        if self.cap is None:
            return None
        ok, f = self.cap.read()
        if not ok or f is None:
            return None
        h, w = f.shape[:2]
        return cv2.resize(f, (640, int(h * 640 / w))) if w != 640 else f

    def face(self, f):
        """En buyuk yuz satiri (kutu, goz, burun, agiz noktalari) ya da None."""
        self.det.setInputSize((f.shape[1], f.shape[0]))
        faces = self.det.detect(f)[1]
        if faces is None or not len(faces):
            return None
        face = max(faces, key=lambda r: r[2] * r[3])
        return face if face[2] >= 60 else None  # cok uzak ya da cok kucuk: tanima guvenilmez

    def embed(self, f, face=None):
        """En buyuk yuzun ozeti. Yuz yoksa None."""
        face = self.face(f) if face is None else face
        if face is None:
            return None
        return self.rec.feature(self.rec.alignCrop(f, face)).flatten()


def similarity(feat, known):
    a = feat / (np.linalg.norm(feat) + 1e-9)
    b = known / (np.linalg.norm(known, axis=1, keepdims=True) + 1e-9)
    return float(np.max(b @ a))


def classify(feats, known, threshold):
    """feats: gorulen yuz ozetleri. Donus: owner | stranger | unknown ve en iyi benzerlik."""
    if not feats:
        return "unknown", 0.0
    if known is None or not len(known):
        return "unknown", 0.0
    scores = [similarity(f, known) for f in feats]
    best = max(scores)
    if best >= threshold and sum(s >= threshold for s in scores) >= max(1, len(scores) // 3):
        return "owner", best
    return ("stranger", best) if len(feats) >= 3 else ("unknown", best)


def load_known():
    try:
        k = np.load(presence.face_file())
        return k if k.ndim == 2 and len(k) else None
    except Exception:  # noqa: BLE001
        return None


def motion(prev, cur):
    a = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(prev, (160, 90)), cv2.COLOR_BGR2GRAY), (5, 5), 0)
    b = cv2.GaussianBlur(cv2.cvtColor(cv2.resize(cur, (160, 90)), cv2.COLOR_BGR2GRAY), (5, 5), 0)
    return float((cv2.absdiff(a, b) > 22).mean())


def identify(eye, seconds=6.0):
    known, feats, t0 = load_known(), [], time.time()
    c = presence.conf()
    while time.time() - t0 < seconds:
        f = eye.frame()
        if f is None:
            break
        e = eye.embed(f)
        if e is not None:
            feats.append(e)
            who, best = classify(feats, known, float(c["threshold"]))
            if who == "owner" and len(feats) >= 2:
                return who, best
        time.sleep(0.2)
    return classify(feats, known, float(c["threshold"]))


def weather(c):
    from jarvis import weather as w
    return w.here_short()


UNSURE = 0.30      # bu puanla esik arasi: ne "kullanici" ne "yabanci" denebilir


def greet(who, away_minutes):
    c = presence.conf()
    if not c["greet"] or os.path.exists(VOICE_CMD):
        return
    core.write_json(VOICE_CMD, {"greet": {"who": who, "away_minutes": int(away_minutes), "weather": weather(c)}})


def pose(face):
    """Yuz noktalarindan kaba bas yonu: (yatay, dikey). Deger goz arasi mesafeye oranlidir."""
    rx, ry, lx, ly, nx, ny = [float(v) for v in face[4:10]]
    eye_d = max(1.0, abs(lx - rx))
    return (nx - (rx + lx) / 2) / eye_d, (ny - (ry + ly) / 2) / eye_d


# (ad, yonerge, kosul). Kosul duz bakis taban degerine gore olculur. Goruntu aynasiz: kendi saginiz goruntude soldur.
STEPS = [("duz", "Kameraya düz bak", lambda dx, dy: abs(dx) < 0.10 and abs(dy) < 0.10),
         ("sag", "Başını yavaşça SAĞA çevir", lambda dx, dy: dx < -0.16),
         ("sol", "Şimdi SOLA çevir", lambda dx, dy: dx > 0.16),
         ("yukari", "Çeneni biraz YUKARI kaldır", lambda dx, dy: dy < -0.09),
         ("asagi", "Çeneni biraz AŞAĞI indir", lambda dx, dy: dy > 0.08),
         ("son", "Tekrar düz bak ve gülümse", lambda dx, dy: abs(dx) < 0.10 and abs(dy) < 0.10)]
PER_STEP, STEP_TIMEOUT = 7, 14.0


def push_preview(frame, face):
    """Canli onizleme yalniz yerel HUD'a, bellekte tutulmak uzere gider. Diske yazilmaz."""
    try:
        h, w = frame.shape[:2]
        side = min(h, w)
        cx, cy = (int(face[0] + face[2] / 2), int(face[1] + face[3] / 2)) if face is not None else (w // 2, h // 2)
        x0 = max(0, min(w - side, cx - side // 2))
        crop = cv2.flip(cv2.resize(frame[0:side, x0:x0 + side], (360, 360)), 1)  # ayna gibi
        ok, buf = cv2.imencode(".jpg", crop, [cv2.IMWRITE_JPEG_QUALITY, 70])
        port = int(core.config()["hud"].get("port", 7733))
        req = urllib.request.Request("http://127.0.0.1:%d/api/face-frame" % port, data=buf.tobytes(),
                                     headers={"X-Jarvis": "1", "Content-Type": "image/jpeg"}, method="POST")
        urllib.request.urlopen(req, timeout=1).read()
    except Exception:  # noqa: BLE001
        pass


def enroll(eye):
    if not eye.open():
        put_state(enroll={"done": True, "error": eye.why or "Kamera açılamadı."}, camera=eye.why)
        return
    feats, base, total = [], None, len(STEPS) * PER_STEP
    t_all = time.time()
    for si, (name, text, cond) in enumerate(STEPS):
        got, t0, last, hint = 0, time.time(), 0.0, ""
        while got < PER_STEP and time.time() - t0 < STEP_TIMEOUT and time.time() - t_all < 90:
            f = eye.frame()
            if f is None:
                break
            face = eye.face(f)
            push_preview(f, face)
            if face is None:
                hint = "Yüzünü göremiyorum: kameraya yaklaş, ışığı aç"
            else:
                px, py = pose(face)
                if base is None:
                    base = (px, py)  # ilk duz bakis taban alinir
                ok = cond(px - base[0], py - base[1]) or time.time() - t0 > STEP_TIMEOUT - 4  # takilirsa son saniyelerde kabul et
                hint = "" if ok else "Biraz daha"
                if ok and time.time() - last > 0.3:
                    e = eye.embed(f, face)
                    if e is not None:
                        feats.append(e)
                        got += 1
                        last = time.time()
            put_state(enroll={"done": False, "step": text, "hint": hint, "index": si, "steps": len(STEPS),
                              "progress": round(min(1.0, (si * PER_STEP + got) / total), 3), "count": len(feats), "face": face is not None})
            time.sleep(0.07)
    eye.close()
    if len(feats) < 18:
        put_state(enroll={"done": True, "error": "Yüz yeterince görülmedi (%d kare). Işığı aç, kameraya yaklaş, tekrar dene." % len(feats)})
        return
    path = presence.face_file()
    np.save(path, np.stack(feats).astype(np.float32))
    os.chmod(path, 0o600)
    put_state(enroll={"done": True, "count": len(feats), "progress": 1.0}, who="owner", ts=core.now(), enrolled=True, camera="ok")
    core.event("presence", "Yuz tanitildi (%d kare)" % len(feats))
    log("yuz tanitildi: %d kare" % len(feats))


def handle_cmd(eye):
    if not os.path.exists(CMD):
        return
    cmd = core.read_json(CMD, {}) or {}
    try:
        os.unlink(CMD)
    except OSError:
        pass
    if cmd.get("enroll"):
        enroll(eye)
    elif cmd.get("forget"):
        try:
            os.unlink(presence.face_file())
        except OSError:
            pass
        put_state(enrolled=False, who="unknown", ts=core.now(), enroll={})
        core.event("presence", "Yuz kaydi silindi")
    elif cmd.get("check"):
        if eye.open():
            who, best = identify(eye, 3.5)
            eye.close()
            put_state(camera="ok")     # kamera acildi: yuz gorulmese de calisiyor
            if who != "unknown":
                put_state(who=who, ts=core.now(), score=round(best, 2), camera="ok")
            # Her kontrolun sonucu ayrica yazilir: "yuz gorulmedi" de bir bilgidir (jarvis look ve kamera notu bunu okur).
            put_state(last_check={"who": who, "ts": core.now(), "score": round(best, 2)})
            log("kontrol: %s (%.2f)" % (who, best))
        else:
            put_state(camera=eye.why or "Kamera açılamadı")
            log("kontrol: kamera acilamadi: %s" % eye.why)


def nap(eye, seconds):
    """Beklerken komutlara bakmayi surdurur: canli islem icin istenen yuz kontrolu 9 saniye icinde cevaplanmali,
    gelisten sonraki 8 ve 20 saniyelik duz bekleme bunu kaciriyordu."""
    t0 = time.time()
    while time.time() - t0 < seconds:
        handle_cmd(eye)
        time.sleep(0.5)


def someone(eye, f):
    """Karede insan yuzu var mi? Tanima icin degil varlik icin: uzaktaki kucuk yuz de sayilir."""
    eye.det.setInputSize((f.shape[1], f.shape[0]))
    faces = eye.det.detect(f)[1]
    return faces is not None and any(r[2] >= 28 and r[14] >= 0.75 for r in faces)


def main():
    """Durumlar: 'burada' (kamera kapali) -> 'nobet' (uzakta: kamera izler) -> gelis -> 'burada'.
    Ekran kilitliyken gelisten sonra yeniden nobete donulur: oda bos kalip biri tekrar girerse yine karsilanir."""
    eye = Eye()
    armed, prev, hits, arm_t, cam_fail = False, None, 0, 0.0, 0.0
    frame_t, look_t = 0.0, 0.0      # kameranin son kare verdigi an, son "hareketsiz kisi var mi" bakisi
    last_seen, last_greet, logged_cam = time.time(), 0.0, ""
    put_state(enrolled=load_known() is not None, running=core.now())
    log("goz hazir")
    if presence.state().get("camera", "ok") != "ok":
        # Onceki surecten kalan hata durumu: bir kez acip bakilir. Bakilmazsa kullanici bilgisayar basindayken
        # (nobet yok, kamera acilmaz) eski hata saatlerce durur ve saglik kontrolu "yeniden baslattim, duzelmedi" der.
        ok = eye.open()
        eye.close()
        put_state(camera="ok" if ok else (eye.why or "Kamera açılamadı"))
        log("acilista kamera denendi: %s" % ("calisiyor" if ok else eye.why))
    parent = os.getppid()
    while True:
        if os.getppid() != parent:
            # Dinleyici kapandi: bu surec sahipsiz kalmasin. Kalirsa yenisiyle ayni kamerayi paylasmaya calisir
            # (21 Aralik: uc surec birden calisiyordu, kamera acilamadi ve karsilama uc kez yazildi).
            eye.close()
            log("goz kapaniyor: dinleyici kapandi")
            return
        c = presence.conf()
        handle_cmd(eye)
        if not c["enabled"]:
            eye.close()
            armed = False
            time.sleep(3)
            continue
        idle, lock = idle_seconds(), screen_locked()
        absence = float(c.get("absence_minutes", 3)) * 60
        if not armed:
            if idle >= float(c["idle_minutes"]) * 60 or (lock and idle > 20):
                armed, prev, hits, arm_t = True, None, 0, time.time() - idle
                last_seen = time.time()  # nobet baslarken odadaki kisi "yeni gelen" sayilmaz
                frame_t, look_t = 0.0, time.time()
                log("goz nobette (%s)" % ("ekran kilitli" if lock else "hareketsizlik"))
            time.sleep(2)
            continue
        # Nobette: klavye ya da fare hareketi de "geldi" sayilir. Ekran kilitliyken sayilmaz: parola yazilirken
        # karsilama yapilmaz, kamera kisiyi gorunce yapilir.
        by_input = idle < 5 and not lock
        seen = False
        if c["watch"] == "motion" and not by_input and time.time() - cam_fail > 60:
            if not eye.open():
                cam_fail = time.time()
                put_state(camera=eye.why or "Kamera açılamadı")
                if logged_cam != eye.why:
                    logged_cam = eye.why
                    log("kamera acilamadi (kilit: %s): %s" % (lock, eye.why))
            else:
                if logged_cam != "ok":
                    logged_cam = "ok"
                    # Durum dosyasi da duzelir. Yazilmazsa eski "acilamadi" kalir: 21 Aralik'ta kamera 17:17'de yeniden
                    # acildi, saglik kontrolu 17:15'teki hatayi 40 dakika okudu ve yanlis uyari yolladi.
                    put_state(camera="ok")
                    log("kamera izliyor (kilit: %s)" % lock)
                f = eye.frame()
                if f is None:
                    eye.close()
                    cam_fail = time.time()
                    logged_cam = "kare"
                    put_state(camera="Kamera açıldı ama görüntü vermedi")
                    log("kamera kare vermedi (kilit: %s)" % lock)
                elif prev is not None:
                    hits = hits + 1 if motion(prev, f) > 0.02 else 0
                    seen = hits >= 2 and someone(eye, f)
                if f is not None:
                    frame_t = time.time()
                    # Hareketsiz oturan kisi (okuyor, gorusmede) hareket tetiklemez: 15 saniyede bir yuz aranir.
                    # Yuz varsa kisi oradadir, "yok" sayilmaz ve dokundugunda "hos geldin" denmez.
                    if not seen and time.time() - look_t > 15:
                        look_t = time.time()
                        seen = someone(eye, f)
                prev = f
        was_absent = time.time() - last_seen >= absence
        if seen:
            last_seen = time.time()
        if by_input and (not was_absent or time.time() - frame_t > 90):
            # Klavyeye dokunuldu ama ortada yokluk kaniti yok: ya kamera kisiyi son dakikalarda gordu (hic gitmedi),
            # ya da kamera izleyemiyordu (gorusmede mesgul). Karsilama yapilmaz, nobet sessizce biter.
            # (21 Aralik: kullanici bilgisayar basindayken "hos geldin, on dakikadir yoktun" dendi.)
            log("dokunma: yokluk kaniti yok (%s), karsilama yok" % ("kisi goruluyordu" if not was_absent else "kamera izlemiyordu"))
            eye.close()
            armed = False
            last_seen = time.time()
            nap(eye, 20)
            continue
        arrived = was_absent and (by_input or seen)
        if not arrived:
            time.sleep(0.7)
            continue
        who, best = "unknown", 0.0
        if eye.open():
            who, best = identify(eye, 5.0)
            if who != "owner":
                # Iceri girerken yuz yandan, uzaktan ya da los gorunur: ilk bakis yaniltir (20 Aralik: kullanici 0,19 ile
                # "yabanci" sayildi, 7 dakika sonra 0,69 ile tanindi). Yabanci demeden once bir kez daha, daha uzun bakilir.
                time.sleep(1.5)
                who2, best2 = identify(eye, 7.0)
                if who2 == "owner" or best2 > best:
                    who, best = who2, best2
            put_state(camera="ok")
        away_min = (time.time() - arm_t) / 60
        put_state(who=who, ts=core.now(), score=round(best, 2))
        core.event("presence", "Gelen: %s" % {"owner": "kullanici", "stranger": "taninmayan biri", "unknown": "belirsiz"}[who])
        log("gelen: %s (%.2f), %d dk sonra, kilit: %s" % (who, best, away_min, lock))
        if who == "owner":   # kullanici yuzunden tanindi: dondu demektir, disaridayim raporlari durur
            try:
                from jarvis import away
                # En az 10 dakika acik kaldiysa kapatilir: cikarken kameranin onunden gecmek modu oldurmesin.
                if away.conf()["enabled"] and time.time() - float(away._state().get("since", 0)) > 600:
                    away.set_enabled(False)
                    from jarvis import notify
                    notify.send_to_self("Seni kamerada gördüm, dışarıdayım modunu kapattım. Saatlik raporlar durdu. "
                                        "Yine çıkarsan haber ver.", kind="away")
            except Exception:  # noqa: BLE001
                pass
        if time.time() - last_greet >= float(c.get("greet_cooldown_minutes", 10)) * 60:
            last_greet = time.time()
            # Sinira yakin puan (yan yuz, los isik) buyuk olasilikla kullanicidir: "sizi tanimiyorum" denmez, adsiz selamlanir.
            # Arac kisiti bundan etkilenmez: durum "stranger" kalir, kullanici konusunca kamera yeniden bakar.
            greet("unsure" if who == "stranger" and best >= UNSURE else who, away_min)
        last_seen = time.time()
        if lock:
            # Ekran hala kilitli: nobet surer. Kisi cikip en az 'absence' kadar sonra donerse yine karsilanir.
            prev, hits, arm_t = None, 0, time.time()
            nap(eye, 8)
        else:
            eye.close()
            armed = False
            nap(eye, 20)


if __name__ == "__main__":
    main()
