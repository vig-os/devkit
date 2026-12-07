---
type: issue
state: open
created: 2026-12-01T09:42:03Z
updated: 2026-12-01T09:42:03Z
author: swiss-chemist
author_url: https://github.com/swiss-chemist
url: https://github.com/vig-os/devkit/issues/2100
comments: 0
labels: none
assignees: none
milestone: none
projects: none
parent: none
children: none
synced: 2026-12-01T19:00:38.727Z
---

# [Issue 2100]: [[BUG] mkProjectShell on non-NixOS hosts: uv venv (Nix-store CPython) can't load manylinux wheels needing libstdc++](https://github.com/vig-os/devkit/issues/2100)

### Description

On a non-NixOS (FHS) host, a `mkProjectShell` dev shell can't import any manylinux wheel that links `libstdc++.so.6` (numpy, for example) into the project's uv venv. `mkProjectShell` pins `UV_PYTHON` to a Nix-store CPython, and `ldLibraryPathHook` adds `${stdenv.cc.cc.lib}/lib` to `LD_LIBRARY_PATH` only when `/etc/NIXOS` exists (#703). The comment there says that "on an FHS host the system libstdc++ already resolves the wheel". That isn't true for a Nix-store interpreter: its loader searches its RUNPATH and the Nix glibc's paths, never `/usr/lib/x86_64-linux-gnu`. So the venv that `uv sync` builds in the dev shell can't load the wheel.

### Steps to Reproduce

1. On Ubuntu (not NixOS), take a uv project with `numpy` in its dependencies.
2. Add `devShells.default = vigos.lib.mkProjectShell { inherit pkgs; python = pkgs.python312; };` (`pkgs` with `vigos.overlays.default`, `vigos.url = "github:vig-os/devkit?ref=1.19.2"`).
3. `nix develop -c bash -c 'uv sync && uv run python -c "import numpy"'`

### Expected Behavior

`import numpy` works in the dev shell, as it does on NixOS (where the hook adds the Nix libstdc++) and in the image.

### Actual Behavior

```
ImportError: libstdc++.so.6: cannot open shared object file: No such file or directory
...
Importing the numpy C-extensions failed.
```

`LD_LIBRARY_PATH` is empty in the shell and `$VIGOS_STDCPP_LIB` is unset. `.venv/bin/python` links to `/nix/store/...-python3-3.12.15/bin/python3.12`. A whole pytest suite fails at collection.

### Environment

- Host: Ubuntu 26.04 (glibc 2.43), x86_64, not NixOS
- Nix: Determinate Nix 3.21.7 (nix 2.34.8)
- devkit: 1.19.2 (nixpkgs `nixos-26.05`, glibc 2.42), `python = pkgs.python312`
- uv 0.13.4 (from the overlay)

### Additional Context

#703 is the reverse case: exporting the Nix libstdc++ shell-wide broke host binaries on FHS hosts, so it became NixOS-only. Before #703, FHS hosts presumably got it through the shell-wide export. Since #703, nothing gives the Nix CPython a libstdc++ on FHS hosts. The `with-native-libs` justfile recipe covers single `uvx` commands, but not the project venv that `uv run` / `pytest` use all the time.

Same root cause outside the shell: the uv venv's interpreter is a Nix binary, so it never sees the host's `/usr/lib`.

### Possible Solution

Options, roughly from narrowest to broadest:

- Scope the libstdc++ to the project interpreter instead of the whole shell. For example, give `UV_PYTHON` an interpreter whose own library path includes `stdenv.cc.cc.lib`: a wrapper, or a CPython patched/rebuilt with that RUNPATH. Host binaries then never see it, which keeps the #703 fix. (A shell-script wrapper may confuse venv creation; that needs checking.)
- On FHS hosts, set `LD_LIBRARY_PATH` only for `uv run` (a `uv` wrapper in the shell), similar in spirit to `with-native-libs`.
- At least document the gap for direnv mode on FHS hosts, with the current workaround.

### Changelog Category

Fixed

