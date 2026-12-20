"""
BTC (EUR) and IWDA (EUR) on an Action iPixel 32x32 display, as one still
window, like the display's own date and time screen. Nothing scrolls:

    ▲ BTC          <- symbol + name
     87123.00      <- price, right-aligned
    ─────────
    = IWDA
       104.33

The symbol and the price are colored by direction:
  ▲ green  = up
  ▼ red    = down
  = white  = same (or no earlier value to compare with yet)

  BTC  : vs the price at the previous fetch (same as v3)
  IWDA : vs the previous close (same as v3)

The text uses a small built-in 3x5 pixel font so a full price such as
"87123.00" fits on the 32px wide screen. If a price is still too wide (BTC
above 100000), it is shown without decimals.

A new image is only sent when something on the screen changes, so the display
isn't redrawn for nothing.

Separate windows (SEPARATE_WINDOWS = True): instead of sharing the screen,
each asset gets the whole display, and they take turns every WINDOW_SECONDS.
The price is drawn bigger, with the decimals on a line below it:

    ▲ BTC
     87123        <- 4x7 digits
       .00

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
LOOP_SECONDS = 5         # how often to check whether a fetch is due

SIZE = 32
WHITE = (255, 255, 255)
GREEN = (0, 255, 0)
RED = (255, 0, 0)
DIVIDER = (60, 60, 60)   # dim line between the two assets; None to hide it

# Layout, in pixels. Each block is a name line and a price line, 5px tall.
BLOCK_Y = (1, 18)        # top of the BTC and IWDA blocks
PRICE_DY = 7             # price line, below the name line
DIVIDER_Y = 15
LABEL_X = 7              # name starts here, after the 5px symbol and a gap

UP, DOWN, SAME = "up", "down", "same"

# One full-screen window per asset, shown in turn, instead of both on one screen.
SEPARATE_WINDOWS = False
WINDOW_SECONDS = 10      # how long each asset stays on screen
BIG_Y = 11               # top of the big whole-number part of the price
DECIMALS_Y = 22          # top of the decimals line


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
}

# Direction symbols, 5x5.
SYMBOLS = {
    UP:   [".....", "..#..", ".###.", "#####", "....."],
    DOWN: [".....", "#####", ".###.", "..#..", "....."],
    SAME: [".....", "#####", ".....", "#####", "....."],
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
}


def text_width(text: str) -> int:
    if not text:
        return 0
    return sum(len(GLYPHS[c][0]) for c in text) + len(text) - 1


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


def big_text_width(text: str) -> int:
    return len(text) * 5 - 1 if text else 0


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


def format_price(value: Optional[float]) -> str:
    """Price with a dot decimal, 2 places, rounded half up: 104.325 -> "104.33".

    Falls back to no decimals when 2 places don't fit on the screen, and to
    "--" when there is no price yet.
    """
    if value is None:
        return "--"
    for places in ("0.01", "1"):
        text = str(Decimal(str(value)).quantize(Decimal(places), rounding=ROUND_HALF_UP))
        if text_width(text) <= SIZE:
            return text
    return text


# ------------------------------------------------------------------- rendering

COLORS = {UP: GREEN, DOWN: RED, SAME: WHITE}


def screen(tickers: list) -> tuple:
    """What the window shows: one (label, direction, price_text) per ticker.

    Two equal screens look identical, so this is also what decides whether a
    new image needs to be sent.
    """
    return tuple((t.label, t.direction(), format_price(t.price)) for t in tickers)


def screen_single(t: Ticker) -> tuple:
    """(label, direction, price_text) for one asset on its own window.

    Always 2 decimals here (they go on their own line), "--" with no price.
    """
    if t.price is None:
        return t.label, SAME, "--"
    price = Decimal(str(t.price)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return t.label, t.direction(), str(price)


def render(rows: tuple) -> Image.Image:
    img = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    for (label, trend, price), y in zip(rows, BLOCK_Y):
        color = COLORS[trend]
        draw_bitmap(img, SYMBOLS[trend], 0, y, color)
        draw_text(img, label, LABEL_X, y, WHITE)
        draw_text(img, price, SIZE - text_width(price), y + PRICE_DY, color)
    if DIVIDER:
        for x in range(SIZE):
            img.putpixel((x, DIVIDER_Y), DIVIDER)
    return img


def render_single(row: tuple) -> Image.Image:
    """One asset on the whole screen: symbol + name, big price, decimals below."""
    label, trend, price = row
    color = COLORS[trend]
    img = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    draw_bitmap(img, SYMBOLS[trend], 0, BLOCK_Y[0], color)
    draw_text(img, label, LABEL_X, BLOCK_Y[0], WHITE)
    whole, _, decimals = price.partition(".")
    if big_text_width(whole) <= SIZE:
        draw_text(img, whole, SIZE - big_text_width(whole), BIG_Y, color, BIG_DIGITS)
    else:  # too many digits for the big font: fall back to the small one
        draw_text(img, whole, SIZE - text_width(whole), BIG_Y + 1, color)
    if decimals:
        tail = "." + decimals
        draw_text(img, tail, SIZE - text_width(tail), DECIMALS_Y, color)
    return img


def describe(rows: tuple) -> str:
    marks = {UP: "^", DOWN: "v", SAME: "="}
    return " | ".join(f"{marks[trend]} {label} {price}" for label, trend, price in rows)


# ------------------------------------------------------------------------ main

def main():
    tickers = [
        Ticker("BTC", fetch_btc_eur, BTC_POLL_SECONDS, vs_previous_fetch=True),
        Ticker("IWDA", fetch_iwda, IWDA_POLL_SECONDS, vs_previous_fetch=False),
    ]
    png_path = os.path.join(tempfile.gettempdir(), "btc_iwda_window.png")
    shown = None   # what is on the display now
    turn = 0       # separate windows: which asset is on screen
    turn_started = 0.0

    with Client(MAC_ADDRESS) as device:
        while True:
            try:
                for t in tickers:
                    t.update()
                rows = screen(tickers)
                if SEPARATE_WINDOWS:
                    if time.monotonic() - turn_started >= WINDOW_SECONDS:
                        turn = (turn + 1) % len(tickers) if shown else 0
                        turn_started = time.monotonic()
                    rows = (screen_single(tickers[turn]),)
                if rows != shown:
                    img = render_single(rows[0]) if SEPARATE_WINDOWS else render(rows)
                    img.save(png_path)
                    print("Sending:", describe(rows))
                    device.send_image(png_path)
                    shown = rows
            except Exception as e:
                print(f"Error: {e}")
            time.sleep(1 if SEPARATE_WINDOWS else LOOP_SECONDS)


if __name__ == "__main__":
    main()
