# hsp-script

Skill for writing, editing, reviewing, and explaining Hot Soup Processor scripts for HSP3/OpenHSP. Works with both Codex and Claude Code.

## Scope

- Standard HSP3 windowed scripts
- HSPCL console scripts
- HSP3Dish scripts
- HGIMG4 scripts
- `.as` module files
- OpenHSP sample, help, and test code

This skill helps Codex and Claude Code keep HSP-specific style and conventions in mind, including labels, `repeat`/`loop`, `gosub`, command-style statements, HSP preprocessor directives, the Windows HSP package layout, and OpenHSP repository layout conventions.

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

### macOS / Linux

On macOS or Linux, symlink the repository's `skills/` directory into each tool's personal skills directory:

```bash
git clone https://github.com/zakki/hsp-script-skill ~/git/hsp-script-skill

# Codex
mkdir -p ~/.codex/skills
ln -s ~/git/hsp-script-skill/skills ~/.codex/skills/hsp-script

# Claude Code
mkdir -p ~/.claude/skills
ln -s ~/git/hsp-script-skill/skills ~/.claude/skills/hsp-script
```

## Usage

Mention HSP, HSP3, OpenHSP, `.hsp`, or `.as` work in your prompt. You can also invoke the skill explicitly:

```text
Use $hsp-script to write a small HSP3 windowed sample.
```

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
- `skills/SKILL.md`: Skill instructions and trigger description.
- `skills/references/hsp-notes.md`: HSP syntax notes, examples, runtime guidance, and OpenHSP repository hints.
- `skills/agents/openai.yaml`: UI metadata for skill lists.
- `README.md`: Japanese README.

## Notes

Both Codex and Claude Code should load the `skills/` directory, not the repository root. Point the junction or symlink to `hsp-script-skill/skills/`, not to the repository root.
