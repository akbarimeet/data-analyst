"""Opens the real page and loads messy files. Runs only where Playwright and a Chromium browser are installed:
   pip install playwright openpyxl && playwright install chromium"""
import datetime as dt, os
from pathlib import Path

import pytest

pw = pytest.importorskip("playwright.sync_api")
xl = pytest.importorskip("openpyxl")
ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def ctx():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch(executable_path=os.environ.get("CHROME") or None, args=["--no-sandbox"])
        except Exception:
            pytest.skip("no browser")
        yield b.new_context(timezone_id="Asia/Kolkata")
        b.close()


def load(ctx, *files):
    pg = ctx.new_page()
    errors = []
    pg.on("pageerror", lambda e: errors.append(str(e)))
    pg.goto((ROOT / "frontend" / "index.html").as_uri())
    try:
        pg.wait_for_function("window.Plotly && window.XLSX", timeout=20000)
    except Exception:
        pytest.skip("chart libraries need internet")
    pg.set_input_files("#fileInput", [str(f) for f in files])
    pg.wait_for_selector(".rep-head")
    with pg.expect_download() as d:
        pg.click("[data-tab=data]")
        pg.click("text=Export CSV")
    import pandas as pd
    df = pd.read_csv(d.value.path())
    log = " ".join(pg.locator("#step-3 li").all_text_contents())
    assert not errors
    return df, log, pg


def test_excel_register_with_titles_totals_and_monthly_sheets(ctx, tmp_path):
    wb = xl.Workbook(); wb.remove(wb.active); want = 0
    for m in (4, 5, 6):
        ws = wb.create_sheet(f"M{m}"); ws.append(["Shree Traders"]); ws.append([]); ws.append(["Bill No", "Date", "Party Code", "Amount"]); t = 0
        for i in range(30):
            a = 1000 + 37 * i + m; t += a
            ws.append([f"B{m}{i:02}", dt.datetime(2026, m, 1 + i % 28), f"P{i % 5}", a if i % 3 else f"Rs. {a:,}/-"])
        ws.append(["Total", None, None, t]); want += t
    ws = wb.create_sheet("Parties"); ws.append(["Party Code", "City"]); [ws.append([f"P{i}", "Surat" if i % 2 else "Rajkot"]) for i in range(5)]
    f = tmp_path / "register.xlsx"; wb.save(f)
    df, log, _ = load(ctx, f)
    got = df.Amount.astype(str).str.replace(r"Rs\. |/-|,", "", regex=True).astype(float).sum()
    assert len(df) == 90 and got == want and df.City.notna().all()
    assert sorted(df.Date.unique())[0] == "2026-04-01"  # not 31 March, a known time-zone trap
    assert "title row" in log and "Total row" in log and "stacked" in log and "joined on Party Code" in log


def test_us_dates_semicolons_and_na(ctx, tmp_path):
    f = tmp_path / "us.csv"
    f.write_bytes("\n".join(["Date;Café;Score;Score"] + [f"{(dt.date(2026, 1, 1) + dt.timedelta(i)).strftime('%m/%d/%Y')};é;{'NA' if i % 9 == 0 else i};{i * 7 % 50}" for i in range(60)]).encode("latin-1"))
    df, log, _ = load(ctx, f)
    assert list(df.columns) == ["Date", "Café", "Score", "Score (2)"] and df.Date.tolist()[:40][-1] == "2026-02-09" and df.Score.isna().sum() == 7


def test_identical_people_are_kept_but_repeated_orders_are_removed(ctx, tmp_path):
    a = tmp_path / "people.csv"; a.write_text("sex,age,survived\n" + "male,30,0\n" * 5 + "".join(f"female,{i},1\n" for i in range(20, 60)))
    b = tmp_path / "orders.csv"; b.write_text("Order ID,City,Sales\n" + "".join(f"O{i},Surat,{100 + i}\n" for i in range(40)) + "O3,Surat,103\n")
    assert len(load(ctx, a)[0]) == 45 and len(load(ctx, b)[0]) == 40


def test_report_has_all_seven_steps(ctx, tmp_path):
    f = tmp_path / "marks.csv"
    f.write_text("Roll No,Gender,Hours,Marks\n" + "".join(f"R{i},{'MF'[i % 2]},{i % 10},{40 + 5 * (i % 10) + i * 7 % 6}\n" for i in range(80)))
    for files in ([f], [ROOT / "data" / "orders.csv", ROOT / "data" / "customers.csv", ROOT / "data" / "products.csv"]):
        pg = load(ctx, *files)[2]
        pg.click("[data-tab=report]")
        assert pg.locator(".stp").count() == 7
        assert all(len(t.split("\n", 2)[-1].strip()) > 20 for t in pg.locator(".stp").all_inner_texts())
        assert pg.locator("#step-7 .acts > li").count() >= 1
        pg.click(".snav a[href='#step-7']")


def test_strange_tables_never_break_a_tab(ctx, tmp_path):
    """Names like constructor, HTML, blanks, one row, unreadable numbers: every tab must still work and show no NaN."""
    import random, re
    g = random.Random(4)
    pool = [lambda: g.choice(["constructor", "toString", "<img src=x onerror=window.PWN=1>", "a,b", ""]), lambda: g.randint(-5, 900), lambda: "", lambda: g.choice([0, 1]), lambda: "7", lambda: f"0{g.randint(1, 9)}/0{g.randint(1, 9)}/2025", lambda: g.choice(["abc", "12%", "Rs. 5/-", 3])]
    names = ["Sales", "constructor", "<b>x</b>", "Profit", "Date", "Returned", "Cost", "City", "Marks", "", "Qty", "__proto__"]
    import csv
    pg = None
    for k in range(12):
        f = tmp_path / f"s{k}.csv"
        cols = [g.choice(pool) for _ in range(g.choice([2, 4, 9]))]
        with open(f, "w", newline="", encoding="utf-8") as h:
            w = csv.writer(h)
            w.writerow([g.choice(names) for _ in cols])
            w.writerows([[g.randint(1, 99)] + [c() for c in cols[1:]] for _ in range(g.choice([1, 2, 30, 300]))])
        if pg is None:
            pg = load(ctx, f)[2]
            pg.on("pageerror", lambda e: (_ for _ in ()).throw(AssertionError(str(e))))
        else:
            pg.set_input_files("#fileInput", str(f))
            pg.wait_for_timeout(300)
        for tab in ("report", "explore", "clean", "charts", "insights", "measures", "data"):
            pg.click(f"[data-tab={tab}]")
            assert not re.search(r"\bNaN\b|undefined|\[object", pg.inner_text("body")), (k, tab)
        assert pg.evaluate("window.PWN") is None


def test_header_and_ambiguous_dates(ctx, tmp_path):
    a = tmp_path / "a.csv"; a.write_text("Shop:,ABC,,,,\nPeriod:,Apr 2026,,,,\n\nBill,Date,Item,Qty,Rate,Amt\n1,2026-04-01,x,2,5,10\n2,2026-04-02,y,3,5,15\nTotal,,,,,25\n")
    b = tmp_path / "b.csv"; b.write_text("Product,2021,2022\nPen,NA,NA\nCup,10,20\nHat,5,6\n")
    df = load(ctx, a)[0]; assert list(df.columns)[0] == "Bill" and df.Amt.sum() == 25
    df = load(ctx, b)[0]; assert list(df.columns) == ["Product", "2021", "2022"] and len(df) == 3
    c = tmp_path / "c.csv"; c.write_text("Date,Marks\n" + "".join(f"0{i % 9 + 1}/0{i % 7 + 1}/2025,{i}\n" for i in range(30)))
    pg = load(ctx, c)[2]; pg.click("[data-tab=report]"); assert pg.locator("[data-swap]").count() == 1  # says it is unsure and offers the other reading
    d = tmp_path / "d.csv"; d.write_text("Date,Marks\n" + "".join(f"{m:02}/{q:02}/2025,{q}\n" for m in range(1, 7) for q in (2, 5, 9, 12)))
    assert load(ctx, d)[0].Date[1] == "2025-01-05"  # only month/day puts these rows in order
