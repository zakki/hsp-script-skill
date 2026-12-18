#!/usr/bin/env python3
"""Score an evaluation run directory deterministically (L0-L3) and write scores.json."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any, Dict, List, Optional

SCRIPT_DIR = Path(__file__).resolve().parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from hsp_toolchain import compile_hsp, discover_toolchain, run_hsp3cl
from static_checks import run_static_rules
from trace_reads import ClaudeReadTracker, first_edit_event, read_evidence, read_kind
from execution_checks import infrastructure_error
from skill_snapshots import load_read_references


ADVISORY_RULES = {"uses_param_prefix", "requires_runtime:hsp3cl"}


def _extract_usage_dicts(obj: Any) -> List[dict]:
    found: List[dict] = []
    if isinstance(obj, dict):
        if any(k in obj for k in ("input_tokens", "output_tokens", "prompt_tokens", "completion_tokens")):
            found.append(obj)
        for v in obj.values():
            found.extend(_extract_usage_dicts(v))
    elif isinstance(obj, list):
        for item in obj:
            found.extend(_extract_usage_dicts(item))
    return found


def parse_trace(trace_path: Path, read_references: Optional[dict] = None) -> Dict[str, Any]:
    """Extract L0 (skill/reference reads) and L3 (tool calls, turns, tokens) from JSONL."""
    if not trace_path.is_file():
        return {
            "events": 0,
            "skill_triggered": False,
            "notes_read": False,
            "tool_calls": 0,
            "turns": 0,
            "input_tokens": None,
            "output_tokens": None,
            "thinking_tokens": None,
            "total_tokens": None,
            "result_response": None,
            "agent_failed": False,
            "skill_read_extent": "none",
            "notes_read_extent": "none",
            "skill_read_before_edit": None,
            "notes_read_before_edit": None,
            "read_evidence": [],
            "skill_listed": None,
        }

    events = 0
    skill_triggered = False
    notes_read = False
    tool_calls = 0
    turns = 0
    seen_agy_tool_steps = set()
    seen_agy_agent_steps = set()
    result_response: Optional[str] = None
    agent_failed = False
    reads = []
    first_edit_line = None
    claude_trace = False
    claude_tools = ClaudeReadTracker(read_references)
    seen_claude_tools = set()
    skill_listed: Optional[bool] = None

    final_input_tokens: Optional[int] = None
    final_output_tokens: Optional[int] = None
    final_thinking_tokens: Optional[int] = None
    final_total_tokens: Optional[int] = None
    sum_input_tokens = 0
    sum_output_tokens = 0
    saw_final_usage = False

    for line_number, raw_line in enumerate(trace_path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        line = raw_line.strip()
        if not line or not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(ev, dict):
            continue
        events += 1
        if first_edit_line is None and first_edit_event(ev):
            first_edit_line = line_number

        # Antigravity CLI (`agy --output-format stream-json`) schema:
        #   {"event": "init" | "step_update" | "result", ...}
        agy_event = str(ev.get("event", "")).lower()
        if agy_event == "step_update" and isinstance(ev.get("step_update"), dict):
            su = ev["step_update"]
            step_idx = su.get("step_index")
            step_type = str(su.get("step_type", "")).lower()
            state = str(su.get("state", "")).upper()
            if state == "DONE":
                if step_type == "tool" and step_idx not in seen_agy_tool_steps:
                    seen_agy_tool_steps.add(step_idx)
                    tool_calls += 1
                elif step_type == "agent_response" and step_idx not in seen_agy_agent_steps:
                    seen_agy_agent_steps.add(step_idx)
                    turns += 1
        elif agy_event == "result" and isinstance(ev.get("result"), dict):
            res = ev["result"]
            if res.get("status") and res["status"] != "SUCCESS":
                agent_failed = True
            if isinstance(res.get("response"), str):
                result_response = res["response"]
            usage = res.get("usage")
            if isinstance(usage, dict):
                saw_final_usage = True
                if isinstance(usage.get("input_tokens"), int):
                    final_input_tokens = usage["input_tokens"]
                if isinstance(usage.get("output_tokens"), int):
                    final_output_tokens = usage["output_tokens"]
                if isinstance(usage.get("thinking_tokens"), int):
                    final_thinking_tokens = usage["thinking_tokens"]
                if isinstance(usage.get("total_tokens"), int):
                    final_total_tokens = usage["total_tokens"]

        # Claude Code (`claude -p --output-format stream-json`) schema:
        #   {"type": "system" | "assistant" | "user" | "result", ...}
        ev_type = str(ev.get("type", "")).lower()
        if ev_type == "system" and ev.get("subtype") == "init" and "claude_code_version" in ev:
            claude_trace = True
            if isinstance(ev.get("skills"), list):
                skill_listed = any(str(n).rsplit(":", 1)[-1] == "hsp-script" for n in ev["skills"])
        if claude_trace:
            if ev_type == "assistant":
                for block in ev.get("message", {}).get("content", []) or []:
                    if isinstance(block, dict) and block.get("type") == "tool_use" \
                            and block.get("id") not in seen_claude_tools:
                        seen_claude_tools.add(block.get("id"))
                        tool_calls += 1
            elif ev_type == "result":
                if ev.get("is_error") or ev.get("subtype") != "success":
                    agent_failed = True
                if isinstance(ev.get("result"), str):
                    result_response = ev["result"]
                if isinstance(ev.get("num_turns"), int):
                    turns = ev["num_turns"]
                usage = ev.get("usage")
                if isinstance(usage, dict) and isinstance(usage.get("output_tokens"), int):
                    saw_final_usage = True
                    # Cached prompt tokens are still context the model processed.
                    final_input_tokens = sum(usage.get(k) or 0 for k in (
                        "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
                    final_output_tokens = usage["output_tokens"]
                    thinking = (usage.get("output_tokens_details") or {}).get("thinking_tokens")
                    final_thinking_tokens = thinking if isinstance(thinking, int) else None
            for evidence in claude_tools.observe(ev):
                kind = read_kind(evidence["path"])
                reads.append(dict(evidence, kind=kind, event_line=line_number))
                skill_triggered = True
                notes_read = notes_read or kind == "notes"
            continue

        # Generic / Codex (`codex exec --json`) schema:
        if ev_type == "turn.failed":
            agent_failed = True
        if not agy_event:
            if ev_type in ("tool_use", "tool_call", "command_execution", "item.completed"):
                if ev_type != "item.completed" or (
                    isinstance(ev.get("item"), dict)
                    and ev["item"].get("type") in ("command_execution", "mcp_tool_call", "file_change")
                ):
                    tool_calls += 1
            elif "tool_name" in ev or "toolName" in ev:
                tool_calls += 1

            if ev_type in ("turn.completed", "assistant", "message"):
                turns += 1

            for usage in _extract_usage_dicts(ev):
                in_tok = usage.get("input_tokens", usage.get("prompt_tokens"))
                out_tok = usage.get("output_tokens", usage.get("completion_tokens"))
                if isinstance(in_tok, int) and isinstance(out_tok, int):
                    if ev_type in ("result", "turn.completed"):
                        saw_final_usage = True
                        final_input_tokens = max(final_input_tokens or 0, in_tok)
                        final_output_tokens = max(final_output_tokens or 0, out_tok)
                        reasoning = usage.get("reasoning_output_tokens")
                        if isinstance(reasoning, int):
                            final_thinking_tokens = reasoning
                    else:
                        sum_input_tokens += in_tok
                        sum_output_tokens += out_tok

        for evidence in read_evidence(ev, read_references):
            kind = read_kind(evidence["path"])
            reads.append(dict(evidence, kind=kind, event_line=line_number))
            if kind == "skill":
                skill_triggered = True
            if kind == "notes":
                notes_read = True
                skill_triggered = True

        if ev_type in ("skill", "skill_activated", "skill_loaded"):
            if "hsp-script" in json.dumps(ev, ensure_ascii=False).lower():
                skill_triggered = True

    if saw_final_usage:
        input_tokens = final_input_tokens
        output_tokens = final_output_tokens
        thinking_tokens = final_thinking_tokens
        total_tokens = (
            final_total_tokens
            if final_total_tokens is not None
            else (
                input_tokens + output_tokens
                if input_tokens is not None and output_tokens is not None
                else None
            )
        )
    elif sum_input_tokens or sum_output_tokens:
        input_tokens = sum_input_tokens
        output_tokens = sum_output_tokens
        thinking_tokens = None
        total_tokens = input_tokens + output_tokens
    else:
        input_tokens = None
        output_tokens = None
        thinking_tokens = None
        total_tokens = None

    def extent(kind):
        observed = {r["extent"] for r in reads if r["kind"] == kind}
        return next((value for value in ("full", "partial", "unknown") if value in observed), "none")

    def before_edit(kind):
        if first_edit_line is None:
            return None
        return any(r["kind"] == kind and r["event_line"] < first_edit_line for r in reads)

    return {
        "events": events,
        "skill_triggered": skill_triggered,
        "notes_read": notes_read,
        "tool_calls": tool_calls,
        "turns": turns,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "thinking_tokens": thinking_tokens,
        "total_tokens": total_tokens,
        "result_response": result_response,
        "agent_failed": agent_failed,
        "skill_read_extent": extent("skill"),
        "notes_read_extent": extent("notes"),
        "skill_read_before_edit": before_edit("skill"),
        "notes_read_before_edit": before_edit("notes"),
        "read_evidence": reads,
        "skill_listed": skill_listed,
    }


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


def evaluate_review_assertions(text: str, assertions: List[dict]) -> Dict[str, Any]:
    details: Dict[str, Dict[str, Any]] = {}
    passed_count = 0
    for item in assertions:
        name = item["name"]
        patterns = item.get("any_of_regex", [])
        matched_pattern = None
        for pat in patterns:
            if re.search(pat, text, re.IGNORECASE | re.MULTILINE):
                matched_pattern = pat
                break
        ok = matched_pattern is not None
        if ok:
            passed_count += 1
        details[name] = {
            "passed": ok,
            "matched_pattern": matched_pattern,
        }
    total = len(assertions)
    return {
        "enabled": total > 0,
        "passed": passed_count == total if total > 0 else True,
        "passed_count": passed_count,
        "total": total,
        "details": details,
    }


def score_trial(
    trial_dir: Path,
    task: dict,
    variant: str,
    toolchain,
    explicit_compath: Optional[Path],
    read_references: Optional[dict] = None,
) -> Dict[str, Any]:
    meta_path = trial_dir / "meta.json"
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}
    trace_path = trial_dir / "trace.jsonl"
    stderr_path = trial_dir / "stderr.log"
    environment_error = meta.get("execution", {}).get("infrastructure_error") or infrastructure_error(
        stderr_path.read_text(encoding="utf-8", errors="replace") if stderr_path.is_file() else "",
        trace_path.read_text(encoding="utf-8", errors="replace") if trace_path.is_file() else "",
    )
    if not meta_path.is_file():
        environment_error = "Trial execution metadata is missing (run incomplete)"
    trace_info = parse_trace(trial_dir / "trace.jsonl", read_references)
    last_message = (
        (trial_dir / "last_message.txt").read_text(encoding="utf-8", errors="replace")
        if (trial_dir / "last_message.txt").is_file()
        else ""
    )
    if trace_info.get("result_response"):
        last_message = trace_info["result_response"]

    checks = task.get("checks", {})
    expect_trigger = checks.get("expect_skill_triggered")
    contaminated = variant == "baseline" and (
        trace_info["skill_triggered"] or trace_info["notes_read"] or bool(trace_info.get("skill_listed"))
    )

    l0 = {
        "expect_skill_triggered": expect_trigger,
        "skill_triggered": trace_info["skill_triggered"],
        "notes_read": trace_info["notes_read"],
        "skill_read_extent": trace_info["skill_read_extent"],
        "notes_read_extent": trace_info["notes_read_extent"],
        "skill_read_before_edit": trace_info["skill_read_before_edit"],
        "notes_read_before_edit": trace_info["notes_read_before_edit"],
        "read_evidence": trace_info["read_evidence"],
        "skill_listed": trace_info.get("skill_listed"),
        "contaminated": contaminated,
        "trigger_ok": (
            True
            if expect_trigger is None or variant == "baseline"
            else (trace_info["skill_triggered"] == bool(expect_trigger))
        ),
    }

    expected_file = task.get("expected_output_file")
    target_path = (trial_dir / "workspace" / expected_file) if expected_file else None
    file_found = bool(target_path and target_path.is_file())
    source_text = (
        target_path.read_text(encoding="utf-8", errors="replace") if file_found and target_path else ""
    )

    # L1: Compile
    compile_cfg = checks.get("compile", {})
    compile_enabled = bool(compile_cfg.get("enabled", False))
    compile_info: Dict[str, Any] = {"enabled": compile_enabled}
    ax_bytes: Optional[bytes] = None
    if compile_enabled:
        if not file_found or target_path is None:
            compile_info.update(
                {
                    "ok": False,
                    "error_code": None,
                    "error_message": f"expected output file missing: {expected_file}",
                }
            )
        else:
            c_res = compile_hsp(
                target_path,
                toolchain=toolchain,
                utf8_input=bool(compile_cfg.get("utf8_input", True)),
                explicit_compath=explicit_compath,
            )
            compile_info.update(c_res.to_dict())
            ax_bytes = c_res.ax_bytes

    # L1: Runtime (HSPCL)
    run_cfg = checks.get("run_hsp3cl", {})
    run_enabled = bool(run_cfg.get("enabled", False))
    runtime_info: Dict[str, Any] = {"enabled": run_enabled}
    if run_enabled:
        if ax_bytes is None:
            runtime_info.update(
                {
                    "ok": False,
                    "stdout_match": False,
                    "runtime_error_code": None,
                    "runtime_error_message": "skipped because compile failed",
                    "timed_out": False,
                }
            )
        else:
            r_res = run_hsp3cl(
                ax_bytes,
                toolchain=toolchain,
                timeout_sec=int(run_cfg.get("timeout_sec", 5)),
                stdin_text=run_cfg.get("stdin"),
            )
            runtime_info.update(r_res.to_dict())
            actual_out = _normalize_newlines(r_res.stdout)
            stdout_ok = r_res.ok
            if "expected_stdout" in run_cfg and run_cfg["expected_stdout"] is not None:
                expected_out = _normalize_newlines(run_cfg["expected_stdout"])
                stdout_ok = stdout_ok and (actual_out.strip() == expected_out.strip())
            if "expected_stdout_regex" in run_cfg and run_cfg["expected_stdout_regex"]:
                stdout_ok = stdout_ok and bool(
                    re.search(run_cfg["expected_stdout_regex"], actual_out, re.MULTILINE)
                )
            runtime_info["stdout_match"] = stdout_ok
            runtime_info["ok"] = bool(r_res.ok and stdout_ok)

    # L1: Static checks
    # Naming conventions and the hsp3cl runtime declaration are advisory even
    # when re-scoring a legacy manifest: the scorer runs the .ax with hsp3cl
    # directly, so omitting `#runtime "hsp3cl"` does not change the output.
    static_rules = [r for r in checks.get("static_rules", []) if r not in ADVISORY_RULES]
    style_rules = list(dict.fromkeys(
        checks.get("style_rules", [])
        + [r for r in checks.get("static_rules", []) if r in ADVISORY_RULES]
    ))
    static_enabled = len(static_rules) > 0
    if static_enabled:
        if not file_found:
            static_details = {
                r: {"passed": False, "detail": f"missing {expected_file}"} for r in static_rules
            }
            static_ok = False
        else:
            static_details = run_static_rules(source_text, static_rules)
            static_ok = all(item["passed"] for item in static_details.values())
    else:
        static_details = {}
        static_ok = True

    static_info = {
        "enabled": static_enabled,
        "ok": static_ok,
        "details": static_details,
    }
    style_details = run_static_rules(source_text, style_rules) if file_found else {
        rule: {"passed": False, "detail": f"missing {expected_file}"} for rule in style_rules
    }
    style_info = {
        "enabled": bool(style_rules),
        "ok": all(v["passed"] for v in style_details.values()),
        "details": style_details,
    }

    assessment_scope = (
        "compile-and-run" if run_enabled else "compile-only" if compile_enabled else "trigger-only"
    )

    # L2: Review assertions
    review_assertions = checks.get("review_assertions", [])
    review_info = evaluate_review_assertions(last_message, review_assertions)

    # L3: Efficiency
    exec_meta = meta.get("execution", {})
    l3 = {
        "returncode": exec_meta.get("returncode"),
        "execution_ok": (
            exec_meta.get("returncode") == 0
            and not exec_meta.get("timed_out", False)
            and not trace_info["agent_failed"]
            and not environment_error
        ),
        "timed_out": exec_meta.get("timed_out", False),
        "wall_time_sec": exec_meta.get("wall_time_sec"),
        "tool_calls": trace_info["tool_calls"],
        "turns": trace_info["turns"],
        "input_tokens": trace_info["input_tokens"],
        "output_tokens": trace_info["output_tokens"],
        "thinking_tokens": trace_info["thinking_tokens"],
        "total_tokens": trace_info["total_tokens"],
    }

    # Overall pass calculation
    is_negative_task = expect_trigger is False
    overall_pass = all((
        l3["execution_ok"], not contaminated, bool(file_found),
        not is_negative_task or not trace_info["skill_triggered"],
        not compile_enabled or bool(compile_info.get("ok")),
        not run_enabled or bool(runtime_info.get("ok")),
        static_info["ok"], review_info["passed"],
    ))
    if environment_error:
        overall_pass = None

    return {
        "variant": variant,
        "task_id": task["id"],
        "split": task.get("split", "dev"),
        "category": task.get("category", "uncategorized"),
        "trial": meta.get("trial", 1),
        "file_found": file_found,
        "overall_pass": overall_pass,
        "evaluation_valid": environment_error is None,
        "infrastructure_error": environment_error,
        "assessment_scope": assessment_scope,
        "l0": l0,
        "l1": {
            "compile": compile_info,
            "runtime": runtime_info,
            "static": static_info,
            "style": style_info,
        },
        "l2": {
            "review": review_info,
        },
        "l3": l3,
    }


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Score an eval run directory.")
    parser.add_argument("run_dir", help="Path to evals/runs/<run_id>.")
    parser.add_argument("--hspcmp", default=None, help="Override hspcmp path.")
    parser.add_argument("--hsp3cl", default=None, help="Override hsp3cl path.")
    parser.add_argument("--compath", default=None, help="Override OpenHSP common/ directory.")
    return parser.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    run_dir = Path(args.run_dir).resolve()
    manifest_path = run_dir / "manifest.json"
    if not manifest_path.is_file():
        print(f"ERROR: manifest.json not found in {run_dir}", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    toolchain = discover_toolchain(
        hspcmp=args.hspcmp,
        hsp3cl=args.hsp3cl,
        compath=args.compath,
    )
    explicit_compath = Path(args.compath) if args.compath else None
    references, reference_sources = load_read_references(run_dir, manifest, SCRIPT_DIR.parent)

    tasks_by_id = {t["id"]: t for t in manifest.get("tasks", [])}
    scored_trials: List[Dict[str, Any]] = []

    for variant in manifest.get("variants", []):
        v_dir = run_dir / variant
        for task_id, task in tasks_by_id.items():
            t_dir = v_dir / task_id
            for trial_index in range(1, manifest.get("trials", 1) + 1):
                trial_dir = t_dir / f"trial_{trial_index}"
                result = score_trial(
                    trial_dir=trial_dir,
                    task=task,
                    variant=variant,
                    toolchain=toolchain,
                    explicit_compath=explicit_compath,
                    read_references=references.get(variant),
                )
                result["trial"] = trial_index
                scored_trials.append(result)

    output = {
        "scorer_version": 7,
        "read_reference_sources": reference_sources,
        "task_suite_version": manifest.get("task_suite_version", 1),
        "run_id": manifest.get("run_id"),
        "adapter": manifest.get("adapter"),
        "model": manifest.get("model"),
        "effort": manifest.get("effort"),
        "trials_per_task": manifest.get("trials"),
        "variants": manifest.get("variants", []),
        "variant_metrics": manifest.get("variant_metrics", {}),
        "scorer_toolchain": toolchain.to_dict(),
        "trials": scored_trials,
    }
    scores_path = run_dir / "scores.json"
    scores_path.write_text(
        json.dumps(output, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    total = len(scored_trials)
    passed = sum(1 for r in scored_trials if r["overall_pass"])
    contaminated = sum(1 for r in scored_trials if r["l0"]["contaminated"])
    valid = sum(r["evaluation_valid"] for r in scored_trials)
    print(f"Scored {total} trial(s): {passed}/{valid} evaluable trials pass automated checks "
          f"(invalid={total - valid}, contaminated={contaminated})")
    print(f"Wrote: {scores_path}")
    print(f"Next step:\n  python3 evals/compare.py {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
