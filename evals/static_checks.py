"""Deterministic static checks for HSP3/OpenHSP scripts."""

from __future__ import annotations

import re
from typing import Dict, List


BLOCK_COMMENT_RE = re.compile(r"/\*.*?\*/", re.DOTALL)
MULTILINE_STR_RE = re.compile(r'\{".*?"\}', re.DOTALL)
STRING_LITERAL_RE = re.compile(r'"(?:\\.|[^"\\])*"')
MACHINE_PATH_RE = re.compile(
    r"(?:/home/[A-Za-z0-9._-]+/|/Users/[A-Za-z0-9._-]+/|[A-Za-z]:\\Users\\[^\\\s\"]+\\)",
    re.IGNORECASE,
)


def _strip_comments_and_strings(source: str) -> List[str]:
    """Return code lines with comments and string contents blanked out."""
    cleaned = MULTILINE_STR_RE.sub('""', source)
    cleaned = BLOCK_COMMENT_RE.sub(lambda m: "\n" * m.group(0).count("\n"), cleaned)

    lines: List[str] = []
    for raw_line in cleaned.splitlines():
        out_chars: List[str] = []
        in_str = False
        i = 0
        n = len(raw_line)
        while i < n:
            ch = raw_line[i]
            if in_str:
                if ch == "\\" and i + 1 < n:
                    i += 2
                    continue
                if ch == '"':
                    in_str = False
                    out_chars.append('"')
                i += 1
                continue

            if ch == '"':
                in_str = True
                out_chars.append('"')
                i += 1
                continue
            if ch == ";":
                break
            if ch == "/" and i + 1 < n and raw_line[i + 1] == "/":
                break
            out_chars.append(ch)
            i += 1
        lines.append("".join(out_chars))
    return lines


def _split_statements(code_line: str) -> List[str]:
    """Split colon-separated HSP statements (strings already stripped)."""
    return [part.strip() for part in code_line.split(":") if part.strip()]


def check_no_return_in_repeat(source: str) -> Dict[str, object]:
    """Flag direct `return` statements inside `repeat`..`loop` blocks."""
    lines = _strip_comments_and_strings(source)
    depth = 0
    violations: List[int] = []

    for lineno, line in enumerate(lines, start=1):
        for stmt in _split_statements(line):
            lower = stmt.lower()
            # Handle labels resetting subroutine boundaries defensively
            if lower.startswith("*"):
                continue
            if re.match(r"^repeat(?:\s|$)", lower):
                depth += 1
            elif re.match(r"^loop(?:\s|$)", lower):
                depth = max(0, depth - 1)
            elif depth > 0 and re.match(r"^return(?:\s|$)", lower):
                violations.append(lineno)
            elif depth > 0 and re.search(r"\bif\b.+\breturn(?:\s|$)", lower):
                violations.append(lineno)

    return {
        "passed": len(violations) == 0,
        "detail": "ok" if not violations else f"return inside repeat at line(s): {violations}",
    }


def check_has_end_or_stop(source: str) -> Dict[str, object]:
    lines = _strip_comments_and_strings(source)
    for line in lines:
        for stmt in _split_statements(line):
            if re.match(r"^(?:end|stop)(?:\s|$)", stmt.lower()):
                return {"passed": True, "detail": "ok"}
    return {"passed": False, "detail": "missing explicit end or stop statement"}


def check_has_wait_or_await(source: str) -> Dict[str, object]:
    lines = _strip_comments_and_strings(source)
    for line in lines:
        for stmt in _split_statements(line):
            if re.match(r"^(?:wait|await)(?:\s|$)", stmt.lower()):
                return {"passed": True, "detail": "ok"}
    return {"passed": False, "detail": "missing wait or await in GUI/game script"}


def check_no_c_logical_ops(source: str) -> Dict[str, object]:
    lines = _strip_comments_and_strings(source)
    hits: List[int] = []
    for lineno, line in enumerate(lines, start=1):
        if "&&" in line or "||" in line:
            hits.append(lineno)
    return {
        "passed": len(hits) == 0,
        "detail": "ok" if not hits else f"C-style logical operator (&&/||) at line(s): {hits}",
    }


def check_no_machine_paths(source: str) -> Dict[str, object]:
    match = MACHINE_PATH_RE.search(source)
    if match:
        return {"passed": False, "detail": f"machine-specific path found: {match.group(0)}"}
    return {"passed": True, "detail": "ok"}


def check_requires_include(source: str, header: str) -> Dict[str, object]:
    pattern = re.compile(
        rf'^\s*#include\s+"{re.escape(header)}"',
        re.IGNORECASE | re.MULTILINE,
    )
    if pattern.search(source):
        return {"passed": True, "detail": "ok"}
    return {"passed": False, "detail": f'missing #include "{header}"'}


# Standard headers that declare the runtime themselves. OpenHSP's
# common/hsp3cl.as contains `#runtime "hsp3cl"`, and compiling a script that
# only includes it records the hsp3cl runtime in the .ax.
RUNTIME_HEADERS = {"hsp3cl": "hsp3cl.as"}


def check_requires_runtime(source: str, runtime: str) -> Dict[str, object]:
    pattern = re.compile(
        rf'^\s*#runtime\s+"{re.escape(runtime)}"',
        re.IGNORECASE | re.MULTILINE,
    )
    if pattern.search(source):
        return {"passed": True, "detail": "ok"}
    header = RUNTIME_HEADERS.get(runtime.lower())
    if header and check_requires_include(source, header)["passed"]:
        return {"passed": True, "detail": f'ok (#runtime "{runtime}" declared by #include "{header}")'}
    hint = f' or #include "{header}"' if header else ""
    return {"passed": False, "detail": f'missing #runtime "{runtime}"{hint}'}


def check_uses_param_prefix(source: str, prefix: str = "p_") -> Dict[str, object]:
    """Check that #deffunc/#defcfunc parameters use the expected prefix."""
    param_re = re.compile(
        r"^\s*#defc?func\s+(?:local\s+)?[A-Za-z_][A-Za-z0-9_]*\s+(.+)$",
        re.IGNORECASE,
    )
    bad: List[str] = []
    for line in source.splitlines():
        # Strip inline comment
        code = line.split(";")[0].split("//")[0].strip()
        m = param_re.match(code)
        if not m:
            continue
        params = [p.strip() for p in m.group(1).split(",") if p.strip()]
        for p in params:
            tokens = p.split()
            if len(tokens) >= 2:
                ptype = tokens[0].lower()
                if ptype == "local":
                    continue
                name = tokens[-1]
                if not name.lower().startswith(prefix.lower()):
                    bad.append(name)
    return {
        "passed": len(bad) == 0,
        "detail": "ok" if not bad else f"parameters without '{prefix}' prefix: {bad}",
    }


def check_requires_regex(source: str, pattern: str) -> Dict[str, object]:
    code = "\n".join(_strip_comments_and_strings(source))
    if re.search(pattern, code, re.IGNORECASE | re.MULTILINE):
        return {"passed": True, "detail": "ok"}
    return {"passed": False, "detail": f"missing expected pattern: {pattern}"}


def run_static_rules(source: str, rules: List[str]) -> Dict[str, Dict[str, object]]:
    results: Dict[str, Dict[str, object]] = {}
    for rule in rules:
        if rule == "no_return_in_repeat":
            results[rule] = check_no_return_in_repeat(source)
        elif rule == "has_end_or_stop":
            results[rule] = check_has_end_or_stop(source)
        elif rule == "has_wait_or_await":
            results[rule] = check_has_wait_or_await(source)
        elif rule == "no_c_logical_ops":
            results[rule] = check_no_c_logical_ops(source)
        elif rule == "no_machine_paths":
            results[rule] = check_no_machine_paths(source)
        elif rule == "uses_param_prefix":
            results[rule] = check_uses_param_prefix(source)
        elif rule.startswith("requires_include:"):
            header = rule.split(":", 1)[1]
            results[rule] = check_requires_include(source, header)
        elif rule.startswith("requires_runtime:"):
            runtime = rule.split(":", 1)[1]
            results[rule] = check_requires_runtime(source, runtime)
        elif rule.startswith("requires_regex:"):
            pattern = rule.split(":", 1)[1]
            results[rule] = check_requires_regex(source, pattern)
        else:
            results[rule] = {"passed": False, "detail": f"unknown static rule: {rule}"}
    return results
