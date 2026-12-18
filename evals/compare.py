#!/usr/bin/env python3
"""Compare variants from scores.json and emit a Markdown decision report."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
import sys
from typing import Any, Dict, List, Optional, Tuple


def _rate(num: int, den: int) -> Optional[float]:
    if den == 0:
        return None
    return (num / den) * 100.0


def _avg(values: List[float]) -> Optional[float]:
    if not values:
        return None
    return sum(values) / len(values)


def _fmt_pct(val: Optional[float]) -> str:
    return "-" if val is None else f"{val:.1f}%"


def _fmt_diff_pct(base: Optional[float], target: Optional[float]) -> str:
    if base is None or target is None:
        return "-"
    diff = target - base
    sign = "+" if diff >= 0 else ""
    return f"{sign}{diff:.1f}%"


def _fmt_num(val: Optional[float], digits: int = 1) -> str:
    return "-" if val is None else f"{val:.{digits}f}"


def _fmt_diff_num(base: Optional[float], target: Optional[float], digits: int = 1) -> str:
    if base is None or target is None:
        return "-"
    diff = target - base
    sign = "+" if diff >= 0 else ""
    return f"{sign}{diff:.{digits}f}"


def summarize_variant(trials: List[dict], variant: str) -> Dict[str, Any]:
    all_trials = [t for t in trials if t["variant"] == variant]
    invalid = [t for t in all_trials if not t.get("evaluation_valid", True)]
    vt = [t for t in all_trials if t.get("evaluation_valid", True)]

    pos_trigger = [t for t in vt if t["l0"]["expect_skill_triggered"] is True]
    extent_trials = [t for t in pos_trigger if "notes_read_extent" in t["l0"]]
    neg_trigger = [t for t in vt if t["l0"]["expect_skill_triggered"] is False]
    contaminated = sum(1 for t in vt if t["l0"]["contaminated"])

    compile_all = [t for t in vt if t["l1"]["compile"]["enabled"]]
    compile_dev = [t for t in compile_all if t["split"] == "dev"]
    compile_holdout = [t for t in compile_all if t["split"] == "holdout"]

    runtime_all = [t for t in vt if t["l1"]["runtime"]["enabled"]]
    static_all = [t for t in vt if t["l1"]["static"]["enabled"]]
    style_all = [t for t in vt if t["l1"].get("style", {}).get("enabled")]
    review_all = [t for t in vt if t["l2"]["review"]["enabled"]]

    overall_dev = [t for t in vt if t["split"] == "dev"]
    overall_holdout = [t for t in vt if t["split"] == "holdout"]
    compile_only = [t for t in compile_all if not t["l1"]["runtime"]["enabled"]]

    wall_times = [t["l3"]["wall_time_sec"] for t in vt if isinstance(t["l3"]["wall_time_sec"], (int, float))]
    tool_calls = [t["l3"]["tool_calls"] for t in vt if isinstance(t["l3"]["tool_calls"], int)]
    thinking_tokens = [
        t["l3"]["thinking_tokens"]
        for t in vt
        if isinstance(t["l3"].get("thinking_tokens"), int)
    ]
    total_tokens = []
    for t in vt:
        tt = t["l3"].get("total_tokens")
        if isinstance(tt, int):
            total_tokens.append(tt)
        elif isinstance(t["l3"]["input_tokens"], int) and isinstance(t["l3"]["output_tokens"], int):
            total_tokens.append(t["l3"]["input_tokens"] + t["l3"]["output_tokens"])

    error_counts: Counter = Counter()
    for t in vt:
        if t["l3"].get("execution_ok") is False:
            error_counts["agent execution failed or timed out"] += 1
        c_code = t["l1"]["compile"].get("error_code")
        if c_code is not None:
            c_msg = t["l1"]["compile"].get("error_message") or ""
            error_counts[f"compile error {c_code} ({c_msg})"] += 1
        elif t["l1"]["compile"].get("enabled") and not t["l1"]["compile"].get("ok"):
            error_counts[f"compile failed ({t['l1']['compile'].get('error_message', 'unknown')})"] += 1

        r_code = t["l1"]["runtime"].get("runtime_error_code")
        if r_code is not None:
            r_msg = t["l1"]["runtime"].get("runtime_error_message") or ""
            error_counts[f"runtime #Error {r_code} ({r_msg})"] += 1
        elif t["l1"]["runtime"].get("timed_out"):
            error_counts["runtime timeout"] += 1
        for rule, detail in t["l1"]["static"].get("details", {}).items():
            if not detail["passed"]:
                error_counts[f"static {rule}: {detail['detail']}"] += 1
        if (t["l1"]["runtime"].get("enabled")
                and t["l1"]["runtime"].get("stdout_match") is False
                and t["l1"]["runtime"].get("returncode") == 0):
            error_counts["example output mismatch"] += 1
        if t["l2"]["review"]["enabled"] and not t["l2"]["review"]["passed"]:
            error_counts["review assertions failed"] += 1

    return {
        "count": len(vt),
        "invalid_count": len(invalid),
        "infrastructure_errors": Counter(t.get("infrastructure_error", "unknown") for t in invalid),
        "compile_only_count": len(compile_only),
        "coverage": {(t["task_id"], t["trial"]) for t in vt},
        "contaminated": contaminated,
        "trigger_recall": _rate(sum(1 for t in pos_trigger if t["l0"]["skill_triggered"]), len(pos_trigger))
        if variant != "baseline"
        else None,
        "false_trigger": _rate(sum(1 for t in neg_trigger if t["l0"]["skill_triggered"]), len(neg_trigger))
        if variant != "baseline"
        else None,
        "notes_read_rate": _rate(sum(1 for t in pos_trigger if t["l0"]["notes_read"]), len(pos_trigger))
        if variant != "baseline"
        else None,
        "notes_full_rate": _rate(sum(t["l0"]["notes_read_extent"] == "full" for t in extent_trials), len(extent_trials))
        if variant != "baseline" else None,
        "notes_partial_rate": _rate(sum(t["l0"]["notes_read_extent"] == "partial" for t in extent_trials), len(extent_trials))
        if variant != "baseline" else None,
        "notes_unknown_rate": _rate(sum(t["l0"]["notes_read_extent"] == "unknown" for t in extent_trials), len(extent_trials))
        if variant != "baseline" else None,
        "notes_before_edit_rate": _rate(
            sum(t["l0"].get("notes_read_before_edit") is True for t in pos_trigger),
            sum(t["l0"].get("notes_read_before_edit") is not None for t in pos_trigger),
        ) if variant != "baseline" else None,
        "compile_dev": _rate(sum(1 for t in compile_dev if t["l1"]["compile"].get("ok")), len(compile_dev)),
        "compile_holdout": _rate(
            sum(1 for t in compile_holdout if t["l1"]["compile"].get("ok")), len(compile_holdout)
        ),
        "runtime_pass": _rate(sum(1 for t in runtime_all if t["l1"]["runtime"].get("ok")), len(runtime_all)),
        "static_pass": _rate(sum(1 for t in static_all if t["l1"]["static"].get("ok")), len(static_all)),
        "style_pass": _rate(sum(1 for t in style_all if t["l1"]["style"].get("ok")), len(style_all)),
        "review_pass": _rate(sum(1 for t in review_all if t["l2"]["review"].get("passed")), len(review_all)),
        "overall_dev": _rate(sum(1 for t in overall_dev if t["overall_pass"]), len(overall_dev)),
        "overall_holdout": _rate(sum(1 for t in overall_holdout if t["overall_pass"]), len(overall_holdout)),
        "avg_wall_sec": _avg(wall_times),
        "avg_tool_calls": _avg(tool_calls),
        "avg_thinking_tokens": _avg(thinking_tokens),
        "avg_tokens": _avg(total_tokens),
        "error_counts": error_counts,
    }


def evaluate_hard_gates(
    summaries: Dict[str, Dict[str, Any]],
    base_variant: str,
    target_variant: str,
) -> List[Tuple[str, str]]:
    gates: List[Tuple[str, str]] = []
    invalid_count = sum(summary["invalid_count"] for summary in summaries.values())
    gates.append(("PASS" if invalid_count == 0 else "FAIL",
                  f"No invalid environment trials (invalid={invalid_count})"))

    # Gate 1: Baseline contamination
    if "baseline" in summaries:
        c = summaries["baseline"]["contaminated"]
        has_evaluable_baseline = summaries["baseline"]["count"] > 0
        gates.append(
            (
                ("PASS" if c == 0 else "FAIL") if has_evaluable_baseline else "INFO",
                f"No observed baseline contamination (detected={c})" if has_evaluable_baseline
                else "Baseline contamination check unavailable (no evaluable trials)",
            )
        )

    tgt = summaries[target_variant]
    base = summaries[base_variant]
    same_coverage = bool(base["coverage"]) and base["coverage"] == tgt["coverage"]
    gates.append(("PASS" if same_coverage else "FAIL", "Same task/trial coverage"))

    # Gate 2: False triggers on negative tasks
    if tgt["false_trigger"] is not None:
        gates.append(
            (
                "PASS" if tgt["false_trigger"] == 0.0 else "FAIL",
                f"Target false trigger rate == 0% (actual={_fmt_pct(tgt['false_trigger'])})",
            )
        )

    # Gate 3: Holdout non-regression (L1 compile & overall)
    if base["compile_holdout"] is not None and tgt["compile_holdout"] is not None:
        ok = tgt["compile_holdout"] >= base["compile_holdout"]
        gates.append(
            (
                "PASS" if ok else "FAIL",
                f"Holdout L1 compile non-regression ({_fmt_pct(tgt['compile_holdout'])} vs {_fmt_pct(base['compile_holdout'])})",
            )
        )
    if base["overall_holdout"] is not None and tgt["overall_holdout"] is not None:
        ok = tgt["overall_holdout"] >= base["overall_holdout"]
        gates.append(
            (
                "PASS" if ok else "FAIL",
                f"Holdout overall non-regression ({_fmt_pct(tgt['overall_holdout'])} vs {_fmt_pct(base['overall_holdout'])})",
            )
        )
    elif base["overall_dev"] is not None and tgt["overall_dev"] is not None:
        ok = tgt["overall_dev"] >= base["overall_dev"]
        gates.append(
            (
                "INFO" if ok else "WARN",
                f"Dev overall comparison (no holdout tasks in run: {_fmt_pct(tgt['overall_dev'])} vs {_fmt_pct(base['overall_dev'])})",
            )
        )

    return gates


def build_report(scores: dict, base_variant: str, target_variant: str) -> str:
    variants: List[str] = scores.get("variants", [])
    trials: List[dict] = scores.get("trials", [])
    v_metrics: Dict[str, dict] = scores.get("variant_metrics", {})

    summaries = {v: summarize_variant(trials, v) for v in variants}

    lines: List[str] = []
    lines.append(
        f"## Eval Summary: `{base_variant}` vs `{target_variant}` "
        f"(`{scores.get('adapter')}` / model=`{scores.get('model') or 'default'}` / trials={scores.get('trials_per_task')})"
    )
    lines.append("")
    lines.append(
        f"Scorer version: {scores.get('scorer_version', 'legacy')}; "
        f"task suite version: {scores.get('task_suite_version', 'legacy')}; "
        f"reasoning effort: {scores.get('effort') or 'default'}."
    )
    lines.append("Pass rates describe configured automated checks, not complete requirement verification. Style is advisory.")
    lines.append("Environment failures and incomplete trials are invalid and excluded from quality rates: " + ", ".join(
        f"{v}={summaries[v]['invalid_count']}" for v in variants
    ) + ".")
    for variant in variants:
        for reason, count in summaries[variant]["infrastructure_errors"].items():
            lines.append(f"- `{variant}`: {reason} ({count} trial(s))")
    lines.append("Read metrics verify reader targets and returned document text, including search excerpts and compound commands. Full text, excerpt-only, and unknown extent are separate; reading does not establish correct application.")
    for variant, source in scores.get("read_reference_sources", {}).items():
        lines.append(f"Read reference (`{variant}`): {source}.")
    lines.append("Compile-only trials (GUI behavior unverified): " + ", ".join(
        f"{v}={summaries[v]['compile_only_count']}" for v in variants
    ) + ".")
    if (scores.get("trials_per_task") or 0) < 3:
        lines.append("Single/few-trial results are diagnostic; use repeated trials and holdout tasks for effectiveness decisions.")
    if not scores.get("scorer_version"):
        lines.append("Legacy scores may include style in overall pass; re-score the run before comparing effectiveness.")
    if scores.get("scorer_version", 0) < 5:
        lines.append("L0 scores predate returned-text verification; re-score the existing logs to include compound commands and excerpts.")
    lines.append("")

    header = ["Metric", *variants, f"diff ({target_variant} - {base_variant})"]
    lines.append("| " + " | ".join(header) + " |")
    lines.append("|---|" + "---:|" * len(variants) + "---:|")

    pct_rows = [
        ("L0 Confirmed Skill Activation/Read (pos)", "trigger_recall"),
        ("L0 False Trigger (neg)", "false_trigger"),
        ("L0 Confirmed hsp-notes.md Read", "notes_read_rate"),
        ("L0 hsp-notes.md Full Text Returned", "notes_full_rate"),
        ("L0 hsp-notes.md Excerpt Only", "notes_partial_rate"),
        ("L0 hsp-notes.md Read Extent Unknown", "notes_unknown_rate"),
        ("L0 hsp-notes.md Read Before First Edit", "notes_before_edit_rate"),
        ("L1 Compile Pass (dev)", "compile_dev"),
        ("L1 Compile Pass (holdout)", "compile_holdout"),
        ("L1 Example Output Pass (HSPCL)", "runtime_pass"),
        ("L1 Static Rules Pass", "static_pass"),
        ("Style Conformance (advisory)", "style_pass"),
        ("L2 Review Assertions Pass", "review_pass"),
        ("Automated Checks Pass (dev)", "overall_dev"),
        ("Automated Checks Pass (holdout)", "overall_holdout"),
    ]
    for label, key in pct_rows:
        vals = [_fmt_pct(summaries[v][key]) for v in variants]
        diff = _fmt_diff_pct(summaries[base_variant][key], summaries[target_variant][key])
        lines.append(f"| {label} | " + " | ".join(vals) + f" | {diff} |")

    num_rows = [
        ("L3 Avg Wall Time (s)", "avg_wall_sec", 1),
        ("L3 Avg Tool Calls", "avg_tool_calls", 1),
        ("L3 Avg Thinking Tokens", "avg_thinking_tokens", 0),
        ("L3 Avg Total Tokens", "avg_tokens", 0),
    ]
    for label, key, digits in num_rows:
        vals = [_fmt_num(summaries[v][key], digits) for v in variants]
        diff = _fmt_diff_num(summaries[base_variant][key], summaries[target_variant][key], digits)
        lines.append(f"| {label} | " + " | ".join(vals) + f" | {diff} |")

    for label, key in (("SKILL.md lines", "skill_md_lines"), ("hsp-notes.md lines", "notes_md_lines")):
        vals = [
            "-" if v_metrics.get(v, {}).get(key) is None else str(v_metrics[v][key])
            for v in variants
        ]
        b_val = v_metrics.get(base_variant, {}).get(key)
        t_val = v_metrics.get(target_variant, {}).get(key)
        diff = _fmt_diff_num(b_val, t_val, 0) if b_val is not None and t_val is not None else "-"
        lines.append(f"| {label} | " + " | ".join(vals) + f" | {diff} |")

    lines.append("")
    lines.append("### Hard Gate Check")
    for status, desc in evaluate_hard_gates(summaries, base_variant, target_variant):
        lines.append(f"- [{status}] {desc}")

    # Per-task breakdown
    task_ids = sorted({t["task_id"] for t in trials})
    lines.append("")
    lines.append("### Per-Task Pass Rate")
    lines.append("| Task | Split | " + " | ".join(variants) + " |")
    lines.append("|---|---|" + "---:|" * len(variants))
    for tid in task_ids:
        split = next(t["split"] for t in trials if t["task_id"] == tid)
        row_vals = []
        for v in variants:
            sub = [t for t in trials if t["variant"] == v and t["task_id"] == tid]
            valid = [t for t in sub if t.get("evaluation_valid", True)]
            passed = sum(1 for t in valid if t["overall_pass"])
            suffix = f"; invalid={len(sub) - len(valid)}" if len(sub) != len(valid) else ""
            row_vals.append(f"{passed}/{len(valid)}{suffix}" if valid else f"invalid={len(sub)}" if sub else "-")
        lines.append(f"| `{tid}` | {split} | " + " | ".join(row_vals) + " |")

    # Top remaining errors for target
    errs: Counter = summaries[target_variant]["error_counts"]
    lines.append("")
    lines.append(f"### Remaining Errors (`{target_variant}`)")
    if errs:
        for msg, count in errs.most_common(10):
            lines.append(f"- `{msg}`: {count}")
    else:
        lines.append("- None")

    return "\n".join(lines) + "\n"


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Compare variants from scores.json.")
    parser.add_argument("run_dir", help="Path to evals/runs/<run_id> (or scores.json).")
    parser.add_argument("--base", default=None, help="Base variant (default: current or first).")
    parser.add_argument("--target", default=None, help="Target variant (default: candidate or last).")
    parser.add_argument("--out", default=None, help="Optional Markdown file path to save report.")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    target = Path(args.run_dir).resolve()
    scores_path = target if target.is_file() else (target / "scores.json")
    if not scores_path.is_file():
        print(f"ERROR: scores.json not found at {scores_path}", file=sys.stderr)
        return 1

    scores = json.loads(scores_path.read_text(encoding="utf-8"))
    variants = scores.get("variants", [])
    if not variants:
        print("ERROR: scores.json has no variants.", file=sys.stderr)
        return 1

    if args.base and args.target:
        base_variant, target_variant = args.base, args.target
    elif "current" in variants and "candidate" in variants:
        base_variant = args.base or "current"
        target_variant = args.target or "candidate"
    else:
        base_variant = args.base or variants[0]
        target_variant = args.target or variants[-1]
    if base_variant not in variants or target_variant not in variants:
        print(f"ERROR: base/target must be in {variants}", file=sys.stderr)
        return 1

    report = build_report(scores, base_variant, target_variant)
    print(report, end="")
    if args.out:
        Path(args.out).write_text(report, encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
