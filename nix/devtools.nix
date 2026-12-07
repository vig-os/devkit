# The vigOS toolchain SSoT - one list, delivered everywhere: the dev-shell,
# the Nix-built image, and the vigos.packages home module. Lives outside
# flake.nix so the vigos.* path modules (nix/home/) can share it without
# duplicating the list. Machine agent CLIs are separate in agent-tools.nix. Refs #818.
pkgs:
let
  batsWithLibs = import ./bats.nix;
in
with pkgs;
[
  # Build automation
  just

  # Git-hook runner: prek (Rust drop-in for the Python pre-commit,
  # faster and one fewer manylinux/FHS consumer). The SSoT runner for
  # the `.githooks` hooks and the flake's `checks.pre-commit`. Refs #778.
  prek

  # Version control & GitHub (gh from unstable via overlay)
  git
  gh
  lazygit
  delta

  # Python tooling (uv from unstable via overlay)
  uv

  # vig-utils console scripts (prepare-changelog, renovate-changelog-pr,
  # validate-commit-msg, …) from THIS flake's packages/vig-utils, exposed on
  # the overlay (vigUtilsOverlay in flake.nix). Delivered here so the dev-shell
  # — including a consumer mkProjectShell (direnv-mode CI) — has them on PATH,
  # matching the image, which also bakes them via `pythonEnv`. lowPrio so this
  # devTools copy yields to `pythonEnv`'s identical console scripts in the image
  # buildEnv (the same collision-avoidance the wrapped neovim uses below).
  # Refs #993.
  (pkgs.lib.lowPrio vig-utils)

  # Node.js (devcontainer CLI via npm)
  nodejs

  # Shell testing: bats core + helper libraries (support/assert/file).
  # Wrapped so BATS_LIB_PATH is exported for bats_load_library. Refs #695.
  (batsWithLibs pkgs)

  # Shell & JSON utilities
  jq
  rsync # the scaffold (init-workspace.sh) copies with it; direnv-mode drift CI runs it on the host (#1861)
  tmux
  shellcheck

  # Linting
  taplo
  nixfmt # nix file formatter, RFC style (treefmt `nix fmt`, pre-commit hook)
  ruff # python linter/formatter (pre-commit ruff/ruff-format hooks)
  typos # source typo checker (pre-commit typos hook)

  # Minisign (ADR-data-release-lane §3): the signing/verify binary the
  # data-release lane shells out to. Shipped in the devshell so the
  # vig-utils test suite's `sign` and `verify` tests run (and fail on
  # CI), and so a local operator can call `data-release sign`/`verify`
  # without a separate `nix shell nixpkgs#minisign -c …`. Refs #1754.
  minisign
  # pymarkdownlnt packaged from PyPI (nix/pymarkdown.nix): the `pymarkdown`
  # markdown-lint hook resolves this binary as a `language: system` hook from
  # PATH — like ruff/typos/shellcheck — instead of pre-commit's own
  # manylinux-wheel env (whose native pyjson5 cannot load on a bare host
  # runner), retiring the one hook-SSoT residual. Refs #1170, #883.
  (import ./pymarkdown.nix pkgs)
  deadnix # dead-Nix-code linter (flake `checks.deadnix`, consumer hook #1171)
  statix # nix anti-pattern linter (flake `checks.statix`, consumer hook #1171)
  actionlint # GitHub Actions workflow linter (pre-commit hook, #995)
  gitleaks # secret scanner (opt-in `language: system` pre-commit hook, #1172)

  # Container runtime
  podman

  # Agent / terminal toolkit (absorbed from #545)
  ripgrep # rg
  fd
  bat
  eza
  zoxide
  starship
  charm-freeze # freeze (charmbracelet terminal screenshots)
  expect
  # lowPrio: when vigos.editor also installs a configured (wrapped) neovim
  # in the same profile, the bare editor yields instead of colliding in
  # buildEnv. Refs #824.
  (pkgs.lib.lowPrio neovim) # nvim
]
