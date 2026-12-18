# Skill Evaluation Harness (`evals/`)

`hsp-script` スキルの有効性（`baseline` vs `current` vs `candidate`）を、隔離環境で A/B 実行・決定論的採点・比較レポート出力するためのハーネスです。Python 標準ライブラリのみで動作します。

## 前提環境

- **エージェントCLI**: Antigravity CLI (`agy`) をデフォルトで使用します（`--adapter codex` / `--adapter claude` も選択可能）。
- **OpenHSP ツールチェーン**: `/usr/local/bin/hspcmp` と `/usr/local/bin/hsp3cl`（および `/usr/local/lib/openhsp/common/`）を最優先で自動検出します。未インストール環境では `PATH` や `$OPENHSP_ROOT` へフォールバックし、`--hspcmp` / `--hsp3cl` / `--compath` で明示上書きもできます。

## 基本ワークフロー

### 1. Dry-run で設定・ツールチェーン・隔離状態を確認

```bash
python3 evals/runner.py --dry-run
```

### 2. A/B 評価ランを実行（`agy` 優先）

作業ツリーで `skills/` を編集した状態で、`baseline`（スキルなし）・`current`（`HEAD` の `skills/`）・`candidate`（作業ツリーの `skills/`）を比較します。

```bash
# 開発用タスク（dev）で 3 回ずつ実行
python3 evals/runner.py \
  --adapter agy \
  --variants baseline,current,candidate \
  --split dev \
  --trials 3
```

最終採否判定の前に、未知問題（`holdout`）でも回帰がないか確認します。

```bash
python3 evals/runner.py \
  --adapter agy \
  --variants current,candidate \
  --split all \
  --trials 3
```

Claude Code で同じ比較を行う場合は `--adapter claude` を指定します（`--model` / `--effort` は `claude` CLI にそのまま渡します）。

```bash
python3 evals/runner.py \
  --adapter claude \
  --model sonnet \
  --variants baseline,current,candidate \
  --split dev \
  --trials 3
```

主なオプション:
- `--model <name>` / `--effort <level>`: モデル・推論レベルを固定して公平に比較
- `--mode oneshot|agentic`: `oneshot`（コンパイル試行なしの一発生成）または `agentic`（ツール実行あり）を上書き
- `--workers <N>`: 並列実行数
- `--no-isolate-home`: 一時 `HOME` 隔離を無効化（環境によって一時 `HOME` で認証できない場合のみ使用。グローバルに `hsp-script` がある場合は汚染検知ログを確認してください）

`oneshot` でも入力ファイル、スキル本文・参照資料、言語ドキュメントの読み取りは許可します。Codex の `cat` / `sed` / `rg` などの読み取り用シェルコマンドも使用できます。生成コードのコンパイル・実行・テストは禁止し、生成後に採点側で検証します。`agentic` ではエージェント自身による検証も許可します。

採否判定では同じモデル・推論レベル・モードを指定し、3〜5回以上の反復と `holdout` を含めて比較してください。1回の実行や開発課題だけの差は診断結果として扱います。Codex でも `--effort` を CLI の推論設定へ渡します。

Codex は `workspace-write` のサンドボックスと `approval_policy="never"` を明示し、対話承認を要求しません。隔離 `HOME` / `CODEX_HOME` は `evals/runs/` 内に試行ごとに作成し、終了時に削除します。Codex はシステム一時ディレクトリ配下の `CODEX_HOME` にサンドボックス補助実行ファイルを作れないため、`/tmp` 配下には置きません。`XDG_RUNTIME_DIR` も所有者だけがアクセスできる隔離ディレクトリにします。モデル呼び出し前に `codex --version` で補助実行ファイルの初期化を確認します。

Claude Code (`--adapter claude`) は `claude -p --output-format stream-json --verbose` で実行し、スキルをワークスペースの `.claude/skills/hsp-script/` に配置します。隔離時は一時 `HOME` と `CLAUDE_CONFIG_DIR` を使い、認証用の `.credentials.json` だけをコピーします（`ANTHROPIC_API_KEY` / `CLAUDE_CODE_OAUTH_TOKEN` が設定されていればコピーしません）。ユーザーのスキル・プラグイン・設定・`CLAUDE.md`・MCP サーバーは読み込みません。OAuth トークンが試行中に更新された場合は、元の資格情報が失効しないよう新しい方を書き戻します。`oneshot` では `Skill` / `Read` / `Grep` / `Glob` / `Write` / `Edit` を許可し、Claude Code が自動承認する読み取り専用コマンド以外の Bash（コンパイラ・ランタイムを含む）は非対話モードで拒否されます。`agentic` では Claude Code のサンドボックス（`sandbox.enabled`、サンドボックス外実行は不可）で Bash を自動許可します。`--effort` は `claude --effort` に渡します。`init` イベントのスキル一覧に `hsp-script` があれば `l0.skill_listed` に記録し、`baseline` では汚染として扱います。

承認処理やサンドボックスの起動に失敗した場合、ランナーはログを保存して終了コード `2` で打ち切ります。並列実行時は未開始の試行をキャンセルします。環境を修正してから新しいランとして再実行してください。

### 3. 決定論的採点（L0〜L3）

`score.py` は API を叩かずローカルの `hspcmp` / `hsp3cl`・静的チェック・JSONLトレース解析のみで採点するため、採点ルール更新後に何度でも再実行できます。

```bash
python3 evals/score.py evals/runs/<run_id>
```

### 4. 比較レポート＆Hard Gate 判定

```bash
python3 evals/compare.py evals/runs/<run_id> --base current --target candidate
```

### 採点結果の読み方

- **自動チェック通過 (`overall_pass`)**: 正常なエージェント終了、成果物の存在、課題に設定されたコンパイル・出力・静的チェック・レビュー指摘を確認します。タイムアウト・異常終了・欠落した試行は合格になりません。課題文を変更して採点用 API を要求することはしません。
- **評価不能 (`evaluation_valid: false`)**: 書き込み承認・サンドボックス補助実行ファイル・Claude の認証や API エラー（`result` イベントの `api_error_status` など）などの環境エラー、未実行でメタデータのない試行は、`overall_pass: null` として合格率の分母から除外します。理由は `infrastructure_error` に保存し、比較レポートの Hard Gate は不通過にします。エージェントが正常に動作したうえで誤ったコードを生成した場合は通常の不合格です。
- **ランタイム指定 (`requires_runtime:hsp3cl`)**: 参考指標です（`l1.style` に記録）。採点は `hsp3cl` で直接実行するため、`#runtime "hsp3cl"` を省略しても合否は変わりません。`#include "hsp3cl.as"` があれば宣言済みとみなします（`hsp3cl.as` 自体が `#runtime "hsp3cl"` を宣言しており、.ax にも `hsp3cl` が記録されます）。どちらもない場合、.ax の既定ランタイムは OpenHSP で `hsp3_64` になり、Windows でコンソール実行するには `hsp3cl.exe` を明示する必要があります。
- **命名規則 (`l1.style`)**: `p_` 接頭辞などは参考指標です。コンパイル・動作が正しいコードを命名だけで不合格にしません。旧 manifest 内の `uses_param_prefix` / `requires_runtime:hsp3cl` も再採点時には参考指標として扱います。
- **評価範囲**: `assessment_scope` にコンソールの `compile-and-run`、GUI の `compile-only`、誤発火課題の `trigger-only` を記録します。出力一致だけでは計算方法などの全要件を検証できず、GUI の画面・キー操作・終了動作や陰性課題の Python 関数の正しさも自動では検証しません。必要なコードレビュー・実ランタイムでの操作確認を併用してください。比較表は機能合格率ではなく、設定した自動チェックの通過率を示します。
- **発火・参照 (`l0`)**: 読み取りコマンドの対象と、ツールが返したスキル本文を照合します。Claude Code の `Skill` ツールは成功後に SKILL.md 本文（frontmatter を除く）を合成ユーザーメッセージとして注入するため、その本文を `skill_tool` の根拠として照合します。`Read` / `Grep`（`output_mode: "content"` のみ）/ `Bash` は `tool_use` と `tool_result` を対応付けて照合します。`cat ...; ls`、`rg` / `grep`、パイプラインも対象です。全文一致（行番号などの表示上の差を除く）は `full`、他の文書と共有しない20文字以上の原文行が2行以上返れば `partial` とします。後続コマンドだけが失敗して全体の終了コードが1になっても、本文が返っていれば参照として扱います。本文中のリンク、説明文、書き込み、ファイル名だけの検索結果は根拠にしません。
- **参照の範囲とタイミング**: `notes_read_extent` は `full` / `partial` / `unknown` / `none`。`partial` は全文を確認できなかった参照で、必要箇所を検索する通常の利用も含みます。専用読み取りツールが行数などの要約だけを記録する場合は参照範囲を `unknown` とし、未読と区別します。最初の編集操作より前に参照したかも記録し、編集操作をトレースから確認できない場合は `null` とします。根拠の操作・範囲・トレース行番号は `read_evidence` に保存します。参照は内容の理解・適用を保証する指標ではありません。
- **照合用の本文**: 新しいランでは `skill_snapshots/<variant>/` にスキルを保存し、そのコピーをエージェントにも配置します。同じrun IDにスナップショットを上書きしません。再採点にはこの保存版を使います。旧ランは固定コミットを指す `base_ref` から復元できる本文を利用します。候補版の保存がない旧ランでは、この復元版との本文一致を根拠にするため、候補版独自の全文を保証できません。移動し得る `HEAD` やブランチ、現在の作業ツリーを旧ランの照合元にはしません。本文を復元できない場合は、単純な成功した読み取り・専用ツールの操作だけを確認し、範囲は `unknown` とします。未検出でも未読とは断定できません。
- **既存結果の扱い**: 命名規則の採点変更は旧ランにも再採点で反映できます。出力に scorer のバージョンを記録し、同じ採点版で比較してください。

### ハーネス自体の回帰テスト

```bash
python3 -m unittest discover -s test/evals -p 'test_*.py' -v
```

Python 標準ライブラリだけで実行できます。OpenHSP が利用可能なら、`test/evals/` の最小サンプルをコンパイル・実行して、命名規則による偏りの修正を検証します。ツールがない環境では OpenHSP を必要とするテストをスキップします。

## 構成

- `tasks/dev/`: 改善案の設計・反復に使うタスク群（HSPCL生成・型変換・モジュール・HSP3Dish・バグレビュー・誤発火チェック）
- `tasks/holdout/`: 過学習防止用の検証タスク群（採否判定時の回帰チェックに使用）
- `fixtures/`: レビュー・改修タスク用の入力ファイル
- `adapters/agy.py`: `agy -p --output-format stream-json` の隔離実行アダプタ（ワークスペースに `.git` 境界と `.agents/skills/hsp-script/` を配置し、デフォルトで一時 `HOME` 隔離を実施）
- `adapters/codex.py`: クロスツール確認用の `codex exec` アダプタ
- `adapters/claude.py`: `claude -p --output-format stream-json` の隔離実行アダプタ（`.claude/skills/hsp-script/` を配置し、一時 `HOME` / `CLAUDE_CONFIG_DIR` で隔離）
- `hsp_toolchain.py`: `/usr/local` 優先の `hspcmp` / `hsp3cl` ラッパー（一時ディレクトリで実行するため `hsptmp` や `.ax` を残さない）
- `trace_reads.py`: 成功した読み取り操作から対象パスを抽出するトレース解析
- `skill_snapshots.py`: 実行するスキルの保存と、再採点に使う照合本文の復元
- `execution_checks.py`: CLI の診断ログから、スキルの品質を測れない環境エラーを検出
- `static_checks.py`: `repeat` 内 `return`、C流論理演算子、必須 `#include`/`#runtime`、パラメータ命名規約などの静的チェッカー
- `score.py`: L0（発火・参照・汚染検知）/ L1（コンパイル・実行・静的ルール）/ L2（レビュー指摘）/ L3（時間・手数・トークン）を `scores.json` に集計
- `compare.py`: バリアント比較表・タスク別通過率・残存エラー内訳・Hard Gate 判定を Markdown 出力
