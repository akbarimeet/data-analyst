"""Data Analyst - FastAPI backend (pandas + SciPy + statsmodels).

Run:  uvicorn main:app --reload      then open http://localhost:8000
"""
import hashlib, hmac, io, ipaddress, json, os, re, socket, sqlite3, time, urllib.parse, uuid, warnings
from contextvars import ContextVar
from collections import OrderedDict
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from scipy import stats

import security

warnings.filterwarnings("ignore")
MAX_MB, MAX_DATASETS, MAX_ROWS_OUT = 50, 20, 200_000
SQL_SECONDS = 10
LANG: ContextVar[str] = ContextVar("lang", default="en")
THROTTLE = security.Throttle(limit=5, window=300)  # 5 wrong passwords -> locked for 5 minutes


def _client_ip(request: Request) -> str:  # last X-Forwarded-For entry = the one the host's proxy added
    xff = request.headers.get("x-forwarded-for", "")
    return xff.split(",")[-1].strip() if xff else (request.client.host if request.client else "?")


# ---------------------------------------------------------------- optional login (set DATAWISE_PASSWORD to turn it on)
def _secret() -> bytes:
    return (os.getenv("DATAWISE_SECRET") or os.getenv("DATAWISE_PASSWORD") or "").encode()


def make_token() -> str:
    exp = str(int(time.time()) + 12 * 3600)
    return f"{exp}.{hmac.new(_secret(), exp.encode(), hashlib.sha256).hexdigest()}"


def token_ok(tok: str) -> bool:
    try:
        exp, sig = tok.split(".")
        good = hmac.new(_secret(), exp.encode(), hashlib.sha256).hexdigest()
        return hmac.compare_digest(sig, good) and int(exp) > time.time()
    except Exception:
        return False


def auth(request: Request):
    if not os.getenv("DATAWISE_PASSWORD"):
        return
    path = request.url.path
    if not path.startswith("/api/") or path in ("/api/health", "/api/login"):
        return
    h = request.headers.get("authorization", "")
    if not (h.startswith("Bearer ") and token_ok(h[7:])):
        raise HTTPException(401, "Login required.")


app = FastAPI(title="Data Analyst API", version="2.0.0", dependencies=[Depends(auth)])

# Gujarati versions of the error messages (the UI sends X-Lang: gu)
GU = [
    (r"Dataset not found.*", "Dataset મળ્યો નથી - data ફરીથી મોકલો."),
    (r"'(.+)' is numeric - enter a number\.", "'\\1' numeric છે - number લખો."),
    (r"'(.+)' is a date - use YYYY-MM-DD\.", "'\\1' date છે - YYYY-MM-DD લખો."),
    (r"Operator '(.+)' is not supported for '(.+)'\.", "'\\2' માટે operator '\\1' ચાલતો નથી."),
    (r"No rows left after the filter\.", "Filter પછી કોઈ row બાકી નથી."),
    (r"Column '(.+)' not found\.", "Column '\\1' મળ્યો નથી."),
    (r"'(.+)' must be a numeric column\.", "'\\1' numeric column હોવો જોઈએ."),
    (r"No rows received\.", "કોઈ row મળી નથી."),
    (r"File is larger than (\d+) MB\.", "File \\1 MB થી મોટી છે."),
    (r"Could not read the file: (.*)", "File વાંચી શકાઈ નથી: \\1"),
    (r"The file has no data\.", "File માં data નથી."),
    (r"Unknown aggregation\.", "Aggregation ખોટું છે."),
    (r"'(.+)' must be numeric for (.+)\.", "'\\1' ને \\2 માટે numeric હોવો જોઈએ."),
    (r"Need at least 3 values\.", "ઓછામાં ઓછી 3 values જોઈએ."),
    (r"Select variable B as well\.", "Variable B પણ પસંદ કરો."),
    (r"Need at least 3 complete pairs\.", "ઓછામાં ઓછી 3 પૂરી જોડી જોઈએ."),
    (r"t-test needs exactly 2 groups in '(.+)' \(found (\d+)\)\..*", "t-test માટે '\\1' માં બરાબર 2 groups જોઈએ (મળ્યા \\2). 3+ માટે ANOVA વાપરો અથવા પહેલા filter કરો."),
    (r"ANOVA needs 3\+ groups in '(.+)' \(found (\d+)\)\..*", "ANOVA માટે '\\1' માં 3+ groups જોઈએ (મળ્યા \\2). 2 માટે t-test વાપરો."),
    (r"Each variable needs at least 2 categories\.", "દરેક variable માં ઓછામાં ઓછી 2 categories જોઈએ."),
    (r"Unknown test\.", "Test ખોટો છે."),
    (r"freq must be D/W/M/Q and periods 1-60\.", "freq D/W/M/Q અને periods 1-60 હોવા જોઈએ."),
    (r"Choose a valid date column and numeric value column\.", "સાચો date column અને numeric value column પસંદ કરો."),
    (r"Need at least 6 periods of history \(found (\d+)\)\.", "ઓછામાં ઓછા 6 periods નો history જોઈએ (મળ્યા \\1)."),
    (r"Only a single SELECT query is allowed\..*", "ફક્ત એક SELECT query ચાલે છે. Table નું નામ: data"),
    (r"The query took longer than (\d+) seconds and was stopped\.", "Query \\1 seconds થી વધુ ચાલી એટલે અટકાવી."),
    (r"SQL error: (.*)", "SQL ભૂલ: \\1"),
    (r"Unknown join type\.", "Join type ખોટો છે."),
    (r"No matching rows - check the key columns\.", "કોઈ row મેળ ખાતી નથી - key columns તપાસો."),
    (r"Enter a valid http\(s\) link\.", "સાચી http(s) link લખો."),
    (r"Could not resolve that address\.", "આ address મળ્યું નથી."),
    (r"Private / local addresses are blocked for safety\.", "સલામતી માટે private / local addresses બંધ છે."),
    (r"Invalid header name\.", "Header નું નામ ખોટું છે."),
    (r"Data is larger than (\d+) MB\.", "Data \\1 MB થી મોટો છે."),
    (r"The server answered (\d+) - check the link / permissions / API key\.", "Server એ \\1 જવાબ આપ્યો - link / permission / API key તપાસો."),
    (r"Too many redirects\.", "ઘણા બધા redirects."),
    (r"Could not download: (.*)", "Download થયું નથી: \\1"),
    (r"That link returned a web page, not data\..*", "આ link web page આપે છે, data નહીં. Google Sheet માટે Share → 'Anyone with the link' કરો."),
    (r"JSON path not found: (.*)", "JSON path મળ્યો નથી: \\1"),
    (r"Could not read the data: (.*)", "Data વાંચી શકાયો નથી: \\1"),
    (r"The link returned no rows\.", "Link માંથી કોઈ row મળી નથી."),
    (r"Login required\.", "Login જરૂરી છે."),
    (r"Wrong password\.", "Password ખોટો છે."),
    (r"Too many wrong attempts\. Try again in a few minutes\.", "ઘણા ખોટા પ્રયત્નો થયા. થોડી મિનિટ પછી ફરી પ્રયત્ન કરો."),
    (r"Database type must be PostgreSQL or MySQL\.", "Database PostgreSQL કે MySQL હોવો જોઈએ."),
    (r"Database import is disabled on this server\.", "આ server પર database import બંધ છે."),
    (r"Could not connect or run the query: (.*)", "Connect થઈ શક્યું નથી અથવા query ચાલી નથી: \\1"),
    (r"The query returned no rows\.", "Query એ કોઈ row આપી નથી."),
]


def translate(msg: str) -> str:
    if LANG.get() != "gu":
        return msg
    for pat, gu in GU:
        m = re.fullmatch(pat, msg, re.S)
        if m:
            return m.expand(gu)
    return msg


@app.middleware("http")
async def lang_middleware(request: Request, call_next):
    LANG.set("gu" if request.headers.get("x-lang") == "gu" else "en")
    return await call_next(request)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    detail = translate(exc.detail) if isinstance(exc.detail, str) else exc.detail
    return JSONResponse({"detail": detail}, status_code=exc.status_code)
STORE: "OrderedDict[str, pd.DataFrame]" = OrderedDict()  # in-memory, newest 20 datasets


# ---------------------------------------------------------------- helpers
def put(df: pd.DataFrame) -> str:
    did = uuid.uuid4().hex[:12]
    STORE[did] = df
    while len(STORE) > MAX_DATASETS:
        STORE.popitem(last=False)
    return did


def get(did: str) -> pd.DataFrame:
    if did not in STORE:
        raise HTTPException(404, "Dataset not found - send the data again.")
    return STORE[did]


def kind_of(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "text"
    if pd.api.types.is_numeric_dtype(s):
        return "num"
    return "date" if pd.api.types.is_datetime64_any_dtype(s) else "text"


def parse_dates(txt: pd.Series) -> pd.Series:
    """ISO dates (2025-01-17) first; otherwise day-first (17/01/2025), which is the usual format in India."""
    iso = pd.to_datetime(txt, errors="coerce", format="ISO8601")
    if iso.notna().sum() >= 0.8 * txt.notna().sum():
        return iso
    return pd.to_datetime(txt, errors="coerce", dayfirst=True)


def has_leading_zero(s: pd.Series) -> bool:
    """True for codes like 001234 (pincode, account no.) that must stay text."""
    return bool(s.dropna().astype(str).str.fullmatch(r"\s*0\d+\s*").any())


def read_table(reader, raw: bytes, **kw) -> pd.DataFrame:
    """Read CSV/Excel, keeping the original text of columns with leading zeros."""
    df = reader(io.BytesIO(raw), **kw)
    text = reader(io.BytesIO(raw), dtype=str, **kw)
    for i in range(df.shape[1]):
        if has_leading_zero(text.iloc[:, i]):
            df.isetitem(i, text.iloc[:, i])
    return df


def coerce(df: pd.DataFrame) -> pd.DataFrame:
    """Turn text columns into numbers / dates when most values parse."""
    df = df.copy()
    df.columns = [str(c).strip() or f"col_{i}" for i, c in enumerate(df.columns)]
    for c in df.columns:
        s = df[c]
        if kind_of(s) != "text" or pd.api.types.is_bool_dtype(s):
            continue
        s = s.replace(r"^\s*$", np.nan, regex=True)
        ok = s.notna()
        if not ok.any():
            continue
        if has_leading_zero(s):
            continue
        txt = s.astype(str)
        num = pd.to_numeric(txt.str.replace(r"[₹$€£,%\s]", "", regex=True), errors="coerce")
        if num.notna().sum() >= 0.8 * ok.sum():
            df[c] = num.where(ok)
            continue
        dt = parse_dates(txt.where(ok))
        df[c] = dt if dt.notna().sum() >= 0.8 * ok.sum() else s
    return df


def records(df: pd.DataFrame, limit: int | None = None) -> list:
    d = (df if limit is None else df.head(limit)).copy()
    for c in d.columns:
        if pd.api.types.is_datetime64_any_dtype(d[c]):
            d[c] = d[c].dt.strftime("%Y-%m-%d")
    return json.loads(d.to_json(orient="records"))


def profile(df: pd.DataFrame) -> dict:
    cols = [{"name": c, "kind": kind_of(df[c]), "missing": int(df[c].isna().sum()),
             "unique": int(df[c].nunique(dropna=True))} for c in df.columns]
    return {"rows": int(len(df)), "cols": len(df.columns), "duplicates": int(df.duplicated().sum()), "columns": cols}


def fl(x):
    x = float(x)
    return None if (np.isnan(x) or np.isinf(x)) else round(x, 6)


class Flt(BaseModel):
    col: str
    op: str = "=="
    value: str = ""


def view(did: str, filters: list[Flt] | None = None) -> pd.DataFrame:
    df = get(did)
    for f in filters or []:
        if f.col not in df.columns or f.value == "":
            continue
        s, v = df[f.col], f.value
        if kind_of(s) == "num":
            try:
                x = float(v)
            except ValueError:
                raise HTTPException(400, f"'{f.col}' is numeric - enter a number.")
            m = {"==": s == x, "!=": s != x, ">": s > x, "<": s < x, ">=": s >= x, "<=": s <= x}.get(f.op)
        elif kind_of(s) == "date":
            x = pd.to_datetime(v, errors="coerce")
            if pd.isna(x):
                raise HTTPException(400, f"'{f.col}' is a date - use YYYY-MM-DD.")
            m = {"==": s == x, "!=": s != x, ">": s > x, "<": s < x, ">=": s >= x, "<=": s <= x}.get(f.op)
        else:
            t, w = s.astype(str).str.lower(), v.lower()
            m = {"==": t == w, "!=": t != w, "contains": t.str.contains(re.escape(w))}.get(f.op)
        if m is None:
            raise HTTPException(400, f"Operator '{f.op}' is not supported for '{f.col}'.")
        df = df[m.fillna(False)]
    if df.empty:
        raise HTTPException(400, "No rows left after the filter.")
    return df


def need(df, *cols):
    for c in cols:
        if c not in df.columns:
            raise HTTPException(400, f"Column '{c}' not found.")


def numeric(df, col):
    need(df, col)
    if kind_of(df[col]) != "num":
        raise HTTPException(400, f"'{col}' must be a numeric column.")
    return df[col].dropna().astype(float)


# ---------------------------------------------------------------- data in / out
class DataIn(BaseModel):
    columns: list[str]
    rows: list[dict]


@app.get("/api/health")
def health():
    return {"ok": True, "version": app.version, "pandas": pd.__version__, "datasets": len(STORE),
            "auth_required": bool(os.getenv("DATAWISE_PASSWORD"))}


class LoginIn(BaseModel):
    password: str


@app.post("/api/login")
def login(b: LoginIn, request: Request):
    pw = os.getenv("DATAWISE_PASSWORD")
    if not pw:
        return {"token": ""}
    ip = _client_ip(request)
    if THROTTLE.blocked(ip):
        raise HTTPException(429, "Too many wrong attempts. Try again in a few minutes.")
    if not hmac.compare_digest(b.password.encode(), pw.encode()):
        THROTTLE.fail(ip)
        time.sleep(0.6)  # slows down password guessing
        raise HTTPException(401, "Wrong password.")
    THROTTLE.reset(ip)
    return {"token": make_token()}


@app.post("/api/dataset")
def create_dataset(d: DataIn):
    if not d.rows:
        raise HTTPException(400, "No rows received.")
    df = coerce(pd.DataFrame(d.rows, columns=d.columns))
    return {"id": put(df), **profile(df)}


@app.post("/api/upload")
async def upload(file: UploadFile = File(...)):
    raw = await file.read()
    if len(raw) > MAX_MB * 1024 * 1024:
        raise HTTPException(413, f"File is larger than {MAX_MB} MB.")
    name = (file.filename or "").lower()
    try:
        if name.endswith((".xlsx", ".xls")):
            df = read_table(pd.read_excel, raw)
        else:
            df = read_table(pd.read_csv, raw, sep=None, engine="python", encoding_errors="replace")
    except Exception as e:
        raise HTTPException(400, f"Could not read the file: {str(e)[:120]}")
    if df.empty:
        raise HTTPException(400, "The file has no data.")
    df = coerce(df)
    return {"id": put(df), "filename": file.filename, **profile(df)}


@app.get("/api/dataset/{did}/rows")
def dataset_rows(did: str):
    df = get(did)
    return {"columns": list(df.columns), "rows": records(df, MAX_ROWS_OUT)}


# ---------------------------------------------------------------- pivot
class PivotIn(BaseModel):
    id: str
    index: str
    columns: str | None = None
    values: str
    agg: str = "sum"
    filters: list[Flt] = []


@app.post("/api/pivot")
def pivot(p: PivotIn):
    df = view(p.id, p.filters)
    need(df, p.index, p.values)
    if p.agg not in {"sum", "mean", "count", "median", "min", "max"}:
        raise HTTPException(400, "Unknown aggregation.")
    if p.agg != "count" and kind_of(df[p.values]) != "num":
        raise HTTPException(400, f"'{p.values}' must be numeric for {p.agg}.")
    cols = p.columns if p.columns and p.columns != p.index else None
    if cols:
        need(df, cols)
    pt = pd.pivot_table(df, index=p.index, columns=cols, values=p.values, aggfunc=p.agg,
                        margins=p.agg in {"sum", "count"}, margins_name="Total", fill_value=0)
    if "Total" in pt.index:
        total, body = pt.loc[["Total"]], pt.drop("Total")
        key = "Total" if "Total" in pt.columns else pt.columns[0]
        pt = pd.concat([body.sort_values(key, ascending=False).head(200), total])
    else:
        pt = pt.sort_values(pt.columns[0], ascending=False).head(200)
    pt = pt.round(2)
    return {"columns": [p.index] + [str(c) for c in pt.columns],
            "rows": [[str(i)] + [fl(v) for v in r] for i, r in zip(pt.index, pt.values.tolist())],
            "n": int(len(df))}


# ---------------------------------------------------------------- statistical tests
class StatIn(BaseModel):
    id: str
    test: str
    a: str
    b: str | None = None
    filters: list[Flt] = []


def details_list(d):
    out = []
    for k, v in (d or {}).items():
        m = re.match(r"^(mean|n) (.+)$", k)
        out.append({"key": m.group(1), "group": m.group(2), "value": v} if m else {"key": k.split(" (")[0], "value": v})
    return out


@app.post("/api/stats")
def stat_test(p: StatIn):
    out = _stat_core(p)
    out["details"] = details_list(out.get("details"))
    return out


def _stat_core(p: StatIn):
    df = view(p.id, p.filters)
    t = p.test
    if t == "normality":
        x = numeric(df, p.a)
        if len(x) < 3:
            raise HTTPException(400, "Need at least 3 values.")
        w, pv = stats.shapiro(x.sample(min(len(x), 5000), random_state=1))
        return {"test": t, "stat": fl(w), "p": fl(pv), "n": int(len(x)), "effect": None,
                "details": {"skewness": fl(stats.skew(x)), "kurtosis": fl(stats.kurtosis(x))}}
    if not p.b:
        raise HTTPException(400, "Select variable B as well.")
    need(df, p.a, p.b)
    if t == "corr":
        d = df[[p.a, p.b]].dropna()
        numeric(d, p.a), numeric(d, p.b)
        if len(d) < 3:
            raise HTTPException(400, "Need at least 3 complete pairs.")
        r, pv = stats.pearsonr(d[p.a], d[p.b])
        rho, pr = stats.spearmanr(d[p.a], d[p.b])
        lo, hi = (None, None)
        if len(d) > 3 and abs(r) < 1:
            z, se = np.arctanh(r), 1 / np.sqrt(len(d) - 3)
            lo, hi = np.tanh(z - 1.96 * se), np.tanh(z + 1.96 * se)
        return {"test": t, "stat": fl(r), "p": fl(pv), "n": int(len(d)), "effect": fl(r * r),
                "details": {"pearson_r": fl(r), "spearman_rho": fl(rho), "spearman_p": fl(pr),
                            "r_ci95_low": fl(lo) if lo is not None else None, "r_ci95_high": fl(hi) if hi is not None else None}}
    if t in {"ttest", "anova"}:
        d = df[[p.a, p.b]].dropna()
        numeric(d, p.a)
        groups = {str(k): g[p.a].astype(float).values for k, g in d.groupby(p.b) if len(g) >= 2}
        if t == "ttest":
            if len(groups) != 2:
                raise HTTPException(400, f"t-test needs exactly 2 groups in '{p.b}' (found {len(groups)}). Use ANOVA for 3+, or filter first.")
            (n1, a), (n2, b) = groups.items()
            tt, pv = stats.ttest_ind(a, b, equal_var=False)
            va, vb = a.var(ddof=1) / len(a), b.var(ddof=1) / len(b)
            dfw = (va + vb) ** 2 / (va ** 2 / (len(a) - 1) + vb ** 2 / (len(b) - 1))
            diff, se = a.mean() - b.mean(), np.sqrt(va + vb)
            tc = stats.t.ppf(0.975, dfw)
            sp = np.sqrt(((len(a) - 1) * a.var(ddof=1) + (len(b) - 1) * b.var(ddof=1)) / (len(a) + len(b) - 2))
            return {"test": t, "stat": fl(tt), "p": fl(pv), "n": int(len(a) + len(b)), "effect": fl(diff / sp) if sp else None,
                    "details": {f"mean {n1}": fl(a.mean()), f"mean {n2}": fl(b.mean()), f"n {n1}": len(a), f"n {n2}": len(b),
                                "mean_diff": fl(diff), "diff_ci95_low": fl(diff - tc * se), "diff_ci95_high": fl(diff + tc * se)}}
        if len(groups) < 3:
            raise HTTPException(400, f"ANOVA needs 3+ groups in '{p.b}' (found {len(groups)}). Use the t-test for 2.")
        F, pv = stats.f_oneway(*groups.values())
        allv = np.concatenate(list(groups.values()))
        ssb = sum(len(g) * (g.mean() - allv.mean()) ** 2 for g in groups.values())
        sst = ((allv - allv.mean()) ** 2).sum()
        H, pk = stats.kruskal(*groups.values())
        return {"test": t, "stat": fl(F), "p": fl(pv), "n": int(len(allv)), "effect": fl(ssb / sst) if sst else None,
                "details": {**{f"mean {k}": fl(v.mean()) for k, v in list(groups.items())[:8]},
                            "kruskal_p (no normality assumed)": fl(pk)}}
    if t == "chi2":
        d = df[[p.a, p.b]].dropna()
        ct = pd.crosstab(d[p.a], d[p.b])
        if ct.shape[0] < 2 or ct.shape[1] < 2:
            raise HTTPException(400, "Each variable needs at least 2 categories.")
        chi, pv, dof, exp = stats.chi2_contingency(ct)
        v = np.sqrt(chi / (ct.values.sum() * (min(ct.shape) - 1)))
        return {"test": t, "stat": fl(chi), "p": fl(pv), "n": int(ct.values.sum()), "effect": fl(v),
                "details": {"degrees_of_freedom": int(dof), "cells_with_expected_below_5": int((exp < 5).sum())}}
    raise HTTPException(400, "Unknown test.")


# ---------------------------------------------------------------- forecast (ETS + prediction interval)
class FcIn(BaseModel):
    id: str
    date: str
    value: str
    periods: int = 6
    freq: str = "M"
    filters: list[Flt] = []


@app.post("/api/forecast")
def forecast(p: FcIn):
    from statsmodels.tsa.exponential_smoothing.ets import ETSModel
    SP = {"M": 12, "Q": 4, "W": 52, "D": 7}
    if p.freq not in SP or not 1 <= p.periods <= 60:
        raise HTTPException(400, "freq must be D/W/M/Q and periods 1-60.")
    df = view(p.id, p.filters)
    need(df, p.date, p.value)
    d, v = pd.to_datetime(df[p.date], errors="coerce"), pd.to_numeric(df[p.value], errors="coerce")
    m = d.notna() & v.notna()
    if not m.any():
        raise HTTPException(400, "Choose a valid date column and numeric value column.")
    d, v, dropped = d[m], v[m], None
    if p.freq == "M":  # a last month that stops clearly earlier than the others would look like a crash
        ends = d.dt.day.groupby(d.dt.to_period("M")).max()
        if len(ends) > 3 and ends.iloc[-1] < ends.iloc[1:-1].median() - 4:
            dropped = str(ends.index[-1])
            keep = d.dt.to_period("M") < ends.index[-1]
            d, v = d[keep], v[keep]
    s = v.groupby(d.dt.to_period(p.freq)).sum().sort_index()
    s = s.reindex(pd.period_range(s.index.min(), s.index.max(), freq=p.freq)).interpolate(limit_direction="both")
    n, y, sp = len(s), s.values.astype(float), SP[p.freq]
    if n < 6:
        raise HTTPException(400, f"Need at least 6 periods of history (found {n}).")
    best = None
    for seas in ([None, "add"] if n >= 2 * sp + 2 and sp > 1 else [None]):
        try:
            res = ETSModel(s.astype(float), error="add", trend="add", damped_trend=True, seasonal=seas,
                           seasonal_periods=sp if seas else None).fit(disp=False)
            if best is None or res.aicc < best[0]:
                best = (res.aicc, seas, res)
        except Exception:
            pass
    if best:
        res, name = best[2], "ETS (damped trend" + (", seasonal)" if best[1] else ")")
        fr = res.get_prediction(start=n, end=n + p.periods - 1).summary_frame(alpha=0.05)
        mean, lo, hi, fitted = fr["mean"].values, fr["pi_lower"].values, fr["pi_upper"].values, np.asarray(res.fittedvalues)
    else:  # fallback: straight line
        x = np.arange(n)
        k, b = np.polyfit(x, y, 1)
        fitted, sd = k * x + b, np.std(y - (k * x + b), ddof=2)
        fx = np.arange(n, n + p.periods)
        mean = k * fx + b
        lo, hi, name = mean - 1.96 * sd, mean + 1.96 * sd, "Linear trend"
    if (y >= 0).all():
        mean, lo, hi = np.maximum(mean, 0), np.maximum(lo, 0), np.maximum(hi, 0)
    nz = y != 0
    mape = float(np.mean(np.abs((y - fitted)[nz] / y[nz])) * 100) if nz.any() else None
    fmt = lambda idx: idx.to_timestamp().strftime("%Y-%m-%d").tolist()
    fut = pd.period_range(s.index[-1] + 1, periods=p.periods, freq=p.freq)
    return {"model": name, "dropped": dropped, "periods_history": n, "mape": fl(mape) if mape is not None else None,
            "history": {"x": fmt(s.index), "y": [fl(a) for a in y]},
            "forecast": {"x": fmt(fut), "y": [fl(a) for a in mean], "lo": [fl(a) for a in lo], "hi": [fl(a) for a in hi]}}


# ---------------------------------------------------------------- SQL (read-only, on a private in-memory copy)
class SqlIn(BaseModel):
    id: str
    query: str


@app.post("/api/sql")
def run_sql(p: SqlIn):
    q = p.query.strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", q) or ";" in q:
        raise HTTPException(400, "Only a single SELECT query is allowed. The table is called: data")
    df = get(p.id).copy()
    for c in df.columns:
        if pd.api.types.is_datetime64_any_dtype(df[c]):
            df[c] = df[c].dt.strftime("%Y-%m-%d")
    con = sqlite3.connect(":memory:")
    try:
        df.to_sql("data", con, index=False)
        con.execute("PRAGMA query_only = ON")
        stop = time.monotonic() + SQL_SECONDS  # a runaway query (e.g. an endless WITH RECURSIVE) must not hang the server
        con.set_progress_handler(lambda: 1 if time.monotonic() > stop else 0, 10_000)
        out = pd.read_sql_query(q, con)
    except Exception as e:
        if "interrupted" in str(e):
            raise HTTPException(400, f"The query took longer than {SQL_SECONDS} seconds and was stopped.")
        raise HTTPException(400, f"SQL error: {str(e)[:160]}")
    finally:
        con.close()
    return {"columns": list(out.columns), "rows": json.loads(out.head(1000).to_json(orient="values")), "total": int(len(out))}


# ---------------------------------------------------------------- merge / join two datasets
class MergeIn(BaseModel):
    left_id: str
    right_id: str
    left_on: str
    right_on: str
    how: str = "inner"


@app.post("/api/merge")
def merge(p: MergeIn):
    l, r = get(p.left_id), get(p.right_id)
    need(l, p.left_on), need(r, p.right_on)
    if p.how not in {"inner", "left", "right", "outer"}:
        raise HTTPException(400, "Unknown join type.")
    out = l.merge(r, how=p.how, left_on=p.left_on, right_on=p.right_on, suffixes=("", "_2"), indicator=True)
    ind = out.pop("_merge").value_counts().to_dict()
    if out.empty:
        raise HTTPException(400, "No matching rows - check the key columns.")
    return {"id": put(out), **profile(out), "left_rows": len(l), "right_rows": len(r),
            "matched": int(ind.get("both", 0)), "only_left": int(ind.get("left_only", 0)), "only_right": int(ind.get("right_only", 0))}


# ---------------------------------------------------------------- import from a link / Google Sheet / JSON API
ALLOW_PRIVATE = os.getenv("ALLOW_PRIVATE_URLS") == "1"  # only for local testing


def check_host(host: str, port: int) -> None:
    if ALLOW_PRIVATE:
        return
    try:
        infos = socket.getaddrinfo(host, port)
    except socket.gaierror:
        raise HTTPException(400, "Could not resolve that address.")
    for i in infos:
        ip = ipaddress.ip_address(i[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast or ip.is_unspecified:
            raise HTTPException(400, "Private / local addresses are blocked for safety.")


def check_url(u: str) -> None:
    pr = urllib.parse.urlparse(u)
    if pr.scheme not in ("http", "https") or not pr.hostname:
        raise HTTPException(400, "Enter a valid http(s) link.")
    check_host(pr.hostname, pr.port or (443 if pr.scheme == "https" else 80))


def google_sheet_csv(u: str) -> str:
    m = re.match(r"https://docs\.google\.com/spreadsheets/d/([\w-]+)", u)
    if not m:
        return u
    g = re.search(r"gid=(\d+)", u)
    return f"https://docs.google.com/spreadsheets/d/{m.group(1)}/export?format=csv&gid={g.group(1) if g else 0}"


def find_records(obj, depth=0):
    """First non-empty list of objects inside a JSON document (searches up to 4 levels deep)."""
    if isinstance(obj, list) and obj and isinstance(obj[0], dict):
        return obj
    if isinstance(obj, dict) and depth < 4:
        for v in obj.values():
            found = find_records(v, depth + 1)
            if found:
                return found
    return None


class UrlIn(BaseModel):
    url: str
    header_name: str | None = None   # e.g. Authorization or X-API-Key (used once, never stored)
    header_value: str | None = None
    json_path: str | None = None     # e.g. data.items  (optional)


@app.post("/api/import-url")
def import_url(p: UrlIn):
    url = google_sheet_csv(p.url.strip())
    headers = {"User-Agent": "DataAnalyst/1.0"}
    if p.header_name and p.header_value:
        if not re.fullmatch(r"[A-Za-z0-9-]{1,40}", p.header_name):
            raise HTTPException(400, "Invalid header name.")
        headers[p.header_name] = p.header_value
    raw, ctype = b"", ""
    try:
        with httpx.Client(timeout=20, follow_redirects=False) as c:
            for _ in range(4):  # follow up to 3 redirects, re-checking every hop
                check_url(url)
                with c.stream("GET", url, headers=headers) as r:
                    if r.status_code in (301, 302, 303, 307, 308) and r.headers.get("location"):
                        url = urllib.parse.urljoin(url, r.headers["location"])
                        continue
                    if r.status_code >= 400:
                        raise HTTPException(400, f"The server answered {r.status_code} - check the link / permissions / API key.")
                    ctype = r.headers.get("content-type", "").lower()
                    for chunk in r.iter_bytes():
                        raw += chunk
                        if len(raw) > MAX_MB * 1024 * 1024:
                            raise HTTPException(413, f"Data is larger than {MAX_MB} MB.")
                    break
            else:
                raise HTTPException(400, "Too many redirects.")
    except httpx.HTTPError as e:
        raise HTTPException(400, f"Could not download: {str(e)[:100]}")
    path = urllib.parse.urlparse(url).path.lower()
    try:
        head = raw.lstrip()[:1]
        if "json" in ctype or path.endswith(".json") or head in (b"{", b"["):
            data = json.loads(raw)
            for key in [k for k in (p.json_path or "").split(".") if k]:
                data = data[key] if isinstance(data, dict) and key in data else (_ for _ in ()).throw(KeyError(key))
            if isinstance(data, dict):
                data = find_records(data) or [data]
            df = pd.json_normalize(data)
            for c in df.columns:  # nested lists / objects -> text, so every column is analysable
                if df[c].map(lambda v: isinstance(v, (list, dict))).any():
                    df[c] = df[c].map(lambda v: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v)
        elif path.endswith((".xlsx", ".xls")) or "spreadsheetml" in ctype or "ms-excel" in ctype:
            df = read_table(pd.read_excel, raw)
        else:
            if head == b"<":
                raise HTTPException(400, "That link returned a web page, not data. For Google Sheets use Share > 'Anyone with the link'.")
            df = read_table(pd.read_csv, raw, sep=None, engine="python", encoding_errors="replace")
    except HTTPException:
        raise
    except KeyError as e:
        raise HTTPException(400, f"JSON path not found: {e}")
    except Exception as e:
        raise HTTPException(400, f"Could not read the data: {str(e)[:100]}")
    if df.empty:
        raise HTTPException(400, "The link returned no rows.")
    df = coerce(df)
    return {"id": put(df), "source": urllib.parse.urlparse(url).netloc, **profile(df)}


# ---------------------------------------------------------------- import from a database (read-only SELECT)
DB_SCHEMES = {"postgresql": "postgresql+psycopg2", "mysql": "mysql+pymysql"}  # tests may add "sqlite"
NETWORK_DB = {"postgresql", "mysql"}


class DbIn(BaseModel):
    dialect: str
    host: str = ""
    port: int | None = None
    database: str
    user: str = ""
    password: str = ""
    query: str


@app.post("/api/import-db")
def import_db(p: DbIn):
    from sqlalchemy import create_engine, text
    from sqlalchemy.engine import URL
    if os.getenv("DISABLE_DB_IMPORT") == "1":
        raise HTTPException(403, "Database import is disabled on this server.")
    if p.dialect not in DB_SCHEMES:
        raise HTTPException(400, "Database type must be PostgreSQL or MySQL.")
    q = p.query.strip().rstrip(";").strip()
    if not re.match(r"(?is)^(select|with)\b", q) or ";" in q:
        raise HTTPException(400, "Only a single SELECT query is allowed. The table is called: data")
    net = p.dialect in NETWORK_DB
    if net:
        check_host(p.host, p.port or (5432 if p.dialect == "postgresql" else 3306))
    url = URL.create(DB_SCHEMES[p.dialect], username=p.user or None, password=p.password or None,
                     host=p.host or None, port=p.port, database=p.database)
    eng = create_engine(url, connect_args={"connect_timeout": 10} if net else {})
    try:
        with eng.connect() as con:
            if p.dialect == "postgresql":
                con.execute(text("SET TRANSACTION READ ONLY"))
            elif p.dialect == "mysql":
                con.execute(text("SET SESSION TRANSACTION READ ONLY"))
            res = con.execute(text(q))
            df = pd.DataFrame(res.fetchmany(MAX_ROWS_OUT), columns=list(res.keys()))
    except Exception as e:
        msg = str(e).splitlines()[0][:140]
        if p.password:
            msg = msg.replace(p.password, "***")
        raise HTTPException(400, f"Could not connect or run the query: {msg}")
    finally:
        eng.dispose()
    if df.empty:
        raise HTTPException(400, "The query returned no rows.")
    df = coerce(df)
    return {"id": put(df), "source": f"{p.dialect}:{p.database}", **profile(df)}


# ---------------------------------------------------------------- frontend (served last so /api wins)
FRONT = Path(__file__).resolve().parent.parent / "frontend"
if FRONT.exists():
    app.mount("/", StaticFiles(directory=FRONT, html=True), name="frontend")
