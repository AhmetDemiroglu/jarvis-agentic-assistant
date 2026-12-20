"""Hava durumu: Mac'in gercek konumu (Jarvis uygulamasi CoreLocation ile bildirir) ya da adiyla sorulan yer.
Kaynak Open-Meteo (anahtarsiz). Disari yalniz koordinat (iki ondalik, yaklasik 1 km) ya da sorulan yer adi gider."""
import json
import urllib.parse
import urllib.request

from . import core

WMO = {0: "acik", 1: "az bulutlu", 2: "parcali bulutlu", 3: "kapali", 45: "sisli", 48: "sisli", 51: "ciseliyor", 53: "ciseliyor",
       55: "ciseliyor", 56: "donan cisenti", 57: "donan cisenti", 61: "hafif yagmurlu", 63: "yagmurlu", 65: "siddetli yagmurlu",
       66: "donan yagmur", 67: "donan yagmur", 71: "hafif karli", 73: "karli", 75: "yogun karli", 77: "kar taneli",
       80: "saganak", 81: "saganak", 82: "siddetli saganak", 85: "kar saganagi", 86: "kar saganagi",
       95: "gok gurultulu firtina", 96: "dolu", 99: "dolu"}
DAYS = ["Bugun", "Yarin", "Obur gun"]
FRESH = 6 * 3600


def _get(url):
    return json.load(urllib.request.urlopen(url, timeout=8))


def here():
    """Donus: (lat, lon, etiket, kaynak). Kaynak: 'konum' (taze), 'eski' (son bilinen), 'varsayilan' (ayardaki sehir)."""
    loc = core.read_json(core.p("state", "location.json"), {}) or {}
    try:
        lat, lon = float(loc["lat"]), float(loc["lon"])
        src = "konum" if core.now() - float(loc.get("ts", 0)) < FRESH else "eski"
        return lat, lon, str(loc.get("place") or "bulundugun yer"), src
    except (KeyError, TypeError, ValueError):
        pass
    c = core.config().get("presence") or {}
    return float(c.get("lat", 41.01)), float(c.get("lon", 28.98)), str(c.get("city") or "Istanbul"), "varsayilan"


def geocode(name):
    """Yer adi -> (lat, lon, etiket) ya da None. Ayni adli yerlerde ilk sonuc alinir, etiket ili ve ulkeyi gosterir."""
    q = urllib.parse.urlencode({"name": name[:80], "count": 1, "language": "tr"})
    res = (_get("https://geocoding-api.open-meteo.com/v1/search?" + q).get("results") or [])
    if not res:
        return None
    r = res[0]
    parts = [r.get("name")] + [r.get(k) for k in ("admin2", "admin1", "country") if r.get(k) and r.get(k) != r.get("name")]
    return float(r["latitude"]), float(r["longitude"]), ", ".join(dict.fromkeys(p for p in parts if p))


def fetch(lat, lon):
    q = ("latitude=%.2f&longitude=%.2f&current=temperature_2m,apparent_temperature,precipitation,weather_code,wind_speed_10m"
         "&daily=weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max&forecast_days=3&timezone=auto"
         % (lat, lon))
    return _get("https://api.open-meteo.com/v1/forecast?" + q)


def short(lat, lon, label):
    cur = fetch(lat, lon)["current"]
    return "%s: %d derece, %s, ruzgar %d km/s" % (label, round(cur["temperature_2m"]), WMO.get(int(cur["weather_code"]), "degisken"),
                                                 round(cur["wind_speed_10m"]))


def here_short():
    try:
        lat, lon, label, _ = here()
        return short(lat, lon, label)
    except Exception:  # noqa: BLE001
        return ""


def report(place=None):
    try:
        note = ""
        if place and place.strip():
            g = geocode(place.strip())
            if not g:
                return 1, "Yer bulunamadi: %s" % place
            lat, lon, label = g
        else:
            lat, lon, label, src = here()
            note = {"konum": " (Mac'in konumu)", "eski": " (son bilinen konum, guncel olmayabilir)",
                    "varsayilan": " (konum izni yok: ayardaki varsayilan sehir. Kullaniciya bunu soyle)"}[src]
        d = fetch(lat, lon)
        cur, day = d["current"], d["daily"]
        lines = ["%s%s" % (label, note),
                 "Simdi: %d derece (hissedilen %d), %s, ruzgar %d km/s, yagis %.1f mm"
                 % (round(cur["temperature_2m"]), round(cur["apparent_temperature"]), WMO.get(int(cur["weather_code"]), "degisken"),
                    round(cur["wind_speed_10m"]), float(cur["precipitation"]))]
        for i in range(min(3, len(day["time"]))):
            lines.append("%s: en dusuk %d, en yuksek %d, %s, yagis olasiligi yuzde %s"
                         % (DAYS[i], round(day["temperature_2m_min"][i]), round(day["temperature_2m_max"][i]),
                            WMO.get(int(day["weather_code"][i]), "degisken"), day["precipitation_probability_max"][i]))
        return 0, "\n".join(lines)
    except Exception as e:  # noqa: BLE001
        return 1, "Hava durumu alinamadi: %s" % type(e).__name__
