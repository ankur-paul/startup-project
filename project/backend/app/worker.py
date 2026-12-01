"""Background worker: `python -m app.worker`. T07 adds the job loop."""

import asyncio
import logging

log = logging.getLogger("app.worker")


async def run() -> None:
    log.info("worker started")
    while True:  # noqa: ASYNC110 -- T07 polls the job table here (A16)
        await asyncio.sleep(1)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        log.info("worker stopped")


if __name__ == "__main__":
    main()
