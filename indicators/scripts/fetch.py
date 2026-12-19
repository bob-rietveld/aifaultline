"""Readers for the open statistics the indicators use (stdlib only).

Every reader returns a list of (period, value) pairs or a dict of them, with
periods as ISO-like strings: "2025" (year), "2025-Q3" (quarter), "2025-09"
(month). Values are floats. Nothing here writes anywhere.

Sources (all public, no key):
  CBS StatLine OData v3     https://opendata.cbs.nl/ODataApi/odata/<table>
  Eurostat JSON-stat        https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/<code>
  ECB data portal (CSV)     https://data-api.ecb.europa.eu/service/data/<flow>/<key>
  AMECO bulk download      https://ec.europa.eu/economy_finance/db_indicators/ameco/documents/ameco0.zip
                            (the web query /ameco/wq/series is the fallback; it returns 504 since Dec 2026)
  FRED (CSV, no key)        https://fred.stlouisfed.org/graph/fredgraph.csv?id=<id>
  BEA Fixed Assets flat file https://apps.bea.gov/national/FixedAssets/Release/TXT/FixedAssets.txt
  EIA bulk file             https://www.eia.gov/opendata/bulk/TOTAL.zip
  Indeed Hiring Lab (CC BY) https://github.com/hiring-lab/ai-tracker
  Stanford DEL downloads    https://storage.googleapis.com/aviary-del-public/release_memos/latest/downloads/
  ILO GenAI exposure index  https://pgmyrek.github.io/2025_GenAI_scores_ISCO08/output_data.json
"""
import csv
import html
import io
import json
import re
import time
import urllib.parse
import urllib.request
import zipfile

UA = {"User-Agent": "aifaultline-indicators/1.0 (+https://aifaultline.com/indicators/)"}


def get(url, timeout=120, tries=3):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # network hiccups: retry with backoff
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError(f"fetch failed: {url}: {last}")


def num(x):
    if x is None:
        return None
    s = str(x).strip().replace(",", "")
    if s in ("", ".", "NA", "n/a", "--", "-"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


# ----------------------------------------------------------------- CBS ---

def cbs_period(code):
    """CBS period codes: 2025JJ00 (year), 2025KW03 (quarter), 2025MM09 (month)."""
    code = code.strip()
    y, kind, n = code[:4], code[4:6], code[6:]
    if kind == "JJ":
        return y
    if kind == "KW":
        return f"{y}-Q{int(n)}"
    if kind == "MM":
        return f"{y}-{int(n):02d}"
    return None


_CBS_KEYS = {}


def cbs_key(table, dim, key):
    """CBS dimension keys are padded with spaces ('10000  '); filters need the
    padded form."""
    if (table, dim) not in _CBS_KEYS:
        d = json.loads(get(f"https://opendata.cbs.nl/ODataApi/odata/{table}/{dim}?$format=json"))
        _CBS_KEYS[(table, dim)] = {r["Key"].strip(): r["Key"] for r in d.get("value", [])}
    return _CBS_KEYS[(table, dim)].get(key.strip(), key)


def cbs_rows(table, filters, measure, by=None):
    """Rows of a CBS table for one measure column: {period: value}, or with
    `by` (a dimension) {dimension key: {period: value}}.
    filters: {dimension: key or [keys]}; periods of every frequency come back,
    the caller keeps the one it wants."""
    parts = []
    for d, k in filters.items():
        ks = k if isinstance(k, (list, tuple)) else [k]
        parts.append("(" + " or ".join(f"{d} eq '{cbs_key(table, d, x)}'" for x in ks) + ")")
    sel = ",".join(["Perioden", measure] + ([by] if by else []))
    url = (f"https://opendata.cbs.nl/ODataApi/odata/{table}/TypedDataSet?$format=json"
           f"&$select={sel}")
    if parts:
        url += "&$filter=" + urllib.parse.quote(" and ".join(parts))
    out = {}
    while url:
        d = json.loads(get(url))
        for r in d.get("value", []):
            p = cbs_period(r["Perioden"])
            v = num(r.get(measure))
            if p and v is not None:
                if by:
                    out.setdefault(r[by].strip(), {})[p] = v
                else:
                    out[p] = v
        url = d.get("odata.nextLink")
    return out


def cbs(table, filters, measure):
    return cbs_rows(table, filters, measure)


# ------------------------------------------------------------ Eurostat ---

def eurostat(code, **params):
    """A Eurostat dataset as a list of ({dim: code}, period, value).
    Repeat a dimension by passing a list."""
    q = [("lang", "en")]
    for k, v in params.items():
        for x in (v if isinstance(v, (list, tuple)) else [v]):
            q.append((k, x))
    url = (f"https://ec.europa.eu/eurostat/api/dissemination/statistics/1.0/data/{code}?"
           + urllib.parse.urlencode(q))
    d = json.loads(get(url, timeout=180))
    if "id" not in d:
        raise RuntimeError(f"eurostat {code}: {str(d)[:300]}")
    ids, size = d["id"], d["size"]
    cats = {k: list(d["dimension"][k]["category"]["index"].keys()) for k in ids}
    # the index map is {code: position}; sort by position
    for k in ids:
        idx = d["dimension"][k]["category"]["index"]
        cats[k] = sorted(idx, key=idx.get)
    out = []
    for flat, v in d.get("value", {}).items():
        flat = int(flat)
        pos = []
        for s in reversed(size):
            pos.append(flat % s)
            flat //= s
        pos.reverse()
        row = {k: cats[k][i] for k, i in zip(ids, pos)}
        t = row.pop("time")
        out.append((row, eurostat_period(t), float(v)))
    return out


def eurostat_period(t):
    if re.fullmatch(r"\d{4}-Q\d", t):
        return t
    if re.fullmatch(r"\d{4}M\d\d", t):
        return f"{t[:4]}-{t[5:]}"
    if re.fullmatch(r"\d{4}-\d\d", t):
        return t
    return t


# ----------------------------------------------------------------- ECB ---

def ecb(flow, key):
    url = f"https://data-api.ecb.europa.eu/service/data/{flow}/{key}?format=csvdata"
    text = get(url, timeout=180).decode("utf-8")
    out = {}
    for r in csv.DictReader(io.StringIO(text)):
        v = num(r.get("OBS_VALUE"))
        if v is not None:
            out[r["TIME_PERIOD"]] = v
    return out


# --------------------------------------------------------------- AMECO ---

AMECO_GEO = {"NL": "NLD", "EU": "EU27", "US": "USA"}


AMECO_ZIP = "https://ec.europa.eu/economy_finance/db_indicators/ameco/documents/ameco0.zip"
_ameco_rows = None


def ameco_bulk():
    """Every AMECO series from the bulk download (one ~7 MB zip of
    semicolon-separated files, one per chapter), read once per run:
    {"NLD.3.0.0.0.ZVGDF": {year: value}}."""
    global _ameco_rows
    if _ameco_rows is None:
        z = zipfile.ZipFile(io.BytesIO(get(AMECO_ZIP)))
        rows = {}
        for name in z.namelist():
            if not name.upper().endswith(".TXT"):
                continue
            lines = z.read(name).decode("utf-8", "replace").splitlines()
            if not lines:
                continue
            head = [h.strip() for h in lines[0].split(";")]
            for line in lines[1:]:
                cells = line.split(";")
                if not cells or not cells[0]:
                    continue
                series = {}
                for h, c in zip(head[5:], cells[5:]):
                    v = num(c)
                    if v is not None and h.isdigit():
                        series[h] = v
                rows[cells[0].strip()] = series
        _ameco_rows = rows
    return _ameco_rows


def ameco(variable, geos=("NL", "EU", "US"), first=1995, last=None):
    """AMECO yearly series per geo: {geo: {year: value}}. Reads the bulk
    download; falls back to the web query when the zip can't be read."""
    last = last or time.gmtime().tm_year + 1
    try:
        bulk = ameco_bulk()
        out = {}
        for g in geos:
            s = bulk.get(f"{AMECO_GEO[g]}.{variable}")
            if s:
                out[g] = {y: v for y, v in s.items() if first <= int(y) <= last}
        if out:
            return out
    except Exception:
        pass
    return ameco_query(variable, geos, first, last)


def ameco_query(variable, geos=("NL", "EU", "US"), first=1995, last=None):
    """The same through AMECO's web query (HTML table)."""
    last = last or time.gmtime().tm_year + 1
    years = ",".join(str(y) for y in range(first, last + 1))
    url = ("https://ec.europa.eu/economy_finance/ameco/wq/series?"
           + urllib.parse.urlencode({"fullVariable": variable,
                                     "countries": ",".join(AMECO_GEO[g] for g in geos),
                                     "years": years, "Lastyear": 0, "Yearorder": "ASC"}))
    t = get(url).decode("utf-8")
    rows = re.findall(r"<tr>(.*?)</tr>", t, re.S)
    head = [html.unescape(re.sub("<[^>]+>", "", c)).strip()
            for c in re.findall(r"<th[^>]*>(.*?)</th>", rows[0], re.S)] if rows else []
    names = {"Netherlands": "NL", "European Union": "EU", "United States": "US"}
    out = {}
    for r in rows[1:]:
        cells = [html.unescape(re.sub("<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", r, re.S)]
        geo = names.get(cells[0]) if cells else None
        if not geo:
            continue
        series = {}
        for h, c in zip(head[3:], cells[3:]):
            v = num(c)
            if v is not None and h.isdigit():
                series[h] = v
        out[geo] = series
    return out


# ---------------------------------------------------------------- FRED ---

def fred(series_id):
    t = get(f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}").decode("utf-8")
    out = {}
    for r in csv.reader(io.StringIO(t)):
        if len(r) < 2 or not re.fullmatch(r"\d{4}-\d\d-\d\d", r[0]):
            continue
        v = num(r[1])
        if v is not None:
            out[r[0]] = v
    return out


def to_month(daily):
    """Average daily/weekly observations {YYYY-MM-DD: v} by month."""
    acc = {}
    for d, v in daily.items():
        acc.setdefault(d[:7], []).append(v)
    return {m: sum(v) / len(v) for m, v in acc.items()}


def to_quarter_label(d):
    y, m = int(d[:4]), int(d[5:7])
    return f"{y}-Q{(m - 1) // 3 + 1}"


# ----------------------------------------------------------------- BEA ---

def bea_fixed_assets(codes):
    """Yearly values for BEA Fixed Assets series codes, from the flat file."""
    want = {c.lower() for c in codes}
    t = get("https://apps.bea.gov/national/FixedAssets/Release/TXT/FixedAssets.txt",
            timeout=300).decode("utf-8", "replace")
    out = {c: {} for c in want}
    for r in csv.reader(io.StringIO(t)):
        if len(r) >= 3 and r[0].lower() in want:
            v = num(r[2])
            if v is not None:
                out[r[0].lower()][r[1]] = v
    return out


# ----------------------------------------------------------------- EIA ---

def eia_bulk(series_ids):
    """Monthly EIA series from the TOTAL bulk file: {id: {YYYY-MM: v}}."""
    z = zipfile.ZipFile(io.BytesIO(get("https://www.eia.gov/opendata/bulk/TOTAL.zip", timeout=300)))
    want = set(series_ids)
    out = {}
    with z.open(z.namelist()[0]) as f:
        for line in f:
            r = json.loads(line)
            sid = r.get("series_id")
            if sid in want:
                out[sid] = {f"{p[:4]}-{p[4:6]}": float(v) for p, v in r.get("data", [])
                            if v is not None and len(p) == 6}
    return out


# -------------------------------------------------------------- Indeed ---

def indeed_ai_share(countries, file="AI_posting.csv"):
    """Monthly average of the daily share of job postings mentioning AI."""
    t = get(f"https://raw.githubusercontent.com/hiring-lab/ai-tracker/master/{file}").decode("utf-8")
    acc = {}
    for r in csv.DictReader(io.StringIO(t)):
        c = r.get("jobcountry")
        if c not in countries:
            continue
        v = num(next((r[k] for k in r if k.endswith("_share_postings")), None))
        if v is not None:
            acc.setdefault(c, {}).setdefault(r["date"][:7], []).append(v)
    return {c: {m: sum(v) / len(v) for m, v in ms.items()} for c, ms in acc.items()}


# ------------------------------------------------------ Stanford (DEL) ---

STANFORD = "https://storage.googleapis.com/aviary-del-public/release_memos/latest/downloads/"


def stanford_csv(package, member):
    z = zipfile.ZipFile(io.BytesIO(get(STANFORD + package)))
    return list(csv.DictReader(io.StringIO(z.read(member).decode("utf-8"))))


# ----------------------------------------------------------------- ILO ---

ILO_URL = "https://pgmyrek.github.io/2025_GenAI_scores_ISCO08/output_data.json"


def ilo_exposure():
    """ISCO-08 4-digit occupations with the ILO (2025) generative AI exposure:
    the mean of the occupation's task scores (the index's occupation score)
    and its exposure gradient."""
    tree = json.loads(get(ILO_URL))
    out = []

    def walk(n):
        name = n.get("name", "")
        m = re.match(r"(\d{4}) - (.*)", name)
        if m and n.get("children"):
            scores = []
            for t in n["children"]:
                s = re.match(r"\(\s*([0-9.]+)\s*\)", t.get("name", ""))
                if s:
                    scores.append(float(s.group(1)))
            if scores:
                out.append({"isco": m.group(1), "title": m.group(2).strip(),
                            "score": round(sum(scores) / len(scores), 4),
                            "tasks": len(scores), "gradient": n.get("risk")})
            return
        for c in n.get("children") or []:
            walk(c)
    walk(tree)
    return out
