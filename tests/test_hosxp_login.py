"""ใน รพ. ใช้รหัส HOSxP ของชื่อเดียวกันเข้าหน้ารายชื่อได้ (เฉพาะบัญชีที่มีในแอป) · เปลี่ยนรหัสใน HOSxP มีผลทันที"""
import hashlib

import pytest

import app as lr_app
import db
import hosxp_auth
import store
from tests.test_list_auth import client, csrf, do_login  # noqa: F401  (fixture)

HPW = "hos1234"


def _md5(s):
    return hashlib.md5(s.encode("tis-620")).hexdigest()


@pytest.fixture
def hosxp(monkeypatch):
    """แทน opduser ด้วย dict {loginname: (passweb, account_disable)}"""
    accounts = {"nurse1": (_md5(HPW), "N")}
    calls = []

    def fetch_one(sql, args=None):
        calls.append(args)
        assert "opduser" in sql and args and len(args) == 1
        k = next((k for k in accounts if k.lower() == args[0].lower()), None)   # MariaDB เทียบไม่สนตัวพิมพ์
        h, d = accounts.get(k, (None, None))
        return {"u": k, "h": h, "d": d} if h else {}
    monkeypatch.setattr(db, "fetch_one", fetch_one)
    return accounts, calls


@pytest.mark.parametrize("stored, disabled, pw, ok", [
    (_md5(HPW), "N", HPW, True),
    (_md5(HPW).upper(), "", HPW, True),
    (_md5(HPW), "N", "wrong", False),
    (_md5(HPW), "Y", HPW, False),
    ("", "N", "", False),
    (_md5("ทดสอบ12"), None, "ทดสอบ12", True),
])
def test_check(stored, disabled, pw, ok):
    assert bool(hosxp_auth.check("u", pw, lambda sql, args: {"u": "u", "h": stored, "d": disabled})) is ok


def test_check_db_error_is_false():
    def boom(sql, args):
        raise ConnectionError("down")
    assert hosxp_auth.check("u", HPW, boom) is None


def test_lan_login_with_hosxp_password(client, hosxp):
    r = do_login(client, pw=HPW)
    assert r.status_code == 302 and r.headers["Location"].endswith("/list")
    assert any(a["action"] == "login" and a["detail"] == "hosxp" for a in store.audit("nurse1"))


def test_app_password_still_works_without_asking_hosxp(client, hosxp):
    assert do_login(client).status_code == 302
    assert hosxp[1] == []


def test_hosxp_password_change_takes_effect(client, hosxp):
    hosxp[0]["nurse1"] = (_md5("new-pass-9"), "N")
    assert do_login(client, pw=HPW).status_code == 200            # รหัส HOSxP เดิมใช้ไม่ได้แล้ว
    assert do_login(client, pw="new-pass-9").status_code == 302


def test_name_not_in_hosxp_is_refused(client, hosxp):
    assert do_login(client, user="stranger", pw=HPW).status_code == 200
    assert store.find_user("stranger") is None


def test_inactive_account_is_refused(client, hosxp):
    store.set_active("nurse1", False)
    assert do_login(client, pw=HPW).status_code == 200
    assert hosxp[1] == []                                          # admin ปิดไว้ ไม่ถาม HOSxP


def test_not_from_lan_never_asks_hosxp(client, hosxp, monkeypatch):
    monkeypatch.setattr(lr_app, "_from_lan", lambda: False)
    monkeypatch.setenv("LR_LIST_LAN_ONLY", "0")
    assert do_login(client, pw=HPW).status_code == 200
    assert hosxp[1] == []


def test_can_be_turned_off(client, hosxp, monkeypatch):
    monkeypatch.setattr(lr_app, "HOSXP_LOGIN", False)
    assert do_login(client, pw=HPW).status_code == 200


def test_login_page_hint(client, hosxp):
    assert "รหัสเดียวกับโปรแกรม HOSxP" in client.get("/login").get_data(as_text=True)


def test_hosxp_user_without_account_gets_regular_account(client, hosxp):
    hosxp[0]["midwife7"] = (_md5(HPW), "N")
    assert do_login(client, user="midwife7", pw=HPW).status_code == 302
    u = store.find_user("midwife7")
    assert u and u["active"] == 1 and u["is_admin"] == 0
    assert any(a["action"] == "login" and a["detail"] == "hosxp_new" for a in store.audit("midwife7"))
    assert store.check_login("midwife7", HPW) is None            # ไม่ได้เก็บรหัส HOSxP ไว้ในแอป


def test_wrong_hosxp_password_creates_nothing(client, hosxp):
    hosxp[0]["midwife7"] = (_md5(HPW), "N")
    assert do_login(client, user="midwife7", pw="nope").status_code == 200
    assert store.find_user("midwife7") is None


def test_case_must_match_hosxp_loginname(client, hosxp):
    hosxp[0]["ADMIN"] = (_md5(HPW), "N")                         # ฐาน HOSxP เทียบไม่สนตัวพิมพ์
    store.add_user("admin", "admin-pass-123", "ผู้ดูแล", is_admin=True)
    assert do_login(client, user="admin", pw=HPW).status_code == 200
    assert do_login(client, user="Admin", pw=HPW).status_code == 200
    assert store.find_user("Admin") is None


def test_disabled_hosxp_account_creates_nothing(client, hosxp):
    hosxp[0]["old1"] = (_md5(HPW), "Y")
    assert do_login(client, user="old1", pw=HPW).status_code == 200
    assert store.find_user("old1") is None


def test_login_events_reach_login_notify(client, hosxp, monkeypatch, tmp_path):
    import login_notify
    sent = []
    monkeypatch.setitem(login_notify._cfg, "path", str(tmp_path / "ln.sqlite"))
    monkeypatch.setattr(login_notify, "_send_async", lambda text, s: sent.append(text))
    monkeypatch.setattr(login_notify, "_start_ticker", lambda: None)
    login_notify._set({"enabled": "1", "client_key": "ck", "secret_key": "sk", "fail_n": "3"})
    for _ in range(3):
        do_login(client, pw="wrong-pass")
    hosxp[0]["midwife7"] = (_md5(HPW), "N")
    do_login(client, user="midwife7", pw=HPW)
    assert "ใส่รหัสผิด 3 ครั้ง" in sent[0] and "nurse1" in sent[0]
    assert "เข้าครั้งแรก" in sent[1] and "midwife7" in sent[1]


def test_any_letter_case_uses_hosxp_name(client, hosxp):
    hosxp[0]["midwife7"] = (_md5(HPW), "N")
    assert do_login(client, user="Midwife7", pw=HPW).status_code == 302                  # ครั้งแรก: สร้างตามชื่อใน HOSxP
    assert store.find_user("Midwife7") is None and store.find_user("midwife7")["is_admin"] == 0
    client.post("/logout")
    n = len(store.list_users())
    with client.session_transaction() as s:
        s.clear()
    assert do_login(client, user="MIDWIFE7", pw=HPW).status_code == 302                  # ครั้งต่อไป: บัญชีเดิม
    assert len(store.list_users()) == n


def test_any_letter_case_keeps_deactivated_account_out(client, hosxp):
    hosxp[0]["midwife7"] = (_md5(HPW), "N")
    store.create_hosxp_user("midwife7")
    store.set_active("midwife7", False)
    assert do_login(client, user="Midwife7", pw=HPW).status_code == 200


def test_letter_case_does_not_split_failure_count(client):
    for u in ("nurse1", "Nurse1", "NURSE1"):
        store.log(u, "login_fail", ip="192.168.1.9")
    assert store.recent_failures("nURSE1", "", 15)[0] == 3
