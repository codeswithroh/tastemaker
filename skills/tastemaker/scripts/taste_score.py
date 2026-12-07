#!/usr/bin/env python3
"""Score a UI project against tastemaker's mechanical checks, 0-100.

Runs the checks that are computations, not opinions, and folds them into one
number you can track over time, gate CI on, or put in a README badge:

    anti-slop    anti_slop_scan.py        (40 pts)  generic AI-UI tells in source
    motion       audit_motion.py          (20 pts)  motion craft failures
    coherence    check_component_coherence.py (20 pts)  mixed icon sets / engines / raw scales
    contrast     check_contrast.py lock gate  (20 pts)  recorded text pairs still clear 4.5:1

What the score is not: a measure of taste. A project can score 100 and still
be dull. It says the mechanical failures are absent, nothing more. When a
project has no .tastemaker/style-lock.md, contrast is reported as "not
measured" and the other three categories are scaled to 100.

Usage:
    python3 taste_score.py src/                       # report
    python3 taste_score.py src/ --json                # machine-readable
    python3 taste_score.py src/ --min 80              # exit 1 below 80 (CI gate)
    python3 taste_score.py src/ --badge taste-score.svg   # write a README badge
    python3 taste_score.py src/ --lock path/to/style-lock.md

The badge is a static SVG. Commit it and add the Markdown line the script
prints; re-run after changes to refresh it.
"""
import argparse
import json
import os
import sys
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import anti_slop_scan  # noqa: E402
import audit_motion  # noqa: E402
import check_component_coherence  # noqa: E402
import check_contrast  # noqa: E402

SITE = "https://www.tastemaker-skill.online/?ref=badge"

# points per category, and what each finding severity costs inside it
CATEGORIES = {
    "anti_slop": {"max": 40, "cost": {"HIGH": 8, "MEDIUM": 3, "LOW": 1}},
    "motion": {"max": 20, "cost": {"HIGH": 5, "MEDIUM": 2, "LOW": 0.5}},
    "coherence": {"max": 20, "cost": {"HIGH": 8, "MEDIUM": 3, "LOW": 1}},
    "contrast": {"max": 20},
}

GRADES = [(95, "A+"), (90, "A"), (80, "B"), (70, "C"), (60, "D"), (0, "F")]
# badge fill per grade; white label text clears 4.5:1 on every one of these
GRADE_FILL = {"A+": "#1a7f37", "A": "#1a7f37", "B": "#3b6e1e", "C": "#8a5a00",
              "D": "#b4400f", "F": "#b42318"}


def grade_of(score):
    for floor, letter in GRADES:
        if score >= floor:
            return letter
    return "F"


def _deduct(findings, cat):
    spec = CATEGORIES[cat]
    lost = sum(spec["cost"].get(f.severity, 0) for f in findings)
    counts = {s: sum(1 for f in findings if f.severity == s) for s in ("HIGH", "MEDIUM", "LOW")}
    return max(0.0, spec["max"] - lost), counts


def _top(findings, limit):
    order = {"HIGH": 0, "MEDIUM": 1, "LOW": 2}
    out = []
    for f in sorted(findings, key=lambda f: order.get(f.severity, 9))[:limit]:
        where = f"{f.path}:{f.line} " if getattr(f, "path", None) else ""
        out.append(f"{f.severity} {where}[{f.rule}] {f.message}")
    return out


def find_lock(paths, explicit):
    if explicit:
        return Path(explicit) if Path(explicit).is_file() else None
    for p in paths:
        start = p if p.is_dir() else p.parent
        for d in [start.resolve(), *start.resolve().parents]:
            candidate = d / ".tastemaker" / "style-lock.md"
            if candidate.is_file():
                return candidate
    return None


def score_project(paths, lock=None, detail=5):
    results = {}

    files = anti_slop_scan.iter_files(paths)
    slop = [f for p in files for f in anti_slop_scan.audit_file(p)]
    pts, counts = _deduct(slop, "anti_slop")
    results["anti_slop"] = {"points": pts, "max": 40, "findings": counts, "top": _top(slop, detail)}

    mfiles = audit_motion.iter_files(paths)
    motion = audit_motion.audit_paths(mfiles)
    pts, counts = _deduct(motion, "motion")
    results["motion"] = {"points": pts, "max": 20, "findings": counts, "top": _top(motion, detail)}

    cfiles = check_component_coherence.iter_files(paths)
    coh = []
    if cfiles:
        coh += check_component_coherence.scan_icon_families(cfiles)
        coh += check_component_coherence.scan_motion_engines(cfiles)
        coh += check_component_coherence.scan_raw_scale_values(cfiles)
    pts, counts = _deduct(coh, "coherence")
    results["coherence"] = {"points": pts, "max": 20, "findings": counts, "top": _top(coh, detail)}

    if lock is None:
        results["contrast"] = {"points": None, "max": 20, "note": "no .tastemaker/style-lock.md found"}
    else:
        try:
            roles, contract = check_contrast.parse_lock(str(lock))
        except ValueError as e:
            results["contrast"] = {"points": None, "max": 20, "note": str(e)}
        else:
            pairs = contract["text_safe"]
            offenders = check_contrast.check_lock_gate(roles, contract)
            if not pairs:
                results["contrast"] = {"points": None, "max": 20,
                                       "note": "style lock records no text-safe pairings"}
            else:
                pts = 20 * (1 - len(offenders) / len(pairs))
                results["contrast"] = {
                    "points": pts, "max": 20, "lock": str(lock),
                    "findings": {"pairs": len(pairs), "failing": len(offenders)},
                    "top": [f"FAIL {o['pair']}: {o['ratio']}:1 ({o['reason']})" for o in offenders[:detail]],
                }

    measured = [r for r in results.values() if r["points"] is not None]
    got = sum(r["points"] for r in measured)
    possible = sum(r["max"] for r in measured)
    score = round(100 * got / possible) if possible else 0
    return {"score": score, "grade": grade_of(score), "files_scanned": len(files),
            "categories": results}


def badge_svg(score, grade):
    label, value = "tastemaker", f"{grade} · {score}"
    lw, vw = 78, 14 + 7 * len(value)
    w = lw + vw
    fill = GRADE_FILL.get(grade, "#b42318")
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="20" role="img" aria-label="{label}: {value}">
<title>{label}: {value}</title>
<clipPath id="r"><rect width="{w}" height="20" rx="3"/></clipPath>
<g clip-path="url(#r)"><rect width="{lw}" height="20" fill="#171f1f"/><rect x="{lw}" width="{vw}" height="20" fill="{fill}"/></g>
<g fill="#ffffff" font-family="Verdana,DejaVu Sans,sans-serif" font-size="11" text-anchor="middle">
<text x="{lw / 2}" y="14">{label}</text><text x="{lw + vw / 2}" y="14">{value}</text></g>
</svg>
"""


def print_report(rep):
    names = {"anti_slop": "anti-slop", "motion": "motion", "coherence": "coherence", "contrast": "contrast"}
    print(f"Taste score: {rep['score']}/100 ({rep['grade']})   {rep['files_scanned']} files scanned\n")
    for key, r in rep["categories"].items():
        if r["points"] is None:
            print(f"  {names[key]:<10}  not measured  ({r['note']})")
            continue
        f = r["findings"]
        if key == "contrast":
            detail = f"{f['pairs'] - f['failing']}/{f['pairs']} text pairs pass"
        else:
            detail = ", ".join(f"{n} {s.lower()}" for s, n in f.items() if n) or "clean"
        print(f"  {names[key]:<10}  {r['points']:>4.0f}/{r['max']:<3} {detail}")
        for line in r.get("top", []):
            print(f"      {line}")
    print("\nMeasures mechanical failures only. A clean score is not a verdict on taste.")


def main(argv=None):
    ap = argparse.ArgumentParser(description="Score a UI project against tastemaker's mechanical checks.")
    ap.add_argument("paths", nargs="+", type=Path, help="Files or directories to score")
    ap.add_argument("--lock", help="Style lock to gate contrast on (default: nearest .tastemaker/style-lock.md)")
    ap.add_argument("--json", action="store_true", help="Print the report as JSON")
    ap.add_argument("--min", type=int, help="Exit 1 if the score is below this")
    ap.add_argument("--badge", type=Path, help="Write an SVG badge to this path")
    ap.add_argument("--detail", type=int, default=5, help="Findings to list per category (default 5)")
    args = ap.parse_args(argv)

    missing = [str(p) for p in args.paths if not p.exists()]
    if missing:
        print(f"Path not found: {', '.join(missing)}", file=sys.stderr)
        return 2

    rep = score_project(args.paths, find_lock(args.paths, args.lock), args.detail)

    if args.json:
        print(json.dumps(rep, indent=2, default=str))
    else:
        print_report(rep)

    if args.badge:
        args.badge.parent.mkdir(parents=True, exist_ok=True)
        args.badge.write_text(badge_svg(rep["score"], rep["grade"]), encoding="utf-8")
        if not args.json:
            print(f"\nBadge written to {args.badge}. Add this to your README:")
            print(f"[![tastemaker score]({args.badge.as_posix()})]({SITE})")

    if args.min is not None and rep["score"] < args.min:
        if not args.json:
            print(f"\nBelow the --min {args.min} floor.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
