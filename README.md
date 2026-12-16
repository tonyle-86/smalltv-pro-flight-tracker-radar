# SmallTV Pro Flight Tracker

<img width="240" height="240" alt="card_4_0" src="https://github.com/user-attachments/assets/3e89383f-7985-475b-8fff-cba8f563403f" />
<img width="240" height="240" alt="card_0_0" src="https://github.com/user-attachments/assets/b45b9bb6-256a-4db6-804a-655a2be7f9da" />
<img width="240" height="240" alt="card_2_0" src="https://github.com/user-attachments/assets/d17b4e0a-f87c-4f05-b271-0cc9c8cd986f" />

A live flight tracker for the **GeekMagic SmallTV Pro** desk display. It shows the aircraft flying near your home, with airline logos, routes, flags, a satellite-map radar and photos, all on the TV's 240x240 screen.

A small Python script runs on a computer (a Mac, or a Raspberry Pi left on permanently), draws each screen as a picture, and sends it to the TV over your wifi. The TV's own firmware is not modified.

---

## What it shows

The TV rotates through a set of cards, 10 seconds each by default:

| Card | What's on it |
|---|---|
| **Nearest aircraft** | Callsign, airline logo, aircraft name, registration with country flag, route (e.g. `LHR → JFK`), altitude with a climbing/descending arrow, speed, distance, and a "Look NW" direction hint |
| **Next nearest** | The same card for the 2nd and 3rd closest planes |
| **Photo** | A photo of the aircraft, the photographer's credit, and a QR code linking to the original photo page |
| **Radar** | A satellite map centred on your home, range rings, and every nearby plane as a small aircraft icon pointing the way it's flying, with fading trails behind it |
| **Alert** | A coloured-header card that jumps to the front for emergency squawks (7700/7600/7500), military aircraft, or rare types (A380, 747 and so on) |

Other features:

- **Different icons by aircraft type:** airliner, heavy jet, business jet, light aircraft, helicopter.
- **Filters:** show only planes within a certain altitude band or distance.
- **Night mode:** dims the screen and slows updates overnight.
- **Switch back on exit:** optionally returns the TV to your usual app (such as the clock) when you stop the script.
- **Preview mode:** draws sample cards to image files without needing the TV.

---

## How it works

```
 flight data APIs ──►  main.py  ──► draws 240x240 JPEG cards ──► uploads over wifi ──► SmallTV Pro
 (adsb.lol, etc.)    (your Mac / Pi)                            (HTTP, local network)  (Picture app)
```

Every cycle the script:

1. **Fetches** every aircraft within your search radius from free community ADS-B feeds (adsb.lol, with airplanes.live as a fallback).
2. **Enriches** the nearest planes with an airline logo, country flag, route (adsbdb), and a photo (Planespotters.net).
3. **Draws** each card as a 240x240 image using Pillow.
4. **Uploads** the image to the TV (`/doUpload`) and tells it to show it (`/set?img=...`). The TV is switched to its **Picture** app (`/set?open_app=Picture`), the app that displays uploaded images.
5. **Rotates** through the cards every few seconds, refreshing the flight data every 30 seconds.

Because the TV only displays pictures, **a computer has to keep running the script**. If you stop it, the TV keeps showing the last card.

---

## What you need

- A **GeekMagic SmallTV Pro** on your wifi (it is 2.4GHz-only). The script was developed against firmware **V3.4.88EN**. Other firmware versions may behave differently.
- A computer on the **same network** as the TV: a Mac or PC for trying it out, or a **Raspberry Pi Zero 2 W** (about £15) for permanent use.
- **Python 3.9 or newer.**
- Internet access for flight data, logos, flags, routes, photos and map tiles.

---

## Setup

### 1. Find your TV's IP address

Look at your router's device list, or the TV's settings page. Check it works by opening this in a browser (replace the IP):

```
http://192.***.*.**/v.json
```

You should see something like `{"m": "GeekMagic SmallTV-PRO","v":"V3.4.88EN"}`. Give the TV a fixed IP in your router settings so the address doesn't change.

### 2. Install the dependencies

```
pip3 install requests pillow python-dotenv qrcode
```

`qrcode` is only needed for photo cards. Without it, everything else works and photos are switched off.

### 3. Create your `.env` file

In the same folder as `main.py`, create a file called `.env`:

```
TV_IP=192.***.*.**
HOME_LAT=51.5074
HOME_LON=-0.1278
```

Use your own TV address and your home's coordinates (right-click your house in Google Maps to copy them). **Keep this file private**: it contains your home's location. If the project is in a Git repository, add `.env` to `.gitignore`.

### 4. Check the TV's app names (one-off test)

The Pro switches screens by **app name**, not by theme number. Check that the two commands the script relies on work on your TV (replace the IP):

```
curl "http://192.***.*.**/set?open_app=Clock"
curl "http://192.***.*.**/set?open_app=Picture"
```

The TV should change screen after each one. You can see which apps your TV has by opening `http://192.***.*.**/.sys/app.json`, which lists them (for example `clock`, `weather`, `picture`, `stock`).

If a name doesn't work, open the TV's settings page in your browser, press F12, go to the **Network** tab, switch to that app from the page, and look at the request it sends (it looks like `/set?open_app=Stock`). Use the exact name from there.

> Older guides describe `/set?theme=N` with numbers 1 to 7. That is for the Ultra model. On the Pro it is accepted (the TV replies `OK`) but does nothing.

### 5. Try the preview

```
python3 main.py --preview
```

This writes sample cards (`preview_0.jpg`, `preview_1.jpg` and so on) to the current folder so you can see the layout without touching the TV.

### 6. Run it

```
python3 main.py
```

You should see a line every 30 seconds such as `10:23:53  11 aircraft, nearest: BAW123, 5 cards`, and the TV should switch to the flight card. Press **Ctrl+C** to stop.

The first run takes a little longer because it downloads the satellite map tiles. These are saved and reused.

---

## Settings

Edit the block at the top of `main.py` (the `EDIT THESE` section). Your home location and TV address come from `.env`.

| Setting | Default | What it does |
|---|---|---|
| `PICTURE_APP` | `"Picture"` | The TV app that displays uploaded images |
| `USUAL_APP` | `None` | App to switch back to when you stop the script, e.g. `"Clock"` (`None` = leave as is) |
| `RADIUS_NM` | `15` | Search radius in nautical miles |
| `REFRESH_SECONDS` | `30` | How often to fetch new flight data (keep at 15 or more) |
| `CYCLE_SECONDS` | `10` | How long each card stays on screen |
| `MAX_CARDS` | `3` | How many of the nearest planes to rotate through |
| `SHOW_RADAR` | `True` | Include the radar card |
| `SATELLITE_MAP` | `True` | Satellite imagery behind the radar |
| `MAP_BRIGHTNESS` | `1` | Map brightness (1 = full, lower = darker, so planes stand out) |
| `TRAILS` / `TRAIL_MINUTES` | `True` / `3` | Fading trails behind planes, and how far back they go |
| `PHOTOS` / `PHOTO_MAX_CARDS` | `True` / `2` | Photo cards for the nearest N planes |
| `YOUR_CONTACT` | `""` | Your email or name, sent to the photo service to identify the app (recommended) |
| `MIN_ALT_FT`, `MAX_ALT_FT`, `MAX_DIST_NM` | `None` | Filters. `None` means off |
| `SHOW_ROUTES` / `SHOW_FLAGS` | `True` | Origin → destination, and country flags |
| `ALERT_SQUAWKS`, `ALERT_MILITARY`, `ALERT_TYPES` | see file | What counts as an alert |
| `NIGHT_MODE`, `NIGHT_START`, `NIGHT_END` | `True`, `23`, `7` | Dim and slow down between these hours |
| `NIGHT_BRIGHTNESS`, `DAY_BRIGHTNESS` | `5`, `70` | Screen brightness at night, and the level restored in the morning |

---

## Running it permanently on a Raspberry Pi

A Pi Zero 2 W is enough. This setup has **not been tested on a Pi**, so treat the steps as a guide and adjust as needed.

1. Flash **Raspberry Pi OS Lite** to a microSD card with Raspberry Pi Imager. In its settings, set your wifi, enable SSH, and set a username.
2. SSH in, then install Python tools and a font (the script draws text using DejaVu or Helvetica, and needs a real font):

   ```
   sudo apt update
   sudo apt install -y python3-venv fonts-dejavu-core
   ```

3. Copy the project folder (`main.py` and `.env`) to the Pi, for example to `/home/pi/flight-tracker`, then:

   ```
   cd /home/pi/flight-tracker
   python3 -m venv venv
   ./venv/bin/pip install requests pillow python-dotenv qrcode
   ./venv/bin/python main.py --preview     # quick check that it runs
   ```

4. Make it start automatically. Create `/etc/systemd/system/flighttv.service`:

   ```
   [Unit]
   Description=SmallTV flight tracker
   After=network-online.target
   Wants=network-online.target

   [Service]
   User=pi
   WorkingDirectory=/home/pi/flight-tracker
   ExecStart=/home/pi/flight-tracker/venv/bin/python main.py
   Restart=always
   RestartSec=10

   [Install]
   WantedBy=multi-user.target
   ```

   Then enable it:

   ```
   sudo systemctl daemon-reload
   sudo systemctl enable --now flighttv
   journalctl -u flighttv -f          # watch the log
   ```

---

## Files and folders it creates

The script creates these next to `main.py`. They can be deleted safely, and will be rebuilt as needed.

| Folder | Contents |
|---|---|
| `map_cache/` | Satellite map tiles |
| `logo_cache/` | Airline logos |
| `flag_cache/` | Country flags |

Aircraft photos are **not** saved to disk, only kept in memory while the script runs.

---

## Troubleshooting

| Problem | Likely cause and fix |
|---|---|
| `Can't reach the TV` | Wrong `TV_IP`, TV not on wifi, or your computer is on a different network. Open `http://<TV_IP>/v.json` in a browser |
| `TypeError` or `float() argument must be...` on start | `.env` is missing or doesn't have `HOME_LAT` / `HOME_LON`. It must be in the same folder you run the script from |
| `403 Forbidden` from a flight source | The script already falls back to a second source. If both fail, check your internet connection and try again later |
| Cards don't appear on the TV | The TV isn't in its Picture app. Run `curl "http://<TV_IP>/set?open_app=Picture"` and check the name works (see setup step 4) |
| Screen shows old cards after stopping | Expected: the TV keeps the last image. Switch app from its settings page, or set `USUAL_APP = "Clock"` |
| Radar never appears | It only shows when there are aircraft in range, and `SHOW_RADAR` is `True`. It comes up after the plane cards |
| `satellite map unavailable` | The map server couldn't be reached. The radar falls back to plain, and the script retries every 10 minutes |
| No photo cards | `qrcode` isn't installed, `PHOTOS` is `False`, or the aircraft has no photo (many don't) |
| TV starts cycling through your old images | Delete old test files (like `test.jpg`) from the TV's file manager in its settings page |
| Text looks wrong or crashes on Linux | Install a font: `sudo apt install fonts-dejavu-core` |

---

## Limits and things to know

- **Still pictures only.** The TV shows images that change every few seconds, so there's no smooth animation.
- **Flash memory wear.** Every changed card is a file written to the TV's flash storage. Updating every few seconds all day is a lot of writes. The script skips uploads when a card hasn't changed and slows down at night. If you plan to leave it running for months, raise `CYCLE_SECONDS` to 20 or more.
- **Data is community-provided.** Free ADS-B feeds can lag, have gaps, or occasionally go down. Not every aircraft broadcasts a position, and private or military flights may be hidden.
- **Routes can be wrong.** Routes are looked up by callsign, and callsigns are sometimes reused. Private and charter flights show `ROUTE UNKNOWN`.
- **The TV's upload interface is not an official API.** The commands used here (`/doUpload`, `/set?img=`, `/set?open_app=`) were worked out from community documentation and the TV's own settings page, and tested on firmware V3.4.88EN. A firmware update could change them.
- **Not for navigation or safety use.** This is a hobby display.

---

## Data sources and credits

Please respect the terms of each service, and keep refresh rates modest.

| What | Source | Terms |
|---|---|---|
| Aircraft positions | [adsb.lol](https://adsb.lol) and [airplanes.live](https://airplanes.live) | Free community APIs. Don't hammer them |
| Routes | [adsbdb](https://www.adsbdb.com) | Free public API |
| Satellite imagery | [Sentinel-2 cloudless](https://s2maps.eu) by EOX IT Services GmbH (contains modified Copernicus Sentinel data 2020) | Free for **non-commercial** use with attribution. The credit is drawn on the radar card |
| Aircraft photos | [Planespotters.net](https://www.planespotters.net/photo/api) photo API | Photos belong to their photographers. The terms require a photographer credit on screen and a way to reach the original photo page (the QR code). Not to be used as a paid or members-only feature |
| Airline logos | [sexym0nk3y/airline-logos](https://github.com/sexym0nk3y/airline-logos) | Logos are trademarks of their airlines. Personal display use |
| Country flags | [gosquared/flags](https://github.com/gosquared/flags) | See the repository's licence |

This project is **for personal, non-commercial use**, partly because of the satellite imagery terms.

---

## Possible future additions

Ideas that haven't been built: flight "closest approach" predictions ("overhead in 2 min"), arriving/departing badges, a watchlist for specific callsigns or registrations, phone notifications, a daily stats card, and a unit selector (feet/metres, knots/mph, km/miles).
