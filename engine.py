"""Asset Manager engine: the Python half of the desktop app.

The Tauri app starts this as a child process and talks to it over stdin/stdout
(see core/rpc.py). Run it directly to poke at it by hand:

    python engine.py
    {"id": 1, "method": "app.info"}
"""

from __future__ import annotations

import logging
import os
import sys
from logging.handlers import RotatingFileHandler


def setup_logging() -> None:
    from core import paths
    handlers: list[logging.Handler] = [logging.StreamHandler(sys.stderr)]
    try:
        handlers.append(RotatingFileHandler(paths.data_dir() / "engine.log",
                                            maxBytes=2_000_000, backupCount=2, encoding="utf-8"))
    except OSError:
        pass
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("urllib3").setLevel(logging.WARNING)


def main() -> None:
    # Claim the real stdout for the protocol before anything can print to it.
    protocol_out = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8", newline="\n")
    sys.stdout = sys.stderr
    protocol_in = open(sys.stdin.fileno(), "r", encoding="utf-8", closefd=False)

    setup_logging()

    from core.api import Api
    from core.rpc import RpcServer

    server = RpcServer(protocol_in, protocol_out)
    api = Api(server.emit)
    try:
        server.serve(api.call)
    finally:
        api.shutdown()


if __name__ == "__main__":
    main()
