#!/usr/bin/env python3
"""Collect the AI economic indicators for the Netherlands, the EU and the US.

A replication, for Europe, of the Stanford Digital Economy Lab's AI Economic
Indicators (https://digitaleconomy.stanford.edu/project/indicators/; Bob,
2026-11-09: "build it with the full scope of EU, Dutch and US in mind ... stay
close to the Stanford way of visualization and structure"). Plan:
/mnt/project-files/dutch-indicators/plan.md (project files).

Every number is fetched from a public statistics source (indicators/scripts/
fetch.py); nothing is typed in by hand except the few US reference values in
REFERENCES, each with its verbatim quote and URL. The series are frozen in
SERIES (one id per geo and indicator) so monthly runs stay comparable.

Stores (Convex, scripts/store.py):
  indicators/data/series.jsonl    observations {series, period, value, fetched};
                                  append-only: a row is added only when a
                                  (series, period) is new or its value changed
                                  (statistics get revised), the latest wins.
  indicators/data/exposure.jsonl  ILO (2025) generative-AI exposure per ISCO-08
                                  occupation (reference data, rewritten when
                                  the ILO file changes).
  indicators/data/evidence.jsonl  derived: Stanford's transformation test per
                                  indicator, geo and month (indicators/scripts/
                                  evidence.py), rewritten every run.

Usage:
  python3 indicators/scripts/collect.py              # fetch everything, store, score
  python3 indicators/scripts/collect.py --only NL.gdp_growth,US.real_rate
  python3 indicators/scripts/collect.py --dry-run    # fetch and print counts, store nothing
  python3 indicators/scripts/collect.py --ls         # series in the store, last period
"""
import argparse
import sys
import time
from datetime import date
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(HERE))
import store as datastore  # noqa: E402  (the stores live in Convex)
import fetch  # noqa: E402

SERIES_STORE = ROOT / "indicators" / "data" / "series.jsonl"
EXPOSURE_STORE = ROOT / "indicators" / "data" / "exposure.jsonl"
EVIDENCE_STORE = ROOT / "indicators" / "data" / "evidence.jsonl"

GEOS = ("NL", "EU", "US")
EU = "EU27_2020"
ISCO_GROUPS = ["OC1", "OC2", "OC3", "OC4", "OC5", "OC6", "OC7", "OC8", "OC9"]
# employees by occupation and age (Eurostat lfsq_eegais); 25-29 is derived as
# 15-29 minus 15-24, 30-59 as 25-59 minus 25-29
LFS_AGES = ["Y15-24", "Y15-29", "Y25-59", "Y15-64"]
# Dutch spotlight occupations (CBS 86320NED, BRC 2014), echoing Stanford's
# four: software developers and customer service (most exposed), stock
# clerks and home health aides (least exposed)
NL_SPOTLIGHT = {
    "software": ("A059354", "Software and application developers"),
    "customer_service": ("A000206", "Customer service staff and receptionists"),
    "stock_clerks": ("A059355", "Loaders, unloaders and shelf stackers"),
    "care_aides": ("A000304", "Carers (verzorgenden)"),
}
US_SPOTLIGHT = {"software": "software_developers", "customer_service": "customer_service",
                "stock_clerks": "stock_clerks", "care_aides": "home_health_aides"}
# CBS 83451NED: monthly employee jobs by age and industry (payroll register)
NL_JOB_AGES = {"10000": "all", "70500": "20-25", "70600": "25-30", "70700": "30-35",
               "70800": "35-40", "70900": "40-45", "71000": "45-50", "71100": "50-55",
               "71200": "55-60", "71300": "60-65"}
NL_JOB_INDUSTRIES = {"all": "T001081", "J": "391600", "K": "396300", "M": "403300",
                     "N": "410200", "Q": "422400", "I": "389100", "F": "350000"}
INDEED_COUNTRIES = ["NL", "US", "DE", "FR", "GB", "IE", "ES", "IT"]
ADOPTION_INDICATORS = ["I_IUAI", "I_IUAIWP", "I_IUAIPR", "I_IUAIFE"]
ADOPTION_GROUPS = ["IND_TOTAL", "Y16_24", "Y25_54", "Y55_74", "M_Y16_74", "F_Y16_74"]
# every country is kept for the headline measures (a ranking), NL and the EU
# for the breakdowns
ADOPTION_HEADLINE = {"genai.I_IUAI.IND_TOTAL", "firms.E_AI_TANY"}
FIRM_INDICATORS = ["E_AI_TANY", "E_AI_TTM", "E_AI_TSR", "E_AI_TNLG", "E_AI_TIR", "E_AI_TML",
                   "E_AI_TPA", "E_AI_TAR"]

REFERENCES = [
    # US values Stanford reports without a download; quoted verbatim, cited.
    {"id": "US.genai_any_use", "period": "2026-05", "value": 62.0, "unit": "% of individuals",
     "source": "Bick, Blandin and Deming (Real-Time Population Survey), via Stanford DEL Adoption Monitor",
     "url": "https://digitaleconomy.stanford.edu/project/indicators/adoptionmonitor/",
     "quote": "Self-reported adoption of generative AI tools for work and personal use cases continues its steady upward trend, reaching 62% adoption in May 2026"},
    {"id": "US.surplus_total", "period": "2026-07", "value": 183.0, "unit": "billion $ a year",
     "source": "Stanford DEL, GDP-B Surplus Observer",
     "url": "https://digitaleconomy.stanford.edu/project/indicators/gdp-b-surplus-observer/",
     "quote": "In July of 2026, the average generative AI user would need to be paid $120 to give up access to these tools for a month. Multiplied by the 127 million users, this yields an aggregate consumer surplus of $183 billion per year."},
    {"id": "US.surplus_wta_mean", "period": "2026-07", "value": 120.0, "unit": "$ a month",
     "source": "Stanford DEL, GDP-B Surplus Observer",
     "url": "https://digitaleconomy.stanford.edu/project/indicators/gdp-b-surplus-observer/",
     "quote": "In July of 2026, the average generative AI user would need to be paid $120 to give up access to these tools for a month."},
    {"id": "US.surplus_users", "period": "2026-07", "value": 127.0, "unit": "million users",
     "source": "Stanford DEL, GDP-B Surplus Observer",
     "url": "https://digitaleconomy.stanford.edu/project/indicators/gdp-b-surplus-observer/",
     "quote": "Multiplied by the 127 million users, this yields an aggregate consumer surplus of $183 billion per year."},
]


def pct_change(series, lag):
    """{period: % change against the period `lag` steps earlier} for a sorted series."""
    ps = sorted(series)
    out = {}
    for i in range(lag, len(ps)):
        a, b = series[ps[i - lag]], series[ps[i]]
        if a:
            out[ps[i]] = (b / a - 1) * 100
    return out


def quarterly(monthly_or_quarterly):
    """Average a {YYYY-MM-DD or YYYY-MM: v} series to quarters."""
    acc = {}
    for d, v in monthly_or_quarterly.items():
        acc.setdefault(fetch.to_quarter_label(d[:7] + "-01"), []).append(v)
    return {q: sum(v) / len(v) for q, v in acc.items()}


def by_geo(rows, geo_key="geo"):
    out = {}
    for dims, p, v in rows:
        out.setdefault(dims[geo_key], {})[p] = v
    return out


def geo_label(code):
    return "EU" if code == EU else code


# ------------------------------------------------------- the collectors ---
# Each returns {series_id: {period: value}}.

def c_gdp():
    rows = fetch.eurostat("namq_10_gdp", geo=["NL", EU], unit="CLV_PCH_SM", s_adj="SCA",
                          na_item="B1GQ", sinceTimePeriod="1995-Q1")
    out = {f"{geo_label(g)}.gdp_growth": s for g, s in by_geo(rows).items()}
    us = fetch.fred("GDPC1")
    out["US.gdp_growth"] = pct_change({fetch.to_quarter_label(d): v for d, v in us.items()}, 4)
    return out


def c_productivity():
    rows = fetch.eurostat("nama_10_lp_ulc", geo=["NL", EU], na_item="RLPR_HW", unit="PCH_PRE")
    out = {f"{geo_label(g)}.lp_growth": s for g, s in by_geo(rows).items()}
    us = fetch.fred("OPHNFB")  # output per hour, nonfarm business (BLS), quarterly
    q = {fetch.to_quarter_label(d): v for d, v in us.items()}
    yearly = {}
    for p, v in q.items():
        yearly.setdefault(p[:4], []).append(v)
    yearly = {y: sum(v) / 4 for y, v in yearly.items() if len(v) == 4}
    out["US.lp_growth"] = pct_change(yearly, 1)
    return out


def ameco_actual(variable):
    """AMECO carries the Commission's forecast for this year and next; keep
    only years that are over."""
    last = str(time.gmtime().tm_year - 1)
    return {g: {y: v for y, v in s.items() if y <= last}
            for g, s in fetch.ameco(variable).items()}


def c_tfp():
    data = ameco_actual("3.0.0.0.ZVGDF")  # TFP, total economy (2020 = 100)
    return {f"{g}.tfp_growth": pct_change(s, 1) for g, s in data.items()}


def c_capital_share():
    data = ameco_actual("1.0.0.0.ALCD0")  # adjusted wage share, % of GDP
    return {f"{g}.capital_share": {y: 100 - v for y, v in s.items()} for g, s in data.items()}


def c_real_rate():
    spf = fetch.ecb("SPF", "Q.U2.HICP.POINT.LT.Q.AVG")  # longer-term HICP expectation
    exp_q = {}
    for p, v in spf.items():  # SPF periods look like 2025-Q3
        exp_q[p] = v
    out = {}
    for geo, area in (("NL", "NL"), ("EU", "U2")):
        nom = fetch.ecb("IRS", f"M.{area}.L.L40.CI.0000.EUR.N.Z")
        s = {}
        for m, v in nom.items():
            q = fetch.to_quarter_label(m + "-01")
            e = exp_q.get(q)
            if e is None:  # carry the last survey forward
                prior = [k for k in exp_q if k <= q]
                e = exp_q[max(prior)] if prior else None
            if e is not None:
                s[m] = v - e
        out[f"{geo}.real_rate"] = s
    out["US.real_rate"] = fetch.to_month(fetch.fred("DFII10"))
    return out


def c_capital_stock():
    out = {}
    rows = fetch.eurostat("nama_10_nfa_st", geo=["NL", EU], unit="CRC_MEUR", nace_r2="TOTAL",
                          asset10=["N11N", "N111N", "N11MN", "N1132N", "N1171N", "N1173N"])
    stock = {}
    for dims, p, v in rows:
        stock.setdefault(geo_label(dims["geo"]), {}).setdefault(p, {})[dims["asset10"]] = v
    for g, years in stock.items():
        ict, sw, ip_ = {}, {}, {}
        for y, a in years.items():
            if a.get("N11MN") and "N1132N" in a:
                ict[y] = a["N1132N"] / a["N11MN"] * 100
            if "N1173N" in a and a.get("N1171N") is not None and (a["N1173N"] + a["N1171N"]):
                sw[y] = a["N1173N"] / (a["N1173N"] + a["N1171N"]) * 100
            if "N1173N" in a and "N1171N" in a and a.get("N11N") and "N111N" in a:
                ip_[y] = (a["N1173N"] + a["N1171N"]) / (a["N11N"] - a["N111N"]) * 100
        out[f"{g}.ict_equipment_share"] = ict
        out[f"{g}.software_share_ip"] = sw
        out[f"{g}.swrd_share_nonres"] = ip_
    bea = fetch.bea_fixed_assets(["k1ntotl1ep00", "k1ntotl1eq00", "k1ntotl1ens0",
                                  "k1ntotl1rd00", "k1ntotl1es00"])
    ep, eq, sw_, rd, es = (bea[k] for k in ("k1ntotl1ep00", "k1ntotl1eq00", "k1ntotl1ens0",
                                            "k1ntotl1rd00", "k1ntotl1es00"))
    out["US.ict_equipment_share"] = {y: ep[y] / eq[y] * 100 for y in ep if eq.get(y)}
    out["US.software_share_ip"] = {y: sw_[y] / (sw_[y] + rd[y]) * 100 for y in sw_
                                   if y in rd and (sw_[y] + rd[y])}
    out["US.swrd_share_nonres"] = {y: (sw_[y] + rd[y]) / es[y] * 100 for y in sw_
                                   if y in rd and es.get(y)}
    return out


def c_energy():
    out = {}
    # electricity: monthly net production (GWh), growth over 12 months of the 12-month total
    rows = fetch.eurostat("nrg_cb_pem", geo=["NL", EU], siec="TOTAL", unit="GWH",
                          sinceTimePeriod="2000-01")
    for g, s in by_geo(rows).items():
        out[f"{geo_label(g)}.electricity"] = s
    rows = fetch.eurostat("nrg_bal_s", geo=["NL", EU], nrg_bal="GAE", siec="TOTAL", unit="KTOE")
    for g, s in by_geo(rows).items():
        out[f"{geo_label(g)}.energy"] = s
    eia = fetch.eia_bulk(["TOTAL.ELETPUS.M", "TOTAL.TETCBUS.M"])
    out["US.electricity"] = eia.get("TOTAL.ELETPUS.M", {})
    out["US.energy"] = eia.get("TOTAL.TETCBUS.M", {})
    return out


def c_lfs_occupations():
    rows = fetch.eurostat("lfsq_eegais", geo=["NL", EU], sex="T", unit="THS_PER",
                          isco08=ISCO_GROUPS + ["TOTAL"], age=LFS_AGES, sinceTimePeriod="2011-Q1")
    out = {}
    for dims, p, v in rows:
        out.setdefault(f'{geo_label(dims["geo"])}.lfs.{dims["isco08"]}.{dims["age"]}', {})[p] = v
    return out


def c_nl_spotlight():
    out = {}
    for key, (code, _) in NL_SPOTLIGHT.items():
        s = fetch.cbs("86320NED", {"Geslacht": "T001038", "Persoonskenmerken": "T009002",
                                   "Beroep": code}, "WerkzameBeroepsbevolking_1")
        out[f"NL.occ.{key}"] = {p: v for p, v in s.items() if "-Q" in p}
    return out


def c_nl_jobs():
    out = {}
    for ik, i in NL_JOB_INDUSTRIES.items():
        got = fetch.cbs_rows("83451NED", {"KenmerkenBaan": list(NL_JOB_AGES),
                                          "BedrijfstakkenBranchesSBI2008": i},
                             "BanenZonderSeizoenscorrectie_2", by="KenmerkenBaan")
        for a, s in got.items():
            out[f"NL.jobs.{ik}.{NL_JOB_AGES[a]}"] = {p: v for p, v in s.items()
                                                    if len(p) == 7 and "-Q" not in p and p >= "2016"}
    return out


def c_us_canaries():
    out = {}
    rows = fetch.stanford_csv("canaries_by_exposure_results.zip", "canaries_by_exposure.csv")
    for r in rows:
        m = r["observation_date"][:7]
        for q in range(1, 6):
            col = next(k for k in r if k.startswith(f"Quintile {q}"))
            v = fetch.num(r[col])
            if v is not None:
                out.setdefault(f"US.canary.q{q}.all", {})[m] = v
    rows = fetch.stanford_csv("canaries_age_by_exposure_results.zip", "canaries_age_by_exposure.csv")
    ages = {"Early Career 1 (22-25)": "22-25", "Early Career 2 (26-30)": "26-30",
            "Senior (50+)": "50+"}
    for r in rows:
        q = int(r["exposure_quintile"].split()[1])
        for col, a in ages.items():
            v = fetch.num(r.get(col))
            if v is not None:
                out.setdefault(f"US.canary.q{q}.{a}", {})[r["observation_date"][:7]] = v
    # Stanford's four spotlight occupations, by age
    for key, name in US_SPOTLIGHT.items():
        for r in fetch.stanford_csv(f"canaries_{name}_results.zip", f"canaries_{name}.csv"):
            for col, a in ages.items():
                v = fetch.num(r.get(col))
                if v is not None:
                    out.setdefault(f"US.occ.{key}.{a}", {})[r["observation_date"][:7]] = v
    return out


def c_adoption():
    out = {}
    rows = fetch.eurostat("isoc_ai_iaiu", unit="PC_IND", indic_is=ADOPTION_INDICATORS,
                          ind_type=ADOPTION_GROUPS)
    for dims, p, v in rows:
        g, m = geo_label(dims["geo"]), f'genai.{dims["indic_is"]}.{dims["ind_type"]}'
        if g in ("NL", "EU") or m in ADOPTION_HEADLINE:
            out.setdefault(f"{g}.{m}", {})[p] = v
    rows = fetch.eurostat("isoc_eb_ai", unit="PC_ENT", size_emp="GE10", indic_is=FIRM_INDICATORS)
    for dims, p, v in rows:
        g, m = geo_label(dims["geo"]), f'firms.{dims["indic_is"]}'
        if g in ("NL", "EU") or m in ADOPTION_HEADLINE:
            out.setdefault(f"{g}.{m}", {})[p] = v
    for c, s in fetch.indeed_ai_share(INDEED_COUNTRIES).items():
        out[f"{c}.ai_postings"] = s
    return out


COLLECTORS = [c_gdp, c_productivity, c_tfp, c_capital_share, c_real_rate, c_capital_stock,
              c_energy, c_lfs_occupations, c_nl_spotlight, c_nl_jobs, c_us_canaries, c_adoption]


# ------------------------------------------------------------ the store ---

def latest(rows):
    """{series: {period: value}} from the append-only rows (latest row wins)."""
    out = {}
    for r in rows:
        out.setdefault(r["series"], {})[r["period"]] = r["value"]
    return out


def load():
    return latest(datastore.read_jsonl(SERIES_STORE))


def store_new(fetched, have, today):
    new = []
    for sid, s in sorted(fetched.items()):
        old = have.get(sid, {})
        for p in sorted(s):
            v = round(float(s[p]), 6)
            if p not in old or abs(old[p] - v) > 1e-9 * max(1.0, abs(v)):
                new.append({"series": sid, "period": p, "value": v, "fetched": today})
    return new


def refresh_exposure(dry):
    occ = fetch.ilo_exposure()
    if len(occ) < 300:
        raise RuntimeError(f"ILO exposure file looks wrong: {len(occ)} occupations")
    rows = [{**o, "source": "ILO Working Paper 140 (Gmyrek et al., 2025)", "url": fetch.ILO_URL}
            for o in sorted(occ, key=lambda o: o["isco"])]
    if not dry:
        old = datastore.read_jsonl(EXPOSURE_STORE)
        if old != rows:
            datastore.write_jsonl(EXPOSURE_STORE, rows)
    return len(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", help="comma-separated collector names (c_gdp,...) or series prefixes")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ls", action="store_true")
    ap.add_argument("--dump", help="also write what was fetched to this JSON file (offline work)")
    a = ap.parse_args()
    if a.ls:
        for sid, s in sorted(load().items()):
            print(f"{sid:40s} {len(s):5d}  {min(s)} .. {max(s)}  last={s[max(s)]:.4g}")
        return
    today = date.today().isoformat()
    fetched, failed = {}, []
    for c in COLLECTORS:
        if a.only and c.__name__ not in a.only.split(","):
            continue
        t0 = time.time()
        try:
            got = c()
            got = {k: v for k, v in got.items() if v}
            fetched.update(got)
            print(f"{c.__name__}: {len(got)} series, {sum(len(v) for v in got.values())} points "
                  f"({time.time() - t0:.1f}s)")
        except Exception as e:  # one source down must not stop the others
            failed.append(c.__name__)
            print(f"{c.__name__}: FAILED {e}", file=sys.stderr)
    for r in REFERENCES:
        fetched.setdefault(r["id"], {})[r["period"]] = r["value"]
    if a.dump:
        import json
        Path(a.dump).write_text(json.dumps(fetched))
    have = {} if a.dry_run else load()
    new = store_new(fetched, have, today)
    print(f"{len(new)} new or revised observations")
    if not a.dry_run and new:
        datastore.append_jsonl(SERIES_STORE, new)
    if not a.only:
        try:
            print(f"exposure: {refresh_exposure(a.dry_run)} ISCO-08 occupations")
        except Exception as e:
            failed.append("exposure")
            print(f"exposure: FAILED {e}", file=sys.stderr)
    if not a.dry_run:
        import evidence
        rows = evidence.score_all(load())
        datastore.write_jsonl(EVIDENCE_STORE, rows)
        print(f"evidence: {len(rows)} rows")
    if failed:
        print(f"failed: {', '.join(failed)}", file=sys.stderr)
        sys.exit(1 if len(failed) == len(COLLECTORS) else 0)


if __name__ == "__main__":
    main()
