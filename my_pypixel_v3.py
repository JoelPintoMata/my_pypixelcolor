"""
BTC (EUR) and IWDA (EUR) on an Action iPixel 32x32 display, one per row:
  row 1: [arrow] BTC  EUR price   (arrow/color = direction since the last fetch)
  row 2: [arrow] IWDA EUR price   (arrow/color = up/down vs the previous close)

Both assets go through the SAME flow: a Ticker holds the fetch function, poll
interval and the arrow reference; every Ticker is updated, turned
into display cells, aligned and drawn identically. To add another asset, add
one more Ticker(...) to the list in main().

Layout: every row has three fixed-width columns, in pixels: the arrow
(ARROW_PX), the symbol (SYMBOL_PX) and the value, which is right-aligned. Each cell is drawn at its
column's x position, so the arrows, symbols and prices start at the same x on
both rows. The arrow slot is blank when the value hasn't moved.

Scrolling: the text scrolls in from the right edge, pauses at the left edge,
then scrolls out until no pixel is left on screen, so every pass starts and
ends on a blank display and the loop has no visible jump. New prices are only
sent at the end of a pass, while the screen is blank. The GIF is kept under
MAX_FRAMES because the display seems to cut off longer animations.

Two windows alternate, one scroll pass each:
  1. prices    : BTC and IWDA in EUR, as above
  2. sentiment : a fear & greed score (0-100) for each row, with its rating;
                 arrow/color = direction vs the previous day's score

Data sources (all free, no API key):
  - BTC/EUR : Binance public ticker, pair BTCUSDT, converted to euros with
              usd_to_eur() using the Binance EURUSDT rate
  - IWDA    : Yahoo Finance chart endpoint for IWDA.AS (Euronext Amsterdam, EUR).
              Unofficial endpoint; prices delayed ~15 min, only move while the
              exchange is open.
  - BTC sentiment  : Crypto Fear & Greed Index by alternative.me
                     (https://alternative.me/crypto/fear-and-greed-index/)
  - IWDA sentiment : CNN Fear & Greed Index. It measures the US stock market,
                     the closest free proxy for MSCI World (IWDA is ~70% US).
                     Unofficial endpoint used by CNN's own page.

Requirements:
    pip install pypixelcolor requests
"""

import os
import tempfile
import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache
from typing import Callable, Optional

import requests
from PIL import Image, ImageDraw, ImageFont
from pypixelcolor import Client
from pypixelcolor.lib.font_config import UNIFONT_PATH

# Set MAC_ADDRESS in the environment to override (used by the Docker image).
MAC_ADDRESS = os.environ.get("MAC_ADDRESS", "20937C6B-771E-0791-5446-BE4037419563")
BTC_POLL_SECONDS = 30
IWDA_POLL_SECONDS = 60   # the fund only updates while the exchange is open
FX_POLL_SECONDS = 600    # how often to refresh the USD -> EUR rate
SENTIMENT_POLL_SECONDS = 1800   # both indexes update about once a day

SIZE = 32
FONT = ImageFont.truetype(UNIFONT_PATH, 16)
SCROLL_STEP_PX = 1
FRAME_MS = 100
FRAME_REPEAT = 2     # copies of each scroll position; higher = slower scroll
HOLD_FRAMES = 10     # pause once the text has scrolled in to the left edge
BLANK_FRAMES = 3     # blank frames at the end of each pass; new data is sent here
MAX_FRAMES = 200     # cap on GIF length; FRAME_REPEAT is lowered to fit
BOLD = True          # thicker letters (draws every glyph twice, 1px apart)

# Column widths in pixels. UNIFONT characters are 8px wide, so SYMBOL_PX must
# be at least 8 x the longest symbol ("IWDA" = 32px); the rest is the gap
# before the price. The price column is as wide as the widest price.
ARROW_PX = 8
SYMBOL_PX = 40

WHITE = (255, 255, 255)
GREEN = (0, 255, 0)
RED = (255, 0, 0)

UP_ARROW = ">"     # ▲
DOWN_ARROW = "<"   # ▼
NO_CHANGE = " "         # blank arrow slot when the value hasn't moved

# Near-invisible marker pixels (blue = 1 or 2 of 255). Each frame gets one so
# Pillow doesn't merge identical consecutive frames back into one.
MARKER_PIXELS = [(0, SIZE - 1), (SIZE - 1, SIZE - 1)]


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
    """Convert US dollars to euros.

    Uses the Binance EURUSDT price (dollars per euro, USDT tracks USD),
    refreshed at most every FX_POLL_SECONDS. If a refresh fails, the last
    known rate is kept; with no rate at all, the error is raised.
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


def fetch_crypto_fear_greed() -> tuple:
    r = requests.get("https://api.alternative.me/fng/", params={"limit": 2}, timeout=10)
    r.raise_for_status()
    today, yesterday = r.json()["data"][:2]
    return int(today["value"]), int(yesterday["value"]), today["value_classification"]


def fetch_stock_fear_greed() -> tuple:
    r = requests.get(
        "https://production.dataviz.cnn.io/index/fearandgreed/graphdata",
        headers={  # CNN rejects requests that don't look like a browser
            "User-Agent": "Mozilla/5.0",
            "Referer": "https://edition.cnn.com/",
            "Origin": "https://edition.cnn.com",
        },
        timeout=10,
    )
    r.raise_for_status()
    fg = r.json()["fear_and_greed"]
    return round(fg["score"]), round(fg["previous_close"]), fg["rating"]


# ---------------------------------------------------------------------- ticker

@dataclass
class Ticker:
    label: str                           # text on the display, e.g. "BTC"
    fetch: Callable[[], tuple]           # () -> (price, previous_close or None)
    poll_seconds: float                  # how often to fetch this asset
    vs_previous_fetch: bool              # arrow vs last fetch (True) or vs previous close (False)
    price: Optional[float] = None
    reference: Optional[float] = None    # what the arrow compares against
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

    def row(self) -> tuple:
        """(arrow, label, price_text, color) for display."""
        if self.price is None:
            return NO_CHANGE, self.label, "--", WHITE
        arrow, color = direction(self.price, self.reference)
        return arrow, self.label, format_price(self.price), color


@dataclass
class Sentiment(Ticker):
    """A fear & greed index: fetch() -> (score, previous_score, rating)."""
    vs_previous_fetch: bool = False
    rating: str = ""

    def update(self) -> None:
        """Fetch if due. On failure keep the last value."""
        if time.time() - self.last_fetch < self.poll_seconds:
            return
        self.last_fetch = time.time()
        try:
            score, previous, rating = self.fetch()
        except Exception as e:
            print(f"{self.label} sentiment fetch failed (keeping last value): {e}")
            return
        self.price, self.reference, self.rating = score, previous, rating

    def row(self) -> tuple:
        """(arrow, label, "score rating", color) for display."""
        if self.price is None:
            return NO_CHANGE, self.label, "--", WHITE
        arrow, color = direction(self.price, self.reference)
        return arrow, self.label, f"{self.price} {short_rating(self.rating)}", color


def short_rating(rating: str) -> str:
    """"extreme greed" -> "Ext Greed": short enough to keep the GIF under MAX_FRAMES."""
    return rating.title().replace("Extreme", "Ext")


def format_price(value: float) -> str:
    """Price with a dot as the decimal separator, rounded to 2 places.

    No currency symbol and no thousands separator:
    87123 -> "87123.00", 104.325 -> "104.33".
    Rounds half up (Decimal), so values like 2.675 don't round down because
    of how floats are stored.
    """
    rounded = Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return str(rounded)


def direction(current, reference):
    """Return (arrow, color) for current vs reference."""
    if reference is None or current == reference:
        return NO_CHANGE, WHITE
    return (UP_ARROW, GREEN) if current > reference else (DOWN_ARROW, RED)


# ---------------------------------------------------------------------- layout

def build_rows(tickers: list) -> list:
    """One (arrow, label, price_text, color) row per ticker."""
    return [t.row() for t in tickers]


def row_text(row: tuple) -> str:
    arrow, label, price, _ = row
    return f"{arrow}{label} {price}"


# ------------------------------------------------------------------- rendering

COLUMNS_X = (0, ARROW_PX, ARROW_PX + SYMBOL_PX)   # arrow, symbol, price


@lru_cache(maxsize=None)
def ink_box(text: str) -> tuple:
    """(first, last + 1) lit pixel column of text drawn at x=0; (0, 0) if blank.

    UNIFONT glyphs don't all start or end at the same x inside their 8px cell
    (an "I" starts 1px later than a "B", a down arrow 1px later than an up
    arrow). Aligning on the lit pixels instead of the cell edges makes every
    column line up exactly.
    """
    img = Image.new("1", (16 * max(1, len(text)), 16))
    d = ImageDraw.Draw(img)
    d.fontmode = "1"
    d.text((0, 0), text, font=FONT, fill=1)
    box = img.getbbox()
    return (box[0], box[2]) if box else (0, 0)


def value_width(rows: list) -> int:
    """Width of the value column: the widest value's lit pixels."""
    return max(right - left for left, right in (ink_box(v) for _, _, v, _ in rows))


def render_frame(rows: list, x: int) -> Image.Image:
    """Arrow and symbol are left-aligned in their columns; the value is
    right-aligned, so all values end at the same pixel."""
    img = Image.new("RGB", (SIZE, SIZE), (0, 0, 0))
    d = ImageDraw.Draw(img)
    d.fontmode = "1"  # crisp pixels, no anti-aliasing
    value_right = COLUMNS_X[2] + value_width(rows)
    for i, (arrow, label, value, color) in enumerate(rows):
        cells = [
            (arrow, COLUMNS_X[0] - ink_box(arrow)[0]),
            (label, COLUMNS_X[1] - ink_box(label)[0]),
            (value, value_right - ink_box(value)[1]),
        ]
        for text, tx in cells:
            d.text((x + tx, i * 16), text, font=FONT, fill=color)
            if BOLD:  # double-strike: same text again, 1px to the right
                d.text((x + tx + 1, i * 16), text, font=FONT, fill=color)
    return img


def rows_width(rows: list) -> int:
    """Width in pixels of the widest row."""
    return COLUMNS_X[2] + value_width(rows) + (1 if BOLD else 0)


def build_gif(path: str, rows: list) -> float:
    """rows = [(arrow, label, price_text, color), ...]; each row is 16px tall.

    Returns how long one pass of the animation takes, in seconds.
    """
    text_w = rows_width(rows)

    # Scroll in from the right edge to x=0, pause, then scroll out until the
    # last column of the text has left the screen. Both ends are blank, so the
    # loop restarts without a jump.
    scroll_in = list(range(SIZE, 0, -SCROLL_STEP_PX))
    scroll_out = list(range(0, -text_w, -SCROLL_STEP_PX))
    xs = scroll_in + [0] * HOLD_FRAMES + scroll_out + [-text_w] * BLANK_FRAMES

    repeat = max(1, min(FRAME_REPEAT, MAX_FRAMES // len(xs)))

    frames = []
    for x in xs:
        img = render_frame(rows, x)
        for _ in range(repeat):
            frame = img.copy()
            marker = (0, 0, len(frames) % 2 + 1)
            for pos in MARKER_PIXELS:
                if frame.getpixel(pos) == (0, 0, 0):
                    frame.putpixel(pos, marker)
                    break
            frames.append(frame)

    frames[0].save(
        path, save_all=True, append_images=frames[1:],
        duration=FRAME_MS, loop=0, optimize=False, disposal=2,
    )
    return len(frames) * FRAME_MS / 1000


def wait_for_end_of_pass(sent_at: float, pass_seconds: float) -> None:
    """Sleep until the animation sent at sent_at reaches the end of a pass."""
    elapsed = time.monotonic() - sent_at
    remaining = pass_seconds - (elapsed % pass_seconds)
    print(f"Waiting {remaining:.0f}s for the current pass to finish")
    time.sleep(remaining)


# ------------------------------------------------------------------------ main

def main():
    tickers = [
        Ticker("BTC", fetch_btc_eur, BTC_POLL_SECONDS, vs_previous_fetch=True),
        Ticker("IWDA", fetch_iwda, IWDA_POLL_SECONDS, vs_previous_fetch=False),
    ]
    sentiments = [
        Sentiment("BTC", fetch_crypto_fear_greed, SENTIMENT_POLL_SECONDS),
        Sentiment("IWDA", fetch_stock_fear_greed, SENTIMENT_POLL_SECONDS),
    ]
    windows = [tickers, sentiments]   # shown in turn, one scroll pass each
    gif_path = os.path.join(tempfile.gettempdir(), "btc_iwda_ipixel.gif")
    sent_at = None        # when the current animation started playing
    pass_seconds = None   # length of one pass of the current animation

    with Client(MAC_ADDRESS) as device:
        while True:
            for window in windows:
                try:
                    for t in window:
                        t.update()
                    rows = build_rows(window)
                    new_pass_seconds = build_gif(gif_path, rows)
                    if sent_at is not None:
                        # Let the text finish scrolling off before switching.
                        wait_for_end_of_pass(sent_at, pass_seconds)
                    print("Sending:", " | ".join(row_text(r) for r in rows))
                    device.send_image(gif_path)
                    sent_at = time.monotonic()
                    pass_seconds = new_pass_seconds
                except Exception as e:
                    print(f"Error: {e}")
                    time.sleep(5)


if __name__ == "__main__":
    main()
