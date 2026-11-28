"""REVEAL 4D -> embodied carbon (A1-A3) per element, per activity and per month.
Reads reveal-4d data/geometry, data/mapping.json, data/schedule.json (read-only).
Usage: python carbon4d.py <reveal-4d dir> <out dir>
"""
import json, glob, math, sys, csv, collections, datetime as dt

REPO, OUT = sys.argv[1], sys.argv[2]

# ---- factors (A1-A3) - representative ICE-order values, to be checked against GBE 609 lectures
EF = {
    "concrete": 0.13,     # kgCO2e/kg, RC 32 MPa (datadrivenaec, ICE order)
    "rebar": 1.46,        # kgCO2e/kg
    "block": 80.0,        # kgCO2e/m3 concrete block (60-100 range, mid)
    "aluminium": 8.24,    # kgCO2e/kg
    "glass": 1.25,        # kgCO2e/kg (1.0-1.5 range, mid)
}
RHO_CONC = 2400.0
REBAR = {"Slab": 100, "Drop": 100, "Beam": 150, "Column": 180, "Footing": 80, "RetWall": 100}  # kg/m3 ASSUMED
GLASS_WIN = 0.006 * 2500   # kg/m2, 6 mm single glazing ASSUMED
ALU_WIN = 10.0             # kg aluminium per m2 window ASSUMED
GLASS_RAIL = 0.010 * 2500  # kg/m2, 10 mm Securit (EL-05)
ALU_RAIL = 1.5             # kg/m top rail ASSUMED
PAVER = 2300.0             # kg/m3 interlock / precast kerb, concrete factor

EXCLUDED = {"Stair": "unreliable (model CONTEXT)", "ACPLight": "mall facade PROPOSAL",
            "ACPDark": "mall facade PROPOSAL", "CurtainWall": "mall facade PROPOSAL",
            "Shopfront": "mall facade PROPOSAL", "Coping": "mall facade PROPOSAL",
            "FacadeRAL9010": "paint/plaster - no factor yet", "FacadeRAL7035": "paint/plaster - no factor yet",
            "SteelBox": "small, depth ESTIMATE", "Road": "asphalt factor not set yet",
            "Planter": "soil", "Pool": "basin only", "WindowFrame": "counted in Window (kg/m2)"}

def area(p):
    return abs(sum(p[i][0]*p[(i+1) % len(p)][1] - p[(i+1) % len(p)][0]*p[i][1] for i in range(len(p)))) / 2
def sides(p):
    return [math.dist(p[i], p[(i+1) % len(p)]) for i in range(len(p))]

def element_carbon(e):
    """returns (dict material->kgCO2e, quantity dict) or (None, reason)"""
    c, h = e["cat"], e["z1"] - e["z0"]
    p = e["p"]; a = area(p); s = sides(p)
    if c in EXCLUDED:
        return None, EXCLUDED[c]
    if c in REBAR:
        if c == "Beam" and (len(p) != 4 or min(s) > 0.6):
            return None, "suspect beam outline (polygon / width > 0.6 m)"
        if c == "Footing" and a >= 200:
            return None, "suspect footing outline >= 200 m2"
        v = a * h
        return {"concrete": v*RHO_CONC*EF["concrete"], "rebar": v*REBAR[c]*EF["rebar"]}, {"conc_m3": v, "rebar_t": v*REBAR[c]/1000}
    if c == "BlockWall":
        v = a * h
        return {"block": v*EF["block"]}, {"block_m3": v}
    if c == "Window":
        f = max(s) * h
        return {"glass": f*GLASS_WIN*EF["glass"], "aluminium": f*ALU_WIN*EF["aluminium"]}, {"window_m2": f}
    if c == "Railing":
        f = max(s) * h
        return {"glass": f*GLASS_RAIL*EF["glass"]}, {"railglass_m2": f}
    if c == "TopRail":
        L = max(s)
        return {"aluminium": L*ALU_RAIL*EF["aluminium"]}, {"rail_m": L}
    if c in ("Paving", "Curb"):
        v = a * h
        return {"concrete": v*PAVER*EF["concrete"]}, {"paver_m3": v}
    return None, "no rule"

mapping = json.load(open(f"{REPO}/data/mapping.json"))
sched = json.load(open(f"{REPO}/data/schedule.json"))
acts = sched["activities"]

by_cat = collections.defaultdict(collections.Counter)
by_bld = collections.defaultdict(collections.Counter)
by_act = collections.Counter()
excluded = collections.defaultdict(collections.Counter)
for f in sorted(glob.glob(f"{REPO}/data/geometry/*.json")):
    d = json.load(open(f)); b = d["building"]
    for e in d["elements"]:
        if e.get("hide"):
            continue
        res, q = element_carbon(e)
        if res is None:
            excluded[(e["cat"], q)]["n"] += 1
            excluded[(e["cat"], q)]["V"] += area(e["p"]) * (e["z1"] - e["z0"])
            continue
        kg = sum(res.values())
        by_cat[e["cat"]].update(q); by_cat[e["cat"]]["kg"] += kg
        for m_, v in res.items():
            by_cat[e["cat"]]["kg_" + m_] += v
        grp = b.split("-")[0][:2] if b != "MALL" else "MALL"
        by_bld[b]["kg"] += kg
        key = "|".join([b, e["lv"], e["cat"], e.get("zn", ""), e.get("part", "")]) if b != "SITE" else f"SITE|{e['lv']}|{e['cat']}"
        by_act[mapping.get(key, "UNMAPPED")] += kg

# monthly spread: evenly over the activity's calendar days (same assumption as the viewer)
month = collections.Counter()
for aid, kg in by_act.items():
    a = acts.get(aid)
    if not a or not a.get("s") or not a.get("f"):
        month["undated"] += kg; continue
    s, f = dt.date.fromisoformat(a["s"]), dt.date.fromisoformat(a["f"])
    n = (f - s).days + 1
    for i in range(n):
        day = s + dt.timedelta(days=i)
        month[day.strftime("%Y-%m")] += kg / n

total = sum(by_act.values())
import os; os.makedirs(OUT, exist_ok=True)
with open(f"{OUT}/carbon_by_category.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["category", "quantity", "tCO2e", "share_%"])
    for c, v in sorted(by_cat.items(), key=lambda x: -x[1]["kg"]):
        q = "; ".join(f"{k}={v[k]:.1f}" for k in v if not k.startswith("kg"))
        w.writerow([c, q, round(v["kg"]/1000, 1), round(100*v["kg"]/total, 1)])
with open(f"{OUT}/carbon_by_building.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["building", "tCO2e"])
    for b, v in sorted(by_bld.items(), key=lambda x: -x[1]["kg"]):
        w.writerow([b, round(v["kg"]/1000, 1)])
with open(f"{OUT}/carbon_by_month.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["month", "tCO2e", "cumulative_tCO2e"]); cum = 0
    for mth in sorted(k for k in month if k != "undated"):
        cum += month[mth]; w.writerow([mth, round(month[mth]/1000, 1), round(cum/1000, 1)])
with open(f"{OUT}/carbon_by_activity.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["activity", "name", "start", "finish", "tCO2e"])
    for aid, kg in sorted(by_act.items(), key=lambda x: -x[1]):
        a = acts.get(aid, {})
        w.writerow([aid, a.get("n", ""), a.get("s", ""), a.get("f", ""), round(kg/1000, 2)])
with open(f"{OUT}/excluded.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh); w.writerow(["category", "reason", "elements", "volume_m3"])
    for (c, r), v in sorted(excluded.items()):
        w.writerow([c, r, v["n"], round(v["V"], 1)])

mat = collections.Counter()
for v in by_cat.values():
    for k in v:
        if k.startswith("kg_"): mat[k[3:]] += v[k]
print(f"TOTAL A1-A3: {total/1000:,.0f} tCO2e  undated: {month['undated']/1000:,.0f}")
print("materials:", {k: round(v/1000) for k, v in mat.items()})
for c, v in sorted(by_cat.items(), key=lambda x: -x[1]["kg"]):
    print(f"  {c:10s} {v['kg']/1000:9.0f} t  {100*v['kg']/total:5.1f}%  " + " ".join(f"{k}={v[k]:.0f}" for k in v if not k.startswith('kg')))
