"""Run:  pip install pytest   then   pytest -q   (from the project root)"""
import functools, http.server, io, json, sqlite3, threading
import numpy as np, pandas as pd, pytest
from fastapi.testclient import TestClient
import main


@pytest.fixture(autouse=True)
def _fresh_throttle():
    main.THROTTLE.fails.clear()
    yield
    main.THROTTLE.fails.clear()


@pytest.fixture()
def c(monkeypatch):
    monkeypatch.delenv("DATAWISE_PASSWORD", raising=False)
    return TestClient(main.app)


def make_rows():
    rng = np.random.default_rng(1)
    rows = []
    for i, d in enumerate(pd.date_range("2022-01-01", periods=48, freq="MS")):
        for city in ["Surat", "Rajkot", "Vadodara"]:
            sales = 20000 + i * 400 + (12000 if d.month >= 10 else 0) + {"Surat": 8000, "Rajkot": 0, "Vadodara": -4000}[city] + rng.normal(0, 2500)
            rows.append({"Order Date": d.strftime("%d/%m/%Y"), "City": city, "Product": "Phone" if (i + len(city)) % 2 else "Laptop",
                         "Sales": f"₹{sales:,.2f}", "Profit": round(sales * 0.18 + rng.normal(0, 300), 2), "Qty": int(rng.integers(1, 6))})
    return list(rows[0].keys()), rows


@pytest.fixture()
def did(c):
    cols, rows = make_rows()
    r = c.post("/api/dataset", json={"columns": cols, "rows": rows})
    assert r.status_code == 200
    return r.json()["id"]


def test_health_and_type_detection(c):
    cols, rows = make_rows()
    j = c.post("/api/dataset", json={"columns": cols, "rows": rows}).json()
    kinds = {x["name"]: x["kind"] for x in j["columns"]}
    assert kinds == {"Order Date": "date", "City": "text", "Product": "text", "Sales": "num", "Profit": "num", "Qty": "num"}
    assert c.get("/api/health").json()["ok"] is True


def test_iso_and_day_first_dates_are_detected(c):
    iso = [{"d": f"2025-01-{day:02d}", "v": day} for day in range(1, 29)]          # day > 12 must work too
    dmy = [{"d": f"{day:02d}/03/2025", "v": day} for day in range(1, 29)]
    for rows in (iso, dmy):
        kinds = {x["name"]: x["kind"] for x in c.post("/api/dataset", json={"columns": ["d", "v"], "rows": rows}).json()["columns"]}
        assert kinds == {"d": "date", "v": "num"}


def test_pivot_filter_and_errors(c, did):
    j = c.post("/api/pivot", json={"id": did, "index": "City", "columns": "Product", "values": "Sales", "agg": "sum"}).json()
    assert j["columns"][0] == "City" and j["rows"][-1][0] == "Total"
    f = c.post("/api/pivot", json={"id": did, "index": "City", "values": "Sales", "agg": "mean", "filters": [{"col": "Product", "op": "==", "value": "Phone"}]}).json()
    assert 0 < f["n"] < 144
    assert c.post("/api/pivot", json={"id": did, "index": "City", "values": "City"}).status_code == 400
    assert c.post("/api/pivot", json={"id": did, "index": "City", "values": "Sales", "filters": [{"col": "City", "op": "==", "value": "zzz"}]}).status_code == 400
    assert c.post("/api/pivot", json={"id": "nope", "index": "a", "values": "b"}).status_code == 404


@pytest.mark.parametrize("body,ok", [
    ({"test": "corr", "a": "Sales", "b": "Profit"}, True), ({"test": "ttest", "a": "Sales", "b": "Product"}, False),
    ({"test": "anova", "a": "Sales", "b": "City"}, True), ({"test": "chi2", "a": "City", "b": "Product"}, True),
    ({"test": "normality", "a": "Sales"}, True), ({"test": "ttest", "a": "Sales", "b": "City"}, False)])
def test_stat_tests(c, did, body, ok):
    r = c.post("/api/stats", json={"id": did, **body})
    if ok:
        j = r.json(); assert r.status_code == 200 and 0 <= j["p"] <= 1 and isinstance(j["details"], list)
    else:
        assert r.status_code in (200, 400)


def test_ttest_two_groups_and_correlation_is_strong(c, did):
    j = c.post("/api/stats", json={"id": did, "test": "corr", "a": "Sales", "b": "Profit"}).json()
    assert j["stat"] > 0.9 and j["p"] < 0.001
    two = c.post("/api/stats", json={"id": did, "test": "ttest", "a": "Sales", "b": "City", "filters": [{"col": "City", "op": "!=", "value": "Vadodara"}]}).json()
    assert {d["key"] for d in two["details"]} >= {"mean", "mean_diff", "diff_ci95_low"}
    assert two["p"] < 0.05  # Surat clearly sells more than Rajkot in this data


def test_forecast_interval_and_validation(c, did):
    j = c.post("/api/forecast", json={"id": did, "date": "Order Date", "value": "Sales", "periods": 6, "freq": "M"}).json()
    f = j["forecast"]
    assert len(f["y"]) == 6 and all(lo <= y <= hi for lo, y, hi in zip(f["lo"], f["y"], f["hi"]))
    assert c.post("/api/forecast", json={"id": did, "date": "Order Date", "value": "Sales", "periods": 4, "freq": "Q"}).status_code == 200
    assert c.post("/api/forecast", json={"id": did, "date": "City", "value": "Sales"}).status_code == 400


def test_sql_is_read_only(c, did):
    r = c.post("/api/sql", json={"id": did, "query": "SELECT City, SUM(Sales) AS t FROM data GROUP BY City ORDER BY t DESC"})
    assert r.status_code == 200 and r.json()["rows"][0][0] == "Surat"
    for bad in ["DROP TABLE data", "SELECT 1; DELETE FROM data", "SELECT * FROM missing"]:
        assert c.post("/api/sql", json={"id": did, "query": bad}).status_code == 400


def test_upload_and_merge(c, did):
    reg = pd.DataFrame({"City": ["Surat", "Rajkot", "Ahmedabad"], "Region": ["South", "Saurashtra", "Central"]})
    rid = c.post("/api/upload", files={"file": ("r.csv", reg.to_csv(index=False).encode(), "text/csv")}).json()["id"]
    m = c.post("/api/merge", json={"left_id": did, "right_id": rid, "left_on": "City", "right_on": "City", "how": "left"}).json()
    assert m["rows"] == 144 and m["only_left"] == 48 and "Region" in [x["name"] for x in m["columns"]]
    buf = io.BytesIO(); reg.to_excel(buf, index=False)
    assert c.post("/api/upload", files={"file": ("r.xlsx", buf.getvalue(), "application/octet-stream")}).status_code == 200
    assert len(c.get(f"/api/dataset/{m['id']}/rows").json()["rows"]) == 144


def test_gujarati_error_messages(c, did):
    r = c.post("/api/stats", json={"id": did, "test": "ttest", "a": "Sales", "b": "City"}, headers={"X-Lang": "gu"})
    assert r.status_code == 400 and "groups" in r.json()["detail"] and "જોઈએ" in r.json()["detail"]
    assert "Dataset" in c.post("/api/pivot", json={"id": "x", "index": "a", "values": "b"}).json()["detail"]


# ---------------- import from link / API
@pytest.fixture()
def web(tmp_path, monkeypatch):
    df = pd.DataFrame({"City": ["Surat", "Rajkot", "Surat"], "Sales": [100, 250, 300], "Date": ["2025-01-05", "2025-02-05", "2025-03-05"]})
    df.to_csv(tmp_path / "d.csv", index=False)
    json.dump({"status": "ok", "data": {"items": df.to_dict("records")}}, open(tmp_path / "d.json", "w"))
    (tmp_path / "page.html").write_text("<html>hi</html>")

    class H(http.server.SimpleHTTPRequestHandler):
        def do_GET(self):
            if self.path == "/secure":
                if self.headers.get("X-API-Key") != "k1":
                    self.send_response(401); self.end_headers(); return
                self.path = "/d.json"
            if self.path == "/redir":
                self.send_response(302); self.send_header("Location", "/d.csv"); self.end_headers(); return
            return super().do_GET()
        def log_message(self, *a): pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(H, directory=str(tmp_path)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setattr(main, "ALLOW_PRIVATE", True)
    yield f"http://127.0.0.1:{srv.server_address[1]}"
    srv.shutdown()


def test_import_url_variants(c, web):
    ok = lambda u, **k: c.post("/api/import-url", json={"url": web + u, **k})
    assert ok("/d.csv").json()["rows"] == 3
    assert ok("/d.json").json()["rows"] == 3 and ok("/d.json", json_path="data.items").json()["rows"] == 3
    assert ok("/redir").status_code == 200
    assert ok("/secure").status_code == 400
    assert ok("/secure", header_name="X-API-Key", header_value="k1").status_code == 200
    assert ok("/page.html").status_code == 400 and ok("/missing.csv").status_code == 400
    assert ok("/d.json", json_path="data.nope").status_code == 400


def test_import_url_blocks_private_addresses(c, monkeypatch):
    monkeypatch.setattr(main, "ALLOW_PRIVATE", False)
    for u in ["http://127.0.0.1:8000/x.csv", "http://169.254.169.254/latest/meta-data/", "ftp://x.com/a.csv", "not a url"]:
        assert c.post("/api/import-url", json={"url": u}).status_code == 400


def test_google_sheet_link_is_converted():
    assert main.google_sheet_csv("https://docs.google.com/spreadsheets/d/AbC-1/edit#gid=456").endswith("/export?format=csv&gid=456")


# ---------------- database import
def test_import_db(c, tmp_path, monkeypatch):
    path = tmp_path / "t.db"; con = sqlite3.connect(path)
    con.execute("create table orders(city text, sales real)"); con.executemany("insert into orders values(?,?)", [("Surat", 10), ("Rajkot", 20)]); con.commit(); con.close()
    monkeypatch.setitem(main.DB_SCHEMES, "sqlite", "sqlite")
    r = c.post("/api/import-db", json={"dialect": "sqlite", "database": str(path), "query": "SELECT * FROM orders"})
    assert r.status_code == 200 and r.json()["rows"] == 2
    assert c.post("/api/import-db", json={"dialect": "sqlite", "database": str(path), "query": "DELETE FROM orders"}).status_code == 400
    assert c.post("/api/import-db", json={"dialect": "oracle", "database": "x", "query": "SELECT 1"}).status_code == 400
    monkeypatch.setenv("DISABLE_DB_IMPORT", "1")
    assert c.post("/api/import-db", json={"dialect": "sqlite", "database": str(path), "query": "SELECT 1"}).status_code == 403


def test_db_blocks_private_hosts(c, monkeypatch):
    monkeypatch.setattr(main, "ALLOW_PRIVATE", False)
    r = c.post("/api/import-db", json={"dialect": "postgresql", "host": "127.0.0.1", "database": "x", "user": "u", "password": "secretpw", "query": "SELECT 1"})
    assert r.status_code == 400 and "secretpw" not in r.text


# ---------------- login
def test_login_protects_the_api(monkeypatch):
    monkeypatch.setenv("DATAWISE_PASSWORD", "open-sesame")
    c = TestClient(main.app)
    assert c.get("/api/health").json()["auth_required"] is True
    assert c.post("/api/dataset", json={"columns": ["a"], "rows": [{"a": 1}]}).status_code == 401
    assert c.post("/api/login", json={"password": "wrong"}).status_code == 401
    tok = c.post("/api/login", json={"password": "open-sesame"}).json()["token"]
    h = {"Authorization": f"Bearer {tok}"}
    assert c.post("/api/dataset", json={"columns": ["a"], "rows": [{"a": 1}]}, headers=h).status_code == 200
    assert c.post("/api/dataset", json={"columns": ["a"], "rows": [{"a": 1}]}, headers={"Authorization": "Bearer 1.abc"}).status_code == 401
    assert "ખોટો" in c.post("/api/login", json={"password": "wrong"}, headers={"X-Lang": "gu"}).json()["detail"]


def test_login_is_throttled(monkeypatch):
    monkeypatch.setenv("DATAWISE_PASSWORD", "open-sesame")
    monkeypatch.setattr(main.time, "sleep", lambda s: None)
    c = TestClient(main.app)
    codes = [c.post("/api/login", json={"password": "bad"}).status_code for _ in range(7)]
    assert codes[:5] == [401] * 5 and codes[5:] == [429, 429]
    assert "ખોટા પ્રયત્નો" in c.post("/api/login", json={"password": "bad"}, headers={"X-Lang": "gu"}).json()["detail"]


def test_every_error_message_has_a_gujarati_version():
    """Every message the API can raise must have a Gujarati translation."""
    import re
    src = open(main.__file__, encoding="utf-8").read()
    msgs = set(re.findall(r'HTTPException\(\d+, f?"((?:[^"\\]|\\.)*)"\)', src))
    assert msgs
    tok = main.LANG.set("gu")
    try:
        missing = [m for m in msgs if main.translate(re.sub(r"\{[^}]*\}", "7", m)) == re.sub(r"\{[^}]*\}", "7", m)]
    finally:
        main.LANG.reset(tok)
    assert not missing, missing


def test_leading_zeros_are_kept():
    import pandas as pd
    import main
    raw = b"pin,qty\n001234,5\n009999,7\n"
    df = main.coerce(main.read_table(pd.read_csv, raw))
    assert list(df["pin"]) == ["001234", "009999"]
    assert list(df["qty"]) == [5, 7]


def test_sql_runaway_query_is_stopped(c, did, monkeypatch):
    monkeypatch.setattr(main, "SQL_SECONDS", 0.3)
    r = c.post("/api/sql", json={"id": did, "query": "WITH RECURSIVE t(n) AS (SELECT 1 UNION ALL SELECT n + 1 FROM t) SELECT COUNT(*) FROM t"})
    assert r.status_code == 400 and "stopped" in r.json()["detail"]


def test_forecast_leaves_out_an_unfinished_month(c):
    days = pd.date_range("2024-01-01", "2025-06-12")
    rows = [{"Date": d.strftime("%Y-%m-%d"), "Sales": 100} for d in days]
    did = c.post("/api/dataset", json={"columns": ["Date", "Sales"], "rows": rows}).json()["id"]
    j = c.post("/api/forecast", json={"id": did, "date": "Date", "value": "Sales", "periods": 2, "freq": "M"}).json()
    assert j["dropped"] == "2025-06" and j["periods_history"] == 17 and j["forecast"]["x"][0] == "2025-06-01"
    assert min(j["forecast"]["y"]) > 2500


def test_page_has_one_closing_tag_each():
    """Live-preview tools insert a <script> before the first </body>; inside a JS string that would break the page."""
    from pathlib import Path
    html = (Path(__file__).resolve().parent.parent / "frontend" / "index.html").read_text(encoding="utf-8").lower()
    assert all(html.count(t) == 1 for t in ("</head>", "</body>", "</html>"))
