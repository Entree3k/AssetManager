"""Line-delimited JSON over stdin/stdout between the desktop app and the engine.

  app → engine   {"id": 7, "method": "library.items", "params": {...}}
  engine → app   {"id": 7, "result": ...}  or  {"id": 7, "error": {"message": ...}}
  engine → app   {"event": "job", "data": {...}}         (no id: notifications)

stdout carries only protocol lines: the real stdout is captured once and
sys.stdout is pointed at stderr, so a stray print in a library can never
corrupt the stream. Requests run on a thread pool, so a slow call (a YouTube
search) never blocks a fast one (a library listing).
"""

from __future__ import annotations

import json
import logging
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Optional, TextIO

log = logging.getLogger(__name__)


class RpcServer:
    def __init__(self, stdin: Optional[TextIO] = None, stdout: Optional[TextIO] = None):
        self._in = stdin or sys.stdin
        self._out = stdout or sys.stdout
        self._write_lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=8, thread_name_prefix="rpc")
        self.api = None

    def emit(self, event: str, data: Any) -> None:
        self._send({"event": event, "data": data})

    def _send(self, message: dict) -> None:
        line = json.dumps(message, default=str, separators=(",", ":"))
        with self._write_lock:
            try:
                self._out.write(line + "\n")
                self._out.flush()
            except (OSError, ValueError):
                pass  # the app went away; the read loop will end

    def _handle(self, request: dict, call: Callable[[str, dict], Any]) -> None:
        req_id = request.get("id")
        try:
            result = call(request.get("method", ""), request.get("params") or {})
            self._send({"id": req_id, "result": result})
        except Exception as exc:
            from .api import ApiError
            from .jobs import redact
            if not isinstance(exc, ApiError):
                log.exception("command %s failed", request.get("method"))
            self._send({"id": req_id, "error": {"message": redact(str(exc)) or type(exc).__name__,
                                                "type": type(exc).__name__}})

    def serve(self, call: Callable[[str, dict], Any]) -> None:
        self.emit("ready", None)
        for line in self._in:
            line = line.strip()
            if not line:
                continue
            try:
                request = json.loads(line)
            except ValueError:
                log.warning("ignored malformed request: %.200s", line)
                continue
            if request.get("method") == "engine.shutdown":
                self._send({"id": request.get("id"), "result": True})
                break
            self._pool.submit(self._handle, request, call)
        # Let requests already received finish; the process exits after this.
        self._pool.shutdown(wait=False)
