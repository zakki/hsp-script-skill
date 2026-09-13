# HSP Notes

## Target Environment

Use the official Windows HSP 3.7 package as the main assumption for user-facing scripts. In that layout:

- The full-set installer normally uses `C:\hsp37` for HSP 3.7. An existing HSP 3.6 installation is commonly under `C:\hsp36`. Treat these as discovery candidates, not guaranteed paths; honor a user-provided package root first.
- When both versions are installed, prefer the HSP 3.7 package unless the user explicitly targets 3.6 compatibility.
- Keep the compiler, runtime, `common/`, help, and samples tied to one package root. For example, do not compile with the 3.7 `hspcmp.exe` while passing the 3.6 `common/` directory.
- `hsed3.exe` / `hsed3_en.exe`: HSP Script Editor.
- `hspcmp.exe`: compiler.
- `hsp3.exe`, `hsp3_64.exe`, `hsp3utf.exe`: standard desktop runtimes.
- `hsp3cl.exe`: console runtime.
- `hsp3dish.exe`: HSP3Dish runtime.
- `hsp3gp.exe`, `hsp3gpdx.exe`, `hsp3hg.exe`, `hsp3dh.exe`: game/graphics-related runtimes or helpers.
- `runtime/*.hrt`: runtime definition files such as `hsp3cl.hrt`, `hsp3dish.hrt`, `hsp3gp.hrt`, and `hsp3_64.hrt`.
- `common/`: standard include files and module headers, including Windows plugin headers such as `user32.as`, `kernel32.as`, `winmm.as`, `hspinet.as`, `hspext.as`, `hspcv.as`, and `hgimg4.as`.
- `sample/`: user-facing samples grouped by feature, for example `basic`, `game`, `hspcl`, `hsp3dish`, `hgimg4`, `hgimg3`, `sprite`, `module`, `comobj`, `hspsock`, `hspinet`, `hspcv`, `hsp3utf`, `hspvoicevox`, `Artlet2D`, `SQLele`, `dotfw`, `d3module`, `gpmodule`, and `new37`.
- `doclib/`: packaged documentation such as `hsp3.htm`, `hspprog.htm`, `hsp3win.html`, `hsp3dish*.htm`, `hsp3linux_pi.html`, plugin docs, and update/history notes.
- `hsphelp/`: help source/index files used by the editor/help system.
- DLLs in the package root provide Windows plugin functionality; include matching `.as` files from `common/` when using them.

Mention Linux+OpenHSP as a source-tree/development variant, not the default end-user layout. In the OpenHSP repository, equivalent materials are split across `sample/`, `common/`, `hsphelp/`, `hsphelp_en/`, `doclib/`, `doclib_en/`, `src/`, `test/`, and `build/`.

## Runtime Selection

- Standard HSP3: windowed desktop scripts using commands such as `screen`, `mes`, `button`, `color`, `pos`, `line`, and `stick`.
- HSPCL: console or command-line scripts; avoid GUI-only assumptions.
- HSP3Dish: portable/mobile/web-oriented scripts; start from examples under package-root `sample/hsp3dish` and include `hsp3dish.as` when needed.
- HGIMG4: 3D/game scripts; start from examples under package-root `sample/hgimg4` and include `hgimg4.as`.
- Module files: `.as` files commonly define reusable commands/functions with `#module`, `#deffunc`, `#defcfunc`, `#global`, and related preprocessor features.

## Syntax Reminders

- Comments may use `;`, `//`, or `/* ... */`. Prefer `;` in new code unless nearby code uses another style.
- Labels start with `*`, for example `*main`.
- Assignment is commonly `name = value`. Commands are usually command-first, for example `mes "text"`.
- `repeat n` starts a loop and `loop` ends it. `cnt` is the current repeat counter for the innermost loop.
- `wait p1` suspends execution for `p1 × 10 ms` and yields CPU time to other tasks; suited for passive UIs and accessories. `await p1` suspends for `p1 ms` measured from the previous `await` call, preventing frame-time drift at the cost of higher CPU use; suited for games and real-time animation. Include `wait` or `await` in any long-running loop to keep the window responsive.
- `if condition : command` is common for short branches. `if condition { ... } else { ... }` is valid in HSP3/HSPCL, but braces do not make arbitrary C-like syntax valid.
- Operators that often differ from JavaScript/C/Python:
  - Assignment is `a = value`. Increment/decrement are `a+` and `a-`, equivalent to `a++` and `a--` in JavaScript/C.
  - Remainder is `a \ b`, equivalent to `a % b` in JavaScript/C/Python.
  - Equality can be written as `a = b` or `a == b`; not-equal can be written as `a ! b` or `a != b`.
  - Logical/bitwise AND is `&`, and OR is `|`. These are integer operations, so `16 & 1` is `0`; do not treat them as boolean-only operators.
  - There is no separate C-like `&&` / `||` operator in normal HSP conditions.
- A character literal such as `'A'` is interpreted as an integer character code (e.g., `'A'` = 65). Only the first byte is used for multi-byte or long strings. Use `'\''` for a single quote and `'\\'` for a backslash.
- `goto *label` jumps; `gosub *label` calls a subroutine that returns with `return`.
- Use `stop` to stop a GUI script without closing immediately; use `end` when the program should terminate.
- Preprocessor lines begin with `#`, such as `#include`, `#const`, `#define`, `#module`, `#deffunc`, and `#defcfunc`.
- `print` is an alias of `mes`; packaged help recommends `mes`. In HSPCL, `mes` prints to the console.

## Type System and Mixed Expressions

Variables hold one type at a time: integer (32-bit signed), real/double (64-bit), or string. The type is determined by the last assignment.

**Mixed arithmetic — first operand wins:**

When an expression mixes types, the **first operand's type** determines how all subsequent operands are interpreted:

```hsp
mes 8 + 4.5      ; → 12    (4.5 truncated to 4; first term is integer)
mes 4.5 + 8      ; → 12.5  (8 promoted to 8.0; first term is real)
```

To force real arithmetic, write an explicit decimal point on the first operand: `8.0 + 4.5`. Scientific notation is also supported: `1.0e+10`.

**String and number mixing with `+`:**

The same first-operand rule applies when strings and numbers are combined with `+`:

```hsp
a = "score=" : mes a + 100       ; → "score=100"  (number converted to string)
a = 100      : mes a + "5"       ; → 105          ("5" parsed as integer and added)

a = "TEST " : b = 12345 : c = " MSG"
mes a + b + c  ; → "TEST 12345 MSG"  (b and c both treated as strings because a is first)
```

**Explicit type conversion:**

`int()`, `double()`, and `str()` force a type, preserving the value where possible:

```hsp
a = int("123")     ; → 123   (string to integer)
b = double("3.14") ; → 3.14  (string to real)
c = str(123)       ; → "123" (integer to string)
```

Uninitialized variables default to 0 (integer type).

Passing a string-type variable where an integer is expected (or vice versa) causes a "Type mismatch" runtime error. Use explicit conversion to avoid this.

## String Operations

**Literals and escape sequences:**

`\n` inside a double-quoted string produces CR+LF (codes 13, 10 — Windows line ending). Use `{"` … `"}` for a multi-line literal that preserves newlines as-is:

```hsp
a = {"
line one
line two
"}
```

**String functions:**

| Function / command | Purpose |
|--------------------|---------|
| `strlen(s)` | byte length of string (not character count) |
| `strmid(s, pos, len)` | extract substring; pos is 0-based byte index; pos=-1 means from right |
| `instr(s, pos, "key")` | search for "key" starting at byte pos; returns byte offset from pos, or -1 |
| `strf(fmt, ...)` | sprintf-style formatted string (`"%d"`, `"%s"`, `"%.2f"`, …) |
| `strrep s, "from", "to"` | replace all occurrences of "from" with "to" in s |
| `strtrim s, mode, "chars"` | strip specified characters from s |
| `split s, "delim", v0, v1, …` | split s by delimiter into variables |
| `getstr dest, src, pos` | read null-terminated string from buffer at byte pos |
| `getpath s, mode` | extract drive / directory / filename / extension part |
| `cnvwtos s` | convert Unicode (UTF-16LE) buffer to Shift-JIS string |
| `cnvstow s` | convert Shift-JIS string to Unicode buffer |

`strmid` and `instr` count **bytes**, not characters. For Shift-JIS Japanese text one full-width character occupies 2 bytes, so splitting at a byte boundary can corrupt a character.

**Pre-allocated string buffers:**

`sdim var, size` initialises a string variable to an empty string and reserves `size` bytes. The last byte is always the null terminator, so `sdim a, 256` holds at most 255 characters. Use `sdim` before `bload` or any fixed-size buffer operation:

```hsp
sdim a, 32000
bload "data.txt", a
```

**Byte-level access with `peek`/`poke`:**

String variables are null-terminated byte buffers. `peek(var, index)` reads one byte (0-indexed); `poke var, index, value` writes one byte. Always keep the null terminator intact:

```hsp
a = "ABCDE"
b = peek(a, 2)      ; b = 67 ('C')
poke a, 3, 0        ; truncate to "ABC"
```

The first argument of `peek(var, index)` must be an actual variable reference. Passing an expression, function result, or a value parameter directly (e.g. `str p_text` in `#defcfunc`) causes `error 23: Variable required`. Copy the value into a local variable first:

```hsp
#defcfunc char_at str p_text, int p_idx, local tmp_s
    tmp_s = p_text
    return peek(tmp_s, p_idx)
```

**Memory notepad commands** — for multi-line text stored in one variable:

```hsp
notesel a           ; target variable for notepad commands
notemax             ; system var: number of lines
notesize            ; system var: total byte size
noteget b, n        ; read line n (0-based) into b (b becomes string type)
noteadd "text", n   ; insert/overwrite line n
notedel n           ; delete line n
notefind "key", n   ; search from line n; returns line index or -1
noteload "file.txt" ; load text file into target variable
notesave "file.txt" ; save target variable to text file
```

**Japanese (Shift-JIS) caveats:**

On the Windows HSP runtime, strings are Shift-JIS encoded. A full-width character uses 2 bytes; the lead byte is in the range 129–159 or 224–252. All built-in string functions (`strmid`, `instr`, `strlen`, `peek`, `poke`) work on bytes. Avoid splitting at odd byte positions when Japanese text may be present. Use `hsp3utf.exe` when UTF-8 is needed (Android, iOS, Linux, and HTML5 targets use UTF-8 by default).

## User-Defined Commands and Functions

`#deffunc` defines a command-like routine and returns with `return`. `#defcfunc` defines a function used in expressions and must return a value.

```hsp
#module

#deffunc set_var var target, int value
target = value
return

#deffunc set_array_first array target, int value
target(0) = value
return

#defcfunc sum_array_first2 array target
return target(0) + target(1)

#defcfunc scratch_once int value, local scratch
scratch = scratch + value
return scratch

#global
```

Parameter-type reminders:

- `int`, `double`, and `str` receive values.
- `var` receives the exact variable reference supplied by the caller. If called as `set_var values(1), 42`, assignment to `target` changes `values(1)`.
- `array` receives the base array. If called as `set_array_first values(1), 99`, `target(0)` refers to `values(0)`, not `values(1)`.
- `local` in a parameter list is not a caller argument. It declares a temporary variable initialized for each call and discarded on return. Put it at the end of the parameter list.
- `#deffunc local name` and `#defcfunc local name` are different: this `local` makes the command/function name module-scoped. Call it as `name@module(...)`.
- For module internals, variables often appear with module qualification such as `value@module`; follow nearby module style instead of guessing scope rules.

**Parameter naming and collision (`error 26`):**

Variables used inside a module become module-scoped variables. If a subsequent `#deffunc` or `#defcfunc` in the same module reuses that variable name as a parameter, the compiler raises `error 26: parameter name already in use`. To prevent this, adopt a consistent prefix such as `p_` for all parameters (e.g., `p_target`, `p_value`).

**Invocation style — `#deffunc` vs `#defcfunc`:**

`#defcfunc` creates functions that can **only** be evaluated within expressions (e.g., `res = calc(...)` or `if check(...) { ... }`). Calling a `#defcfunc` as a standalone command statement results in a `Syntax error`. For operations that perform actions or side effects, use `#deffunc` and pass exit codes or results via `return <val>`, which the caller accesses through the system variable `stat`:

```hsp
#deffunc try_action int p_id
    if p_id < 0 : return -1
    ; perform action...
    return 1

; Caller side:
try_action 42
if stat <= 0 {
    mes "Action failed"
}
```

## Common Patterns

Minimal GUI script:

```hsp
screen 0, 640, 480
title "HSP sample"
font "Arial", 24
pos 40, 40
mes "Hello, HSP!"
stop
```

Simple animation loop:

```hsp
screen 0, 640, 480
x = 0

*main
redraw 0
color 255, 255, 255
boxf
color 0, 0, 0
pos x, 200
mes "moving"
redraw 1

x = (x + 4) \ 640
await 16
goto *main
```

Subroutine pattern:

```hsp
gosub *init
mes message
stop

*init
message = "ready"
return
```

Module outline:

```hsp
#module

#deffunc sample_reset
value = 0
return

#defcfunc sample_value
return value

#global
```

Module-scoped function name:

```hsp
#module private_scope

#defcfunc local hidden_value
return 321

#global

mes hidden_value@private_scope()
```

Keyboard input pattern for simple games:

```hsp
stick k, 15
; stick bits: 1=left, 2=up, 4=right, 8=down, 16=space, 32=enter, 128=esc

left = 0
right = 0
if k & 1 : left = 1
if k & 4 : right = 1
getkey wasd, 'A'
if wasd : left = 1
getkey wasd, 'D'
if wasd : right = 1
```

Use `stick` for bundled cursor/button state and `getkey` for explicit character keys such as `A`, `D`, `W`, and `S`. The second `stick` parameter is a bitmask for keys that should keep reporting while held down.

## Windows Package Hints

- Prefer Windows package paths in user-facing explanations: `sample/basic`, `sample/hsp3dish`, `sample/hgimg4`, `common/hsp3dish.as`, `common/hgimg4.as`, and `doclib/hsp3.htm`.
- For editor-oriented users, assume they run scripts from HSP Script Editor rather than from a Unix shell.
- For plugin examples, check both the DLL in the package root and the matching header under `common/`.
- For 64-bit or UTF-8 topics, distinguish `hsp3_64.exe`/`common/hsp3_64.as` and `hsp3utf.exe`/`common/hsp3utf.as`.
- For console examples, use `hsp3cl.exe` and `common/hsp3cl.as` where relevant.
- For HSP3Dish, web, Android, or iOS topics, the Windows package also contains `hsp3js/`, `android/`, `iOS/`, and `dish_p_helper.exe`.

## HSP Help Lookup

Use packaged `hsphelp/*.hs` files as the local command reference when exact syntax, parameters, or key-code tables matter. Do not assume the path is stable. Prefer, in order:

- A user-provided HSP package or OpenHSP path.
- The standard Windows installer locations `C:\hsp37` and then `C:\hsp36`, when present.
- Nearby project/package directories containing `hsphelp/`.
- Common local source/package layouts such as `OpenHSP/hsphelp`, `OpenHSP/tmp/hsp37/hsphelp`, or package-root `hsphelp`.

Use tools that fit the user's environment. On Windows, do not assume Unix tools such as `find`, `file`, `iconv`, or `rg` are installed.

PowerShell search pattern:

```powershell
$roots = @($env:HSP_ROOT, "C:\hsp37", "C:\hsp36") |
  Where-Object { $_ -and (Test-Path -LiteralPath $_) }
$root = $roots | Select-Object -First 1

Get-ChildItem -Path $root -Recurse -Filter *.hs |
  Where-Object { $_.FullName -match '\\hsphelp\\' }
```

If no candidate exists, ask for the package root instead of searching the whole drive. Once a root is selected, derive tools and content from that same root, such as `$root\hspcmp.exe`, `$root\common`, `$root\hsphelp`, and `$root\sample`.

Unix-like shell pattern, when those tools are available:

```sh
find "$root" -path '*/hsphelp/*.hs' -print
rg -n '^%index|^stick$|^getkey$' "$hsphelp_dir"
```

Portable decode pattern, when Python is available:

```python
from pathlib import Path

data = Path(path_to_hs).read_bytes()
for enc in ("utf-8", "cp932", "shift_jis"):
    try:
        text = data.decode(enc)
        break
    except UnicodeDecodeError:
        pass
else:
    raise UnicodeDecodeError("hsphelp", data, 0, 1, "unknown encoding")
```

Encoding varies by source. OpenHSP repository files are often UTF-8, while Windows package-derived `hsphelp` files may be Shift_JIS/CP932. Try UTF-8 and CP932/Shift_JIS before trusting text output. Command names and `%index` markers are ASCII, so byte-oriented search can often locate entries before decoding; decode before quoting or relying on Japanese descriptions.

## Linux+OpenHSP Source Tree Notes

- General samples live under `sample/`.
- Shared headers/modules live under `common/`.
- Help source files live under `hsphelp/` and `hsphelp_en/`.
- HSP3Dish and Emscripten assets also appear under `src/hspcmp/emscripten/assets/`.

## Validation

- Prefer validation that matches the user's environment. For Windows package users, compile/run with HSP Script Editor or package tools such as `hspcmp.exe`, `hsp3.exe`, `hsp3cl.exe`, or `hsp3dish.exe` when available.
- In Linux+OpenHSP source work, inspect nearby `test/` scripts or build/test commands before inventing a new validation path.
- When compiling with a local OpenHSP tree, `hspcmp` may need `--compath=<OpenHSP-root>/common/` even for standard HSP3 scripts so that headers such as `hspdef.as` resolve. In user-facing docs, avoid machine-specific absolute paths; show examples with a placeholder or environment variable such as `$OPENHSP_ROOT/hspcmp --compath=$OPENHSP_ROOT/common/ ...`.
- Treat `hspcmp` warnings, especially uninitialized-variable warnings, as useful quality signals for examples. HSP permits implicit variables, but runnable samples should explicitly initialize input state, color/output variables, arrays, and values that are assigned by subroutines when practical.
- For syntax-only changes, compare against nearby examples using the same runtime and include files.
- For interactive programs, compile success is not enough: manually or programmatically check the main input paths, boundary actions, game-over/restart paths, and any array-index-heavy code.
- Clean up compiler/runtime artifacts such as `.ax`, `obj`, or `hsptmp` unless the user asked to keep generated files.
- When no HSP runtime or build command is available, state that the script was reviewed statically only.

## Common Mistakes To Avoid

- Do not carry JavaScript/C/Python operator habits into HSP unchanged. Examples: use `a+`/`a-` for increment/decrement, `a \ b` for remainder, HSP command/module syntax instead of `function`, and separate `stick` bit tests from other boolean-looking conditions.
- Do not assume `cnt` keeps its value outside the loop where it is used.
- Do not use GUI-only commands in HSPCL examples unless the user explicitly targets a GUI-capable runtime; `mes`/`print` are aliases and can be used for console output under HSPCL.
- Do not use HSP3Dish/HGIMG4 commands without the expected include and initialization pattern.
- Do not change sample asset paths casually; many examples rely on package-relative or repository-relative layout.
- Do not read arrays after only setting an error flag for out-of-range coordinates. For board/collision code, guard the actual array reference with a full bounds check such as `x >= 0 & x < width & y >= 0 & y < height`.
- Do not combine a `stick` bit test with another condition using `&` in the same `if`. `key & 16` returns **16** (not 1) when the bit is set, so `(key & 16) & (shotcool = 0)` evaluates to `16 & 1 = 0` and is always false. Use nested `if` instead:

  ```hsp
  ; Wrong — bitwise AND of 16 and 1 is 0
  if (key & 16) & (shotcool = 0) { ... }

  ; Correct — nest the conditions
  if key & 16 {
      if shotcool = 0 {
          ...
      }
  }
  ```

  The same trap applies to any `stick` bit that is not a power of 2 that matches the boolean result (1). Always test each bit flag separately with its own `if key & <bit>` guard.
- **Do not assume case-sensitivity separates constants from variables:**
  HSP is completely case-insensitive for all identifiers. In C/C++, `MAX_LEN` (macro) and `max_len` (variable) coexist cleanly. In HSP, `#const MAX_LEN 10` or `#define MAX_LEN 10` will replace any occurrence of `max_len` during preprocessing. If a script later does `max_len = 5`, it expands to `10 = 5` and fails with `Syntax error`. Use domain prefixes for constants (e.g. `KIND_*`, `MAT_*`) and distinct variable names. Likewise, avoid using built-in command names (e.g. `line`, `pos`, `color`) as variable names.
- **Never `return` directly from within a `repeat ... loop`:**
  Calling `return` from inside a `repeat` block bypasses the normal loop completion and leaves HSP's internal loop stack un-popped. This corrupts subsequent routine calls and argument resolution, frequently manifesting as `error 30: Invalid parameter name` on later function invocations. Always exit the loop with `break` or a status flag first:

  ```hsp
  ; Wrong — corrupts internal repeat stack:
  #defcfunc find_item array p_arr, int p_len, int p_target
      repeat p_len
          if p_arr(cnt) == p_target : return cnt
      loop
      return -1

  ; Correct — exit loop before returning:
  #defcfunc find_item array p_arr, int p_len, int p_target, local res
      res = -1
      repeat p_len
          if p_arr(cnt) == p_target {
              res = cnt
              break
          }
      loop
      return res
  ```

- **Use `_break` and `_continue` in macro loops (`while`, `do`, `for`):**
  The standard `break` and `continue` commands operate only on native `repeat ... loop` constructs. Control flow structures provided by standard preprocessor macros in `hspdef.as` (`while ... wend`, `do ... until`, `for ... next`) provide `_break` and `_continue` (with a leading underscore). Calling `continue` inside a `while` loop that is nested within a `repeat` loop will jump to the next iteration of the outer `repeat` loop instead.
