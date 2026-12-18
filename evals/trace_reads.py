"""Verify file-read evidence without executing or evaluating shell text."""

from __future__ import annotations

import re
import shlex
from typing import List


READERS = {"cat", "head", "tail", "sed", "nl", "rg", "grep"}
SEPARATORS = {";", "&&", "||", "|", "&", "(", ")", "<", ">", ">>", "<<", "<<<", "2>"}


def read_kind(path: str):
    path = path.replace("\\", "/")
    if re.search(r"(?:^|/)hsp-script/SKILL\.md$", path, re.I):
        return "skill"
    if re.search(r"(?:^|/)references/hsp-notes\.md$", path, re.I):
        return "notes"
    return None


def _commands(command: str) -> List[List[str]]:
    try:
        lexer = shlex.shlex(command, posix=True, punctuation_chars=";&|<>()")
        lexer.whitespace_split = True
        lexer.commenters = ""
        tokens = list(lexer)
    except ValueError:
        return []
    if not tokens:
        return []
    if tokens[0].rsplit("/", 1)[-1] in ("sh", "bash", "zsh"):
        for index, token in enumerate(tokens[1:-1], 1):
            if token.startswith("-") and "c" in token:
                return _commands(tokens[index + 1])
        return []
    commands = [[]]
    for token in tokens:
        if token in SEPARATORS:
            commands.append([])
        else:
            commands[-1].append(token)
    return [c for c in commands if c]


def _reader_paths_from_command(tokens: list) -> List[str]:
    executable = tokens[0].rsplit("/", 1)[-1]
    if executable not in READERS:
        return []
    paths = []
    skip_next = False
    script_seen = False
    pattern_seen = False
    options_done = False
    for token in tokens[1:]:
        if skip_next:
            skip_next = False
            continue
        if token == "--":
            options_done = True
            continue
        if not options_done and token.startswith("-"):
            if executable in ("head", "tail") and token in ("-n", "-c", "--lines", "--bytes"):
                skip_next = True
            elif executable == "sed":
                if token.startswith("-i") or token.startswith("--in-place") or token in ("-f", "--file"):
                    return []
                if token in ("-e", "--expression"):
                    skip_next = True
                    script_seen = True
            elif executable in ("rg", "grep"):
                if token in ("-f", "--file", "--files", "-l", "--files-with-matches", "-L", "--files-without-match", "-c", "--count", "--count-matches", "-o", "--only-matching", "-q", "--quiet"):
                    return []
                if token in ("-e", "--regexp"):
                    skip_next = True
                    pattern_seen = True
                elif token.startswith("--regexp=") or token.startswith("-e"):
                    pattern_seen = True
                elif token in ("-A", "-B", "-C", "--after-context", "--before-context", "--context", "-g", "--glob", "-t", "--type", "--encoding", "--color", "-m", "--max-count"):
                    skip_next = True
            elif executable == "nl" and token in ("-b", "-d", "-f", "-h", "-i", "-l", "-n", "-s", "-v", "-w"):
                skip_next = True
            continue
        if executable == "sed" and not script_seen:
            script_seen = True
            continue
        if executable in ("rg", "grep") and not pattern_seen:
            pattern_seen = True
            continue
        if read_kind(token):
            paths.append(token)
    return paths


def _returned_extent(path: str, output: str, references: dict):
    kind = read_kind(path)
    versions = references.get(kind, [])
    output = output.replace("\r\n", "\n")
    basename = path.replace("\\", "/").rsplit("/", 1)[-1]
    for line in output.splitlines():
        if re.match(r"^(?:cat|head|tail|sed|nl|rg|grep):", line) and basename in line:
            if re.search(r"no such file|permission denied|cannot open|failed to open", line, re.I):
                return None
    for text in versions:
        if text and text.replace("\r\n", "\n").strip() in output:
            return "full"

    # Ignore shared boilerplate: SKILL.md output must not establish a notes read.
    others = {line.strip() for k, texts in references.items() if k != kind
              for text in texts for line in text.splitlines()}
    expected = {line.strip() for text in versions for line in text.splitlines()
                if len(line.strip()) >= 20} - others
    delivered = set()
    ordered_lines = []
    prefix = re.compile(r"^.*?" + re.escape(basename) + r"[:-](?:\d+[:-])?")
    for line in output.splitlines():
        raw = line.strip()
        numbered = prefix.sub("", line)
        numbered = re.sub(r"^\s*\d+(?:[:-]|\t)\s?", "", numbered).strip()
        delivered.update((raw, numbered))
        ordered_lines.append({raw, numbered})
    # Line-numbered cat/nl/rg output can still contain the entire document.
    for text in versions:
        expected_lines = [line.strip() for line in text.splitlines() if line.strip()]
        position = 0
        for candidates in ordered_lines:
            if position < len(expected_lines) and expected_lines[position] in candidates:
                position += 1
        if expected_lines and position == len(expected_lines):
            return "full"
    if len(expected & delivered) >= 2:
        return "partial"
    return None


def _command_reads(command: str, output: str, succeeded: bool, references: dict) -> List[dict]:
    if not output:
        return []
    commands = _commands(command)
    result = []
    for tokens in commands:
        for path in _reader_paths_from_command(tokens):
            extent = _returned_extent(path, output, references)
            if extent:
                result.append({"path": path, "extent": extent, "evidence": "returned_text"})
            elif (not references.get(read_kind(path)) and len(commands) == 1 and succeeded
                  and tokens[0].rsplit("/", 1)[-1] not in ("rg", "grep")):
                result.append({"path": path, "extent": "unknown", "evidence": "successful_read"})
    return result


def read_evidence(event: dict, references: dict = None) -> List[dict]:
    references = references or {}
    if event.get("type") == "item.completed":
        item = event.get("item", {})
        if item.get("type") == "command_execution":
            if item.get("status") not in ("completed", "failed"):
                return []
            return _command_reads(
                item.get("command", ""), item.get("aggregated_output", ""),
                item.get("exit_code") == 0 and item.get("status") == "completed", references,
            )
        if item.get("type") == "mcp_tool_call" and item.get("status") == "completed":
            result = item.get("result")
            if isinstance(result, dict) and not result.get("isError"):
                return _native_reads(item.get("tool", ""), item.get("arguments", {}), result, references)

    if event.get("event") == "step_update":
        step = event.get("step_update", {})
        info = step.get("tool_info", {})
        if (step.get("step_type") != "tool" or step.get("state") != "DONE"
                or step.get("error") or info.get("error") or info.get("is_error")):
            return []
        output = str(info.get("output", ""))
        if output and not re.match(r"\s*(?:error\b|file not found|permission denied)", output, re.I):
            return _native_reads(info.get("name", step.get("tool_name", "")), info.get("parameters", {}), output, references)
    return []


def _native_reads(name: str, arguments, output, references: dict) -> List[dict]:
    if not isinstance(arguments, dict) or name.lower() not in (
        "read_file", "view_file", "read_text_file", "read_multiple_files",
    ):
        return []
    paths = []
    for key in ("Path", "path", "AbsolutePath", "absolute_path", "TargetFile", "file_path", "paths"):
        value = arguments.get(key)
        if isinstance(value, str):
            paths.append(value)
        elif isinstance(value, list):
            paths.extend(p for p in value if isinstance(p, str))
    if isinstance(output, dict):
        output = "\n".join(block.get("text", "") for block in output.get("content", [])
                           if isinstance(block, dict) and block.get("type") == "text")
    return [{"path": p, "extent": _returned_extent(p, output, references) or "unknown",
             "evidence": "native_read"} for p in paths if read_kind(p)]


CLAUDE_EDIT_TOOLS = ("Write", "Edit", "MultiEdit", "NotebookEdit")
SKILL_BASE_PREFIX = "Base directory for this skill:"


def _strip_frontmatter(text: str) -> str:
    match = re.match(r"---\r?\n.*?\r?\n---\r?\n", text, re.S)
    return text[match.end():] if match else text


def _tool_result_text(content) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        return "\n".join(block.get("text", "") for block in content
                         if isinstance(block, dict) and block.get("type") == "text")
    return ""


def _message_blocks(event: dict) -> list:
    message = event.get("message")
    content = message.get("content") if isinstance(message, dict) else None
    return [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []


class ClaudeReadTracker:
    """Pair Claude Code stream-json tool calls with their results.

    The Skill tool returns only "Launching skill"; Claude Code then injects the
    SKILL.md body (without frontmatter) as a synthetic user message. That body
    is the evidence for the skill read. Read, Grep, and Bash results are
    matched against the reference text like other adapters.
    """

    def __init__(self, references: dict = None):
        self.references = references or {}
        self.calls = {}
        self.skill_pending = False

    def observe(self, event: dict) -> List[dict]:
        if event.get("type") == "assistant":
            for block in _message_blocks(event):
                if block.get("type") == "tool_use" and isinstance(block.get("id"), str):
                    self.calls[block["id"]] = (block.get("name", ""), block.get("input") or {})
            return []
        if event.get("type") != "user":
            return []
        result = []
        for block in _message_blocks(event):
            if block.get("type") == "text" and event.get("isSynthetic") and self.skill_pending:
                result.extend(self._skill_body(block.get("text", "")))
            if block.get("type") != "tool_result":
                continue
            name, arguments = self.calls.get(block.get("tool_use_id"), ("", {}))
            failed = bool(block.get("is_error"))
            output = _tool_result_text(block.get("content"))
            if name == "Skill":
                skill = str(arguments.get("skill", ""))
                self.skill_pending = not failed and skill.rsplit(":", 1)[-1] == "hsp-script"
            elif name == "Read" and not failed and isinstance(arguments, dict):
                path = arguments.get("file_path")
                if isinstance(path, str) and read_kind(path):
                    result.append({"path": path, "extent": _returned_extent(path, output, self.references)
                                   or "unknown", "evidence": "native_read"})
            elif name == "Grep" and not failed and isinstance(arguments, dict):
                result.extend(self._grep(arguments, output))
            elif name == "Bash" and isinstance(arguments, dict):
                result.extend(_command_reads(str(arguments.get("command", "")), output,
                                             not failed, self.references))
        return result

    def _grep(self, arguments: dict, output: str) -> List[dict]:
        """Grep returns matched lines (`12:text`, `13-context`) only in content mode.

        A file path yields bare numbered lines; a directory or glob search
        prefixes each line with its file, so attribute lines per document.
        Filename-only and count modes return no document text.
        """
        if arguments.get("output_mode", "files_with_matches") != "content" or not output:
            return []
        path = arguments.get("path")
        if isinstance(path, str) and read_kind(path):
            paths = [path]
        else:
            found = re.findall(r"^(\S*?(?:SKILL\.md|references/hsp-notes\.md))[:-]\d+[:-]",
                               output, re.M | re.I)
            paths = list(dict.fromkeys(p for p in found if read_kind(p)))
        result = []
        for target in paths:
            extent = _returned_extent(target, output, self.references)
            if extent:
                result.append({"path": target, "extent": extent, "evidence": "native_search"})
        return result

    def _skill_body(self, text: str) -> List[dict]:
        self.skill_pending = False
        first, _, body = text.partition("\n")
        if first.startswith(SKILL_BASE_PREFIX):
            path = first[len(SKILL_BASE_PREFIX):].strip().rstrip("/") + "/SKILL.md"
        else:
            path, body = ".claude/skills/hsp-script/SKILL.md", text
        if not read_kind(path):
            return []
        bodies = {"skill": [_strip_frontmatter(t) for t in self.references.get("skill", [])],
                  "notes": self.references.get("notes", [])}
        extent = _returned_extent(path, body, bodies) if bodies["skill"] else None
        return [{"path": path, "extent": extent or "unknown", "evidence": "skill_tool"}]


def first_edit_event(event: dict) -> bool:
    if event.get("type") == "assistant":
        return any(b.get("type") == "tool_use" and b.get("name") in CLAUDE_EDIT_TOOLS
                   for b in _message_blocks(event))
    if event.get("type") in ("item.started", "item.completed"):
        return event.get("item", {}).get("type") == "file_change"
    if event.get("event") == "step_update":
        step = event.get("step_update", {})
        info = step.get("tool_info", {})
        return info.get("name", step.get("tool_name")) in (
            "write_file", "write_to_file", "replace_file_content", "multi_replace_file_content",
        )
    return False
