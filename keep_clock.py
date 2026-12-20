"""
Keep the iPixel display on its built-in clock, even after it is unplugged.

The display doesn't keep the clock mode (or the time) when it loses power, and
comes back on its factory "LED" screen. This script stays running on your
computer and, every time it can reach the display, connects, sets the time and
switches it to the clock. While connected it re-syncs the time every
RESYNC_SECONDS. When the display goes away (unplugged, out of range), it tries
again every RETRY_SECONDS until the display is back.

It holds the Bluetooth connection, so stop it before running one of the price
scripts or using the phone app.

Usage:
    MAC_ADDRESS=20937C6B-771E-0791-5446-BE4037419563 python3 keep_clock.py

To start it automatically when you log in on a Mac, see "Keep the clock after
unplugging" in README.md.
"""

import asyncio
import logging
import os

from pypixelcolor.commands.set_clock_mode import set_clock_mode
from pypixelcolor.commands.set_time import set_time
from pypixelcolor.lib.device_session import DeviceSession

# Set MAC_ADDRESS in the environment to override.
MAC_ADDRESS = os.environ.get("MAC_ADDRESS", "20937C6B-771E-0791-5446-BE4037419563")

CLOCK_STYLE = 1         # 0-8, the display's built-in clock styles
SHOW_DATE = True
FORMAT_24 = True

RETRY_SECONDS = 10      # how often to look for the display while it's away
CHECK_SECONDS = 2       # how often to check that the connection is still up
RESYNC_SECONDS = 3600   # how often to send the time again while connected

log = logging.getLogger("keep_clock")


async def show_clock(session: DeviceSession) -> None:
    # set_clock_mode() takes today's date from this computer; set_time() the time.
    await session.execute_command(set_time)
    await session.execute_command(
        set_clock_mode, style=CLOCK_STYLE, show_date=SHOW_DATE, format_24=FORMAT_24
    )


async def stay_connected(session: DeviceSession) -> None:
    """Return when the display disconnects."""
    waited = 0
    while session.is_connected:
        await asyncio.sleep(CHECK_SECONDS)
        waited += CHECK_SECONDS
        if waited >= RESYNC_SECONDS and session.is_connected:
            await session.execute_command(set_time)
            waited = 0


async def main() -> None:
    log.info("Watching %s (Ctrl+C to stop)", MAC_ADDRESS)
    while True:
        session = DeviceSession(MAC_ADDRESS)
        try:
            await session.connect()
            await show_clock(session)
            log.info("Display connected, clock set")
            await stay_connected(session)
            log.info("Display disconnected, waiting for it to come back")
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.debug("Display not reachable: %s", e)
        finally:
            if session.is_connected:
                try:
                    await session.disconnect()
                except Exception:
                    pass
        await asyncio.sleep(RETRY_SECONDS)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s")
    # pypixelcolor logs every connect attempt at INFO; keep only its warnings.
    logging.getLogger("pypixelcolor").setLevel(logging.WARNING)
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        pass
