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
        h, d = accounts.get(args[0], (None, None))
        return {"h": h, "d": d} if h else {}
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
    assert hosxp_auth.check("u", pw, lambda sql, args: {"h": stored, "d": disabled}) is ok


def test_check_db_error_is_false():
    def boom(sql, args):
        raise ConnectionError("down")
    assert hosxp_auth.check("u", HPW, boom) is False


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


def test_account_not_in_app_is_refused(client, hosxp):
    hosxp[0]["stranger"] = (_md5(HPW), "N")
    assert do_login(client, user="stranger", pw=HPW).status_code == 200
    assert hosxp[1] == []                                          # ไม่มีในแอป ไม่ถาม HOSxP


def test_inactive_account_is_refused(client, hosxp):
    store.set_active("nurse1", False)
    assert do_login(client, pw=HPW).status_code == 200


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
