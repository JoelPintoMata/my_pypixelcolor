# my_pypixelcolor

Python scripts that show live prices (BTC/EUR, and IWDA in v3) on an Action
iPixel 32x32 LED matrix over Bluetooth Low Energy (BLE), using the
[pypixelcolor](https://pypi.org/project/pypixelcolor/) library.

## What you need

- An Action iPixel 32x32 LED display (or another iPixel/BK-Light display).
- A computer with Bluetooth LE: macOS, Linux (including a Raspberry Pi) or
  Windows.
- Python 3.9 or newer.

## What's in this repo

| File | Purpose |
| --- | --- |
| `scan_ble.py` | Finds your display's Bluetooth address |
| `keep_clock.py` | Keeps the display on its built-in clock, even after it's unplugged (see below) |
| `launchd/` | Starts `keep_clock.py` when you log in on a Mac |
| `my_pypixel_v1.py`, `my_pypixel_v2.py`, `my_pypixel_v3.py` | The display scripts (see Step 2) |
| `requirements.txt` | Python dependencies |
| `Dockerfile`, `docker-compose.yml` | Run the scripts in a container on Linux |
| `CHANGELOG.md` | What changed, and when |

## Setup

```bash
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

`python -m pip` runs the pip that belongs to the venv's Python, so a pyenv
`pip` shim or another `pip` on your `PATH` can't get in the way.

### Troubleshooting: `bad interpreter: No such file or directory`

If `pip` fails with an error like this:

```
venv/bin/pip: bad interpreter: /old/path/venv/bin/python3.13: no such file or directory
```

the `venv` folder was created when the project was in another folder (or with
a Python that has since been removed), and it still points to the old Python.
A venv can't be moved, and running `python3 -m venv venv` again doesn't fix an
existing one. Delete it and create a new one:

```bash
deactivate 2>/dev/null
rm -rf venv
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
```

## Step 1: find your display's address with `scan_ble.py`

### Why

Every script connects to the display by its Bluetooth address, which you
give it in the `MAC_ADDRESS` environment variable (see Step 2). You need your own display's address, and
it can be hard to find:

- Many iPixel displays don't advertise a name, so they don't show up as
  "iPixel" in a normal Bluetooth device list.
- On macOS the address isn't the device's real MAC. CoreBluetooth gives each
  device a UUID instead (for example `20937C6B-771E-0791-5446-BE4037419563`).
  On Linux and Windows it's a normal MAC address (`AA:BB:CC:DD:EE:FF`).

### What it does

`scan_ble.py` listens for nearby BLE devices for 10 seconds and prints one
line per device:

- **address:** what you put in `MAC_ADDRESS`
- **name:** the advertised name, or `None` if the device doesn't send one
- **rssi:** signal strength in dBm. Closer to 0 means stronger, which usually
  means closer.
- **services:** the advertised service UUIDs

Devices that advertise a service UUID starting with `0000fa`, the service
used by the iPixel/BK-Light protocol, are marked
`<-- possible iPixel match!`.

### How to use it

1. Power on the display and place it next to your computer.
2. Close the iPixel phone app, or turn off your phone's Bluetooth. The
   display may not advertise while it's connected to another device.
3. Run the scan:

   ```bash
   python3 scan_ble.py
   ```

   Example output:

   ```
   Scanning for 10 seconds...
   4F1A...C2D9  name=None  rssi=-88  services=[]
   20937C6B-771E-0791-5446-BE4037419563  name=None  rssi=-41  services=['0000fa00-0000-1000-8000-00805f9b34fb']  <-- possible iPixel match!
   ```

4. Copy the address of the flagged device. You'll use it as `MAC_ADDRESS`
   in Step 2.

If no device is flagged:

- Look for the device with the strongest RSSI (closest to 0).
- Run the scan again with the display farther away. The line whose RSSI
  changes the most is your display.
- Power-cycle the display, then scan again.

**macOS:** the first scan may ask for Bluetooth permission for your terminal
or VS Code. If you see `No BLE devices found.`, check
System Settings → Privacy & Security → Bluetooth and allow the app you're
running Python from.

## Step 2: run a display script

Set `MAC_ADDRESS` to the address from Step 1 and run a script:

```bash
MAC_ADDRESS=AA:BB:CC:DD:EE:FF python3 my_pypixel_v3.py
```

On macOS, use the UUID that `scan_ble.py` printed instead of a MAC address.
If `MAC_ADDRESS` isn't set, the scripts fall back to the address written at
the top of each file, which you can also edit there.

| Script | What it shows |
| --- | --- |
| `my_pypixel_v1.py` | BTC price as text, with a green/red arrow for the direction since the last fetch |
| `my_pypixel_v2.py` | The same, drawn as a custom GIF |
| `my_pypixel_v3.py` | Two scrolling rows: BTC/EUR (Binance) and IWDA (Yahoo Finance, ~15 min delayed), alternating with a market sentiment window (see below) |

v3 alternates two windows, one scroll pass each: the prices, then a fear &
greed score (0-100) and rating for each row. The arrow shows the direction
since the previous day. BTC uses the
[Crypto Fear & Greed Index by alternative.me](https://alternative.me/crypto/fear-and-greed-index/);
IWDA uses the CNN Fear & Greed Index, which measures the US stock market (the
closest free proxy for MSCI World).

All three scripts poll free public APIs and need no API key. Stop a script
with `Ctrl+C`.

### Tuning

Other settings are constants at the top of each script:

| Setting | Script | Default | What it does |
| --- | --- | --- | --- |
| `POLL_SECONDS` | v1, v2 | 15, 3 | Seconds between price checks |
| `BTC_POLL_SECONDS` | v3 | 30 | Seconds between BTC price checks |
| `IWDA_POLL_SECONDS` | v3 | 60 | Seconds between IWDA price checks |
| `FRAME_MS` | v2, v3 | 70, 700 | Delay per animation frame |
| `FRAME_REPEAT` | v3 | 2 | Higher scrolls more slowly |
| `BOLD` | v3 | `True` | Thicker letters |
| `ARROW_PX` | v3 | 8 | Width of the up/down arrow column, in pixels |
| `SYMBOL_PX` | v3 | 40 | Width of the symbol column (BTC, IWDA), in pixels; the price starts after it |

## Keep the clock after unplugging

When the display is plugged in, it shows its factory "LED" screen. You can
switch it to its built-in clock with the pypixelcolor command line:

```bash
python -m pypixelcolor -a $MAC_ADDRESS -c set_clock_mode style=1 show_date=true format_24=true
```

but the display forgets that (and the time) when it loses power, so you would
have to run the command again after every unplug. `keep_clock.py` does it for
you: it keeps running, and every time the display comes back it connects, sets
the time and switches it to the clock. While connected it re-sends the time
every hour.

```bash
MAC_ADDRESS=20937C6B-771E-0791-5446-BE4037419563 python3 keep_clock.py
```

It holds the Bluetooth connection, so stop it before you run a price script or
open the phone app. Change the clock with `CLOCK_STYLE` (0-8), `SHOW_DATE` and
`FORMAT_24` at the top of the script.

### Start it when you log in (macOS)

From the repository folder, with the venv set up as in "Setup":

```bash
sed "s#REPO_DIR#$PWD#g" launchd/com.mypypixelcolor.keepclock.plist \
  > ~/Library/LaunchAgents/com.mypypixelcolor.keepclock.plist
launchctl load ~/Library/LaunchAgents/com.mypypixelcolor.keepclock.plist
tail -f /tmp/keep_clock.log
```

Edit `MAC_ADDRESS` in the copied file first if your display has another
address. macOS may ask for Bluetooth permission for the venv's Python; if the
log never says `Display connected, clock set`, allow it under System Settings
→ Privacy & Security → Bluetooth. To stop it (for example to run a price
script):

```bash
launchctl unload ~/Library/LaunchAgents/com.mypypixelcolor.keepclock.plist
```

## Running with Docker (Linux only)

The image runs the scripts against the host's Bluetooth stack (BlueZ) through
the host's D-Bus socket, so it needs a **Linux host** with BlueZ running, such
as a Raspberry Pi. Docker Desktop on macOS and Windows can't pass Bluetooth
into a container: on a Mac, run the scripts directly as described above.

Build the image:

```bash
docker build -t my-pypixelcolor .
```

Find your display's address:

```bash
docker run --rm --net=host -v /var/run/dbus:/var/run/dbus:ro \
  my-pypixelcolor scan_ble.py
```

Run a display script (`my_pypixel_v3.py` by default; pass another script name
at the end to run that one):

```bash
docker run -d --name pixel --restart unless-stopped \
  --net=host -v /var/run/dbus:/var/run/dbus:ro \
  -e MAC_ADDRESS=AA:BB:CC:DD:EE:FF \
  my-pypixelcolor
```

Or with Docker Compose, which builds the image and restarts it on failure:

```bash
MAC_ADDRESS=AA:BB:CC:DD:EE:FF docker compose up -d --build
SCRIPT=my_pypixel_v1.py MAC_ADDRESS=AA:BB:CC:DD:EE:FF docker compose up -d   # another script
docker compose logs -f
```

If the container can't connect, check that `bluetoothd` is running on the host
(`systemctl status bluetooth`) and that no other device, such as the phone
app, is connected to the display.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).
