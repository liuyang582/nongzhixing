# =============================================================================
# iot.py —— 硬件接入层
# 职责：设备登记与令牌管理、传感器数据接入、在线状态判断、离线告警巡检。
# 设计：设备用独立令牌认证，不占用用户 JWT；数据写入仍复用环境监测模块，
#       因此阈值预警、Redis 缓存、看板曲线和移动端无需为新硬件单独改逻辑。
# =============================================================================

# 导入 asyncio：后台离线巡检任务使用异步休眠与线程卸载
import asyncio
# 导入 hashlib：设备令牌只保存 SHA-256 哈希，数据库泄露也拿不到明文
import hashlib
# 导入日志：离线巡检失败只记录日志，不中断服务
import logging
# 导入安全随机数与时间：生成设备令牌、处理设备上报时间戳
import secrets
import time
# 导入日期时间：计算在线窗口、记录最近上报时间
from datetime import datetime
# 导入 FastAPI 依赖、异常与请求头
import httpx
from fastapi import Depends, Header, HTTPException, Response
from fastapi.responses import StreamingResponse
# 导入 Pydantic：请求体模型与字段约束
from pydantic import BaseModel, Field
from redis.exceptions import RedisError
# 导入 SQLAlchemy 查询函数与会话类型
from sqlalchemy import select
from sqlalchemy.orm import Session
# 导入设备模型、记录模型、用户模型与独立会话工厂
from .core import Device, Record, User, SessionLocal, settings
from .live_iot import LiveSample, cloud_sensor_events, publish

# 日志器：设备离线巡检等后台任务的异常记录
logger = logging.getLogger("nongzhixing.iot")

# 设备类型枚举：与“设备接入档案”台账保持一致，避免出现无法解释的类型
DEVICE_KINDS = ["温湿度传感器", "土壤传感器", "虫情灯", "摄像头"]


# 令牌哈希：统一 SHA-256，十六进制 64 位，可直接建索引比对
def token_hash(token: str) -> str:
    # 编码为字节后计算摘要
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


# 新设备令牌：明文形如 nxd_xxx，只在登记或轮换时返回一次
def new_token() -> str:
    # token_urlsafe(32) 约 43 个字符，带可读前缀便于现场识别
    return "nxd_" + secrets.token_urlsafe(32)


# 在线判断：最近上报时间在窗口内即视为在线；窗口取采集周期 3 倍与配置最小值
def is_online(device: Device) -> bool:
    # 从未上报过的设备一律显示离线
    if not device.last_seen:
        return False
    # 窗口不会小于 IOT_OFFLINE_SECONDS，避免短周期设备频繁抖动
    window = max((device.frequency or 60) * 3, settings.iot_offline_seconds)
    # 用服务器时间判断，设备自身时间只用于去重
    return (datetime.now() - device.last_seen).total_seconds() <= window


# 设备序列化：返回前端需要的信息，绝不包含令牌哈希
def device_info(db: Session, device: Device) -> dict:
    # 绑定地块与所属账号用于展示；查询失败时留空，不影响列表
    plot = db.get(Record, device.plot_id)
    owner = db.get(User, device.owner_id)
    # 返回台账字段与实时在线状态
    return {"id": device.id, "device_no": device.device_no, "kind": device.kind,
            "plot_id": device.plot_id,
            "plot": plot.title if plot and plot.module == "lands" else None,
            "owner_id": device.owner_id, "owner": owner.name if owner else None,
            "org": device.org, "district": device.district, "frequency": device.frequency,
            "enabled": device.enabled, "online": is_online(device),
            "last_seen": device.last_seen.isoformat() if device.last_seen else None,
            "created_at": device.created_at.isoformat()}


# 离线巡检：为超时未上报的启用设备生成“设备离线”告警，同一设备只保留一条未关闭告警
def scan_offline() -> int:
    # 统计本轮新增告警数，供管理员手动扫描接口返回
    created = 0
    # 独立会话：后台任务不依赖任何请求上下文
    with SessionLocal() as db:
        # 当前服务器时间
        now = datetime.now()
        # 只检查已启用且至少上报过一次的设备；从未上线的设备由登记界面提示
        devices = db.scalars(select(Device).where(Device.enabled == True, Device.last_seen.is_not(None))).all()
        # 预读全部未关闭告警，用于去重，避免每轮重复生成
        alerts = db.scalars(select(Record).where(Record.module == "alerts", Record.status != "已关闭")).all()
        # 逐台设备判断
        for device in devices:
            # 离线窗口与在线判断保持同一口径
            window = max((device.frequency or 60) * 3, settings.iot_offline_seconds)
            # 仍在窗口内则跳过
            if (now - device.last_seen).total_seconds() <= window:
                continue
            # 已有未关闭的离线告警则跳过，问题未处理前不重复打扰
            if any(a.data.get("device_id") == device.id and a.data.get("type") == "设备离线" for a in alerts):
                continue
            # 所属账号或地块被删除时不生成告警，避免产生无归属记录
            owner = db.get(User, device.owner_id)
            plot = db.get(Record, device.plot_id)
            if not owner or not plot:
                continue
            # 告警直接写入台账：带地块、设备、类型、等级与处理建议
            alert = Record(module="alerts", title=f"{plot.title} · 设备 {device.device_no} 离线",
                           status="待处理", creator_id=owner.id, org=owner.org, district=owner.district,
                           demo=False, data={"plot_id": plot.id, "plot": plot.title,
                                             "device_id": device.id, "device": device.device_no,
                                             "type": "设备离线", "level": "关注",
                                             "note": f"设备 {device.device_no} 最近一次上报 {device.last_seen:%Y-%m-%d %H:%M:%S}，"
                                                     f"已超过离线判定窗口 {int(window)} 秒。请检查供电、网络和传感器连接。"})
            # 加入会话和内存列表，保证同一轮内不会重复生成
            db.add(alert)
            alerts.append(alert)
            created += 1
        # 有新增时才提交，减少无意义写事务
        if created:
            db.commit()
    # 返回本轮新增数量
    return created


# 后台巡检循环：服务启动后每 60 秒扫描一次，数据库操作放到线程池避免阻塞事件循环
async def offline_watch():
    # 只要任务未被取消就持续运行
    while True:
        # 固定间隔；首次扫描也要等本轮休眠结束，避免启动瞬间误报
        await asyncio.sleep(60)
        # 捕获循环取消，交给 lifespan 正常结束
        try:
            await asyncio.to_thread(scan_offline)
        except asyncio.CancelledError:
            # 取消异常必须继续抛出，否则任务无法退出
            raise
        except Exception:
            # 数据库抖动等异常只记录，不终止巡检
            logger.exception("设备离线巡检失败")


# 设备登记请求体：编号、类型、绑定地块与采集周期
class DeviceIn(BaseModel):
    # 设备编号：现场唯一标识，只允许常见可打印字符
    device_no: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_.:\-]+$")
    # 设备类型
    kind: str = Field(default="温湿度传感器", max_length=32)
    # 绑定地块 ID：必须是本平台已登记地块
    plot_id: int = Field(gt=0)
    # 采集周期（秒）
    frequency: int = Field(default=60, ge=1, le=86400)


# 数据上报请求体：三项实测值必填，时间戳可选
class IngestIn(BaseModel):
    # 空气温度：与手工录入范围一致
    temperature: float = Field(ge=-50, le=70)
    # 空气湿度：0–100
    humidity: float = Field(ge=0, le=100)
    # 土壤湿度：0–100
    soil: float = Field(ge=0, le=100)
    # 设备采集时间（Unix 秒）：用于幂等去重与顺序判断
    ts: int | None = Field(default=None, ge=0)
    # 设备备注：如探头埋深、固件版本
    note: str = Field(default="", max_length=500)


async def local_sensor_events():
    """Relay complete events from the single reader of the local USB port."""
    url = "http://127.0.0.1:8765/api/events"
    timeout = httpx.Timeout(8, connect=2)
    try:
        async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
            async with client.stream("GET", url) as upstream:
                upstream.raise_for_status()
                if not upstream.headers.get("content-type", "").startswith("text/event-stream"):
                    yield 'data: {"state":"unavailable","samples":[]}\n\n'
                    return
                async for line in upstream.aiter_lines():
                    if line.startswith(("data: ", ":")):
                        yield line + "\n\n"
    except httpx.HTTPError:
        yield 'data: {"state":"unavailable","samples":[]}\n\n'


def authenticated_device(db, token):
    if not token:
        raise HTTPException(401, "缺少设备令牌")
    device = db.scalar(select(Device).where(Device.token_hash == token_hash(token)))
    if not device:
        raise HTTPException(401, "设备令牌无效")
    if not device.enabled:
        raise HTTPException(403, "设备已停用，请联系管理员")
    return device


def close_offline_alerts(db, device):
    alerts = db.scalars(select(Record).where(
        Record.module == "alerts", Record.org == device.org, Record.status != "已关闭"
    ))
    for alert in alerts:
        if alert.data.get("device_id") == device.id and alert.data.get("type") == "设备离线":
            alert.status = "已关闭"
            alert.data = {
                **alert.data,
                "note": (alert.data.get("note") or "")
                        + f"；{datetime.now():%Y-%m-%d %H:%M} 设备恢复上报，系统自动关闭。",
            }


# 安装函数：把设备管理与数据接入路由注册到 FastAPI 应用
def install(app, ns):
    # 从 main.py 的全局命名空间取出公共依赖；cache 必须在使用时取，便于测试替换
    current = ns["current_user"]
    get_db = ns["get_db"]
    audit = ns["audit"]
    record_event = ns["record_event"]
    validate_data = ns["validate_data"]
    RecordInput = ns["RecordInput"]

    # 管理员依赖：设备登记与令牌管理只允许系统管理员
    def admin_only(user=Depends(current)):
        # 非管理员一律拒绝
        if user.role != "admin":
            raise HTTPException(403, "仅系统管理员可管理接入设备")
        # 返回管理员用户
        return user

    @app.get("/api/iot/live")
    def live_sensors(user=Depends(current), db: Session = Depends(get_db)):
        if user.role != "farmer":
            raise HTTPException(403, "仅经营主体可查看本机传感器")
        if settings.iot_local_enabled:
            events = local_sensor_events()
        else:
            devices = db.execute(select(Device.id, Device.device_no, Record.title)
                .join(Record, Record.id == Device.plot_id)
                .where(Device.owner_id == user.id, Device.enabled.is_(True),
                       Record.creator_id == user.id, Record.module == "lands")).all()
            if not devices:
                raise HTTPException(404, "当前账号未绑定传感器")
            events = cloud_sensor_events(ns["cache"], devices)
        db.close()
        return StreamingResponse(
            events,
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.post("/api/iot/telemetry", status_code=204)
    async def upload_live_sample(body: LiveSample,
                                 x_device_token: str = Header(default="", alias="X-Device-Token"),
                                 db: Session = Depends(get_db)):
        device = authenticated_device(db, x_device_token)
        owner = db.get(User, device.owner_id)
        if not owner or not owner.active:
            raise HTTPException(403, "设备所属账号已停用")
        plot = db.get(Record, device.plot_id)
        if not plot or plot.module != "lands" or plot.creator_id != owner.id:
            raise HTTPException(409, "设备未绑定有效地块")
        try:
            accepted = await publish(ns["cache"], device.id, body)
        except RedisError as error:
            raise HTTPException(503, "实时采集服务暂不可用") from error
        if not accepted:
            raise HTTPException(429, "实时上报过于频繁")
        now = datetime.now()
        if device.last_seen is None or (now - device.last_seen).total_seconds() >= 10:
            if not is_online(device):
                close_offline_alerts(db, device)
            device.last_seen = now
            db.commit()
        return Response(status_code=204)

    # 登记设备：管理员选择地块后自动继承地块创建人作为数据归属主体
    @app.post("/api/admin/devices")
    def create_device(body: DeviceIn, user=Depends(admin_only), db: Session = Depends(get_db)):
        # 设备编号全局唯一，避免两台设备写同一台账
        if db.scalar(select(Device).where(Device.device_no == body.device_no)):
            raise HTTPException(409, "设备编号已存在")
        # 只接受目录中已定义的类型，保持台账口径一致
        if body.kind not in DEVICE_KINDS:
            raise HTTPException(422, f"设备类型应为：{'、'.join(DEVICE_KINDS)}")
        # 按 ID 查询地块，不套用管理员数据范围（管理员默认不浏览经营台账）
        plot = db.get(Record, body.plot_id)
        if not plot or plot.module != "lands":
            raise HTTPException(404, "绑定地块不存在")
        # 数据归属地块创建人；必须是启用的经营主体账号
        owner = db.get(User, plot.creator_id)
        if not owner or not owner.active or owner.role != "farmer":
            raise HTTPException(422, "地块所属经营主体账号不可用，不能接入传感器")
        # 生成一次性令牌，数据库只落哈希
        token = new_token()
        device = Device(device_no=body.device_no, kind=body.kind, plot_id=plot.id,
                        owner_id=owner.id, org=owner.org, district=owner.district,
                        token_hash=token_hash(token), frequency=body.frequency)
        # 写库、审计并提交
        db.add(device)
        db.flush()
        audit(db, user, "登记接入设备", {"device_id": device.id, "device_no": device.device_no, "plot_id": plot.id})
        db.commit()
        # 令牌只在本次响应出现，界面必须提示用户立即保存
        return {**device_info(db, device), "token": token,
                "token_note": "令牌仅显示这一次，请立即写入设备配置；遗失请轮换。"}

    # 设备列表：管理员查看在线状态与绑定关系
    @app.get("/api/admin/devices")
    def list_devices(user=Depends(admin_only), db: Session = Depends(get_db)):
        # 按登记时间倒序，最新设备在前
        devices = db.scalars(select(Device).order_by(Device.id.desc())).all()
        # 返回脱敏列表
        return [device_info(db, d) for d in devices]

    # 地块选项：管理员登记设备时选择绑定地块；管理员默认不浏览经营台账，故单独提供
    @app.get("/api/admin/plot-options")
    def plot_options(user=Depends(admin_only), db: Session = Depends(get_db)):
        # 查询全部地块，按标题排序
        lands = db.scalars(select(Record).where(Record.module == "lands").order_by(Record.title)).all()
        # 一次性取出地块创建人，避免逐条查询
        owners = {u.id: u for u in db.scalars(
            select(User).where(User.id.in_({land.creator_id for land in lands}))).all()} if lands else {}
        # 只返回登记设备需要的字段
        return [{"id": land.id, "title": land.title, "crop": land.data.get("crop"),
                 "owner": owners[land.creator_id].name if land.creator_id in owners else None,
                 "org": land.org} for land in lands]

    # 轮换令牌：设备丢失或配置泄露时重新签发
    @app.post("/api/admin/devices/{device_id}/rotate")
    def rotate_token(device_id: int, user=Depends(admin_only), db: Session = Depends(get_db)):
        # 加行锁防止并发轮换产生两个有效令牌
        device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
        if not device:
            raise HTTPException(404, "设备不存在")
        # 生成新令牌并覆盖哈希，旧令牌立即失效
        token = new_token()
        device.token_hash = token_hash(token)
        audit(db, user, "轮换设备令牌", {"device_id": device.id, "device_no": device.device_no})
        db.commit()
        # 同样只返回一次明文
        return {**device_info(db, device), "token": token,
                "token_note": "旧令牌已失效，请立即更新设备配置。"}

    # 启停设备：停用后接入接口返回 403，但历史数据保留
    @app.post("/api/admin/devices/{device_id}/toggle")
    def toggle_device(device_id: int, user=Depends(admin_only), db: Session = Depends(get_db)):
        # 加行锁后切换状态
        device = db.scalar(select(Device).where(Device.id == device_id).with_for_update())
        if not device:
            raise HTTPException(404, "设备不存在")
        # 在启用与停用之间切换
        device.enabled = not device.enabled
        audit(db, user, "切换设备状态", {"device_id": device.id, "enabled": device.enabled})
        db.commit()
        return device_info(db, device)

    # 手动触发离线扫描：便于演示和排查后台任务是否正常
    @app.post("/api/admin/devices/scan-offline")
    def scan_devices(user=Depends(admin_only)):
        # 执行与后台巡检相同的逻辑
        return {"created": scan_offline()}

    # 传感器数据接入：设备令牌认证，写入环境监测台账并联动阈值告警
    @app.post("/api/iot/ingest")
    async def ingest(body: IngestIn, x_device_token: str = Header(default="", alias="X-Device-Token"),
                     db: Session = Depends(get_db)):
        device = authenticated_device(db, x_device_token)
        # 最小上报间隔限流；Redis 故障时放行，优先保证数据不丢
        interval = max(settings.iot_min_interval_seconds, 1)
        try:
            # SET NX EX 原子占位，10 秒内同一设备只允许一次
            allowed = await ns["cache"].set(f"nx:iot:rate:{device.id}", "1", nx=True, ex=interval)
            if not allowed:
                raise HTTPException(429, f"上报过于频繁，最小间隔 {interval} 秒")
        except HTTPException:
            # 限流命中要返回给设备，便于固件退避
            raise
        except Exception:
            # Redis 不可用不阻断接入
            pass
        # 服务器时间用于校时范围校验
        now = int(time.time())
        # 设备未带时间戳时按服务器接收时间处理
        ts = body.ts if body.ts is not None else now
        # 超前 5 分钟通常是设备未校时，拒绝以免污染曲线
        if ts > now + 300:
            raise HTTPException(422, "设备时间超前服务器 5 分钟以上，请先校时")
        # 落后 30 天视为异常历史数据，避免误触发旧告警
        if ts < now - 30 * 86400:
            raise HTTPException(422, "设备时间落后服务器超过 30 天，请先校时")
        # 幂等：时间戳不递增说明是重发；只刷新在线时间，不重复入库
        if device.last_ts is not None and ts <= device.last_ts:
            device.last_seen = datetime.now()
            db.commit()
            return {"ok": True, "duplicate": True, "record_id": None,
                    "message": "重复或乱序时间戳，已忽略"}
        # 所属账号被停用后禁止继续写入
        owner = db.get(User, device.owner_id)
        if not owner or not owner.active:
            raise HTTPException(403, "设备所属账号已停用")
        # 绑定地块必须仍然存在
        plot = db.get(Record, device.plot_id)
        if not plot or plot.module != "lands":
            raise HTTPException(409, "绑定地块不存在，请重新登记设备")
        # 组装环境记录字段；来源固定为“传感器”，与人工/模拟数据严格区分
        payload = {"plot_id": plot.id, "plot": plot.title,
                   "temperature": body.temperature, "humidity": body.humidity, "soil": body.soil,
                   "source": "传感器", "device": device.device_no,
                   "note": f"设备 {device.device_no} 自动上报" + (f"；{body.note}" if body.note else "")}
        # 标题截断到模块上限，避免超长地块名导致写入失败
        title = f"{plot.title} · {device.device_no} 传感器采集"[:180]
        # 复用通用字段校验：地块归属、数值范围、来源选项都由统一规则保证
        data = validate_data("environment", RecordInput(title=title, data=payload), owner)
        # 写入通用业务记录表，数据归属设备所属经营主体
        record = Record(module="environment", title=title, data=data,
                        creator_id=owner.id, org=owner.org, district=owner.district, demo=False)
        db.add(record)
        db.flush()
        # 刷新设备最近上报时间与设备时间戳
        device.last_seen = datetime.now()
        device.last_ts = ts
        close_offline_alerts(db, device)
        # 审计记录实际写入人：设备所属账号
        audit(db, owner, "传感器数据接入", {"device_id": device.id, "device_no": device.device_no,
                                           "record_id": record.id, "ts": ts})
        db.commit()
        # Redis 最新值与事件流：复用主流程，看板与监控无需感知设备存在
        await record_event(record)
        # 阈值预警评估：与手工环境记录完全同一条引擎
        ns["feature_environment_event"](record, owner, db)
        # 返回记录编号，便于设备日志与后台对照
        return {"ok": True, "duplicate": False, "record_id": record.id,
                "received_at": record.created_at.isoformat(), "plot": plot.title}
