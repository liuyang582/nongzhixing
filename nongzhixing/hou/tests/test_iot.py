"""验证硬件接入：设备登记权限、令牌认证、幂等去重、越界拒绝与阈值/离线告警。"""
# 导入时间：构造设备时间戳
import time
# 导入日期工具：模拟设备长时间未上报
from datetime import datetime, timedelta
# 复用既有测试客户端、登录助手与演示数据
from test_business import client, login
# 导入会话与设备模型：直接改写 last_seen 模拟离线
from app.core import SessionLocal, Device


# 创建地块与生长记录：阈值引擎需要“地块 × 作物 × 阶段”才能评估
def prepare(c, h):
    # 新建地块
    land = c.post('/api/records/lands', headers=h,
                  json={'title': '温室 B02', 'data': {'crop': '番茄'}}).json()
    # 新建生长批次，阶段与环境规则一致
    growth = c.post('/api/records/growth', headers=h,
                    json={'title': '温室 B02 批次',
                          'data': {'plot_id': land['id'], 'plot': '温室 B02', 'crop': '番茄',
                                   'sow_date': '2026-08-01', 'stage': '开花结果期'}})
    # 生长记录创建失败时直接暴露
    assert growth.status_code == 200, growth.text
    # 返回地块
    return land


# 登记设备：管理员令牌 + 绑定地块，返回设备信息与一次性令牌
def provision(c, plot_id, device_no='SENSOR-001'):
    # 管理员登录
    admin = login(c, 'admin')
    # 登记设备，采集周期 1 秒便于测试离线窗口
    r = c.post('/api/admin/devices', headers=admin,
               json={'device_no': device_no, 'kind': '温湿度传感器',
                     'plot_id': plot_id, 'frequency': 1})
    # 必须成功
    assert r.status_code == 200, r.text
    # 返回登记结果（含 token）
    return r.json()


# 设备上报：只带 X-Device-Token，不携带用户 JWT
def ingest(c, token, temperature=25.0, humidity=60.0, soil=45.0, ts=None):
    # 组装上报体
    body = {'temperature': temperature, 'humidity': humidity, 'soil': soil}
    # 指定时间戳时加入
    if ts is not None:
        body['ts'] = ts
    # 返回原始响应
    return c.post('/api/iot/ingest', headers={'X-Device-Token': token}, json=body)


def test_device_provision_permission_and_secret(client):
    """只有管理员能登记设备，令牌只在登记时返回一次。"""
    c = client; h = login(c); land = prepare(c, h)
    # 经营主体无权登记
    assert c.post('/api/admin/devices', headers=h,
                  json={'device_no': 'S1', 'plot_id': land['id']}).status_code == 403
    # 管理员登记成功
    info = provision(c, land['id'])
    assert info['token'].startswith('nxd_') and info['online'] is False
    assert info['plot'] == '温室 B02'
    # 列表不返回令牌明文或哈希
    admin = login(c, 'admin')
    items = c.get('/api/admin/devices', headers=admin).json()
    assert len(items) == 1 and 'token' not in items[0] and 'token_hash' not in items[0]
    # 重复编号拒绝
    r = c.post('/api/admin/devices', headers=admin,
               json={'device_no': 'SENSOR-001', 'plot_id': land['id']})
    assert r.status_code == 409


def test_ingest_auth_validation_and_idempotency(client):
    """令牌缺失/错误被拒绝；越界值被拒绝；重复时间戳只刷新在线状态。"""
    c = client; h = login(c); land = prepare(c, h); device = provision(c, land['id'])
    token = device['token']
    # 缺少令牌与错误令牌
    assert c.post('/api/iot/ingest', json={'temperature': 25, 'humidity': 60, 'soil': 45}).status_code == 401
    assert ingest(c, 'nxd_wrong', 25, 60, 45).status_code == 401
    # 湿度超出 0–100
    assert ingest(c, token, 25, 150, 45).status_code == 422
    # 首次上报成功，写入传感器来源的环境记录
    ts = int(time.time())
    ok = ingest(c, token, 26.5, 66.0, 44.0, ts)
    assert ok.status_code == 200 and ok.json()['duplicate'] is False
    # 同一时间戳重发：返回 duplicate 且不再入库
    again = ingest(c, token, 26.5, 66.0, 44.0, ts)
    assert again.status_code == 200 and again.json()['duplicate'] is True
    # 环境台账可查到该条真实传感器数据
    rows = c.get('/api/records/environment?size=200', headers=h).json()['items']
    sensor_rows = [r for r in rows if r['data'].get('source') == '传感器']
    assert len(sensor_rows) == 1
    row = sensor_rows[0]
    assert row['data']['device'] == 'SENSOR-001' and row['demo'] is False
    assert row['data']['temperature'] == 26.5
    # 停用设备后拒绝上报
    admin = login(c, 'admin')
    assert c.post(f"/api/admin/devices/{device['id']}/toggle", headers=admin).status_code == 200
    assert ingest(c, token, 27, 60, 45, ts + 1).status_code == 403


def test_sensor_triggers_threshold_alert_and_offline_cycle(client):
    """越界传感器数据触发环境告警；设备超时生成离线告警；恢复上报自动关闭。"""
    c = client; h = login(c); land = prepare(c, h); device = provision(c, land['id'])
    # 配置温度 10–20℃ 的窄区间规则
    rule = c.post('/api/environment-rules', headers=h,
                  json={'plot_id': land['id'], 'crop': '番茄', 'stage': '开花结果期',
                        'temperature_min': 10, 'temperature_max': 20,
                        'humidity_min': 10, 'humidity_max': 90,
                        'soil_min': 30, 'soil_max': 90, 'basis': '测试阈值依据'})
    assert rule.status_code == 200, rule.text
    # 上报 30℃，应生成环境异常告警
    ts = int(time.time())
    assert ingest(c, device['token'], 30.0, 60, 55, ts).status_code == 200
    alerts = c.get('/api/records/alerts?size=200', headers=h).json()['items']
    abnormal = [a for a in alerts if a['data'].get('type') == '环境异常']
    assert len(abnormal) == 1 and abnormal[0]['data']['metric'] == 'temperature'
    # 把设备最近上报改成 1 小时前，模拟离线
    with SessionLocal() as db:
        row = db.get(Device, device['id'])
        row.last_seen = datetime.now() - timedelta(hours=1)
        db.commit()
    admin = login(c, 'admin')
    # 手动触发离线扫描
    assert c.post('/api/admin/devices/scan-offline', headers=admin).json()['created'] == 1
    offline = [a for a in c.get('/api/records/alerts?size=200', headers=h).json()['items']
               if a['data'].get('type') == '设备离线']
    assert len(offline) == 1 and offline[0]['status'] != '已关闭'
    # 设备恢复上报后，离线告警自动关闭
    assert ingest(c, device['token'], 25.0, 60, 55, ts + 10).status_code == 200
    offline = [a for a in c.get('/api/records/alerts?size=200', headers=h).json()['items']
               if a['data'].get('type') == '设备离线']
    assert len(offline) == 1 and offline[0]['status'] == '已关闭'
    # 重复扫描不会重复生成未关闭的离线告警（恢复后已关闭，可再生成一条新的）
    assert c.post('/api/admin/devices/scan-offline', headers=admin).json()['created'] == 0
