"""模拟传感器网关上报，用于未接硬件时联调 /api/iot/ingest。

用法（在 hou 目录）：
    .\\.venv\\Scripts\\python.exe scripts\\simulate_device.py --token nxd_xxx
    .\\.venv\\Scripts\\python.exe scripts\\simulate_device.py --token nxd_xxx --profile heat --interval 3
    .\\.venv\\Scripts\\python.exe scripts\\simulate_device.py --token nxd_xxx --once

令牌在管理后台“设备接入”登记设备后显示一次；也可用环境变量 NX_DEVICE_TOKEN。
本脚本只依赖 Python 标准库，不需要额外安装。
"""
# 导入参数解析：命令行控制目标地址、令牌、间隔与数据曲线
import argparse
# 导入 JSON：构造上报请求体
import json
# 导入数学函数：生成正弦日变化曲线
import math
# 导入操作系统接口：读取环境变量中的令牌
import os
# 导入系统退出码
import sys
# 导入时间：生成设备时间戳并控制上报间隔
import time
# 导入 URL 请求与错误类型：标准库发送 HTTP 请求
import urllib.error
import urllib.request


# 按曲线生成一组温湿度与土壤数据；profile=normal 模拟昼夜变化
def sample(profile: str, now: float) -> tuple[float, float, float]:
    # 正常模式：温度、湿度按 24 小时正弦变化，土壤湿度缓慢下降
    if profile == "normal":
        # 当前小时（含小数），用于模拟日变化
        hour = time.localtime(now).tm_hour + time.localtime(now).tm_min / 60
        # 温度 24±3℃，8 点后升温
        temperature = 24 + 3 * math.sin((hour - 8) / 24 * 2 * math.pi)
        # 湿度与温度大致反向
        humidity = 65 - 10 * math.sin((hour - 8) / 24 * 2 * math.pi)
        # 土壤湿度缓慢波动
        soil = 45 - 2 * math.sin(now / 600)
    # 高温场景：用于演示阈值告警
    elif profile == "heat":
        temperature, humidity, soil = 39.5, 48.0, 32.0
    # 干旱场景：用于演示土壤湿度过低告警
    else:
        temperature, humidity, soil = 28.0, 55.0, 12.0
    # 限制到接口允许范围并保留一位小数
    return round(temperature, 1), round(max(0.0, min(100.0, humidity)), 1), round(max(0.0, min(100.0, soil)), 1)


# 发送一次上报；成功返回 (状态, 响应字典)，失败抛异常
def send(url: str, token: str, temperature: float, humidity: float, soil: float, note: str) -> tuple[int, dict]:
    # 组装与固件一致的请求体；ts 使用 Unix 秒
    payload = {"temperature": temperature, "humidity": humidity, "soil": soil,
               "ts": int(time.time()), "note": note}
    # 构造 POST 请求，令牌放在 X-Device-Token 头
    request = urllib.request.Request(
        url.rstrip("/") + "/api/iot/ingest",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", "X-Device-Token": token},
        method="POST",
    )
    # 10 秒超时，避免网络异常时卡死
    with urllib.request.urlopen(request, timeout=10) as response:
        # 解析后端返回
        return response.status, json.loads(response.read().decode("utf-8"))


# 主函数：解析参数并循环上报
def main() -> int:
    # 参数说明
    parser = argparse.ArgumentParser(description="农知行传感器接入模拟器")
    parser.add_argument("--url", default=os.environ.get("NX_API_URL", "http://127.0.0.1:8000"),
                        help="后端地址，默认 http://127.0.0.1:8000")
    parser.add_argument("--token", default=os.environ.get("NX_DEVICE_TOKEN", ""),
                        help="设备令牌，登记设备时显示一次；也可设置 NX_DEVICE_TOKEN")
    parser.add_argument("--interval", type=float, default=5.0, help="上报间隔（秒），默认 5")
    parser.add_argument("--count", type=int, default=0, help="上报次数，0 表示持续运行")
    parser.add_argument("--profile", choices=["normal", "heat", "dry"], default="normal",
                        help="数据曲线：normal 正常 / heat 高温 / dry 干旱")
    parser.add_argument("--note", default="演示模拟设备", help="写入环境记录的设备备注")
    parser.add_argument("--once", action="store_true", help="只上报一次后退出")
    # 解析命令行
    args = parser.parse_args()
    # 检查令牌
    if not args.token:
        print("缺少设备令牌：请用 --token 或环境变量 NX_DEVICE_TOKEN 提供。", file=sys.stderr)
        return 2
    # --once 等价于 count=1
    count = 1 if args.once else args.count
    # 已上报次数
    sent = 0
    # 打印运行信息
    print(f"目标 {args.url}，曲线 {args.profile}，间隔 {args.interval}s；Ctrl+C 停止。")
    try:
        # 循环上报
        while True:
            # 生成采样值
            temperature, humidity, soil = sample(args.profile, time.time())
            # 时间前缀便于对照日志
            stamp = time.strftime("%H:%M:%S")
            try:
                # 发送数据
                status, body = send(args.url, args.token, temperature, humidity, soil, args.note)
            except urllib.error.HTTPError as error:
                # 读取后端错误信息，便于定位令牌或字段问题
                detail = error.read().decode("utf-8", "replace")
                print(f"[{stamp}] 上报失败 HTTP {error.code}: {detail}")
                # 令牌错误、设备停用属于配置问题，直接退出
                if error.code in (401, 403, 404, 409):
                    return 1
            except urllib.error.URLError as error:
                # 网络不通时只提示，脚本继续重试，便于后端重启期间保持运行
                print(f"[{stamp}] 无法连接 {args.url}: {error.reason}")
            else:
                # 区分新增与重复时间戳
                if body.get("duplicate"):
                    print(f"[{stamp}] {temperature}℃ {humidity}% {soil}% -> 重复时间戳已忽略")
                else:
                    print(f"[{stamp}] {temperature}℃ {humidity}% {soil}% -> 记录 #{body.get('record_id')}")
            # 计数并在达到次数后退出
            sent += 1
            if count and sent >= count:
                return 0
            # 等待下一个周期
            time.sleep(args.interval)
    except KeyboardInterrupt:
        # 手工停止
        print("\n已停止。")
        return 0


# 脚本入口
if __name__ == "__main__":
    raise SystemExit(main())
