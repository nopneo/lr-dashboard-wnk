"""รายชื่อเบื้องหลังตัวเลข (หลัง login เท่านั้น) — ใช้นิยามเดียวกับ metrics เพื่อให้จำนวนรายชื่อตรงกับการ์ด/ตัวชี้วัด

นับเป็น "มารดา (AN)" — ตัวชี้วัดระดับทารกที่แม่มีทารกหลายคน (แฝด) จะนับแม่ครั้งเดียว
"""

import metrics

#: key → ชื่อหัวข้อรายชื่อ
KEYS = {
    "mothers": "การคลอดทั้งหมด", "normal": "คลอดปกติ", "abnormal": "คลอดผิดปกติ/มีภาวะแทรกซ้อน",
    "uncoded": "ยังไม่ลงรหัส Dx คลอด", "twins": "ครรภ์แฝด",
    "bba": "คลอดก่อนถึงโรงพยาบาล (BBA)", "still": "เด็กเกิดไร้ชีพ", "apgar1_low": "Apgar 1 นาที ≤ เกณฑ์",
    "asphyxia": "Birth asphyxia", "lbw": "ทารกน้ำหนักน้อย (LBW)", "pph": "PPH (Dx)", "preterm": "คลอดก่อนกำหนด (Dx)",
    "preterm_ga": "คลอดก่อนกำหนด (ตาม GA ที่บันทึก)", "pph_tbl": "เสียเลือดถึงเกณฑ์ PPH (ตาม TBL ที่บันทึก)",
    "htn": "PIH / Pre-eclampsia", "prolonged": "เจ็บครรภ์ยืดเยื้อ/คลอดยาก", "fetal_distress": "Fetal distress",
    "prom": "ถุงน้ำคร่ำแตกก่อนเจ็บครรภ์",
    "syphilis": "มารดา Syphilis (ผลบวก)", "hiv": "มารดา HIV (ผลบวก)", "hbv": "มารดา Hep B (ผลบวก)",
    "amph": "มารดา Amphetamines (ผลบวก)", "substance": "มารดาติดสุรา/ยาเสพติด (แบบคัดกรอง ANC ข้อ 17)",
}

_DX_KEYS = {"pph": "dx_pph", "preterm": "dx_preterm", "htn": "dx_htn", "prolonged": "dx_prolonged",
            "fetal_distress": "dx_fetal_distress", "prom": "dx_prom"}


def members(key, data, cfg):
    """AN ของมารดาที่เข้ากลุ่ม key (เรียงตามวันคลอด) · key ที่ไม่รู้จัก → None"""
    if key not in KEYS:
        return None
    mothers = set(metrics.mother_ans(data))
    inf = data["infants"]
    if key == "mothers":
        got = mothers
    elif key == "normal":
        got = metrics.normal_ans(data, cfg)
    elif key == "abnormal":
        got = metrics.abnormal_ans(data, cfg)
    elif key == "uncoded":
        got = set(metrics.uncoded_ans(data, cfg))
    elif key == "twins":
        got = metrics.twin_ans(data, cfg)
    elif key == "bba":
        got = {r["an"] for r in inf if r["bba_type"] in cfg.bba_types}
    elif key == "still":
        got = metrics.stillbirth_ans(data, cfg)
    elif key == "apgar1_low":
        got = {r["an"] for r in inf if r["apgar1"] is not None and r["apgar1"] <= cfg.apgar1_max}
    elif key == "asphyxia":
        got = {r["an"] for r in inf if metrics.is_asphyxia(r, cfg)}
    elif key in ("syphilis", "hiv", "hbv", "amph"):
        got = {r["an"] for r in data["labs"] if r["lab_key"] == key and metrics.classify_result(r["result"]) == "pos"}
    elif key == "substance":
        got = {r["an"] for r in data.get("substance") or [] if r["flag"]}
    elif key == "lbw":
        got = {r["an"] for r in metrics.lbw_pool(data, cfg) if r["weight"] < cfg.lbw_grams}
    elif key == "preterm_ga":
        got = metrics.preterm_ga_ans(data, cfg)
    elif key == "pph_tbl":
        got = metrics.pph_tbl_ans(data, cfg)
    else:
        prefixes = getattr(cfg, _DX_KEYS[key])
        got = {an for an in mothers if metrics._has(data["dx_by_an"].get(an, ()), prefixes)}
    got &= mothers
    when = {r["an"]: r["labor_date"] for r in data["deliveries"]}
    return sorted(got, key=lambda a: (when.get(a) is None, when.get(a), a))


def _per_infant(infants, field):
    """ค่าของทารกแต่ละคน (เรียงตามลำดับในระบบ) — แฝดคั่นด้วย " / " · ไม่มีค่าเลย = ช่องว่าง · แฝดที่ขาดบางคนใช้ "-" """
    vals = [r[field] for r in infants]
    if all(v is None for v in vals):
        return ""
    return " / ".join("-" if v is None else str(v) for v in vals)


def table(ans, data, names, details=None):
    """(หัวตาราง, แถว) · names = {an: {hn, name}} · details = {an: {ga, tbl}} (ไม่มี = ช่องว่าง)
    · dx = รหัส 3 ตัวแรกของ Dx กลุ่ม O/P/Z ของแม่คนนั้น · Apgar/น้ำหนักเป็นของทารกที่เกิดจากแม่คนนั้น"""
    when = {r["an"]: r["labor_date"] for r in data["deliveries"]}
    babies = {}
    for r in sorted(data["infants"], key=lambda r: (r.get("birth_date") is None, r.get("birth_date"),
                                                    r.get("ipt_labour_id") or 0)):
        babies.setdefault(r["an"], []).append(r)
    head = ["วันที่คลอด", "HN", "AN", "ชื่อ-สกุล", "GA (สัปดาห์)", "TBL (ml)", "Apgar 1 นาที", "Apgar 5 นาที",
            "น้ำหนักทารก (g)", "Dx ที่เกี่ยวข้อง"]
    rows = []
    for an in ans:
        who, more, kids = names.get(an) or {}, (details or {}).get(an) or {}, babies.get(an, [])
        dx = sorted({c[:3] for c in data["dx_by_an"].get(an, ()) if c and c[0] in "OPZ"})
        rows.append({"date": when.get(an), "hn": who.get("hn") or "", "an": an, "name": who.get("name") or "",
                     "ga": str(more["ga"]) if more.get("ga") else "", "tbl": str(more["tbl"]) if more.get("tbl") else "",
                     "apgar1": _per_infant(kids, "apgar1"), "apgar5": _per_infant(kids, "apgar5"),
                     "weight": _per_infant(kids, "weight"), "dx": ", ".join(dx)})
    return head, rows
