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

## 導入前に（有効性について）

> [!NOTE]
> ありがたいことに（このリポジトリ的には少し残念なことに）、2026年12月時点のフロンティアモデル（Claude Code / Codex / Antigravity のデフォルトモデル等）は素の状態でも HSP3 をかなり書けます。**まずは skill なしで試し、うまくいかない場合にだけ導入することをおすすめします。**

小規模な HSPCL・コンパイル検証・レビュー課題（12問×3試行）での計測では、ローカルで `hspcmp` / `hsp3cl` を実行しながら自己修正できる環境において、バニラ状態でも自動テスト通過率 100% に達しました（大規模な GUI / HSP3Dish / HGIMG4 アプリ開発全体までは未検証です）。一方、skill を有効にすると仕様確認のぶんトークン消費・所要時間が増える傾向があります。

以下のような場面では導入を検討する価値があります：

- ローカルでコンパイル／実行できず、一発で正しく書かせたい・レビューさせたい場合（初回での組み込み命令名衝突や思考コストの削減）
- 軽量モデルや HSP の知識が弱いモデルを使う場合
- コーディング規約（`#deffunc` 引数命名など）や Windows HSP 3.7 パッケージ／OpenHSP 構成の前提を安定して揃えたい場合

## インストール

### クイックインストール

| ツール | コマンド |
|---|---|
| Claude Code | `/plugin install hsp-script --marketplace zakki/hsp-script-skill` |
| Antigravity | `agy plugin install https://github.com/zakki/hsp-script-skill` |
| Gemini CLI | `gemini skills install https://github.com/zakki/hsp-script-skill` |
| Codex CLI | `codex plugin marketplace add zakki/hsp-script-skill`<br>`codex plugin add hsp-script@hsp-script-skill` |

- Codex CLI: `codex plugin` に対応したバージョンで、上記の2コマンドをターミナルから順に実行します。1つ目が marketplace の登録、2つ目がプラグインのインストールです。インストール後は新しいセッションを開始してください。セッション内の `/plugins` でも登録済み marketplace のプラグインを管理できます。IDE 拡張などプラグイン未対応の環境では、下記の手動インストールまたは `skill-installer` を利用してください。
- Claude Code: セッション内で上記を実行します。ターミナルからは `claude plugin install hsp-script --marketplace zakki/hsp-script-skill` でも同じです。更新は `/plugin marketplace update` で取得します（反映には再起動が必要）。
- Gemini CLI: プロジェクト単位でインストールする場合は `--scope workspace` を付けます。対話セッション中は `/skills list`・`/skills reload` で認識状況の確認・再読み込みができます。

### 手動インストール（ローカル clone を直接使う場合）

リポジトリを clone し、各ツールの skills ディレクトリに `hsp-script` という名前で、リポジトリ内の `skills/` ディレクトリへのリンクを作成します。リンク先はリポジトリのルートではなく `skills/` にしてください。clone 内の変更がそのまま反映されるため、skill 自体を開発する場合にも使えます。

| ツール | 個人用（全プロジェクト） | プロジェクト単位 |
|---|---|---|
| Codex | `~/.codex/skills/hsp-script` | `.agents/skills/hsp-script` |
| Claude Code | `~/.claude/skills/hsp-script` | `.claude/skills/hsp-script` |
| Antigravity | `~/.gemini/config/skills/hsp-script` | `.agents/skills/hsp-script` |
| Gemini CLI | `~/.gemini/skills/hsp-script` | `.gemini/skills/hsp-script` |

`~` は Windows では `%USERPROFILE%` です。Codex・Antigravity・Gemini CLI は共通パス `~/.agents/skills/hsp-script` も認識するため、併用時はここに1つだけリンクを作成して共有できます。旧バージョンの Antigravity IDE は `~/.gemini/antigravity/skills/hsp-script` を使用します。

Windows（PowerShell）の例（Codex）。ジャンクションの作成には通常、管理者権限や開発者モードは不要です。他のツールでは `$dest` を上表のパスに置き換えてください。

```powershell
$repo = Join-Path $HOME "git\hsp-script-skill"
$dest = Join-Path $HOME ".codex\skills\hsp-script"
git clone https://github.com/zakki/hsp-script-skill $repo
New-Item -ItemType Directory -Force (Split-Path $dest)
New-Item -ItemType Junction -Path $dest -Target (Join-Path $repo "skills")
```

macOS / Linux の例（Codex）:

```bash
git clone https://github.com/zakki/hsp-script-skill ~/git/hsp-script-skill
mkdir -p ~/.codex/skills
ln -s ~/git/hsp-script-skill/skills ~/.codex/skills/hsp-script
```

すでにリンク先のパスが存在する場合は、必要な内容を退避してから作成してください。環境によっては、ツールの再起動または skill の再読み込みが必要です。

補足:

- Codex で skill 単体を導入する場合は、セッション内で `$skill-installer https://github.com/zakki/hsp-script-skill/tree/main/skills --name hsp-script` と入力する方法もあります。認識されない場合は Codex を再起動してください。
- Gemini CLI は `gemini skills link <clone したディレクトリ>` でもローカル clone をリンクできます（リポジトリのルートを指定）。
- Claude Code では、`SKILL.md` の変更はセッション中にライブで反映されます。リンクを新規作成した場合のみ再起動が必要です。プラグインとして読み込んで試す場合は `claude --plugin-dir <clone したディレクトリ>` も使えます。

## 使い方

プロンプト内で HSP、HSP3、OpenHSP、`.hsp`、`.as` などに触れると、このskillが自動で選択・読み込みされます。明示的に呼び出すこともできます。

- Codex: プラグインとしてインストールした場合は `Use $hsp-script:hsp-script to write a small HSP3 windowed sample.`、skill 単体で導入した場合は `Use $hsp-script to write a small HSP3 windowed sample.`
- Claude Code: `/hsp-script:hsp-script`（プラグインとしてインストールした場合）、`/hsp-script`（手動でリンクした場合）
- Antigravity: `/hsp-script`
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
- `.claude-plugin/plugin.json`, `.claude-plugin/marketplace.json`: Claude Code・Codex 共用のプラグイン／マーケットプレイス用マニフェスト。
- `skills/SKILL.md`: skill定義と発火条件。
- `skills/references/hsp-notes.md`: HSPの構文メモ、コード例、ランタイム別の注意点、OpenHSPリポジトリの配置メモ。
- `skills/agents/openai.yaml`: Codex 向けのUIメタデータ。
- `test/plugin-install/`: Codex の marketplace 登録・インストール・skill 認識を一時環境で確認するテスト。
- `README.en.md`: 英語版README。
