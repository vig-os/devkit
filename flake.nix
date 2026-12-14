{
  description = "vigOS devcontainer – toolchain SSoT (dev-shell + image basis)";

  inputs = {
    # Pinned stable channel: the controlled version document (flake.lock).
    nixpkgs.url = "github:NixOS/nixpkgs/nixos-26.05";
    # Secondary channel for fast-moving tools: uv, gh, claude-code, and
    # the Typst toolchain (typst, typstyle, tinymist).
    nixpkgs-unstable.url = "github:NixOS/nixpkgs/nixpkgs-unstable";
    flake-utils.url = "github:numtide/flake-utils";
    # treefmt-nix: one multi-language `nix fmt` entrypoint + a formatting check,
    # unifying the per-language formatters (nixfmt, ruff, taplo) the pre-commit
    # hooks already run. Follows the pinned nixpkgs for reproducibility. Refs #777.
    treefmt-nix.url = "github:numtide/treefmt-nix";
    treefmt-nix.inputs.nixpkgs.follows = "nixpkgs";
    # git-hooks.nix: the Nix SSoT for the pre-commit hooks. Its `run` builds a
    # sandbox-pure `checks.pre-commit`, driven by the `prek` runner (Rust, faster
    # than the Python `pre-commit`). Follows the pinned nixpkgs so the hook
    # toolchain matches the dev-shell/image. Refs #778 (supersedes #40).
    git-hooks-nix.url = "github:cachix/git-hooks.nix";
    git-hooks-nix.inputs.nixpkgs.follows = "nixpkgs";
    # process-compose-flake + services-flake: daemonless local dev services
    # (ADR-nix-devenv-strategy, axis 3). Both are dependency-free flakes (no
    # inputs of their own), so there is nothing to `follows` and the lock gains
    # exactly two leaf entries. Consumed by mkProjectServices. Refs #795.
    process-compose-flake.url = "github:Platonic-Systems/process-compose-flake";
    services-flake.url = "github:juspay/services-flake";
    # home-manager powers the vigos.* home environment — the ONLY input the
    # module product adds (ADR-home-environment-modules axis 3). The release
    # branch matches the nixos-26.05 pin; follows keeps one resolved nixpkgs.
    # Refs #819.
    home-manager.url = "github:nix-community/home-manager/release-26.05";
    home-manager.inputs.nixpkgs.follows = "nixpkgs";
    # home-manager master, paired with nixpkgs-unstable: feeds ONLY the
    # ci-hm-unstable eval guard (#1589) — the exported vigos.* modules are
    # evaluated against whatever branch a consumer supplies, and a production
    # consumer runs master+unstable, so that combination is release-gated
    # here. One leaf lock node (follows keeps nixpkgs-unstable resolved once);
    # fetched only when the guard itself is evaluated, so consumers who never
    # touch it pay lock size, not a download. Kept fresh by the
    # update-nixpkgs-unstable cron alongside nixpkgs-unstable.
    home-manager-unstable.url = "github:nix-community/home-manager";
    home-manager-unstable.inputs.nixpkgs.follows = "nixpkgs-unstable";
    # ---- Rust language pack (#1400) -------------------------------------
    # crane: the cargo build library behind lib.mkRustProject's checks and
    # packages. Dependency-free (like process-compose-flake), so it adds one
    # leaf lock entry and nothing transitive.
    crane.url = "github:ipetkov/crane";
    # fenix: resolves a toolchain from a repo's rust-toolchain.toml, so nix
    # and rustup agree on the compiler. nixpkgs' Rust tracks the channel and
    # cannot honour a pin, which is the one thing a language pack must do.
    #
    # These are inputs of devkit rather than arguments a Rust consumer passes
    # in, and that is a deliberate tradeoff: every consumer — including the
    # Python-only ones — pays for them in lock size and in fetch at eval. The
    # alternative makes each Rust repo pin its own fenix, which is per-repo
    # drift on precisely the axis devkit exists to hold still. If the eval
    # cost turns out to bite, mkRustProject takes `crane`/`fenix` overrides
    # and the inputs can move out without a consumer-visible change.
    #
    # Written as one attrset rather than three dotted keys because statix
    # flags the repetition (`checks.statix`, which is a required gate).
    fenix = {
      url = "github:nix-community/fenix";
      inputs.nixpkgs.follows = "nixpkgs";
      # fenix pulls the rust-analyzer SOURCE TREE — 28 MB, and 85% of
      # everything these two inputs cost a downstream consumer. It feeds
      # exactly one thing: fenix's *nightly* rust-analyzer derivation, which
      # this pack never builds. `fromToolchainFile` takes its components from
      # the release-channel manifest instead, so following this away costs
      # nothing — verified by building filesender's toolchain (whose
      # rust-toolchain.toml lists rust-analyzer as a component) with the
      # follows in place and finding `rust-analyzer` in the result.
      #
      # Pointed at nixpkgs because every consumer already has it, so the node
      # disappears from downstream locks rather than being replaced. Lock
      # nodes 15 -> 14, fetched source ~33 MB -> ~5 MB.
      #
      # A consumer who genuinely wants fenix's nightly rust-analyzer must
      # override this back; nothing in devkit does. Refs #1440.
      inputs.rust-analyzer-src.follows = "nixpkgs";
    };
  };

  outputs =
    {
      self,
      nixpkgs,
      nixpkgs-unstable,
      flake-utils,
      treefmt-nix,
      git-hooks-nix,
      process-compose-flake,
      services-flake,
      home-manager,
      home-manager-unstable,
      crane,
      fenix,
    }:
    let
      # ---------------------------------------------------------------------
      # Overlay: pull fast-movers from nixpkgs-unstable.
      #
      # The stable channel (nixos-26.05) lags on tools that ship frequently and
      # whose latest version we want in both the dev-shell and the image. We
      # overlay only those few packages from unstable; everything else stays on
      # the pinned stable channel for reproducibility.
      # ---------------------------------------------------------------------
      fastMovers = [
        "uv"
        "gh"
        "typst"
        "typstyle"
        "tinymist"
        # claude (claude-code) is an agent CLI that moves very fast; track unstable.
        "claude-code"
      ];

      # bats + helper libraries as one wrapped package. The wrapper exports a
      # BATS_LIB_PATH covering bats-support/-assert/-file so `bats_load_library`
      # (tests/bats/test_helper.bash) resolves them from the Nix store — the
      # flake SSoT — replacing the npm (node_modules) / Debian (/usr/lib)
      # resolution that does not exist on the Nix toolchain. Refs #695.
      batsWithLibs = import ./nix/bats.nix;

      # Import nixpkgs-unstable for a given system (allowUnfree covers
      # claude-code). Evaluated once per system in the per-system `let` below and
      # threaded into the overlay, rather than re-imported inside the overlay
      # fixpoint on each application. Refs #774.
      importUnstable =
        system:
        import nixpkgs-unstable {
          inherit system;
          config.allowUnfree = true;
        };

      # Build the fast-mover overlay from an already-imported `unstable` pkgs set,
      # so the unstable import is hoisted out of the overlay closure (see
      # importUnstable above).
      mkFastMoverOverlay =
        unstable: _final: _prev:
        builtins.listToAttrs (
          map (name: {
            inherit name;
            value = unstable.${name};
          }) fastMovers
        );

      # vig-utils exposed on the overlay so `pkgs.vig-utils` resolves for the
      # toolchain SSoT (nix/devtools.nix) and for downstream consumers that
      # apply `overlays.default`, so its console scripts (prepare-changelog,
      # renovate-changelog-pr, …) reach the dev-shell, the image, and the home
      # module from one list. The devkit pin in a consumer's `.vig-os` governs
      # the version. The package itself lives in nix/vig-utils.nix (like
      # nix/pymarkdown.nix) so the consumer hook fragments can build it from a
      # plain, un-overlaid `pkgs` too (#1434). Refs #993, #666.
      vigUtilsOverlay = final: _prev: {
        vig-utils = import ./nix/vig-utils.nix final;
      };

      # System-independent overlay for downstream consumers (overlays.default).
      # No concrete system is known here, so it imports unstable inside the
      # fixpoint; the in-flake path below uses the hoisted importUnstable.
      overlay =
        final: prev:
        (mkFastMoverOverlay (importUnstable final.stdenv.hostPlatform.system) final prev)
        // (vigUtilsOverlay final prev);

      # ---------------------------------------------------------------------
      # vigos home environment (#819): self-pkgs + the ci homeConfigurations.
      # ---------------------------------------------------------------------
      # pkgs for the flake's own homeConfigurations (self-pkgs): the same
      # stable base + fast-mover overlay + allowUnfree combination as the
      # per-system dev-shell pkgs, so claude-code and friends resolve to the
      # very same versions across dev-shell, image, and home modules.
      mkHomePkgs =
        system:
        import nixpkgs {
          inherit system;
          overlays = [
            (mkFastMoverOverlay (importUnstable system))
            vigUtilsOverlay
          ];
          config.allowUnfree = true;
        };

      # Every system the home modules target. x86_64-darwin evaluates but is
      # never built in CI (best-effort tier, ADR platform table).
      hmSystems = [
        "x86_64-linux"
        "aarch64-linux"
        "aarch64-darwin"
        "x86_64-darwin"
      ];

      # The two CI profiles: minimal exercises one module, full exercises the
      # whole option surface. Kept in lockstep with nix/home/.
      hmProfiles = {
        minimal = {
          vigos.shell.enable = true;
        };
        full = {
          vigos = {
            packages.enable = true;
            claude.enable = true;
            sesh.enable = true;
            ghdash.enable = true;
            editor.enable = true;
            shell.enable = true;
            multiplexer.enable = true;
            cli.enable = true;
            direnv.enable = true;
            git.enable = true;
          };
        };
      };

      # ci-<profile>-<system> homeConfigurations: synthetic user, pinned
      # stateVersion — schema-asserted by tests/test_flake_checks.py.
      ciHomeConfigurations = nixpkgs.lib.listToAttrs (
        nixpkgs.lib.concatMap (
          system:
          map (profile: {
            name = "ci-${profile}-${system}";
            value = home-manager.lib.homeManagerConfiguration {
              pkgs = mkHomePkgs system;
              modules = [
                ./nix/home/default.nix
                {
                  home = {
                    username = "ci";
                    homeDirectory = if nixpkgs.lib.hasSuffix "-darwin" system then "/Users/ci" else "/home/ci";
                    stateVersion = "26.05";
                  };
                }
                hmProfiles.${profile}
              ];
            };
          }) (builtins.attrNames hmProfiles)
        ) hmSystems
      );

      # ---------------------------------------------------------------------
      # devTools — the single source of truth for the toolchain.
      #
      # This list is the shared basis for the dev-shell now and the image later
      # (#634). Adding a tool here adds it everywhere; the per-tool parity test
      # (tests/test_flake_devshell.py) reads `devShellTools` so it can never
      # drift from this list.
      # ---------------------------------------------------------------------
      devTools = import ./nix/devtools.nix;
      agentTools = import ./nix/agent-tools.nix;

      # Capability-module registry (#884): name -> (pkgs -> { packages, env,
      # shellHook }). Consumed by mkProjectShell's `modules` argument and by
      # the generated per-module `checks.<system>.module-<name>` below. See
      # docs/rfcs/ADR-capability-modules.md for the v1 contract.
      capabilityModules = import ./nix/modules/default.nix;

      # How the generated `module-<name>` smoke check instantiates a module
      # whose options are mandatory (nix/modules/check-entries.nix). Names
      # absent here use the plain string form, unchanged.
      capabilityModuleCheckEntries = import ./nix/modules/check-entries.nix;

      # One definition of the pre-commit hook set (#883): nix/hooks.nix
      # renders the sandbox-pure `checks.pre-commit` gate, the PATH-portable
      # committed `.pre-commit-config.yaml` + scaffold copy (drift-gated by
      # tests/test_flake_hooks.py via `lib.hooksPortable`), and the consumer
      # generation surface (mkProjectShell's `hooks`/`hooksExcludes`).
      hooksModule = import ./nix/hooks.nix { inherit (nixpkgs) lib; };

      # Tools devkit's own shells need and consumers do not. They ride in
      # devkit's `devShells` via `extraPackages`, never in `devTools`, so they
      # stay out of every consumer shell and the image. The OTel Collector
      # (`otelcol-contrib`, which carries the `otlpjsonfile` receiver) is the
      # oracle of the harness Collector round trip (ADR-harness §3,
      # packages/vig-utils/tests/harness/test_collector_roundtrip.py); it is
      # pinned through flake.lock with the rest of nixpkgs. Refs #2119.
      devkitOnlyPackages = pkgs: [ pkgs.opentelemetry-collector-contrib ];

      # Binary names exposed for the parity test. Prefer the package's declared
      # `meta.mainProgram` (the canonical executable name, e.g. ripgrep -> rg,
      # neovim -> nvim, claude-code -> claude); fall back to the pname.
      devShellToolNames =
        pkgs:
        map (drv: drv.meta.mainProgram or drv.pname or (builtins.parseDrvName drv.name).name) (
          devTools pkgs
        );

      # ---------------------------------------------------------------------
      # mkProjectShell — reusable dev-shell builder for downstream repos.
      #
      # Consumers can build a shell with the shared toolchain plus their own
      # extra packages:
      #   devShells.default = inputs.devcontainer.lib.mkProjectShell {
      #     inherit pkgs;
      #     modules = [ "native" ];           # opt-in capability modules (#884)
      #     extraPackages = [ pkgs.foo ];
      #     withAgentCli = true;             # defaults to false; opting in
      #                                      # shadows any system claude wrapper
      #     hooks = { pymarkdown.enable = false; };  # opt-in generated hooks (#883)
      #     python = pkgs.python313;          # override the pinned interpreter (#1038)
      #   };
      mkProjectShell =
        {
          pkgs,
          modules ? [ ],
          extraPackages ? [ ],
          withAgentCli ? false,
          hooks ? null,
          hooksExcludes ? [ ],
          # Workflow model (#1224): gitflow (default) | trunk. Tunes the
          # flake-generated branch guard's `--workflow` arg (a trunk consumer
          # has no `dev` branch to allow), mirroring what
          # render_branch_guard_model does to the scaffolded config. The
          # scaffold template reads this from the workspace `.vig-os`
          # DEVKIT_WORKFLOW and forwards it here. Inert for gitflow.
          workflow ? "gitflow",
          # Branch-type set (#1432): null (default) keeps the stock
          # issue-numbered set in the flake-generated branch guard's `--types`
          # arg; a list of type strings replaces it, mirroring what
          # render_branch_types does to the scaffolded config. The scaffold
          # template reads this from the workspace `.vig-os`
          # DEVKIT_BRANCH_TYPES and forwards it here. Validated below —
          # entries reach the validator's regex, so the charset is load-bearing.
          branchTypes ? null,
          # Approved commit types (#1431): null (default) keeps the stock 11 in
          # the flake-generated validate-commit-msg hook; a list of type
          # strings replaces it, mirroring what render_commit_types does to the
          # scaffolded config and what resolve-toolchain's `commit-types`
          # output does to CI. The scaffold template reads this from the
          # workspace `.vig-os` DEVKIT_COMMIT_TYPES and forwards it here.
          # Validated below — entries reach a hook argv, so the charset guard
          # mirrors the scaffold's. Refs #1434.
          commitTypes ? null,
          # Refs policy (#1282): null (default) == "chore-optional" — only
          # `chore` may omit the `Refs:` line. "optional" mirrors the resolved
          # commitTypes (never required), "required" admits no exemption. Same
          # mapping as render_refs_policy and resolve-toolchain's
          # `refs-optional-types` output — one key, three renderers in
          # lockstep. Read from `.vig-os` DEVKIT_REFS_POLICY by the scaffold
          # template. Refs #1434.
          refsPolicy ? null,
          # Refs-optional commit types (#1633): null (default) leaves the
          # exempt set to refsPolicy above; a list of type strings NAMES it
          # and wins over the enum — the documented precedence, mirroring
          # init-workspace.sh and resolve-toolchain's `refs-optional-types`
          # output. Read from `.vig-os` DEVKIT_REFS_OPTIONAL_TYPES by the
          # scaffold template. Validated below: entries reach a hook argv, so
          # the charset guard mirrors the scaffold's, and they must name
          # APPROVED types — exempting a type validate-commit-msg would reject
          # anyway is a manifest bug.
          refsOptionalTypes ? null,
          shellHook ? ''echo "devcontainer dev environment loaded (nix)"'',
          # Overridable CPython (#1038). Defaults to the pinned 3.14 so the
          # zero-argument shell is byte-identical to the pre-#1038 builder
          # (parity: tests/test_flake_devshell.py). A consumer whose nixpkgs
          # C-extension dependency is built against a different CPython ABI
          # (e.g. `pkgs.freecad`, built against the nixpkgs default Python 3.13)
          # overrides it so uv pins the matching interpreter — see the UV_PYTHON
          # derivation below, which follows this argument.
          python ? pkgs.python314,
        }:
        let
          # ------------------------------------------------------------------
          # Capability modules (#884) — resolve the requested names against the
          # nix/modules/ registry and fold their contributions (v1 contract:
          # packages + env + shellHook fragments only; composition rules in
          # docs/rfcs/ADR-capability-modules.md). With `modules = [ ]` every
          # merge below is the identity — empty list, empty attrset, empty
          # string — so the zero-module shell stays byte-identical to the
          # pre-#884 builder (parity: tests/test_flake_devshell.py). Kept as
          # one self-contained block so #883's `hooks` argument can land
          # beside it without conflict.
          #
          # Per-module options (#1027, the ADR's deferred migration path): a
          # `modules` entry is EITHER a plain name string (no options) OR an
          # attrset `{ name = "<name>"; <options> }` — additive, no break for
          # the string form. Each module is a function `pkgs -> options ->
          # contribution`; the options attrset is the entry minus `name`
          # (empty for the string form). A module validates its own option
          # keys (unknown keys throw), so the general mechanism here stays
          # minimal: normalize the entry, resolve the name, apply.
          # ------------------------------------------------------------------
          normalizeModuleEntry =
            entry:
            if builtins.isString entry then
              {
                name = entry;
                options = { };
              }
            else if builtins.isAttrs entry && entry ? name then
              {
                inherit (entry) name;
                options = builtins.removeAttrs entry [ "name" ];
              }
            else
              throw (
                "mkProjectShell: a `modules` entry must be a module name string or an "
                + "attrset with a `name` field; got: "
                + builtins.toJSON entry
              );
          moduleDefs = map (
            entry:
            let
              parsed = normalizeModuleEntry entry;
            in
            (capabilityModules.${parsed.name} or (throw (
              "mkProjectShell: unknown capability module '${parsed.name}'; available: "
              + pkgs.lib.concatStringsSep ", " (builtins.attrNames capabilityModules)
            ))
            )
              pkgs
              parsed.options
          ) modules;
          # Appended AFTER extraPackages: earlier entries win PATH lookup, so
          # the per-repo escape hatch overrides a module's tool choice.
          modulePackages = pkgs.lib.concatMap (m: m.packages or [ ]) moduleDefs;
          # Left-to-right merge (later module wins); the builder's own env
          # pins (UV_PYTHON, UV_PYTHON_DOWNLOADS, …) always win — see the
          # mkShell attrset merge below.
          moduleEnv = pkgs.lib.foldl' (acc: m: acc // (m.env or { })) { } moduleDefs;
          # Newline-terminated fragments, before the consumer shellHook (the
          # consumer keeps the last word).
          moduleShellHook = pkgs.lib.concatMapStrings (
            m: pkgs.lib.optionalString ((m.shellHook or "") != "") ((m.shellHook or "") + "\n")
          ) moduleDefs;

          # ------------------------------------------------------------------
          # Flake-generated pre-commit config (#883) — OPT-IN. Passing `hooks`
          # (an attrset, even empty) or `hooksExcludes` composes the shared
          # base hook set (nix/hooks.nix consumer profile) with the consumer's
          # per-hook overrides / custom hooks / global excludes via
          # git-hooks.nix. Only the RENDERED CONFIG is consumed: entering the
          # shell installs `.pre-commit-config.yaml` (a symlink to the store —
          # gitignore it) via the builder's own snippet below, NOT
          # git-hooks.nix's installation script (install.enable = false).
          # That stock script would unset/reset `core.hooksPath` and install
          # only the pre-commit stage into `.git/hooks`, silently bypassing
          # the scaffold's `.githooks` entry point (sanctioned-environment
          # guard, consumer-owned scripts) — PR #908 review. The snippet
          # keeps git-hooks.nix's refusal semantics: a regular (non-symlink)
          # `.pre-commit-config.yaml` (#878) is never overwritten — the
          # consumer deletes it to complete the opt-in (docs/MIGRATION.md).
          # `.githooks/pre-commit` runs `prek run`, which reads the repo-root
          # config, so the generated hooks execute through the existing wiring.
          # With the default `hooks = null` every fragment below is empty and
          # the shell stays byte-identical to the no-hooks builder (parity:
          # tests/test_flake_devshell.py, tests/test_flake_hooks.py).
          # ------------------------------------------------------------------
          docsEnabled = builtins.any (entry: (normalizeModuleEntry entry).name == "docs") modules;
          hooksEnabled = hooks != null || hooksExcludes != [ ];
          consumerHooksBase = hooksModule.consumer pkgs {
            docs = docsEnabled;
            inherit
              workflow
              branchTypes
              commitTypes
              refsPolicy
              refsOptionalTypes
              ;
          };
          # Base values at priority 999: they beat git-hooks.nix's own
          # built-in hook defaults (mkDefault, 1000 — equal priorities would
          # conflict, e.g. the built-in nixfmt entry vs the base one) and
          # lose to any consumer fragment (plain assignment, 100), so e.g.
          # `typos.enable = false` wins while untouched fields keep their
          # base value (module-system merge).
          consumerHooksDefaults = pkgs.lib.mapAttrs (
            _: hook: pkgs.lib.mapAttrs (_: pkgs.lib.mkOverride 999) hook
          ) consumerHooksBase.hooks;
          hooksRun = git-hooks-nix.lib.${pkgs.stdenv.hostPlatform.system}.run {
            # Only the rendered config + installation script are consumed; the
            # sandbox check derivation (which would need the project tree) is
            # never built, so a placeholder src suffices.
            src = pkgs.emptyDirectory;
            package = pkgs.prek;
            imports = [
              {
                config = {
                  hooks = consumerHooksDefaults;
                  excludes = consumerHooksBase.excludes ++ hooksExcludes;
                  # Never let git-hooks.nix install into `.git/hooks` or rewire
                  # `core.hooksPath` — the config-only snippet below owns the
                  # shellHook and `.githooks` stays the entry point (#908).
                  install.enable = false;
                };
              }
              { config.hooks = if hooks == null then { } else hooks; }
            ];
          };
          # Config-only installation snippet (replaces hooksRun.shellHook):
          # maintain the `.pre-commit-config.yaml` -> store symlink exactly
          # like git-hooks.nix's installationScript — staleness check, refusal
          # on a regular file (#878), GC root when nix-store is available —
          # minus every `.git/hooks` / `core.hooksPath` mutation (#908).
          hooksConfigFile = hooksRun.config.configFile;
          hooksConfigInstall = ''
            if ! ${pkgs.gitMinimal}/bin/git rev-parse --git-dir &> /dev/null; then
              echo 1>&2 "WARNING: vigos hooks: .git not found; skipping generated pre-commit config installation."
            else
              GIT_WC=$(${pkgs.gitMinimal}/bin/git rev-parse --show-toplevel)
              if ! readlink "$GIT_WC/.pre-commit-config.yaml" >/dev/null \
                || [[ $(readlink "$GIT_WC/.pre-commit-config.yaml") != ${hooksConfigFile} ]]; then
                if [ -e "$GIT_WC/.pre-commit-config.yaml" ] && [ ! -L "$GIT_WC/.pre-commit-config.yaml" ]; then
                  echo 1>&2 "vigos hooks: WARNING: Refusing to install the generated config over an existing .pre-commit-config.yaml"
                  echo 1>&2 ""
                  echo 1>&2 "  To complete the flake-generated hooks opt-in (docs/MIGRATION.md):"
                  echo 1>&2 "    1. Port your customizations into mkProjectShell's hooks/hooksExcludes."
                  echo 1>&2 "    2. Remove .pre-commit-config.yaml"
                  echo 1>&2 "    3. Add .pre-commit-config.yaml to .gitignore"
                else
                  echo 1>&2 "vigos hooks: installing generated .pre-commit-config.yaml"
                  [ -L "$GIT_WC/.pre-commit-config.yaml" ] && unlink "$GIT_WC/.pre-commit-config.yaml"
                  if command -v nix-store >/dev/null 2>&1; then
                    nix-store --add-root "$GIT_WC/.pre-commit-config.yaml" --indirect --realise ${hooksConfigFile} >/dev/null
                  else
                    ln -fs ${hooksConfigFile} "$GIT_WC/.pre-commit-config.yaml"
                  fi
                fi
              fi
            fi
          '';
          hooksShellHook = pkgs.lib.optionalString hooksEnabled (hooksConfigInstall + "\n");

          # uv's Python-download metadata, pinned to the uv release we provision.
          # The nixpkgs build of uv ships with its embedded Python-download list
          # stripped, so it cannot fetch a managed CPython on its own. CI
          # provisions FROM this dev-shell on an FHS runner and forwards this URL
          # (see the setup-env action) so the runner's uv can download a managed
          # CPython for `uv sync` / pre-commit — a Nix-store interpreter cannot
          # load pre-commit's manylinux-wheel C extensions outside `nix develop`.
          # Derived from `pkgs.uv.version` so it tracks the overlaid (floating)
          # uv and cannot drift from a literal pin. Refs #632, #666, #683, #774.
          # uv 0.13 moved managed-Python metadata into its own crate. Keep the
          # layout version-aware as well as the tag; both CI actions forward this
          # value unchanged. Refs #1976.
          uvPythonDownloadsCrate =
            if pkgs.lib.versionAtLeast pkgs.uv.version "0.13.0" then "uv-python-managed" else "uv-python";
          uvPythonDownloadsJsonUrl = "https://raw.githubusercontent.com/astral-sh/uv/${pkgs.uv.version}/crates/${uvPythonDownloadsCrate}/download-metadata.json";

          # The interpreter (default 3.14, matching `requires-python`
          # >=3.14,<3.15; overridable via the `python` argument, #1038) is
          # pinned into the shell: the dev-shell carries no Python on PATH other
          # than this one (the project venv is uv-managed). Pin the store CPython
          # via UV_PYTHON and forbid downloads (UV_PYTHON_DOWNLOADS=never): the
          # nixpkgs uv would otherwise fetch a generic, dynamically-linked
          # managed CPython a NixOS host cannot execute out of the box (no FHS
          # ld-linux), so `uv sync` (`just init`) aborted there (#683). A store
          # interpreter is patched to the store loader and runs in the dev-shell
          # on both NixOS and FHS hosts. The IMAGE path sets the same two vars
          # (baking pythonEnv). Refs #666, #683.

          # The C++ runtime (libstdc++.so.6). A pre-commit hook (or any tool) that
          # runs from a manylinux-wheel Python env (not the project venv) may ship
          # a C extension linked against `libstdc++.so.6` — historically the
          # `pymarkdown` hook via its `pyjson5` dependency. On a NixOS host that
          # library is not on the loader path outside an FHS environment, so such a
          # wheel aborts with
          # `ImportError: libstdc++.so.6: cannot open shared object file`. Exposing
          # the Nix C++ runtime on LD_LIBRARY_PATH lets the wheel resolve it; it is
          # the same libstdc++ the Nix toolchain itself links (`stdenv.cc.cc.lib`).
          # `pymarkdown` itself is now packaged in the flake (nix/pymarkdown.nix,
          # #1170) and runs as a language:system hook, so this is no longer needed
          # for it, but it remains a general safety net for any runtime-installed
          # C-extension wheel. Refs #698, #1170.
          ldLibraryPath = "${pkgs.stdenv.cc.cc.lib}/lib";

          # Inject it ONLY on NixOS, where it is both required (above) and ABI-safe
          # (the system glibc IS the Nix glibc). On an FHS host the system
          # libstdc++ already resolves the wheel, and exporting the Nix one — built
          # against a newer glibc — leaks into host binaries (every `just` recipe's
          # `#!/usr/bin/env bash`, plus anything an `/etc/ld.so.preload` agent pulls
          # `libstdc++` into), dragging in the Nix `libm.so.6` and aborting them with
          # `version 'GLIBC_ABI_DT_X86_64_PLT' not found`. `/etc/NIXOS` marks NixOS.
          # mkShell may itself inject an LD_LIBRARY_PATH from propagated libs;
          # APPEND rather than clobber so that value (and any host-set one) survives.
          # Refs #703.
          ldLibraryPathHook = ''
            if [ -e /etc/NIXOS ]; then
              export LD_LIBRARY_PATH="''${LD_LIBRARY_PATH:+$LD_LIBRARY_PATH:}${ldLibraryPath}"
            fi
          '';

          # The dev-shell's `neovim` must not inherit the user's personal
          # `~/.config/nvim`. nixvim (and other launchers like a LazyVim
          # lockfile) emit a config at the standard XDG path that assumes a
          # specific wrapper — e.g. nixvim's `init.lua` only finds its plugins
          # when launched by its wrapper's `--cmd "set packpath^=…"`. A bare
          # `nvim` auto-sources that config but lacks the packpath, so it crashes
          # on startup (`module 'catppuccin' not found`). NVIM_APPNAME redirects
          # config/data/state lookups to `~/.config/vigos-dev` (which does not
          # exist), so the shell's nvim starts vanilla and isolated. Refs #723.
          nvimIsolationHook = ''
            export NVIM_APPNAME="vigos-dev"
          '';

          # #1112: wire `.githooks` as the git hook entry point for direnv /
          # `nix develop` consumers. Devcontainer mode runs
          # `git config core.hooksPath .githooks` from setup-git-conf.sh; a
          # container-less consumer never got that, so commit-time hooks
          # (pre-commit / commit-msg via prek) were silently inactive until the
          # consumer set it by hand — a local commit could bypass the gate with
          # only CI catching it later. Set it on shell entry, mirroring the
          # devcontainer, and ALWAYS to `.githooks` (never elsewhere):
          # `.githooks` is the sanctioned single entry point (#908 —
          # sanctioned-environment guard, consumer-owned scripts) and its
          # `prek run` picks up any flake-generated config. This SETS
          # core.hooksPath but never unsets/resets it or installs into
          # `.git/hooks`, so the #908 invariant is reinforced, not broken.
          #
          # Guards, in order:
          #   * `.githooks/` must exist at the git toplevel — only a
          #     scaffold-shaped repo is touched; a bare mkProjectShell consumer
          #     is left alone.
          #   * MAIN worktree only (worktree git-dir == common git-dir) — a
          #     linked worktree's hook setup belongs to whoever created it
          #     (devkit's own worktree recipes, which managed it, retired in
          #     2.0.0, #2123); guarding here keeps this hook from fighting
          #     that setup on every shell entry inside a worktree.
          #   * only when the value differs from `.githooks` — idempotent: no
          #     redundant write on re-entry when it is already set.
          #
          # In the shared base (like the ld/nvim hooks) so the default
          # `hooks = null` shell and an opted-in shell change identically; the
          # zero-hooks parity (tests/test_flake_devshell.py,
          # tests/test_flake_hooks.py) holds.
          githooksPathHook = ''
            if _gitTop=$(${pkgs.gitMinimal}/bin/git rev-parse --show-toplevel 2>/dev/null) \
              && [ -d "$_gitTop/.githooks" ] \
              && [ "$(${pkgs.gitMinimal}/bin/git rev-parse --absolute-git-dir 2>/dev/null)" \
                 = "$(${pkgs.gitMinimal}/bin/git rev-parse --path-format=absolute --git-common-dir 2>/dev/null)" ] \
              && [ "$(${pkgs.gitMinimal}/bin/git -C "$_gitTop" config --get core.hooksPath 2>/dev/null)" != ".githooks" ]; then
              ${pkgs.gitMinimal}/bin/git -C "$_gitTop" config core.hooksPath .githooks
            fi
            unset _gitTop
          '';

          # Shell-entry version-skew guard (#1263). The workspace `.vig-os`
          # DEVKIT_VERSION (advanced by the scaffold upgrade) and the `vigos`
          # flake input (frozen by the consumer's flake.lock) deliver coupled
          # halves of each release, but a FLOATING input only advances when
          # someone runs `nix flake update vigos` — the #1093 scaffold warning
          # covers pinned (?ref=) inputs only, so a floating consumer's shell
          # silently ran last release's toolchain (vig-utils, hook sets) under
          # this release's scaffold. The flake knows its own release purely:
          # the devkit repo-root `.vig-os` (read here at the locked input rev)
          # is already the version SSoT for `nix build`. Bake it into the
          # shellHook and compare against the workspace `.vig-os` on every
          # shell entry — the one place both halves of the skew are visible.
          # Silent when: no workspace `.vig-os` (bare mkProjectShell consumer),
          # versions match, or the workspace pin is a prerelease (`-rc*`) —
          # release-train lanes bump consumers to rc tags whose content lives
          # on the release branch, which a floating update (default branch)
          # cannot reach, so the warning would be unactionable there.
          # Warn-only: never fails the shell.
          devkitVersion =
            let
              manifestLines = pkgs.lib.splitString "\n" (builtins.readFile ./.vig-os);
              pinMatches = builtins.filter (m: m != null) (
                map (builtins.match "DEVKIT_VERSION=(.*)") manifestLines
              );
            in
            if pinMatches == [ ] then "" else builtins.head (builtins.head pinMatches);
          versionSkewHook = pkgs.lib.optionalString (devkitVersion != "") ''
            _vigosWs=$(${pkgs.gitMinimal}/bin/git rev-parse --show-toplevel 2>/dev/null || pwd)
            if [ -f "$_vigosWs/.vig-os" ]; then
              _vigosPin=$(sed -n 's/^DEVKIT_VERSION=//p' "$_vigosWs/.vig-os" | head -n1 | tr -d '[:space:]')
              case "$_vigosPin" in
                "" | *-rc* | "${devkitVersion}") : ;;
                *)
                  echo 1>&2 "WARNING: vigos: dev-shell toolchain is devkit ${devkitVersion}, but .vig-os pins DEVKIT_VERSION=$_vigosPin."
                  echo 1>&2 "         The scaffold and the vigos flake input deliver coupled halves of each release;"
                  echo 1>&2 "         run 'nix flake update vigos' (then reload the shell) to advance the toolchain."
                  echo 1>&2 "         Refs: https://github.com/vig-os/devkit/issues/1263"
                  ;;
              esac
            fi
            unset _vigosWs _vigosPin
          '';

          # When the interpreter is overridden (#1038), prepend it to PATH so the
          # bare `python`/`python3` follow the override too — not just uv's
          # `UV_PYTHON` pin. `vig-utils` (a devTools entry) is built against the
          # devkit's own pinned 3.14 and propagates that interpreter onto PATH,
          # which would otherwise shadow the overridden `python3`. `vig-utils`
          # must stay on 3.14 (its own code targets the pinned interpreter), so
          # the override wins by PATH order rather than by rebuilding the tool.
          # Empty for the default interpreter, so the zero-override shellHook is
          # byte-identical to the pre-#1038 builder (parity:
          # tests/test_flake_devshell.py).
          pythonOverrideHook = pkgs.lib.optionalString (python != pkgs.python314) ''
            export PATH="${python}/bin:$PATH"
          '';

          # A `pythonXX.withPackages` env passed via `extraPackages` — the
          # documented, natural way to add Python libraries to the shell — must
          # own `python3`/`python` on PATH so the consumer actually gets their
          # libraries. A plain `packages` entry does not: `vig-utils` (a devTools
          # entry, pinned to 3.14) propagates its interpreter onto PATH and
          # shadows the consumer's env, so they silently get the bare pinned
          # interpreter with none of their libraries — surfacing only later as
          # `ModuleNotFoundError`. Like `pythonOverrideHook`, win by PATH order:
          # prepend each such env in the shellHook, where it beats the propagated
          # interpreter. Envs carry a `python` passthru; the bare interpreter and
          # plain library packages do not, so that attribute identifies them.
          # Placed before `pythonOverrideHook` in the shellHook so an explicit
          # `python` override (the primary interpreter knob, #1038) still wins.
          # Refs #1230.
          extraPythonEnvs = pkgs.lib.filter (p: p ? python) extraPackages;
          extraPythonHook = pkgs.lib.concatMapStrings (env: ''
            export PATH="${env}/bin:$PATH"
          '') extraPythonEnvs;
        in
        assert pkgs.lib.assertMsg (builtins.elem workflow [
          "gitflow"
          "trunk"
        ]) "mkProjectShell: workflow must be \"gitflow\" or \"trunk\", got \"${workflow}\"";
        # branchTypes (#1432): entries land inside validate-branch-name's regex
        # alternation, so refuse anything but a non-empty list of lowercase
        # alphanumeric type names — loudly, at eval time.
        assert pkgs.lib.assertMsg
          (
            branchTypes == null
            || (
              builtins.isList branchTypes
              && branchTypes != [ ]
              && builtins.all (t: builtins.isString t && builtins.match "[a-z][a-z0-9]*" t != null) branchTypes
            )
          )
          "mkProjectShell: branchTypes must be null or a non-empty list of lowercase alphanumeric type names (e.g. [ \"feature\" \"record\" ]), got ${builtins.toJSON branchTypes}";
        # commitTypes (#1431 on the flake surface, #1434): entries land in the
        # validate-commit-msg argv, so mirror the scaffold's per-entry charset
        # allowlist — loudly, at eval time, like init-workspace.sh's abort.
        assert pkgs.lib.assertMsg
          (
            commitTypes == null
            || (
              builtins.isList commitTypes
              && commitTypes != [ ]
              && builtins.all (t: builtins.isString t && builtins.match "[a-z][a-z0-9]*" t != null) commitTypes
            )
          )
          "mkProjectShell: commitTypes must be null or a non-empty list of lowercase alphanumeric type names (e.g. [ \"feat\" \"record\" ]), got ${builtins.toJSON commitTypes}";
        # refsPolicy (#1282 on the flake surface, #1434): the same three-value
        # enum init-workspace.sh guards, refused loudly on an unknown literal.
        assert pkgs.lib.assertMsg
          (builtins.elem refsPolicy [
            null
            "chore-optional"
            "optional"
            "required"
          ])
          "mkProjectShell: refsPolicy must be null, \"chore-optional\", \"optional\" or \"required\", got ${builtins.toJSON refsPolicy}";
        # refsOptionalTypes (#1633): same per-entry charset allowlist as
        # commitTypes, PLUS the subset rule — the exempt set must name types
        # the validator accepts, checked against the SAME resolved list the
        # hook argv is built from (hooksModule.defaultCommitTypes when the
        # knob is unset), so the two knobs cannot silently disagree.
        assert pkgs.lib.assertMsg
          (
            refsOptionalTypes == null
            || (
              builtins.isList refsOptionalTypes
              && refsOptionalTypes != [ ]
              && builtins.all (
                t: builtins.isString t && builtins.match "[a-z][a-z0-9]*" t != null
              ) refsOptionalTypes
              && builtins.all (
                t: builtins.elem t (if commitTypes == null then hooksModule.defaultCommitTypes else commitTypes)
              ) refsOptionalTypes
            )
          )
          "mkProjectShell: refsOptionalTypes must be null or a non-empty list of lowercase alphanumeric type names drawn from commitTypes (e.g. [ \"chore\" \"record\" ]), got ${builtins.toJSON refsOptionalTypes}";
        pkgs.mkShell (
          # Module env first: the builder's attrset below wins any collision,
          # so a capability module can never break the Python bootstrap pins
          # (UV_PYTHON, UV_PYTHON_DOWNLOADS, …). Refs #884.
          moduleEnv
          // {
            # The toolchain SSoT, plus a bare Python interpreter so the downstream
            # dev-shell matches the image's PATH (`python`/`python3`). The bare
            # interpreter is not in `devTools`: the image already provides it via
            # `pythonEnv` in `imageTools`, and a bare interpreter in the SSoT would
            # collide with `pythonEnv` there. The hook runner (`prek`) lives in
            # `devTools`, so it reaches both the dev-shell and the image from one
            # place — the former standalone `pre-commit` here is dropped (#778).
            # Safe for CI despite the FHS pymarkdown/manylinux constraint: the
            # dev-shell pins `UV_PYTHON` (below) to this same store CPython, and
            # the CI PATH-forwarding (setup-env) filters this interpreter out so
            # `uv` still builds the runner venv from a downloaded managed CPython.
            # No new LD_LIBRARY_PATH, so the #703 FHS leak-guard is unaffected.
            # Refs #729, #778.
            packages =
              (devTools pkgs)
              ++ pkgs.lib.optionals withAgentCli (agentTools pkgs)
              ++ [
                python
              ]
              ++ extraPackages
              ++ modulePackages;
            shellHook =
              versionSkewHook
              + ldLibraryPathHook
              + "\n"
              + nvimIsolationHook
              + "\n"
              + extraPythonHook
              + pythonOverrideHook
              + githooksPathHook
              + moduleShellHook
              + hooksShellHook
              + shellHook;

            # `python.executable` is the interpreter's own binary name
            # (`python3.14` for the default, `python3.13` under an override), so
            # UV_PYTHON follows the `python` argument (#1038) instead of a
            # hardcoded 3.14 string.
            UV_PYTHON = "${python}/bin/${python.executable}";
            UV_PYTHON_DOWNLOADS = "never";

            # Resolve the bats helper libraries from the Nix store. The wrapper
            # also sets this when `bats` runs, but exporting it in the dev-shell
            # makes the path visible (and works for a bare `bats` too). Refs #695.
            BATS_LIB_PATH = "${batsWithLibs pkgs}/share/bats";

            # For CI only: the pin above means downloads never happen in the
            # dev-shell, but CI forwards this URL (NOT UV_PYTHON) so its FHS runner
            # downloads a managed CPython for pre-commit's manylinux-wheel hooks,
            # which a Nix-store interpreter cannot load there. Refs #632, #683.
            UV_PYTHON_DOWNLOADS_JSON_URL = uvPythonDownloadsJsonUrl;
          }
          # Expose the rendered hook config for tests/tooling ONLY when the
          # consumer opted in, so the zero-hooks derivation is untouched.
          # passthru is not part of the derivation environment. Refs #883.
          // pkgs.lib.optionalAttrs hooksEnabled {
            passthru = {
              inherit hooksConfigFile;
            };
          }
        );

      # ---------------------------------------------------------------------
      # mkProjectServices — reusable local dev-services builder (#795).
      #
      # Boots declared services (Postgres, SeaweedFS, Redis, …) as native processes via
      # ---------------------------------------------------------------------
      # mkRustProject — the Rust consumer's single entry point (#1400, #1427).
      #
      # Composes ABOVE mkProjectShell rather than inside the capability-module
      # contract, because `checks` is not the shape that contract composes
      # (the reasoning is in nix/mk-rust-project.nix's header, the decision
      # in vig-os/devkit#1427). One call returns the dev shell, the checks and
      # the packages together:
      #
      #   rust = inputs.devkit.lib.mkRustProject {
      #     inherit pkgs;
      #     src = ./.;
      #     toolchainHash = "sha256-…";
      #     crates = [ "my-cli" ];
      #   };
      #   devShells.default = rust.devShell;
      #   inherit (rust) checks packages;
      # ---------------------------------------------------------------------
      mkRustProject = import ./nix/mk-rust-project.nix {
        inherit mkProjectShell crane fenix;
      };

      # process-compose + services-flake — no Docker/Podman daemon — with the
      # service versions coming from the caller's `pkgs` (the pinned nixpkgs
      # lock, never out-of-lock image tags). services-flake is consumed through
      # process-compose-flake's standalone `evalModules` (its documented
      # no-flake-parts path), so this flake stays on flake-utils; see
      # docs/NIX.md for the recorded decision. Consumers need NO extra flake
      # inputs — both service flakes resolve from THIS flake's lock:
      #   packages.services = inputs.devcontainer.lib.mkProjectServices {
      #     inherit pkgs;
      #     modules = [ { services.postgres."db".enable = true; } ];
      #   };
      # Run with `nix run .#services` (add `--tui=false` for headless); state
      # lands under ./data in the invocation cwd — gitignore it.
      mkProjectServices =
        {
          pkgs,
          modules ? [ ],
          name ? "services",
        }:
        ((import process-compose-flake.lib { inherit pkgs; }).evalModules {
          inherit name;
          modules = [ services-flake.processComposeModules.default ] ++ modules;
        }).config.outputs.package;
    in
    flake-utils.lib.eachDefaultSystem (
      system:
      let
        # Imported once per system and reused by the overlay below.
        unstable = importUnstable system;
        pkgs = import nixpkgs {
          inherit system;
          overlays = [
            (mkFastMoverOverlay unstable)
            vigUtilsOverlay
          ];
          config.allowUnfree = true;
        };

        # The vendored semantic gates (#1488). Built once per system and used
        # both by the `guardrails` capability module (via callPackage) and by
        # the canary check below.
        guardrailsPkg = pkgs.callPackage ./nix/guardrails.nix { };

        # treefmt-nix: one `nix fmt` entrypoint + a `checks.formatting` gate over
        # the whole repo. The enabled programs mirror the pre-commit formatters —
        # nixfmt (same package as devTools/the hook), ruff-format, and
        # taplo — so the editor `nix fmt`, the hooks, and the flake check all
        # agree on one formatting. Refs #777.
        treefmtEval = treefmt-nix.lib.evalModule pkgs {
          projectRootFile = "flake.nix";
          # Keep vendored archives byte-identical to their recorded hashes.
          settings.global.excludes = [ "assets/typst/vendor/**" ];
          programs = {
            nixfmt = {
              enable = true;
              package = pkgs.nixfmt;
            };
            ruff-format.enable = true;
            taplo.enable = true;
          };
        };

        python = pkgs.python314;

        # vig-utils packaged for the image (T2.4, #666): a pure-Python hatchling
        # package (single runtime dep `rich`) built by Nix, so `import vig_utils`
        # and its console scripts (check-expirations, vulnix-gate, …) are present
        # without a network-populated uv venv (impossible in a hermetic build).
        # Defined once on the overlay (`vigUtilsOverlay`) and consumed here for
        # `pythonEnv` and the sandbox-pure hook check; the same `pkgs.vig-utils`
        # reaches the dev-shell/image/home module via `devTools`. Refs #993, #666.
        vigUtils = pkgs.vig-utils;

        # pip-licenses is not packaged in nixpkgs, so install it from its PyPI
        # wheel (pinned to the project's locked version + hash). Using the wheel
        # avoids its setuptools-scm/setuptools>=82 build backend; its only runtime
        # dep, prettytable, is in nixpkgs. Refs #666.
        pipLicenses = python.pkgs.buildPythonPackage {
          pname = "pip-licenses";
          version = "5.5.5";
          format = "wheel";
          src = pkgs.fetchurl {
            url = "https://files.pythonhosted.org/packages/2a/9a/6acfdb8d463eac7cdae7534d35d72237eca63f5fbafe797289d8a5fae447/pip_licenses-6.0.2-py3-none-any.whl";
            sha256 = "f4c4c6d9e6a03612cf59f29f19dc8ab54904d82e055b8e191498f2279a224e14";
          };
          dependencies = [ python.pkgs.prettytable ];
          pythonImportsCheck = [ "piplicenses" ];
        };

        # The image's Python interpreter, with the project's Python tools
        # (vig-utils + pip-licenses) and their console scripts on PATH. Replaces
        # the bare interpreter in imageTools.
        pythonEnv = python.withPackages (_ps: [
          vigUtils
          pipLicenses
        ]);

        # ------------------------------------------------------------------
        # preCommitCheck — the sandbox-pure profile of the ONE hook-set
        # definition (nix/hooks.nix, #883), run by the `prek` runner as
        # `checks.pre-commit` under `nix flake check`. Refs #778 (supersedes #40).
        #
        # `checks.pre-commit` builds in the Nix sandbox: NO network, NO project
        # venv. nix/hooks.nix marks which hooks are pure under those
        # constraints (`check` fragments, wired here to the hermetic Nix
        # binaries: treefmtEval's wrapper, ${vigUtils}/bin/…, the 3.14
        # pre-commit-hooks build for debug-statements); the impure /
        # generator / stage-gated hooks stay RUNNER-ONLY in the committed
        # `.pre-commit-config.yaml`, which the SAME definition renders and
        # tests/test_flake_hooks.py drift-gates. See docs/NIX.md
        # ("One hook definition, three renders").
        preCommitCheck = git-hooks-nix.lib.${system}.run (
          {
            src = ./.;
            # Run the hooks with prek (Rust) instead of the Python pre-commit.
            package = pkgs.prek;
          }
          // hooksModule.checkArgs {
            inherit pkgs vigUtils python;
            treefmtWrapper = treefmtEval.config.build.wrapper;
          }
        );

        # Locale support without locale-gen. The image only ever sets
        # en_US.UTF-8 (LANG/LC_ALL/LANGUAGE below), so we ship just that one
        # locale instead of the full 222 MiB upstream archive. Bound once and
        # used in BOTH image references — the imageTools entry AND the
        # LOCALE_ARCHIVE Env store-path interpolation — so a single small
        # derivation lands in the closure. Refs #1104.
        glibcLocalesEnUS = pkgs.glibcLocales.override {
          allLocales = false;
          locales = [ "en_US.UTF-8/UTF-8" ];
        };

        # Client-only podman for the IMAGE (Docker-out-of-Docker, #1106).
        #
        # `devTools` (nix/devtools.nix) ships the FULL local podman runtime —
        # crun/criu/conmon/netavark/passt/libkrun(fw)/aardvark-dns/
        # fuse-overlayfs/runc — because dev-shell users on a real host run
        # daemonless `podman run` and need those helpers. The IMAGE never does:
        # the consumer scaffold mounts the host's rootless podman socket as
        # /var/run/docker.sock and sets DOCKER_HOST
        # (assets/workspace/.devcontainer/scripts/initialize.sh), so every
        # `podman`/`docker` call forwards to the host daemon — the container is
        # a thin CLIENT. The in-image runtime (the retired podman-in-podman
        # sidecar model, declared non-contract in epic #1103) is dead weight;
        # stubbing the helpers nets ~67 MiB (the epic's ~254 MiB estimate
        # assumed dropping podman entirely — the retained client binary and
        # its rpath-linked systemd account for the difference).
        #
        # This pin has no `podman-remote` attribute, and the wrapper hardcodes
        # its helper set (passthru.helpersBin / binPath in
        # pkgs/by-name/po/podman/package.nix). We therefore keep the real
        # podman client and .override its helper INPUTS with an empty stub
        # (option 1 of #1106): the helpers are only wrap-time PATH suffixes and
        # a store path substituted into the OCI-runtime config
        # (hardcode-paths.patch) — pointing them at an empty $out/bin drops the
        # helper closures while leaving the `podman` binary, `podman --version`,
        # and shell completions intact. Daemonless `podman run` then fails
        # gracefully (no local runtime), which is exactly the DooD contract.
        # `extraRuntimes = []` drops runc; catatonit (tiny, pause-image init)
        # is left real so the installPhase `ln -s helpersBin/bin/*` glob is
        # non-empty. systemd stays: it is a buildInput linked into the podman
        # binary (rpath), not a helper, and the pin warns systemdMinimal breaks
        # `podman logs`. Scoped to the IMAGE only — the dev-shell keeps the
        # full runtime via devTools. Refs #1106, #1103.
        podmanHelperStub = pkgs.runCommand "podman-helper-stub" { } "mkdir -p $out/bin";
        podmanClient = pkgs.podman.override {
          crun = podmanHelperStub;
          conmon = podmanHelperStub;
          netavark = podmanHelperStub;
          passt = podmanHelperStub;
          aardvark-dns = podmanHelperStub;
          fuse-overlayfs = podmanHelperStub;
          runc = podmanHelperStub;
          extraRuntimes = [ ];
        };

        # actionlint for the IMAGE without its optional `pyflakes` runtime dep
        # (#1107). Stock actionlint wraps its binary with `pyflakes` + `shellcheck`
        # on PATH (pkgs/by-name/ac/actionlint/package.nix postInstall). `pyflakes`
        # only lints inline `python` in workflow `run:` steps — unused in this
        # gh-driven repo — and it is `python3.13-pyflakes`, one of the two
        # remaining anchors dragging the redundant CPython 3.13 interpreter into
        # the image (full `git` → gitMinimal drops the other; #1105/#1106 dropped
        # bandit/criu). `.override` exposes only `python3Packages`, not `pyflakes`,
        # so a clean single-dep drop needs `overrideAttrs`: we rewrite postInstall
        # to wrap with `shellcheck` ONLY, evicting `pyflakes` (and thus
        # python3.13) from the closure while keeping the shellcheck-backed `run:`
        # shell lint and the man page. Scoped to the IMAGE — the dev-shell keeps
        # stock actionlint via devTools. Refs #1107, #1103.
        actionlintImage = pkgs.actionlint.overrideAttrs (_: {
          postInstall = ''
            ronn --roff man/actionlint.1.ronn
            installManPage man/actionlint.1
            wrapProgram "$out/bin/actionlint" \
              --prefix PATH : ${pkgs.lib.makeBinPath [ pkgs.shellcheck ]}
          '';
        });

        # neovim for the IMAGE without the wl-clipboard clipboard provider
        # (#1108). The stock nixpkgs neovim wrapper suffixes `wl-clipboard` onto
        # the wrapped binary's runtime PATH as the Wayland clipboard provider:
        # `runtimeDeps` gains `wl-clipboard` whenever `waylandSupport` is true,
        # which defaults ON on Linux (pkgs/applications/editors/neovim/
        # wrapper.nix). wl-clipboard drags in `xdg-utils`, and xdg-utils drags
        # the entire perl 5.42.0 module stack (File-MimeInfo, X11-Protocol,
        # XML-Twig, libwww-perl, File-DesktopEntry, …) — perl's SOLE remaining
        # anchor in the image after #1107 swapped full `git` for gitMinimal. In
        # a HEADLESS container this provider is dead code: there is no Wayland
        # socket, so `wl-copy`/`wl-paste` never run. The clipboard path that
        # actually works over VS Code remote / SSH is OSC52, which nvim >= 0.10
        # uses natively when no display clipboard tool is on PATH. Evicting
        # wl-clipboard therefore drops perl — and lets us retire its live CVE
        # exception batch (#1097/#1098) instead of babysitting it — with zero
        # functional loss in this usage.
        #
        # The pinned wrapped `neovim` is `wrapNeovim neovim-unwrapped {}`
        # (= neovimUtils.legacyWrapper), whose `.override` exposes only
        # `{ configure, extraMakeWrapperArgs }` — there is NO `waylandSupport`
        # knob to flip. We therefore re-wrap `neovim-unwrapped` directly with the
        # lower-level `wrapNeovimUnstable`, replicating the legacy wrap's defaults
        # (empty rc, no plugins, `wrapRc = false`, and `legacyWrapper = true` so
        # the provider-disabling lua rc — `vim.g.loaded_{perl,ruby,python3,node}
        # _provider = 0` — matches stock `neovim`) but with
        # `waylandSupport = false`. The result is a behaviour-equivalent `nvim`
        # minus the wl-clipboard -> xdg-utils -> perl subtree. Scoped to the
        # IMAGE — the dev-shell keeps the stock wrapped neovim via devTools.
        # Refs #1108, #1103.
        neovimImage = pkgs.wrapNeovimUnstable pkgs.neovim-unwrapped {
          neovimRcContent = "";
          luaRcContent = "";
          plugins = [ ];
          wrapperArgs = [ ];
          wrapRc = false;
          legacyWrapper = true;
          waylandSupport = false;
        };

        # The toolchain SSoT plus the runtime substrate a bare layered image
        # lacks (an FHS base distro would provide these; here we add them
        # explicitly — this is the discovery surface for FHS gaps). Shared by
        # the image (`devkitImage`) and its vulnix scan target
        # (`devkitImageEnv`, #637). Four devTools entries are swapped for
        # slimmer image-only builds — filtered out here, not in the SSoT, so the
        # dev-shell keeps the full tools:
        #   - full `podman` → `podmanClient` (client-only, #1106).
        #   - full `git` → `gitMinimal` (no perl/python/gui/man; drops the
        #     git-p4/python-helper anchor of CPython 3.13, plus git-doc; gettext
        #     stays, still linked by gitMinimal for i18n; loses
        #     send-email/svn/p4/gitk/`git help` — non-contract per #1103).
        #   - stock `actionlint` → `actionlintImage` (no `python3.13-pyflakes`
        #     wrapper — the other CPython 3.13 anchor).
        #   - stock `neovim` → `neovimImage` (no wl-clipboard clipboard provider
        #     — drops the wl-clipboard → xdg-utils → perl anchor; OSC52 replaces
        #     it in the headless container; #1108).
        # Together with #1105 (bandit) and #1106 (criu) this evicts the redundant
        # CPython 3.13 interpreter (#1107) and perl (#1108) from the image.
        # Refs #1108, #1107, #1103.
        imageTools =
          (builtins.filter (
            p: p != pkgs.podman && p != pkgs.git && p != pkgs.actionlint && p != pkgs.neovim
          ) (devTools pkgs))
          ++ agentTools pkgs
          ++ [
            podmanClient
            pkgs.gitMinimal
            actionlintImage
            (pkgs.lib.lowPrio neovimImage)
          ]
          ++ (with pkgs; [
            # Nix package manager in the closure (CppNix).
            nix
            direnv
            nix-direnv

            # Locale support without locale-gen (en_US.UTF-8 only; see
            # glibcLocalesEnUS above). Refs #1104.
            glibcLocalesEnUS

            # Python (with vig-utils baked) + the project Python toolchain.
            # The Debian image installed these via `uv pip install` at build;
            # the hermetic Nix build takes them from nixpkgs instead (#666).
            # The git-hook runner is `prek` (via devTools); the standalone
            # Python `pre-commit` that used to sit here is dropped (#778).
            pythonEnv

            # Rust/cargo + just LSP/formatter tools. The Debian image installed
            # these via cargo-binstall; Nix-native from nixpkgs here (#666).
            cargo-binstall
            just-lsp
            typstyle

            # Base runtime substrate (no FHS base distro to inherit).
            bashInteractive
            coreutils-full
            findutils
            gnugrep
            gnused
            gawk
            gnutar
            gzip
            which
            cacert
            curl
            openssh
            nano
            rsync

            # /etc/passwd + /etc/group with a root (uid 0) entry. A bare
            # layered image has no FHS user database, so anything that
            # resolves the current uid (ssh, tmux, git) fails with
            # "No user exists for uid 0". fakeNss provides the minimal
            # nss files an FHS base distro would have supplied.
            dockerTools.fakeNss

            # /usr/bin/env -> coreutils env. A bare layered image has no
            # /usr/bin at all, so the ubiquitous `#!/usr/bin/env <interp>`
            # shebang fails with "/usr/bin/env: bad interpreter" — breaking
            # essentially every Node/Python/Ruby CLI (e.g.
            # node_modules/.bin/tsc) for image-mode consumers. usrBinEnv is
            # the minimal shim an FHS base distro would have supplied. #727.
            dockerTools.usrBinEnv
          ]);

        # servicesPoC — the #795 validating PoC: SeaweedFS (S3) + Postgres via
        # mkProjectServices, exposed as `nix run .#services`. The issue named
        # MinIO for the S3 half, but nixpkgs marks minio abandoned upstream
        # with unfixed CVEs (knownVulnerabilities) on both channels, so the
        # blessed PoC uses the maintained, S3-compatible SeaweedFS instead —
        # recorded in docs/NIX.md and on #795. Non-default ports so a CI
        # runner's own postgres (5432) or process-compose's API default (8080,
        # the seaweedfs volume default) cannot collide; postgres must opt into
        # TCP (listen_addresses defaults to "" = unix-socket-only). Booted
        # end-to-end — no container daemon — by tests/test_flake_services.py.
        servicesPoC = mkProjectServices {
          inherit pkgs;
          modules = [
            {
              services.postgres."pg" = {
                enable = true;
                listen_addresses = "127.0.0.1";
                port = 5433;
              };
              services.seaweedfs."s3" = {
                enable = true;
                volume.port = 8380;
                filer.enable = true;
                filer.port = 8388;
                s3.enable = true;
                s3.port = 8333;
              };
            }
          ];
        };
      in
      {
        devShells.default = mkProjectShell {
          inherit pkgs;
          extraPackages = devkitOnlyPackages pkgs;
        };
        devShells.with-agent-cli = mkProjectShell {
          inherit pkgs;
          withAgentCli = true;
          extraPackages = devkitOnlyPackages pkgs;
        };

        # Binary names of every tool in devTools — read by the parity test.
        devShellTools = devShellToolNames pkgs;

        # devkit's own extraPackages, exposed so the zero-argument parity tests
        # (hooks, modules, python) build `mkProjectShell` with exactly what
        # `devShells.default` adds, without restating the list. Refs #2119.
        devkitShellPackages = devkitOnlyPackages pkgs;

        # ------------------------------------------------------------------
        # formatter — `nix fmt` runs treefmt over every supported language
        # (nixfmt-rfc-style for *.nix, ruff-format for *.py, taplo for *.toml).
        #
        # treefmt wraps the same underlying formatters the pre-commit hooks use,
        # so editor `nix fmt`, the hooks, and the `checks.formatting` gate below
        # all agree on one formatting. Refs #674, #777.
        # ------------------------------------------------------------------
        formatter = treefmtEval.config.build.wrapper;

        # ------------------------------------------------------------------
        # checks — lightweight flake quality gates run by `nix flake check`.
        #
        # Kept deliberately lightweight. The richer dev-shell/image parity test
        # (tests/test_flake_devshell.py) is NOT wrapped as a flake check: nix
        # checks build in a sandbox with no recursive nix access, so a check
        # that itself runs `nix eval`/`nix develop` cannot work here. That test
        # therefore stays in CI as a pytest (the project-checks job), and the
        # flake checks cover what a sandbox can: the flake formats cleanly, the
        # dev-shell builds, and devShellTools evaluates. Refs #674.
        checks = {
          # The tree is treefmt-clean (nixfmt + ruff-format + taplo). Supersedes
          # the former nixfmt-only `format` gate: treefmt covers every language
          # its enabled programs handle across the repo, not just *.nix, and is
          # the same wrapper `nix fmt` runs. Refs #674, #774, #777.
          formatting = treefmtEval.config.build.check self;

          # flake.nix carries no dead Nix code. Scoped to the authored flake (the
          # toolchain SSoT): the downstream scaffold (assets/workspace/flake.nix)
          # and the example (examples/…/flake.nix) keep the idiomatic
          # `{ self, … }` output signature, whose intentionally-unused args
          # deadnix would otherwise flag. Refs #777.
          deadnix = pkgs.runCommand "deadnix-check" { nativeBuildInputs = [ pkgs.deadnix ]; } ''
            deadnix --fail ${./flake.nix} ${./nix}
            touch "$out"
          '';

          # flake.nix is free of the anti-patterns statix lints (e.g. manual
          # `inherit`). Same authored-flake scoping rationale as deadnix. Refs #777.
          statix = pkgs.runCommand "statix-check" { nativeBuildInputs = [ pkgs.statix ]; } ''
            statix check ${./flake.nix}
            statix check ${./nix}
            touch "$out"
          '';

          # error+warning shellcheck over the vendored gates. They are
          # excluded from the repo-wide hook (which runs at `style`) because
          # rewriting working, fixture-covered shell for SC2181 is a bad
          # trade — but "excluded from the strict hook" must not become
          # "unchecked", so the real bar is enforced here. Refs #1488.
          guardrails-shellcheck =
            pkgs.runCommand "guardrails-shellcheck" { nativeBuildInputs = [ pkgs.shellcheck ]; }
              ''
                shellcheck -S warning -x ${./assets/guardrails}/gates/*.sh \
                                        ${./assets/guardrails}/tools/*.sh
                touch "$out"
              '';

          # Every guardrails gate is fed a KNOWN-BAD fixture and must reject
          # it, and a known-good one and must stay quiet (#1488, #1492).
          #
          # This is the assurance half of the guardrails module, and it is
          # deliberately not a check that the gates are *configured*. This
          # org's record is eight instances of something configured, believed
          # active and never executed — four of them "listed in the config,
          # did not run". A check that reads YAML would have caught none of
          # them. "Protected" has to mean the gate rejected a known-bad input,
          # because that is the only claim config drift cannot counterfeit.
          #
          # It runs upstream's own fixtures against the PACKAGED scripts —
          # the exact files a consumer gets, not a copy — so a packaging
          # mistake (a missing runtime dependency in the wrapper, say) fails
          # here rather than in someone's repo.
          guardrails-canary =
            pkgs.runCommand "guardrails-canary"
              {
                nativeBuildInputs = [
                  pkgs.git
                  guardrailsPkg
                ]
                ++ guardrailsPkg.runtimeInputs;
              }
              ''
                export HOME="$TMPDIR"
                git config --global user.email ci@vig-os.invalid
                git config --global user.name CI
                git config --global init.defaultBranch main
                set -e
                bash ${guardrailsPkg}/share/guardrails/gates/test-gates.sh
                bash ${guardrailsPkg}/share/guardrails/gates/test-adr-matrix.sh
                touch "$out"
              '';

          # The sandbox-pure subset of the pre-commit hooks, run by the prek
          # runner via git-hooks.nix (see preCommitCheck above). Refs #778.
          typst-canary =
            pkgs.runCommand "typst-canary"
              {
                nativeBuildInputs = [
                  pkgs.python314
                  pkgs.git
                  pkgs.prek
                  pkgs.just
                  pkgs.vig-utils
                  pkgs.typst
                  pkgs.typstyle
                  pkgs.tinymist
                  pkgs.poppler-utils
                  pkgs.bash
                ];
              }
              ''
                export PREK_HOME="$TMPDIR/prek"
                export FONTCONFIG_FILE=${pkgs.makeFontsConf { fontDirectories = [ pkgs.liberation_ttf ]; }}
                python ${./tests/typst_canary.py} ${./assets/docs-hooks.json} ${./assets/justfile.d/docs.justfile} ${./assets} ${pkgs.liberation_ttf}
                touch "$out"
              '';

          typst-house-style =
            let
              registry = import ./nix/typst-packages.nix pkgs;
              docs = capabilityModules.docs pkgs { };
            in
            assert !(pkgs.lib.hasInfix "assets/typst/vendor" hooksModule.portable.scaffold.exclude);
            assert !(builtins.elem "^assets/typst/vendor/" (hooksModule.consumer pkgs { }).excludes);
            pkgs.runCommand "typst-house-style"
              {
                nativeBuildInputs = docs.packages ++ [
                  pkgs.python314
                  pkgs.git
                  pkgs.prek
                  pkgs.just
                  pkgs.vig-utils
                ];
                TYPST_PACKAGE_PATH = toString registry;
                TYPST_IGNORE_SYSTEM_FONTS = docs.env.TYPST_IGNORE_SYSTEM_FONTS or "false";
                FONTCONFIG_FILE = pkgs.makeFontsConf { fontDirectories = [ pkgs.liberation_ttf ]; };
              }
              ''
                export PREK_HOME="$TMPDIR/prek"
                DEVKIT_TYPST_TEST_FONTS=${./tests/fixtures/typst-fonts} DEVKIT_TYPST_ASSETS=${./assets/typst} ${
                  pkgs.python314.withPackages (ps: [ ps.pytest ])
                }/bin/python -m pytest -q -o cache_dir="$TMPDIR/pytest-cache" ${./tests/typst_content.py}
                python ${./tests/typst_house_style.py} ${registry} ${./assets/justfile.d/docs.justfile} ${./assets/docs-hooks.json} ${./assets/typst/devkit-docs/typst.toml}
                python ${./tests/typst_house_style_regressions.py} ${registry} ${./docs/NIX.md} ${
                  (hooksModule.consumer pkgs { docs = true; }).hooks.typst-compile.entry
                } ${./assets/justfile.d/docs.justfile}
                touch "$out"
              '';

          typst-content =
            let
              docs = capabilityModules.docs pkgs { };
            in
            pkgs.runCommand "typst-content"
              {
                nativeBuildInputs = docs.packages ++ [
                  pkgs.python314Packages.pytest
                  pkgs.vig-utils
                ];
                DEVKIT_TYPST_TEST_ASSETS = ./assets/typst;
                DEVKIT_TYPST_CONTENT_FIXTURES = ./packages/vig-utils/tests/fixtures/typst-content;
              }
              ''
                pytest -q ${./packages/vig-utils/tests/typst_content_contract.py} --basetemp="$TMPDIR/content-tests"
                touch "$out"
              '';

          pre-commit = preCommitCheck;

          # The dev-shell evaluates and its closure builds.
          devShell = self.devShells.${system}.default;

          # Package-policy assertions evaluate without building agent tools.
          agentCliPolicy =
            assert
              (import ./tests/agent-cli-policy.nix {
                flake = self;
                inherit system;
              }).agentCliPolicy;
            pkgs.runCommand "agent-cli-policy" { } "touch $out";

          # devShellTools (the parity-test SSoT) evaluates to a non-empty list.
          devShellTools = pkgs.runCommand "devshell-tools-eval" { } ''
            count=${toString (builtins.length (devShellToolNames pkgs))}
            test "$count" -gt 0
            touch "$out"
          '';
        }
        # One devshell build per capability module (#884), generated from the
        # nix/modules/ registry so a module cannot ship without its check —
        # `module-<name>` evaluates and builds on every default system
        # (x86_64-linux in Tier-0 CI; the others via `--all-systems` eval).
        # tests/test_flake_modules.py reuses these as its `nix develop` entry
        # points for the deeper smoke tests (toolchain on PATH, uv sdist build).
        // pkgs.lib.mapAttrs' (
          name: _:
          pkgs.lib.nameValuePair "module-${name}" (mkProjectShell {
            inherit pkgs;
            modules = [ (capabilityModuleCheckEntries.${name} or name) ];
          })
        ) capabilityModules
        # The ci homeConfigurations build as Tier-0 checks. x86_64-darwin is
        # the eval-only best-effort tier (ADR platform table): it exists as a
        # homeConfiguration but gets no build leg. Refs #819.
        // pkgs.lib.optionalAttrs (system != "x86_64-darwin") {
          hm-minimal = self.homeConfigurations."ci-minimal-${system}".activationPackage;
          hm-full = self.homeConfigurations."ci-full-${system}".activationPackage;
        };

        # ------------------------------------------------------------------
        # packages — the cross-platform services PoC plus the Linux-only
        # image set.
        # ------------------------------------------------------------------
        packages = {
          # The #795 SeaweedFS+Postgres local-services PoC (servicesPoC above):
          # `nix run .#services` — pure module eval, cross-platform.
          services = servicesPoC;
          # The vendored guardrails gates (#1488), surfaced as a stable API for
          # a consumer that owns its dev shell and pre-commit config and only
          # wants the hermetic gate binaries — not a `mkProjectShell` migration
          # (#1572). Compatible with #1492: the hook config stays
          # consumer-owned, only the binaries' provenance changes.
          guardrails = guardrailsPkg;
        }
        # The image and its scan targets are Linux-only (dockerTools.* fails to
        # even evaluate on darwin), so expose them only on *-linux systems.
        # Without this guard `nix flake check --all-systems` aborts during the
        # darwin eval. The dev-shell and services stay cross-platform. Refs #774.
        // pkgs.lib.optionalAttrs (pkgs.lib.hasSuffix "-linux" system) {
          # -----------------------------------------------------------------
          # devkitImage — Nix-built devcontainer image (T2.1, #634).
          #
          # Assembled entirely by Nix via `dockerTools.buildLayeredImage` (NOT
          # a Dockerfile `FROM`) so the build is bit-reproducible — the epic's
          # "identical image digest on rebuild" criterion can hold. The Nix
          # package manager (CppNix, `pkgs.nix`) is part of the closure so
          # `nix`/`direnv` are live inside the container, identical to the
          # direnv path; `nix2container` stays reserved for production images.
          #
          # Evaluator decision (#634): ship upstream CppNix (`pkgs.nix`) as the
          # in-container evaluator. It is the channel default, needs no overlay,
          # and the flake is installer-agnostic, so swapping to `pkgs.lix` later
          # is a one-line change. `pkgs.lix` is left out for now to keep the
          # closure smaller.
          #
          # pre-commit -> prek (#778, closes #40): the image ships the `prek`
          # runner (Rust, via devTools) and no longer bakes the Python
          # `pre-commit` — one fewer manylinux/FHS consumer. prek runs the
          # committed `.pre-commit-config.yaml`; the flake's `checks.pre-commit`
          # runs the sandbox-pure subset under `nix flake check`.
          devkitImage =
            let
              # Nix C++/compression runtime exposed on the loader path so
              # runtime-installed manylinux wheels resolve their NEEDED libs.
              # stdenv.cc.cc.lib carries libstdc++.so.6 + libgcc_s.so.1; zlib
              # carries libz.so.1 — the libraries pre-compiled PyPI wheels link
              # against. Set as LD_LIBRARY_PATH (config.Env) so it is honoured
              # both by standalone wheel executables (via the /lib64 loader
              # below) and, crucially, by C-extension .so files dlopened by the
              # baked Nix CPython (numpy, scipy, pre-commit's pyjson5) — those
              # never traverse /lib64, so the loader symlink alone cannot fix
              # them. The image-scope analogue of the dev-shell's #698 fix, but
              # UNGATED: an all-Nix container has no foreign FHS host binaries
              # to pollute, so the #698 /etc/NIXOS ABI gate never applies. #736.
              manylinuxLibPath = pkgs.lib.makeLibraryPath [
                pkgs.stdenv.cc.cc.lib
                pkgs.zlib
              ];

              # The FHS loader name/dir manylinux wheels hardcode are
              # arch-specific: x86_64 -> /lib64/ld-linux-x86-64.so.2,
              # aarch64 -> /lib/ld-linux-aarch64.so.1. Derive from the build
              # platform so the multi-arch image is correct on both. Refs #736.
              fhsLoaderName =
                if pkgs.stdenv.hostPlatform.isAarch64 then "ld-linux-aarch64.so.1" else "ld-linux-x86-64.so.2";
              fhsLoaderDir = if pkgs.stdenv.hostPlatform.isAarch64 then "lib" else "lib64";

              # Authoritative built-tag record (#921). The real publish tag (RCs
              # included) is only known at the workflow/publish layer: a plain
              # `nix build` derives the version from the checked-in `./.vig-os`
              # repo pin, which advances only at finalize and so is stale for
              # release candidates. The release build-image action runs
              # `nix build --impure` with `VIG_OS_VERSION` set to the true
              # publish tag; that single, named, explicit env read is the ONLY
              # impurity, and it is empty under a plain (pure) `nix build` —
              # `builtins.getEnv` returns "" in pure eval — so the repo-pin
              # fallback in the bootstrap below keeps `nix build` bit-
              # reproducible. Baked as /root/assets/VERSION so init-workspace.sh
              # can stamp a scaffolded `.vig-os` with the real tag on a raw
              # `podman run` upgrade that forwards no env (install.sh aside).
              imageVersionOverride = builtins.getEnv "VIG_OS_VERSION";

              # Bake the workspace assets, pre-commit cache dir and template
              # .venv scaffold as a normal image layer. UV_PYTHON pins the Nix
              # interpreter and UV_PYTHON_DOWNLOADS=never forbids uv from
              # fetching a managed CPython (absent in the sandbox anyway). The
              # venv/pre-commit population needs network, so it is best-effort
              # here and the directories are created unconditionally.
              bootstrap =
                pkgs.runCommand "devkit-bootstrap"
                  {
                    nativeBuildInputs = [
                      pkgs.coreutils
                      pkgs.findutils
                    ];
                  }
                  ''
                    mkdir -p "$out/root/assets"
                    cp -r ${./assets}/. "$out/root/assets/"
                    chmod -R u+w "$out/root/assets"
                    find "$out/root/assets" -type f -name "*.sh" -exec chmod +x {} \;

                    # Ship the migration guide in the image (canonical copy is
                    # docs/MIGRATION.md; docs/ is not otherwise baked). Lets a
                    # user read the new-environment paradigm + consumer contract
                    # from inside the container. Refs #625.
                    cp ${./docs/MIGRATION.md} "$out/root/assets/MIGRATION.md"
                    chmod u+w "$out/root/assets/MIGRATION.md"

                    # Resolve the built tag: the explicit VIG_OS_VERSION override
                    # (release build, via --impure) when present, else the repo's
                    # pinned version. Empty override => pure/plain `nix build`, so
                    # this is the reproducible repo pin (#921/#642). Prefer the
                    # renamed DEVKIT_VERSION key, falling back to the legacy
                    # DEVCONTAINER_VERSION so an un-migrated pin still builds (#781).
                    dcver="$(sed -n 's/^DEVKIT_VERSION=//p' ${./.vig-os})"
                    [ -n "$dcver" ] || dcver="$(sed -n 's/^DEVCONTAINER_VERSION=//p' ${./.vig-os})"
                    imageVersion="${imageVersionOverride}"
                    [ -n "$imageVersion" ] || imageVersion="$dcver"

                    # Authoritative built-tag record (#921): a distinct, machine-
                    # readable copy of the true tag that init-workspace.sh reads to
                    # stamp a scaffolded `.vig-os` when no VIG_OS_VERSION env is
                    # forwarded (raw `podman run ... init-workspace.sh` upgrade).
                    printf '%s\n' "$imageVersion" > "$out/root/assets/VERSION"

                    # Bake the devcontainer version into the scaffolded `.vig-os`,
                    # replacing the {{IMAGE_TAG}} placeholder. The Debian build
                    # relied on the IMAGE_TAG build-arg; the reproducible Nix image
                    # reads the repo's pinned DEVKIT_VERSION, so a scaffolded
                    # workspace pins the devkit release it was built from. #642.
                    sed -i "s/{{IMAGE_TAG}}/$imageVersion/g" "$out/root/assets/workspace/.vig-os"

                    # /root/.bashrc with carried aliases: precommit (now the prek
                    # runner, #778) plus cc/cld (#545).
                    cat > "$out/root/.bashrc" <<'BASHRC'
                    alias precommit="prek run"
                    alias cc="claude"
                    alias cld="claude --dangerously-skip-permissions"
                    BASHRC

                    # Pre-create the project virtualenv from the baked CPython
                    # so /root/assets/workspace/.venv/bin/activate exists in the
                    # image. The published 0.3.x consumer post-create.sh runs
                    # `sed -i .../.venv/bin/activate` as its first venv step and
                    # aborts under `set -e` when the file is missing (#735).
                    # Hermetic and network-free: no packages are installed; the
                    # consumer's `just sync` (uv) populates the venv at
                    # post-create. The path matches UV_PROJECT_ENVIRONMENT /
                    # VIRTUAL_ENV (config.Env). `venv` bakes the build-time $out
                    # prefix into activate/pyvenv.cfg, so rewrite it to the
                    # runtime image path so VIRTUAL_ENV resolves to
                    # /root/assets/workspace/.venv inside the container.
                    venvdir="$out/root/assets/workspace/.venv"
                    ${python}/bin/python3 -m venv "$venvdir"
                    find "$venvdir/bin" -maxdepth 1 -type f \
                      -exec sed -i "s|$out||g" {} +
                    sed -i "s|$out||g" "$venvdir/pyvenv.cfg"
                    # `python -m venv` writes VIRTUAL_ENV_PROMPT unquoted
                    # (VIRTUAL_ENV_PROMPT=.venv), but the consumer post-create.sh
                    # rewrites the *double-quoted* form
                    # (VIRTUAL_ENV_PROMPT="..." -> the project short name). Without
                    # quotes that sed no-ops and the prompt is never renamed.
                    # Normalize to the quoted "template-project" the template
                    # expects so the rename applies. Refs #735.
                    sed -i -E 's/^([[:space:]]*VIRTUAL_ENV_PROMPT=).*/\1"template-project"/' \
                      "$venvdir/bin/activate"

                    mkdir -p "$out/opt/prek-cache"
                    mkdir -p "$out/workspace"

                    # Writable global-install prefix for npm. npm's default
                    # prefix is the read-only nodejs nix-store path, whose bin/
                    # is off PATH — so `npm install -g <tool>` reports success
                    # but the binary lands where nothing can resolve it. Create
                    # the FHS /usr/local/bin (already on the baked PATH) so the
                    # prefix exists and is writable at runtime; NPM_CONFIG_PREFIX
                    # (config.Env) points npm here. Refs #728.
                    mkdir -p "$out/usr/local/bin"

                    # docker -> podman compatibility shim. The image ships
                    # `podman` but no `docker` binary. Docker-out-of-Docker
                    # works because podman honors DOCKER_HOST (set by the
                    # consumer docker-compose.yml), but any recipe/script that
                    # invokes `docker` literally fails with "command not found".
                    # A tiny wrapper on the (already on-PATH) /usr/local/bin
                    # execs the baked podman, so docker-literal callers get a
                    # working binary without pulling in the Docker engine. The
                    # heredoc is quoted so `$@` is written verbatim; the store
                    # paths are interpolated by Nix at eval time. Refs #740.
                    # Points at `podmanClient` (the image's client-only podman,
                    # #1106) — NOT `pkgs.podman` — so the shim does not silently
                    # re-pull the full local runtime into the image closure.
                    cat > "$out/usr/local/bin/docker" <<'DOCKERSHIM'
                    #!${pkgs.runtimeShell}
                    exec ${podmanClient}/bin/podman "$@"
                    DOCKERSHIM
                    chmod +x "$out/usr/local/bin/docker"

                    # /tmp with the sticky bit. A bare layered image has no
                    # /tmp; tools that need a scratch/socket dir (tmux, uv,
                    # pytest) fail without it ("no suitable socket path"). An
                    # FHS base distro would have supplied it.
                    mkdir -p "$out/tmp"
                    chmod 1777 "$out/tmp"

                    # FHS dynamic loader for runtime-installed manylinux wheels.
                    # A bare Nix layered image lacks the loader every manylinux
                    # wheel hardcodes as its PT_INTERP, so PyPI-pinned standalone
                    # tools (e.g. pre-commit's ruff/typos) abort with "cannot
                    # execute: required file not found". Symlink the Nix glibc
                    # loader there; being newer it runs old-glibc wheels (glibc is
                    # backward compatible). Paired with LD_LIBRARY_PATH
                    # (config.Env) for the C++/z runtime the wheels need. The
                    # loader name and FHS dir are ARCH-SPECIFIC — x86_64 wheels
                    # want /lib64/ld-linux-x86-64.so.2, aarch64 wheels want
                    # /lib/ld-linux-aarch64.so.1 — so derive both from the build
                    # platform (the image builds natively per arch). Refs #736.
                    mkdir -p "$out/${fhsLoaderDir}"
                    ln -s ${pkgs.glibc}/lib/${fhsLoaderName} \
                      "$out/${fhsLoaderDir}/${fhsLoaderName}"
                    # /etc/nix/nix.conf enabling the experimental features the
                    # modern Nix CLI needs. The image bakes CppNix but shipped
                    # no nix.conf, so `nix-command`/`flakes` were off by default
                    # and ad-hoc on-demand tooling (`nix shell nixpkgs#<x>`,
                    # `nix run`, `nix eval`) failed without an explicit
                    # `--extra-experimental-features` flag. Refs #739.
                    #
                    # `accept-flake-config` is deliberately NOT baked: setting it
                    # `true` made any in-container `nix run github:attacker/flake`
                    # silently accept that flake's `substituters`/
                    # `trusted-public-keys` — a cache-redirection supply-chain
                    # trapdoor. Instead the trusted caches are pinned EXPLICITLY
                    # below so normal builds still substitute from them, while a
                    # foreign flake's `nixConfig` needs a per-invocation
                    # `--accept-flake-config`. The substituters + public keys
                    # mirror CONTRIBUTE.md (cache.nixos.org + the public vig-os
                    # Cachix cache); the keys are PUBLIC. Refs #773.
                    #
                    # Pinning the flake registry `nixpkgs` to the image's locked
                    # input is deferred: it needs that input's store path threaded
                    # in here and is not a one-liner, so on-demand `nix shell`
                    # tracks the channel default for now. Refs #739.
                    #
                    # `build-users-group =` (empty): the in-image nix runs as
                    # root, single-user, daemonless (no `nixbld` group, store
                    # owned root:root). Without this, any on-demand `nix shell`/
                    # `nix develop` that needs a LOCAL build (not a pure cache
                    # substitution) aborts with "the group 'nixbld' ... does not
                    # exist" — e.g. a rust-overlay toolchain. Empty disables the
                    # build-user drop so root builds directly (standard rootless/
                    # in-container setting). Refs #749.
                    mkdir -p "$out/etc/nix"
                    cat > "$out/etc/nix/nix.conf" <<'NIXCONF'
                    experimental-features = nix-command flakes
                    substituters = https://cache.nixos.org https://vig-os.cachix.org
                    trusted-public-keys = cache.nixos.org-1:6NCHdD59X431o0gWypbMrAURkbJ16ZPMQFGspcDShjY= vig-os.cachix.org-1:yoOYRi3bvnM6ThxO0joLt7vtzhTfkq3r6jykeUMg7Bk=
                    build-users-group =
                    NIXCONF
                  '';
            in
            pkgs.dockerTools.buildLayeredImage {
              # Name matches the published repo so the portable testinfra
              # (#635), which targets ghcr.io/vig-os/devcontainer:<tag>, runs
              # unchanged against the loaded image under a unique tag.
              name = "ghcr.io/vig-os/devcontainer";
              # Disposable discovery tag, matching the CI workflow's
              # INDEX_TAG (.github/workflows/nix-image.yml). The versioned
              # / :latest cutover is handled separately (#639).
              tag = "nix-dev";

              contents = imageTools ++ [ bootstrap ];

              # Sanitize the baked CPython's sysconfig compiler records (#879).
              # nixpkgs' python bakes its Nix build toolchain into sysconfig
              # (`_sysconfigdata*.py` / `_sysconfig_vars*.json` / config Makefile):
              # CC='gcc', CXX='g++', and link commands starting with those names.
              # The image deliberately ships no compiler (consumer contract:
              # toolchains come from the project flake — documented via #882),
              # so those are phantom names: PEP 517 backends inherit them
              # verbatim — scikit-build-core exports CC/CXX into the
              # environment, making CMake hard-fail on the missing 'g++'
              # instead of doing PATH discovery, and setuptools invokes the
              # literal 'gcc'. Rewriting the first tokens to the generic POSIX
              # 'cc'/'c++' restores PATH discovery against whatever toolchain
              # the project provides (and yields an honest "no compiler found"
              # when none does).
              #
              # Mechanism: a last-layer shadow copy, not a CPython rebuild.
              # fakeRootCommands runs in the image-root staging dir, so files
              # created under ./nix/store/<python>/... are tarred into the
              # customisation layer (ordered last) and override the python
              # layer's copies at container runtime; the dev-shell toolchain
              # and every python-dependent derivation stay fully cached. The
              # python layer's stale `_sysconfigdata*.pyc` are hash-based
              # (CHECKED_HASH), so the interpreter detects the changed source
              # and recompiles instead of serving the old values. Note
              # `enableFakechroot` can NOT do this: its layer tar excludes
              # ./nix/store. Deterministic (fixed sed over fixed input), so
              # digest reproducibility is preserved.
              fakeRootCommands = ''
                pylib=${python}/lib/python${python.pythonVersion}
                shadow=.$pylib
                mkdir -p "$shadow"
                cp "$pylib"/_sysconfigdata__*.py "$pylib"/_sysconfig_vars__*.json "$shadow/"
                cfg="$(basename "$pylib"/config-*)"
                mkdir -p "$shadow/$cfg"
                cp "$pylib/$cfg/Makefile" "$shadow/$cfg/"
                chmod -R u+w "$shadow"
                sed -i -E \
                  -e "s/'(CC|LINKCC|LDSHARED|BLDSHARED)': 'gcc(['[:space:]])/'\1': 'cc\2/" \
                  -e "s/'(CXX|LDCXXSHARED)': 'g\+\+(['[:space:]])/'\1': 'c++\2/" \
                  "$shadow"/_sysconfigdata__*.py
                sed -i -E \
                  -e 's/"(CC|LINKCC|LDSHARED|BLDSHARED)": "gcc(["[:space:]])/"\1": "cc\2/' \
                  -e 's/"(CXX|LDCXXSHARED)": "g\+\+(["[:space:]])/"\1": "c++\2/' \
                  "$shadow"/_sysconfig_vars__*.json
                sed -i -E \
                  -e 's/^(CC=[[:space:]]*)gcc$/\1cc/' \
                  -e 's/^(CXX=[[:space:]]*)g\+\+$/\1c++/' \
                  "$shadow/$cfg/Makefile"
              '';

              # Deterministic epoch timestamp keeps the digest reproducible.
              created = "1970-01-01T00:00:00Z";

              config = {
                Cmd = [ "${pkgs.bashInteractive}/bin/bash" ];
                WorkingDir = "/workspace";
                Env = [
                  # Declare PATH explicitly. buildLayeredImage symlinks every
                  # tool's bin into /bin but sets no PATH in the OCI config; a
                  # Debian base used to provide one. `podman run` masks this by
                  # injecting a default PATH, but the docker-compose +
                  # `devcontainer exec` path (and VS Code) does not, so the
                  # baked toolchain was off PATH there — breaking pre-commit's
                  # `language: system` ruff/typos hooks (`Executable not found`)
                  # during an in-container `git commit`. Refs #697, #698.
                  "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin"
                  "LANG=en_US.UTF-8"
                  "LANGUAGE=en_US:en"
                  "LC_ALL=en_US.UTF-8"
                  "LOCALE_ARCHIVE=${glibcLocalesEnUS}/lib/locale/locale-archive"
                  # Expose the Nix C++/compression runtime on the loader path
                  # for runtime-installed manylinux wheels (see manylinuxLibPath
                  # above). Required for the C-extension .so files the baked Nix
                  # CPython dlopens (numpy/scipy/pyjson5), which never traverse
                  # the /lib64 loader. Ungated image analogue of #698. #736.
                  "LD_LIBRARY_PATH=${manylinuxLibPath}"
                  "PYTHONUNBUFFERED=1"
                  "IN_CONTAINER=true"
                  # #545: the container is the trust boundary; bypass the uid-0
                  # check for `claude --dangerously-skip-permissions`.
                  "IS_SANDBOX=1"
                  "PREK_HOME=/opt/prek-cache"
                  "UV_PROJECT_ENVIRONMENT=/root/assets/workspace/.venv"
                  "VIRTUAL_ENV=/root/assets/workspace/.venv"
                  # Point npm's global prefix at the writable, on-PATH
                  # /usr/local (its bin/ is baked by the bootstrap layer) so
                  # `npm install -g` lands runnable CLIs on PATH. Refs #728.
                  "NPM_CONFIG_PREFIX=/usr/local"
                  "UV_PYTHON_DOWNLOADS=never"
                  "UV_PYTHON=${python}/bin/python3.14"
                  "BATS_LIB_PATH=${batsWithLibs pkgs}/share/bats"
                  "SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
                  "NIX_SSL_CERT_FILE=${pkgs.cacert}/etc/ssl/certs/ca-bundle.crt"
                  "HOME=/root"
                ];
                Labels = {
                  "org.opencontainers.image.title" = "vigOS development environment";
                  "org.opencontainers.image.source" = "https://github.com/vig-os/devkit";
                  "org.opencontainers.image.licenses" = "MIT";
                };
              };
            };

          # devkitImageEnv — vulnix scan target (T3.1, #637). A buildEnv
          # whose runtime closure equals the image's package set (imageTools),
          # so `vulnix --closure` sees exactly what ships in the image. The OCI
          # tarball itself is gzipped and exposes no scannable store references,
          # hence this dedicated env rather than scanning the image output.
          devkitImageEnv = pkgs.buildEnv {
            name = "devcontainer-image-env";
            paths = imageTools;
            ignoreCollisions = true;
          };

          # vulnix — pinned CVE scanner (#637) from the locked nixpkgs so the
          # nightly scan is reproducible rather than tracking a rolling channel.
          # The upstream-hardcoded 10 s connect/read timeout on the NVD feed
          # downloads dies on nvd.nist.gov's throttling stalls
          # (nix-community/vulnix#171); bump it to 60 s until upstream grows
          # retry/timeout options.
          vulnix = pkgs.vulnix.overrideAttrs (old: {
            postPatch = (old.postPatch or "") + ''
              substituteInPlace src/vulnix/nvd.py \
                --replace-fail "timeout=10" "timeout=60"
            '';
          });

          # nix-fast-build — the Tier-0 CI driver that evaluates and builds every
          # `checks.<system>` derivation in parallel with an eval cache (#779).
          # Exposed as a package (NOT devTools) so CI runs it reproducibly via
          # `nix run .#nix-fast-build` from the pinned nixpkgs, without baking a
          # CI-only tool into the dev-shell or the image closure. Refs #779.
          inherit (pkgs) nix-fast-build;
        };

        # ------------------------------------------------------------------
        # apps — `nix run .#install` bootstraps a consumer project;
        # `nix run .#services` boots the #795 local-services PoC.
        #
        # Wraps the host-level install.sh (the behavior SSoT: pulls the published
        # image and scaffolds a workspace) so consumers can run it straight from
        # the flake without a prior `curl | bash`. writeShellScriptBin (not
        # writeShellApplication) preserves install.sh's own shebang, `set` flags,
        # and ambient-PATH tool resolution (curl/git/docker) unchanged. Refs #777.
        # ------------------------------------------------------------------
        apps = {
          app-provision = flake-utils.lib.mkApp {
            drv = vigUtils;
            name = "gh-app-provision";
          };
          install = flake-utils.lib.mkApp {
            drv = pkgs.writeShellScriptBin "install" (builtins.readFile ./install.sh);
            name = "install";
          };
          services = flake-utils.lib.mkApp {
            drv = servicesPoC;
            name = "services";
          };
          default = self.apps.${system}.install;
        };
      }
    )
    // {
      # System-independent reusable outputs.
      lib = {
        inherit
          mkProjectShell
          mkProjectServices
          mkRustProject
          devTools
          ;
        # PATH-portable renders of the one hook-set definition (#883):
        # `runner` must match the committed .pre-commit-config.yaml,
        # `scaffold` the assets/workspace copy (tests/test_flake_hooks.py).
        hooksPortable = hooksModule.portable;
      };
      overlays.default = overlay;

      # ----------------------------------------------------------------------
      # nixosModules / homeManagerModules — install the shared toolchain as
      # importable NixOS or home-manager config.
      #
      # A consumer imports the module and flips one option to get exactly the
      # `devTools` set. The agent CLI from agentTools is a separate opt-in
      # (`agentCli.enable`, default off, #2076) so a machine's own `claude`
      # is never shadowed. The fast-mover overlay (uv/gh/claude-code/typst/
      # typstyle/tinymist from unstable) ensures the intended versions;
      # claude-code is unfree, so an opted-in consumer must allow it
      # (documented in docs/NIX.md). Refs #777.
      # ----------------------------------------------------------------------
      nixosModules.default =
        {
          config,
          lib,
          pkgs,
          ...
        }:
        {
          options.programs.vigos-devtools = {
            enable = lib.mkEnableOption "the vigOS devcontainer toolchain (devTools)";
            agentCli.enable = lib.mkEnableOption "devkit's pinned agent CLI (claude-code); shadows any machine `claude`";
          };
          config =
            let
              cfg = config.programs.vigos-devtools;
            in
            lib.mkIf cfg.enable (
              lib.mkMerge [
                {
                  nixpkgs.overlays = [ overlay ];
                  environment.systemPackages = devTools pkgs;
                }
                (lib.mkIf cfg.agentCli.enable {
                  environment.systemPackages = agentTools pkgs;
                  # Nix owns this claude's updates; the native self-updater stays off.
                  environment.sessionVariables.DISABLE_AUTOUPDATER = lib.mkDefault "1";
                })
              ]
            );
        };

      # ----------------------------------------------------------------------
      # vigos.* home modules (#818) - the terminal home environment as
      # per-concern home-manager modules (ADR-home-environment-modules).
      # Exported as PATHS, not imported functions: the module system dedups
      # path imports, so importing the `default` umbrella plus an individual
      # module never double-declares options. The legacy
      # `programs.vigos-devtools.enable` is shimmed in packages.nix
      # (mkRenamedOptionModule, one release - docs/NIX.md policy).
      # `homeModules` is the newer-convention alias of the same set.
      # ----------------------------------------------------------------------
      homeManagerModules = {
        default = ./nix/home/default.nix;
        packages = ./nix/home/packages.nix;
        shell = ./nix/home/shell.nix;
        multiplexer = ./nix/home/multiplexer.nix;
        cli = ./nix/home/cli.nix;
        direnv = ./nix/home/direnv.nix;
        git = ./nix/home/git.nix;
        claude = ./nix/home/claude.nix;
        sesh = ./nix/home/sesh.nix;
        ghdash = ./nix/home/ghdash.nix;
        editor = ./nix/home/editor.nix;
      };
      homeModules = self.homeManagerModules;

      # The ci matrix plus `demo` — onboarding sugar built from the same
      # modules (full profile, synthetic user). Refs #827.
      homeConfigurations = ciHomeConfigurations // {
        demo = home-manager.lib.homeManagerConfiguration {
          pkgs = mkHomePkgs "x86_64-linux";
          modules = [
            ./nix/home/default.nix
            {
              home = {
                username = "demo";
                homeDirectory = "/home/demo";
                stateVersion = "26.05";
              };
            }
            hmProfiles.full
          ];
        };
      };

      # ----------------------------------------------------------------------
      # ci-hm-unstable — eval-only guard for the exported homeManagerModules
      # on home-manager master + nixos-unstable (#1589). The vigos.* modules
      # are exported as paths and evaluated against whatever nixpkgs and
      # home-manager a consumer supplies; a production consumer wires the full
      # set through the NixOS-module tier (`home-manager.users.<name>`, the
      # first-class platform row) on exactly this branch pair, so the whole
      # option surface must keep evaluating there. Never built: the blocking
      # gate is an eval of its toplevel drvPath (tests/test_flake_checks.py),
      # and the update-nixpkgs-unstable cron keeps both inputs fresh so a
      # master-side break surfaces in that weekly PR, before a consumer lock
      # bump discovers it downstream.
      # ----------------------------------------------------------------------
      nixosConfigurations.ci-hm-unstable = nixpkgs-unstable.lib.nixosSystem {
        modules = [
          home-manager-unstable.nixosModules.home-manager
          {
            # Throwaway eval-only host: just enough machine for the module
            # system to close over. allowUnfree covers claude-code; vig-utils
            # rides its overlay — the same wiring mkHomePkgs gives the stable
            # matrix. The fast-mover overlay is deliberately absent: the base
            # here IS the fast branch.
            nixpkgs = {
              hostPlatform = "x86_64-linux";
              config.allowUnfree = true;
              overlays = [ vigUtilsOverlay ];
            };
            boot.loader.grub.enable = false;
            fileSystems."/" = {
              device = "none";
              fsType = "tmpfs";
            };
            system.stateVersion = "26.05";
            users.users.ci = {
              isNormalUser = true;
              home = "/home/ci";
            };
            home-manager = {
              useGlobalPkgs = true;
              users.ci = {
                imports = [
                  ./nix/home/default.nix
                  hmProfiles.full
                ];
                home.stateVersion = "26.05";
              };
            };
          }
        ];
      };

      templates = {
        # `nix flake init -t github:vig-os/devcontainer#personal` scaffolds a
        # ~40-line personal flake importing the vigos.* modules. NOT in the
        # deadnix/statix scope: like the workspace scaffold, the template keeps
        # idiomatic possibly-unused args. Refs #827.
        personal = {
          path = ./templates/personal;
          description = "Personal home-manager flake importing the vigOS home modules";
        };

        # `nix flake init -t github:vig-os/devcontainer#python` restores an opt-in
        # Python package layout (pyproject + src/ + pytest) onto the now
        # language-neutral scaffold (#929). `nix flake init -t` does no token
        # substitution, so the template uses a concrete `example_pkg` the user
        # renames (see templates/python/README.md). Refs #930.
        python = {
          path = ./templates/python;
          description = "Opt-in Python project starter (pyproject + src/ + pytest)";
        };

        # `nix flake init -t github:vig-os/devkit#rust` is the Rust pack's entry
        # point (#1496, L7): a crate that passes mkRustProject's whole check
        # suite as shipped (tests/test_rust_scaffold.py builds it). Run it
        # BEFORE install.sh: the scaffold then detects Cargo.toml and seeds the
        # mkRustProject flake.nix, the cargo justfile.project and the base
        # rustfmt/clippy/deny configs. Same no-substitution rule as #python, so
        # the crate is named `example` (see templates/rust/README.md).
        rust = {
          path = ./templates/rust;
          description = "Rust crate starter for the vigOS Rust pack (Cargo.toml + lockfile + lib/bin + tests)";
        };
      };
    };
}
