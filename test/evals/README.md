# Evaluation harness regression samples

Run with the Python standard library:

```sh
python3 -m unittest discover -s test/evals -p 'test_*.py' -v
```

`module_sum.hsp` demonstrates a working solution whose parameter names omit
`p_`. Tests compile and run it with the discovered `hspcmp` / `hsp3cl` toolchain
to verify that naming style does not change the pass/fail result.
`module_sum_include.hsp` is the same program with `#include "hsp3cl.as"` and
no `#runtime` line; tests confirm the compiled `.ax` still records the
`hsp3cl` runtime. The `requires_runtime:hsp3cl` rule is advisory: omitting
both lines is reported in style results but does not fail the trial. These samples
are not copied to an evaluated agent's workspace.

The Python tests also cover failed agent runs, missing trials, output mismatches,
compile-only GUI reporting, negative-trigger tasks, and trace-read false positives.
Read-evidence tests cover compound commands, search excerpts, nonzero aggregate
exit status, full/partial/unknown extent, and reads before/after the first edit.
Snapshot tests ensure that re-scoring uses saved documents or a pinned commit
instead of a later working-tree or branch version.
Codex isolation tests check sandbox helper setup, noninteractive approval policy,
and stopping the runner on infrastructure failure without using the model API.
Claude Code tests check Skill-tool body evidence, Read/Grep/Bash result pairing,
token/turn accounting, API failures as infrastructure errors, oneshot tool
limits, the agentic sandbox setting, and credential-only config isolation.
OpenHSP-dependent tests are skipped when the compiler/runtime is unavailable.
Compilation and execution use temporary directories and leave no `.ax`, `obj`,
or `hsptmp` files here.
