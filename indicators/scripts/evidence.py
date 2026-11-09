#!/usr/bin/env python3
"""Stanford's transformation test, for the Netherlands, the EU and the US.

The Stanford Digital Economy Lab's Transformation Evidence Dashboard asks of
each macro indicator: is it now outside what its pre-AI history would lead
you to expect? We follow their method (stdlib only, seeded so a run replays):

1. Transform the series so that "up" means "towards transformation"; shares
   are logit-transformed, energy is growth of the 12-month total.
2. Fit a linear trend with AR(p) residuals on the years before 2020
   (FIT_FROM .. FIT_TO), p in 0..3 chosen by BIC on that sample.
3. Bootstrap: simulate BOOT synthetic histories from the fitted model
   (resampled innovations), refit the model on each, and simulate the
   post-2019 path around that draw's fitted 2010 level: the trend is held
   flat after 2010, so a series that keeps climbing as it did before counts
   as evidence, as on Stanford's page.
4. Compare the one-year moving average of the data with the simulated
   one-year moving averages: at or below the 20th percentile =
   contradictory, 80th to 95th = mild, at or above the 95th = strong,
   otherwise neutral.

INDICATORS is frozen (ids, transforms, wording) so monthly runs compare.
Stanford's two NAPCS price indicators have no European counterpart yet and
are listed with `available: False`.
"""
import math
import random

FIT_FROM, FIT_TO, FLAT_AT = 1995.0, 2020.0, 2010.0
BOOT = 400
SEED = 20221130  # the day ChatGPT launched
CATEGORIES = ("contradictory", "neutral", "mild", "strong")

# id, name, group, transform, unit, source note per geo; order = Stanford's
INDICATORS = [
    {"id": "gdp_growth", "name": "GDP growth", "group": "Growth",
     "transform": "level", "unit": "% a year",
     "why": "If AI raises output, growth should run above its pre-AI path.",
     "sources": {"NL": "Eurostat namq_10_gdp (CLV_PCH_SM)", "EU": "Eurostat namq_10_gdp (CLV_PCH_SM)",
                 "US": "BEA via FRED GDPC1 (change on a year earlier)"}},
    {"id": "tfp_growth", "name": "Total factor productivity growth", "group": "Growth",
     "transform": "level", "unit": "% a year",
     "why": "Output growth not explained by more capital or labour.",
     "sources": {g: "European Commission AMECO (ZVGDF)" for g in ("NL", "EU", "US")}},
    {"id": "lp_growth", "name": "Labour productivity growth", "group": "Growth",
     "transform": "level", "unit": "% a year",
     "why": "Output per hour worked.",
     "sources": {"NL": "Eurostat nama_10_lp_ulc (RLPR_HW)", "EU": "Eurostat nama_10_lp_ulc (RLPR_HW)",
                 "US": "BLS via FRED OPHNFB (nonfarm business)"}},
    {"id": "real_rate", "name": "10-year real interest rate", "group": "Finance",
     "transform": "level", "unit": "%",
     "why": "Expected faster growth should push up long-term real rates.",
     "sources": {"NL": "ECB long-term rate (IRS) minus ECB SPF long-term inflation expectation",
                 "EU": "ECB long-term rate, euro area (IRS) minus ECB SPF long-term inflation expectation",
                 "US": "FRED DFII10 (10-year TIPS yield)"}},
    {"id": "capital_share", "name": "Capital share of income", "group": "Finance",
     "transform": "logit", "unit": "% of GDP",
     "why": "If AI substitutes for labour, more income goes to capital.",
     "sources": {g: "European Commission AMECO (100 minus adjusted wage share ALCD0)"
                 for g in ("NL", "EU", "US")}},
    {"id": "napcs_electronics", "name": "Electronics prices (NAPCS)", "group": "Prices",
     "transform": "level", "unit": "", "available": False,
     "why": "Stanford uses US producer prices by product; no European series matches yet.",
     "sources": {}},
    {"id": "napcs_max", "name": "Fastest-changing product prices (NAPCS max)", "group": "Prices",
     "transform": "level", "unit": "", "available": False,
     "why": "Stanford uses US producer prices by product; no European series matches yet.",
     "sources": {}},
    {"id": "ict_equipment_share", "name": "ICT equipment share of equipment", "group": "Investment",
     "transform": "logit", "unit": "% of equipment stock",
     "why": "Firms that expect AI to pay off build up computing equipment.",
     "sources": {"NL": "Eurostat nama_10_nfa_st (N1132N / N11MN)",
                 "EU": "Eurostat nama_10_nfa_st (N1132N / N11MN)",
                 "US": "BEA Fixed Assets (information processing / equipment)"}},
    {"id": "software_share_ip", "name": "Software share of software and R&D", "group": "Investment",
     "transform": "logit", "unit": "% of software + R&D stock",
     "why": "AI is used through software.",
     "sources": {"NL": "Eurostat nama_10_nfa_st (N1173N / (N1173N + N1171N))",
                 "EU": "Eurostat nama_10_nfa_st (N1173N / (N1173N + N1171N))",
                 "US": "BEA Fixed Assets (software / (software + R&D))"}},
    {"id": "swrd_share_nonres", "name": "Software and R&D share of nonresidential assets",
     "group": "Investment", "transform": "logit", "unit": "% of nonresidential stock",
     "why": "Intangible capital grows relative to buildings and machines.",
     "sources": {"NL": "Eurostat nama_10_nfa_st ((N1173N + N1171N) / (N11N - N111N))",
                 "EU": "Eurostat nama_10_nfa_st ((N1173N + N1171N) / (N11N - N111N))",
                 "US": "BEA Fixed Assets ((software + R&D) / nonresidential)"}},
    {"id": "energy", "name": "Primary energy growth", "group": "Energy",
     "transform": "growth12", "unit": "% a year",
     "why": "Data centres need energy.",
     "sources": {"NL": "Eurostat nrg_bal_s (gross available energy)",
                 "EU": "Eurostat nrg_bal_s (gross available energy)",
                 "US": "EIA Monthly Energy Review (total primary energy consumption)"}},
    {"id": "electricity", "name": "Electricity generation growth", "group": "Energy",
     "transform": "growth12", "unit": "% a year",
     "why": "Data centres need electricity.",
     "sources": {"NL": "Eurostat nrg_cb_pem (net electricity production)",
                 "EU": "Eurostat nrg_cb_pem (net electricity production)",
                 "US": "EIA Monthly Energy Review (net generation)"}},
]
BY_ID = {i["id"]: i for i in INDICATORS}
GEOS = ("NL", "EU", "US")


# --------------------------------------------------------------- periods ---

def freq(period):
    if "-Q" in period:
        return 4
    if len(period) == 7:
        return 12
    return 1


def t_of(period):
    """Period label -> decimal year at the middle of the period."""
    y = int(period[:4])
    if "-Q" in period:
        return y + (int(period[-1]) - 0.5) / 4
    if len(period) == 7:
        return y + (int(period[5:]) - 0.5) / 12
    return y + 0.5


# ------------------------------------------------------------ transforms ---

def logit(pct):
    p = min(max(pct / 100.0, 1e-6), 1 - 1e-6)
    return math.log(p / (1 - p))


def inv_logit(x):
    return 100.0 / (1 + math.exp(-x))


def growth12(series):
    """Monthly levels -> % growth of the 12-month total on a year earlier;
    yearly levels -> % growth on the year before."""
    ps = sorted(series)
    if not ps:
        return {}
    if freq(ps[0]) == 1:
        return {p: (series[p] / series[q] - 1) * 100 for q, p in zip(ps, ps[1:])
                if series[q] and int(p) == int(q) + 1}
    tot = {}
    for i in range(11, len(ps)):
        win = ps[i - 11:i + 1]
        if t_of(win[-1]) - t_of(win[0]) < 0.95:  # 12 consecutive months
            tot[ps[i]] = sum(series[p] for p in win)
    out = {}
    for p in tot:
        q = f"{int(p[:4]) - 1}{p[4:]}"
        if q in tot and tot[q]:
            out[p] = (tot[p] / tot[q] - 1) * 100
    return out


def transformed(ind, series):
    """{period: value on the model scale} and the inverse to display units."""
    tr = ind["transform"]
    if tr == "logit":
        return {p: logit(v) for p, v in series.items()}, inv_logit
    if tr == "growth12":
        return growth12(series), (lambda x: x)
    return dict(series), (lambda x: x)


# -------------------------------------------------------------- the model ---

def ols(X, y):
    """Least squares for a few columns (normal equations, Gauss-Jordan)."""
    k = len(X[0])
    A = [[sum(r[i] * r[j] for r in X) for j in range(k)] for i in range(k)]
    b = [sum(r[i] * yy for r, yy in zip(X, y)) for i in range(k)]
    for i in range(k):
        piv = max(range(i, k), key=lambda r: abs(A[r][i]))
        A[i], A[piv], b[i], b[piv] = A[piv], A[i], b[piv], b[i]
        if abs(A[i][i]) < 1e-12:
            return [0.0] * k
        for r in range(k):
            if r != i:
                f = A[r][i] / A[i][i]
                A[r] = [a - f * c for a, c in zip(A[r], A[i])]
                b[r] -= f * b[i]
    return [b[i] / A[i][i] for i in range(k)]


def fit(ts, ys, p):
    """Linear trend + AR(p) residuals, two-step. Returns (a, b, phi, innovations)."""
    a, b = ols([[1.0, t] for t in ts], ys)
    u = [y - a - b * t for t, y in zip(ts, ys)]
    if p == 0:
        return a, b, [], u
    X = [[u[i - j] for j in range(1, p + 1)] for i in range(p, len(u))]
    phi = ols(X, u[p:])
    # keep the AR part stationary enough to simulate
    s = sum(abs(f) for f in phi)
    if s >= 0.98:
        phi = [f * 0.98 / s for f in phi]
    e = [u[i] - sum(f * u[i - j - 1] for j, f in enumerate(phi)) for i in range(p, len(u))]
    return a, b, phi, e


def choose_p(ts, ys, maxp):
    best = None
    for p in range(0, maxp + 1):
        if len(ys) - p < 8 + p:
            break
        _, _, _, e = fit(ts, ys, p)
        n = len(e)
        var = max(sum(x * x for x in e) / n, 1e-12)
        bic = n * math.log(var) + (p + 2) * math.log(n)
        if best is None or bic < best[0]:
            best = (bic, p)
    return best[1] if best else 0


def simulate_ar(phi, innov, n, rng, burn=60):
    p = len(phi)
    u = [0.0] * p
    out = []
    for i in range(burn + n):
        x = sum(f * u[-j - 1] for j, f in enumerate(phi)) + rng.choice(innov)
        u.append(x)
        if i >= burn:
            out.append(x)
    return out


def moving_avg(vals, k):
    return [sum(vals[i - k + 1:i + 1]) / k for i in range(k - 1, len(vals))]


def percentile(sorted_vals, q):
    if not sorted_vals:
        return None
    i = (len(sorted_vals) - 1) * q
    lo, hi = int(math.floor(i)), int(math.ceil(i))
    return sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * (i - lo)


def category(pct):
    if pct <= 20:
        return "contradictory"
    if pct >= 95:
        return "strong"
    if pct >= 80:
        return "mild"
    return "neutral"


def score_series(ind, geo, series, boot=BOOT, seed=SEED):
    """Rows {indicator, geo, period, value, pct, category, band...} for every
    period after 2019 whose one-year moving average exists."""
    data, back = transformed(ind, series)
    ps = sorted(data)
    if not ps:
        return []
    k = freq(ps[0])
    fit_ps = [p for p in ps if FIT_FROM <= t_of(p) < FIT_TO]
    post = [p for p in ps if t_of(p) >= FIT_TO]
    if len(fit_ps) < 10 or not post:
        return []
    ts = [t_of(p) for p in fit_ps]
    ys = [data[p] for p in fit_ps]
    maxp = {1: 1, 4: 4, 12: 12}[k] if k > 1 else 1
    maxp = min(maxp, 3 if k == 1 else maxp)
    p = choose_p(ts, ys, min(maxp, 4))
    a, b, phi, e = fit(ts, ys, p)
    rng = random.Random(f"{seed}:{ind['id']}:{geo}")
    # simulate k-1 extra periods before 2020 so the first post-2019 moving
    # average is complete; the actual data fill those slots
    n_post = len(post)
    sims = []  # per draw: list of post-2019 one-year moving averages
    for _ in range(boot):
        u = simulate_ar(phi, e, len(ys), rng)
        ys_b = [a + b * t + x for t, x in zip(ts, u)]
        a_b, b_b, phi_b, e_b = fit(ts, ys_b, p)
        level = a_b + b_b * FLAT_AT
        path = [level + x for x in simulate_ar(phi_b, e_b, n_post + k - 1, rng)]
        sims.append(moving_avg(path, k))
    # the data's one-year moving average over the post-2019 periods
    pre_tail = [data[q] for q in ps if t_of(q) < FIT_TO][-(k - 1):] if k > 1 else []
    vals = pre_tail + [data[q] for q in post]
    if len(vals) < len(post) + k - 1:
        return []
    ma = moving_avg(vals, k)
    rows = []
    for i, per in enumerate(post):
        dist = sorted(s[i] for s in sims)
        x = ma[i]
        below = sum(1 for v in dist if v < x) + 0.5 * sum(1 for v in dist if v == x)
        pct = 100.0 * below / len(dist)
        rows.append({
            "indicator": ind["id"], "geo": geo, "period": per,
            "value": round(back(x), 4),
            "p20": round(back(percentile(dist, 0.20)), 4),
            "p50": round(back(percentile(dist, 0.50)), 4),
            "p80": round(back(percentile(dist, 0.80)), 4),
            "p95": round(back(percentile(dist, 0.95)), 4),
            "pct": round(pct, 1), "category": category(pct),
            "ar": p, "fit": f"{fit_ps[0]}..{fit_ps[-1]}",
        })
    return rows


def score_all(series_by_id):
    """Every indicator and geo in the store -> evidence rows."""
    rows = []
    for ind in INDICATORS:
        if ind.get("available") is False:
            continue
        for g in GEOS:
            s = series_by_id.get(f"{g}.{ind['id']}")
            if s:
                rows.extend(score_series(ind, g, s))
    return rows


def latest_by(rows):
    """{(indicator, geo): the newest row}."""
    out = {}
    for r in rows:
        key = (r["indicator"], r["geo"])
        if key not in out or t_of(r["period"]) > t_of(out[key]["period"]):
            out[key] = r
    return out


if __name__ == "__main__":
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import collect
    rows = score_all(collect.load())
    for (i, g), r in sorted(latest_by(rows).items()):
        print(f"{i:22s} {g}  {r['period']:8s} {r['value']:9.3f}  pct={r['pct']:5.1f}  {r['category']}")
