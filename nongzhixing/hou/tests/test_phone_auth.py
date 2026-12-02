"""用户手机号注册登录与管理员独立后台入口的验收测试。"""
from test_business import client  # noqa: F401  pytest 通过 fixture 注入隔离数据库


def test_phone_register_login_and_uniqueness(client):
    c = client
    body = {"phone": "13912345678", "password": "farm-pass-123", "name": "测试农户", "org": "测试农场"}
    registered = c.post("/api/auth/register", json=body)
    assert registered.status_code == 200
    created = registered.json()
    assert created["user"]["phone"] == body["phone"]
    assert created["user"]["role"] == "farmer"
    headers = {"Authorization": "Bearer " + created["token"]}
    assert c.get("/api/auth/me", headers=headers).json()["org"] == "测试农场"

    # 手机号可直接作为用户端登录账号
    logged_in = c.post("/api/auth/login", json={"username": body["phone"], "password": body["password"]})
    assert logged_in.status_code == 200
    assert logged_in.json()["user"]["phone"] == body["phone"]

    # 重复注册、非法手机号均被拒绝
    assert c.post("/api/auth/register", json=body).status_code == 409
    bad_phone = {**body, "phone": "123"}
    assert c.post("/api/auth/register", json=bad_phone).status_code == 422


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
