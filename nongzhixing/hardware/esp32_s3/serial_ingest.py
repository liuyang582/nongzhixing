"""Monitor ESP32-S3 readings and optionally forward them to Nongzhixing."""

import argparse
import getpass
import http.client
import json
import math
import os
import time
from urllib.parse import urlsplit

import serial


PREFIX = b"NX_SENSORS "
LIMITS = {"temperature": (-50, 70), "humidity": (0, 100), "soil": (0, 100)}


def parse_frame(line):
    if not line.startswith(PREFIX) or not line.endswith(b"\n"):
        return None
    try:
        reading = json.loads(line[len(PREFIX):])
    except (UnicodeDecodeError, ValueError):
        return None
    return reading if isinstance(reading, dict) else None


def make_payload(reading):
    payload = {}
    for name, (low, high) in LIMITS.items():
        value = reading.get(name)
        if type(value) not in (int, float) or not low <= value <= high:
            return None
        payload[name] = value
    payload["note"] = "ESP32-S3 USB 串口采集，土壤湿度为现场两点标定的相对值"
    return payload


def send(api, token, payload):
    connection_type = http.client.HTTPSConnection if api.scheme == "https" else http.client.HTTPConnection
    connection = connection_type(api.hostname, api.port, timeout=10)
    try:
        connection.request(
            "POST",
            api.path.rstrip("/") + "/api/iot/ingest",
            body=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Device-Token": token},
        )
        response = connection.getresponse()
        if response.status != 200:
            return response.status, {}
        body = json.loads(response.read())
        if not isinstance(body, dict) or body.get("ok") is not True:
            raise ValueError("后端未确认写入")
        return response.status, body
    finally:
        connection.close()


def monitor(port_name, api, token, interval, once):
    next_upload = 0.0
    while True:
        try:
            with serial.Serial(baudrate=115200, timeout=1) as port:
                port.port = port_name
                port.dtr = False
                port.rts = False
                port.open()
                print(f"{port_name} 已连接，等待开发板数据。", flush=True)
                while True:
                    line = port.read_until(size=512)
                    reading = parse_frame(line)
                    if reading is None:
                        if line:
                            print(line.decode("utf-8", "replace").rstrip(), flush=True)
                        continue
                    print(json.dumps(reading, ensure_ascii=False), flush=True)
                    if api is None:
                        if once:
                            return 0
                        continue
                    payload = make_payload(reading)
                    if payload is None or time.monotonic() < next_upload:
                        continue
                    next_upload = time.monotonic() + interval
                    try:
                        status, body = send(api, token, payload)
                    except (OSError, http.client.HTTPException, ValueError) as error:
                        print(f"上报失败：{error}", flush=True)
                        continue
                    if status != 200:
                        print(f"上报失败，HTTP {status}。", flush=True)
                        if status in (401, 403, 404, 409, 422):
                            return 1
                        continue
                    if body.get("duplicate"):
                        print("后端已收到，该时间点的记录已存在。", flush=True)
                        continue
                    print(f"农知行环境记录 #{body.get('record_id')}", flush=True)
                    if once:
                        return 0
        except serial.SerialException as error:
            print(f"等待串口 {port_name}：{error}", flush=True)
            time.sleep(3)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", default="COM6")
    parser.add_argument("--upload", action="store_true", help="将完整实测读数写入农知行")
    parser.add_argument("--url", default=os.environ.get("NX_API_URL", "http://127.0.0.1:8000"))
    parser.add_argument("--interval", type=float, default=60, help="上报间隔（秒）")
    parser.add_argument("--once", action="store_true", help="读取一帧或写入一条记录后退出")
    args = parser.parse_args()
    if not math.isfinite(args.interval) or args.interval < 1:
        parser.error("--interval 必须为至少 1 秒的有限数值")
    api = None
    token = ""
    if args.upload:
        try:
            api = urlsplit(args.url)
            api.port  # Validate the port before requesting a token.
        except ValueError:
            parser.error("--url 端口或格式错误")
        if api.scheme not in ("http", "https") or not api.hostname or api.query or api.fragment or api.username:
            parser.error("--url 必须是后端的 HTTP(S) 基础地址")
        token = os.environ.get("NX_DEVICE_TOKEN") or getpass.getpass("农知行设备令牌：")
        if not token.strip():
            parser.error("启用上报时需要设备令牌")
    try:
        return monitor(args.port, api, token.strip(), args.interval, args.once)
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
