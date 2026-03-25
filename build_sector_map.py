"""
build_sector_map.py — Step 14: Interactive sector visualization

Generates a self-contained HTML file with:
  1. Spider/mind-map view: Sector hub → regulatory clusters → company nodes
  2. UK geographic map view: Companies plotted by postcode
  3. Colour coding: Green (available), Amber (watch), Red (PE-backed/acquired)
  4. Click-to-expand company cards with financials, directors, valuation

Reads enriched_companies.json + bolt_on_analysis.json (same as build_excel).
Outputs: output/sector_map.html (single self-contained file)
"""

import json
import os
import re
import html
import config as cfg

# Directory where this script lives (for locating d3.min.js)
_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


# EV/EBITDA multiples by SIC sector group for implied valuation
SECTOR_MULTIPLES = {
    "construction":  {"low": 4, "mid": 5.5, "high": 7},
    "services":      {"low": 5, "mid": 7,   "high": 9},
    "manufacturing": {"low": 4, "mid": 6,   "high": 8},
    "technology":    {"low": 7, "mid": 10,  "high": 14},
    "healthcare":    {"low": 6, "mid": 9,   "high": 12},
    "default":       {"low": 4, "mid": 6,   "high": 8},
}


def _get_sector_type(sic_codes):
    """Map SIC codes to a broad sector group for multiples."""
    if not sic_codes:
        return "default"
    sic1 = str(sic_codes[0])[:2]
    mapping = {
        "41": "construction", "42": "construction", "43": "construction",
        "62": "technology", "63": "technology",
        "86": "healthcare", "87": "healthcare", "88": "healthcare",
        "10": "manufacturing", "20": "manufacturing", "22": "manufacturing",
        "25": "manufacturing", "27": "manufacturing", "28": "manufacturing",
    }
    return mapping.get(sic1, "services")


def _classify(c):
    """Classify company as available/watch/acquired."""
    pe = c.get("pe_likelihood", "Low")
    corp = c.get("corporate_owner", False)
    if pe in ("High",) or (corp and pe == "Medium"):
        return "acquired"
    acq_score = c.get("acquisition_score", 0) or 0
    if acq_score >= 50:
        return "available"
    return "watch"


def _fmt_currency(val):
    """Format number as £ currency."""
    if val is None:
        return "N/A"
    if val >= 1_000_000:
        return f"\u00a3{val/1_000_000:.1f}M"
    if val >= 1_000:
        return f"\u00a3{val/1_000:.0f}K"
    return f"\u00a3{val:,.0f}"


def _get_postcode(c):
    """Extract postcode from registered address."""
    addr = c.get("registered_office_address", {})
    if isinstance(addr, dict):
        return addr.get("postal_code", "")
    return ""


def build_sector_map(companies, sector_label="", bolt_on_data=None):
    """Build the interactive HTML visualization."""
    nodes = []
    for c in companies:
        sics = c.get("sic_codes", [])
        sector_type = _get_sector_type(sics)
        multiples = SECTOR_MULTIPLES.get(sector_type, SECTOR_MULTIPLES["default"])

        rev_base = None
        fin = c.get("financials", {})
        if isinstance(fin, dict):
            rev_est = fin.get("revenue_estimate", {})
            if isinstance(rev_est, dict):
                rev_base = rev_est.get("revenue_base")
        rev_base = rev_base or c.get("rev_base") or c.get("rev_actual")

        ebitda = None
        if isinstance(fin, dict):
            eb = fin.get("ebitda_estimate", {})
            if isinstance(eb, dict):
                ebitda = eb.get("ebitda_base")
        ebitda = ebitda or c.get("ebitda_base")

        ev_low = ev_mid = ev_high = None
        if ebitda and ebitda > 0:
            ev_low = ebitda * multiples["low"]
            ev_mid = ebitda * multiples["mid"]
            ev_high = ebitda * multiples["high"]

        classification = _classify(c)
        postcode = _get_postcode(c)

        # Director info
        dirs = c.get("directors", [])
        dir_name = ""
        dir_age = None
        for d in dirs:
            if d.get("resigned_on") is None:
                dir_name = d.get("name", "")
                dob = d.get("date_of_birth", {})
                if dob and dob.get("year"):
                    import datetime
                    dir_age = datetime.date.today().year - dob["year"]
                break

        # Competitor info
        comp_analysis = c.get("competitor_analysis", {})
        competitors = comp_analysis.get("competitor_map", [])[:3] if isinstance(comp_analysis, dict) else []

        # Digital health / recurring revenue
        dh = c.get("digital_health", {})
        if not isinstance(dh, dict):
            dh = {}
        recurring_band = dh.get("recurring_revenue_band", "Low")
        recurring_signals = dh.get("recurring_revenue_signals", [])
        li_employees = dh.get("linkedin_employee_count")
        li_activity = dh.get("linkedin_activity", {})
        if not isinstance(li_activity, dict):
            li_activity = {}

        nodes.append({
            "id": c.get("company_number", ""),
            "name": c.get("company_name", ""),
            "sic": ", ".join(sics[:2]),
            "age": c.get("company_age_years", 0),
            "directors": c.get("director_count", 0),
            "dirName": dir_name,
            "dirAge": dir_age,
            "revenue": rev_base,
            "revenueStr": _fmt_currency(rev_base),
            "ebitda": ebitda,
            "ebitdaStr": _fmt_currency(ebitda),
            "evLow": _fmt_currency(ev_low),
            "evMid": _fmt_currency(ev_mid),
            "evHigh": _fmt_currency(ev_high),
            "acqScore": c.get("acquisition_score", 0) or 0,
            "grade": c.get("acquisition_grade", ""),
            "sellIntent": (c.get("sell_intent") or {}).get("sell_intent_score", 0),
            "sellBand": (c.get("sell_intent") or {}).get("sell_intent_band", ""),
            "classification": classification,
            "postcode": postcode,
            "pe": c.get("pe_likelihood", "Low"),
            "owner": c.get("owner_name", ""),
            "family": bool(c.get("is_family")),
            "employees": c.get("estimated_employees"),
            "liEmployees": li_employees,
            "recurringBand": recurring_band,
            "recurringSignals": recurring_signals,
            "liActivity": li_activity.get("activity_level", "Unknown"),
            "liSignals": li_activity.get("signals", []),
            "liNewBiz": li_activity.get("new_business_mentions", 0),
            "liHiring": li_activity.get("hiring_mentions", 0),
            "liGrowth": li_activity.get("growth_mentions", 0),
            "competitors": [{"name": comp.get("company_name", ""), "dist": comp.get("distance_miles")} for comp in competitors],
        })

    sector_label_safe = html.escape(sector_label)
    nodes_json = json.dumps(nodes)

    # Stats for the header
    available = sum(1 for n in nodes if n["classification"] == "available")
    watch = sum(1 for n in nodes if n["classification"] == "watch")
    acquired = sum(1 for n in nodes if n["classification"] == "acquired")

    html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{sector_label_safe} — PE Sector Map</title>
<style>
* {{ margin: 0; padding: 0; box-sizing: border-box; }}
body {{ font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; background: #0a0e1a; color: #e0e0e0; overflow: hidden; }}
#header {{ position: fixed; top: 0; left: 0; right: 0; z-index: 100; background: linear-gradient(135deg, #1a1f3a 0%, #0d1025 100%); padding: 12px 24px; display: flex; align-items: center; justify-content: space-between; border-bottom: 1px solid #2a3050; }}
#header h1 {{ font-size: 18px; color: #fff; font-weight: 600; }}
#header .stats {{ display: flex; gap: 16px; font-size: 13px; }}
.stat {{ padding: 4px 12px; border-radius: 12px; font-weight: 500; }}
.stat.green {{ background: #0d3320; color: #4ade80; }}
.stat.amber {{ background: #3d2e0a; color: #fbbf24; }}
.stat.red {{ background: #3d0a0a; color: #f87171; }}
#controls {{ position: fixed; top: 52px; left: 0; right: 0; z-index: 99; background: #111528; padding: 8px 24px; display: flex; gap: 12px; align-items: center; border-bottom: 1px solid #1e2340; }}
#controls button {{ padding: 6px 16px; border-radius: 6px; border: 1px solid #2a3050; background: #1a1f3a; color: #a0a8c0; cursor: pointer; font-size: 12px; transition: all 0.2s; }}
#controls button:hover, #controls button.active {{ background: #2a3060; color: #fff; border-color: #4a5080; }}
#search {{ padding: 6px 12px; border-radius: 6px; border: 1px solid #2a3050; background: #0d1025; color: #e0e0e0; font-size: 12px; width: 200px; }}
#canvas {{ position: fixed; top: 96px; left: 0; right: 0; bottom: 0; }}
svg {{ width: 100%; height: 100%; }}
.node circle {{ cursor: pointer; stroke-width: 2; transition: all 0.2s; }}
.node circle:hover {{ stroke-width: 3; filter: brightness(1.3); }}
.node text {{ font-size: 10px; fill: #a0a8c0; pointer-events: none; }}
.link {{ stroke: #1e2340; stroke-opacity: 0.6; }}
.hub {{ fill: #3b82f6; stroke: #60a5fa; }}
.available {{ fill: #22c55e; stroke: #4ade80; }}
.watch {{ fill: #eab308; stroke: #fbbf24; }}
.acquired {{ fill: #ef4444; stroke: #f87171; }}
#card {{ position: fixed; right: 20px; top: 110px; width: 340px; background: #1a1f3a; border: 1px solid #2a3050; border-radius: 12px; padding: 20px; display: none; z-index: 200; box-shadow: 0 8px 32px rgba(0,0,0,0.4); max-height: calc(100vh - 130px); overflow-y: auto; }}
#card h2 {{ font-size: 16px; color: #fff; margin-bottom: 12px; }}
#card .row {{ display: flex; justify-content: space-between; padding: 6px 0; border-bottom: 1px solid #1e2340; font-size: 13px; }}
#card .label {{ color: #7a8090; }}
#card .value {{ color: #e0e0e0; font-weight: 500; }}
#card .value.green {{ color: #4ade80; }}
#card .value.red {{ color: #f87171; }}
#card .value.amber {{ color: #fbbf24; }}
#card .section {{ margin-top: 12px; padding-top: 8px; border-top: 1px solid #2a3050; }}
#card .section h3 {{ font-size: 13px; color: #60a5fa; margin-bottom: 8px; }}
.tag {{ display: inline-block; padding: 2px 8px; border-radius: 4px; font-size: 11px; margin: 2px; }}
.tag.green {{ background: #0d3320; color: #4ade80; }}
.tag.amber {{ background: #3d2e0a; color: #fbbf24; }}
.tag.red {{ background: #3d0a0a; color: #f87171; }}
</style>
</head>
<body>

<div id="header">
  <h1>{sector_label_safe} — PE Sector Map</h1>
  <div class="stats">
    <span class="stat green">{available} Available</span>
    <span class="stat amber">{watch} Watch</span>
    <span class="stat red">{acquired} PE-Backed</span>
    <span class="stat" style="background:#1a1f3a;color:#60a5fa;">{len(nodes)} Total</span>
  </div>
</div>

<div id="controls">
  <button id="btnSpider" class="active" onclick="setView('spider')">Spider Map</button>
  <button id="btnGeo" onclick="setView('geo')">UK Map</button>
  <button id="btnRollup" onclick="setView('rollup')">Roll-Up Map</button>
  <button id="btnAll" class="active" onclick="toggleFilter('all')">All</button>
  <button id="btnAvail" onclick="toggleFilter('available')">Available</button>
  <button id="btnWatch" onclick="toggleFilter('watch')">Watch</button>
  <button id="btnAcq" onclick="toggleFilter('acquired')">Acquired</button>
  <input id="search" type="text" placeholder="Search companies..." oninput="filterSearch(this.value)">
</div>

<div id="canvas"></div>

<div id="card">
  <h2 id="cardTitle"></h2>
  <div id="cardBody"></div>
</div>

<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.8.5/d3.min.js"></script>
<script>
const DATA = {nodes_json};
const SECTOR = "{sector_label_safe}";
let currentView = "spider";
let currentFilter = "all";
let searchTerm = "";

// UK postcode to approximate lat/lon (simplified)
const PC_REGIONS = {{
  "AB":{{lat:57.15,lon:-2.1}},"AL":{{lat:51.75,lon:-0.34}},"B":{{lat:52.48,lon:-1.9}},
  "BA":{{lat:51.38,lon:-2.36}},"BB":{{lat:53.76,lon:-2.48}},"BD":{{lat:53.8,lon:-1.76}},
  "BH":{{lat:50.72,lon:-1.88}},"BL":{{lat:53.58,lon:-2.43}},"BN":{{lat:50.83,lon:-0.14}},
  "BR":{{lat:51.4,lon:0.06}},"BS":{{lat:51.45,lon:-2.59}},"BT":{{lat:54.6,lon:-5.93}},
  "CA":{{lat:54.66,lon:-2.92}},"CB":{{lat:52.2,lon:0.12}},"CF":{{lat:51.48,lon:-3.18}},
  "CH":{{lat:53.19,lon:-2.89}},"CM":{{lat:51.73,lon:0.47}},"CO":{{lat:51.89,lon:0.9}},
  "CR":{{lat:51.37,lon:-0.1}},"CT":{{lat:51.28,lon:1.08}},"CV":{{lat:52.41,lon:-1.51}},
  "CW":{{lat:53.1,lon:-2.44}},"DA":{{lat:51.44,lon:0.21}},"DD":{{lat:56.46,lon:-2.97}},
  "DE":{{lat:52.92,lon:-1.47}},"DG":{{lat:55.07,lon:-3.6}},"DH":{{lat:54.78,lon:-1.57}},
  "DL":{{lat:54.52,lon:-1.55}},"DN":{{lat:53.52,lon:-1.13}},"DT":{{lat:50.71,lon:-2.44}},
  "DY":{{lat:52.51,lon:-2.08}},"E":{{lat:51.55,lon:-0.06}},"EC":{{lat:51.52,lon:-0.09}},
  "EH":{{lat:55.95,lon:-3.19}},"EN":{{lat:51.65,lon:-0.08}},"EX":{{lat:50.72,lon:-3.53}},
  "FK":{{lat:56.0,lon:-3.78}},"FY":{{lat:53.82,lon:-3.05}},"G":{{lat:55.86,lon:-4.25}},
  "GL":{{lat:51.86,lon:-2.24}},"GU":{{lat:51.24,lon:-0.77}},"HA":{{lat:51.58,lon:-0.34}},
  "HD":{{lat:53.65,lon:-1.78}},"HG":{{lat:54.0,lon:-1.54}},"HP":{{lat:51.75,lon:-0.74}},
  "HR":{{lat:52.06,lon:-2.72}},"HS":{{lat:57.76,lon:-7.02}},"HU":{{lat:53.74,lon:-0.33}},
  "HX":{{lat:53.73,lon:-1.86}},"IG":{{lat:51.56,lon:0.08}},"IP":{{lat:52.06,lon:1.16}},
  "IV":{{lat:57.48,lon:-4.22}},"KA":{{lat:55.46,lon:-4.63}},"KT":{{lat:51.38,lon:-0.31}},
  "KW":{{lat:58.44,lon:-3.09}},"KY":{{lat:56.2,lon:-3.15}},"L":{{lat:53.41,lon:-2.98}},
  "LA":{{lat:54.05,lon:-2.8}},"LD":{{lat:52.25,lon:-3.38}},"LE":{{lat:52.63,lon:-1.13}},
  "LL":{{lat:53.12,lon:-3.83}},"LN":{{lat:53.23,lon:-0.54}},"LS":{{lat:53.8,lon:-1.55}},
  "LU":{{lat:51.88,lon:-0.42}},"M":{{lat:53.48,lon:-2.24}},"ME":{{lat:51.35,lon:0.52}},
  "MK":{{lat:52.04,lon:-0.76}},"ML":{{lat:55.78,lon:-3.99}},"N":{{lat:51.57,lon:-0.1}},
  "NE":{{lat:54.98,lon:-1.61}},"NG":{{lat:52.95,lon:-1.15}},"NN":{{lat:52.24,lon:-0.9}},
  "NP":{{lat:51.59,lon:-2.99}},"NR":{{lat:52.63,lon:1.3}},"NW":{{lat:51.55,lon:-0.17}},
  "OL":{{lat:53.54,lon:-2.11}},"OX":{{lat:51.75,lon:-1.26}},"PA":{{lat:55.84,lon:-4.43}},
  "PE":{{lat:52.57,lon:-0.24}},"PH":{{lat:56.69,lon:-3.43}},"PL":{{lat:50.39,lon:-4.14}},
  "PO":{{lat:50.8,lon:-1.09}},"PR":{{lat:53.76,lon:-2.7}},"RG":{{lat:51.45,lon:-0.97}},
  "RH":{{lat:51.12,lon:-0.19}},"RM":{{lat:51.56,lon:0.18}},"S":{{lat:53.38,lon:-1.47}},
  "SA":{{lat:51.62,lon:-3.94}},"SE":{{lat:51.48,lon:-0.06}},"SG":{{lat:51.9,lon:-0.2}},
  "SK":{{lat:53.39,lon:-2.16}},"SL":{{lat:51.51,lon:-0.65}},"SM":{{lat:51.36,lon:-0.17}},
  "SN":{{lat:51.56,lon:-1.78}},"SO":{{lat:50.92,lon:-1.4}},"SP":{{lat:51.07,lon:-1.8}},
  "SR":{{lat:54.91,lon:-1.38}},"SS":{{lat:51.54,lon:0.71}},"ST":{{lat:52.98,lon:-2.18}},
  "SW":{{lat:51.46,lon:-0.17}},"SY":{{lat:52.71,lon:-2.75}},"TA":{{lat:51.02,lon:-3.1}},
  "TD":{{lat:55.6,lon:-2.43}},"TF":{{lat:52.68,lon:-2.49}},"TN":{{lat:51.13,lon:0.26}},
  "TQ":{{lat:50.46,lon:-3.56}},"TR":{{lat:50.26,lon:-5.05}},"TS":{{lat:54.57,lon:-1.23}},
  "TW":{{lat:51.45,lon:-0.33}},"UB":{{lat:51.54,lon:-0.44}},"W":{{lat:51.52,lon:-0.18}},
  "WA":{{lat:53.39,lon:-2.59}},"WC":{{lat:51.52,lon:-0.12}},"WD":{{lat:51.66,lon:-0.4}},
  "WF":{{lat:53.68,lon:-1.5}},"WN":{{lat:53.55,lon:-2.63}},"WR":{{lat:52.19,lon:-2.22}},
  "WS":{{lat:52.58,lon:-1.97}},"WV":{{lat:52.59,lon:-2.13}},"YO":{{lat:53.96,lon:-1.08}},
  "ZE":{{lat:60.15,lon:-1.15}},
  "SC":{{lat:55.95,lon:-3.19}},"NI":{{lat:54.6,lon:-5.93}},
}};

function pcToCoord(pc) {{
  if (!pc) return null;
  pc = pc.toUpperCase().replace(/\\s+/g, "");
  for (let len = 2; len >= 1; len--) {{
    const prefix = pc.substring(0, len);
    if (PC_REGIONS[prefix]) return PC_REGIONS[prefix];
  }}
  return null;
}}

function getFiltered() {{
  return DATA.filter(d => {{
    if (currentFilter !== "all" && d.classification !== currentFilter) return false;
    if (searchTerm && !d.name.toLowerCase().includes(searchTerm.toLowerCase())) return false;
    return true;
  }});
}}

function showCard(d) {{
  const card = document.getElementById("card");
  const title = document.getElementById("cardTitle");
  const body = document.getElementById("cardBody");
  title.textContent = d.name;
  const cls = d.classification;
  const clsColor = cls === "available" ? "green" : cls === "watch" ? "amber" : "red";
  const clsLabel = cls === "available" ? "Available to Buy" : cls === "watch" ? "Watch List" : "PE-Backed / Acquired";

  let compHtml = "";
  if (d.competitors && d.competitors.length > 0) {{
    compHtml = '<div class="section"><h3>Nearest Competitors</h3>' +
      d.competitors.map(c => `<div class="row"><span class="label">${{c.name}}</span><span class="value">${{c.dist ? c.dist.toFixed(1) + " mi" : "—"}}</span></div>`).join("") + "</div>";
  }}

  body.innerHTML = `
    <div class="row"><span class="label">Status</span><span class="tag ${{clsColor}}">${{clsLabel}}</span></div>
    <div class="row"><span class="label">Reg. No.</span><span class="value">${{d.id}}</span></div>
    <div class="row"><span class="label">SIC</span><span class="value">${{d.sic || "—"}}</span></div>
    <div class="row"><span class="label">Age</span><span class="value">${{d.age}} years</span></div>
    <div class="row"><span class="label">Directors</span><span class="value">${{d.directors}}</span></div>
    <div class="row"><span class="label">Lead Director</span><span class="value">${{d.dirName || "—"}}${{d.dirAge ? " ("+d.dirAge+")" : ""}}</span></div>
    <div class="row"><span class="label">Employees</span><span class="value">${{d.employees || "—"}}</span></div>
    <div class="row"><span class="label">Family Business</span><span class="value">${{d.family ? "Yes" : "No"}}</span></div>
    <div class="row"><span class="label">LinkedIn Employees</span><span class="value">${{d.liEmployees || "—"}}</span></div>
    <div class="row"><span class="label">LinkedIn Activity</span><span class="value ${{d.liActivity === "Very Active" ? "green" : d.liActivity === "Active" ? "green" : d.liActivity === "Some Activity" ? "amber" : ""}}">${{d.liActivity}}${{d.liNewBiz > 0 ? " | " + d.liNewBiz + " wins" : ""}}${{d.liHiring > 0 ? " | " + d.liHiring + " hiring" : ""}}${{d.liGrowth > 0 ? " | " + d.liGrowth + " growth" : ""}}</span></div>
    <div class="row"><span class="label">Recurring Revenue</span><span class="value ${{d.recurringBand === "High" ? "green" : d.recurringBand === "Medium" ? "amber" : ""}}">${{d.recurringBand}}</span></div>
    <div class="section"><h3>Financials</h3>
      <div class="row"><span class="label">Revenue</span><span class="value">${{d.revenueStr}}</span></div>
      <div class="row"><span class="label">EBITDA</span><span class="value">${{d.ebitdaStr}}</span></div>
    </div>
    <div class="section"><h3>Implied Valuation (EV)</h3>
      <div class="row"><span class="label">Low</span><span class="value">${{d.evLow}}</span></div>
      <div class="row"><span class="label">Mid</span><span class="value green">${{d.evMid}}</span></div>
      <div class="row"><span class="label">High</span><span class="value">${{d.evHigh}}</span></div>
    </div>
    <div class="section"><h3>PE Assessment</h3>
      <div class="row"><span class="label">Acq. Score</span><span class="value">${{d.acqScore}}/100 (${{d.grade}})</span></div>
      <div class="row"><span class="label">Sell Intent</span><span class="value">${{d.sellIntent}} (${{d.sellBand}})</span></div>
      <div class="row"><span class="label">PE Likelihood</span><span class="value ${{d.pe === "High" ? "red" : d.pe === "Medium" ? "amber" : "green"}}">${{d.pe}}</span></div>
      <div class="row"><span class="label">Owner</span><span class="value">${{d.owner || "—"}}</span></div>
    </div>
    ${{compHtml}}
    <div class="row" style="margin-top:12px;"><span class="label">Location</span><span class="value">${{d.postcode || "—"}}</span></div>
  `;
  card.style.display = "block";
}}

// ── Spider Map View ──
function drawSpider() {{
  const container = document.getElementById("canvas");
  container.innerHTML = "";
  const width = container.clientWidth;
  const height = container.clientHeight;

  const svg = d3.select("#canvas").append("svg").attr("width", width).attr("height", height);
  const g = svg.append("g");

  // Zoom
  svg.call(d3.zoom().scaleExtent([0.3, 5]).on("zoom", (e) => g.attr("transform", e.transform)));

  const filtered = getFiltered();

  // Build nodes: hub + companies
  const hubNode = {{ id: "hub", name: SECTOR, type: "hub", fx: width/2, fy: height/2 }};
  const companyNodes = filtered.map(d => ({{ ...d, type: "company" }}));
  const allNodes = [hubNode, ...companyNodes];
  const links = companyNodes.map(d => ({{ source: "hub", target: d.id }}));

  const sim = d3.forceSimulation(allNodes)
    .force("link", d3.forceLink(links).id(d => d.id).distance(d => {{
      const t = companyNodes.find(n => n.id === d.target.id || n.id === d.target);
      return t && t.classification === "available" ? 120 : 180;
    }}))
    .force("charge", d3.forceManyBody().strength(-200))
    .force("center", d3.forceCenter(width/2, height/2))
    .force("collision", d3.forceCollide().radius(25));

  const link = g.selectAll(".link").data(links).join("line").attr("class", "link");

  const node = g.selectAll(".node").data(allNodes).join("g").attr("class", "node");

  node.append("circle")
    .attr("r", d => {{
      if (d.type === "hub") return 30;
      const rev = d.revenue || 0;
      return Math.max(8, Math.min(22, rev / 200000));
    }})
    .attr("class", d => d.type === "hub" ? "hub" : d.classification)
    .on("click", (e, d) => {{ if (d.type !== "hub") showCard(d); }});

  node.append("text")
    .attr("dy", d => d.type === "hub" ? 4 : -12)
    .attr("text-anchor", "middle")
    .text(d => {{
      if (d.type === "hub") return d.name;
      return d.name.length > 25 ? d.name.substring(0, 23) + "..." : d.name;
    }})
    .style("font-size", d => d.type === "hub" ? "13px" : "9px")
    .style("fill", d => d.type === "hub" ? "#fff" : "#a0a8c0")
    .style("font-weight", d => d.type === "hub" ? "bold" : "normal");

  // Drag
  node.call(d3.drag()
    .on("start", (e, d) => {{ if (!e.active) sim.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y; }})
    .on("drag", (e, d) => {{ d.fx = e.x; d.fy = e.y; }})
    .on("end", (e, d) => {{ if (!e.active) sim.alphaTarget(0); if (d.type !== "hub") {{ d.fx = null; d.fy = null; }} }}));

  sim.on("tick", () => {{
    link.attr("x1", d => d.source.x).attr("y1", d => d.source.y).attr("x2", d => d.target.x).attr("y2", d => d.target.y);
    node.attr("transform", d => `translate(${{d.x}},${{d.y}})`);
  }});
}}

// ── UK Map View ──
function drawGeoMap() {{
  const container = document.getElementById("canvas");
  container.innerHTML = "";
  const width = container.clientWidth;
  const height = container.clientHeight;

  const svg = d3.select("#canvas").append("svg").attr("width", width).attr("height", height);
  const g = svg.append("g");

  svg.call(d3.zoom().scaleExtent([0.5, 8]).on("zoom", (e) => g.attr("transform", e.transform)));

  // Simple UK outline (approximate bounding box projection)
  const latMin = 49.9, latMax = 60.8, lonMin = -8.2, lonMax = 1.8;
  const mapW = width * 0.6, mapH = height * 0.85;
  const offsetX = width * 0.2, offsetY = height * 0.05;

  function project(lat, lon) {{
    const x = offsetX + ((lon - lonMin) / (lonMax - lonMin)) * mapW;
    const y = offsetY + ((latMax - lat) / (latMax - latMin)) * mapH;
    return [x, y];
  }}

  // Draw approximate UK outline
  const ukOutline = [
    [49.95,-5.7],[50.1,-5.05],[50.27,-4.2],[50.35,-3.55],[50.58,-2.46],[50.63,-1.3],
    [50.77,-0.77],[50.92,0.28],[51.1,1.07],[51.38,1.42],[51.73,1.28],[52.05,1.63],
    [52.49,1.76],[52.95,1.7],[53.1,0.34],[53.41,0.08],[53.74,-0.17],[54.1,0.0],
    [54.5,-0.61],[54.63,-1.17],[55.0,-1.44],[55.35,-1.55],[55.76,-1.81],[55.98,-2.03],
    [55.77,-3.25],[55.86,-4.86],[55.45,-4.97],[55.07,-5.01],[54.63,-5.43],[54.35,-5.55],
    [54.07,-4.68],[54.19,-3.41],[54.0,-3.16],[53.49,-3.07],[53.23,-3.08],[52.92,-3.42],
    [52.38,-4.09],[51.87,-4.97],[51.71,-5.07],[51.63,-3.78],[51.38,-3.3],[51.2,-3.13],
    [51.07,-3.38],[50.78,-3.51],[50.42,-4.36],[50.27,-4.68],[50.1,-5.24],[49.95,-5.7]
  ];

  g.append("path")
    .attr("d", "M" + ukOutline.map(([lat,lon]) => project(lat,lon).join(",")).join("L") + "Z")
    .attr("fill", "#0d1025").attr("stroke", "#2a3050").attr("stroke-width", 1.5);

  // Plot companies
  const filtered = getFiltered();
  filtered.forEach(d => {{
    const coord = pcToCoord(d.postcode);
    if (!coord) return;
    const [x, y] = project(coord.lat, coord.lon);
    // Add small random offset to prevent overlap
    const jx = x + (Math.random() - 0.5) * 12;
    const jy = y + (Math.random() - 0.5) * 12;

    const rev = d.revenue || 0;
    const r = Math.max(5, Math.min(18, rev / 250000));

    g.append("circle")
      .attr("cx", jx).attr("cy", jy).attr("r", r)
      .attr("class", d.classification)
      .style("cursor", "pointer").style("opacity", 0.85)
      .on("click", () => showCard(d));

    g.append("text")
      .attr("x", jx).attr("y", jy - r - 3)
      .attr("text-anchor", "middle").style("font-size", "8px").style("fill", "#7a8090")
      .text(d.name.length > 20 ? d.name.substring(0, 18) + ".." : d.name);
  }});
}}

// ── Roll-Up Map View ──
function drawRollupMap() {{
  const container = document.getElementById("canvas");
  container.innerHTML = "";
  const width = container.clientWidth;
  const height = container.clientHeight;

  const svg = d3.select("#canvas").append("svg").attr("width", width).attr("height", height);
  const g = svg.append("g");
  svg.call(d3.zoom().scaleExtent([0.3, 5]).on("zoom", (e) => g.attr("transform", e.transform)));

  const filtered = getFiltered();
  // Sort by acquisition score — top company is the "platform"
  const sorted = [...filtered].sort((a, b) => (b.acqScore || 0) - (a.acqScore || 0));
  if (sorted.length === 0) return;

  const platform = sorted[0];
  const boltOns = sorted.slice(1);

  // Calculate distance from platform to each bolt-on (using postcodes)
  const platCoord = pcToCoord(platform.postcode);

  function haversine(lat1, lon1, lat2, lon2) {{
    const R = 3959; // miles
    const dLat = (lat2 - lat1) * Math.PI / 180;
    const dLon = (lon2 - lon1) * Math.PI / 180;
    const a = Math.sin(dLat/2)**2 + Math.cos(lat1*Math.PI/180) * Math.cos(lat2*Math.PI/180) * Math.sin(dLon/2)**2;
    return R * 2 * Math.atan2(Math.sqrt(a), Math.sqrt(1-a));
  }}

  // Add distance and filter within 100 miles
  const withDist = boltOns.map(bo => {{
    const boCoord = pcToCoord(bo.postcode);
    let dist = null;
    if (platCoord && boCoord) {{
      dist = haversine(platCoord.lat, platCoord.lon, boCoord.lat, boCoord.lon);
    }}
    return {{ ...bo, distFromPlatform: dist }};
  }}).filter(bo => bo.distFromPlatform !== null && bo.distFromPlatform <= 100)
    .sort((a, b) => a.distFromPlatform - b.distFromPlatform);

  // Combined revenue
  const platRev = platform.revenue || 0;
  const totalBoltOnRev = withDist.reduce((sum, bo) => sum + (bo.revenue || 0), 0);
  const combinedRev = platRev + totalBoltOnRev;

  // Summary text
  g.append("text").attr("x", width/2).attr("y", 30).attr("text-anchor", "middle")
    .style("fill", "#60a5fa").style("font-size", "14px").style("font-weight", "bold")
    .text(`Roll-Up Strategy: ${{platform.name.substring(0,40)}} as Platform`);
  g.append("text").attr("x", width/2).attr("y", 50).attr("text-anchor", "middle")
    .style("fill", "#a0a8c0").style("font-size", "12px")
    .text(`${{withDist.length}} bolt-ons within 100mi | Combined revenue: £${{(combinedRev/1000000).toFixed(1)}}M`);

  // Platform node (centre)
  const platNode = {{ ...platform, type: "platform", fx: width/2, fy: height/2 }};
  const boNodes = withDist.map((bo, i) => ({{ ...bo, type: "bolton" }}));
  const allNodes = [platNode, ...boNodes];
  const links = boNodes.map(bo => ({{ source: platform.id, target: bo.id, dist: bo.distFromPlatform }}));

  const sim = d3.forceSimulation(allNodes)
    .force("link", d3.forceLink(links).id(d => d.id).distance(d => 50 + d.dist * 1.5))
    .force("charge", d3.forceManyBody().strength(-150))
    .force("center", d3.forceCenter(width/2, height/2))
    .force("collision", d3.forceCollide().radius(30));

  const link = g.selectAll(".link").data(links).join("line")
    .attr("stroke", d => d.dist <= 30 ? "#22c55e" : d.dist <= 60 ? "#eab308" : "#444")
    .attr("stroke-opacity", 0.5).attr("stroke-dasharray", d => d.dist > 60 ? "4,4" : "none");

  // Distance labels on links
  const linkLabels = g.selectAll(".link-label").data(links).join("text")
    .attr("text-anchor", "middle").style("fill", "#555").style("font-size", "8px")
    .text(d => `${{d.dist.toFixed(0)}}mi`);

  const node = g.selectAll(".node").data(allNodes).join("g").attr("class", "node");

  node.append("circle")
    .attr("r", d => {{
      if (d.type === "platform") return 28;
      return Math.max(8, Math.min(18, (d.revenue || 0) / 250000));
    }})
    .attr("class", d => d.type === "platform" ? "hub" : d.classification)
    .attr("stroke-width", d => d.type === "platform" ? 3 : 2)
    .style("cursor", "pointer")
    .on("click", (e, d) => showCard(d));

  node.append("text")
    .attr("dy", d => d.type === "platform" ? 4 : -12)
    .attr("text-anchor", "middle")
    .text(d => {{
      const label = d.name.length > 22 ? d.name.substring(0, 20) + ".." : d.name;
      if (d.type === "platform") return "★ " + label;
      return label + (d.distFromPlatform ? ` (${{d.distFromPlatform.toFixed(0)}}mi)` : "");
    }})
    .style("font-size", d => d.type === "platform" ? "11px" : "8px")
    .style("fill", d => d.type === "platform" ? "#fff" : "#a0a8c0")
    .style("font-weight", d => d.type === "platform" ? "bold" : "normal");

  node.call(d3.drag()
    .on("start", (e, d) => {{ if (!e.active) sim.alphaTarget(0.3).restart(); d.fx = d.x; d.fy = d.y; }})
    .on("drag", (e, d) => {{ d.fx = e.x; d.fy = e.y; }})
    .on("end", (e, d) => {{ if (!e.active) sim.alphaTarget(0); if (d.type !== "platform") {{ d.fx = null; d.fy = null; }} }}));

  sim.on("tick", () => {{
    link.attr("x1", d => d.source.x).attr("y1", d => d.source.y).attr("x2", d => d.target.x).attr("y2", d => d.target.y);
    linkLabels.attr("x", d => (d.source.x + d.target.x)/2).attr("y", d => (d.source.y + d.target.y)/2);
    node.attr("transform", d => `translate(${{d.x}},${{d.y}})`);
  }});
}}

function setView(view) {{
  currentView = view;
  document.getElementById("btnSpider").classList.toggle("active", view === "spider");
  document.getElementById("btnGeo").classList.toggle("active", view === "geo");
  document.getElementById("btnRollup").classList.toggle("active", view === "rollup");
  document.getElementById("card").style.display = "none";
  if (view === "spider") drawSpider();
  else if (view === "rollup") drawRollupMap();
  else drawGeoMap();
}}

function toggleFilter(filter) {{
  currentFilter = filter;
  ["btnAll","btnAvail","btnWatch","btnAcq"].forEach(id => document.getElementById(id).classList.remove("active"));
  const map = {{"all":"btnAll","available":"btnAvail","watch":"btnWatch","acquired":"btnAcq"}};
  document.getElementById(map[filter]).classList.add("active");
  if (currentView === "spider") drawSpider();
  else drawGeoMap();
}}

function filterSearch(term) {{
  searchTerm = term;
  if (currentView === "spider") drawSpider();
  else drawGeoMap();
}}

// Initial render
drawSpider();
</script>
</body>
</html>"""

    return html_content


def _slugify(text):
    """Convert sector label to a filesystem-safe slug."""
    slug = text.lower().strip()
    slug = re.sub(r"[^a-z0-9]+", "_", slug)
    return slug.strip("_") or "default"


def _inline_d3(html_content):
    """Replace CDN <script src=d3> with inline D3.js for offline use."""
    d3_path = os.path.join(_SCRIPT_DIR, "d3.min.js")
    if not os.path.exists(d3_path):
        # Try to download it once
        try:
            import urllib.request
            print("  Downloading d3.min.js for offline embedding...")
            urllib.request.urlretrieve(
                "https://cdnjs.cloudflare.com/ajax/libs/d3/7.8.5/d3.min.js",
                d3_path,
            )
        except Exception as e:
            print(f"  Warning: could not download D3.js ({e}), map will need internet")
            return html_content
    with open(d3_path, "r") as f:
        d3_code = f.read()
    return html_content.replace(
        '<script src="https://cdnjs.cloudflare.com/ajax/libs/d3/7.8.5/d3.min.js"></script>',
        f"<script>{d3_code}</script>",
    )


def run():
    """Generate sector map HTML files from enriched data.

    Creates two files:
      - sector_map_<slug>.html  (permanent, per-sector)
      - sector_map.html         (always points to latest scrape)
    """
    enriched_path = os.path.join(cfg.OUTPUT_DIR, cfg.ENRICHED_JSON)
    if not os.path.exists(enriched_path):
        print("  No enriched data found — skipping sector map")
        return None

    with open(enriched_path) as f:
        companies = json.load(f)

    bolt_on_path = os.path.join(cfg.OUTPUT_DIR, "bolt_on_analysis.json")
    bolt_on_data = None
    if os.path.exists(bolt_on_path):
        with open(bolt_on_path) as f:
            bolt_on_data = json.load(f)

    sector_label = getattr(cfg, "SECTOR_LABEL", "Unknown Sector")
    html_content = build_sector_map(companies, sector_label, bolt_on_data)

    # Inline D3.js so the map works when opened as a local file
    html_content = _inline_d3(html_content)

    # Save per-sector named copy (never overwritten by other sectors)
    slug = _slugify(sector_label)
    named_path = os.path.join(cfg.OUTPUT_DIR, f"sector_map_{slug}.html")
    with open(named_path, "w") as f:
        f.write(html_content)
    print(f"  Sector map saved -> {named_path}")

    # Also save as sector_map.html (latest)
    latest_path = os.path.join(cfg.OUTPUT_DIR, "sector_map.html")
    with open(latest_path, "w") as f:
        f.write(html_content)
    print(f"  Latest sector map  -> {latest_path}")

    return named_path
