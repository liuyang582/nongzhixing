"""Forward measured COM6 frames to Nongzhixing through an SSH tunnel."""

import argparse
import ctypes
from ctypes import wintypes
import http.client
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener


UPLOAD_SECONDS = 3
BROKER = "http://127.0.0.1:8765/"
BROKER_ID = b"nongzhixing-sensor-dashboard"
FIELDS = ("temperature", "humidity", "soil", "soil_voltage", "soil_raw")
OPENER = build_opener(ProxyHandler({}))
HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)


class DataBlob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def dpapi(data, protect):
    crypt32 = ctypes.WinDLL("crypt32", use_last_error=True)
    operation = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    operation.argtypes = (
        ctypes.POINTER(DataBlob), ctypes.c_void_p, ctypes.c_void_p,
        ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ctypes.POINTER(DataBlob),
    )
    operation.restype = wintypes.BOOL
    buffer = ctypes.create_string_buffer(data)
    source = DataBlob(len(data), ctypes.cast(buffer, ctypes.c_void_p))
    result = DataBlob()
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ctypes.WinError(ctypes.get_last_error())
    kernel32 = ctypes.WinDLL("kernel32")
    kernel32.LocalFree.argtypes = (ctypes.c_void_p,)
    kernel32.LocalFree.restype = ctypes.c_void_p
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        kernel32.LocalFree(result.data)


def read_token(token_file):
    return dpapi(token_file.read_bytes(), protect=False).decode("ascii")


def wait_for(url, process=None):
    deadline = time.monotonic() + 12
    while time.monotonic() < deadline and (process is None or process.poll() is None):
        try:
            with OPENER.open(url, timeout=1) as response:
                if response.status == 200:
                    return response.read(2048)
        except OSError:
            time.sleep(0.25)
    raise OSError("实时上报服务未就绪：" + url)


def open_broker():
    try:
        with OPENER.open(BROKER + "health", timeout=1) as response:
            if response.read(200) == BROKER_ID:
                return None
            raise ValueError("本机 8765 端口已被其他服务占用")
    except URLError:
        return subprocess.Popen(
            [sys.executable, "-B", str(Path(__file__).with_name("sensor_dashboard.py")), "--no-browser"],
            creationflags=HIDDEN,
        )


def open_tunnel(host, user, identity, port):
    if not re.fullmatch(r"[A-Za-z0-9.][A-Za-z0-9.-]*", host) or not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", user):
        raise ValueError("SSH 主机或用户名格式错误")
    return subprocess.Popen(
        [
            "ssh.exe", "-N", "-T", "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "StrictHostKeyChecking=yes", "-o", "ExitOnForwardFailure=yes",
            "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=3",
            "-i", str(identity), "-L", f"127.0.0.1:{port}:127.0.0.1:8000",
            f"{user}@{host}",
        ],
        creationflags=HIDDEN,
    )


def send_frames(port, token, tunnel):
    last_sent = 0
    sent = 0
    while tunnel.poll() is None:
        cloud = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
        try:
            with OPENER.open(BROKER + "api/events", timeout=8) as source:
                for line in source:
                    if tunnel.poll() is not None:
                        break
                    if not line.startswith(b"data: "):
                        continue
                    snapshot = json.loads(line[6:])
                    if snapshot["state"] != "live" or not snapshot["samples"]:
                        continue
                    sample = snapshot["samples"][-1]
                    if time.time_ns() // 1_000_000 - sample["time"] > 1500:
                        continue
                    now = time.monotonic()
                    if now - last_sent < UPLOAD_SECONDS:
                        continue
                    payload = {key: sample.get(key) for key in FIELDS}
                    if all(payload[key] is None for key in FIELDS if key != "soil_raw"):
                        continue
                    last_sent = now
                    cloud.request(
                        "POST", "/api/iot/telemetry", json.dumps(payload),
                        {"Content-Type": "application/json", "X-Device-Token": token},
                    )
                    response = cloud.getresponse()
                    response.read()
                    if response.status == 204:
                        sent += 1
                        if sent == 1:
                            print("已上传第一笔真实传感器读数。", flush=True)
                    elif response.status in (401, 403, 404, 409, 422):
                        raise ValueError(f"服务器拒绝读数：HTTP {response.status}")
                    elif response.status != 429:
                        raise OSError(f"实时上报暂不可用：HTTP {response.status}")
        except (OSError, http.client.HTTPException) as error:
            print(f"等待重新连接：{error}", flush=True)
            time.sleep(1)
        finally:
            cloud.close()
    raise OSError("SSH 隧道已断开")


def main():
    config_dir = Path(os.environ["LOCALAPPDATA"]) / "Nongzhixing" / "sensor-relay"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=config_dir / "config.json")
    args = parser.parse_args()
    try:
        config = json.loads(args.config.read_text(encoding="utf-8-sig"))
        identity = Path(config["ssh_identity"]).expanduser()
        token = read_token(args.config.parent / "device-token.dpapi")
        if not token.startswith("nxd_"):
            raise ValueError("设备令牌无效")
        port = config.get("forward_port", 18765)
        if type(port) is not int or not 1 <= port <= 65535:
            raise ValueError("隧道端口无效")
        broker = open_broker()
        if wait_for(BROKER + "health", broker) != BROKER_ID:
            raise ValueError("本机串口看板无响应")
        while True:
            tunnel = open_tunnel(config["ssh_host"], config["ssh_user"], identity, port)
            try:
                wait_for(f"http://127.0.0.1:{port}/api/health", tunnel)
                send_frames(port, token, tunnel)
            except OSError as error:
                print(f"正在恢复 SSH 隧道：{error}", flush=True)
            finally:
                if tunnel.poll() is None:
                    tunnel.terminate()
                    tunnel.wait(timeout=5)
            time.sleep(3)
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"无法运行公网上报：{error}", file=sys.stderr, flush=True)
        return 1
    except KeyboardInterrupt:
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
