# Changelog

All notable changes to this project are recorded here.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
The project has no version numbers yet, so released changes are grouped by date.

## [Unreleased]

### Changed

- `my_pypixel_v4.py`: the date and time window is drawn as an image (weekday,
  24h time, date), like the price windows, instead of switching the display
  to its built-in clock mode, which didn't show up. `CLOCK_STYLE`,
  `SHOW_DATE` and `FORMAT_24` are removed.
- `my_pypixel_v4.py`: the display's built-in date and time screen is back in
  the rotation, before BTC and IWDA (`SHOW_CLOCK`, `CLOCK_STYLE`,
  `SHOW_DATE`, `FORMAT_24`). The time is sent each time it comes round.
- `my_pypixel_v4.py`: each asset always gets its own full-screen window, in
  turn every `WINDOW_SECONDS`; the shared two-asset window and the
  `SEPARATE_WINDOWS` setting are removed. The price is on one line, rounded
  to as many decimals as fit, both lines are centered, and the "same" symbol
  is 3px wide.

### Added

- `my_pypixel_v4.py`: `SEPARATE_WINDOWS` option. When `True`, BTC and IWDA
  each get the whole screen in turn, every `WINDOW_SECONDS` (10), with the
  whole-number part of the price in bigger 4x7 digits and the decimals below.
- `my_pypixel_v4.py`: BTC/EUR and IWDA in one still 32x32 window instead of
  scrolling text. Each asset shows a ▲ (up, green), ▼ (down, red) or = (same,
  white) symbol, its name and its price, in a built-in 3x5 pixel font. The
  image is only sent again when something on it changes.
- `my_pypixel_v3.py`: a market sentiment window shown after the price window.
  BTC shows the alternative.me Crypto Fear & Greed Index, IWDA the CNN Fear &
  Greed Index, each with an arrow for the change since the previous day.
- `Dockerfile`, `.dockerignore` and `docker-compose.yml` to run the scripts in a
  container on a Linux host, using the host's Bluetooth through BlueZ and D-Bus.
- `requirements.txt` listing the Python dependencies, with `pypixelcolor`
  pinned to 0.5.0.
- This changelog.

### Changed

- `my_pypixel_v3.py`: prices are formatted by a new `format_price()`, which
  uses a dot as the decimal separator, rounds half up to 2 decimal places and
  has no thousands separator or currency symbol (BTC now shows as
  `87123.00`). The `decimals` field of `Ticker` is removed.
- `my_pypixel_v3.py`: BTC is fetched in US dollars (Binance BTCUSDT) and
  converted with a new `usd_to_eur()`, which uses the Binance EURUSDT rate
  and refreshes it every `FX_POLL_SECONDS` (600).
- `my_pypixel_v3.py`: each cell is shifted by its glyph's left side bearing,
  so the arrows and symbols start at exactly the same pixel on both rows.
- `my_pypixel_v3.py`: each row is drawn in three fixed-width pixel columns
  (arrow, symbol, price), set by `ARROW_PX` and `SYMBOL_PX`, so the prices
  start at the same x on both rows. Prices are no longer aligned on the
  decimal point.
- `my_pypixel_v3.py`: the text scrolls in from the right and out to the left
  until the screen is blank, and new prices are only sent at the end of a
  pass. This removes the jump back to the start at the end of each pass.
- The display scripts read the display address from the `MAC_ADDRESS`
  environment variable, and fall back to the address in the file when it is
  not set.
- README: setup uses `requirements.txt`, and a new section explains how to run
  with Docker.
- README: new sections on what you need, the files in the repo, and the
  settings you can tune. The steps now use the `MAC_ADDRESS` environment
  variable instead of editing the scripts.
- README: setup uses `python -m pip`, and a troubleshooting note explains how
  to fix a `bad interpreter` error from a venv that was moved.

## 2026-11-26

### Added

- `my_pypixel_v1.py`: BTC price as text, with a green/red arrow for the
  direction since the last fetch.
- `my_pypixel_v2.py`: the same, drawn as a custom GIF.
- `my_pypixel_v3.py`: two scrolling rows, BTC/EUR (Binance) and IWDA
  (Yahoo Finance).
- `scan_ble.py`: scans for nearby BLE devices and flags likely iPixel
  displays, to find the address to use.
- README with setup and usage instructions, replacing the misnamed `REAME.md`.
