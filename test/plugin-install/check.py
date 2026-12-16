"""Check Codex marketplace installation and skill discovery without user changes."""

import json
import os
from pathlib import Path
from queue import Queue
import shutil
import subprocess
import tempfile
from threading import Thread


PLUGIN_ID = "hsp-script@hsp-script-skill"


def run_codex(args, cwd, env):
    result = subprocess.run(
        ["codex", *args], cwd=cwd, env=env, capture_output=True, text=True,
        timeout=30,
    )
    if result.returncode:
        raise RuntimeError(f"codex {' '.join(args)}\n{result.stdout}\n{result.stderr}")
    return json.loads(result.stdout)


def list_skills(cwd, env):
    with tempfile.TemporaryFile(mode="w+") as stderr:
        process = subprocess.Popen(
            ["codex", "app-server", "--stdio"], cwd=cwd, env=env,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
            text=True, encoding="utf-8",
        )
        messages = Queue()

        def read_messages():
            for line in process.stdout:
                messages.put(json.loads(line))
            messages.put(None)

        reader = Thread(target=read_messages, daemon=True)
        reader.start()

        def send(message):
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()

        def request(request_id, method, params):
            send({"id": request_id, "method": method, "params": params})
            while True:
                message = messages.get(timeout=30)
                if message is None:
                    stderr.seek(0)
                    raise RuntimeError(f"App server exited: {stderr.read()}")
                if message.get("id") == request_id:
                    if "error" in message:
                        raise RuntimeError(message["error"])
                    return message["result"]

        try:
            request(1, "initialize", {
                "clientInfo": {"name": "hsp-plugin-check", "version": "1.0.0"},
                "capabilities": {"experimentalApi": True},
            })
            send({"method": "initialized"})
            return request(2, "skills/list", {
                "cwds": [str(cwd)], "forceReload": True,
            })
        finally:
            process.stdin.close()
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
            reader.join(timeout=5)
            process.stdout.close()


def main():
    source = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory(prefix="hsp-plugin-check-") as temporary:
        root = Path(temporary)
        repo = root / "repo"
        repo.mkdir()
        for name in ("plugin.json", ".claude-plugin", "skills"):
            path = source / name
            if path.is_dir():
                shutil.copytree(path, repo / name)
            else:
                shutil.copy2(path, repo / name)
        codex_dir = root / "codex"
        codex_dir.mkdir()
        env = dict(os.environ, CODEX_HOME=str(codex_dir))

        marketplace = run_codex([
            "plugin", "marketplace", "add", str(repo), "--json",
        ], root, env)
        assert marketplace["marketplaceName"] == "hsp-script-skill", marketplace
        installed = run_codex([
            "plugin", "add", PLUGIN_ID, "--json",
        ], root, env)
        assert installed["pluginId"] == PLUGIN_ID, installed
        installed_path = Path(installed["installedPath"])
        assert installed_path.is_relative_to(codex_dir), installed_path
        for relative in (
            "SKILL.md", "references/hsp-notes.md", "agents/openai.yaml",
        ):
            assert (installed_path / "skills" / relative).read_bytes() == (
                source / "skills" / relative
            ).read_bytes(), relative

        result = list_skills(repo, env)
        skills = [
            skill for entry in result["data"] for skill in entry["skills"]
            if skill.get("pluginId") == PLUGIN_ID
        ]
        assert len(skills) == 1, skills
        assert skills[0]["name"] == "hsp-script:hsp-script", skills
        assert skills[0]["enabled"], skills
        assert Path(skills[0]["path"]).resolve() == (
            installed_path / "skills" / "SKILL.md"
        ).resolve(), skills
        print("PASS: marketplace registration, plugin installation, bundled files,")
        print("      and enabled hsp-script:hsp-script discovery from the cache.")


if __name__ == "__main__":
    main()
