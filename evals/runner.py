#!/usr/bin/env python3
"""Run isolated A/B skill evaluations across baseline, current, and candidate variants."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
from typing import Dict, List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_ROOT = SCRIPT_DIR.parent
if str(SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPT_DIR))

from adapters import ADAPTERS, AdapterConfig
from hsp_toolchain import discover_toolchain
from skill_snapshots import snapshot_skills


def load_tasks(split: str, task_ids: Optional[List[str]]) -> List[dict]:
    tasks_root = SCRIPT_DIR / "tasks"
    splits = ["dev", "holdout"] if split == "all" else [split]
    tasks: List[dict] = []
    for sp in splits:
        sp_dir = tasks_root / sp
        if not sp_dir.is_dir():
            continue
        for path in sorted(sp_dir.glob("*.json")):
            data = json.loads(path.read_text(encoding="utf-8"))
            data.setdefault("split", sp)
            data["_task_file"] = str(path.relative_to(REPO_ROOT))
            if task_ids and data["id"] not in task_ids:
                continue
            tasks.append(data)
    return tasks


def measure_skill_dir(skill_dir: Optional[Path]) -> Dict[str, Optional[int]]:
    if skill_dir is None or not skill_dir.is_dir():
        return {
            "skill_md_lines": None,
            "skill_md_bytes": None,
            "notes_md_lines": None,
            "notes_md_bytes": None,
        }
    skill_md = skill_dir / "SKILL.md"
    notes_md = skill_dir / "references" / "hsp-notes.md"

    def stats(path: Path) -> Tuple[Optional[int], Optional[int]]:
        if not path.is_file():
            return None, None
        raw = path.read_bytes()
        return len(raw.splitlines()), len(raw)

    sl, sb = stats(skill_md)
    nl, nb = stats(notes_md)
    return {
        "skill_md_lines": sl,
        "skill_md_bytes": sb,
        "notes_md_lines": nl,
        "notes_md_bytes": nb,
    }


def extract_git_skills(git_ref: str, dest: Path) -> Path:
    """Extract `skills/` from a git ref into dest/skills using `git archive`."""
    proc = subprocess.run(
        ["git", "archive", "--format=tar", git_ref, "skills"],
        cwd=REPO_ROOT,
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(proc.stdout), mode="r:") as tf:
        tf.extractall(path=dest)
    extracted = dest / "skills"
    if not extracted.is_dir():
        raise RuntimeError(f"git archive {git_ref} did not contain skills/")
    return extracted


def resolve_variant_skills(
    variants: List[str],
    base_ref: str,
    candidate_skills_path: Optional[str],
    staging_root: Path,
) -> Dict[str, Optional[Path]]:
    resolved: Dict[str, Optional[Path]] = {}
    for variant in variants:
        if variant == "baseline":
            resolved[variant] = None
        elif variant == "current":
            target = staging_root / "current"
            target.mkdir(parents=True, exist_ok=True)
            resolved[variant] = extract_git_skills(base_ref, target)
        elif variant == "candidate":
            src = Path(candidate_skills_path).resolve() if candidate_skills_path else (REPO_ROOT / "skills")
            if not (src / "SKILL.md").is_file():
                raise RuntimeError(f"Candidate skill directory missing SKILL.md: {src}")
            resolved[variant] = src
        else:
            raise ValueError(f"Unknown variant '{variant}' (expected baseline, current, or candidate)")
    return resolved


def init_isolated_git_root(workdir: Path) -> None:
    """Create a local .git marker so agent discovery stops at the temp workspace."""
    subprocess.run(
        ["git", "init", "-q"],
        cwd=workdir,
        capture_output=True,
        check=False,
    )


def copy_task_inputs(task: dict, workdir: Path) -> None:
    for rel in task.get("input_files", []):
        src = SCRIPT_DIR / rel
        if not src.is_file():
            raise FileNotFoundError(f"Task fixture not found: {src}")
        dst = workdir / src.name
        shutil.copy2(src, dst)


def collect_workspace_files(workdir: Path, out_files_dir: Path) -> List[str]:
    saved: List[str] = []
    out_files_dir.mkdir(parents=True, exist_ok=True)
    for item in workdir.rglob("*"):
        rel = item.relative_to(workdir)
        if any(part in (".git", ".agents", ".claude") for part in rel.parts):
            continue
        if item.is_file():
            target = out_files_dir / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, target)
            saved.append(str(rel))
    return sorted(saved)


def run_single_trial(
    adapter,
    adapter_config: AdapterConfig,
    variant: str,
    skill_dir: Optional[Path],
    task: dict,
    trial_index: int,
    run_dir: Path,
    mode_override: Optional[str],
) -> dict:
    mode = mode_override or task.get("mode", "oneshot")
    trial_dir = run_dir / variant / task["id"] / f"trial_{trial_index}"
    trial_dir.mkdir(parents=True, exist_ok=True)

    with tempfile.TemporaryDirectory(prefix=f"hsp-eval-{variant}-{task['id']}-") as tmp:
        workdir = Path(tmp) / "workspace"
        workdir.mkdir()
        init_isolated_git_root(workdir)
        copy_task_inputs(task, workdir)

        artifact = adapter.run_trial(
            workdir=workdir,
            skill_dir=skill_dir,
            prompt=task["prompt"],
            mode=mode,
            config=adapter_config,
        )

        saved_files = collect_workspace_files(workdir, trial_dir / "workspace")

    (trial_dir / "trace.jsonl").write_text(artifact.trace_stdout, encoding="utf-8")
    (trial_dir / "stderr.log").write_text(artifact.stderr, encoding="utf-8")
    (trial_dir / "last_message.txt").write_text(artifact.last_message, encoding="utf-8")

    meta = {
        "variant": variant,
        "task_id": task["id"],
        "split": task["split"],
        "category": task.get("category", "uncategorized"),
        "mode": mode,
        "trial": trial_index,
        "saved_files": saved_files,
        "execution": artifact.to_meta_dict(),
    }
    (trial_dir / "meta.json").write_text(
        json.dumps(meta, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    return meta


def parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run A/B skill evaluations with isolated workspaces."
    )
    parser.add_argument(
        "--adapter",
        choices=sorted(ADAPTERS.keys()),
        default="agy",
        help="Agent CLI adapter to run (default: agy).",
    )
    parser.add_argument(
        "--variants",
        default="baseline,current,candidate",
        help="Comma-separated variants from {baseline,current,candidate}.",
    )
    parser.add_argument(
        "--base-ref",
        default="HEAD",
        help="Git ref used for the `current` variant (default: HEAD).",
    )
    parser.add_argument(
        "--candidate-skills",
        default=None,
        help="Optional path to candidate skills/ directory (default: working tree skills/).",
    )
    parser.add_argument(
        "--split",
        choices=("dev", "holdout", "all"),
        default="dev",
        help="Task split to run (default: dev).",
    )
    parser.add_argument(
        "--tasks",
        default=None,
        help="Optional comma-separated subset of task IDs.",
    )
    parser.add_argument(
        "--trials",
        type=int,
        default=1,
        help="Number of trials per (variant, task) pair (default: 1; use 3-5 for decisions).",
    )
    parser.add_argument(
        "--mode",
        choices=("oneshot", "agentic"),
        default=None,
        help="Override task execution mode.",
    )
    parser.add_argument("--model", default=None, help="Model passed to the agent CLI.")
    parser.add_argument("--effort", default=None, help="Reasoning effort passed to the agent CLI.")
    parser.add_argument(
        "--timeout",
        type=int,
        default=180,
        help="Per-trial timeout in seconds (default: 180).",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Parallel trial workers (default: 1).",
    )
    parser.add_argument(
        "--no-isolate-home",
        action="store_true",
        help="Disable temporary HOME isolation (warning: global hsp-script may leak into baseline).",
    )
    parser.add_argument(
        "--run-id",
        default=None,
        help="Custom run ID under evals/runs/ (default: UTC timestamp + adapter).",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print resolved toolchain, variants, tasks, and sample CLI command without invoking the agent.",
    )
    return parser.parse_args(argv)


def report_infrastructure_failure(meta: dict, run_dir: Path) -> bool:
    reason = meta["execution"].get("infrastructure_error")
    if not reason:
        return False
    print(
        f"ERROR: Evaluation stopped because of an environment failure: {reason}. "
        f"This trial cannot measure skill quality. Logs: {run_dir}", file=sys.stderr,
    )
    return True


def main(argv: Optional[List[str]] = None) -> int:
    args = parse_args(argv)
    variants = [v.strip() for v in args.variants.split(",") if v.strip()]
    task_ids = [t.strip() for t in args.tasks.split(",") if t.strip()] if args.tasks else None

    tasks = load_tasks(args.split, task_ids)
    if not tasks:
        print("ERROR: No matching tasks found.", file=sys.stderr)
        return 1

    adapter = ADAPTERS[args.adapter]()
    adapter_config = AdapterConfig(
        model=args.model,
        effort=args.effort,
        timeout_sec=args.timeout,
        isolate_home=not args.no_isolate_home,
    )
    toolchain = discover_toolchain()

    with tempfile.TemporaryDirectory(prefix="hsp-eval-staging-") as staging:
        variant_skills = resolve_variant_skills(
            variants, args.base_ref, args.candidate_skills, Path(staging)
        )
        variant_metrics = {
            v: measure_skill_dir(p) for v, p in variant_skills.items()
        }

        if args.dry_run:
            global_hits = adapter.detect_global_skill_paths()
            sample_cmd = adapter.build_command(
                Path("<isolated_workspace>"),
                tasks[0]["prompt"],
                args.mode or tasks[0].get("mode", "oneshot"),
                adapter_config,
            )
            summary = {
                "adapter": args.adapter,
                "model": args.model,
                "effort": args.effort,
                "isolate_home": adapter_config.isolate_home,
                "global_hsp_script_detected": [str(p) for p in global_hits],
                "toolchain": toolchain.to_dict(),
                "variants": variant_metrics,
                "split": args.split,
                "trials": args.trials,
                "total_invocations": len(variants) * len(tasks) * args.trials,
                "tasks": [t["id"] for t in tasks],
                "sample_command": sample_cmd,
            }
            print(json.dumps(summary, indent=2, ensure_ascii=False))
            return 0

        timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        run_id = args.run_id or f"{timestamp}_{args.adapter}"
        run_dir = SCRIPT_DIR / "runs" / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        variant_skills = snapshot_skills(variant_skills, run_dir)
        variant_metrics = {v: measure_skill_dir(p) for v, p in variant_skills.items()}

        manifest = {
            "run_id": run_id,
            "created_utc": datetime.now(timezone.utc).isoformat(),
            "adapter": args.adapter,
            "model": args.model,
            "effort": args.effort,
            "base_ref": args.base_ref,
            "isolate_home": adapter_config.isolate_home,
            "split": args.split,
            "trials": args.trials,
            "mode_override": args.mode,
            "variants": variants,
            "variant_metrics": variant_metrics,
            "toolchain": toolchain.to_dict(),
            "tasks": tasks,
        }
        (run_dir / "manifest.json").write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        jobs = [
            (variant, task, trial)
            for variant in variants
            for task in tasks
            for trial in range(1, args.trials + 1)
        ]
        total = len(jobs)
        print(f"Starting run {run_id}: {total} trial(s) via {args.adapter} -> {run_dir}")

        completed = 0
        if args.workers <= 1:
            for variant, task, trial in jobs:
                meta = run_single_trial(
                    adapter,
                    adapter_config,
                    variant,
                    variant_skills[variant],
                    task,
                    trial,
                    run_dir,
                    args.mode,
                )
                completed += 1
                rc = meta["execution"]["returncode"]
                sec = meta["execution"]["wall_time_sec"]
                print(
                    f"[{completed}/{total}] {variant:9s} | {task['id']:26s} | trial {trial} | rc={rc} | {sec:.1f}s"
                )
                if report_infrastructure_failure(meta, run_dir):
                    return 2
        else:
            with ThreadPoolExecutor(max_workers=args.workers) as pool:
                future_map = {
                    pool.submit(
                        run_single_trial,
                        adapter,
                        adapter_config,
                        variant,
                        variant_skills[variant],
                        task,
                        trial,
                        run_dir,
                        args.mode,
                    ): (variant, task["id"], trial)
                    for variant, task, trial in jobs
                }
                for fut in as_completed(future_map):
                    meta = fut.result()
                    completed += 1
                    rc = meta["execution"]["returncode"]
                    sec = meta["execution"]["wall_time_sec"]
                    print(
                        f"[{completed}/{total}] {meta['variant']:9s} | {meta['task_id']:26s} | trial {meta['trial']} | rc={rc} | {sec:.1f}s"
                    )
                    if report_infrastructure_failure(meta, run_dir):
                        for pending in future_map:
                            pending.cancel()
                        return 2

        print(f"\nRun complete. Next step:\n  python3 evals/score.py {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
