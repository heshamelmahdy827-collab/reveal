"""REVEAL - low/zero carbon proposals: baseline (GBE 609 factors) + reduction scenarios.
Reads reveal-4d geometry/mapping/schedule. Usage: python scenarios.py <reveal-4d> <out dir>
Every assumption is in the CONSTANTS block; change and re-run.
"""
import json, glob, math, sys, csv, collections, datetime as dt
# usage: python 2026-11-28_carbon-scenarios.py ../reveal-4d out
REPO, OUT = sys.argv[1], sys.argv[2]
TODAY = dt.date(2026, 11, 28)

# ---------- baseline factors: GBE 609 (Dr. Ashraf Kamal) ----------
F_CONC = 300.0       # kgCO2e/m3 ready-mix (lecture typical)
F_STEEL = 2340.0     # kgCO2e/t  rebar, Egypt (Session 03 slide 21)
F_BRICK = 229.0      # kgCO2e/t  sintered bricks, Egypt (Session 03)
# masonry as built at Reveal (site, H. Mahdy 2026-11-28): hollow clay brick (طوب طفلي مفرغ);
# solid clay in 3 courses at fill/finish level, and in bathrooms, kitchens and light wells.
RHO_HOLLOW, RHO_SOLID = 1.30, 1.80   # t/m3 brick unit, Egyptian commercial clay bricks 1.31-1.86 (ASSJM 2025)
MORTAR_SHARE, RHO_MORTAR, F_MORTAR = 0.20, 2.0, 200.0  # m3/m3 ASSUMED, t/m3, kgCO2e/t (ICE v3 1:3 CEM I)
COURSES_SHARE = 0.07                 # 3 courses x ~7 cm of ~3.0 m storey height
WET_SHARE = {"RES": 0.25, "MALL": 0.10}  # share of walls in wet rooms / light wells ASSUMED
def wall_factor(rho):                # kgCO2e per m3 of wall
    return (1-MORTAR_SHARE)*rho*F_BRICK + MORTAR_SHARE*RHO_MORTAR*F_MORTAR
F_WALL_HOLLOW, F_WALL_SOLID = wall_factor(RHO_HOLLOW), wall_factor(RHO_SOLID)
F_WALL_AAC = 0.95*0.600*280 + 0.05*RHO_MORTAR*F_MORTAR   # AAC 600 kg/m3 x 0.28 + thin-bed mortar
F_ALU = 8500.0       # kgCO2e/t  aluminium (lecture)
F_GLASS = 35.0       # kgCO2e/m2 glazing (lecture)
REBAR = {"Slab": 100, "Drop": 100, "Beam": 150, "Column": 180, "Footing": 80, "RetWall": 100}  # kg/m3 ASSUMED
ALU_WIN = 10.0       # kg/m2 window ASSUMED
ALU_RAIL = 1.5       # kg/m top rail ASSUMED
GRID = 0.50          # kgCO2e/kWh (lecture); 2025 measured ~0.44
YEARS = 50           # study period (lecture example 2)
EUI = {"RES": 114.0, "MALL": 150.0, "BASEMENT": 20.0}  # kWh/m2.yr: RES = Cairo base case (Nafeaa/Mohamed/Fatouh 2020); MALL = lecture typical; BASEMENT ASSUMED
PV_KWP_M2, PV_YIELD = 0.16, 1500.0  # lecture values (measured Cairo 1,665-1,685)
TARIFF = 2.2         # EGP/kWh marginal residential ~6th bracket ASSUMED for savings

def area(p):
    return abs(sum(p[i][0]*p[(i+1) % len(p)][1] - p[(i+1) % len(p)][0]*p[i][1] for i in range(len(p)))) / 2
def sides(p):
    return [math.dist(p[i], p[(i+1) % len(p)]) for i in range(len(p))]

mapping = json.load(open(f"{REPO}/data/mapping.json"))
acts = json.load(open(f"{REPO}/data/schedule.json"))["activities"]
def future_share(aid):
    a = acts.get(aid)
    if not a or not a.get("s") or not a.get("f"):
        return 1.0
    s, f = dt.date.fromisoformat(a["s"]), dt.date.fromisoformat(a["f"])
    if TODAY <= s: return 1.0
    if TODAY > f: return 0.0
    return ((f - TODAY).days + 1) / ((f - s).days + 1)

# material buckets: kgCO2e total and kgCO2e still to be built
mat = collections.defaultdict(lambda: [0.0, 0.0])
qty = collections.Counter()
slab_lv = collections.defaultdict(collections.Counter)
for fpath in sorted(glob.glob(f"{REPO}/data/geometry/*.json")):
    d = json.load(open(fpath)); b = d["building"]
    for e in d["elements"]:
        if e.get("hide"): continue
        c, h, p = e["cat"], e["z1"] - e["z0"], e["p"]; a = area(p); s = sides(p)
        if c == "Slab": slab_lv[b][e["lv"]] += a
        key = "|".join([b, e["lv"], c, e.get("zn", ""), e.get("part", "")]) if b != "SITE" else f"SITE|{e['lv']}|{c}"
        fs = future_share(mapping.get(key, ""))
        add = {}
        if c in REBAR:
            if c == "Beam" and (len(p) != 4 or min(s) > 0.6): continue
            if c == "Footing" and a >= 200: continue
            v = a*h; add = {"concrete": v*F_CONC, "steel": v*REBAR[c]/1000*F_STEEL}
            qty["conc_m3"] += v; qty["steel_t"] += v*REBAR[c]/1000
        elif c == "BlockWall":
            v = a*h; kind = "MALL" if b == "MALL" else "RES"
            solid = COURSES_SHARE + (1-COURSES_SHARE)*WET_SHARE[kind]
            add = {"masonry": v*(solid*F_WALL_SOLID + (1-solid)*F_WALL_HOLLOW), "masonry_hollow": v*(1-solid)*F_WALL_HOLLOW}
            qty["wall_m3"] += v; qty["wall_hollow_m3"] += v*(1-solid)
        elif c == "Window":
            f = max(s)*h; add = {"glass": f*F_GLASS, "aluminium": f*ALU_WIN/1000*F_ALU}; qty["win_m2"] += f
        elif c == "Railing":
            f = max(s)*h; add = {"glass": f*F_GLASS}; qty["railglass_m2"] += f
        elif c == "TopRail":
            add = {"aluminium": max(s)*ALU_RAIL/1000*F_ALU}
        elif c in ("Paving", "Curb"):
            add = {"concrete": a*h*F_CONC}
        for m_, v in add.items():
            mat[m_][0] += v; mat[m_][1] += v*fs

T = lambda kg: kg/1000
emb_total = sum(v[0] for k, v in mat.items() if k != "masonry_hollow"); emb_future = sum(v[1] for k, v in mat.items() if k != "masonry_hollow")

# ---------- GFA & operational ----------
res_groups = [b for b in slab_lv if b[:2] in ("EB", "NB", "SB", "WB") and "SUB" not in b]
gfa_res = sum(sum(v for lv, v in slab_lv[b].items()) for b in res_groups)      # GF..5F slabs + RF rooms ~ floor areas
m = slab_lv["MALL"]
gfa_mall = m["B1"] + m["GF"] + m["FF"] + m["SF"]                              # GF..TF floors (slab above B1 = GF floor ...)
gfa_base = m["B1"] + sum(slab_lv[b]["BM"] for b in slab_lv if "SUB" in b)     # basements: mall B1 + residential BM roof
kwh = {"RES": gfa_res*EUI["RES"], "MALL": gfa_mall*EUI["MALL"], "BASEMENT": gfa_base*EUI["BASEMENT"]}
kwh_total = sum(kwh.values())
op_year = T(kwh_total*GRID)
roof_res = sum(slab_lv[b]["5F"] for b in res_groups); roof_mall = m["TF"]

# ---------- scenarios ----------
rows = []
def addrow(code, name, module, t_saved, note):
    rows.append({"code": code, "name": name, "module": module, "tCO2e": round(t_saved), "note": note})

# embodied (only the part not yet built)
cf, sf, mf, af, gf = (mat[k][1] for k in ("concrete", "steel", "masonry", "aluminium", "glass"))
E3_eff = 0.08                    # structural optimisation (volume) ASSUMED
e3 = (cf + sf) * E3_eff
cf2, sf2 = cf*(1-E3_eff), sf*(1-E3_eff)
e1 = cf2 * 0.40                  # CEM III/A (>=50% GGBS) concrete -40%
e2 = sf2 * (1 - 1500/2340)       # rebar with EPD 1,500 kgCO2e/t (EAF/recycled)
e4 = mat["masonry_hollow"][1] * (1 - F_WALL_AAC/F_WALL_HOLLOW)  # AAC replaces the hollow clay part only (solid stays in wet areas / base courses)
e5 = af * 0.50                   # aluminium >=50% recycled ASSUMED
addrow("E1", "Low-carbon concrete CEM III/A", "A1-A3", T(e1), "remaining concrete x -40%")
addrow("E2", "Rebar with EPD (EAF/recycled)", "A1-A3", T(e2), "2,340 -> 1,500 kgCO2e/t")
addrow("E3", "Structural optimisation", "A1-A3", T(e3), "-8% concrete+steel volume")
addrow("E4", "AAC instead of hollow clay brick", "A1-A3", T(e4), f"{F_WALL_HOLLOW:.0f} -> {F_WALL_AAC:.0f} kgCO2e/m3 wall, hollow part only")
addrow("E5", "Recycled-content aluminium", "A1-A3", T(e5), "-50% factor")

# operational (per year, then x YEARS)
res_k, mall_k = kwh["RES"], kwh["MALL"]
o1 = res_k*0.20 + mall_k*0.10                     # envelope / passive
res_k1, mall_k1 = res_k*0.80, mall_k*0.90
o2 = res_k1*0.15 + mall_k1*0.15                   # efficient HVAC + LED
res_k2, mall_k2 = res_k1*0.85, mall_k1*0.85
o3 = res_k2*0.05 + mall_k2*0.10                   # smart controls / BMS
res_k3, mall_k3 = res_k2*0.95, mall_k2*0.90
o4 = res_k3*0.10*0.70                             # solar water heaters: DHW 10% of res, 70% solar
res_k4 = res_k3 - o4
pv_res = roof_res*0.50*PV_KWP_M2*PV_YIELD
pv_mall = roof_mall*0.60*PV_KWP_M2*PV_YIELD
pv_car = 3000*PV_KWP_M2*PV_YIELD                  # 3,000 m2 PV canopies over parking/walkways ASSUMED
for code, name, k, note in [("O1", "Envelope: insulation, shading, cool/green roof", o1, "res -20%, mall -10%"),
                            ("O2", "Efficient HVAC (inverter/VRF) + LED", o2, "-15%"),
                            ("O3", "Smart controls: BMS, smart meters, sensors", o3, "res -5%, mall -10%"),
                            ("O4", "Solar water heaters", o4, "70% of DHW (10% of res use)"),
                            ("O5", "Rooftop PV (residential + mall)", pv_res+pv_mall, f"{(roof_res*0.5+roof_mall*0.6)*PV_KWP_M2:,.0f} kWp"),
                            ("O6", "PV canopies on site", pv_car, "3,000 m2 ASSUMED")]:
    addrow(code, name, "B6", T(k*GRID)*YEARS, f"{k/1e6:.2f} GWh/yr; {note}")
demand_after = res_k4 + mall_k3 + kwh["BASEMENT"]
net_after = max(demand_after - pv_res - pv_mall - pv_car, 0)

summary = {
    "embodied_total_t": round(T(emb_total)), "embodied_future_t": round(T(emb_future)),
    "embodied_by_material_t": {k: [round(T(v[0])), round(T(v[1]))] for k, v in mat.items()},
    "wall_factors_kg_m3": {"hollow": round(F_WALL_HOLLOW), "solid": round(F_WALL_SOLID), "aac": round(F_WALL_AAC)},
    "qty": {k: round(v) for k, v in qty.items()},
    "gfa_m2": {"res": round(gfa_res), "mall": round(gfa_mall), "basement": round(gfa_base)},
    "kwh_year": {k: round(v) for k, v in kwh.items()}, "op_t_year": round(op_year), "op_t_50y": round(op_year*YEARS),
    "roof_m2": {"res": round(roof_res), "mall": round(roof_mall)},
    "demand_after_gwh": round(demand_after/1e6, 2), "pv_gwh": round((pv_res+pv_mall+pv_car)/1e6, 2),
    "net_grid_after_gwh": round(net_after/1e6, 2), "net_op_t_year_after": round(T(net_after*GRID)),
    "rows": rows,
}
# per-apartment illustration: 100 m2 flat
base_apt = 100*EUI["RES"]; after_apt = base_apt*0.80*0.85*0.95 - base_apt*0.80*0.85*0.95*0.10*0.70
summary["apt100"] = {"kwh_base": round(base_apt), "kwh_after": round(after_apt),
                     "egp_saved_year": round((base_apt-after_apt)*TARIFF), "t_saved_year": round((base_apt-after_apt)*GRID/1000, 2)}
emb_red = sum(r["tCO2e"] for r in rows if r["module"] == "A1-A3")
op_red = sum(r["tCO2e"] for r in rows if r["module"] == "B6")
wlc = T(emb_total) + op_year*YEARS
summary["wlc_base_t"] = round(wlc)
summary["wlc_after_t"] = round(wlc - emb_red - op_red)
summary["emb_red_t"], summary["op_red_t"] = emb_red, op_red
import os; os.makedirs(OUT, exist_ok=True)
json.dump(summary, open(f"{OUT}/scenarios.json", "w"), indent=1, ensure_ascii=False)
with open(f"{OUT}/scenarios.csv", "w", newline="", encoding="utf-8") as fh:
    w = csv.DictWriter(fh, fieldnames=["code", "name", "module", "tCO2e", "note"]); w.writeheader(); w.writerows(rows)
print(json.dumps({k: v for k, v in summary.items() if k != "rows"}, indent=1))
for r in rows: print(r)
