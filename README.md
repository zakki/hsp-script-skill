# hsp-script

HSP3/OpenHSP のスクリプトを書く・直す・レビューする・説明するための skill です。Codex、Claude Code、Antigravity、Gemini CLI に対応しています。

## 対応範囲

- 通常の HSP3 ウィンドウ付きスクリプト
- HSPCL 向けのコンソールスクリプト
- HSP3Dish 向けスクリプト
- HGIMG4 向けスクリプト
- `.as` モジュールファイル
- OpenHSP リポジトリ内の sample、help、test 用コード

このskillは、Codex・Claude Code・Antigravity・Gemini CLI などのエージェントが HSP らしい書き方を保てるように、ラベル、`repeat`/`loop`、`gosub`、コマンド形式の文、HSPプリプロセッサ、Windows版HSPパッケージの構成、OpenHSPリポジトリ内の慣例を参照するための指示をまとめています。

主な想定環境は、利用者が多いと思われるWindows版HSP 3.7パッケージです。`hsed3.exe`、`hspcmp.exe`、`hsp3.exe`、`hsp3cl.exe`、`hsp3dish.exe`、`common/`、`sample/`、`doclib/`、`hsphelp/` を通常の参照先として扱います。Linux+OpenHSPのソースツリーは、開発・検証向けの補足環境として扱います。

## インストール

以下のコマンドは PowerShell で実行してください。リポジトリを `%USERPROFILE%\git\hsp-script-skill` に clone し、各ツールの personal skills ディレクトリから `skills/` へのディレクトリ・ジャンクションを作成します。ジャンクションの作成には通常、管理者権限や開発者モードは必要ありません。

### Codex（Windows）

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Join-Path $HOME ".codex\skills")
New-Item -ItemType Junction `
  -Path (Join-Path $HOME ".codex\skills\hsp-script") `
  -Target (Join-Path $repo "skills")
```

すでに `%USERPROFILE%\.codex\skills\hsp-script` が存在する場合は、必要な内容を退避してからジャンクションを作成してください。

環境によっては、Codex の再起動または skill の再読み込みが必要です。

### Claude Code（Windows）

すでにリポジトリを clone 済みの場合、`git clone` の行は省略できます。

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Join-Path $HOME ".claude\skills")
New-Item -ItemType Junction `
  -Path (Join-Path $HOME ".claude\skills\hsp-script") `
  -Target (Join-Path $repo "skills")
```

`%USERPROFILE%\.claude\skills\hsp-script\SKILL.md` として認識され、すべてのプロジェクトで有効になります。プロジェクト単位で使う場合は、personal skills ディレクトリの代わりにプロジェクトルートの `.claude\skills\hsp-script` へジャンクションを作成してください。

`SKILL.md` の変更はセッション中にライブで反映されます（再起動不要）。新規作成した場合のみ Claude Code の再起動が必要です。

### Antigravity（Windows）

Antigravity CLI（`agy`）がある場合は、プラグインとして1コマンドでインストールできます（`git clone` やジャンクション作成は不要です）。

```powershell
agy plugin install https://github.com/zakki/hsp-script-skill
```

手動でスキルディレクトリに配置する場合（リポジトリを clone 済みなら `git clone` の行は省略できます）：

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Join-Path $HOME ".gemini\config\skills")
New-Item -ItemType Junction `
  -Path (Join-Path $HOME ".gemini\config\skills\hsp-script") `
  -Target (Join-Path $repo "skills")
```

プロジェクト単位で使う場合は、プロジェクトルートの `.agents\skills\hsp-script` へジャンクションを作成してください。旧バージョンの Antigravity IDE でグローバルスキルを配置する場合は `%USERPROFILE%\.gemini\antigravity\skills\hsp-script` を使用します。

### Gemini CLI（Windows）

Gemini CLI のコマンドで直接インストールできます（`git clone` やジャンクション作成は不要です）。

```powershell
gemini skills install https://github.com/zakki/hsp-script-skill
```

プロジェクト単位でインストールする場合は `--scope workspace` を付けます。ローカルに clone したリポジトリの変更を即座に反映したい場合は、`gemini skills link $repo` を実行するか、`%USERPROFILE%\.gemini\skills\hsp-script`（プロジェクト単位は `.gemini\skills\hsp-script` または `.agents\skills\hsp-script`）へジャンクションを作成してください。

対話セッション中の一覧確認や再読み込みには `/skills list`・`/skills reload` が使えます。

### 共通パス（Codex / Antigravity / Gemini CLI 併用時）

Codex・Antigravity・Gemini CLI はいずれも `%USERPROFILE%\.agents\skills\hsp-script`（macOS / Linux では `~/.agents/skills/hsp-script`、プロジェクト単位は `.agents/skills/hsp-script`）を共通のスキル配置先として認識します。複数ツールを併用する場合は、このパスへ1つだけジャンクションまたはシンボリックリンクを作成して共有することもできます（Claude Code は `.claude/skills/` を使用します）。

### macOS / Linux

Antigravity CLI・Gemini CLI は直接インストールできます。

```bash
# Antigravity
agy plugin install https://github.com/zakki/hsp-script-skill

# Gemini CLI
gemini skills install https://github.com/zakki/hsp-script-skill
```

手動でシンボリックリンクを作成してローカルリポジトリを追従させる場合は、リポジトリ内の `skills/` ディレクトリを各ツールの skills ディレクトリへリンクします。

```bash
git clone https://github.com/zakki/hsp-script-skill ~/git/hsp-script-skill

# Codex
mkdir -p ~/.codex/skills
ln -s ~/git/hsp-script-skill/skills ~/.codex/skills/hsp-script

# Claude Code
mkdir -p ~/.claude/skills
ln -s ~/git/hsp-script-skill/skills ~/.claude/skills/hsp-script

# Antigravity（手動リンクする場合）
mkdir -p ~/.gemini/config/skills
ln -s ~/git/hsp-script-skill/skills ~/.gemini/config/skills/hsp-script

# Gemini CLI（ローカルをリンクする場合）
gemini skills link ~/git/hsp-script-skill
# または手動リンク:
# mkdir -p ~/.gemini/skills
# ln -s ~/git/hsp-script-skill/skills ~/.gemini/skills/hsp-script
```

## 使い方

プロンプト内で HSP、HSP3、OpenHSP、`.hsp`、`.as` などに触れると、このskillが自動で選択・読み込みされます。明示的に呼び出すこともできます。

- Codex: `Use $hsp-script to write a small HSP3 windowed sample.`
- Claude Code / Antigravity: `/hsp-script`
- Gemini CLI: プロンプト内で HSP / `.hsp` に言及して自動適用（`/skills list` で認識状況を確認可能）

プロンプト例:

```text
HSP3で簡単な時計スクリプトを書いて
```

```text
この .hsp ファイルの構文ミスをレビューして
```

```text
OpenHSPのsample/hsp3dish向けにタッチ入力のサンプルを作って
```

## ファイル構成

- `AGENTS.md`: このskill自体を開発・更新するエージェント向けの方針。
- `plugin.json`: Antigravity の `agy plugin install` 向けプラグインマニフェスト。
- `skills/SKILL.md`: skill定義と発火条件。
- `skills/references/hsp-notes.md`: HSPの構文メモ、コード例、ランタイム別の注意点、OpenHSPリポジトリの配置メモ。
- `skills/agents/openai.yaml`: Codex 向けのUIメタデータ。
- `README.en.md`: 英語版README。

## 注意

手動でジャンクションまたはシンボリックリンクを作成する場合、いずれのツールもリポジトリ本体ではなく `skills/` ディレクトリがスキルとして読み込まれる構成です。リンクの向き先は、リポジトリ本体ではなく `hsp-script-skill/skills/` にしてください（`agy plugin install`、`gemini skills install`、`gemini skills link` を使う場合はリポジトリ URL またはルートディレクトリを指定できます）。
