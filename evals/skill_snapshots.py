"""Freeze evaluated skills and recover reference texts for trace verification."""

from pathlib import Path
import re
import shutil
import subprocess


READ_FILES = {"skill": "SKILL.md", "notes": "references/hsp-notes.md"}


def snapshot_skills(variant_skills: dict, run_dir: Path) -> dict:
    frozen = {}
    for variant, source in variant_skills.items():
        if source is None:
            frozen[variant] = None
            continue
        target = run_dir / "skill_snapshots" / variant
        shutil.copytree(source, target)
        frozen[variant] = target
    return frozen


def load_read_references(run_dir: Path, manifest: dict, repo_root: Path):
    references = {}
    sources = {}
    for variant in manifest.get("variants", []):
        root = run_dir / "skill_snapshots" / variant
        texts = {kind: [(root / rel).read_text(encoding="utf-8")]
                 for kind, rel in READ_FILES.items() if (root / rel).is_file()}
        if texts:
            references[variant] = texts
            sources[variant] = f"snapshot:{variant}"

    legacy = {}
    ref = manifest.get("base_ref", "")
    # Branch names may have moved. Never use today's working tree to judge
    # text returned during an old run.
    if re.fullmatch(r"[0-9a-fA-F]{7,64}", ref):
        for kind, relative in READ_FILES.items():
            proc = subprocess.run(
                ["git", "show", f"{ref}:skills/{relative}"], cwd=repo_root,
                capture_output=True, text=True, encoding="utf-8", errors="replace",
            )
            if proc.returncode == 0:
                legacy[kind] = [proc.stdout]

    pool = {kind: [] for kind in READ_FILES}
    for texts in [legacy, *references.values()]:
        for kind, versions in texts.items():
            pool[kind].extend(v for v in versions if v and v not in pool[kind])
    for variant in manifest.get("variants", []):
        if variant not in references:
            references[variant] = pool
            if legacy:
                sources[variant] = f"legacy reference:{ref}"
            else:
                sources[variant] = "snapshot reference pool" if any(pool.values()) else "unavailable"
    return references, sources
