"""หน้าสาธารณะ (คนนอก รพ. ไม่ได้ login) ต้องไม่ให้ย้อนหาภาวะ/ผลตรวจของการคลอดรายคนจากตัวเลขรวม"""
from datetime import date

import pytest

import app as lr_app
import loader
import metrics
import privacy
from tests.test_app import client, fake_data  # noqa: F401  (fixture)

PUBLIC = {"REMOTE_ADDR": "8.8.8.8"}
LAN = {"REMOTE_ADDR": "192.168.1.5"}


@pytest.fixture
def ranges(monkeypatch):
    calls = []

    def fake(d1, d2, cfg):
        calls.append((d1, d2))
        return fake_data()
    monkeypatch.setattr(loader, "load_data", fake)
    return calls


def test_lan_keeps_exact_custom_range(client, ranges):
    client.get("/?d1=2026-01-05&d2=2026-02-01", environ_base=LAN)
    assert ranges[-1] == (date(2026, 1, 5), date(2026, 2, 1))


def test_public_custom_range_snapped_to_months(client, ranges):
    # ช่วง 28 วันกับ 29 วันที่เริ่มวันเดียวกัน → หลังปัดได้ช่วงเดียวกัน ลบหาตัวเลขรายวันไม่ได้
    client.get("/?d1=2026-01-05&d2=2026-02-01", environ_base=PUBLIC)
    client.get("/?d1=2026-01-05&d2=2026-02-02", environ_base=PUBLIC)
    assert ranges[-2] == ranges[-1] == (date(2026, 1, 1), date(2026, 2, 28))


def test_public_fiscal_year_unchanged(client, ranges):
    from config import fy_range
    client.get("/?fy=2569", environ_base=PUBLIC)
    assert ranges[0] == fy_range(2569)


def test_public_quality_small_cells_hidden(client, ranges):
    lan = client.get("/?fy=2569", environ_base=LAN).get_data(as_text=True)
    pub = client.get("/?fy=2569", environ_base=PUBLIC).get_data(as_text=True)
    assert "ข้อมูลสาธารณะ" in pub and "ข้อมูลสาธารณะ" not in lan
    assert "&lt;5<small>ราย</small>" in pub
    assert "&lt;5<small>ราย</small>" not in lan


def test_public_ctx_does_not_mutate_original():
    ctx = {"quality": [{"key": "pph", "n": 1, "den": 2}], "kpi": {"hiv": {"key": "hiv", "value": 1}}}
    out = privacy.public_ctx(ctx)
    assert out["quality"][0]["n"] == "<5" and out["kpi"]["hiv"]["value"] == "<5"
    assert ctx["quality"][0]["n"] == 1 and ctx["kpi"]["hiv"]["value"] == 1


def test_public_yearly_sensitive_rows(client, monkeypatch):
    table = {"years": [2568, 2569], "errors": [[], []],
             "rows": [{"key": "hiv", "label": "มารดา HIV", "values": [1, 0]},
                      {"key": "mothers", "label": "จำนวนมารดาที่คลอด", "values": [3, 4]},
                      {"key": "still", "label": "เด็กเกิดไร้ชีพ", "values": [None, 7]}]}
    monkeypatch.setattr(metrics, "yearly_table", lambda *a, **k: table)
    pub = client.get("/yearly", environ_base=PUBLIC).get_data(as_text=True)
    lan = client.get("/yearly", environ_base=LAN).get_data(as_text=True)
    assert "ข้อมูลสาธารณะ" in pub and "&lt;5" in pub and "ข้อมูลสาธารณะ" not in lan
    t = privacy.public_yearly(table)
    assert t["rows"][0]["values"] == ["<5", 0]          # HIV 1 → <5 · 0 คงไว้
    assert t["rows"][1]["values"] == [3, 4]             # จำนวนคลอดไม่อ่อนไหว
    assert t["rows"][2]["values"] == [None, 7]
    assert table["rows"][0]["values"] == [1, 0]          # ไม่แก้ต้นฉบับ


def test_public_flag_from_loopback(client, ranges):
    client.get("/?d1=2026-01-05&d2=2026-02-01&public=1", environ_base={"REMOTE_ADDR": "127.0.0.1"})
    assert ranges[-1] == (date(2026, 1, 1), date(2026, 2, 28))


def test_export_public_flag_and_separate_cache(client, ranges, monkeypatch):
    seen = []

    def fake_render(fmt, url, out):
        seen.append(url)
        open(out, "wb").write(b"x")
    monkeypatch.setattr(lr_app.render, "render_to", fake_render)
    monkeypatch.setattr(lr_app, "EXPORT_ENABLED", True)
    lr_app._export_cache._data.clear()
    assert client.get("/export.png?fy=2569", environ_base=LAN).status_code == 200
    assert client.get("/export.png?fy=2569", environ_base=PUBLIC).status_code == 200
    assert len(seen) == 2 and "public=1" not in seen[0] and "public=1" in seen[1]


def test_month_window():
    assert privacy.month_window(date(2026, 1, 5), date(2026, 2, 1), today=date(2026, 6, 1)) == \
        (date(2026, 1, 1), date(2026, 2, 28))
    assert privacy.month_window(date(2026, 6, 3), date(2026, 6, 9), today=date(2026, 6, 10)) == \
        (date(2026, 6, 1), date(2026, 6, 10))


def test_disabled_with_zero(client, ranges, monkeypatch):
    monkeypatch.setattr(privacy, "MIN_CELL", 0)
    client.get("/?d1=2026-01-05&d2=2026-02-01", environ_base=PUBLIC)
    assert ranges[-1] == (date(2026, 1, 5), date(2026, 2, 1))


def test_public_hides_every_route_back_to_a_small_count():
    ctx = {"quality": [{"key": "pph", "n": 2, "den": 40, "pct": 5.0, "alt": {"key": "pph_tbl", "label": "x", "n": 3}},
                       {"key": "htn", "n": 8, "den": 40, "pct": 20.0, "alt": None}],
           "kpi": {k: {"key": k, "value": v} for k, v in (("babies", 41), ("live", 40), ("still", 1), ("apgar1_low", 2), ("bba", 1))},
           "months": [{"ym": "2026-01", "normal": 7, "complicated": 2, "uncoded": 0, "referred": 1}]}
    out = privacy.public_ctx(ctx)
    pph, htn = out["quality"]
    assert pph["pct"] is None and pph["alt"]["n"] == "<5"              # ร้อยละ × ตัวหาร ต้องย้อนไม่ได้
    assert (htn["n"], htn["pct"]) == (8, 20.0)
    assert out["kpi"]["live"]["value"] == "≥37" and out["kpi"]["still"]["value"] == "<5"
    assert out["kpi"]["apgar1_low"]["value"] == out["kpi"]["bba"]["value"] == "<5"
    assert ctx["quality"][0]["pct"] == 5.0 and ctx["quality"][0]["alt"]["n"] == 3 and ctx["kpi"]["live"]["value"] == 40


def test_public_yearly_live_births_do_not_reveal_stillbirths():
    t = privacy.public_yearly({"rows": [{"key": "babies", "values": [92, 50, None]}, {"key": "live", "values": [91, 50, None]},
                                        {"key": "still", "values": [1, 0, None]}]})
    assert [r["values"] for r in t["rows"]] == [[92, 50, None], ["≥88", 50, None], ["<5", 0, None]]


def test_every_local_module_is_uploaded_on_deploy():
    import os
    import re
    import build_dist
    import deploy_ssh
    here = os.path.dirname(os.path.abspath(lr_app.__file__))
    mods = {f for f in os.listdir(here) if f.endswith(".py")}
    src = open(os.path.join(here, "app.py"), encoding="utf-8").read()
    used = {f"{m}.py" for m in re.findall(r"^import (\w+)$", src, re.M)} & mods
    assert used and used <= set(deploy_ssh.UPLOAD_FILES) and used <= set(build_dist.FILES)


def _split_ctx(normal, abnormal, uncoded, refers, fy=2569, still=0):
    mothers = normal + abnormal + uncoded
    card = lambda k, v: {"key": k, "label": k, "value": v, "delta": 1.0, "diff": 1}
    return {"fy": fy, "uncoded": uncoded, "kpi": {"still": {"key": "still", "value": still}},
            "cards": [card("mothers", mothers), card("normal", normal), card("abnormal", abnormal), card("referred", refers)],
            "months": [{"ym": "2026-01", "normal": normal, "complicated": abnormal, "uncoded": uncoded, "referred": refers}],
            "quality": [{"key": "refer", "n": refers, "den": mothers + refers, "pct": 9.9, "alt": None},
                        {"key": "lbw", "n": 6, "den": mothers - still, "pct": 9.9, "alt": None}]}


@pytest.mark.parametrize("parts", [(75, 3, 0), (70, 8, 2), (3, 20, 0)])
def test_public_small_part_leaves_only_total(parts):
    ctx = _split_ctx(*parts, refers=19)
    out = privacy.public_ctx(ctx)
    v = {c["key"]: c["value"] for c in out["cards"]}
    assert v == {"mothers": sum(parts), "normal": "ไม่แสดง", "abnormal": "ไม่แสดง", "referred": 19}
    assert all(c["diff"] is None and c["delta"] is None for c in out["cards"][1:]) and out["uncoded"] == 0
    for svg in (str(out["bar_svg"]), str(out["donut_svg"])):
        assert lr_app.charts.C_COMPLICATED not in svg and lr_app.charts.C_NORMAL not in svg and lr_app.charts.C_UNCODED not in svg
    assert ctx["cards"][2]["value"] == parts[1]


def test_public_split_kept_when_every_part_is_zero_or_large():
    out = privacy.public_ctx(_split_ctx(64, 8, 0, 18))
    assert [c["value"] for c in out["cards"]] == [72, 64, 8, 18] and out["bar_split"] and not out["split_hidden"]


def test_public_small_referral_cannot_be_subtracted():
    out = privacy.public_ctx(_split_ctx(64, 8, 0, 3))
    q = out["quality"][0]
    assert out["cards"][3]["value"] == "<5" and (q["n"], q["den"], q["pct"]) == ("<5", None, None)
    assert "ส่งต่อ" not in str(out["donut_svg"]) + str(out["bar_svg"]) and ">72<" in str(out["donut_svg"])


def test_public_one_small_month_hides_split_for_whole_chart():
    ctx = _split_ctx(64, 8, 0, 18)
    ctx["months"] = [{"ym": "2026-01", "normal": 32, "complicated": 7, "uncoded": 0, "referred": 9},
                     {"ym": "2026-02", "normal": 32, "complicated": 1, "uncoded": 0, "referred": 9}]
    out = privacy.public_ctx(ctx)
    assert out["cards"][2]["value"] == 8 and not out["bar_split"] and lr_app.charts.C_COMPLICATED not in str(out["bar_svg"])


def test_public_custom_range_never_splits():
    out = privacy.public_ctx(_split_ctx(64, 8, 0, 18, fy=None))
    assert [c["value"] for c in out["cards"]] == [72, "ไม่แสดง", "ไม่แสดง", "ไม่แสดง"] and out["quality"][0]["den"] is None


def test_public_lbw_denominator_does_not_reveal_stillbirths():
    assert privacy.public_ctx(_split_ctx(64, 8, 0, 18, still=1))["quality"][1]["den"] is None


def test_public_yearly_split():
    rows = {"mothers": [78, 72, 92, None], "normal": [75, 64, 88, None], "abnormal": [3, 8, 0, None], "cs": [2, 6, 0, None]}
    t = privacy.public_yearly({"rows": [{"key": k, "values": v} for k, v in rows.items()]})
    got = {r["key"]: r["values"] for r in t["rows"]}
    assert got["normal"] == ["ไม่แสดง", 64, "ไม่แสดง", None] and got["abnormal"] == ["ไม่แสดง", 8, "ไม่แสดง", None]
    assert got["cs"] == ["<5", 6, 0, None] and got["mothers"] == rows["mothers"]


@pytest.mark.parametrize("url", ["/?fy=2569", "/?d1=2026-01-01&d2=2026-02-28", "/yearly"])
def test_public_pages_render(client, ranges, url):
    html = client.get(url, environ_base=PUBLIC).get_data(as_text=True)
    assert "ไม่แสดง" in html and "None" not in html


@pytest.mark.parametrize("unit_exists", [True, False])
def test_deploy_keeps_existing_unit_and_never_installs_as_root(monkeypatch, unit_exists):
    import io
    import deploy_ssh
    cmds, written = [], {}

    class File(io.StringIO):
        def __init__(self, path):
            super().__init__()
            self.path = path

        def close(self):
            written[self.path] = self.getvalue()
            super().close()

    class Client:
        def __getattr__(self, _):
            return lambda *a, **k: None

        def open_sftp(self):
            class S(Client):
                def open(self, path, mode):
                    return File(path)
            return S()

    def fake_run(cli, cmd, check=True, label=None):
        cmds.append(cmd)
        if cmd.startswith("test -f /etc/systemd"):
            return (0 if unit_exists else 1), "", ""
        return 0, "1" if "grep -c" in cmd else "", ""

    monkeypatch.setattr(deploy_ssh.paramiko, "SSHClient", Client)
    monkeypatch.setattr(deploy_ssh, "run", fake_run)
    monkeypatch.setattr(deploy_ssh, "upload_tree", lambda *a: None)
    deploy_ssh.main()
    unit = "/etc/systemd/system/wnk-lr.service"
    assert (unit in written) is not unit_exists
    if not unit_exists:
        assert "User=lr" in written[unit] and "-b 127.0.0.1:7000" in written[unit]
        assert any("useradd" in c for c in cmds)
    assert "User=root" not in deploy_ssh.UNIT and "0.0.0.0" not in deploy_ssh.UNIT
    assert not any("firewall-cmd" in c for c in cmds) and any("systemctl restart" in c for c in cmds)
