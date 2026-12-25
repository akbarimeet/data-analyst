"""The pattern finder for any kind of table, compared with SciPy, and checked for false finds."""
import json, shutil, subprocess
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from scipy import stats

ROOT = Path(__file__).resolve().parent.parent
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="Node.js is not installed")


def run(df, tmp_path, *target):
    f = tmp_path / "t.csv"
    df.to_csv(f, index=False)
    r = subprocess.run(["node", str(ROOT / "tools" / "discover.js"), str(f), *target], capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)


@pytest.fixture
def staff():
    g = np.random.default_rng(1)
    n = 600
    dept = g.choice(["IT", "HR", "Sales"], n)
    exp = g.integers(0, 25, n)
    sal = 20000 + 2500 * exp + np.where(dept == "IT", 15000, 0) + g.normal(0, 9000, n)
    left = np.where(g.random(n) < np.where(exp < 4, 0.45, 0.1), "Yes", "No")
    df = pd.DataFrame({"dept": dept, "experience": exp, "salary": sal.round(), "shoe_size": g.integers(5, 12, n), "left": left})
    df.loc[g.random(n) < 0.05, "salary"] = np.nan
    return df


def test_same_numbers_as_scipy(staff, tmp_path):
    x = run(staff, tmp_path, "salary")
    w = {q["x"]: q for q in x["why"]}
    d = staff.dropna()
    r, p = stats.spearmanr(d.experience, d.salary)
    assert w["experience"]["r"] == pytest.approx(r, abs=2e-3) and w["experience"]["p"] < 1e-6
    H, p = stats.kruskal(*[v.values for _, v in d.groupby("dept").salary])
    assert w["dept"]["H"] == pytest.approx(H, rel=1e-6) and w["dept"]["p"] == pytest.approx(p, rel=1e-6)
    y = run(staff, tmp_path, "left")
    ct = pd.crosstab(staff.left, pd.Series(np.where(staff.dept == "IT", "a", "b")))
    s2 = staff.assign(half=np.where(staff.experience < 4, "new", "old"))
    z = run(s2, tmp_path, "left")
    c2, p, *_ = stats.chi2_contingency(pd.crosstab(s2.left, s2.half), correction=False)
    h = next(q for q in z["why"] if q["x"] == "half")
    assert h["x2"] == pytest.approx(c2, rel=1e-9) and h["p"] == pytest.approx(p, rel=1e-4)
    assert y["why"][0]["x"] == "experience" and ct.shape == (2, 2)


def test_finds_the_outcome_column_and_ignores_noise(staff, tmp_path):
    x = run(staff, tmp_path)
    assert x["target"] == "left"
    assert "shoe_size" not in [q["x"] for q in x["why"]]


def test_random_tables_give_almost_nothing(tmp_path):
    g, found, tests = np.random.default_rng(3), 0, 0
    for _ in range(25):
        df = pd.DataFrame({f"n{i}": g.normal(size=150).round(3) for i in range(5)} | {f"c{i}": g.choice(list("abcd"), 150) for i in range(4)})
        x = run(df, tmp_path)
        found += len(x["rest"])
        tests += x["tests"]
    assert tests == 25 * 36 and found <= 4


def test_reversed_inside_groups(tmp_path):
    g = np.random.default_rng(5)
    k = np.repeat([0, 1, 2], 120)
    a = g.normal(size=360) + 4 * k
    b = 0.8 * (a - 4 * k) - 3 * k + g.normal(0, 0.5, 360)
    x = run(pd.DataFrame({"a": a.round(3), "b": b.round(3), "team": np.array(["x", "y", "z"])[k]}), tmp_path)
    v = x["rev"][0]
    assert v["c"] == "team" and v["r"] < -0.3 and v["w"] > 0.5
    size = g.uniform(1, 5, 1500)
    good = g.random(1500) < 1 / (1 + np.exp(2 * (size - 3)))  # good quality is mostly small
    price = 1000 * size + 600 * good + g.normal(0, 200, 1500)
    v = run(pd.DataFrame({"price": price.round(), "size": size.round(2), "quality": np.where(good, "good", "poor")}), tmp_path)["rev"][0]
    assert (v["b"], v["a"], v["c"], v["hi"]) == ("price", "quality", "size", "poor") and v["raw"] > 0 and v["adj"] == pytest.approx(-600, rel=0.2)


def test_parts_and_copies_are_not_findings(tmp_path):
    g = np.random.default_rng(7)
    fare = g.uniform(5, 60, 300)
    city = g.choice(["Surat", "Rajkot", "Anand"], 300)
    df = pd.DataFrame({"fare": fare.round(2), "total": (fare + g.uniform(1, 5, 300)).round(2), "city": city, "region": pd.Series(city).map({"Surat": "South", "Rajkot": "West", "Anand": "West"})})
    x = run(df, tmp_path)
    pairs = {frozenset((s["a"], s["b"])) for s in x["same"]}
    assert {frozenset(("fare", "total")), frozenset(("city", "region"))} <= pairs and not x["why"] and not x["rest"]
