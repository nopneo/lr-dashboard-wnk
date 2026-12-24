"""ความถูกต้องของตัวเลข — กรณีที่พบจากการเทียบกับฐานจริง 2026-12-24 (ข้อมูลในไฟล์นี้เป็นข้อมูลสมมติ)"""

from datetime import date

import pytest

import audit
import db
import listing
import loader
import metrics
import queries
from config import Config, load_config
from tests.test_metrics import data, delivery, infant

CFG = Config()
D1, D2 = date(2025, 10, 1), date(2026, 9, 30)


def grid(d, cfg=CFG):
    return {g["key"]: g for g in metrics.quality_grid(d, cfg)}


def with_details(d, **by_an):
    d["details"] = {an: {"ga": ga, "tbl": tbl} for an, (ga, tbl) in by_an.items()}
    return d


@pytest.mark.parametrize("text", ["Nom Reactive", "Nom Reative", "Non Raective", "Non Recative", "non reative", "Non-reactive"])
def test_misspelled_non_reactive_is_negative(text):
    assert metrics.classify_result(text) == "neg"


@pytest.mark.parametrize("text", ["Reactive 1:16", "Regative 1:8", "1  ;    16", "poscitive", "1:8"])
def test_titer_and_reactive_stay_positive(text):
    assert metrics.classify_result(text) == "pos"


@pytest.mark.parametrize("text", ["", None, "Inconclusive", "meg"])
def test_ambiguous_text_stays_unclear(text):
    assert metrics.classify_result(text) == "unclear"


def test_labor_ba_1_means_no_asphyxia():
    assert metrics.is_asphyxia(infant(1, "a", labor_ba_id=1, apgar5=10), CFG) is False      # master: 1 = ไม่มีภาวะ
    assert metrics.is_asphyxia(infant(1, "a", labor_ba_id=2, apgar5=10), CFG) is True       # 2 = มีภาวะ
    assert load_config({"LR_ASPHYXIA_BA_IDS": "3,4"}).asphyxia_ba_ids == ("3", "4")


def test_implausible_birth_weight_is_not_lbw():
    d = data(deliveries=[delivery("a"), delivery("b")], infants=[infant(1, "a", weight=370), infant(2, "b", weight=2400)])
    assert (grid(d)["lbw"]["n"], grid(d)["lbw"]["den"]) == (1, 1)
    assert listing.members("lbw", d, CFG) == ["b"]


def test_refer_denominator_includes_the_referred():
    d = data(deliveries=[delivery("a"), delivery("b"), delivery("c")])
    d["refers"] = [{"ym": "2026-01", "n": 1}]
    assert (grid(d)["refer"]["n"], grid(d)["refer"]["den"]) == (1, 4)


def test_preterm_and_pph_show_recorded_ga_and_blood_loss_beside_dx():
    d = with_details(data(deliveries=[delivery("a"), delivery("b"), delivery("c")], dx={"a": ["O800", "O601"]}),
                     a=(36, 200), b=(35, 500), c=(1, 499))                 # GA 1 = พิมพ์ผิด ไม่นับ
    g = grid(d)
    assert g["preterm"]["n"] == 1 and g["preterm"]["alt"]["n"] == 2
    assert g["pph"]["n"] == 0 and g["pph"]["alt"]["n"] == 1
    assert listing.members("preterm_ga", d, CFG) == ["a", "b"] and listing.members("pph_tbl", d, CFG) == ["b"]


def test_no_details_means_no_alt_not_zero():
    g = grid(data(deliveries=[delivery("a")]))
    assert g["preterm"]["alt"] is None and g["pph"]["alt"] is None


def test_loader_details_failure_is_not_an_error(monkeypatch):
    for n in loader.SOURCES:
        monkeypatch.setattr(queries, n, lambda *a: [])
    monkeypatch.setattr(queries, "delivery_details", lambda *a: 1 / 0)
    d = loader.load_data(D1, D2, CFG)
    assert d["errors"] == [] and d["details"] is None


@pytest.fixture
def sqls(monkeypatch):
    log = []
    monkeypatch.setattr(db, "fetch", lambda sql, args=None: log.append((sql, args)) or [])
    return log


@pytest.mark.parametrize("name", ["deliveries", "delivery_dx", "delivery_ops", "lab_results", "pregnancy_lab_results",
                                  "substance_flags", "delivery_details"])
def test_births_missing_from_ipt_pregnancy_are_included(sqls, name):
    """มีทารกใน ipt_labour_infant แต่ไม่มีแถว/ไม่มีวันคลอดใน ipt_pregnancy — ต้องนับแม่ ไม่ใช่นับแต่เด็ก"""
    getattr(queries, name)(D1, D2, CFG)
    assert queries.BIRTHS in sqls[-1][0]


def test_infant_belongs_to_the_period_of_its_mother(sqls):
    queries.infants(D1, D2, CFG)                           # birth_date ว่าง/พิมพ์ผิด → ใช้วันคลอดของแม่
    assert "coalesce(p.labor_date, i.birth_date) between" in sqls[-1][0]


def test_refers_count_each_admission_once(sqls):
    queries.lr_refers(D1, D2, CFG)
    assert "group by r.vn" in sqls[-1][0]


def test_case_details_without_kips_table(monkeypatch):
    def fetch(sql, args=None):
        if "kips_" in sql:
            raise RuntimeError("1146 table doesn't exist")
        return [{"an": "A1", "ga": 38, "tbl": 200}]
    monkeypatch.setattr(db, "fetch", fetch)
    assert queries.case_details(["A1"]) == {"A1": {"ga": 38, "tbl": 200}}


def test_completeness_reports_implausible_and_mismatched_values():
    d = with_details(data(deliveries=[delivery("a"), delivery("b")], dx={"a": ["O800"]},
                          infants=[infant(1, "a", weight=370), infant(2, "b", apgar1=0, apgar5=0)]), a=(35, 600), b=(1, 100))
    c = {x["key"]: x["n"] for x in audit.completeness(d, CFG)}
    assert (c["weight_odd"], c["ga_odd"], c["apgar_zero"]) == (1, 1, 1)
    assert (c["preterm_without_dx"], c["pph_without_dx"]) == (1, 1)


def test_every_audit_sql_can_be_sent_as_tis620(sqls):
    """HOSxP ต่อด้วย charset tis620 — อักขระอย่าง ≥ ใน SQL ทำให้รายการนั้นในหน้า /check ขึ้น 'ตรวจไม่ได้'"""
    audit.audit(D1, D2, CFG)
    assert sqls
    for sql, _ in sqls:
        sql.encode("tis-620")


def test_death_with_unknown_age_is_reported_not_silent():
    d = data(deliveries=[delivery("a")], infants=[infant(1, "a", dead=True, dchstts="09", days_to_dch=None)])
    c = {x["key"]: x["n"] for x in audit.completeness(d, CFG)}
    assert c["death_age_unknown"] == 1
