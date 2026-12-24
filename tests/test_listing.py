from datetime import date

import pytest

import listing
import metrics
from tests.test_metrics import CFG, data, delivery, infant


def fixture_data():
    """6 มารดา: a ปกติ · b PPH · c แฝด · d BBA · e Apgar ต่ำ + ทารก LBW · f ตายคลอด"""
    ds = [delivery(x, date(2026, 1, i + 1)) for i, x in enumerate("abcdef")]
    dx = {"a": ["O800"], "b": ["O800", "O721"], "c": ["O800"], "d": ["O800"], "e": ["O800", "O60"], "f": ["Z371"]}
    inf = [infant(1, "a"), infant(2, "b"), infant(3, "c"), infant(3, "c"), infant(4, "d", bba_type="3"),
           infant(5, "e", apgar1=6, weight=2300, apgar5=5), infant(6, "f", infant_icd10="Z371")]
    return data(ds, dx=dx, infants=inf)


# key ในรายชื่อ → (ฟังก์ชันหาตัวเลขเทียบ) · รายชื่อนับ "มารดา (AN)" ส่วน KPI บางตัวนับทารก — fixture นี้มีทารก 1 คน/แม่ ยกเว้นแฝด
@pytest.mark.parametrize("key,expected", [
    ("mothers", 6), ("normal", 3), ("abnormal", 3), ("twins", 1), ("bba", 1), ("still", 1),
    ("apgar1_low", 1), ("pph", 1), ("preterm", 1), ("asphyxia", 1), ("lbw", 1),
])
def test_members_counts(key, expected):
    assert len(listing.members(key, fixture_data(), CFG)) == expected


def test_members_agree_with_kpi_cards():
    d = fixture_data()
    kpi = {r["key"]: r["value"] for r in metrics.kpi_rows(d, CFG)}
    for key in ("mothers", "normal", "abnormal", "twins", "bba", "still", "apgar1_low"):
        assert len(listing.members(key, d, CFG)) == kpi[key], key


def test_members_agree_with_quality_grid():
    d = fixture_data()
    grid = {g["key"]: g["n"] for g in metrics.quality_grid(d, CFG)}
    for key in ("asphyxia", "pph", "preterm", "htn", "prolonged", "fetal_distress", "prom", "lbw"):
        assert len(listing.members(key, d, CFG)) == grid[key], key


def test_unknown_key_returns_none():
    assert listing.members("nope", fixture_data(), CFG) is None


def test_table_rows_have_identifiers_and_dx_only_from_that_mother():
    d = fixture_data()
    ans = listing.members("pph", d, CFG)
    head, rows = listing.table(ans, d, {"b": {"hn": "000123", "name": "นางทดสอบ ตัวอย่าง"}})
    assert head[:4] == ["วันที่คลอด", "HN", "AN", "ชื่อ-สกุล"]
    assert head[-1] == "Dx ที่เกี่ยวข้อง"
    assert rows[0] | {"ga": "", "tbl": "", "apgar1": "9", "apgar5": "10", "weight": "3000"} == rows[0]
    assert (rows[0]["date"], rows[0]["hn"], rows[0]["an"], rows[0]["name"], rows[0]["dx"]) == (
        date(2026, 1, 2), "000123", "b", "นางทดสอบ ตัวอย่าง", "O72, O80")


def test_table_details_and_per_infant_values():
    d = fixture_data()
    _, rows = listing.table(["b"], d, {}, {"b": {"ga": 39, "tbl": 650}})
    r = rows[0]
    assert r["ga"] == "39" and r["tbl"] == "650"
    assert r["apgar1"] and r["weight"]                          # มาจากทารกของแม่คนนี้ใน fixture
    _, rows = listing.table(["b"], d, {})                       # ไม่มี details (query ล้ม) → ช่องว่าง ไม่ error
    assert rows[0]["ga"] == "" and rows[0]["tbl"] == ""


def test_per_infant_twins_and_missing():
    kids = [{"apgar1": 8}, {"apgar1": None}]
    assert listing._per_infant(kids, "apgar1") == "8 / -"
    assert listing._per_infant([{"apgar1": None}], "apgar1") == ""


def test_table_missing_name_does_not_crash():
    d = fixture_data()
    _, rows = listing.table(["a"], d, {})
    assert rows[0]["hn"] == "" and rows[0]["name"] == ""


def test_table_head_has_clinical_columns_between_name_and_dx():
    head, _ = listing.table(["a"], fixture_data(), {})
    assert head == ["วันที่คลอด", "HN", "AN", "ชื่อ-สกุล", "GA (สัปดาห์)", "TBL (ml)", "Apgar 1 นาที",
                    "Apgar 5 นาที", "น้ำหนักทารก (g)", "Dx ที่เกี่ยวข้อง"]


def test_table_shows_ga_tbl_and_infant_values():
    d = fixture_data()
    _, rows = listing.table(["e"], d, {}, {"e": {"ga": 36, "tbl": 350}})
    r = rows[0]
    assert (r["ga"], r["tbl"], r["apgar1"], r["apgar5"], r["weight"]) == ("36", "350", "6", "5", "2300")


def test_table_twins_list_each_infant_in_order():
    d = fixture_data()
    d["infants"] = [infant(31, "c", weight=2500, apgar1=8, apgar5=9), infant(30, "c", weight=2700, apgar1=9, apgar5=10)]
    _, rows = listing.table(["c"], d, {})
    assert rows[0]["weight"] == "2700 / 2500" and rows[0]["apgar1"] == "9 / 8" and rows[0]["apgar5"] == "10 / 9"


def test_table_missing_values_are_blank_and_dash_inside_twins():
    d = fixture_data()
    d["infants"] = [infant(1, "a", weight=None, apgar1=None, apgar5=None),
                    infant(2, "b", weight=2800, apgar1=None, apgar5=9), infant(3, "b", weight=None, apgar1=7, apgar5=None)]
    _, rows = listing.table(["a", "b"], d, {}, {"a": {"ga": None, "tbl": None}})
    a, b = rows
    assert (a["ga"], a["tbl"], a["weight"], a["apgar1"], a["apgar5"]) == ("", "", "", "", "")
    assert (b["weight"], b["apgar1"], b["apgar5"]) == ("2800 / -", "- / 7", "9 / -")


def test_table_zero_ga_or_blood_loss_means_not_recorded():
    _, rows = listing.table(["a"], fixture_data(), {}, {"a": {"ga": 0, "tbl": 0}})
    assert rows[0]["ga"] == "" and rows[0]["tbl"] == ""
