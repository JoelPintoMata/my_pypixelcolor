"""
A date and time window, then BTC (EUR), then IWDA (EUR), on an Action iPixel
32x32 display, each on the whole screen, taking turns every WINDOW_SECONDS.
Nothing scrolls. Every window is drawn here as an image, the clock too:

       SUN         <- weekday
      23:07        <- time, 24h
      20 DEC       <- date

The price windows look like this:

      ▲ BTC        <- symbol + name, centered
     87123.5       <- price, centered, rounded to fit the line

The symbol and the price are colored by direction:
  ▲ green  = up
  ▼ red    = down
  = white  = same (or no earlier value to compare with yet)

  BTC  : vs the price at the previous fetch (same as v3)
  IWDA : vs the previous close (same as v3)

The name uses a small built-in 3x5 pixel font, the price bigger 4x7 digits.
The price is rounded to as many decimals (2, 1 or none) as fit on its 32px
line; if it doesn't fit even without decimals, it is drawn in the small font.

A new image is only sent when what's on the screen changes.

Data sources (free, no API key), same as v3:
  - BTC/EUR : Binance public ticker, pair BTCUSDT, converted to euros with the
              Binance EURUSDT rate
  - IWDA    : Yahoo Finance chart endpoint for IWDA.AS (Euronext Amsterdam,
              EUR). Unofficial endpoint; prices delayed ~15 min, only move
              while the exchange is open.

Requirements:
    pip install -r requirements.txt
"""

import os
import tempfile
import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from typing import Callable, Optional

import requests
from PIL import Image
from pypixelcolor import Client

# Set MAC_ADDRESS in the environment to override (used by the Docker image).
MAC_ADDRESS = os.environ.get("MAC_ADDRESS", "20937C6B-771E-0791-5446-BE4037419563")
BTC_POLL_SECONDS = 30
IWDA_POLL_SECONDS = 60   # the fund only updates while the exchange is open
FX_POLL_SECONDS = 600    # how often to refresh the USD -> EUR rate
WINDOW_SECONDS = 10      # how long each window (clock, BTC, IWDA) stays on screen

# Date and time window, shown before the prices.
SHOW_CLOCK = True
CLOCK_COLOR = (255, 255, 255)
DATE_COLOR = (0, 160, 255)   # weekday and date lines
LOOP_SECONDS = 1         # how often to check for a new price or a turn change

SIZE = 32
WHITE = (255, 255, 255)
GREEN = (0, 255, 0)
RED = (255, 0, 0)

# Layout, in pixels. Both lines are centered horizontally.
LABEL_Y = 8              # top of the symbol + name line (5px tall)
PRICE_Y = 17             # top of the price line (7px tall)
SYMBOL_GAP = 2           # pixels between the symbol and the name

UP, DOWN, SAME = "up", "down", "same"


# ------------------------------------------------------------------------ font
# 3x5 pixel font ("#" = lit). Glyphs can be wider than 3 where needed (W).
# One blank column is added between characters.

GLYPHS = {
    "0": ["###", "#.#", "#.#", "#.#", "###"],
    "1": [".#.", "##.", ".#.", ".#.", "###"],
    "2": ["###", "..#", "###", "#..", "###"],
    "3": ["###", "..#", ".##", "..#", "###"],
    "4": ["#.#", "#.#", "###", "..#", "..#"],
    "5": ["###", "#..", "###", "..#", "###"],
    "6": ["###", "#..", "###", "#.#", "###"],
    "7": ["###", "..#", ".#.", ".#.", ".#."],
    "8": ["###", "#.#", "###", "#.#", "###"],
    "9": ["###", "#.#", "###", "..#", "###"],
    ".": [".", ".", ".", ".", "#"],
    "-": ["...", "...", "###", "...", "..."],
    " ": ["..", "..", "..", "..", ".."],
    "A": [".#.", "#.#", "###", "#.#", "#.#"],
    "B": ["##.", "#.#", "##.", "#.#", "##."],
    "C": [".##", "#..", "#..", "#..", ".##"],
    "D": ["##.", "#.#", "#.#", "#.#", "##."],
    "I": ["###", ".#.", ".#.", ".#.", "###"],
    "T": ["###", ".#.", ".#.", ".#.", ".#."],
    "W": ["#...#", "#...#", "#.#.#", "#.#.#", ".#.#."],
    # The rest of the letters are for the weekday and month names.
    "E": ["###", "#..", "##.", "#..", "###"],
    "F": ["###", "#..", "##.", "#..", "#.."],
    "G": [".##", "#..", "#.#", "#.#", ".##"],
    "H": ["#.#", "#.#", "###", "#.#", "#.#"],
    "J": ["..#", "..#", "..#", "#.#", ".#."],
    "L": ["#..", "#..", "#..", "#..", "###"],
    "M": ["#...#", "##.##", "#.#.#", "#...#", "#...#"],
    "N": ["#..#", "##.#", "#.##", "#..#", "#..#"],
    "O": [".#.", "#.#", "#.#", "#.#", ".#."],
    "P": ["##.", "#.#", "##.", "#..", "#.."],
    "R": ["##.", "#.#", "##.", "#.#", "#.#"],
    "S": [".##", "#..", ".#.", "..#", "##."],
    "U": ["#.#", "#.#", "#.#", "#.#", "###"],
    "V": ["#.#", "#.#", "#.#", "#.#", ".#."],
    "Y": ["#.#", "#.#", ".#.", ".#.", ".#."],
}

# Direction symbols, 5x5.
SYMBOLS = {
    UP:   [".....", "..#..", ".###.", "#####", "....."],
    DOWN: [".....", "#####", ".###.", "..#..", "....."],
    SAME: ["...", "###", "...", "###", "..."],
}


# Bigger 4x7 digits for the whole-number part in separate windows.
BIG_DIGITS = {
    "0": [".##.", "#..#", "#..#", "#..#", "#..#", "#..#", ".##."],
    "1": ["..#.", ".##.", "..#.", "..#.", "..#.", "..#.", ".###"],
    "2": [".##.", "#..#", "...#", "..#.", ".#..", "#...", "####"],
    "3": [".##.", "#..#", "...#", "..#.", "...#", "#..#", ".##."],
    "4": ["..#.", ".##.", "#.#.", "#.#.", "####", "..#.", "..#."],
    "5": ["####", "#...", "###.", "...#", "...#", "#..#", ".##."],
    "6": [".##.", "#...", "#...", "###.", "#..#", "#..#", ".##."],
    "7": ["####", "...#", "..#.", "..#.", ".#..", ".#..", ".#.."],
    "8": [".##.", "#..#", "#..#", ".##.", "#..#", "#..#", ".##."],
    "9": [".##.", "#..#", "#..#", ".###", "...#", "...#", ".##."],
    "-": ["....", "....", "....", "####", "....", "....", "...."],
    ".": [".", ".", ".", ".", ".", ".", "#"],
    ":": [".", ".", "#", ".", "#", ".", "."],
}


def text_width(text: str, glyphs=GLYPHS) -> int:
    if not text:
        return 0
    return sum(len(glyphs[c][0]) for c in text) + len(text) - 1


def draw_bitmap(img: Image.Image, bitmap: list, x: int, y: int, color) -> None:
    for dy, line in enumerate(bitmap):
        for dx, pixel in enumerate(line):
            if pixel == "#" and 0 <= x + dx < SIZE and 0 <= y + dy < SIZE:
                img.putpixel((x + dx, y + dy), color)


def draw_text(img: Image.Image, text: str, x: int, y: int, color, glyphs=GLYPHS) -> None:
    for c in text:
        glyph = glyphs[c]
        draw_bitmap(img, glyph, x, y, color)
        x += len(glyph[0]) + 1


def centered_x(width: int) -> int:
    return (SIZE - width) // 2


def draw_label_line(img: Image.Image, trend: str, label: str, y: int, color) -> None:
    """Symbol + name, centered as one line."""
    symbol = SYMBOLS[trend]
    width = len(symbol[0]) + SYMBOL_GAP + text_width(label)
    x = centered_x(width)
    draw_bitmap(img, symbol, x, y, color)
    draw_text(img, label, x + len(symbol[0]) + SYMBOL_GAP, y, WHITE)


# ---------------------------------------------------------------- data sources
# Every fetcher has the same shape: () -> (price, previous_close_or_None)

def binance_price(symbol: str) -> float:
    r = requests.get(
        "https://api.binance.com/api/v3/ticker/price",
        params={"symbol": symbol},
        timeout=10,
    )
    r.raise_for_status()
    return float(r.json()["price"])


_fx = {"usd_per_eur": None, "fetched_at": 0.0}


def usd_to_eur(amount_usd: float) -> float:
    """Convert US dollars to euros with the Binance EURUSDT rate.

    The rate is refreshed at most every FX_POLL_SECONDS. If a refresh fails,
    the last known rate is kept; with no rate at all, the error is raised.
    """
    if time.time() - _fx["fetched_at"] >= FX_POLL_SECONDS:
        try:
            _fx["usd_per_eur"] = binance_price("EURUSDT")
            _fx["fetched_at"] = time.time()
        except Exception as e:
            if _fx["usd_per_eur"] is None:
                raise
            print(f"USD->EUR rate refresh failed (keeping last rate): {e}")
    return amount_usd / _fx["usd_per_eur"]


def fetch_btc_eur() -> tuple:
    return usd_to_eur(binance_price("BTCUSDT")), None


def fetch_iwda() -> tuple:
    r = requests.get(
        "https://query1.finance.yahoo.com/v8/finance/chart/IWDA.AS",
        params={"interval": "1d", "range": "1d"},
        headers={"User-Agent": "Mozilla/5.0"},  # Yahoo rejects the default UA
        timeout=10,
    )
    r.raise_for_status()
    meta = r.json()["chart"]["result"][0]["meta"]
    return float(meta["regularMarketPrice"]), float(meta["chartPreviousClose"])


# ---------------------------------------------------------------------- ticker

@dataclass
class Ticker:
    label: str                           # name on the display, e.g. "BTC"
    fetch: Callable[[], tuple]           # () -> (price, previous_close or None)
    poll_seconds: float                  # how often to fetch this asset
    vs_previous_fetch: bool              # compare with last fetch (True) or previous close (False)
    price: Optional[float] = None
    reference: Optional[float] = None    # what the direction compares against
    last_fetch: float = 0.0

    def update(self) -> None:
        """Fetch if due. On failure keep the last value."""
        if time.time() - self.last_fetch < self.poll_seconds:
            return
        self.last_fetch = time.time()
        try:
            price, previous_close = self.fetch()
        except Exception as e:
            print(f"{self.label} fetch failed (keeping last value): {e}")
            return
        self.reference = self.price if self.vs_previous_fetch else previous_close
        self.price = price

    def direction(self) -> str:
        return direction(self.price, self.reference)


def direction(current, reference) -> str:
    if current is None or reference is None or current == reference:
        return SAME
    return UP if current > reference else DOWN


def format_price(value: Optional[float], glyphs=GLYPHS) -> str:
    """Price with a dot decimal, rounded half up to as many places as fit.

    Tries 2 decimals, then 1, then none, and keeps the first that fits on one
    32px line in the given font: 104.325 -> "104.33", and in the big font
    87123.456 -> "87123.5". "--" when there is no price yet.
    """
    if value is None:
        return "--"
    for places in ("0.01", "0.1", "1"):
        text = str(Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP))
        if text_width(text, glyphs) <= SIZE:
            return text
    return text


# ------------------------------------------------------------------- rendering

COLORS = {UP: GREEN, DOWN: RED, SAME: WHITE}


def screen(t: Ticker) -> tuple:
    """What the window shows: (label, direction, price_text).

    Two equal screens look identical, so this is also what decides whether a
    new image needs to be sent.
    """
    return t.label, t.direction(), format_price(t.price, BIG_DIGITS)


def render(row: tuple) -> Image.Image:
    """One asset on the whole screen: symbol + name, then the price."""
    label, trend, price = row
    color = COLORS[trend]
    img = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    draw_label_line(img, trend, label, LABEL_Y, color)
    if text_width(price, BIG_DIGITS) <= SIZE:
        draw_text(img, price, centered_x(text_width(price, BIG_DIGITS)),
                  PRICE_Y, color, BIG_DIGITS)
    else:  # too wide even without decimals: use the small font
        draw_text(img, price, centered_x(text_width(price)), PRICE_Y + 1, color)
    return img


def describe(row: tuple) -> str:
    label, trend, price = row
    marks = {UP: "^", DOWN: "v", SAME: "="}
    return f"{marks[trend]} {label} {price}"


# ----------------------------------------------------------------------- clock

CLOCK = "clock"   # marks the clock's turn in the list of windows
WEEKDAYS = ["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]
MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN",
          "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]


def clock_screen() -> tuple:
    """What the clock window shows now: (weekday, "HH:MM", "DD MON")."""
    now = time.localtime()
    return (WEEKDAYS[now.tm_wday], time.strftime("%H:%M", now),
            f"{now.tm_mday} {MONTHS[now.tm_mon - 1]}")


def render_clock(row: tuple) -> Image.Image:
    weekday, hhmm, date = row
    img = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    draw_text(img, weekday, centered_x(text_width(weekday)), 3, DATE_COLOR)
    draw_text(img, hhmm, centered_x(text_width(hhmm, BIG_DIGITS)), 12, CLOCK_COLOR, BIG_DIGITS)
    draw_text(img, date, centered_x(text_width(date)), 23, DATE_COLOR)
    return img


# ------------------------------------------------------------------------ main

def main():
    tickers = [
        Ticker("BTC", fetch_btc_eur, BTC_POLL_SECONDS, vs_previous_fetch=True),
        Ticker("IWDA", fetch_iwda, IWDA_POLL_SECONDS, vs_previous_fetch=False),
    ]
    windows = ([CLOCK] if SHOW_CLOCK else []) + tickers   # shown in turn
    png_path = os.path.join(tempfile.gettempdir(), "btc_iwda_window.png")
    shown = None          # what is on the display now
    turn = -1             # index of the window on screen
    turn_started = 0.0

    with Client(MAC_ADDRESS) as device:
        while True:
            try:
                for t in tickers:
                    t.update()
                if time.monotonic() - turn_started >= WINDOW_SECONDS:
                    turn = (turn + 1) % len(windows)
                    turn_started = time.monotonic()
                window = windows[turn]
                if window is CLOCK:
                    row = clock_screen()
                    image = render_clock
                    text = " ".join(row)
                else:
                    row = screen(window)
                    image = render
                    text = describe(row)
                if row != shown:   # also redraws the clock when the minute changes
                    image(row).save(png_path)
                    print("Sending:", text)
                    device.send_image(png_path)
                    shown = row
            except Exception as e:
                print(f"Error: {e}")
            time.sleep(LOOP_SECONDS)


if __name__ == "__main__":
    main()
