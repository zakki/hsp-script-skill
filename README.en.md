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

## Installation

Run the following commands in PowerShell. They clone the repository to `%USERPROFILE%\git\hsp-script-skill` and create a directory junction from each tool's personal skills directory to `skills/`. Creating a junction normally does not require administrator privileges or Developer Mode.

### Codex (Windows)

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Join-Path $HOME ".codex\skills")
New-Item -ItemType Junction `
  -Path (Join-Path $HOME ".codex\skills\hsp-script") `
  -Target (Join-Path $repo "skills")
```

If `%USERPROFILE%\.codex\skills\hsp-script` already exists, back up anything you need from it before creating the junction.

Restart Codex or reload skills if your environment requires it.

### Claude Code (Windows)

If you have already cloned the repository, omit the `git clone` line.

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Join-Path $HOME ".claude\skills")
New-Item -ItemType Junction `
  -Path (Join-Path $HOME ".claude\skills\hsp-script") `
  -Target (Join-Path $repo "skills")
```

The skill is recognized as `%USERPROFILE%\.claude\skills\hsp-script\SKILL.md` and is available across all projects. To use it on a per-project basis, create the junction at `.claude\skills\hsp-script` in the project root instead of the personal skills directory.

Changes to `SKILL.md` are picked up live within the current session (no restart needed). A restart is only required when creating the junction for the first time.

### Antigravity (Windows)

If you have the Antigravity CLI (`agy`), you can install this repository directly as a plugin (no manual `git clone` or junction required):

```powershell
agy plugin install https://github.com/zakki/hsp-script-skill
```

To install manually as a skill directory (omit `git clone` if you have already cloned the repository):

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Join-Path $HOME ".gemini\config\skills")
New-Item -ItemType Junction `
  -Path (Join-Path $HOME ".gemini\config\skills\hsp-script") `
  -Target (Join-Path $repo "skills")
```

To use it on a per-project basis, create the junction at `.agents\skills\hsp-script` in the project root. For older standalone Antigravity IDE setups that read global skills from the legacy path, use `%USERPROFILE%\.gemini\antigravity\skills\hsp-script`.

### Gemini CLI (Windows)

Install directly with the Gemini CLI (no manual `git clone` or junction required):

```powershell
gemini skills install https://github.com/zakki/hsp-script-skill
```

Pass `--scope workspace` to install only for the current project. To track updates from a local clone immediately, run `gemini skills link $repo`, or create a junction at `%USERPROFILE%\.gemini\skills\hsp-script` (`.gemini\skills\hsp-script` or `.agents\skills\hsp-script` for workspace scope).

Inside an interactive session, use `/skills list` to inspect discovered skills and `/skills reload` to rescan.

### Shared Path (Codex / Antigravity / Gemini CLI)

Codex, Antigravity, and Gemini CLI all discover skills under `%USERPROFILE%\.agents\skills\hsp-script` (`~/.agents/skills/hsp-script` on macOS/Linux, or `.agents/skills/hsp-script` per project). If you use multiple of those tools together, you can link `skills/` once to that shared directory instead of per-tool directories (Claude Code still uses `.claude/skills/`).

### macOS / Linux

Antigravity CLI and Gemini CLI support direct installation:

```bash
# Antigravity
agy plugin install https://github.com/zakki/hsp-script-skill

# Gemini CLI
gemini skills install https://github.com/zakki/hsp-script-skill
```

To link a local clone directly, symlink the repository's `skills/` directory into each tool's personal skills directory:

```bash
git clone https://github.com/zakki/hsp-script-skill ~/git/hsp-script-skill

# Codex
mkdir -p ~/.codex/skills
ln -s ~/git/hsp-script-skill/skills ~/.codex/skills/hsp-script

# Claude Code
mkdir -p ~/.claude/skills
ln -s ~/git/hsp-script-skill/skills ~/.claude/skills/hsp-script

# Antigravity (manual symlink)
mkdir -p ~/.gemini/config/skills
ln -s ~/git/hsp-script-skill/skills ~/.gemini/config/skills/hsp-script

# Gemini CLI (link local clone)
gemini skills link ~/git/hsp-script-skill
# Or manual symlink:
# mkdir -p ~/.gemini/skills
# ln -s ~/git/hsp-script-skill/skills ~/.gemini/skills/hsp-script
```

## Usage

Mention HSP, HSP3, OpenHSP, `.hsp`, or `.as` work in your prompt so the agent activates this skill automatically. You can also invoke it explicitly where supported:

- Codex: `Use $hsp-script to write a small HSP3 windowed sample.`
- Claude Code / Antigravity: `/hsp-script`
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
- `skills/SKILL.md`: Skill instructions and trigger description.
- `skills/references/hsp-notes.md`: HSP syntax notes, examples, runtime guidance, and OpenHSP repository hints.
- `skills/agents/openai.yaml`: UI metadata for Codex skill lists.
- `README.md`: Japanese README.

## Notes

When creating manual junctions or symlinks, every tool should load the `skills/` directory rather than the repository root. Point the junction or symlink to `hsp-script-skill/skills/`, not to the repository root (`agy plugin install`, `gemini skills install`, and `gemini skills link` accept the repository URL or root directory directly).
