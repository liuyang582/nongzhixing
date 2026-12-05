"""Serve the ESP32-S3 live sensor dashboard on this computer."""

import argparse
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import socket
from threading import Condition, Event, Thread
import time
from urllib.error import URLError
from urllib.request import urlopen
import webbrowser

import serial

from serial_ingest import LIMITS, parse_frame


PAGE = Path(__file__).with_suffix(".html")
FIELD_LIMITS = {**LIMITS, "soil_raw": (0, 65535), "soil_voltage": (0, 3.6)}
HISTORY_SECONDS = 300
DASHBOARD_ID = b"nongzhixing-sensor-dashboard"


class Readings:
    def __init__(self, port):
        self.port = port
        self._changed = Condition()
        self._history = deque(maxlen=3600)
        self._sample_id = 0
        self._collect_until = 0
        self._last_received = 0
        self._state = "waiting"
        self._listeners = 0
        self._revision = 0

    def _snapshot(self, now, after_sample=0):
        state = self._state
        if state == "live" and now - self._last_received > 12:
            state = "stale"
        cutoff = int((time.time() - HISTORY_SECONDS) * 1000)
        samples = []
        for reading in reversed(self._history):
            if reading["id"] <= after_sample or reading["time"] < cutoff:
                break
            samples.append(reading)
        samples.reverse()
        return {"port": self.port, "state": state, "samples": samples}

    def snapshot(self):
        with self._changed:
            now = time.monotonic()
            self._collect_until = now + 12
            return self._snapshot(now)

    def add_listener(self):
        with self._changed:
            self._listeners += 1

    def remove_listener(self):
        with self._changed:
            self._listeners -= 1

    def event_snapshot(self, previous_revision, after_sample):
        with self._changed:
            self._changed.wait_for(lambda: self._revision != previous_revision, timeout=3)
            return self._revision, self._snapshot(time.monotonic(), after_sample)

    def _notify(self):
        self._revision += 1
        self._changed.notify_all()

    def in_use(self):
        with self._changed:
            return self._listeners > 0 or time.monotonic() < self._collect_until

    def set_state(self, state):
        with self._changed:
            if self._state != state:
                self._state = state
                self._notify()

    def add(self, reading):
        sample = {"time": time.time_ns() // 1_000_000}
        for field, (low, high) in FIELD_LIMITS.items():
            value = reading.get(field)
            sample[field] = value if type(value) in (int, float) and low <= value <= high else None
        with self._changed:
            self._sample_id += 1
            sample["id"] = self._sample_id
            self._history.append(sample)
            self._last_received = time.monotonic()
            self._state = "live"
            self._notify()


def collect(readings, stop):
    while not stop.is_set():
        if not readings.in_use():
            stop.wait(0.35)
            continue
        try:
            with serial.Serial(baudrate=115200, timeout=0.75) as port:
                port.port = readings.port
                port.dtr = False
                port.rts = False
                port.open()
                readings.set_state("waiting")
                while readings.in_use() and not stop.is_set():
                    frame = parse_frame(port.read_until(size=512))
                    if frame is not None:
                        readings.add(frame)
            readings.set_state("waiting")
        except serial.SerialException:
            readings.set_state("unavailable")
            stop.wait(2)


class DashboardServer(ThreadingHTTPServer):
    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 0)
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            self.allow_reuse_address = False
        super().server_bind()


class DashboardHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/":
            self.reply("text/html; charset=utf-8", self.server.page)
        elif self.path == "/api/readings":
            snapshot = self.server.readings.snapshot()
            self.reply("application/json; charset=utf-8", json.dumps(snapshot).encode("utf-8"))
        elif self.path == "/api/events":
            self.events()
        elif self.path == "/health":
            self.reply("text/plain", DASHBOARD_ID)
        else:
            self.send_error(404)

    def events(self):
        readings = self.server.readings
        readings.add_listener()
        try:
            self.connection.settimeout(5)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            revision = -1
            last_sample = 0
            previous = None
            while True:
                revision, snapshot = readings.event_snapshot(revision, last_sample)
                if snapshot["samples"]:
                    last_sample = snapshot["samples"][-1]["id"]
                data = json.dumps(snapshot, separators=(",", ":")).encode("utf-8")
                self.wfile.write(b": keepalive\n\n" if data == previous else b"data: " + data + b"\n\n")
                self.wfile.flush()
                previous = data
        except OSError:
            pass
        finally:
            readings.remove_listener()

    def reply(self, content_type, data):
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def log_message(self, format, *args):
        pass


def dashboard_running(url):
    try:
        with urlopen(url + "health", timeout=1) as response:
            return response.read(len(DASHBOARD_ID) + 1) == DASHBOARD_ID
    except (OSError, URLError):
        return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM6", help="开发板串口")
    parser.add_argument("--http-port", type=int, default=8765, help="本地看板端口")
    parser.add_argument("--no-browser", action="store_true", help="启动时不打开浏览器")
    args = parser.parse_args()
    if not 1 <= args.http_port <= 65535:
        parser.error("--http-port 必须在 1–65535 之间")

    url = f"http://127.0.0.1:{args.http_port}/"
    try:
        server = DashboardServer(("127.0.0.1", args.http_port), DashboardHandler)
    except OSError as error:
        if not dashboard_running(url):
            parser.exit(1, f"无法启动本地看板：{error}\n")
        if not args.no_browser:
            webbrowser.open(url)
        print(f"看板已运行 {url}", flush=True)
        return

    with server:
        server.page = PAGE.read_bytes()
        server.readings = Readings(args.port)
        stop = Event()
        collector = Thread(target=collect, args=(server.readings, stop), daemon=True)
        collector.start()
        print(f"传感器看板 {url}   串口 {args.port}", flush=True)
        if not args.no_browser:
            Thread(target=webbrowser.open, args=(url,), daemon=True).start()
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            stop.set()
            collector.join(timeout=2)


if __name__ == "__main__":
    main()
