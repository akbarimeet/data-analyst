"""Every headline number of the browser engine is recomputed here with pandas and with sql/analysis.sql."""
import json, re, shutil, sqlite3, subprocess
from pathlib import Path

import pandas as pd
import pytest

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


@pytest.fixture(scope="module")
def eng():
    r = subprocess.run(["node", str(ROOT / "tools" / "analyse.js")], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    j = json.loads(r.stdout)
    df = pd.DataFrame(j["rows"])
    df["Order Date"] = pd.to_datetime(df["Order Date"])
    df["ym"] = df["Order Date"].dt.year * 12 + df["Order Date"].dt.month - 1
    return j["x"], df


@pytest.fixture(scope="module")
def sql():
    con = sqlite3.connect(":memory:")
    for t in ("orders", "customers", "products"):
        pd.read_csv(ROOT / "data" / f"{t}.csv").to_sql(t, con, index=False)
    text = (ROOT / "sql" / "analysis.sql").read_text(encoding="utf-8")
    parts = re.split(r"-- name: (\w+)\n", text)[1:]
    return {n: pd.read_sql_query(q.strip().rstrip(";"), con) for n, q in zip(parts[::2], parts[1::2])}


def win(df, w):
    return df[df.ym.between(*w)]


def test_kpis(eng, sql):
    x, df = eng
    k = {q["id"]: q for q in x["kpis"]}
    for side, w in (("a", x["win"]["a"]), ("b", x["win"]["b"])):
        d = win(df, w)
        assert k["value"][side] == pytest.approx(d.Sales.sum())
        assert k["profit"][side] == pytest.approx(d.Profit.sum())
        assert k["margin"][side] == pytest.approx(d.Profit.sum() / d.Sales.sum())
        assert k["orders"][side] == d["Order ID"].nunique()
        assert k["customers"][side] == d["Customer ID"].nunique()
        assert k["aov"][side] == pytest.approx(d.Sales.sum() / d["Order ID"].nunique())
        q = sql["kpis"].set_index("period").loc["this_year" if side == "a" else "last_year"]
        assert q.sales == k["value"][side] and q.orders == k["orders"][side] and q.customers == k["customers"][side]


def test_reason_for_the_change(eng, sql):
    x, df = eng
    s, w = x["why"]["star"], x["win"]
    assert dict(s["where"]) == {"City": "Surat", "Channel": "Dealer"}
    hit = (df.City == "Surat") & (df.Channel == "Dealer")
    a, b = win(df[hit], w["a"]).Sales.sum(), win(df[hit], w["b"]).Sales.sum()
    ra, rb = win(df[~hit], w["a"]).Sales.sum(), win(df[~hit], w["b"]).Sales.sum()
    assert (s["a"], s["b"]) == (a, b)
    assert s["excess"] == pytest.approx(a - b * ra / rb)
    assert x["why"]["restPct"] == pytest.approx(ra / rb - 1)
    top = sql["hidden_drop"].iloc[0]
    assert (top.city, top.channel) == ("Surat", "Dealer")
    # the SQL file reads the clean tables, the app a copy with a few blank channels, so they agree within 2 %
    assert top.change == pytest.approx(a - b, rel=0.02)


def test_changes_add_up(eng):
    x, df = eng
    d = x["why"]["delta"]
    for dim in x["why"]["dims"]:
        assert sum(m["delta"] for m in dim["members"]) == pytest.approx(d, abs=1e-6)
    p = x["pvm"]
    assert p["volume"] + p["price"] + p["mix"] == pytest.approx(p["delta"], abs=1e-6)
    m = x["mixrate"]["r"]
    assert m["rate"] + m["mix"] == pytest.approx(m["delta"], abs=1e-12)


def test_discount_leak(eng, sql):
    x, df = eng
    y = df[df.ym.between(2025 * 12 + 11, 2026 * 12 + 10)]
    f = y[(y.Category == "Furniture") & (y["Discount %"] > 20)]
    b = x["disc"]["best"]
    assert (b["where"], b["cap"], b["n"]) == ([["Category", "Furniture"]], 20, len(f))
    assert b["was"] == f.Profit.sum()
    assert b["now"] == pytest.approx((f.Sales / (1 - f["Discount %"] / 100) * 0.8 - f.Cost).sum())
    q = sql["discount_cap"].iloc[0]
    assert (q.lines, q.profit_was) == (b["n"], b["was"]) and q.profit_at_20 == pytest.approx(b["now"], abs=1)
    assert (sql["furniture_discount"].profit.tail(2) < 0).all()


def test_returns_basket_and_months(eng, sql):
    x, df = eng
    t = x["flag"]["top"]
    assert dict(t["where"]) == {"Channel": "Online", "Category": "Fashion"}
    r = sql["returns"].iloc[0]
    assert (r.category, r.channel) == ("Fashion", "Online") and r.return_rate == pytest.approx(t["r"], abs=0.005)
    q, b = sql["laptop_bag"].iloc[0], x["basket"][0]
    assert b["n"] == q.with_bag and b["conf"] == pytest.approx(q.with_bag / q.laptop_orders)
    m = df.groupby("ym").Sales.sum()
    for p in x["series"]:
        assert p["v"] == m[p["m"]]


def test_customers_and_anova(eng):
    from scipy import stats
    x, df = eng
    g = df.groupby("Customer ID")
    assert x["rfm"]["n"] == len(g)
    assert x["rfm"]["repeat"] == pytest.approx((g["Order ID"].nunique() > 1).mean())
    top = g.Sales.sum().sort_values(ascending=False)
    assert x["rfm"]["top10"] == pytest.approx(top.head(round(len(top) * 0.1)).sum() / top.sum())
    y = df[df.ym.between(2025 * 12 + 11, 2026 * 12 + 10)]
    for i in x["infl"]:
        d = y.assign(k=y[i["d"]].replace("", "(Blank)"))
        F, p = stats.f_oneway(*[v.values for _, v in d.groupby("k").Sales if len(v) > 1])
        assert i["F"] == pytest.approx(F, rel=1e-6)
        assert i["p"] == pytest.approx(p, rel=1e-4, abs=1e-12)


def test_forecast_error_is_out_of_sample(eng):
    """The reported error is recomputed from scratch: only months before each origin are used."""
    x, df = eng
    y = x["fcInput"]  # monthly sales, with the one unusual month replaced by its expected value
    assert sum(a != p["v"] for a, p in zip(y, x["full"])) == 1
    f = x["fc"]
    err = {m["name"]: m["err"] for m in f["models"]}
    assert f["model"] == min(err, key=err.get)
    bad = tot = 0
    for o in range(24, len(y)):
        k = min(6, o - 12)
        g = sum(y[o - k:o]) / sum(y[o - k - 12:o - 12])
        for j in range(min(3, len(y) - o)):
            bad += abs(y[o + j] - y[o - 12 + j] * g)
            tot += y[o + j]
    assert err["Same month last year × growth"] == pytest.approx(bad / tot)
    assert f["err"] < f["naiveErr"]
