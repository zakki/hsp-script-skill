# Windows package layout probe

`minimal.hsp` checks that `hspcmp.exe` and `common/hspdef.as` can be resolved from the same Windows HSP package root.

Run from this directory in PowerShell:

```powershell
$env:HSP_ROOT = "C:\hsp37"
& "$env:HSP_ROOT\hspcmp.exe" -i `
  "-o$env:TEMP\hsp-package-layout.ax" `
  "--compath=$env:HSP_ROOT\common\" `
  ".\minimal.hsp"
```

Set `HSP_ROOT` to the package being checked, such as `C:\hsp37` or `C:\hsp36`. Remove the generated `.ax` file after validation.
