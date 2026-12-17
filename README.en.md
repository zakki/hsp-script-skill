# hsp-script

Skill for writing, editing, reviewing, and explaining Hot Soup Processor scripts for HSP3/OpenHSP. Works with Codex, Claude Code, Antigravity, and Gemini CLI.

## Scope

- Standard HSP3 windowed scripts
- HSPCL console scripts
- HSP3Dish scripts
- HGIMG4 scripts
- `.as` module files
- OpenHSP sample, help, and test code

This skill helps Codex, Claude Code, Antigravity, and Gemini CLI keep HSP-specific style and conventions in mind, including labels, `repeat`/`loop`, `gosub`, command-style statements, HSP preprocessor directives, the Windows HSP package layout, and OpenHSP repository layout conventions.

The primary target is the official Windows HSP 3.7 package, which is likely the most common user environment. The skill treats `hsed3.exe`, `hspcmp.exe`, `hsp3.exe`, `hsp3cl.exe`, `hsp3dish.exe`, `common/`, `sample/`, `doclib/`, and `hsphelp/` as the normal reference layout. Linux+OpenHSP source-tree usage is documented as a supplementary development and verification environment.

## Before Installing (Effectiveness)

> [!NOTE]
> Fortunately (and slightly unfortunately for this repository), frontier models as of December 2026 (such as the default models in Claude Code, Codex, and Antigravity) already write HSP3 quite well out of the box. **Try working without this skill first, and only install it if vanilla results fall short.**

In a small benchmark of HSPCL, compilation, and code-review tasks (12 tasks × 3 trials), vanilla agents that could run `hspcmp` / `hsp3cl` locally and self-correct already reached a 100% automated check pass rate (larger GUI, HSP3Dish, and HGIMG4 applications were not evaluated). Enabling the skill also tends to increase token usage and wall-clock time due to extra reference lookups.

This skill is still useful when:

- You cannot run a compiler/runtime locally and want better one-shot generation or review (fewer first-try pitfalls such as built-in command name collisions, and lower reasoning overhead).
- You are using a smaller/faster model or one with weaker HSP3 knowledge.
- You want consistent style conventions (such as `#deffunc` parameter naming) and Windows HSP 3.7 package / OpenHSP layout assumptions.

## Installation

### Quick Install

| Tool | Command |
|---|---|
| Claude Code | `/plugin install hsp-script --marketplace zakki/hsp-script-skill` |
| Antigravity | `agy plugin install https://github.com/zakki/hsp-script-skill` |
| Gemini CLI | `gemini skills install https://github.com/zakki/hsp-script-skill` |
| Codex CLI | `codex plugin marketplace add zakki/hsp-script-skill`<br>`codex plugin add hsp-script@hsp-script-skill` |

- Codex CLI: use a version that supports `codex plugin` and run the two commands above in order from a terminal. The first registers the marketplace; the second installs the plugin. Start a new session after installation. You can also manage plugins from registered marketplaces with `/plugins` inside a session. For environments without plugin support, such as the IDE extension, use manual installation or `skill-installer` below.
- Claude Code: run the command inside a session, or `claude plugin install hsp-script --marketplace zakki/hsp-script-skill` from a terminal. Fetch updates with `/plugin marketplace update` (restart to apply).
- Gemini CLI: pass `--scope workspace` to install only for the current project. In an interactive session, use `/skills list` and `/skills reload` to inspect and rescan skills.

### Manual Installation (using a local clone directly)

Clone the repository and create a link named `hsp-script` in the tool's skills directory that points to the repository's `skills/` directory. Point it at `skills/`, not the repository root. Changes in the clone take effect directly, so this is also the setup for developing the skill itself.

| Tool | Personal (all projects) | Per project |
|---|---|---|
| Codex | `~/.codex/skills/hsp-script` | `.agents/skills/hsp-script` |
| Claude Code | `~/.claude/skills/hsp-script` | `.claude/skills/hsp-script` |
| Antigravity | `~/.gemini/config/skills/hsp-script` | `.agents/skills/hsp-script` |
| Gemini CLI | `~/.gemini/skills/hsp-script` | `.gemini/skills/hsp-script` |

On Windows, `~` is `%USERPROFILE%`. Codex, Antigravity, and Gemini CLI also discover the shared path `~/.agents/skills/hsp-script`, so one link there can serve all three. Older standalone Antigravity IDE setups use `~/.gemini/antigravity/skills/hsp-script`.

Windows (PowerShell) example for Codex. Creating a junction normally does not require administrator privileges or Developer Mode. For other tools, replace `$dest` with a path from the table.

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
$dest = Join-Path $HOME ".codex\skills\hsp-script"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Split-Path $dest)
New-Item -ItemType Junction -Path $dest -Target (Join-Path $repo "skills")
```

macOS / Linux example for Codex:

```bash
git clone https://github.com/zakki/hsp-script-skill ~/git/hsp-script-skill
mkdir -p ~/.codex/skills
ln -s ~/git/hsp-script-skill/skills ~/.codex/skills/hsp-script
```

If the destination path already exists, back up anything you need from it first. Restart the tool or reload skills if your environment requires it.

Notes:

- To install just the skill in Codex, you can also enter `$skill-installer https://github.com/zakki/hsp-script-skill/tree/main/skills --name hsp-script` in a session. Restart Codex if it does not appear.
- Gemini CLI can also link a local clone with `gemini skills link <clone-dir>` (pass the repository root).
- In Claude Code, changes to `SKILL.md` are picked up live within a session; a restart is only needed after creating the link. To try the plugin form from a local clone, use `claude --plugin-dir <clone-dir>`.

## Usage

Mention HSP, HSP3, OpenHSP, `.hsp`, or `.as` work in your prompt so the agent activates this skill automatically. You can also invoke it explicitly where supported:

- Codex: `Use $hsp-script:hsp-script to write a small HSP3 windowed sample.` for a plugin install, or `Use $hsp-script to write a small HSP3 windowed sample.` for a standalone skill install.
- Claude Code: `/hsp-script:hsp-script` (plugin install) or `/hsp-script` (manual link)
- Antigravity: `/hsp-script`
- Gemini CLI: Trigger automatically by mentioning HSP / `.hsp` (check status with `/skills list`)

Example prompts:

```text
HSP3で簡単な時計スクリプトを書いて
```

```text
Use $hsp-script to review this .hsp file for syntax issues.
```

```text
Create a touch input sample for OpenHSP sample/hsp3dish.
```

## Files

- `AGENTS.md`: Development policy for agents updating this skill repository.
- `plugin.json`: Antigravity plugin manifest for `agy plugin install`.
- `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`: Shared Claude Code / Codex plugin and marketplace manifests.
- `skills/SKILL.md`: Skill instructions and trigger description.
- `skills/references/hsp-notes.md`: HSP syntax notes, examples, runtime guidance, and OpenHSP repository hints.
- `skills/agents/openai.yaml`: UI metadata for Codex skill lists.
- `test/plugin-install/`: Checks Codex marketplace registration, installation, and skill discovery in a temporary environment.
- `README.md`: Japanese README.
