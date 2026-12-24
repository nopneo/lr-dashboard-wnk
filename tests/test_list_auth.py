import pytest

import app as lr_app
import loader
import queries
import store
from tests.test_app import fake_data


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(store, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(store, "DB_PATH", str(tmp_path / "lr.sqlite"))
    monkeypatch.setattr(store, "_ready", False)
    monkeypatch.setattr(lr_app.app, "secret_key", "test-secret-key")
    monkeypatch.setattr(loader, "load_data", lambda d1, d2, cfg: fake_data())
    monkeypatch.setattr(queries, "case_names", lambda ans: {"6900001": {"hn": "000777", "name": "นางทดสอบ ตัวอย่าง"}})
    monkeypatch.setattr(queries, "case_details", lambda ans: {"6900001": {"ga": 39, "tbl": 250}})
    store.add_user("nurse1", "correct-horse-1", "พยาบาล LR")
    return lr_app.app.test_client()


def csrf(client, path="/login"):
    client.get(path)
    with client.session_transaction() as s:
        s["csrf"] = "tok"
    return "tok"


def do_login(client, user="nurse1", pw="correct-horse-1", next_=None):
    tok = csrf(client)
    url = "/login" + (f"?next={next_}" if next_ else "")
    return client.post(url, data={"username": user, "password": pw, "csrf": tok})


def test_lists_and_login_disabled_without_secret_key(monkeypatch):
    monkeypatch.setattr(lr_app.app, "secret_key", None)
    c = lr_app.app.test_client()
    assert c.get("/list").status_code == 404
    assert c.get("/login").status_code == 404


def test_list_requires_login_and_redirects_with_next(client):
    r = client.get("/list/normal")
    assert r.status_code == 302 and "/login?next=" in r.headers["Location"]


def test_login_then_list_shows_identifiers_and_is_not_cached(client):
    assert do_login(client).status_code == 302
    r = client.get("/list/normal")
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and "6900001" in html and "000777" in html
    assert r.headers["Cache-Control"] == "no-store"


def test_wrong_password_shows_error_and_logs_failure(client):
    r = do_login(client, pw="wrong")
    assert r.status_code == 200 and "ไม่ถูกต้อง" in r.get_data(as_text=True)
    assert store.recent_failures("nurse1", None, 15)[0] == 1


def test_lockout_after_too_many_failures(client):
    for _ in range(lr_app.LOGIN_MAX_USER):
        do_login(client, pw="wrong")
    assert do_login(client).status_code == 429          # แม้ใส่รหัสถูก ก็ถูกกันชั่วคราว


def test_login_post_without_csrf_rejected(client):
    client.get("/login")
    r = client.post("/login", data={"username": "nurse1", "password": "correct-horse-1"})
    assert r.status_code == 400


@pytest.mark.parametrize("bad", ["//evil.example", "https://evil.example", "/\\evil.example"])
def test_open_redirect_blocked(client, bad):
    r = do_login(client, next_=bad)
    assert r.status_code == 302 and "evil" not in r.headers["Location"]


def test_view_is_written_to_audit_log(client):
    do_login(client)
    client.get("/list/pph")
    actions = [(a["action"], a["detail"]) for a in store.audit("nurse1")]
    assert any(a == "view_list" and "k=pph" in (d or "") for a, d in actions)


def test_unknown_list_key_404(client):
    do_login(client)
    assert client.get("/list/not-a-key").status_code == 404


def test_logout_requires_csrf_and_clears_session(client):
    do_login(client)
    assert client.post("/logout", data={}).status_code == 400
    client.get("/list")                      # หน้าที่แสดงปุ่มออกจากระบบ สร้าง CSRF token ให้
    with client.session_transaction() as s:
        tok = s["csrf"]
    assert client.post("/logout", data={"csrf": tok}).status_code == 302
    assert client.get("/list/normal").status_code == 302


def test_main_page_never_shows_identifiers_even_when_logged_in(client):
    do_login(client)
    html = client.get("/").get_data(as_text=True)
    assert "6900001" not in html and "000777" not in html


def test_session_cookie_has_own_name_and_is_httponly(client):
    r = do_login(client)
    cookies = " ".join(r.headers.getlist("Set-Cookie"))
    assert "lr_session=" in cookies and "HttpOnly" in cookies and "SameSite=Lax" in cookies


# ---------------------------------------------------------------- passkey (เข้ารายชื่อด้วยรหัสผ่านร่วมของหน่วย · ไม่ต้องมีบัญชี)

PASSKEY = "test-passkey-77"


def pk_login(client, key=PASSKEY, next_=None):
    tok = csrf(client)
    url = "/login" + (f"?next={next_}" if next_ else "")
    return client.post(url, data={"passkey": key, "csrf": tok})


def test_login_page_offers_passkey_only_when_configured(client, monkeypatch):
    assert 'name="passkey"' not in client.get("/login").get_data(as_text=True)
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    assert 'name="passkey"' in client.get("/login").get_data(as_text=True)


def test_passkey_login_opens_list_and_audit_names_passkey(client, monkeypatch):
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    r = pk_login(client)
    assert r.status_code == 302
    assert "6900001" in client.get("/list/normal").get_data(as_text=True)
    assert any(a["username"] == "passkey" and a["action"] == "view_list" for a in store.audit(limit=20))


def test_wrong_passkey_rejected_and_logged(client, monkeypatch):
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    r = pk_login(client, key="nope")
    assert r.status_code == 200 and "ไม่ถูกต้อง" in r.get_data(as_text=True)
    assert client.get("/list/normal").status_code == 302
    assert store.recent_failures("passkey", None, 15)[0] == 1


def test_passkey_ignored_when_not_configured(client, monkeypatch):
    monkeypatch.delenv("LR_PASSKEY", raising=False)
    assert pk_login(client, key="").status_code == 200
    assert pk_login(client, key=PASSKEY).status_code == 200
    assert client.get("/list/normal").status_code == 302


def test_changing_passkey_logs_everyone_out(client, monkeypatch):
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    pk_login(client)
    assert client.get("/list/normal").status_code == 200
    monkeypatch.setenv("LR_PASSKEY", "another-passkey-88")
    assert client.get("/list/normal").status_code == 302
    monkeypatch.delenv("LR_PASSKEY")
    assert client.get("/list/normal").status_code == 302


def test_passkey_lockout_after_too_many_failures(client, monkeypatch):
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    for _ in range(lr_app.LOGIN_MAX_USER):
        pk_login(client, key="wrong")
    assert pk_login(client).status_code == 429


def test_passkey_login_still_requires_csrf_and_blocks_open_redirect(client, monkeypatch):
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    client.get("/login")
    assert client.post("/login", data={"passkey": PASSKEY}).status_code == 400
    r = pk_login(client, next_="//evil.example")
    assert r.status_code == 302 and "evil" not in r.headers["Location"]


def test_username_password_login_still_works_with_passkey_on(client, monkeypatch):
    monkeypatch.setenv("LR_PASSKEY", PASSKEY)
    assert do_login(client).status_code == 302
    assert client.get("/list/normal").status_code == 200


# ---------------------------------------------------------------- ส่งออกรายชื่อ (CSV)

def test_list_page_has_csv_export_button(client):
    do_login(client)
    html = client.get("/list/normal").get_data(as_text=True)
    assert "format=csv" in html and "ส่งออก" in html


def test_csv_export_requires_login(client):
    r = client.get("/list/normal?format=csv")
    assert r.status_code == 302 and "/login?next=" in r.headers["Location"]


def test_csv_export_content_headers_and_audit(client):
    do_login(client)
    r = client.get("/list/normal?format=csv")
    assert r.status_code == 200
    assert r.mimetype == "text/csv" and "attachment" in r.headers["Content-Disposition"]
    assert ".csv" in r.headers["Content-Disposition"] and r.headers["Cache-Control"] == "no-store"
    raw = r.get_data()
    assert raw.startswith(b"\xef\xbb\xbf")                      # BOM ให้ Excel อ่านภาษาไทยถูก
    lines = raw.decode("utf-8-sig").splitlines()
    assert lines[0].split(",")[:3] == ["วันที่คลอด", "HN", "AN"]
    assert any("6900001" in ln and "000777" in ln and "นางทดสอบ ตัวอย่าง" in ln for ln in lines[1:])
    assert "GA (สัปดาห์)" in lines[0] and any(",39,250," in ln for ln in lines[1:])
    assert ("export_list", "k=normal") == next((a["action"], a["detail"].split(" ")[0]) for a in store.audit("nurse1")
                                                if a["action"] == "export_list")


def test_csv_export_neutralises_spreadsheet_formulas(client, monkeypatch):
    monkeypatch.setattr(queries, "case_names", lambda ans: {"6900001": {"hn": "000777", "name": "=HYPERLINK(\"http://x\")"}})
    do_login(client)
    body = client.get("/list/normal?format=csv").get_data(as_text=True)
    assert ",'=HYPERLINK" in body or ",\"'=HYPERLINK" in body
    assert ",=HYPERLINK" not in body


def test_csv_export_unknown_key_is_404(client):
    do_login(client)
    assert client.get("/list/nope?format=csv").status_code == 404


def test_list_page_shows_ga_tbl_apgar_and_weight_columns(client):
    do_login(client)
    html = client.get("/list/normal").get_data(as_text=True)
    for h in ("GA (สัปดาห์)", "TBL (ml)", "Apgar 1 นาที", "Apgar 5 นาที", "น้ำหนักทารก (g)"):
        assert h in html
    assert "<td>39</td>" in html and "<td>250</td>" in html and "<td>3000</td>" in html


def test_list_page_survives_case_details_failure(client, monkeypatch):
    def boom(ans):
        raise RuntimeError("db down")
    monkeypatch.setattr(queries, "case_details", boom)
    do_login(client)
    r = client.get("/list/normal")
    assert r.status_code == 200 and "000777" in r.get_data(as_text=True)


def test_csv_export_includes_new_columns(client):
    do_login(client)
    lines = client.get("/list/normal?format=csv").get_data().decode("utf-8-sig").splitlines()
    assert lines[0].split(",") == ["วันที่คลอด", "HN", "AN", "ชื่อ-สกุล", "GA (สัปดาห์)", "TBL (ml)", "Apgar 1 นาที",
                                   "Apgar 5 นาที", "น้ำหนักทารก (g)", "Dx ที่เกี่ยวข้อง"]
    row = next(ln for ln in lines[1:] if "6900001" in ln).split(",")
    assert row[4:9] == ["39", "250", "9", "10", "3000"]


def test_list_table_has_alignment_class_and_css_overrides_right_aligned_headers(client):
    do_login(client)
    assert 'class="yt lt"' in client.get("/list/normal").get_data(as_text=True)
    css = open("static/style.css", encoding="utf-8").read()
    assert ".yt.lt thead th, .yt.lt td { text-align: left; }" in css
