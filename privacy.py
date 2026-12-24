"""ป้องกันการย้อนหาตัวบุคคลจากตัวเลขรวมในหน้าสาธารณะ (คนนอก รพ. ที่ไม่ได้ login) — แบบเดียวกับ anc_dashboard

ปัญหา: หน้าแรกเลือกช่วงวันที่เองได้ (28–400 วัน) — เปิดช่วง 28 วันกับ 29 วันที่เริ่มวันเดียวกันแล้วลบกัน
ได้ตัวเลขของวันเดียว คนที่รู้ว่าใครคลอดวันไหนจะรู้ว่าการคลอดนั้นมี PPH / ครรภ์เป็นพิษ / ทารกขาดออกซิเจน ฯลฯ
และหน้ารายปีแสดงจำนวนมารดา HIV / Syphilis / Hep B / สารเสพติด และเด็กตาย ที่อาจเป็น 1–2 รายต่อปี

มาตรการ (เฉพาะหน้าสาธารณะ — เครื่องใน รพ. และผู้ที่ login แล้วเห็นตัวเลขเต็มเหมือนเดิม):
1. ช่วงที่กำหนดเองปัดเป็นเดือนเต็ม: วันเริ่ม = วันที่ 1 · วันสิ้นสุด = สิ้นเดือน (เดือนปัจจุบันถึงวันนี้)
2. ตัวเลขภาวะแทรกซ้อนและแถวอ่อนไหวในหน้ารายปีที่มี 1 ถึง MIN_CELL-1 แสดงเป็น "<5"
3. ปกติ/แทรกซ้อน/ยังไม่ลงรหัส: ถ้าส่วนใดมี 1 ถึง MIN_CELL-1 ราย แสดงเฉพาะยอดคลอดรวม (ปิดทั้งกลุ่ม เพราะลบจากยอดรวมได้)
   · ช่วงที่กำหนดเองไม่แยกส่วนและไม่แสดงส่งต่อเลย (เลือกช่วงซ้อนกันแล้วลบกันได้ตัวเลขรายเดือน)

LR_PUBLIC_MIN_CELL = ขนาดช่องขั้นต่ำ (ค่าเริ่มต้น 5) · 0 = ปิดมาตรการทั้งหมด (ไม่แนะนำ)
"""

import calendar
import copy
import os
from datetime import date

import charts

MIN_CELL = max(int(os.getenv("LR_PUBLIC_MIN_CELL", "5") or 0), 0)

#: แถวในหน้ารายปี (metrics.KPI_KEYS) ที่เป็นข้อมูลสุขภาพอ่อนไหวพิเศษ
SENSITIVE_KPI = {"amph", "alcohol_smoke", "syphilis", "hiv", "hbv", "still", "neo_death7", "apgar1_low", "bba",
                 "cs", "forceps", "vacuum", "breech"}
HIDDEN = "ไม่แสดง"


def enabled():
    return MIN_CELL > 0


def label():
    return f"<{MIN_CELL}"


def month_window(d1, d2, today=None):
    """ปัดช่วงเป็นเดือนเต็ม · วันสิ้นสุดไม่เกินวันนี้"""
    today = today or date.today()
    end = d2.replace(day=calendar.monthrange(d2.year, d2.month)[1])
    return d1.replace(day=1), min(end, today)


def _small(n):
    return isinstance(n, int) and not isinstance(n, bool) and 0 < n < MIN_CELL


def count(n):
    """จำนวนนับของเหตุการณ์อ่อนไหว → "<5" ถ้า 1–4"""
    return label() if _small(n) else n


def _live(live, still, babies):
    """เกิดมีชีพ = ทั้งหมด − ไร้ชีพ → ถ้าไร้ชีพถูกปกปิด ต้องไม่แสดงมีชีพตรง ๆ (ลบกันได้ตัวเลขจริง)"""
    return f"≥{max(babies - MIN_CELL + 1, 0)}" if _small(still) and isinstance(babies, int) else live


def _quality(q):
    """ปกปิดจำนวน แล้วต้องปกปิดร้อยละด้วย (คูณกลับด้วยตัวหารได้จำนวนจริง) · alt = จำนวนตาม GA/เลือดที่เสีย"""
    out = dict(q, n=count(q.get("n")))
    if _small(q.get("n")):
        out["pct"] = None
    if q.get("alt"):
        out["alt"] = dict(q["alt"], n=count(q["alt"]["n"]))
    return out


def _public_split(c, ctx):
    """การ์ด · โดนัท · กราฟรายเดือน · ตัวชี้วัดส่งต่อ/LBW — ทุกจุดที่บอกจำนวนส่วนย่อยหรือใช้ลบหาได้ต้องปิดพร้อมกัน"""
    val, custom = {k["key"]: k["value"] for k in ctx["cards"]}, ctx.get("fy") is None
    uncoded, refers, months = ctx.get("uncoded") or 0, val["referred"], ctx.get("months") or []
    hide = custom or any(_small(v) for v in (val["normal"], val["abnormal"], uncoded))
    ref_hidden = custom or _small(refers)
    shown = {"normal": HIDDEN if hide else val["normal"], "abnormal": HIDDEN if hide else val["abnormal"],
             "referred": HIDDEN if custom else count(refers)}
    # ส่วนต่างจากปีก่อนบอกจำนวนของปีก่อนที่อาจถูกปกปิด → เหลือเฉพาะของยอดรวม
    c["cards"] = [k if k["key"] == "mothers" else dict(k, value=shown[k["key"]], delta=None, diff=None) for k in ctx["cards"]]
    for k in ("normal", "abnormal"):
        if k in c["kpi"]:
            c["kpi"][k] = dict(c["kpi"][k], value=shown[k])
    c["split_hidden"], c["ref_hidden"], c["uncoded"] = hide, ref_hidden, 0 if hide else uncoded
    parts = [("คลอดที่ รพ. ทั้งหมด", val["mothers"], charts.C_TOTAL)] if hide else [
        ("คลอดปกติ", val["normal"], charts.C_NORMAL), ("มีภาวะแทรกซ้อน/หัตถการ", val["abnormal"], charts.C_COMPLICATED),
        ("ยังไม่ลงรหัส Dx คลอด", uncoded, charts.C_UNCODED)]
    c["donut_svg"] = charts.donut(parts + ([] if ref_hidden else [("ส่งต่อ", refers, charts.C_REFERRED)]))
    c["bar_split"] = not hide and not any(_small(m[k]) for m in months for k in ("normal", "complicated", "uncoded") if k in m)
    c["bar_ref"] = not ref_hidden and not any(_small(m["referred"]) for m in months)
    c["months"] = months if c["bar_ref"] else [dict(m, referred=0) for m in months]
    c["bar_svg"] = charts.stacked_bar(c["months"], split=c["bar_split"])
    still = ((ctx.get("kpi") or {}).get("still") or {}).get("value")
    for q in c["quality"]:
        if q["key"] == "refer" and ref_hidden:                   # ตัวหาร = คลอด + ส่งต่อ
            q.update(n=shown["referred"], pct=None, den=None)
        if q["key"] == "lbw" and _small(still):                  # ตัวหาร = ทารกมีชีพ
            q.update(pct=None, den=None)


def public_ctx(ctx):
    """สำเนาของ ctx หน้าแรก (ต้นฉบับอาจใช้ร่วมกับเครื่องใน รพ. — ห้ามแก้) ที่ซ่อนช่องเล็กแล้ว"""
    if not enabled():
        return ctx
    c = copy.copy(ctx)
    c["public_privacy"] = True
    c["quality"] = [_quality(q) for q in ctx.get("quality") or []]
    kpi = ctx.get("kpi") or {}
    c["kpi"] = {k: (dict(r, value=count(r.get("value"))) if k in SENSITIVE_KPI else r)
                for k, r in kpi.items()}
    if all(k in kpi for k in ("live", "still", "babies")):
        c["kpi"]["live"] = dict(kpi["live"], value=_live(*(kpi[k]["value"] for k in ("live", "still", "babies"))))
    if ctx.get("cards"):
        _public_split(c, ctx)
    return c


def public_yearly(table):
    """สำเนาตารางรายปีที่ซ่อนแถวอ่อนไหวที่มี 1–4 ราย"""
    if not enabled():
        return table
    t = copy.deepcopy(table)
    t["public_privacy"] = True
    raw = {row.get("key"): row["values"] for row in table.get("rows") or []}
    for row in t.get("rows") or []:
        if row.get("key") == "live" and "still" in raw and "babies" in raw:
            row["values"] = [_live(*v) for v in zip(raw["live"], raw["still"], raw["babies"])]
        if row.get("key") in SENSITIVE_KPI:
            row["values"] = [count(v) for v in row["values"]]
        if row.get("key") in ("normal", "abnormal") and all(k in raw for k in ("mothers", "normal", "abnormal")):
            row["values"] = [HIDDEN if None not in v and any(map(_small, (v[1], v[2], v[0] - v[1] - v[2]))) else x
                             for x, v in zip(row["values"], zip(raw["mothers"], raw["normal"], raw["abnormal"]))]
    return t
