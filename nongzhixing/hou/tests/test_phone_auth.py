"""用户手机号注册、短信验证码、密码重置与管理员独立后台入口的验收测试。"""
from test_business import client  # noqa: F401  pytest 通过 fixture 注入隔离数据库
from app import main


def mock_sms(monkeypatch):
    """替换真实短信发送，记录后端生成的验证码，避免测试产生短信费用。"""
    sent = []

    async def fake_send(phone, code):
        sent.append((phone, code))

    monkeypatch.setattr(main, "send_sms_code", fake_send)
    return sent


def send_code(c, phone, scene, sent):
    response = c.post("/api/auth/sms/send", json={"phone": phone, "scene": scene})
    assert response.status_code == 200, response.text
    matches = [code for target, code in sent if target == phone]
    assert matches
    return matches[-1]


def register_user(c, phone, sent, password="farm-pass-123"):
    code = send_code(c, phone, "register", sent)
    body = {"phone": phone, "sms_code": code, "password": password, "name": "测试农户", "org": "测试农场"}
    return c.post("/api/auth/register", json=body)


def test_phone_register_requires_sms_code(client, monkeypatch):
    c = client
    sent = mock_sms(monkeypatch)
    phone = "13912345678"
    code = send_code(c, phone, "register", sent)
    body = {"phone": phone, "sms_code": code, "password": "farm-pass-123", "name": "测试农户", "org": "测试农场"}

    # 验证码错误时不创建账号，正确验证码只可消费一次
    wrong = "000000" if code != "000000" else "111111"
    assert c.post("/api/auth/register", json={**body, "sms_code": wrong}).status_code == 400
    registered = c.post("/api/auth/register", json=body)
    assert registered.status_code == 200
    created = registered.json()
    assert created["user"]["phone"] == phone
    assert created["user"]["role"] == "farmer"
    headers = {"Authorization": "Bearer " + created["token"]}
    assert c.get("/api/auth/me", headers=headers).json()["org"] == "测试农场"

    # 手机号可直接作为用户端登录账号
    logged_in = c.post("/api/auth/login", json={"username": phone, "password": "farm-pass-123"})
    assert logged_in.status_code == 200
    assert logged_in.json()["user"]["phone"] == phone

    # 重复注册、非法手机号均被拒绝
    assert c.post("/api/auth/register", json=body).status_code == 409
    assert c.post("/api/auth/register", json={**body, "phone": "123"}).status_code == 422


def test_sms_resend_cooldown(client, monkeypatch):
    c = client
    sent = mock_sms(monkeypatch)
    phone = "13987654321"
    assert c.post("/api/auth/sms/send", json={"phone": phone, "scene": "register"}).status_code == 200
    assert c.post("/api/auth/sms/send", json={"phone": phone, "scene": "register"}).status_code == 429
    assert len(sent) == 1


def test_sms_reset_password_revokes_old_sessions(client, monkeypatch):
    c = client
    sent = mock_sms(monkeypatch)
    phone = "13755556666"
    registered = register_user(c, phone, sent)
    assert registered.status_code == 200
    old_token = registered.json()["token"]
    old_headers = {"Authorization": "Bearer " + old_token}

    code = send_code(c, phone, "reset", sent)
    reset = c.post("/api/auth/reset-password", json={"phone": phone, "sms_code": code, "new_password": "new-farm-pass-456"})
    assert reset.status_code == 200
    assert c.get("/api/auth/me", headers=old_headers).status_code == 401
    assert c.post("/api/auth/login", json={"username": phone, "password": "farm-pass-123"}).status_code == 401
    assert c.post("/api/auth/login", json={"username": phone, "password": "new-farm-pass-456"}).status_code == 200
    # 验证码使用后立即失效
    assert c.post("/api/auth/reset-password", json={"phone": phone, "sms_code": code, "new_password": "another-pass-789"}).status_code == 400


def test_admin_portal_has_separate_login(client):
    c = client
    admin = c.post("/api/admin/auth/login", json={"username": "admin", "password": "demo123"})
    assert admin.status_code == 200
    assert admin.json()["user"]["role"] == "admin"
    admin_headers = {"Authorization": "Bearer " + admin.json()["token"]}
    assert c.get("/api/admin/auth/me", headers=admin_headers).status_code == 200

    # 普通农业账号不能进入管理后台
    farmer_login = c.post("/api/auth/login", json={"username": "13800000001", "password": "demo123"})
    assert farmer_login.status_code == 200
    farmer_headers = {"Authorization": "Bearer " + farmer_login.json()["token"]}
    assert c.get("/api/admin/auth/me", headers=farmer_headers).status_code == 403
    assert c.post("/api/admin/auth/login", json={"username": "farmer", "password": "demo123"}).status_code == 401
