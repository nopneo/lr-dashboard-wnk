from pathlib import Path
import charts


def test_stacked_bar_has_one_group_per_month_and_labels():
    months = [{"ym": "2026-10", "normal": 5, "complicated": 2, "referred": 1},
              {"ym": "2026-11", "normal": 0, "complicated": 0, "referred": 0}]
    svg = str(charts.stacked_bar(months))
    assert svg.startswith("<svg") and svg.count('class="bar-col"') == 2
    assert ">7<" in svg                         # ยอดรวมคลอด = ปกติ + แทรกซ้อน (ส่งต่อไม่รวม)
    assert "NaN" not in svg and "None" not in svg


def test_stacked_bar_all_zero_shows_dash_not_crash():
    svg = str(charts.stacked_bar([{"ym": "2026-10", "normal": 0, "complicated": 0, "referred": 0}]))
    assert "ไม่มีข้อมูล" in svg


def test_donut_percentages_and_empty():
    svg = str(charts.donut([("ปกติ", 3, "#1e88e5"), ("แทรกซ้อน", 1, "#f06292")]))
    assert "75%" in svg and "25%" in svg
    empty = str(charts.donut([("ปกติ", 0, "#1e88e5")]))
    assert "ไม่มีข้อมูล" in empty and "NaN" not in empty


def test_axis_ticks_are_whole_numbers():
    import re
    for peak in (1, 5, 12, 13, 37, 130):
        svg = str(charts.stacked_bar([{"ym": "2026-10", "normal": peak, "complicated": 0, "referred": 0}]))
        ticks = re.findall(r'class="axis">([\d.]+)<', svg)
        assert ticks and all(float(t) == int(float(t)) for t in ticks), (peak, ticks)


def _contrast(a, b):
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [v / 12.92 if v <= 0.03928 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


def test_chart_colors_readable_and_match_css():
    css = (Path(charts.__file__).parent / "static" / "style.css").read_text(encoding="utf-8")
    for name, color in (("normal", charts.C_NORMAL), ("comp", charts.C_COMPLICATED), ("ref", charts.C_REFERRED), ("unc", charts.C_UNCODED)):
        assert f"--c-{name}: {color}" in css
        assert _contrast(color, "#ffffff") >= 3
    assert min(_contrast(charts.C_NORMAL, "#ffffff"), _contrast(charts.C_COMPLICATED, "#ffffff")) >= 4.5   # มีตัวเลขขาวในแท่ง


def test_referred_count_is_visible_not_hover_only():
    svg = str(charts.stacked_bar([{"ym": "2026-10", "normal": 6, "complicated": 0, "referred": 7}]))
    assert 'class="ref">7<' in svg and "ต.ค. 69 6 ราย ส่งต่อ 7" in svg
