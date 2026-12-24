"""Single source for TASKS.json and PROGRESS.md. Edit here, then run this file."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
T = [  # id, workstream, task, status, evidence, what is left
 ("M0-1", "Orchestrator", "Audit repository, verify every cached file, Git checkpoint", "COMPLETE", "519 of 519 files match SHA-256. Tag original-v4. 36 original tests and 3 Node checks pass", ""),
 ("M1-1", "Data acquisition", "Resumable collector for missing race data", "TESTED", "Dry run lists 276 downloads. Planner unit tested", "Real download not run: providers are blocked in the build workspace"),
 ("M1-2", "Data acquisition", "Practice, qualifying, sprint and full telemetry", "NOT_STARTED", "", "Needs downloads. Telemetry for every race is large, so estimate and approve first"),
 ("M1-3", "Data acquisition", "Results from 1950 onward", "VALIDATED", "1,172 races from F1DB. All driver season totals since 1991 rebuild exactly from race points", ""),
 ("M2-1", "Data engineering", "Validated Parquet and DuckDB store with quality report", "VALIDATED", "Sprint-adjusted points match official totals exactly in 2025 and 2026", ""),
 ("M3-1", "Mathematics", "Leakage-safe snapshots, baselines, written protocol", "VALIDATED", "Future-corruption test passes. Protocol committed before scoring", ""),
 ("M3-3", "Research", "Library of 40 sources with search", "TESTED", "research/library.json, docs/RESEARCH_SUMMARY.md", "23 sources were read as an abstract or in part"),
 ("M3-2", "Mathematics", "Statistics lab: six studies", "TESTED", "Estimators match SciPy or hand calculations. docs/MATHEMATICS.md", "Sensor fusion covers five minutes of one race"),
 ("M4-1", "Classical ML", "Conditional logits and LightGBM", "VALIDATED", "reports/race_model.json", "XGBoost, CatBoost, SVM and others not added: no evidence they would answer a new question"),
 ("M4-2", "Deep learning", "PyTorch GRU with field attention", "VALIDATED", "Beats baseline on 47 unseen races", "GPU path not run. TFT, GNN, VAE and self-supervised models need more data to be worth testing"),
 ("M5-1", "Race prediction", "Win, podium, top ten, finish position", "VALIDATED", "docs/VALIDATION_REPORT.md", "Safety car and overtake forecasts not built"),
 ("M5-6", "Race prediction", "Winner and retirement before the start", "VALIDATED", "Clean test on 182 races, 2014 to 2022. docs/PROTOCOL_V6.md", "No forecast for a race whose grid is not in F1DB yet"),
 ("M5-2", "Strategy", "Tyre wear, pit loss, one and two-stop simulation", "TESTED", "Wear by age measured on 93 races. docs/TYRES.md", "Planner ignores traffic and rivals. Compounds only for 2025 and 2026"),
 ("M5-8", "Strategy", "Pace three to five laps ahead", "VALIDATED", "Beats no change in 2024, 2025 and 2026. reports/tyre_model_v6.json", "2025 and 2026 were used seasons. Wear adds nothing"),
 ("M5-7", "Strategy", "Next-lap pit model", "VALIDATED", "Beats the tyre-age table on 2024 folds, 2025 and 2026. reports/pit_model_v6.json", "2025 and 2026 were used seasons, so those are development scores"),
 ("M5-3", "Driver intelligence", "Pace, team-mate, consistency, rating", "TESTED", "Drivers page", "Wet-weather and overtaking measures not built"),
 ("M5-4", "Driver intelligence", "Driver fingerprint on real telemetry", "BLOCKED", "", "Archive holds five minutes of one race"),
 ("M5-5", "Championship", "Title simulation with backtest", "VALIDATED", "Beat the leader rule on 2014 to 2022, tied the points-gap rule. The simpler rule is the default", "Rescored after the audit with the calendar known at each date. The gap rule is overconfident near the end of a season"),
 ("M6-1", "Physics", "Point-mass lap simulation, tyre and bicycle models", "TESTED", "29 analytic tests", "Not validated: 5 to 6 s slower than real laps"),
 ("M6-2", "Hybrid energy", "2014 to 2025 and 2026 energy rules", "TESTED", "Energy balance closes. Limits sourced in docs/ENERGY_SYSTEMS.md", "Two regulation values unconfirmed. MATLAB not run"),
 ("M6-3", "CFD and CAD", "Solved wing-in-ground-effect study", "TESTED", "27 converged SU2 runs. Lift matches NASA. docs/CFD_GUIDE.md", "Drag 8 to 13% high. Values below 0.2 chords depend on the mesh. Two-dimensional only"),
 ("M7-1", "Digital twin and RL", "Full-field race simulator and trained pit agent", "TESTED", "docs/SIMULATOR.md. Ties the baseline on real races", "Rivals do not react. One wear rate. The agent lost to one stop at mid-race"),
 ("M8-1", "Backend", "Versioned read-only API", "TESTED", "Endpoint, bad-input and host tests", ""),
 ("M8-2", "MLOps", "CI on Linux and Windows, security scans, Docker, signed releases", "TESTED", "GitHub Actions", "Release workflow not run yet. No drift monitoring or retraining schedule"),
 ("M9-1", "Frontend", "16 pages in five areas on real data", "TESTED", "tests/browser_check.py at 1440 and 390 px", "The directive lists 35 screens. Related ones are combined"),
 ("M9-2", "Frontend", "3D wing and 3D circuits", "TESTED", "26 outlines within 0.5% of the official length. tests/test_circuit.py", "No 3D car. Start line confirmed at Melbourne only. Car positions are estimates"),
 ("M9-3", "AI race engineer", "Explain forecast changes from the model", "TESTED", "/explain endpoint", "No chat or language model"),
 ("M10-1", "Independent auditor", "Audit by a separate agent", "COMPLETE", "docs/AUDIT.md. Test scores reproduced. All ten findings fixed or disclosed", "The fixes were checked by tests, not by a second audit"),
 ("M10-2", "Independent auditor", "Audit of version 6", "COMPLETE", "docs/AUDIT_V6.md, scripts/audit_v6.py. Headline scores rebuilt and matched. No critical finding", "The builder made the fixes and tested them. The auditor did not look again"),
 ("M11-1", "Release", "Documentation and release archive", "TESTED", "scripts/make_release.py. The archive was unpacked, installed and tested in an empty folder", "Windows scripts not run on Windows"),
]
KEYS = ("id", "workstream", "task", "status", "evidence", "remaining")
FIELDS = ("id", "title", "priority", "dependencies", "status", "acceptance", "files", "commands", "tests", "results", "limitations", "next")
STATES = ("COMPLETE", "VALIDATED", "TESTED", "IMPLEMENTED", "IN_PROGRESS", "BLOCKED", "NOT_STARTED")
GRADES = ("GREEN", "YELLOW", "RED", "BLOCKED")


def text(v):
    return "; ".join(map(str, v)) if isinstance(v, list) else str(v)


def cell(v):
    return text(v).replace("|", "/").replace("\n", " ")


def agents():
    """Tasks of version 7. Every agent keeps its own file in AGENT_REPORTS, so nobody edits a shared list."""
    rows, blockers = [], []
    for file in sorted((ROOT / "AGENT_REPORTS").glob("*.json")):
        d = json.loads(file.read_text(encoding="utf8"))
        for t in d["tasks"]:
            lost = [f for f in FIELDS if f not in t]
            if lost or t["status"] not in STATES:
                raise SystemExit(f"{file.name}, {t.get('id')}: missing {lost} or unknown status {t.get('status')}")
            rows.append(dict(version=7, agent=d["agent"], roles=d["roles"], **{f: t[f] for f in FIELDS}))
        blockers += [dict(b, agent=d["agent"]) for b in d.get("blockers", [])]
    ids = [r["id"] for r in rows]
    if len(ids) != len(set(ids)):
        raise SystemExit("Two tasks share an id")
    return rows, blockers


def matrix():
    """The release gates. GREEN is written only by the independent auditor, in AGENT_REPORTS/gates.json, with the check that he ran himself."""
    file = ROOT / "AGENT_REPORTS" / "gates" / "gates.json"
    if not file.exists():
        return
    gates = json.loads(file.read_text(encoding="utf8"))["gates"]
    if any(g["grade"] not in GRADES or not g["evidence"] for g in gates):
        raise SystemExit("Every gate needs a known grade and evidence")
    count = ", ".join(f"{sum(g['grade'] == k for g in gates)} {k.lower()}" for k in GRADES)
    out = ["# Acceptance matrix, version 7", "", "GREEN: implemented, run, tested, documented, and checked again by the independent auditor. YELLOW: partial or uncertain. RED: missing or broken. BLOCKED: needs something from outside.", "",
           f"{len(gates)} gates: {count}.", "", "| Gate | Grade | Evidence | What is left |", "|---|---|---|---|", *[f"| {cell(g['gate'])} | **{g['grade']}** | {cell(g['evidence'])} | {cell(g.get('left', ''))} |" for g in gates], ""]
    (ROOT / "ACCEPTANCE_MATRIX.md").write_text("\n".join(out), encoding="utf8")


def main():
    old = [dict(zip(KEYS, t, strict=True)) for t in T]
    new, _ = agents()
    (ROOT / "TASKS.json").write_text(json.dumps(dict(version_7=new, versions_5_and_6=old), indent=1, ensure_ascii=False), encoding="utf8")
    out = ["# Progress", "", "Generated by `scripts/tasks.py`. The release gates are in [ACCEPTANCE_MATRIX.md](ACCEPTANCE_MATRIX.md).", "", "# Version 7", "", "TESTED means that the author's tests pass. It is not yet an independent check.", ""]
    for status in STATES:
        some = [r for r in new if r["status"] == status]
        if some:
            out += [f"## {status.replace('_', ' ').capitalize()}", "", "| Task | Agent | Result | Limits | Next |", "|---|---|---|---|---|", *[f"| {r['id']} {cell(r['title'])} | {r['agent']} | {cell(r['results'])} | {cell(r['limitations'])} | {cell(r['next'])} |" for r in some], ""]
    out += ["# Versions 5 and 6", "", "COMPLETE or VALIDATED means checked against evidence, not just written.", ""]
    for status in STATES:
        some = [r for r in old if r["status"] == status]
        if some:
            out += [f"## {status.replace('_', ' ').capitalize()}, before version 7", "", "| Task | Evidence | What is left |", "|---|---|---|", *[f"| {r['id']} {r['task']} | {r['evidence']} | {r['remaining']} |" for r in some], ""]
    (ROOT / "PROGRESS.md").write_text("\n".join(out), encoding="utf8")
    matrix()


if __name__ == "__main__":
    main()
