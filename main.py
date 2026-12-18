#!/usr/bin/env python3
"""
Flight tracker for the GeekMagic SmallTV Pro.

Fetches aircraft near your home from free community ADS-B data, draws 240x240
cards (nearest planes, alerts, a mini radar) and uploads them to the TV in rotation.

Setup:    pip3 install requests pillow
          python3 -m pip install python-dotenv
Run:      python3 main.py            (Ctrl+C to stop)
Preview:  python3 main.py --preview  (writes sample cards to preview_*.jpg, no TV needed)
"""
import hashlib
import io
import math
import os
import signal
import sys
import time
from collections import deque
from datetime import datetime
from dotenv import load_dotenv

import requests
from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFont

try:
    import qrcode          # only needed for aircraft photo cards:  pip3 install qrcode
except ImportError:
    qrcode = None

load_dotenv()

# =====================  EDIT THESE  =====================
TV_IP = os.getenv("TV_IP")
HOME_LAT = float(os.getenv("HOME_LAT"))   # <-- put your own latitude here
HOME_LON = float(os.getenv("HOME_LON"))    # <-- and longitude (find them in Google/Apple Maps)

PICTURE_APP = "Picture"     # the TV app that shows uploaded images
USUAL_APP = "Weather"       # e.g. "Clock" = app to switch back to when you stop the script (None = leave as is)

RADIUS_NM = 15              # search radius, nautical miles
REFRESH_SECONDS = 30        # how often to fetch new flight data (keep >= 15)
CYCLE_SECONDS = 10          # how long each card stays on screen
MAX_CARDS = 3               # nearest planes to rotate through
SHOW_RADAR = True           # include a mini radar card in the rotation
SATELLITE_MAP = True        # satellite imagery behind the radar (needs internet on first run; tiles are cached)
MAP_BRIGHTNESS = 0.6        # 1.0 = full brightness, lower = darker map so planes stand out

TRAILS = True              # faint line behind each plane showing where it has been
TRAIL_MINUTES = 3           # how far back trails go (longer = lines cross the whole radar)
PHOTOS = True               # aircraft photo cards (needs:  pip3 install qrcode)
PHOTO_MAX_CARDS = 2         # photo cards for the nearest N planes
YOUR_CONTACT = os.getenv("YOUR_CONTACT")           # your email or name: sent to the photo service so it can identify the app

# Filters (None = off)
MIN_ALT_FT = None           # e.g. 500 to hide planes right on the ground
MAX_ALT_FT = None           # e.g. 10000 to skip high-altitude overflights
MAX_DIST_NM = None          # e.g. 8 to only show planes closer than this

SHOW_ROUTES = True          # origin -> destination (looked up by callsign)
SHOW_FLAGS = True           # country flag from the registration

# Alerts jump to the front of the rotation with a coloured header
ALERT_SQUAWKS = {"7700": "EMERGENCY", "7600": "RADIO FAILURE", "7500": "SQUAWK 7500"}
ALERT_MILITARY = True
ALERT_TYPES = {"A388", "B744", "B748", "A124", "A225", "A3ST", "A337"}
MAX_ALERT_CARDS = 2

# Night mode: dim the screen and slow updates between these hours (24h clock)
NIGHT_MODE = True
NIGHT_START = 23
NIGHT_END = 7
NIGHT_BRIGHTNESS = 5
DAY_BRIGHTNESS = 70         # restored in the morning / when you stop the script
NIGHT_REFRESH_SECONDS = 60
NIGHT_CYCLE_SECONDS = 30
# ========================================================

APIS = [
    "https://api.adsb.lol/v2/point/{lat}/{lon}/{r}",
    "https://api.airplanes.live/v2/point/{lat}/{lon}/{r}",
]
HEADERS = {"User-Agent": "smalltv-flight-tracker/1.0 (personal project)"}
LOGO_URL = "https://raw.githubusercontent.com/sexym0nk3y/airline-logos/main/logos/{code}.png"
FLAG_URL = "https://raw.githubusercontent.com/gosquared/flags/master/flags/flags-iso/flat/64/{iso}.png"
ROUTE_URL = "https://api.adsbdb.com/v0/callsign/{cs}"
# Satellite imagery: Sentinel-2 cloudless by EOX IT Services GmbH (https://s2maps.eu),
# free for non-commercial use with attribution (Contains modified Copernicus Sentinel data 2020).
MAP_URL = "https://tiles.maps.eox.at/wmts/1.0.0/s2cloudless-2020_3857/default/g/{z}/{y}/{x}.jpg"
MAP_MAX_ZOOM = 13
# Photos: planespotters.net public photo API. Terms require crediting the photographer on screen
# and giving viewers a way to reach the original photo page (we draw a QR code for that).
PHOTO_API = "https://api.planespotters.net/pub/photos/hex/{hex}"

HERE = os.path.dirname(os.path.abspath(__file__))
LOGO_DIR = os.path.join(HERE, "logo_cache")
FLAG_DIR = os.path.join(HERE, "flag_cache")
MAP_DIR = os.path.join(HERE, "map_cache")

SIZE = 240
BG = (10, 14, 24)
AMBER = (255, 176, 32)
WHITE = (240, 244, 250)
GREY = (140, 150, 170)
DIM = (90, 100, 120)
CYAN = (90, 200, 255)
GREEN = (90, 220, 120)
RED = (255, 100, 95)
HEADER_BG = (24, 30, 46)

# ------------------------------------------------------------------ lookup tables

AIRCRAFT_NAMES = {
    "A318": "Airbus A318", "A319": "Airbus A319", "A320": "Airbus A320", "A321": "Airbus A321",
    "A19N": "Airbus A319neo", "A20N": "Airbus A320neo", "A21N": "Airbus A321neo",
    "A306": "Airbus A300-600", "A310": "Airbus A310", "A332": "Airbus A330-200",
    "A333": "Airbus A330-300", "A338": "Airbus A330-800", "A339": "Airbus A330-900",
    "A343": "Airbus A340-300", "A346": "Airbus A340-600", "A359": "Airbus A350-900",
    "A35K": "Airbus A350-1000", "A388": "Airbus A380-800", "A3ST": "Airbus Beluga",
    "A337": "Airbus Beluga XL", "A400": "Airbus A400M", "A124": "Antonov An-124",
    "A225": "Antonov An-225",
    "B733": "Boeing 737-300", "B734": "Boeing 737-400", "B735": "Boeing 737-500",
    "B736": "Boeing 737-600", "B737": "Boeing 737-700", "B738": "Boeing 737-800",
    "B739": "Boeing 737-900", "B37M": "Boeing 737 MAX 7", "B38M": "Boeing 737 MAX 8",
    "B39M": "Boeing 737 MAX 9", "B3XM": "Boeing 737 MAX 10",
    "B744": "Boeing 747-400", "B748": "Boeing 747-8", "B752": "Boeing 757-200",
    "B753": "Boeing 757-300", "B762": "Boeing 767-200", "B763": "Boeing 767-300",
    "B764": "Boeing 767-400", "B772": "Boeing 777-200", "B77L": "Boeing 777-200LR",
    "B773": "Boeing 777-300", "B77W": "Boeing 777-300ER", "B788": "Boeing 787-8",
    "B789": "Boeing 787-9", "B78X": "Boeing 787-10", "BLCF": "Boeing Dreamlifter",
    "E170": "Embraer 170", "E75L": "Embraer 175", "E75S": "Embraer 175", "E190": "Embraer 190",
    "E195": "Embraer 195", "E290": "Embraer 190-E2", "E295": "Embraer 195-E2",
    "CRJ2": "Bombardier CRJ-200", "CRJ7": "Bombardier CRJ-700", "CRJ9": "Bombardier CRJ-900",
    "CRJX": "Bombardier CRJ-1000", "AT72": "ATR 72", "AT75": "ATR 72-500", "AT76": "ATR 72-600",
    "AT45": "ATR 42-500", "AT46": "ATR 42-600", "DH8D": "Dash 8 Q400", "DH8C": "Dash 8-300",
    "SF34": "Saab 340", "F100": "Fokker 100", "B190": "Beechcraft 1900",
    "C130": "Lockheed Hercules", "C17": "Boeing C-17", "C5M": "Lockheed C-5M", "K35R": "Boeing KC-135",
    "PC12": "Pilatus PC-12", "TBM9": "Daher TBM 900", "TBM8": "Daher TBM 850",
    "C172": "Cessna 172", "C152": "Cessna 152", "C182": "Cessna 182", "PA28": "Piper Cherokee",
    "SR22": "Cirrus SR22", "SR20": "Cirrus SR20", "DA40": "Diamond DA40", "DA42": "Diamond DA42",
    "BE20": "King Air 200", "BE9L": "King Air 90", "BE58": "Beechcraft Baron",
    "C25A": "Citation CJ2", "C25B": "Citation CJ3", "C25C": "Citation CJ4", "C510": "Citation Mustang",
    "C525": "Citation CJ1", "C550": "Citation II", "C560": "Citation V", "C56X": "Citation Excel",
    "C680": "Citation Sovereign", "C68A": "Citation Latitude", "C700": "Citation Longitude",
    "C750": "Citation X", "GLF4": "Gulfstream IV", "GLF5": "Gulfstream V", "GLF6": "Gulfstream G650",
    "GL5T": "Bombardier Global 5000", "GL6T": "Bombardier Global 6000", "GL7T": "Bombardier Global 7500",
    "GLEX": "Bombardier Global Express", "CL30": "Challenger 300", "CL35": "Challenger 350",
    "CL60": "Challenger 600", "E50P": "Embraer Phenom 100", "E55P": "Embraer Phenom 300",
    "LJ45": "Learjet 45", "LJ75": "Learjet 75", "FA7X": "Falcon 7X", "FA8X": "Falcon 8X",
    "F900": "Falcon 900", "F2TH": "Falcon 2000", "H25B": "Hawker 800", "PRM1": "Beechcraft Premier",
    "EC35": "Airbus H135", "EC45": "Airbus H145", "H160": "Airbus H160", "A109": "AW109",
    "A139": "AW139", "A169": "AW169", "A189": "AW189", "S76": "Sikorsky S-76", "S92": "Sikorsky S-92",
    "AS50": "Eurocopter AS350", "R44": "Robinson R44", "R22": "Robinson R22",
}

# Registration prefix (the part before the dash) -> ISO country code for the flag
REG_PREFIXES = {
    "G": "GB", "M": "GB", "VP": "GB", "VQ": "GB", "ZG": "GB", "EI": "IE", "EJ": "IE",
    "D": "DE", "F": "FR", "I": "IT", "EC": "ES", "CS": "PT", "CR": "PT", "PH": "NL", "OO": "BE",
    "LX": "LU", "HB": "CH", "OE": "AT", "SE": "SE", "LN": "NO", "OY": "DK", "OH": "FI", "TF": "IS",
    "ES": "EE", "YL": "LV", "LY": "LT", "SP": "PL", "OK": "CZ", "OM": "SK", "HA": "HU", "S5": "SI",
    "9A": "HR", "YU": "RS", "E7": "BA", "Z3": "MK", "ZA": "AL", "LZ": "BG", "YR": "RO", "ER": "MD",
    "4O": "ME", "SX": "GR", "5B": "CY", "9H": "MT", "TC": "TR", "RA": "RU", "UR": "UA", "EW": "BY",
    "UP": "KZ", "4K": "AZ", "4L": "GE", "EK": "AM",
    "A6": "AE", "A7": "QA", "A9C": "BH", "A4O": "OM", "9K": "KW", "HZ": "SA", "JY": "JO", "OD": "LB",
    "4X": "IL", "EP": "IR", "YI": "IQ", "SU": "EG", "ET": "ET", "ZS": "ZA", "5Y": "KE", "CN": "MA",
    "7T": "DZ", "TS": "TN", "5N": "NG", "9G": "GH", "5H": "TZ", "5X": "UG", "3B": "MU",
    "VT": "IN", "AP": "PK", "S2": "BD", "4R": "LK", "9N": "NP", "HS": "TH", "9M": "MY", "9V": "SG",
    "PK": "ID", "RP": "PH", "VN": "VN", "VH": "AU", "ZK": "NZ", "C": "CA",
    "PR": "BR", "PP": "BR", "PT": "BR", "PS": "BR", "LV": "AR", "LQ": "AR", "CC": "CL", "HK": "CO",
    "XA": "MX", "XB": "MX", "XC": "MX", "OB": "PE", "HP": "PA", "CX": "UY", "YV": "VE", "HC": "EC",
    "TG": "GT", "CU": "CU",
}


def reg_country(reg):
    """Registration -> ISO country code, or None if we can't tell."""
    reg = (reg or "").strip().upper()
    if not reg:
        return None
    if len(reg) > 1 and reg[0] == "N" and reg[1].isdigit():
        return "US"
    if reg.startswith("JA") and len(reg) > 2 and reg[2].isdigit():
        return "JP"
    if reg.startswith("HL") and len(reg) > 2 and reg[2].isdigit():
        return "KR"
    if "-" not in reg:
        return None
    prefix, rest = reg.split("-", 1)
    if prefix == "B":
        if rest[:1] in ("H", "K", "L"):
            return "HK"
        if rest[:1] == "M":
            return "MO"
        return "TW" if (rest[:1] == "1" and len(rest) == 5) else "CN"
    return REG_PREFIXES.get(prefix)


# ------------------------------------------------------------------ small helpers

def font(size, bold=False):
    paths = [
        "/System/Library/Fonts/Helvetica.ttc",
        "/System/Library/Fonts/Supplemental/Arial Bold.ttf" if bold else "/System/Library/Fonts/Supplemental/Arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in paths:
        try:
            if p.endswith(".ttc"):
                return ImageFont.truetype(p, size, index=1 if bold else 0)
            return ImageFont.truetype(p, size)
        except OSError:
            continue
    return ImageFont.load_default()


def fit_font(draw, text, max_width, start_size, bold=False, min_size=10):
    size = start_size
    while size > min_size:
        f = font(size, bold)
        if draw.textlength(text, font=f) <= max_width:
            return f
        size -= 2
    return font(min_size, bold)


def haversine_nm(lat1, lon1, lat2, lon2):
    r = 3440.065
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


def bearing_deg(lat1, lon1, lat2, lon2):
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dl = math.radians(lon2 - lon1)
    y = math.sin(dl) * math.cos(p2)
    x = math.cos(p1) * math.sin(p2) - math.sin(p1) * math.cos(p2) * math.cos(dl)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def compass(deg):
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int((deg + 22.5) // 45) % 8]


def is_night():
    if not NIGHT_MODE:
        return False
    h = datetime.now().hour
    if NIGHT_START > NIGHT_END:
        return h >= NIGHT_START or h < NIGHT_END
    return NIGHT_START <= h < NIGHT_END


def num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


# ------------------------------------------------------------------ flight data

def fetch_planes():
    data, last_error = None, None
    for template in APIS:
        url = template.format(lat=HOME_LAT, lon=HOME_LON, r=RADIUS_NM)
        try:
            resp = requests.get(url, headers=HEADERS, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            break
        except (requests.RequestException, ValueError) as e:
            last_error = e
            print(f"  {template.split('/')[2]} failed: {e}")
    if data is None:
        raise requests.RequestException(f"all flight sources failed ({last_error})")
    planes = []
    for a in data.get("ac") or []:
        if not (num(a.get("lat")) and num(a.get("lon"))):
            continue
        if a.get("alt_baro") == "ground":
            continue
        a["_dist"] = haversine_nm(HOME_LAT, HOME_LON, a["lat"], a["lon"])
        a["_bearing"] = bearing_deg(HOME_LAT, HOME_LON, a["lat"], a["lon"])
        planes.append(a)
    planes.sort(key=lambda p: p["_dist"])
    update_trails(planes)
    return planes


def passes_filters(a):
    alt = a.get("alt_baro")
    if num(alt):
        if MIN_ALT_FT is not None and alt < MIN_ALT_FT:
            return False
        if MAX_ALT_FT is not None and alt > MAX_ALT_FT:
            return False
    if MAX_DIST_NM is not None and a["_dist"] > MAX_DIST_NM:
        return False
    return True


def callsign_of(a):
    return (a.get("flight") or "").strip() or a.get("r") or (a.get("hex") or "?").upper()


def aircraft_name(a):
    t = a.get("t") or ""
    if t in AIRCRAFT_NAMES:
        return AIRCRAFT_NAMES[t]
    desc = (a.get("desc") or "").strip()
    return desc.title() if desc else t


def vertical_rate(a):
    for key in ("baro_rate", "geom_rate"):
        if num(a.get(key)):
            return a[key]
    return None


def alert_for(a):
    """Returns (label, colour, priority) if this aircraft deserves an alert card."""
    sq = str(a.get("squawk") or "")
    if sq in ALERT_SQUAWKS:
        return (f"{ALERT_SQUAWKS[sq]} {sq}" if not ALERT_SQUAWKS[sq].endswith(sq) else ALERT_SQUAWKS[sq],
                (200, 30, 30), 0)
    if ALERT_MILITARY:
        try:
            if int(a.get("dbFlags") or 0) & 1:
                return ("MILITARY AIRCRAFT", (190, 110, 10), 1)
        except (TypeError, ValueError):
            pass
    if (a.get("t") or "") in ALERT_TYPES:
        return (f"RARE: {aircraft_name(a).upper()}", (110, 60, 200), 2)
    return None


# ------------------------------------------------------------------ logos, flags, routes

_no_logo = set()
_flag_mem = {}
_route_cache = {}       # callsign -> (origin, dest) or None
_route_retry_at = {}    # callsign -> time after which a failed lookup may be retried


def airline_code(callsign):
    cs = (callsign or "").strip().upper()
    if len(cs) >= 4 and cs[:3].isalpha() and cs[3].isdigit():
        return cs[:3]
    return None


def get_logo(code, size):
    if not code or code in _no_logo:
        return None
    os.makedirs(LOGO_DIR, exist_ok=True)
    path = os.path.join(LOGO_DIR, f"{code}.png")
    if not os.path.exists(path):
        try:
            resp = requests.get(LOGO_URL.format(code=code), headers=HEADERS, timeout=6)
            if resp.status_code != 200:
                _no_logo.add(code)
                return None
            with open(path, "wb") as f:
                f.write(resp.content)
        except requests.RequestException:
            return None
    try:
        logo = Image.open(path).convert("RGBA")
    except OSError:
        _no_logo.add(code)
        return None
    logo.thumbnail((size, size), Image.LANCZOS)
    return logo


def get_flag(iso, height):
    if not SHOW_FLAGS or not iso:
        return None
    key = (iso, height)
    if key in _flag_mem:
        return _flag_mem[key]
    os.makedirs(FLAG_DIR, exist_ok=True)
    path = os.path.join(FLAG_DIR, f"{iso}.png")
    if not os.path.exists(path):
        try:
            resp = requests.get(FLAG_URL.format(iso=iso), headers=HEADERS, timeout=6)
            if resp.status_code != 200:
                _flag_mem[key] = None
                return None
            with open(path, "wb") as f:
                f.write(resp.content)
        except requests.RequestException:
            return None
    try:
        im = Image.open(path).convert("RGBA")
    except OSError:
        _flag_mem[key] = None
        return None
    bbox = im.getchannel("A").getbbox()
    if bbox:
        im = im.crop(bbox)
    width = max(1, round(im.width * height / im.height))
    im = im.resize((width, height), Image.LANCZOS)
    _flag_mem[key] = im
    return im


def get_route(callsign):
    """(origin, destination) airport codes for a callsign, or None."""
    cs = (callsign or "").strip().upper()
    if not SHOW_ROUTES or len(cs) < 3:
        return None
    if cs in _route_cache:
        return _route_cache[cs]
    if time.time() < _route_retry_at.get(cs, 0):
        return None
    try:
        resp = requests.get(ROUTE_URL.format(cs=cs), headers=HEADERS, timeout=6)
        if resp.status_code == 404:
            _route_cache[cs] = None
            return None
        resp.raise_for_status()
        body = resp.json().get("response")
        fr = body.get("flightroute") if isinstance(body, dict) else None
        if not fr:
            _route_cache[cs] = None
            return None
        o, d = fr["origin"], fr["destination"]
        origin = o.get("iata_code") or o.get("icao_code")
        dest = d.get("iata_code") or d.get("icao_code")
        # A route that starts and ends at the same airport is a stale/reused callsign.
        route = (origin, dest) if origin and dest and origin != dest else None
        _route_cache[cs] = route
        return route
    except (requests.RequestException, ValueError, KeyError, TypeError, AttributeError):
        _route_retry_at[cs] = time.time() + 120
        return None


# ------------------------------------------------------------------ card drawing

def draw_trend_arrow(d, cx, cy, rate, s=9):
    if rate is None or abs(rate) < 300:
        d.rectangle([cx - s, cy - 2, cx + s, cy + 2], fill=DIM)
    elif rate > 0:
        d.polygon([(cx, cy - s), (cx - s, cy + s), (cx + s, cy + s)], fill=GREEN)
    else:
        d.polygon([(cx, cy + s), (cx - s, cy - s), (cx + s, cy - s)], fill=RED)


def render_plane(a, pos, total, alert=None):
    img = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(img)

    header = "NEAREST AIRCRAFT" if pos == 0 else "NEXT NEAREST"
    header_bg, header_fg = HEADER_BG, AMBER
    if alert:
        header, header_bg, header_fg = alert[0], alert[1], WHITE
    d.rectangle([0, 0, SIZE, 28], fill=header_bg)
    d.text((12, 14), header, font=fit_font(d, header, SIZE - 24, 14, True), fill=header_fg, anchor="lm")

    callsign = callsign_of(a)
    reg = a.get("r") or ""

    # Logo tile (top right); text beside it shrinks to fit.
    text_width = SIZE - 24
    logo = get_logo(airline_code(callsign), 46)
    if logo is not None:
        tile = (SIZE - 12 - 58, 34, SIZE - 12, 34 + 58)
        d.rounded_rectangle(tile, radius=10, fill=(245, 247, 250))
        img.paste(logo, (tile[0] + (58 - logo.width) // 2, tile[1] + (58 - logo.height) // 2), logo)
        text_width = tile[0] - 12 - 8

    d.text((12, 52), callsign, font=fit_font(d, callsign, text_width, 40, True, 16), fill=WHITE, anchor="lm")
    name = aircraft_name(a)
    d.text((12, 82), name, font=fit_font(d, name, text_width, 16), fill=GREY, anchor="lm")

    # Registration with flag
    x = 12
    flag = get_flag(reg_country(reg), 15)
    if flag is not None:
        img.paste(flag, (x, 104 - flag.height // 2), flag)
        x += flag.width + 8
    if reg:
        d.text((x, 104), reg, font=font(16), fill=GREY, anchor="lm")

    # Route
    route = get_route(callsign)
    if route:
        f = font(24, True)
        x = 12
        d.text((x, 130), route[0], font=f, fill=WHITE, anchor="lm")
        x += d.textlength(route[0], font=f) + 6
        kind = icon_kind(a)
        icon = plane_icon(AMBER, 90, 20, "airliner" if kind == "heli" else kind)
        img.paste(icon, (int(x), 130 - icon.height // 2), icon)
        x += icon.width + 4
        d.text((x, 130), route[1], font=f, fill=WHITE, anchor="lm")
    else:
        d.text((12, 130), "ROUTE UNKNOWN", font=font(13, True), fill=DIM, anchor="lm")

    d.line([12, 146, SIZE - 12, 146], fill=(40, 48, 68), width=1)

    # Altitude + trend
    alt = a.get("alt_baro")
    alt_text = f"{int(alt):,} ft" if num(alt) else "--"
    d.text((12, 168), "ALT", font=font(13, True), fill=GREY, anchor="lm")
    d.text((52, 168), alt_text, font=fit_font(d, alt_text, 140, 30, True, 18), fill=CYAN, anchor="lm")
    draw_trend_arrow(d, SIZE - 24, 168, vertical_rate(a))

    # Speed + distance
    gs = a.get("gs")
    spd_text = f"{int(gs)} kt" if num(gs) else "--"
    dist_text = f"{a['_dist'] * 1.852:.1f} km"
    d.text((12, 198), "SPD", font=font(13, True), fill=GREY, anchor="lm")
    d.text((46, 198), spd_text, font=fit_font(d, spd_text, 70, 20, True, 12), fill=CYAN, anchor="lm")
    d.text((124, 198), "DIST", font=font(13, True), fill=GREY, anchor="lm")
    d.text((162, 198), dist_text, font=fit_font(d, dist_text, 68, 20, True, 12), fill=CYAN, anchor="lm")

    # Footer
    d.line([12, 216, SIZE - 12, 216], fill=(40, 48, 68), width=1)
    d.text((12, 229), f"Look {compass(a['_bearing'])}", font=font(16, True), fill=AMBER, anchor="lm")
    if total > 1:
        d.text((SIZE - 12, 229), f"{pos + 1}/{total}", font=font(14), fill=GREY, anchor="rm")

    if alert:
        d.rectangle([0, 0, SIZE - 1, SIZE - 1], outline=alert[1], width=3)
    return img


RADAR_CX, RADAR_CY, RADAR_R, RADAR_TOP = 120, 136, 98, 28

# --- satellite background ---------------------------------------------------

_map_bg = None
_map_retry_at = 0.0


def _world_px(lat, lon, z):
    """Web Mercator: lat/lon -> pixel coordinates on the whole-world map at zoom z."""
    n = 256 * 2 ** z
    s = math.sin(math.radians(lat))
    x = (lon + 180.0) / 360.0 * n
    y = (0.5 - math.log((1 + s) / (1 - s)) / (4 * math.pi)) * n
    return x, y


def _get_tile(z, x, y):
    """One 256x256 map tile (cached on disk). None if the server has no such tile."""
    os.makedirs(MAP_DIR, exist_ok=True)
    path = os.path.join(MAP_DIR, f"{z}_{x}_{y}.jpg")
    if os.path.exists(path):
        try:
            return Image.open(path).convert("RGB")
        except OSError:
            os.remove(path)
    resp = requests.get(MAP_URL.format(z=z, x=x, y=y), headers=HEADERS, timeout=8)
    if resp.status_code != 200:
        return None
    with open(path, "wb") as f:
        f.write(resp.content)
    return Image.open(io.BytesIO(resp.content)).convert("RGB")


def build_map_background():
    """Satellite image (240 x 212) centred on home, scaled to match the radar."""
    width, height = SIZE, SIZE - RADAR_TOP
    disp_mpp = RADIUS_NM * 1852.0 / RADAR_R              # metres per screen pixel
    mpp0 = 156543.03392 * math.cos(math.radians(HOME_LAT))
    z = max(0, min(MAP_MAX_ZOOM, math.ceil(math.log2(mpp0 / disp_mpp))))
    f = (mpp0 / 2 ** z) / disp_mpp                        # screen px per source px

    hx, hy = _world_px(HOME_LAT, HOME_LON, z)
    left = hx - RADAR_CX / f
    top = hy - (RADAR_CY - RADAR_TOP) / f
    right = left + width / f
    bottom = top + height / f

    tx0, tx1 = int(left // 256), int(right // 256)
    ty0, ty1 = int(top // 256), int(bottom // 256)
    mosaic = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256), (30, 36, 48))
    for ty in range(ty0, ty1 + 1):
        for tx in range(tx0, tx1 + 1):
            tile = _get_tile(z, tx, ty)
            if tile is not None:
                mosaic.paste(tile, ((tx - tx0) * 256, (ty - ty0) * 256))

    box = (left - tx0 * 256, top - ty0 * 256, right - tx0 * 256, bottom - ty0 * 256)
    bg = mosaic.resize((width, height), Image.LANCZOS, box=box)
    return ImageEnhance.Brightness(bg).enhance(MAP_BRIGHTNESS)


def get_map_background():
    """The cached satellite background, or None if it's off or couldn't be fetched."""
    global _map_bg, _map_retry_at
    if not SATELLITE_MAP:
        return None
    if _map_bg is not None:
        return _map_bg
    if time.time() < _map_retry_at:
        return None
    try:
        _map_bg = build_map_background()
        print("  satellite map ready")
    except (requests.RequestException, OSError, ValueError) as e:
        print(f"  satellite map unavailable ({e}); using plain radar, will retry in 10 min")
        _map_retry_at = time.time() + 600
    return _map_bg


# --- aeroplane icons by type -------------------------------------------------

def _sym(right, tail_y, nose_y=-1.0):
    """Build a symmetric outline from its right-hand side (nose and tail are on the centre line)."""
    return [(0.0, nose_y)] + right + [(0.0, tail_y)] + [(-x, y) for x, y in reversed(right)]


PLANE_SHAPES = {
    "airliner": _sym([(0.12, -0.70), (0.12, -0.20), (1.00, 0.25), (1.00, 0.42), (0.12, 0.22),
                      (0.12, 0.60), (0.45, 0.88), (0.45, 1.00)], 0.90),
    "heavy":    _sym([(0.11, -0.75), (0.11, -0.25), (1.00, 0.38), (1.00, 0.55), (0.11, 0.22),
                      (0.11, 0.64), (0.52, 0.90), (0.52, 1.00)], 0.93),
    "bizjet":   _sym([(0.09, -0.70), (0.09, -0.10), (0.78, 0.38), (0.78, 0.52), (0.09, 0.30),
                      (0.09, 0.72), (0.36, 0.93), (0.36, 1.00)], 0.92),
    "light":    _sym([(0.10, -0.85), (0.12, -0.20), (1.00, -0.20), (1.00, 0.08), (0.12, 0.10),
                      (0.10, 0.65), (0.42, 0.72), (0.42, 0.92)], 0.95),
}
ICON_SCALE = {"heavy": 1.25, "airliner": 1.0, "bizjet": 0.85, "light": 0.8, "heli": 1.0}

HELI_TYPES = {"EC35", "EC45", "EC30", "EC20", "EC55", "H160", "H135", "H145", "A109", "A119", "A139",
              "A169", "A189", "S76", "S92", "S61", "S64", "AS50", "AS55", "AS65", "AS32", "AS3B",
              "R44", "R22", "R66", "B06", "B407", "B412", "B429", "B505", "H500", "H60", "NH90",
              "MI8", "LYNX", "PUMA", "SCOUT", "GAZL", "EN28", "EXPL"}
LIGHT_TYPES = {"C172", "C152", "C182", "C206", "C208", "C210", "PA28", "PA31", "PA34", "PA38", "PA44",
               "PA46", "P28A", "P28R", "SR20", "SR22", "DA20", "DA40", "DA42", "DA62", "TB20", "TB10",
               "TOBA", "BE33", "BE35", "BE36", "BE58", "BE55", "M20P", "M20T", "AA5", "G115", "PC12",
               "TBM7", "TBM8", "TBM9", "GLID", "RV7", "RV8", "RV9", "EVSS", "SKPA", "P180"}
BIZ_TYPES = {"C25A", "C25B", "C25C", "C25M", "C510", "C525", "C550", "C560", "C56X", "C680", "C68A",
             "C700", "C750", "GLF2", "GLF3", "GLF4", "GLF5", "GLF6", "GL5T", "GL6T", "GL7T", "GL8T",
             "GLEX", "CL30", "CL35", "CL60", "CL64", "E50P", "E55P", "E545", "E550", "LJ35", "LJ40",
             "LJ45", "LJ55", "LJ60", "LJ75", "FA50", "FA6X", "FA7X", "FA8X", "F900", "F2TH", "H25B",
             "H25C", "PRM1", "BE40", "HDJT", "SF50"}
REGIONAL_TYPES = {"AT72", "AT75", "AT76", "AT45", "AT46", "DH8A", "DH8B", "DH8C", "DH8D", "SF34",
                  "B190", "JS41", "E120", "F50", "SB20"}
HEAVY_TYPES = {"A306", "A332", "A333", "A338", "A339", "A342", "A343", "A345", "A346", "A359", "A35K",
               "A388", "B744", "B748", "B762", "B763", "B764", "B772", "B77L", "B773", "B77W", "B788",
               "B789", "B78X", "A124", "A225", "C5M", "C17", "BLCF", "A3ST", "A337", "K35R", "KC10",
               "MD11", "IL76", "A400"}


def icon_kind(a):
    t = (a.get("t") or "").upper()
    cat = (a.get("category") or "").upper()
    if t in HELI_TYPES or cat == "A7":
        return "heli"
    if t in REGIONAL_TYPES:
        return "airliner"
    if t in LIGHT_TYPES or cat in ("A1", "B1", "B4"):
        return "light"
    if t in BIZ_TYPES:
        return "bizjet"
    if t in HEAVY_TYPES or cat == "A5":
        return "heavy"
    if cat == "A2":
        return "bizjet"
    return "airliner"


def _draw_heli(d, c, u, fill, grow):
    """Top-down helicopter: body, tail boom, tail fin and a main rotor cross."""
    g = grow
    d.ellipse([c - 0.34 * u * g, c - 0.55 * u * g, c + 0.34 * u * g, c + 0.40 * u * g], fill=fill)
    d.rectangle([c - 0.08 * u * g, c + 0.20 * u, c + 0.08 * u * g, c + 1.00 * u], fill=fill)
    d.rectangle([c - 0.22 * u * g, c + 0.90 * u, c + 0.22 * u * g, c + 1.02 * u * g], fill=fill)
    width = max(3, int(0.15 * u * g))
    for ang in (20.0, 110.0):
        dx, dy = math.cos(math.radians(ang)) * 0.90 * u, math.sin(math.radians(ang)) * 0.90 * u
        d.line([c - dx, c - 0.08 * u - dy, c + dx, c - 0.08 * u + dy], fill=fill, width=width)


_icon_cache = {}


def plane_icon(colour, heading, wingspan, kind="airliner"):
    """Small anti-aliased aircraft silhouette with a dark outline, rotated to the given heading."""
    key = (colour, int(round(heading / 10.0)) % 36, wingspan, kind)
    if key in _icon_cache:
        return _icon_cache[key]
    S = 4                                    # draw big, shrink for smooth edges
    ws = wingspan * ICON_SCALE.get(kind, 1.0)
    canvas = int(ws * S * 1.7)
    c = canvas / 2
    half = ws * S / 2
    im = Image.new("RGBA", (canvas, canvas), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind == "heli":
        _draw_heli(d, c, half, (0, 0, 0, 230), 1.35)
        _draw_heli(d, c, half, colour + (255,), 1.0)
    else:
        shape = PLANE_SHAPES.get(kind, PLANE_SHAPES["airliner"])
        for scale, fill in ((1.22, (0, 0, 0, 230)), (1.0, colour + (255,))):
            d.polygon([(c + px * half * scale, c + py * half * scale) for px, py in shape], fill=fill)
    im = im.rotate(-heading, resample=Image.BICUBIC)
    im = im.resize((canvas // S, canvas // S), Image.LANCZOS)
    _icon_cache[key] = im
    return im


# --- trails -------------------------------------------------------------------

_trails = {}      # hex -> deque of (timestamp, lat, lon), oldest first


def offset_point(lat, lon, brg, dist_nm):
    """Point reached from (lat, lon) travelling dist_nm along bearing brg."""
    d = dist_nm / 3440.065
    b, p1, l1 = math.radians(brg), math.radians(lat), math.radians(lon)
    p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
    l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1), math.cos(d) - math.sin(p1) * math.sin(p2))
    return math.degrees(p2), math.degrees(l2)


def update_trails(planes):
    now = time.time()
    ttl = TRAIL_MINUTES * 60
    for a in planes:
        key = a.get("hex")
        if not key:
            continue
        dq = _trails.setdefault(key, deque())
        if not dq or (dq[-1][1], dq[-1][2]) != (a["lat"], a["lon"]):
            dq.append((now, a["lat"], a["lon"]))
    for key in list(_trails):
        dq = _trails[key]
        while dq and dq[0][0] < now - ttl:
            dq.popleft()
        if not dq:
            del _trails[key]


def draw_trails(img, planes):
    """Fading line behind each plane, clipped to the radar circle."""
    if not TRAILS:
        return img
    cx, cy, R = RADAR_CX, RADAR_CY, RADAR_R
    scale = R / max(RADIUS_NM, 1)
    overlay = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    od = ImageDraw.Draw(overlay)
    drew = False
    for i, a in enumerate(planes):
        pts = _trails.get(a.get("hex"))
        if not pts or len(pts) < 2:
            continue
        xy = []
        for _, lat, lon in pts:
            dist = haversine_nm(HOME_LAT, HOME_LON, lat, lon)
            b = math.radians(bearing_deg(HOME_LAT, HOME_LON, lat, lon))
            xy.append((cx + math.sin(b) * dist * scale, cy - math.cos(b) * dist * scale))
        colour = AMBER if i == 0 else CYAN
        n = len(xy) - 1
        for k in range(n):
            alpha = int(50 + 170 * (k + 1) / n)
            od.line([xy[k], xy[k + 1]], fill=colour + (alpha,), width=2)
        drew = True
    if not drew:
        return img
    circle = Image.new("L", (SIZE, SIZE), 0)
    ImageDraw.Draw(circle).ellipse([cx - R, cy - R, cx + R, cy + R], fill=255)
    overlay.putalpha(ImageChops.multiply(overlay.getchannel("A"), circle))
    return Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")


# --- the radar card ---------------------------------------------------------

def render_radar(planes):
    cx, cy, R = RADAR_CX, RADAR_CY, RADAR_R
    img = Image.new("RGB", (SIZE, SIZE), BG)
    bg = get_map_background()
    if bg is not None:
        img.paste(bg, (0, RADAR_TOP))
        # Dim everything outside the radar circle so the circle stands out.
        mask = Image.new("L", (SIZE, SIZE), 0)
        ImageDraw.Draw(mask).ellipse([cx - R, cy - R, cx + R, cy + R], fill=255)
        img = Image.composite(img, ImageEnhance.Brightness(img).enhance(0.55), mask)
    d = ImageDraw.Draw(img)

    d.rectangle([0, 0, SIZE, RADAR_TOP], fill=HEADER_BG)
    d.text((12, 14), "RADAR", font=font(14, True), fill=AMBER, anchor="lm")
    d.text((SIZE - 12, 14), f"{len(planes)} aircraft", font=font(14), fill=GREY, anchor="rm")

    ring = (190, 210, 235) if bg is not None else (38, 56, 78)
    for k in (1, 2, 3):
        r = R * k / 3
        d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=ring, width=1)
    d.line([cx - R, cy, cx + R, cy], fill=ring)
    d.line([cx, cy - R, cx, cy + R], fill=ring)
    d.text((cx, cy - R - 1), "N", font=font(11, True), fill=WHITE, anchor="mb", stroke_width=2, stroke_fill=(0, 0, 0))
    d.text((6, SIZE - 6), f"{RADIUS_NM} nm", font=font(11, True), fill=WHITE, anchor="lb",
           stroke_width=2, stroke_fill=(0, 0, 0))
    if bg is not None:
        d.text((SIZE - 4, SIZE - 4), "\u00a9 EOX Sentinel-2 cloudless", font=font(9), fill=(220, 225, 235),
               anchor="rb", stroke_width=1, stroke_fill=(0, 0, 0))

    img = draw_trails(img, planes)
    d = ImageDraw.Draw(img)
    d.ellipse([cx - 4, cy - 4, cx + 4, cy + 4], outline=WHITE, width=2)

    scale = R / max(RADIUS_NM, 1)
    # Draw far planes first so the nearest ends up on top.
    for i in reversed(range(len(planes))):
        a = planes[i]
        b = math.radians(a["_bearing"])
        r = min(a["_dist"] * scale, R)
        x, y = cx + math.sin(b) * r, cy - math.cos(b) * r
        colour = AMBER if i == 0 else CYAN
        if num(a.get("track")):
            icon = plane_icon(colour, a["track"], 20 if i == 0 else 15, icon_kind(a))
            img.paste(icon, (int(round(x - icon.width / 2)), int(round(y - icon.height / 2))), icon)
        else:
            rad = 5 if i == 0 else 4
            d.ellipse([x - rad, y - rad, x + rad, y + rad], fill=colour, outline=(0, 0, 0))
        if i < 3:
            label = callsign_of(a)
            f = font(11, True)
            w = d.textlength(label, font=f)
            lx = min(max(x + 11, 4), SIZE - w - 4)
            ly = min(max(y, RADAR_TOP + 10), SIZE - 14)
            d.text((lx, ly), label, font=f, fill=WHITE, anchor="lm", stroke_width=2, stroke_fill=(0, 0, 0))
    return img


# --- aircraft photos ----------------------------------------------------------

_photo_cache = {}        # hex -> dict(img, who, link, qr) or None. Kept in memory only, not on disk.
_photo_retry_at = {}


def _photo_headers():
    who = f"; {YOUR_CONTACT}" if YOUR_CONTACT else ""
    return {"User-Agent": f"smalltv-flight-tracker/1.0 (personal flight display{who})"}


def make_qr(link):
    """QR code image for a link, or None if it can't be made small enough for the card."""
    try:
        q = qrcode.QRCode(version=None, error_correction=qrcode.constants.ERROR_CORRECT_L,
                          box_size=2, border=1)
        q.add_data(link)
        q.make(fit=True)
        im = q.make_image(fill_color="black", back_color="white").convert("RGB")
    except (ValueError, OSError):
        return None
    return im if im.width <= 90 else None


def get_photo(a):
    """Latest photo for this aircraft from planespotters.net, with photographer credit and link."""
    if not PHOTOS or qrcode is None:
        return None
    hexid = (a.get("hex") or "").strip().upper()
    if not hexid or hexid.startswith("~"):
        return None
    if hexid in _photo_cache:
        return _photo_cache[hexid]
    if time.time() < _photo_retry_at.get(hexid, 0):
        return None
    try:
        resp = requests.get(PHOTO_API.format(hex=hexid), headers=_photo_headers(), timeout=6)
        if resp.status_code == 404:
            _photo_cache[hexid] = None
            return None
        resp.raise_for_status()
        photos = resp.json().get("photos") or []
        p = photos[0] if photos else {}
        src = (p.get("thumbnail_large") or p.get("thumbnail") or {}).get("src")
        link, who = p.get("link"), (p.get("photographer") or "").strip()
        # The terms require a photographer credit and a link, so skip photos without both.
        if not (src and link and who):
            _photo_cache[hexid] = None
            return None
        ir = requests.get(src, headers=_photo_headers(), timeout=8)
        ir.raise_for_status()
        im = Image.open(io.BytesIO(ir.content)).convert("RGB")
        qr = make_qr(link)
        entry = {"img": im, "who": who, "link": link, "qr": qr} if qr is not None else None
        _photo_cache[hexid] = entry
        return entry
    except (requests.RequestException, ValueError, OSError, KeyError, TypeError, AttributeError):
        _photo_retry_at[hexid] = time.time() + 300
        return None


def wrap_text(d, text, f, max_w, max_lines):
    lines, cur = [], ""
    for word in text.split():
        trial = (cur + " " + word).strip()
        if d.textlength(trial, font=f) <= max_w or not cur:
            cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    if len(lines) > max_lines:
        lines = lines[:max_lines]
        lines[-1] = lines[-1].rstrip() + "\u2026"
    return lines


def render_photo(a, photo):
    img = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(img)
    title = f"{callsign_of(a)}  {aircraft_name(a)}".strip()
    d.rectangle([0, 0, SIZE, 28], fill=HEADER_BG)
    d.text((12, 14), title, font=fit_font(d, title, SIZE - 24, 14, True), fill=AMBER, anchor="lm")

    # Photo: scale to the card width, crop to the middle band.
    p = photo["img"]
    ph = max(1, round(p.height * SIZE / p.width))
    p = p.resize((SIZE, ph), Image.LANCZOS)
    band = 124
    top = max(0, (ph - band) // 2)
    p = p.crop((0, top, SIZE, top + min(band, ph)))
    img.paste(p, (0, 28))

    # Credit + QR code (required by the photo service's terms).
    qr = photo["qr"]
    qx, qy = SIZE - 8 - qr.width, 152 + (88 - qr.height) // 2
    img.paste(qr, (qx, qy))
    text_w = qx - 10 - 8
    f = font(14, True)
    lines = wrap_text(d, "\u00a9 " + photo["who"], f, text_w, 2)
    if any(d.textlength(t, font=f) > text_w for t in lines):
        f = font(11, True)
    y = 168
    for line in lines:
        d.text((10, y), line, font=f, fill=WHITE, anchor="lm")
        y += 18
    d.text((10, 212), "planespotters.net", font=font(12), fill=GREY, anchor="lm")
    d.text((10, 227), "scan for full photo", font=font(11), fill=DIM, anchor="lm")
    return img


def render_message(title, sub=""):
    img = Image.new("RGB", (SIZE, SIZE), BG)
    d = ImageDraw.Draw(img)
    d.text((SIZE // 2, 100), title, font=fit_font(d, title, SIZE - 24, 26, True), fill=AMBER, anchor="mm")
    if sub:
        d.text((SIZE // 2, 136), sub, font=fit_font(d, sub, SIZE - 24, 18), fill=GREY, anchor="mm")
    return img


def build_cards(planes_all):
    planes = [a for a in planes_all if passes_filters(a)]

    alerts = []
    for a in planes_all:
        if MAX_DIST_NM is not None and a["_dist"] > MAX_DIST_NM:
            continue
        al = alert_for(a)
        if al:
            alerts.append((al[2], a["_dist"], a, al))
    alerts.sort(key=lambda t: (t[0], t[1]))
    alerts = alerts[:MAX_ALERT_CARDS]

    cards = [render_plane(a, 0, 1, alert=al) for _, _, a, al in alerts]
    alert_ids = {id(a) for _, _, a, _ in alerts}

    normal = [a for a in planes if id(a) not in alert_ids][:MAX_CARDS]
    for i, a in enumerate(normal):
        cards.append(render_plane(a, i, len(planes)))
        if i < PHOTO_MAX_CARDS:
            photo = get_photo(a)
            if photo:
                cards.append(render_photo(a, photo))

    if SHOW_RADAR and planes_all and (normal or alerts):
        cards.append(render_radar(planes_all))
    if not cards:
        filters = any(v is not None for v in (MIN_ALT_FT, MAX_ALT_FT, MAX_DIST_NM))
        cards = [render_message("NO AIRCRAFT", f"within {RADIUS_NM} nm" + (" (filters on)" if filters else ""))]
    return cards


# ------------------------------------------------------------------ talking to the TV

def tv_get(path):
    return requests.get(f"http://{TV_IP}{path}", timeout=10).text


_slot_state = {}    # slot -> (image hash, filename on the TV)
_dimmed = False


def push_slot(slot, img):
    """Upload the card for this slot if it changed, then tell the TV to show it."""
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=88)
    data = buf.getvalue()
    digest = hashlib.md5(data).hexdigest()
    old_digest, old_name = _slot_state.get(slot, (None, None))
    if digest != old_digest:
        # Alternate between two filenames so the TV never reads a half-written file.
        name = f"card_{slot}_{1 if old_name and old_name.endswith('_0.jpg') else 0}.jpg"
        resp = requests.post(
            f"http://{TV_IP}/doUpload?dir=/image/",
            files={"file": (name, data, "image/jpeg")},
            timeout=15,
        )
        resp.raise_for_status()
        _slot_state[slot] = (digest, name)
    else:
        name = old_name
    result = tv_get(f"/set?img=/image/{name}")
    if "OK" not in result:
        print(f"  warning: TV replied {result!r} when setting image")


def apply_brightness(night):
    global _dimmed
    if night and not _dimmed:
        tv_get(f"/set?brt={NIGHT_BRIGHTNESS}")
        _dimmed = True
        print("  night mode: dimmed")
    elif not night and _dimmed:
        tv_get(f"/set?brt={DAY_BRIGHTNESS}")
        _dimmed = False
        print("  day mode: brightness restored")


def restore_tv():
    try:
        if _dimmed:
            tv_get(f"/set?brt={DAY_BRIGHTNESS}")
        if USUAL_APP:
            reply = tv_get(f"/set?open_app={USUAL_APP}")
            print(f"Switched TV back to {USUAL_APP} (TV replied: {reply!r}).")
    except requests.RequestException as e:
        print(f"Couldn't switch the TV back: {e}")


# ------------------------------------------------------------------ main

def sample_planes():
    for cs, route in {"BAW123": ("LHR", "JFK"), "EZY45AB": ("LGW", "AMS"), "UAE7": ("DXB", "LHR"),
                      "VIR9": ("LHR", "LAX")}.items():
        _route_cache[cs] = route
    planes = [
        {"flight": "BAW123 ", "t": "A320", "r": "G-EUYA", "alt_baro": 4200, "gs": 210, "baro_rate": 1800,
         "_dist": 3.4, "_bearing": 310, "track": 280, "hex": "a1"},
        {"flight": "EZY45AB ", "t": "A319", "r": "G-EZBA", "alt_baro": 2800, "gs": 165, "baro_rate": -900,
         "_dist": 5.2, "_bearing": 95, "track": 250, "hex": "a2"},
        {"flight": "N123AB", "t": "C172", "r": "N123AB", "alt_baro": 1500, "gs": 95, "baro_rate": 0,
         "_dist": 7.0, "_bearing": 180, "track": 10, "hex": "a3"},
        {"flight": "UAE7", "t": "A388", "r": "A6-EVA", "alt_baro": 6100, "gs": 250, "baro_rate": 2200,
         "_dist": 9.0, "_bearing": 220, "track": 90, "hex": "a4"},
        {"flight": "RCH456", "t": "C17", "r": "", "alt_baro": 9000, "gs": 300, "baro_rate": 0, "dbFlags": 1,
         "_dist": 11.0, "_bearing": 20, "track": 200, "hex": "a5"},
        {"flight": "VIR9", "t": "B789", "r": "G-VZIG", "alt_baro": 3000, "gs": 180, "baro_rate": -1200,
         "squawk": "7700", "_dist": 12.5, "_bearing": 270, "track": 100, "hex": "a6"},
        {"flight": "HELI1", "t": "EC35", "r": "G-NHAA", "alt_baro": 1100, "gs": 110, "baro_rate": 0,
         "_dist": 4.5, "_bearing": 45, "track": 135, "hex": "a7"},
        {"flight": "EXEC1", "t": "C25A", "r": "G-EXEC", "alt_baro": 5200, "gs": 230, "baro_rate": 600,
         "_dist": 8.0, "_bearing": 140, "track": 330, "hex": "a8"},
    ]
    now = time.time()
    for a in planes:
        a["lat"], a["lon"] = offset_point(HOME_LAT, HOME_LON, a["_bearing"], a["_dist"])
        pts = []
        for k in range(0, TRAIL_MINUTES * 2 + 1):          # a point every 30 seconds
            back = offset_point(a["lat"], a["lon"], (a["track"] + 180) % 360, a["gs"] * (k * 30) / 3600.0)
            pts.append((now - k * 30, back[0], back[1]))
        _trails[a["hex"]] = deque(reversed(pts))
    return planes


def preview():
    cards = build_cards(sample_planes())
    for i, c in enumerate(cards):
        c.save(f"preview_{i}.jpg", quality=92)
    print(f"Wrote {len(cards)} sample cards: preview_0.jpg ... preview_{len(cards) - 1}.jpg")


def main():
    if "--preview" in sys.argv:
        preview()
        return

    def _quit(signum, frame):
        raise SystemExit

    signal.signal(signal.SIGTERM, _quit)
    if hasattr(signal, "SIGHUP"):
        signal.signal(signal.SIGHUP, _quit)

    print(f"Tracking aircraft within {RADIUS_NM} nm of {HOME_LAT}, {HOME_LON}. Ctrl+C to stop.")
    try:
        tv_get(f"/set?open_app={PICTURE_APP}")
    except requests.RequestException as e:
        print(f"Can't reach the TV at {TV_IP}: {e}")
        return

    cards, last_fetch, idx = None, 0.0, 0
    try:
        while True:
            night = is_night()
            refresh = NIGHT_REFRESH_SECONDS if night else REFRESH_SECONDS
            if cards is None or time.time() - last_fetch >= refresh:
                try:
                    planes_all = fetch_planes()
                    cards = build_cards(planes_all)
                    last_fetch = time.time()
                    top = callsign_of(planes_all[0]) if planes_all else "none"
                    print(f"{time.strftime('%H:%M:%S')}  {len(planes_all)} aircraft, nearest: {top}, "
                          f"{len(cards)} cards")
                except requests.RequestException as e:
                    print(f"{time.strftime('%H:%M:%S')}  data error: {e}")
                    if cards is None:
                        cards = [render_message("NO DATA", "flight feed unreachable")]
                        last_fetch = time.time() - refresh + 10   # retry soon
            try:
                apply_brightness(night)
                idx %= len(cards)
                push_slot(idx, cards[idx])
                idx += 1
            except requests.RequestException as e:
                print(f"{time.strftime('%H:%M:%S')}  TV error: {e}")
            time.sleep(NIGHT_CYCLE_SECONDS if night else CYCLE_SECONDS)
    except (KeyboardInterrupt, SystemExit):
        print("\nStopping...")
    finally:
        restore_tv()


if __name__ == "__main__":
    main()