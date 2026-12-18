"""Regression checks for fair scoring, trace evidence, and real OpenHSP probes."""

from contextlib import redirect_stdout, redirect_stderr
import io
import json
from pathlib import Path
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "evals"))
from adapters.base import AdapterConfig, ExecutionArtifact
from adapters.agy import AgyAdapter
from adapters.claude import ClaudeAdapter
from adapters.codex import CodexAdapter
from compare import build_report, summarize_variant
from hsp_toolchain import compile_hsp, discover_toolchain
from runner import load_tasks
from score import main as score_main, parse_trace, score_trial
from execution_checks import infrastructure_error
from skill_snapshots import load_read_references, snapshot_skills
import runner


def command_event(command, output="", exit_code=0, status="completed"):
    return {"type": "item.completed", "item": {
        "type": "command_execution", "command": command,
        "aggregated_output": output, "exit_code": exit_code, "status": status,
    }}


class TraceTests(unittest.TestCase):
    skill_path = ".agents/skills/hsp-script/SKILL.md"
    notes_path = ".agents/skills/hsp-script/references/hsp-notes.md"
    skill_text = "# HSP Skill\nUse the HSP module calling convention.\nRead references/hsp-notes.md for details.\n"
    notes_text = (
        "# HSP Notes\nUse distinct names for module parameters.\n"
        "Exit native repeat loops before returning.\n"
        "Convert operands before mixed arithmetic.\n"
    )

    def parse(self, events, references=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "trace.jsonl"
            path.write_text("\n".join(json.dumps(e) for e in events) + "\n")
            return parse_trace(path, references)

    def reference_texts(self):
        return {"skill": [self.skill_text], "notes": [self.notes_text]}

    def test_compound_read_is_verified_by_returned_body(self):
        events = [command_event("/bin/zsh -lc 'cat " + self.skill_path + "; ls -a'", self.skill_text + "other-file\n"),
                  {"type": "item.started", "item": {"type": "file_change"}}]
        result = self.parse(events, self.reference_texts())
        self.assertTrue(result["skill_triggered"])
        self.assertEqual(result["skill_read_extent"], "full")
        self.assertTrue(result["skill_read_before_edit"])
        self.assertEqual(result["read_evidence"][0]["event_line"], 1)

    def test_search_and_pipeline_excerpts_count_as_partial(self):
        output = "2:Use distinct names for module parameters.\n3:Exit native repeat loops before returning.\n"
        for command in [
            f"rg -n 'module|repeat' {self.notes_path}",
            f"ls -a; rg -n -C 2 'module|repeat' {self.notes_path}",
            f"cat {self.notes_path} | grep -E 'module|repeat'",
            f"sed -n '2,3p' {self.notes_path}",
            f"rg --regexp='module|repeat' {self.notes_path}",
        ]:
            with self.subTest(command=command):
                result = self.parse([command_event(command, output)], self.reference_texts())
                self.assertTrue(result["notes_read"])
                self.assertEqual(result["notes_read_extent"], "partial")

    def test_later_command_failure_does_not_erase_returned_text(self):
        command = f"cat {self.notes_path}; printenv | grep '^HSP'"
        result = self.parse([command_event(command, self.notes_text, 1, "failed")], self.reference_texts())
        self.assertTrue(result["notes_read"])
        self.assertEqual(result["notes_read_extent"], "full")

    def test_numbered_full_text_is_still_full(self):
        output = "\n".join(f"{i}:" + line for i, line in enumerate(self.notes_text.splitlines(), 1))
        result = self.parse([command_event(f"rg -n '.' {self.notes_path}", output)], self.reference_texts())
        self.assertEqual(result["notes_read_extent"], "full")

    def test_read_after_edit_is_recorded_separately(self):
        events = [{"type": "item.started", "item": {"type": "file_change"}},
                  command_event(f"cat {self.notes_path}", self.notes_text)]
        result = self.parse(events, self.reference_texts())
        self.assertTrue(result["notes_read"])
        self.assertFalse(result["notes_read_before_edit"])

    def test_read_target_and_matching_content_are_both_required(self):
        for command, output in [
            (f"echo {self.notes_path}", self.notes_text),
            (f"echo 'cat {self.notes_path}'", self.notes_text),
            (f"rg --files {self.notes_path}", self.notes_path),
            (f"rg -n '{self.notes_path}' other.md", self.notes_text),
            (f"cat {self.notes_path}; ls", self.notes_path),
            (f"cat {self.notes_path}", "unrelated document content\nnot the requested source text\n"),
        ]:
            with self.subTest(command=command):
                self.assertFalse(self.parse([command_event(command, output)], self.reference_texts())["notes_read"])

    def test_failed_notes_read_cannot_borrow_skill_body(self):
        shared = "Use distinct names for module parameters.\nExit native repeat loops before returning.\n"
        skill = self.skill_text + shared
        references = {"skill": [skill], "notes": [self.notes_text]}
        event = command_event(f"cat {self.skill_path} {self.notes_path}; ls", skill)
        result = self.parse([event], references)
        self.assertTrue(result["skill_triggered"])
        self.assertFalse(result["notes_read"])
        missing = command_event(f"cat {self.notes_path}; ls", self.notes_text + f"cat: {self.notes_path}: No such file or directory\n")
        self.assertFalse(self.parse([missing], references)["notes_read"])

    def test_native_read_without_body_has_unknown_extent(self):
        event = {"event": "step_update", "step_update": {
            "step_type": "tool", "state": "DONE", "tool_info": {
                "name": "read_file", "parameters": {"Path": self.notes_path}, "output": "441 lines, 21787 bytes"}}}
        result = self.parse([event], self.reference_texts())
        self.assertTrue(result["notes_read"])
        self.assertEqual(result["notes_read_extent"], "unknown")

    def test_native_mcp_body_is_checked(self):
        event = {"type": "item.completed", "item": {"type": "mcp_tool_call", "status": "completed",
                 "tool": "read_file", "arguments": {"path": self.notes_path},
                 "result": {"content": [{"type": "text", "text": self.notes_text}]}}}
        result = self.parse([event], self.reference_texts())
        self.assertEqual(result["notes_read_extent"], "full")

    def test_skill_contents_do_not_establish_notes_read(self):
        result = self.parse([command_event(
            '/bin/zsh -lc \'cat .agents/skills/hsp-script/SKILL.md\'',
            (REPO / "skills/SKILL.md").read_text(),
        )])
        self.assertTrue(result["skill_triggered"])
        self.assertFalse(result["notes_read"])

    def test_successful_notes_read(self):
        result = self.parse([command_event(
            "sed -n '1,100p' .agents/skills/hsp-script/references/hsp-notes.md", "notes",
        )])
        self.assertTrue(result["notes_read"])

    def test_mentions_writes_and_failed_reads_are_not_activation(self):
        path = ".agents/skills/hsp-script/SKILL.md"
        for event in [
            {"type": "item.completed", "item": {"type": "agent_message", "text": path}},
            {"type": "item.completed", "item": {"type": "file_change", "changes": [{"path": path}]}},
            command_event("cat " + path, "permission denied", 1),
            command_event("cat " + path, "", None, "in_progress"),
            command_event("head -c 0 " + path),
            command_event("echo " + path, path),
            command_event("cat missing; echo " + path, path),
        ]:
            with self.subTest(event=event):
                self.assertFalse(self.parse([event])["skill_triggered"])

    def test_agy_only_completed_successful_read(self):
        event = {"event": "step_update", "step_update": {
            "step_index": 2, "step_type": "tool", "state": "ACTIVE",
            "tool_info": {"name": "read_file", "parameters": {
                "Path": ".agents/skills/hsp-script/SKILL.md"}, "output": "49 lines"},
        }}
        self.assertFalse(self.parse([event])["skill_triggered"])
        event["step_update"]["state"] = "DONE"
        self.assertTrue(self.parse([event])["skill_triggered"])
        event["step_update"]["tool_info"]["error"] = "permission denied"
        self.assertFalse(self.parse([event])["skill_triggered"])

    def test_codex_reasoning_usage(self):
        result = self.parse([{"type": "turn.completed", "usage": {
            "input_tokens": 100, "output_tokens": 50, "reasoning_output_tokens": 20,
        }}])
        self.assertEqual(result["thinking_tokens"], 20)
        self.assertEqual(result["total_tokens"], 150)

    def test_oneshot_allows_reading_in_both_adapters(self):
        agy = AgyAdapter()._effective_prompt("task", "oneshot")
        codex = CodexAdapter()._effective_prompt("task", "oneshot")
        self.assertEqual(agy, codex)
        self.assertIn("read-only shell", codex)
        self.assertIn("Do NOT compile, execute, or test the generated solution", codex)
        command = CodexAdapter().build_command(Path("/tmp/workspace"), "task", "oneshot",
                                             AdapterConfig(effort="high"))
        self.assertIn('model_reasoning_effort="high"', command)


class SkillSnapshotTests(unittest.TestCase):
    def test_snapshots_preserve_each_evaluated_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            current = root / "current_source"
            candidate = root / "candidate_source"
            for path, value in [(current, "current"), (candidate, "candidate")]:
                (path / "references").mkdir(parents=True)
                (path / "SKILL.md").write_text(value + " skill")
                (path / "references/hsp-notes.md").write_text(value + " notes")
            run = root / "run"
            frozen = snapshot_skills({"baseline": None, "current": current, "candidate": candidate}, run)
            (candidate / "SKILL.md").write_text("edited after run started")
            self.assertEqual((frozen["candidate"] / "SKILL.md").read_text(), "candidate skill")
            refs, sources = load_read_references(run, {"variants": list(frozen), "base_ref": "HEAD"}, REPO)
            self.assertEqual(refs["current"]["skill"], ["current skill"])
            self.assertEqual(refs["candidate"]["skill"], ["candidate skill"])
            self.assertEqual(set(refs["baseline"]["skill"]), {"current skill", "candidate skill"})
            self.assertEqual(sources["candidate"], "snapshot:candidate")

    def test_legacy_runs_never_use_a_moving_branch_as_reference(self):
        with tempfile.TemporaryDirectory() as tmp, patch("skill_snapshots.subprocess.run") as git:
            refs, sources = load_read_references(Path(tmp), {"variants": ["current"], "base_ref": "HEAD"}, REPO)
            git.assert_not_called()
            self.assertFalse(refs["current"]["skill"])
            self.assertEqual(sources["current"], "unavailable")

    def test_legacy_pinned_commit_can_supply_reference_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            def show(command, **kwargs):
                text = "notes from pinned commit" if command[-1].endswith("hsp-notes.md") else "skill from pinned commit"
                return subprocess.CompletedProcess(command, 0, text, "")
            with patch("skill_snapshots.subprocess.run", side_effect=show):
                refs, sources = load_read_references(Path(tmp), {"variants": ["current"], "base_ref": "abcdef1234"}, REPO)
            self.assertEqual(refs["current"]["notes"], ["notes from pinned commit"])
            self.assertIn("abcdef1234", sources["current"])


class CodexExecutionTests(unittest.TestCase):
    def test_isolation_allows_helpers_and_never_requests_interactive_approval(self):
        with tempfile.TemporaryDirectory() as tmp:
            workdir = Path(tmp) / "workspace"
            workdir.mkdir()
            real_home = Path(tmp) / "real_codex"
            real_home.mkdir()
            (real_home / "auth.json").write_text('"test auth"')
            (real_home / "config.toml").write_text('model = "user model"')
            homes = []

            def invoke(command, **kwargs):
                env = kwargs["env"]
                home = Path(env["CODEX_HOME"])
                homes.append(home.parent)
                self.assertFalse(home.is_relative_to(Path(tempfile.gettempdir())))
                self.assertEqual((home / "auth.json").read_text(), '"test auth"')
                self.assertFalse((home / "config.toml").exists())
                self.assertEqual(stat.S_IMODE(Path(env["XDG_RUNTIME_DIR"]).stat().st_mode), 0o700)
                if command[-1] == "--version":
                    return subprocess.CompletedProcess(command, 0, "codex-cli test", "")
                self.assertIn('approval_policy="never"', command)
                self.assertEqual(command[command.index("--sandbox") + 1], "workspace-write")
                self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", command)
                (workdir / "solution.hsp").write_text("end\n")
                Path(command[command.index("-o") + 1]).write_text("created")
                return subprocess.CompletedProcess(command, 0, "", "")

            with patch.dict(os.environ, {"CODEX_HOME": str(real_home)}), \
                    patch("adapters.codex.subprocess.run", side_effect=invoke) as run:
                artifact = CodexAdapter().run_trial(workdir, None, "task", "oneshot", AdapterConfig())
            self.assertEqual(run.call_count, 2)
            self.assertEqual(artifact.last_message, "created")
            self.assertIsNone(artifact.infrastructure_error)
            self.assertTrue((workdir / "solution.hsp").is_file())
            self.assertTrue(all(not home.exists() for home in homes))

    def test_helper_bootstrap_failure_does_not_invoke_model(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch("adapters.codex.subprocess.run", return_value=subprocess.CompletedProcess(
                ["codex", "--version"], 0, "", "Cannot create Codex helper binaries"
            )) as run:
                artifact = CodexAdapter().run_trial(Path(tmp), None, "task", "oneshot", AdapterConfig())
            self.assertEqual(run.call_count, 1)
            self.assertEqual(run.call_args.args[0][-1], "--version")
            self.assertIsNotNone(artifact.infrastructure_error)

    def test_runner_stops_after_environment_failure(self):
        task = load_tasks("dev", ["hspcl_mixed_type"])[0]
        adapter = Mock()
        adapter.run_trial.return_value = ExecutionArtifact(
            adapter="codex", command=["codex"], returncode=0, wall_time_sec=1,
            timed_out=False, trace_stdout="", stderr="approval request failed", last_message="",
            infrastructure_error="Codex tool approval failed",
        )
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(runner.ADAPTERS, {"codex": lambda: adapter}), \
                    patch.object(runner, "load_tasks", return_value=[task]), \
                    patch.object(runner, "SCRIPT_DIR", Path(tmp)), \
                    redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as errors:
                result = runner.main(["--adapter", "codex", "--variants", "baseline",
                                      "--trials", "3", "--run-id", "test"])
            self.assertEqual(result, 2)
            self.assertEqual(adapter.run_trial.call_count, 1)
            self.assertIn("environment failure", errors.getvalue())
            self.assertTrue((Path(tmp) / "runs/test/baseline/hspcl_mixed_type/trial_1/meta.json").exists())


def claude_init(skills=("hsp-script",)):
    return {"type": "system", "subtype": "init", "claude_code_version": "2.1.0", "skills": list(skills)}


def claude_tool_use(tool_id, name, arguments):
    return {"type": "assistant", "message": {"content": [
        {"type": "tool_use", "id": tool_id, "name": name, "input": arguments}]}}


def claude_tool_result(tool_id, content, is_error=None):
    block = {"type": "tool_result", "tool_use_id": tool_id, "content": content}
    if is_error is not None:
        block["is_error"] = is_error
    return {"type": "user", "message": {"content": [block]}}


def claude_result(text="done", is_error=False, subtype="success", **extra):
    event = {"type": "result", "subtype": subtype, "is_error": is_error, "num_turns": 4,
             "result": text, "usage": {"input_tokens": 8, "cache_creation_input_tokens": 100,
                                       "cache_read_input_tokens": 300, "output_tokens": 50,
                                       "output_tokens_details": {"thinking_tokens": 20}}}
    event.update(extra)
    return event


class ClaudeTraceTests(unittest.TestCase):
    notes_path = TraceTests.notes_path
    skill_text = TraceTests.skill_text
    notes_text = TraceTests.notes_text
    parse = TraceTests.parse
    skill_body_dir = "/tmp/ws/.claude/skills/hsp-script"
    skill_file = "---\nname: hsp-script\ndescription: HSP skill\n---\n\n" + TraceTests.skill_text

    def references(self):
        return {"skill": [self.skill_file], "notes": [self.notes_text]}

    def skill_events(self, body=None):
        body = self.skill_text if body is None else body
        return [claude_init(), claude_tool_use("t1", "Skill", {"skill": "hsp-script"}),
                claude_tool_result("t1", "Launching skill: hsp-script"),
                {"type": "user", "isSynthetic": True, "message": {"content": [{"type": "text",
                 "text": f"Base directory for this skill: {self.skill_body_dir}\n\n" + body}]}}]

    def test_skill_tool_body_counts_as_full_skill_read(self):
        events = self.skill_events() + [claude_tool_use("t2", "Write", {"file_path": "a.hsp"})]
        result = self.parse(events, self.references())
        self.assertTrue(result["skill_triggered"])
        self.assertEqual(result["skill_read_extent"], "full")
        self.assertEqual(result["read_evidence"][0]["evidence"], "skill_tool")
        self.assertTrue(result["skill_read_before_edit"])
        self.assertFalse(result["notes_read"])

    def test_failed_or_other_skill_is_not_evidence(self):
        events = self.skill_events()
        events[2] = claude_tool_result("t1", "Unknown skill", True)
        self.assertFalse(self.parse(events, self.references())["skill_triggered"])
        events = self.skill_events()
        events[1] = claude_tool_use("t1", "Skill", {"skill": "dataviz"})
        self.assertFalse(self.parse(events, self.references())["skill_triggered"])

    def test_read_tool_numbered_output_is_full(self):
        numbered = "\n".join(f"{i}\t{line}" for i, line in enumerate(self.notes_text.splitlines(), 1))
        events = [claude_init(), claude_tool_use("r1", "Read", {"file_path": "/w/" + self.notes_path}),
                  claude_tool_result("r1", numbered)]
        result = self.parse(events, self.references())
        self.assertTrue(result["notes_read"])
        self.assertEqual(result["notes_read_extent"], "full")
        events[2] = claude_tool_result("r1", "File does not exist.", True)
        self.assertFalse(self.parse(events, self.references())["notes_read"])

    def test_grep_tool_content_counts_as_excerpt(self):
        notes = "/w/" + self.notes_path
        output = "2:Use distinct names for module parameters.\n3-Exit native repeat loops before returning."
        events = [claude_init(), claude_tool_use("g1", "Grep", {
            "pattern": "module", "path": notes, "output_mode": "content", "-C": 1}),
            claude_tool_result("g1", output)]
        result = self.parse(events, self.references())
        self.assertTrue(result["notes_read"])
        self.assertEqual(result["notes_read_extent"], "partial")
        self.assertEqual(result["read_evidence"][0]["evidence"], "native_search")
        directory = [claude_init(), claude_tool_use("g2", "Grep", {
            "pattern": "module", "path": "/w/.claude/skills", "output_mode": "content"}),
            claude_tool_result("g2", "\n".join(f"{notes}:{line}" for line in output.split("\n")))]
        self.assertEqual(self.parse(directory, self.references())["notes_read_extent"], "partial")
        for arguments, text, error in [
            ({"pattern": "module", "path": notes}, notes, None),
            ({"pattern": "module", "path": notes, "output_mode": "count"}, "2", None),
            ({"pattern": "zzz", "path": notes, "output_mode": "content"}, "No matches found", None),
            ({"pattern": "module", "path": notes, "output_mode": "content"}, output, True),
        ]:
            with self.subTest(arguments=arguments):
                events = [claude_init(), claude_tool_use("g3", "Grep", arguments),
                          claude_tool_result("g3", text, error)]
                self.assertFalse(self.parse(events, self.references())["notes_read"])

    def test_bash_read_uses_returned_text(self):
        events = [claude_init(), claude_tool_use("b1", "Bash", {"command": f"ls; cat {self.notes_path}"}),
                  claude_tool_result("b1", "a.hsp\n" + self.notes_text, False)]
        self.assertEqual(self.parse(events, self.references())["notes_read_extent"], "full")
        events[2] = claude_tool_result("b1", "This command requires approval", True)
        self.assertFalse(self.parse(events, self.references())["notes_read"])

    def test_usage_turns_and_tool_calls(self):
        events = self.skill_events() + [claude_tool_use("t2", "Write", {"file_path": "a.hsp"}),
                                        claude_tool_result("t2", "ok"), claude_result()]
        result = self.parse(events, self.references())
        self.assertEqual(result["tool_calls"], 2)
        self.assertEqual(result["turns"], 4)
        self.assertEqual(result["input_tokens"], 408)
        self.assertEqual(result["output_tokens"], 50)
        self.assertEqual(result["thinking_tokens"], 20)
        self.assertEqual(result["total_tokens"], 458)
        self.assertEqual(result["result_response"], "done")
        self.assertFalse(result["agent_failed"])
        self.assertTrue(self.parse([claude_init(), claude_result(subtype="error_max_turns", is_error=True)])["agent_failed"])

    def test_skill_listed_in_session_is_reported(self):
        self.assertTrue(self.parse([claude_init()])["skill_listed"])
        self.assertFalse(self.parse([claude_init(("dataviz",))])["skill_listed"])
        self.assertIsNone(self.parse([command_event("ls")])["skill_listed"])

    def test_api_failures_are_infrastructure_errors(self):
        for event in [claude_result("API Error: 401 authentication_error", True, api_error_status=401),
                      claude_result("Not logged in · Please run /login", True)]:
            with self.subTest(event=event["result"]):
                self.assertIsNotNone(infrastructure_error("", json.dumps(event)))
        agent_failure = claude_result("", True, subtype="error_max_turns")
        self.assertIsNone(infrastructure_error("", json.dumps(agent_failure)))


class ClaudeExecutionTests(unittest.TestCase):
    def test_oneshot_forbids_compiling_and_agentic_uses_sandbox(self):
        adapter = ClaudeAdapter()
        oneshot = adapter.build_command(Path("/tmp/w"), "task", "oneshot", AdapterConfig(model="sonnet", effort="high"))
        self.assertIn("Do NOT compile", oneshot[oneshot.index("-p") + 1])
        self.assertEqual(oneshot[oneshot.index("--output-format") + 1], "stream-json")
        self.assertNotIn("Bash", oneshot[oneshot.index("--allowedTools") + 1].split())
        self.assertNotIn("--settings", oneshot)
        self.assertNotIn("--dangerously-skip-permissions", oneshot)
        self.assertEqual(oneshot[oneshot.index("--effort") + 1], "high")
        agentic = adapter.build_command(Path("/tmp/w"), "task", "agentic", AdapterConfig())
        settings = json.loads(agentic[agentic.index("--settings") + 1])
        self.assertTrue(settings["sandbox"]["enabled"])
        self.assertFalse(settings["sandbox"]["allowUnsandboxedCommands"])

    def test_isolation_copies_only_credentials_and_syncs_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            workdir = root / "workspace"
            workdir.mkdir()
            real = root / "real_claude"
            (real / "skills" / "hsp-script").mkdir(parents=True)
            (real / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"expiresAt": 1}}))
            (real / "settings.json").write_text("{}")
            skill = root / "skill"
            skill.mkdir()
            (skill / "SKILL.md").write_text("skill")
            seen = {}

            def invoke(command, **kwargs):
                env = kwargs["env"]
                config = Path(env["CLAUDE_CONFIG_DIR"])
                seen.update(config=config, env=env)
                self.assertEqual(sorted(p.name for p in config.iterdir()), [".credentials.json"])
                self.assertEqual(Path(env["HOME"]), config.parent)
                self.assertTrue((workdir / ".claude/skills/hsp-script/SKILL.md").is_file())
                (config / ".credentials.json").write_text(json.dumps({"claudeAiOauth": {"expiresAt": 2}}))
                stream = json.dumps(claude_init()) + "\n" + json.dumps(claude_result("created")) + "\n"
                return subprocess.CompletedProcess(command, 0, stream, "")

            env = {"CLAUDE_CONFIG_DIR": str(real), "CLAUDECODE": "1"}
            with patch.dict(os.environ, env), patch.dict(os.environ, {}, clear=False) as patched, \
                    patch("adapters.claude.subprocess.run", side_effect=invoke):
                patched.pop("ANTHROPIC_API_KEY", None)
                patched.pop("CLAUDE_CODE_OAUTH_TOKEN", None)
                artifact = ClaudeAdapter().run_trial(workdir, skill, "task", "oneshot", AdapterConfig())
            self.assertEqual(artifact.last_message, "created")
            self.assertIsNone(artifact.infrastructure_error)
            self.assertNotIn("CLAUDECODE", seen["env"])
            self.assertFalse(seen["config"].exists())
            self.assertEqual(json.loads((real / ".credentials.json").read_text())["claudeAiOauth"]["expiresAt"], 2)
            with patch.dict(os.environ, env):
                self.assertIn(real / "skills" / "hsp-script", ClaudeAdapter().detect_global_skill_paths())


class HspScoringTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.toolchain = discover_toolchain()
        if not cls.toolchain.hspcmp or not cls.toolchain.hsp3cl:
            raise unittest.SkipTest("OpenHSP hspcmp/hsp3cl not installed")
        cls.tasks = {t["id"]: t for t in load_tasks("all", None)}
        cls.sample = Path(__file__).with_name("module_sum.hsp").read_text()

    def score(self, task, source, execution=None, events=(), variant="current", stderr=""):
        with tempfile.TemporaryDirectory() as tmp:
            trial = Path(tmp)
            (trial / "workspace").mkdir()
            if source is not None:
                (trial / "workspace" / task["expected_output_file"]).write_text(source)
            meta = {"execution": execution if execution is not None else {
                "returncode": 0, "timed_out": False}}
            (trial / "meta.json").write_text(json.dumps(meta))
            (trial / "trace.jsonl").write_text("\n".join(json.dumps(e) for e in events))
            (trial / "stderr.log").write_text(stderr)
            return score_trial(trial, task, variant, self.toolchain, None)

    def test_working_code_passes_without_prescribed_parameter_names(self):
        task = self.tasks["hspcl_module_sum"]
        scored = self.score(task, self.sample)
        self.assertTrue(scored["overall_pass"])
        self.assertTrue(scored["l1"]["compile"]["ok"])
        self.assertTrue(scored["l1"]["runtime"]["ok"])
        self.assertFalse(scored["l1"]["style"]["ok"])
        self.assertNotIn("uses_param_prefix", scored["l1"]["static"]["details"])

    def test_hsp3cl_runtime_declaration_is_optional(self):
        task = self.tasks["hspcl_module_sum"]
        included = Path(__file__).with_name("module_sum_include.hsp").read_text()
        self.assertNotIn("#runtime", included)
        scored = self.score(task, included)
        self.assertTrue(scored["overall_pass"])
        self.assertTrue(scored["l1"]["style"]["details"]["requires_runtime:hsp3cl"]["passed"])
        with tempfile.TemporaryDirectory() as tmp:
            for name, source, runtime in [("include", included, b"hsp3cl"),
                                          ("none", included.split("\n", 1)[1], b"hsp3_64")]:
                path = Path(tmp) / f"{name}.hsp"
                path.write_text(source)
                compiled = compile_hsp(path, toolchain=self.toolchain)
                self.assertIn(runtime, compiled.ax_bytes)
        missing = self.score(task, included.split("\n", 1)[1])
        self.assertNotIn("requires_runtime:hsp3cl", missing["l1"]["static"]["details"])
        self.assertFalse(missing["l1"]["style"]["details"]["requires_runtime:hsp3cl"]["passed"])
        self.assertTrue(missing["overall_pass"])

    def test_agent_failures_override_valid_artifact(self):
        task = self.tasks["hspcl_module_sum"]
        for execution in [
            {"returncode": 42, "timed_out": False},
            {"returncode": 0, "timed_out": True},
            {},
        ]:
            with self.subTest(execution=execution):
                self.assertFalse(self.score(task, self.sample, execution)["overall_pass"])
        failed = self.score(task, self.sample, events=[{"type": "turn.failed"}])
        self.assertFalse(failed["overall_pass"])
        report = build_report({"variants": ["current"], "trials": [failed]}, "current", "current")
        self.assertIn("agent execution failed or timed out", report)

    def test_runtime_output_is_still_checked(self):
        task = self.tasks["hspcl_module_sum"]
        scored = self.score(task, self.sample.replace("return total", "return 0"))
        self.assertTrue(scored["l1"]["compile"]["ok"])
        self.assertFalse(scored["l1"]["runtime"]["stdout_match"])
        self.assertFalse(scored["overall_pass"])
        self.assertTrue(scored["evaluation_valid"])

    def test_approval_error_is_invalid_even_when_cli_exits_zero(self):
        task = self.tasks["hspcl_module_sum"]
        stderr = "ERROR file change approval is not supported in exec mode for thread test"
        scored = self.score(task, None, stderr=stderr)
        self.assertFalse(scored["evaluation_valid"])
        self.assertIsNone(scored["overall_pass"])
        summary = summarize_variant([scored], "current")
        self.assertEqual(summary["invalid_count"], 1)
        self.assertEqual(summary["count"], 0)
        self.assertIsNone(summary["compile_dev"])
        self.assertIsNone(summary["overall_dev"])
        report = build_report({"variants": ["current"], "trials": [scored]}, "current", "current")
        self.assertIn("invalid=1", report)
        self.assertIn("[FAIL] No invalid environment trials", report)

    def test_missing_sandbox_helper_is_invalid(self):
        event = command_event("cat input.hsp", "bwrap: execvp codex-linux-sandbox: No such file or directory", 1)
        scored = self.score(self.tasks["hspcl_module_sum"], None, events=[event])
        self.assertFalse(scored["evaluation_valid"])
        self.assertIn("sandbox helper", scored["infrastructure_error"])

    def test_baseline_reading_skill_is_contaminated(self):
        event = command_event("cat .agents/skills/hsp-script/SKILL.md", "skill contents")
        scored = self.score(self.tasks["hspcl_module_sum"], self.sample,
                            events=[event], variant="baseline")
        self.assertTrue(scored["l0"]["contaminated"])
        self.assertFalse(scored["overall_pass"])

    def test_missing_trials_are_scored_instead_of_dropped(self):
        task = self.tasks["hspcl_module_sum"]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "manifest.json").write_text(json.dumps({
                "variants": ["baseline", "current"], "trials": 2, "tasks": [task],
            }))
            with redirect_stdout(io.StringIO()):
                self.assertEqual(score_main([str(root)]), 0)
            scores = json.loads((root / "scores.json").read_text())
            self.assertEqual(len(scores["trials"]), 4)
            self.assertTrue(all(t["overall_pass"] is None for t in scores["trials"]))
            self.assertTrue(all(not t["evaluation_valid"] for t in scores["trials"]))
            self.assertEqual([t["trial"] for t in scores["trials"]], [1, 2, 1, 2])
            self.assertIn("invalid=2", build_report(scores, "baseline", "current"))

    def test_gui_result_is_labeled_as_compile_only(self):
        scored = self.score(self.tasks["hsp3_timer_compile"], "await 1\nend\n")
        self.assertTrue(scored["l1"]["compile"]["ok"])
        self.assertEqual(scored["assessment_scope"], "compile-only")
        summary = summarize_variant([scored], "current")
        self.assertEqual(summary["compile_only_count"], 1)
        report = build_report({"variants": ["current"], "trials": [scored]}, "current", "current")
        self.assertIn("GUI behavior unverified", report)
        self.assertIn("Automated Checks Pass", report)
        self.assertNotIn("Functional Overall Pass", report)

    def test_negative_task_requires_file_and_no_skill_activation(self):
        task = self.tasks["neg_python_sort"]
        self.assertFalse(self.score(task, None)["overall_pass"])
        source = "def sort_records(items):\n    return sorted(items, key=lambda x: (-x['score'], x['name']))\n"
        self.assertTrue(self.score(task, source)["overall_pass"])
        event = command_event("cat .agents/skills/hsp-script/SKILL.md", "skill contents")
        self.assertFalse(self.score(task, source, events=[event])["overall_pass"])

if __name__ == "__main__":
    unittest.main()
