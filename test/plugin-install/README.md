# Codex plugin installation check

Run from the repository root with Python 3.9+ and a Codex CLI that provides
`codex plugin marketplace add` and `codex plugin add`:

```bash
python3 test/plugin-install/check.py
```

On Windows, use `python` or `py -3` instead of `python3` if needed.

The check copies the package into a temporary directory and uses a separate
`CODEX_HOME` for its child processes. It registers the local marketplace,
installs `hsp-script@hsp-script-skill`, compares the bundled skill and reference
files, then requests `skills/list` from a fresh app server. It verifies that
`hsp-script:hsp-script` is enabled and loaded from the installed plugin cache.
Temporary files and the app server are cleaned up; user settings are untouched.
No model request or GitHub download is needed.

Verified with Codex CLI 0.177.4. The existing `.claude-plugin/marketplace.json`
and `.claude-plugin/plugin.json` work with this version, including the single
skill at `skills/SKILL.md`; a Codex-specific manifest is not required.
See the official [plugin packaging guide](https://developers.openai.com/plugins/build/plugins)
for Claude-compatible manifests and marketplace support.

This validates the local package. GitHub installation additionally requires
publishing the package files to the branch users install from.
