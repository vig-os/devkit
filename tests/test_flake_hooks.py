"""Fidelity gate for the flake-defined pre-commit hook set (issue #883).

``nix/hooks.nix`` is the single definition of the pre-commit hook set. It
renders three artifacts:

1. the sandbox-pure ``checks.pre-commit`` gate (git-hooks.nix + prek),
2. the PATH-portable runner config — the committed ``.pre-commit-config.yaml``,
3. the scaffold template copy (``assets/workspace/.pre-commit-config.yaml``).

The committed YAML files stay committed (PATH-portable, no store-path churn —
see docs/NIX.md), so this module is the drift gate: it evaluates the portable
render from the flake (``nix eval .#lib.hooksPortable``) and asserts it is
data-identical to the committed files — every hook id, args, files, excludes
and stages. Any hand edit to either YAML that is not mirrored in
``nix/hooks.nix`` (or vice versa) fails CI here.

It also covers the consumer surface: ``mkProjectShell``'s ``hooks`` /
``hooksExcludes`` arguments (per-hook toggle/override, custom hooks, global
excludes) and the zero-hooks-arg parity guarantee (no generation side effects
unless a consumer opts in), including the stage-gated commit-message /
agent-identity hooks and the commit-policy knobs that steer them (#1434).

Refs: #883, #1434, #1633
"""

from __future__ import annotations

import functools
import json
import re
import shlex
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest
import yaml

from .nix_helpers import REPO_ROOT
from .nix_helpers import nix_env as _nix_env

ROOT_CONFIG = REPO_ROOT / ".pre-commit-config.yaml"
SCAFFOLD_CONFIG = REPO_ROOT / "assets" / "workspace" / ".pre-commit-config.yaml"

pytestmark = pytest.mark.skipif(
    shutil.which("nix") is None,
    reason="nix is not installed; flake hook fidelity tests require Nix",
)


def _run_nix(args: list[str], timeout: int = 600) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["nix", *args],
        capture_output=True,
        text=True,
        env=_nix_env(),
        timeout=timeout,
        cwd=REPO_ROOT,
    )


# The only top-level keys the flake render emits. Anything else in a
# committed YAML (e.g. a hand-added ``fail_fast: true``) is drift the
# per-hook comparison would silently miss, so _normalize surfaces it.
KNOWN_TOP_LEVEL_KEYS = frozenset({"exclude", "default_language_version", "repos"})


def _normalize(config: dict[str, Any]) -> dict[str, Any]:
    """Flatten a pre-commit config into comparable, order-independent data.

    Returns ``{"exclude", "default_language_version", "unexpected_top_level",
    "hooks"}`` where ``hooks`` maps each hook id to its full dict (plus the
    owning ``repo`` and ``rev``), so repo-block grouping and ordering
    differences between the committed YAML and the flake render never mask
    (or fake) a real drift, and ``unexpected_top_level`` lists any top-level
    key outside the rendered schema.
    """
    hooks: dict[str, Any] = {}
    for repo_block in config.get("repos", []):
        for hook in repo_block.get("hooks", []):
            entry = dict(hook)
            entry["repo"] = repo_block["repo"]
            if "rev" in repo_block:
                entry["rev"] = repo_block["rev"]
            hook_id = entry.pop("id")
            assert hook_id not in hooks, f"duplicate hook id: {hook_id}"
            hooks[hook_id] = entry
    return {
        "exclude": config.get("exclude"),
        "default_language_version": config.get("default_language_version"),
        "unexpected_top_level": sorted(set(config) - KNOWN_TOP_LEVEL_KEYS),
        "hooks": hooks,
    }


def _branch_hook(config: dict[str, Any]) -> dict[str, Any]:
    """The validate-branch-name hook entry (#1760).

    The branch-name rule lives in ONE place, vig-utils' ``validate-branch-name``;
    every render (committed YAMLs, flake consumer surface) only carries its
    argv, so the knob tests below assert on ``args`` and prove semantics by
    feeding that argv to the validator itself (``_branch_accepts``).
    """
    return _normalize(config)["hooks"]["validate-branch-name"]


def _branch_args(config: dict[str, Any]) -> dict[str, str]:
    """``{flag: value}`` from the hook's ``--flag=value`` argv."""
    return dict(arg.partition("=")[::2] for arg in _branch_hook(config)["args"])


def _branch_accepts(config: dict[str, Any], branch: str) -> bool:
    """True if the hook's rendered argv admits ``branch`` (runs the validator)."""
    from vig_utils.validate_branch_name import main as validate_branch_name

    return (
        validate_branch_name([*_branch_hook(config)["args"], f"--branch={branch}"]) == 0
    )


def _diff_hooks(rendered: dict[str, Any], committed: dict[str, Any]) -> str:
    """Human-readable normalized diff (empty string == no drift)."""
    lines: list[str] = []
    for key in ("exclude", "default_language_version", "unexpected_top_level"):
        if rendered[key] != committed[key]:
            lines.append(
                f"{key}: rendered={rendered[key]!r} committed={committed[key]!r}"
            )
    all_ids = sorted(set(rendered["hooks"]) | set(committed["hooks"]))
    for hook_id in all_ids:
        r = rendered["hooks"].get(hook_id)
        c = committed["hooks"].get(hook_id)
        if r == c:
            continue
        if r is None:
            lines.append(f"{hook_id}: only in committed YAML: {c!r}")
        elif c is None:
            lines.append(f"{hook_id}: only in flake render: {r!r}")
        else:
            for field in sorted(set(r) | set(c)):
                if r.get(field) != c.get(field):
                    lines.append(
                        f"{hook_id}.{field}: rendered={r.get(field)!r} committed={c.get(field)!r}"
                    )
    return "\n".join(lines)


@pytest.fixture(scope="module")
def rendered_portable() -> dict[str, Any]:
    """The PATH-portable render of the hook set, straight from the flake."""
    result = _run_nix(["eval", "--json", ".#lib.hooksPortable"])
    assert result.returncode == 0, (
        "nix eval .#lib.hooksPortable failed (is nix/hooks.nix wired into the flake?):\n"
        + result.stderr
    )
    return json.loads(result.stdout)


class TestPortableRenderFidelity:
    """The one Nix definition renders exactly the committed YAML artifacts."""

    def test_normalize_flags_unexpected_top_level_keys(self) -> None:
        """A hand-added top-level key (e.g. fail_fast) cannot pass unnoticed."""
        sneaky = {"repos": [], "fail_fast": True}
        clean = {"repos": []}
        assert _normalize(sneaky)["unexpected_top_level"] == ["fail_fast"]
        assert _diff_hooks(_normalize(clean), _normalize(sneaky)) != ""

    def test_runner_render_matches_committed_config(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Zero normalized diff between the flake render and the root YAML."""
        committed = _normalize(yaml.safe_load(ROOT_CONFIG.read_text()))
        rendered = _normalize(rendered_portable["runner"])
        diff = _diff_hooks(rendered, committed)
        assert diff == "", (
            f"nix/hooks.nix drifted from .pre-commit-config.yaml:\n{diff}"
        )

    def test_scaffold_render_matches_scaffold_config(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Zero normalized diff between the flake render and the scaffold copy."""
        committed = _normalize(yaml.safe_load(SCAFFOLD_CONFIG.read_text()))
        rendered = _normalize(rendered_portable["scaffold"])
        diff = _diff_hooks(rendered, committed)
        assert diff == "", (
            "nix/hooks.nix (scaffold profile) drifted from "
            f"assets/workspace/.pre-commit-config.yaml:\n{diff}"
        )

    def test_scaffold_render_is_subset_of_runner(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Every scaffold hook is the identical runner hook (one definition)."""
        runner = _normalize(rendered_portable["runner"])["hooks"]
        scaffold = _normalize(rendered_portable["scaffold"])["hooks"]
        for hook_id, hook in scaffold.items():
            assert hook == runner.get(hook_id), (
                f"scaffold hook {hook_id} diverges from runner"
            )

    def test_pymarkdown_is_a_system_hook(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """pymarkdown resolves from the flake toolchain, not an upstream repo (#1170).

        Packaging ``pymarkdownlnt`` in the flake (nix/pymarkdown.nix) retires the
        one runner-only remote-repo residual: the committed runner + scaffold
        render it as a ``language: system`` local hook on PATH, same ``fix`` args
        and excludes as before, with no pinned ``rev``.
        """
        for profile in ("runner", "scaffold"):
            hook = _normalize(rendered_portable[profile])["hooks"]["pymarkdown"]
            assert hook["repo"] == "local", profile
            assert hook.get("language") == "system", profile
            assert hook.get("entry") == "pymarkdown", profile
            assert hook.get("args") == ["-c", ".pymarkdown", "fix"], profile
            assert "rev" not in hook, profile


class TestTyposRunsOnlyAtPreCommit:
    """typos lints source, never the commit-message buffer (#1489).

    With no ``stages:`` a pre-commit hook runs at EVERY stage, and typos has
    ``pass_filenames: true``, so the commit-msg round hands it
    ``COMMIT_EDITMSG``. typos reads short letter runs inside abbreviated git
    SHAs as misspelled words, and ``git rebase --continue`` writes the rebase
    todo into that buffer as comment lines::

        #    pick <sha> # docs(release): document the re-approval

    so the commit is refused over a *comment* that never enters the message.
    The natural workarounds are editing git's own todo or ``--no-verify``,
    which this repo forbids.

    Pinning ``pre-commit`` costs no coverage — ``prek run --all-files`` and the
    CI lane both run that stage — and it must hold on every surface: the trap
    shipped to every scaffolded consumer too (``scaffold = true``).
    """

    def test_portable_renders_pin_the_pre_commit_stage(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        for profile in ("runner", "scaffold"):
            hook = _normalize(rendered_portable[profile])["hooks"]["typos"]
            assert hook.get("stages") == ["pre-commit"], (
                f"{profile}: typos runs at every stage, so the commit-msg round "
                "lints COMMIT_EDITMSG (#1489)"
            )

    def test_consumer_surface_pins_the_pre_commit_stage(self) -> None:
        """Direnv consumers install real git hooks from this render."""
        for name, config in _consumer_config_set().items():
            hooks = _normalize(config)["hooks"]
            if "typos" not in hooks:
                continue  # the customized shell disables it on purpose
            assert hooks["typos"].get("stages") == ["pre-commit"], name


class TestUnfilteredLocalHooksPinTheirStage:
    """The remaining stage-less local hooks run once, at pre-commit (#1491).

    Split out of #1489, which fixed the one hook of this group that actually
    broke a commit. ``sync-manifest`` and ``check-agent-identity`` carry neither
    ``stages:`` nor a file filter, so each commit pays for three invocations of
    a ``uv run`` entry point where one is meant.

    For ``check-agent-identity`` the pin also reconciles a real disagreement
    between surfaces: the consumer fragment has always run at pre-commit only
    (git-hooks.nix defaults it there), while the yaml fragment behind both
    committed configs ran at every stage. The message stages are genuinely not
    wanted — git exports ``GIT_AUTHOR_NAME``/``GIT_AUTHOR_EMAIL`` to all three
    stages of an ordinary commit with identical values, including under an
    ``--author=`` override, so the hook sees the same identity at pre-commit
    that it saw at commit-msg. The one path where only the message stages fire
    is ``git merge``, and there git exports no author at all: the hook falls
    back to ``git config user.*``, the persistent identity that already fails
    the next ordinary commit at pre-commit.
    """

    def test_runner_render_pins_the_stage(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """sync-manifest is runner-only — a repo generator for this repo."""
        hook = _normalize(rendered_portable["runner"])["hooks"]["sync-manifest"]
        assert hook.get("stages") == ["pre-commit"], (
            "sync-manifest runs at every stage, so each commit re-runs the "
            "manifest generator three times (#1491)"
        )

    def test_portable_renders_pin_the_agent_identity_stage(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        for profile in ("runner", "scaffold"):
            hook = _normalize(rendered_portable[profile])["hooks"][
                "check-agent-identity"
            ]
            assert hook.get("stages") == ["pre-commit"], (
                f"{profile}: check-agent-identity guards the author, not the "
                "message, and its consumer fragment runs at pre-commit only "
                "(#1491)"
            )

    def test_consumer_surface_pins_the_agent_identity_stage(self) -> None:
        """The surface the yaml fragments are being reconciled against."""
        for name, config in _consumer_config_set().items():
            hooks = _normalize(config)["hooks"]
            if "check-agent-identity" not in hooks:
                continue  # the customized shell disables it on purpose
            assert hooks["check-agent-identity"].get("stages") == ["pre-commit"], name


class TestUnreleasedChangelogTypoGate:
    """The Unreleased typo gate is devkit-only, filtered and stage-pinned (#1534).

    Devkit's CHANGELOG.md is synced into the scaffold and git-tracked by every
    devcontainer-mode consumer, whose ``.typos.toml`` is seeded once and never
    overwritten — so a token that needs a *newer* allowlist entry than the seed
    breaks that consumer's upgrade at the commit step (#1529), and a released
    entry can never be edited to fix it. The gate lints only the ``## Unreleased``
    section, with no allowlist, before the text can reach a release.

    Runner-only and NOT scaffolded: it guards devkit's own changelog (a consumer's
    changelog is synced nowhere), and the entry is a ``uv run`` script from this
    repo. Filtered to CHANGELOG.md and pinned to pre-commit so an ordinary commit
    pays nothing for it (#1491).
    """

    HOOK_ID = "check-unreleased-typos"

    def test_runner_render_carries_the_gate(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        hook = _normalize(rendered_portable["runner"])["hooks"][self.HOOK_ID]
        assert hook["repo"] == "local"
        assert hook["entry"] == "uv run python scripts/check_unreleased_typos.py"
        assert hook["language"] == "system"
        assert hook["files"] == r"^CHANGELOG\.md$"
        assert hook["pass_filenames"] is False
        assert hook["stages"] == ["pre-commit"]

    def test_the_gate_is_not_scaffolded(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        assert self.HOOK_ID not in _normalize(rendered_portable["scaffold"])["hooks"]


class TestCheckJsonExcludesJsoncBanners:
    """check-json skips the `//`-bannered JSONC scaffold files (#1053).

    The three JSONC scaffold files carry a `//` provenance banner (#1053) that
    VS Code and the devcontainer CLI accept but check-json's strict parser
    rejects. nix/hooks.nix excludes them from every check-json surface; both
    committed YAMLs must carry the rendered exclude.
    """

    def test_runner_and_scaffold_exclude_the_jsonc_paths(self) -> None:
        for cfg in (ROOT_CONFIG, SCAFFOLD_CONFIG):
            hooks = _normalize(yaml.safe_load(cfg.read_text()))["hooks"]
            exclude = hooks["check-json"].get("exclude", "")
            assert ".devcontainer/devcontainer\\.json" in exclude, cfg
            assert ".vscode/settings\\.json" in exclude, cfg
            assert "code-workspace" in exclude, cfg

    def test_strict_json_is_still_checked(self) -> None:
        """renovate.json and friends stay under strict check-json (no exclude)."""
        for cfg in (ROOT_CONFIG, SCAFFOLD_CONFIG):
            hooks = _normalize(yaml.safe_load(cfg.read_text()))["hooks"]
            exclude = hooks["check-json"].get("exclude", "")
            assert "renovate" not in exclude, cfg


class TestCheckAddedLargeFilesExcludesScaffoldChangelog:
    """check-added-large-files excludes the scaffold-rendered CHANGELOG.md (#1801).

    The scaffold renders devkit's own CHANGELOG.md into
    ``.devcontainer/CHANGELOG.md`` (528 KB+ on dev); a fresh consumer's first
    commit ADDS that file, which ``check-added-large-files``' 500 KB default
    rejects. The exclude lives in the one shared ``yaml`` (not a scaffold-only
    override, unlike ``check-json`` above which genuinely differs by surface):
    devkit's own repo has no ``.devcontainer/`` directory at all, so the
    identical exclude on the runner render matches nothing there and is an
    inert no-op — one render, both committed YAMLs.
    """

    def test_runner_and_scaffold_exclude_the_rendered_changelog(self) -> None:
        for cfg in (ROOT_CONFIG, SCAFFOLD_CONFIG):
            hooks = _normalize(yaml.safe_load(cfg.read_text()))["hooks"]
            exclude = hooks["check-added-large-files"].get("exclude", "")
            assert re.search(r"\.devcontainer/CHANGELOG\\?\.md", exclude), cfg


class TestCommitMsgHookContract:
    """The commit-message validator's shipped argv (Refs #1019).

    Scope vocabulary is deliberately *not* an allowlist: the standard
    (``docs/COMMIT_MESSAGE_STANDARD.md``) defines a scope as free-form
    "alphanumeric and hyphens only", which the validator's subject regex
    already enforces. Pinning ``--scopes`` here re-introduces the drift that
    rejected ~49% of the scopes actually in use, and would break the bots the
    moment Renovate learns a new ecosystem.
    """

    def test_validate_commit_msg_pins_no_scope_allowlist(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        args = _normalize(rendered_portable["runner"])["hooks"]["validate-commit-msg"][
            "args"
        ]
        assert "--scopes" not in args, (
            "validate-commit-msg pins a --scopes allowlist; scope is free-form "
            "per docs/COMMIT_MESSAGE_STANDARD.md (Refs #1019)"
        )

    def test_validate_commit_msg_still_enforces_types_and_refs(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Dropping the scope allowlist must not weaken the rest of the rule."""
        args = _normalize(rendered_portable["runner"])["hooks"]["validate-commit-msg"][
            "args"
        ]
        assert "--types" in args
        assert "--refs-optional-types" in args
        assert "--blocked-patterns" in args

    def test_commit_msg_hooks_are_scaffolded(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Consumers get the commit-msg stage they are already wired to run.

        The scaffolded ``.githooks/commit-msg`` shells out to
        ``prek run --hook-stage commit-msg``; without these hooks in the
        consumer render that shim is a no-op, and every scaffolded repo ships
        a COMMIT_MESSAGE_STANDARD.md it cannot enforce. Refs #1019.

        ``prepare-commit-msg-strip-trailers`` is scaffolded alongside it on
        purpose: it strips agent trailers *before* the validator's blocklist
        gate sees them. Shipping the validator alone would turn an
        auto-repaired commit into a hard failure in consumer repos.
        """
        scaffold = _normalize(rendered_portable["scaffold"])["hooks"]
        assert "validate-commit-msg" in scaffold
        assert "prepare-commit-msg-strip-trailers" in scaffold
        assert scaffold["validate-commit-msg"]["stages"] == ["commit-msg"]

    def test_agent_identity_hook_is_scaffolded(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Consumers guard the commit *author*, not only the message. Refs #1031.

        ``check-agent-identity`` is the only hook of the #163 pipeline that
        catches ``git commit --author="Claude <...>"``; the two commit-msg
        hooks scaffolded in #1026 guard the message text alone. Without this
        hook in the consumer render, a scaffolded repo rejects an
        AI-attributed *message* while accepting an AI-authored *commit* — the
        exact false guarantee its COMMIT_MESSAGE_STANDARD.md promises against.
        """
        scaffold = _normalize(rendered_portable["scaffold"])["hooks"]
        assert "check-agent-identity" in scaffold


@functools.cache
def _consumer_config_set() -> dict[str, dict[str, Any]]:
    """Build every consumer hook config in ONE nix build (#1417).

    The customized, gitleaks-enabled, trunk-workflow, branch-types and
    commit-policy consumer shells are independent ``mkProjectShell`` calls
    whose ``hooksConfigFile`` outputs are collected into a single ``linkFarm``,
    so the suite pays one build instead of one per shell. Cached for the whole
    pytest run.

    ``pkgs`` is deliberately un-overlaid: the generated config must render from
    a plain nixpkgs, so the commit-message hooks' vig-utils entries (#1434)
    resolve through ``nix/vig-utils.nix`` rather than requiring the consumer to
    have applied ``overlays.default`` first.
    """
    expr = f"""
    let
      flake = builtins.getFlake "path:{REPO_ROOT}";
      system = builtins.currentSystem;
      pkgs = import flake.inputs.nixpkgs {{ inherit system; }};
      customized = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{
          typos.enable = false;
          detect-private-keys.excludes = [ "worker/src/index\\\\.ts" ];
          my-data-check = {{
            enable = true;
            name = "my-data-check";
            entry = "./scripts/check-dat.sh";
            files = "\\\\.dat$";
            language = "system";
          }};
        }};
        hooksExcludes = [ "^data/stopping/" ];
      }};
      gitleaks = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{
          gitleaks.enable = true;
        }};
      }};
      trunk = flake.lib.mkProjectShell {{
        inherit pkgs;
        workflow = "trunk";
        hooks = {{ }};
      }};
      branchtypes = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{ }};
        branchTypes = [ "feature" "bugfix" "hotfix" "release" "docs" "test" "refactor" "record" ];
      }};
      branchtypes-trunk = flake.lib.mkProjectShell {{
        inherit pkgs;
        workflow = "trunk";
        hooks = {{ }};
        branchTypes = [ "feature" "bugfix" "record" ];
      }};
      commitpolicy = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{ }};
        commitTypes = [
          "feat" "fix" "docs" "chore" "refactor" "perf" "test" "ci" "build"
          "revert" "style" "record"
        ];
        refsPolicy = "optional";
      }};
      refsrequired = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{ }};
        refsPolicy = "required";
      }};
      refsoptionaltypes = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{ }};
        commitTypes = [
          "feat" "fix" "docs" "chore" "refactor" "perf" "test" "ci" "build"
          "revert" "style" "record"
        ];
        refsPolicy = "required";
        refsOptionalTypes = [ "chore" "record" ];
      }};
    in
    pkgs.linkFarm "consumer-hook-configs" [
      {{ name = "customized"; path = customized.hooksConfigFile; }}
      {{ name = "gitleaks"; path = gitleaks.hooksConfigFile; }}
      {{ name = "trunk"; path = trunk.hooksConfigFile; }}
      {{ name = "branchtypes"; path = branchtypes.hooksConfigFile; }}
      {{ name = "branchtypes-trunk"; path = branchtypes-trunk.hooksConfigFile; }}
      {{ name = "commitpolicy"; path = commitpolicy.hooksConfigFile; }}
      {{ name = "refsrequired"; path = refsrequired.hooksConfigFile; }}
      {{ name = "refsoptionaltypes"; path = refsoptionaltypes.hooksConfigFile; }}
    ]
    """
    result = _run_nix(
        ["build", "--impure", "--no-link", "--print-out-paths", "--expr", expr],
        timeout=1800,
    )
    assert result.returncode == 0, (
        "building the consumer hook configs failed:\n" + result.stderr
    )
    root = Path(result.stdout.strip())
    # The generated files are JSON preceded by "# …" comment lines; YAML is
    # a JSON superset that treats them as comments, so parse with yaml.
    return {
        name: yaml.safe_load((root / name).read_text())
        for name in (
            "customized",
            "gitleaks",
            "trunk",
            "branchtypes",
            "branchtypes-trunk",
            "commitpolicy",
            "refsrequired",
            "refsoptionaltypes",
        )
    }


@pytest.fixture(scope="module")
def consumer_config() -> dict[str, Any]:
    """The generated config for a customized consumer shell."""
    return _consumer_config_set()["customized"]


@pytest.fixture(scope="module")
def gitleaks_enabled_config() -> dict[str, Any]:
    """Generated config for a consumer that opts into the gitleaks hook (#1172)."""
    return _consumer_config_set()["gitleaks"]


class TestGitleaksOptInHook:
    """gitleaks is an opt-in, default-disabled consumer hook (#1172).

    It carries no runner/scaffold render and no sandbox-gate profile (devkit's
    own lanes never run it — there is no repo-root ``.gitleaks.toml`` tuning),
    and it stays off the consumer surface until a consumer sets
    ``gitleaks.enable = true``.
    """

    def test_gitleaks_absent_from_runner_render(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """devkit's own committed .pre-commit-config.yaml never runs gitleaks."""
        assert "gitleaks" not in _normalize(rendered_portable["runner"])["hooks"]

    def test_gitleaks_absent_from_scaffold_render(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """The scaffolded consumer config does not ship gitleaks."""
        assert "gitleaks" not in _normalize(rendered_portable["scaffold"])["hooks"]

    def test_gitleaks_disabled_by_default_on_consumer_surface(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """A consumer that does not opt in gets no gitleaks hook."""
        assert "gitleaks" not in _normalize(consumer_config)["hooks"]

    def test_gitleaks_rendered_when_enabled(
        self, gitleaks_enabled_config: dict[str, Any]
    ) -> None:
        """Opting in renders gitleaks with the v8.19+ pre-commit invocation."""
        hooks = _normalize(gitleaks_enabled_config)["hooks"]
        assert "gitleaks" in hooks, "gitleaks.enable = true did not render the hook"
        entry = hooks["gitleaks"]["entry"]
        assert "gitleaks git --pre-commit --staged --redact --verbose" in entry
        assert hooks["gitleaks"]["language"] == "system"
        assert hooks["gitleaks"]["pass_filenames"] is False


@pytest.fixture(scope="module")
def trunk_consumer_config() -> dict[str, Any]:
    """Generated config for a trunk-workflow consumer (#1224).

    A ``DEVKIT_WORKFLOW=trunk`` workspace has no long-lived ``dev`` branch, so
    the flake-generated branch guard must run with ``--workflow=trunk`` — exactly
    what ``render_branch_guard_model`` does to the scaffolded YAML. Mirrors the
    ``consumer_config`` fixture but threads ``workflow = "trunk"`` (built in
    the same single derivation set, #1417).
    """
    return _consumer_config_set()["trunk"]


class TestWorkflowModelBranchGuard:
    """The flake-generated branch guard follows DEVKIT_WORKFLOW (#1224).

    The scaffolded ``.pre-commit-config.yaml`` is workflow-model-aware
    (``render_branch_guard_model`` renders ``--workflow``), but a direnv
    consumer on flake-generated hooks (#1167) gets its guard from
    ``mkProjectShell``. Passing ``workflow`` makes that generated guard mirror
    the scaffold render, so the two artifacts can no longer disagree.
    """

    def test_gitflow_consumer_allows_dev(self, consumer_config: dict[str, Any]) -> None:
        """The default (gitflow) consumer admits the long-lived dev branch."""
        assert _branch_args(consumer_config)["--workflow"] == "gitflow"
        assert _branch_accepts(consumer_config, "main")
        assert _branch_accepts(consumer_config, "dev")

    def test_trunk_consumer_rejects_dev(
        self, trunk_consumer_config: dict[str, Any]
    ) -> None:
        """A trunk consumer has no dev branch to commit on; main stays allowed."""
        assert _branch_args(trunk_consumer_config)["--workflow"] == "trunk"
        assert _branch_accepts(trunk_consumer_config, "main")
        assert not _branch_accepts(trunk_consumer_config, "dev")

    def test_trunk_guard_differs_only_in_the_workflow_arg(
        self, consumer_config: dict[str, Any], trunk_consumer_config: dict[str, Any]
    ) -> None:
        """Trunk argv == gitflow argv with ``--workflow=trunk``, nothing else."""
        gitflow = _branch_args(consumer_config)
        trunk = _branch_args(trunk_consumer_config)
        assert trunk == {**gitflow, "--workflow": "trunk"}

    def test_invalid_workflow_is_rejected(self) -> None:
        """An unknown ``workflow`` value is refused loudly at eval time."""
        expr = f"""
        let
          flake = builtins.getFlake "path:{REPO_ROOT}";
          system = builtins.currentSystem;
          pkgs = import flake.inputs.nixpkgs {{ inherit system; }};
        in
        (flake.lib.mkProjectShell {{
          inherit pkgs;
          workflow = "bogus";
          hooks = {{ }};
        }}).drvPath
        """
        result = _run_nix(["eval", "--impure", "--raw", "--expr", expr])
        assert result.returncode != 0
        assert "workflow" in result.stderr


class TestBranchNameHook:
    """One branch-name rule, called by every enforcement point (#1760).

    The pre-#1760 guard was pre-commit-hooks' ``no-commit-to-branch`` with a
    negative-lookahead regex, a second hand-kept rendering of the rule CI
    spelled as a bash alternation — and the two disagreed on shape
    (``release/X.Y.Z``). Every render now runs vig-utils'
    ``validate-branch-name``; the shapes live only in the validator.
    """

    ACCEPTED = (
        "main",
        "dev",
        "chore/sync-main-to-dev",
        "feature/1760-validate-branch-name",
        "worktree/1760",
        # Renovate's tool-owned namespace (#1433): free-form names.
        "renovate/lock-file-maintenance",
        "renovate/github-actions-(minor-and-patch)",
        # Release-train branches — the shape the old local regex rejected.
        "release/1.18.0",
    )
    REJECTED = ("renovated/x", "random-branch", "feature/no-issue", "master")

    @pytest.mark.parametrize("render", ["runner", "scaffold"])
    def test_portable_renders_run_the_validator(
        self, rendered_portable: dict[str, Any], render: str
    ) -> None:
        hooks = _normalize(rendered_portable[render])["hooks"]
        assert "no-commit-to-branch" not in hooks
        hook = hooks["validate-branch-name"]
        assert hook["repo"] == "local"
        assert hook["entry"] == "uv run validate-branch-name"
        assert hook["language"] == "system"
        assert hook["always_run"] is True
        assert hook["pass_filenames"] is False
        assert hook["stages"] == ["pre-commit"]

    def test_portable_render_ships_the_stock_argv(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """The committed YAMLs carry the unset-knob default, gitflow."""
        assert _branch_args(rendered_portable["runner"]) == {
            "--types": "feature,bugfix,hotfix,release,docs,test,refactor",
            "--issueless-types": "chore",
            "--workflow": "gitflow",
        }

    def test_validator_defaults_are_the_hooks_nix_defaults(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Devkit's own CI step passes no type sets and relies on this equality."""
        from vig_utils.validate_branch_name import (
            DEFAULT_BRANCH_TYPES,
            DEFAULT_ISSUELESS_TYPES,
        )

        args = _branch_args(rendered_portable["runner"])
        assert args["--types"] == ",".join(DEFAULT_BRANCH_TYPES)
        assert args["--issueless-types"] == ",".join(DEFAULT_ISSUELESS_TYPES)

    def test_stock_argv_semantics(self, rendered_portable: dict[str, Any]) -> None:
        for branch in self.ACCEPTED:
            assert _branch_accepts(rendered_portable["runner"], branch), branch
        for branch in self.REJECTED:
            assert not _branch_accepts(rendered_portable["runner"], branch), branch

    def test_consumer_surface_matches_the_portable_argv(
        self, consumer_config: dict[str, Any], rendered_portable: dict[str, Any]
    ) -> None:
        """Unset knobs: the generated guard carries the committed argv exactly."""
        assert (
            _branch_hook(consumer_config)["args"]
            == _branch_hook(rendered_portable["runner"])["args"]
        )

    def test_consumer_entry_resolves_the_pinned_vig_utils(
        self, consumer_config: dict[str, Any]
    ) -> None:
        hook = _branch_hook(consumer_config)
        assert hook["entry"].startswith("/nix/store/")
        assert hook["entry"].endswith("/bin/validate-branch-name")
        assert hook["always_run"] is True
        assert hook["pass_filenames"] is False
        assert hook["stages"] == ["pre-commit"]
        assert "no-commit-to-branch" not in _normalize(consumer_config)["hooks"]


@pytest.fixture(scope="module")
def branch_types_config() -> dict[str, Any]:
    """Generated config for a consumer passing a custom ``branchTypes`` (#1432)."""
    return _consumer_config_set()["branchtypes"]


@pytest.fixture(scope="module")
def branch_types_trunk_config() -> dict[str, Any]:
    """Custom ``branchTypes`` composed with ``workflow = "trunk"`` (#1432)."""
    return _consumer_config_set()["branchtypes-trunk"]


class TestBranchTypesKnob:
    """mkProjectShell's ``branchTypes`` argument (#1432).

    ``DEVKIT_BRANCH_TYPES`` steers the issue-numbered alternation of the
    branch guard. The scaffolded YAML render is covered in bats; here the
    flake-generated consumer surface must follow the same set — the template
    flake.nix reads the key from ``.vig-os`` and forwards it, mirroring the
    #1224 ``workflow`` threading. Null (the default) keeps the stock
    alternation byte-identical, so the drift gate and the zero-hooks parity
    stay green.
    """

    STOCK_TYPES = "feature,bugfix,hotfix,release,docs,test,refactor"

    def test_custom_types_render_into_the_types_arg(
        self, branch_types_config: dict[str, Any]
    ) -> None:
        """The custom set renders into ``--types``."""
        assert _branch_args(branch_types_config)["--types"] == (
            "feature,bugfix,hotfix,release,docs,test,refactor,record"
        )

    def test_custom_types_semantics(self, branch_types_config: dict[str, Any]) -> None:
        """``record/<issue>-<slug>`` commits pass; issue-less record stays blocked."""
        assert _branch_accepts(branch_types_config, "record/54-supplier-x")
        assert not _branch_accepts(branch_types_config, "record/no-issue")

    def test_null_default_keeps_stock_types(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """A consumer not passing ``branchTypes`` keeps the stock set."""
        assert _branch_args(consumer_config)["--types"] == self.STOCK_TYPES

    def test_composes_with_trunk_workflow(
        self, branch_types_trunk_config: dict[str, Any]
    ) -> None:
        """Custom types and the trunk model apply together."""
        args = _branch_args(branch_types_trunk_config)
        assert args["--types"] == "feature,bugfix,record"
        assert args["--workflow"] == "trunk"

    @pytest.mark.parametrize(
        "bad_types",
        [
            pytest.param('[ "feature" "Bad-Type" ]', id="bad-charset"),
            pytest.param("[ ]", id="empty-list"),
        ],
    )
    def test_invalid_branch_types_rejected(self, bad_types: str) -> None:
        """A malformed ``branchTypes`` list is refused loudly at eval time."""
        expr = f"""
        let
          flake = builtins.getFlake "path:{REPO_ROOT}";
          system = builtins.currentSystem;
          pkgs = import flake.inputs.nixpkgs {{ inherit system; }};
        in
        (flake.lib.mkProjectShell {{
          inherit pkgs;
          branchTypes = {bad_types};
          hooks = {{ }};
        }}).drvPath
        """
        result = _run_nix(["eval", "--impure", "--raw", "--expr", expr])
        assert result.returncode != 0
        assert "branchTypes" in result.stderr


STOCK_COMMIT_TYPES = "feat,fix,docs,chore,refactor,perf,test,ci,build,revert,style"
# The argv the scaffolded .pre-commit-config.yaml ships with every knob unset —
# the default the flake-generated surface must reproduce exactly (#1434).
STOCK_VALIDATE_ARGS = [
    "--types",
    STOCK_COMMIT_TYPES,
    "--refs-optional-types",
    "chore",
    "--blocked-patterns",
    ".github/agent-blocklist.toml",
]


def _arg_value(hook: dict[str, Any], flag: str) -> str:
    """The value following ``flag`` in a hook's rendered ``args`` list."""
    args = hook["args"]
    return args[args.index(flag) + 1]


class TestCommitMsgHooksConsumerSurface:
    """The #163/#1019/#1031 hooks reach flake-generated consumers (#1434).

    A direnv consumer on flake-generated hooks (#1167 default) got a
    ``.pre-commit-config.yaml`` with no ``commit-msg``/``prepare-commit-msg``
    stage at all, so the scaffolded ``.githooks/commit-msg`` shim
    (``prek run --hook-stage commit-msg``) exited 0 with nothing to run, and
    ``check-agent-identity`` was absent too — ``git commit --author="Claude
    <…>"`` passed locally. The three hooks must render on the consumer surface
    with the same stages and argv the scaffolded YAML carries.
    """

    IDS = (
        "validate-commit-msg",
        "prepare-commit-msg-strip-trailers",
        "check-agent-identity",
    )

    def test_all_three_hooks_reach_the_consumer_surface(
        self, consumer_config: dict[str, Any]
    ) -> None:
        hooks = _normalize(consumer_config)["hooks"]
        for hook_id in self.IDS:
            assert hook_id in hooks, (
                f"{hook_id} missing from the flake-generated consumer config — "
                "local commit-message/agent-identity enforcement is a no-op (#1434)"
            )

    def test_validate_commit_msg_runs_at_the_commit_msg_stage(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """Without this stage the ``.githooks/commit-msg`` shim has nothing to run."""
        hook = _normalize(consumer_config)["hooks"]["validate-commit-msg"]
        assert hook["stages"] == ["commit-msg"]

    def test_strip_trailers_runs_at_the_prepare_commit_msg_stage(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """Trailers are stripped BEFORE the validator's blocklist gate sees them."""
        hook = _normalize(consumer_config)["hooks"]["prepare-commit-msg-strip-trailers"]
        assert hook["stages"] == ["prepare-commit-msg"]
        assert hook["pass_filenames"] is True

    def test_check_agent_identity_stays_a_pre_commit_hook(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """It guards the author/committer, so it runs on the pre-commit stage."""
        hook = _normalize(consumer_config)["hooks"]["check-agent-identity"]
        assert hook["stages"] == ["pre-commit"]
        assert hook["pass_filenames"] is False

    def test_entries_resolve_the_pinned_vig_utils(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """Store-path entries, not ``uv run``: the consumer venv has no vig-utils.

        Every other tool-naming consumer fragment (nixfmt, statix, deadnix,
        just-fmt, gitleaks, pymarkdown) resolves a ``pkgs.<tool>`` store path,
        so the hook follows the devkit pin the consumer bumps with
        ``nix flake update vigos`` instead of whatever the project venv happens
        to hold.
        """
        hooks = _normalize(consumer_config)["hooks"]
        for hook_id in self.IDS:
            entry = hooks[hook_id]["entry"]
            assert entry.startswith("/nix/store/"), (
                f"{hook_id} entry is not a store path: {entry!r}"
            )
            assert entry.endswith(f"/bin/{hook_id}"), entry
            assert hooks[hook_id]["language"] == "system"

    def test_default_args_match_the_scaffolded_render(
        self, consumer_config: dict[str, Any], rendered_portable: dict[str, Any]
    ) -> None:
        """Default-render stability: both surfaces ship identical argv (#1434).

        A docker-mode consumer (scaffolded YAML) and a direnv consumer
        (flake-generated) must enforce the same rule with the knobs unset —
        the hook/CI desync class #1074 and #1282 exist to prevent.
        """
        consumer = _normalize(consumer_config)["hooks"]["validate-commit-msg"]
        scaffold = _normalize(rendered_portable["scaffold"])["hooks"][
            "validate-commit-msg"
        ]
        assert consumer["args"] == scaffold["args"] == STOCK_VALIDATE_ARGS


@functools.cache
def _vig_utils_console_scripts() -> frozenset[str]:
    """Console scripts vig-utils installs.

    Read from ``packages/vig-utils/pyproject.toml`` rather than hardcoded, so
    the class-wide guard below covers every current *and* future script
    without a second list to keep in sync.
    """
    data = tomllib.loads(
        (REPO_ROOT / "packages" / "vig-utils" / "pyproject.toml").read_text()
    )
    return frozenset(data["project"]["scripts"])


class TestCheckExpirationsConsumerSurface:
    """``check-expirations`` resolves the pinned vig-utils too (#1447).

    It was the last vig-utils hook whose consumer fragment shelled out to
    ``uv run``, i.e. to the *consumer's* project venv — which carries no
    vig-utils, and which many consumers do not have at all (no
    ``pyproject.toml``). Same defect and same fix as the three hooks of #1434.
    """

    def test_entry_resolves_the_pinned_vig_utils(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """Store-path entry, so the hook follows the consumer's devkit pin."""
        entry = _normalize(consumer_config)["hooks"]["check-expirations"]["entry"]
        argv = shlex.split(entry)
        assert argv[0].startswith("/nix/store/"), (
            f"check-expirations entry is not a store path: {entry!r}"
        )
        assert argv[0].endswith("/bin/check-expirations"), entry

    def test_scope_and_argv_match_the_scaffolded_render(
        self, consumer_config: dict[str, Any], rendered_portable: dict[str, Any]
    ) -> None:
        """Only the resolution changes: the hook still guards the same files.

        A docker-mode consumer (scaffolded YAML) and a direnv consumer
        (flake-generated) must enforce the same expiries over the same paths.
        """
        consumer = _normalize(consumer_config)["hooks"]["check-expirations"]
        scaffold = _normalize(rendered_portable["scaffold"])["hooks"][
            "check-expirations"
        ]
        scaffold_argv = shlex.split(scaffold["entry"])
        assert scaffold_argv[:3] == ["uv", "run", "check-expirations"]
        assert shlex.split(consumer["entry"])[1:] == [".trivyignore", ".vulnixignore"]
        assert scaffold_argv[3:] == shlex.split(consumer["entry"])[1:]
        assert consumer["files"] == scaffold["files"]
        assert consumer["language"] == "system"
        assert consumer["pass_filenames"] is False

    def test_portable_render_keeps_the_uv_run_entry(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """The committed YAMLs stay PATH-portable — no store-path churn.

        Only the *consumer* (flake-generated) fragment resolves a store path;
        the runner and scaffold renders are committed artifacts pinned by the
        drift gate, so they keep the ``uv run`` form (docs/NIX.md).
        """
        for render in ("runner", "scaffold"):
            entry = _normalize(rendered_portable[render])["hooks"]["check-expirations"][
                "entry"
            ]
            assert entry.startswith("uv run check-expirations "), (render, entry)


class TestShellcheckCompositeActionsHook:
    """The composite-action shell gate covers BOTH composite trees (#1704).

    ``actionlint`` refuses a composite action, so its ``run:`` bodies get no
    shellcheck pass at all. The hook closes that gap over devkit's own
    ``.github/actions/`` *and* the scaffold's ``assets/workspace/.github/
    actions/`` — the composites consumers actually run — and ships to
    consumers, where shellcheck must resolve without leaning on PATH.
    """

    HOOK_ID = "shellcheck-composite-actions"

    def test_portable_renders_keep_the_path_portable_entry(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Committed YAMLs stay store-path free (docs/NIX.md)."""
        for render in ("runner", "scaffold"):
            hook = _normalize(rendered_portable[render])["hooks"][self.HOOK_ID]
            assert hook["entry"] == "uv run shellcheck-composite-actions", render
            assert hook["pass_filenames"] is True, render

    def test_consumer_entry_pins_both_binaries(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """Store paths for the script AND for shellcheck itself."""
        entry = _normalize(consumer_config)["hooks"][self.HOOK_ID]["entry"]
        argv = shlex.split(entry)
        assert argv[0].startswith("/nix/store/"), entry
        assert argv[0].endswith("/bin/shellcheck-composite-actions"), entry
        assert argv[1] == "--shellcheck", entry
        assert argv[2].startswith("/nix/store/"), entry
        assert argv[2].endswith("/bin/shellcheck"), entry

    def test_scope_covers_both_composite_trees(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """One regex, two trees — and no workflow file caught by accident."""
        pattern = _normalize(rendered_portable["scaffold"])["hooks"][self.HOOK_ID][
            "files"
        ]
        for path in (
            ".github/actions/test-project/action.yml",
            "assets/workspace/.github/actions/resolve-toolchain/action.yml",
        ):
            assert re.search(pattern, path), (pattern, path)
        for path in (
            ".github/workflows/ci.yml",
            ".github/actions/test-project/README.md",
        ):
            assert not re.search(pattern, path), (pattern, path)

    def test_every_committed_composite_is_in_scope(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """No composite in this repo escapes the gate."""
        pattern = _normalize(rendered_portable["runner"])["hooks"][self.HOOK_ID][
            "files"
        ]
        composites = sorted(
            str(path.relative_to(REPO_ROOT))
            for path in REPO_ROOT.glob("**/.github/actions/*/action.yml")
        )
        assert composites, "no composite actions found to gate"
        assert all(re.search(pattern, path) for path in composites), composites


class TestNoConsumerHookResolvesVigUtilsThroughTheVenv:
    """Class-wide guard for the #1434/#1447 defect, on every consumer shell.

    A ``uv run <vig-utils script>`` entry on the consumer surface resolves
    against the *consumer's* project venv, which devkit neither controls nor
    can assume exists. Every consumer fragment that names a vig-utils console
    script must resolve a ``nix/vig-utils.nix`` store path instead. Pinning
    the class — rather than one hook at a time — is what keeps the next hook
    added to ``nix/hooks.nix`` from reintroducing it.
    """

    def test_every_vig_utils_entry_is_a_store_path(self) -> None:
        scripts = _vig_utils_console_scripts()
        offenders: list[str] = []
        for shell, config in _consumer_config_set().items():
            for hook_id, hook in _normalize(config)["hooks"].items():
                argv = shlex.split(hook.get("entry") or "")
                if not argv:
                    continue
                names = {Path(argv[0]).name, *(argv[1:3] if argv[0] == "uv" else [])}
                if not names & scripts:
                    continue
                if not argv[0].startswith("/nix/store/"):
                    offenders.append(f"{shell}:{hook_id}: {hook['entry']!r}")
        assert not offenders, (
            "consumer hook entries resolve vig-utils through the project venv "
            "instead of the pinned store path (#1434, #1447):\n  "
            + "\n  ".join(offenders)
        )


@pytest.fixture(scope="module")
def commit_policy_config() -> dict[str, Any]:
    """Generated config for custom ``commitTypes`` + ``refsPolicy = optional``."""
    return _consumer_config_set()["commitpolicy"]


@pytest.fixture(scope="module")
def refs_required_config() -> dict[str, Any]:
    """Generated config for ``refsPolicy = "required"`` (#1282)."""
    return _consumer_config_set()["refsrequired"]


@pytest.fixture(scope="module")
def refs_optional_types_config() -> dict[str, Any]:
    """Generated config for an explicit ``refsOptionalTypes`` list (#1633)."""
    return _consumer_config_set()["refsoptionaltypes"]


class TestCommitPolicyKnobsOnTheFlakeSurface:
    """``commitTypes`` / ``refsPolicy`` on mkProjectShell (#1434).

    #1431 (``DEVKIT_COMMIT_TYPES``) and #1282 (``DEVKIT_REFS_POLICY``) render
    into the scaffolded YAML and CI's ``validate-commit-range``; a direnv
    consumer's local hook comes from ``mkProjectShell`` instead, so the same
    two keys must reach it — threaded like ``workflow`` (#1224) and
    ``branchTypes`` (#1432). The resolution semantics (defaults, charset,
    the ``optional`` mirror of the resolved types list, the ``required``
    ``none`` sentinel) must match ``render_commit_types`` /
    ``render_refs_policy`` in ``assets/init-workspace.sh`` and
    ``resolve-toolchain`` exactly — two renderers, one key.
    """

    def test_custom_commit_types_render_into_the_types_arg(
        self, commit_policy_config: dict[str, Any]
    ) -> None:
        hook = _normalize(commit_policy_config)["hooks"]["validate-commit-msg"]
        assert _arg_value(hook, "--types") == f"{STOCK_COMMIT_TYPES},record"

    def test_refs_policy_optional_mirrors_the_resolved_commit_types(
        self, commit_policy_config: dict[str, Any]
    ) -> None:
        """The #1431 composition fix, on the flake surface.

        ``optional`` must mirror the RESOLVED types list, never a hardcoded
        copy of the stock 11 — otherwise the hook requires ``Refs:`` for a
        custom type it just accepted.
        """
        hook = _normalize(commit_policy_config)["hooks"]["validate-commit-msg"]
        assert _arg_value(hook, "--refs-optional-types") == _arg_value(hook, "--types")

    def test_refs_policy_required_uses_the_none_sentinel(
        self, refs_required_config: dict[str, Any]
    ) -> None:
        """An empty list reads as falsy to the CLI, so ``required`` sends ``none``."""
        hook = _normalize(refs_required_config)["hooks"]["validate-commit-msg"]
        assert _arg_value(hook, "--refs-optional-types") == "none"
        assert _arg_value(hook, "--types") == STOCK_COMMIT_TYPES

    def test_refs_optional_types_names_the_exempt_set(
        self, refs_optional_types_config: dict[str, Any]
    ) -> None:
        """#1633: the exempt set is a list, not the literal ``chore``.

        A consumer that added a custom type via ``commitTypes`` can exempt
        exactly that type without exempting every type.
        """
        hook = _normalize(refs_optional_types_config)["hooks"]["validate-commit-msg"]
        # The fixture also sets ``refsPolicy = "required"``, which alone would
        # render the ``none`` sentinel — so this pins the precedence too.
        assert _arg_value(hook, "--refs-optional-types") == "chore,record"

    def test_unset_knobs_keep_the_stock_argv(
        self, consumer_config: dict[str, Any]
    ) -> None:
        """Null/absent knobs resolve to today's behavior, byte for byte."""
        hook = _normalize(consumer_config)["hooks"]["validate-commit-msg"]
        assert hook["args"] == STOCK_VALIDATE_ARGS

    @pytest.mark.parametrize(
        ("arg", "value", "message"),
        [
            pytest.param(
                "commitTypes",
                '[ "feat" "Bad-Type" ]',
                "commitTypes",
                id="types-charset",
            ),
            pytest.param("commitTypes", "[ ]", "commitTypes", id="types-empty"),
            pytest.param(
                "refsPolicy", '"garbage"', "refsPolicy", id="refs-policy-enum"
            ),
            pytest.param(
                "refsOptionalTypes",
                '[ "chore" "Bad-Type" ]',
                "refsOptionalTypes",
                id="refs-optional-types-charset",
            ),
            pytest.param(
                "refsOptionalTypes",
                "[ ]",
                "refsOptionalTypes",
                id="refs-optional-types-empty",
            ),
            # Not an approved commit type: exempting a type the validator
            # would reject anyway is a manifest bug, refused loudly (#1633).
            pytest.param(
                "refsOptionalTypes",
                '[ "record" ]',
                "refsOptionalTypes",
                id="refs-optional-types-not-a-subset",
            ),
        ],
    )
    def test_invalid_values_are_refused_at_eval_time(
        self, arg: str, value: str, message: str
    ) -> None:
        """A bad value fails loudly, mirroring init-workspace.sh's loud abort."""
        expr = f"""
        let
          flake = builtins.getFlake "path:{REPO_ROOT}";
          system = builtins.currentSystem;
          pkgs = import flake.inputs.nixpkgs {{ inherit system; }};
        in
        (flake.lib.mkProjectShell {{
          inherit pkgs;
          {arg} = {value};
          hooks = {{ }};
        }}).drvPath
        """
        result = _run_nix(["eval", "--impure", "--raw", "--expr", expr])
        assert result.returncode != 0
        assert message in result.stderr

    def test_template_flake_reads_and_forwards_both_knobs(self) -> None:
        """The scaffolded flake.nix wires ``.vig-os`` -> ``mkProjectShell``.

        Same one-time port as #1224/#1432: the reader lives in the
        scaffold-once ``flake.nix``, and the forwarding is gated behind a
        ``builtins.functionArgs`` probe so a floating ``vigos`` input that
        predates the argument still evaluates (#1249).
        """
        flake = (REPO_ROOT / "assets" / "workspace" / "flake.nix").read_text()
        for key, arg in (
            ("DEVKIT_COMMIT_TYPES", "commitTypes"),
            ("DEVKIT_REFS_POLICY", "refsPolicy"),
            ("DEVKIT_REFS_OPTIONAL_TYPES", "refsOptionalTypes"),
        ):
            assert f'"{key}"' in flake, f"flake.nix does not read {key} from .vig-os"
            assert f"inherit {arg};" in flake, f"flake.nix does not forward `{arg}`"
            assert f"builtins.functionArgs vigos.lib.mkProjectShell ? {arg}" in flake, (
                f"flake.nix forwards `{arg}` unconditionally — the floating vigos "
                "input may resolve a devkit that predates the argument (#1249)"
            )


class TestIssuelessBranchFormOnTheFlakeSurface:
    """The branch guard's issue-less clause follows the Refs-optional set (#1767).

    Each type whose ``Refs:`` line is optional gets ``<type>/<summary>``, the
    old hardcoded ``(chore)`` clause being the default case. ``chore`` is a
    floor (the bot branches are ``chore/<slug>``) and the ``none`` sentinel is
    never a prefix. Must resolve exactly like ``render_issueless_branch_types``
    in ``assets/init-workspace.sh`` and resolve-toolchain's
    ``issueless-branch-types`` output.
    """

    def test_default_keeps_the_chore_clause(
        self, consumer_config: dict[str, Any]
    ) -> None:
        assert _branch_args(consumer_config)["--issueless-types"] == "chore"

    def test_named_refs_optional_types_get_the_issueless_form(
        self, refs_optional_types_config: dict[str, Any]
    ) -> None:
        config = refs_optional_types_config
        assert _branch_args(config)["--issueless-types"] == "chore,record"
        assert _branch_accepts(config, "record/vendor-datasheet")
        assert _branch_accepts(config, "chore/foo")
        assert not _branch_accepts(config, "fix/no-issue")

    def test_required_keeps_chore_as_a_floor(
        self, refs_required_config: dict[str, Any]
    ) -> None:
        # The `none` sentinel is never a branch prefix.
        assert _branch_args(refs_required_config)["--issueless-types"] == "chore"

    def test_optional_policy_extends_to_every_resolved_type(
        self, commit_policy_config: dict[str, Any]
    ) -> None:
        assert _branch_args(commit_policy_config)["--issueless-types"] == (
            "chore,feat,fix,docs,refactor,perf,test,ci,build,revert,style,record"
        )


@pytest.fixture(scope="module")
def default_shellhook() -> str:
    """The shellHook of the flake's own default dev-shell (``hooks = null``)."""
    result = _run_nix(["eval", "--raw", ".#devShells.x86_64-linux.default.shellHook"])
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.fixture(scope="module")
def opted_in_shellhook() -> str:
    """The shellHook of a minimally opted-in (``hooks = { }``) shell."""
    expr = f"""
    let
      flake = builtins.getFlake "path:{REPO_ROOT}";
      system = builtins.currentSystem;
      pkgs = import flake.inputs.nixpkgs {{ inherit system; }};
      shell = flake.lib.mkProjectShell {{
        inherit pkgs;
        hooks = {{ }};
      }};
    in
    shell.shellHook
    """
    result = _run_nix(["eval", "--impure", "--raw", "--expr", expr])
    assert result.returncode == 0, result.stderr
    return result.stdout


class TestConsumerHooksSurface:
    """mkProjectShell's ``hooks`` / ``hooksExcludes`` consumer surface."""

    def test_custom_hook_is_rendered(self, consumer_config: dict[str, Any]) -> None:
        hooks = _normalize(consumer_config)["hooks"]
        assert "my-data-check" in hooks
        assert hooks["my-data-check"]["entry"] == "./scripts/check-dat.sh"

    def test_base_hook_can_be_disabled(self, consumer_config: dict[str, Any]) -> None:
        assert "typos" not in _normalize(consumer_config)["hooks"]

    def test_base_hooks_are_present(self, consumer_config: dict[str, Any]) -> None:
        hooks = _normalize(consumer_config)["hooks"]
        for expected in (
            "check-yaml",
            "ruff",
            "shellcheck",
            "yamllint",
            "validate-branch-name",
            # pymarkdown joins the consumer generation surface once packaged
            # in the flake (#1170) — direnv/bare consumers regain markdown lint.
            "pymarkdown",
        ):
            assert expected in hooks, (
                f"base hook {expected} missing from generated config"
            )

    def test_per_hook_excludes_merge(self, consumer_config: dict[str, Any]) -> None:
        hooks = _normalize(consumer_config)["hooks"]
        assert "worker/src/index\\.ts" in hooks["detect-private-keys"]["exclude"]

    def test_global_excludes_merge(self, consumer_config: dict[str, Any]) -> None:
        exclude = consumer_config["exclude"]
        assert "^data/stopping/" in exclude
        # The base excludes stay active alongside the consumer additions.
        assert ".github_data" in exclude


class TestNixLintersConsumerSurface:
    """statix + deadnix live on the flake-generated consumer surface (#1171).

    Nix-oriented consumers (exo-fleet, vigo-nixos) need the statix/deadnix
    lint pair; today they exist only as devkit-internal ``nix flake check``
    gates. ``nix/hooks.nix`` defines them as consumer-only ``language: system``
    hooks: they render into ``mkProjectShell``'s generated config but are NOT
    injected into either committed hand-managed YAML (``scaffold = false`` —
    existing container-mode consumers must see zero change).
    """

    def test_statix_is_on_the_consumer_surface(
        self, consumer_config: dict[str, Any]
    ) -> None:
        hooks = _normalize(consumer_config)["hooks"]
        assert "statix" in hooks, "statix missing from generated consumer config"
        assert "/bin/statix" in hooks["statix"]["entry"]
        # statix accepts exactly ONE target, so filenames must not be appended.
        assert hooks["statix"].get("pass_filenames") is False

    def test_deadnix_is_on_the_consumer_surface(
        self, consumer_config: dict[str, Any]
    ) -> None:
        hooks = _normalize(consumer_config)["hooks"]
        assert "deadnix" in hooks, "deadnix missing from generated consumer config"
        entry = hooks["deadnix"]["entry"]
        assert "/bin/deadnix" in entry
        assert "--fail" in entry, "deadnix must fail the hook on findings"

    def test_nix_linters_stay_out_of_the_committed_yaml(
        self, rendered_portable: dict[str, Any]
    ) -> None:
        """Neither committed YAML gains the pair (scaffold = false, #1171).

        The hand-managed runner/scaffold configs are what existing
        container-mode consumers re-scaffold from; injecting statix/deadnix
        there would surprise every one of them on the next upgrade.
        """
        for profile in ("runner", "scaffold"):
            hooks = _normalize(rendered_portable[profile])["hooks"]
            assert "statix" not in hooks, f"statix leaked into the {profile} YAML"
            assert "deadnix" not in hooks, f"deadnix leaked into the {profile} YAML"

    def test_template_flake_passes_both_linters_as_configured(
        self, consumer_config: dict[str, Any], tmp_path: Path
    ) -> None:
        """The scaffolded consumer flake.nix passes both hooks out of the box.

        deadnix flags intentionally-unused lambda args — the template's
        ``{ self, … }`` output pattern and the ``extraPackages = pkgs: [ ]``
        seed — so the hook entries must carry the flags that keep a FRESH
        scaffold green. Run the exact rendered entries against a copy of the
        template (statix's single-target ``check .`` from the copy's root,
        mirroring a fresh consumer repo).
        """
        template = REPO_ROOT / "assets" / "workspace" / "flake.nix"
        (tmp_path / "flake.nix").write_text(template.read_text())
        hooks = _normalize(consumer_config)["hooks"]

        deadnix_cmd = shlex.split(hooks["deadnix"]["entry"]) + ["flake.nix"]
        result = subprocess.run(
            deadnix_cmd, capture_output=True, text=True, cwd=tmp_path
        )
        assert result.returncode == 0, (
            "deadnix (as configured) rejects the scaffolded flake.nix:\n"
            f"{result.stdout}{result.stderr}"
        )

        statix_cmd = shlex.split(hooks["statix"]["entry"])
        result = subprocess.run(
            statix_cmd, capture_output=True, text=True, cwd=tmp_path
        )
        assert result.returncode == 0, (
            "statix (as configured) rejects the scaffolded flake.nix:\n"
            f"{result.stdout}{result.stderr}"
        )


class TestZeroHooksParity:
    """Without a ``hooks``/``hooksExcludes`` opt-in nothing changes."""

    def test_zero_hooks_shell_matches_default_devshell(self) -> None:
        """mkProjectShell without hooks args is the flake's own dev-shell (same drv).

        devkit's shell adds only ``devkitShellPackages`` (#2119), passed here too.
        """
        expr = f"""
        let
          flake = builtins.getFlake "path:{REPO_ROOT}";
          system = builtins.currentSystem;
          pkgs = import flake.inputs.nixpkgs {{
            inherit system;
            overlays = [ flake.overlays.default ];
            config.allowUnfree = true;
          }};
        in {{
          default = flake.devShells.${{system}}.default.drvPath;
          zeroHooks = (flake.lib.mkProjectShell {{ inherit pkgs; extraPackages = flake.devkitShellPackages.${{system}}; }}).drvPath;
        }}
        """
        result = _run_nix(["eval", "--impure", "--json", "--expr", expr])
        assert result.returncode == 0, result.stderr
        paths = json.loads(result.stdout)
        assert paths["default"] == paths["zeroHooks"]

    def test_zero_hooks_shellhook_has_no_generation(
        self, default_shellhook: str
    ) -> None:
        """The default shellHook carries no git-hooks.nix installation script."""
        assert ".pre-commit-config.yaml" not in default_shellhook
        assert "git-hooks.nix" not in default_shellhook

    def test_opted_in_shellhook_installs_config(self, opted_in_shellhook: str) -> None:
        """Opting in wires the config installation into the shellHook.

        The refuse-to-overwrite semantics (#878) must survive: a regular
        (non-symlink) ``.pre-commit-config.yaml`` is never clobbered.
        """
        assert ".pre-commit-config.yaml" in opted_in_shellhook
        assert "Refusing" in opted_in_shellhook

    def test_opted_in_shellhook_only_sanctions_githooks_path(
        self, opted_in_shellhook: str
    ) -> None:
        """Opting in adds no ``core.hooksPath`` mutation beyond the sanctioned set.

        The scaffold's ``.githooks`` directory stays the single hook entry
        point (its sanctioned-environment guard and any consumer-owned
        scripts keep running); the generated config is picked up by
        ``.githooks/pre-commit``'s ``prek run`` via the repo-root symlink.
        The base dev-shell now wires ``core.hooksPath`` -> ``.githooks`` for
        direnv consumers (#1112), *reinforcing* that entry point. Opting into
        the flake-generated config must add no *other* hooksPath mutation:
        the PR #908 defect was git-hooks.nix's stock installation script
        unsetting/resetting ``core.hooksPath`` and installing only the
        pre-commit stage into ``.git/hooks``, silently bypassing ``.githooks``.
        So every ``core.hooksPath`` *write* must set the sanctioned
        ``.githooks`` value, and nothing may unset/uninstall it. (A
        ``config --get core.hooksPath`` read is harmless and does not match
        the ``config core.hooksPath`` write form.)
        """
        assert opted_in_shellhook.count(
            "config core.hooksPath"
        ) == opted_in_shellhook.count("config core.hooksPath .githooks"), (
            "opting in introduced a non-`.githooks` core.hooksPath write (#908)"
        )
        assert "--unset" not in opted_in_shellhook
        assert "uninstall" not in opted_in_shellhook


class TestGithooksPathWiring:
    """The dev-shell wires ``.githooks`` as core.hooksPath for direnv mode (#1112).

    Devcontainer mode runs ``git config core.hooksPath .githooks`` from
    ``setup-git-conf.sh``; a direnv / ``nix develop`` consumer never got that,
    so commit-time hooks (pre-commit / commit-msg via prek) were silently
    inactive until the consumer set it by hand. The base shellHook now mirrors
    the devcontainer, guarded so it only touches a scaffold-shaped repo and
    never fights the worktree flow (since #1463 justfile.worktree keeps a
    configured core.hooksPath and prek-installs only when none is set).
    """

    def test_default_shellhook_sets_core_hookspath_to_githooks(
        self, default_shellhook: str
    ) -> None:
        """direnv mode mirrors the devcontainer: ``config core.hooksPath .githooks``."""
        assert "config core.hooksPath .githooks" in default_shellhook

    def test_default_shellhook_guards_on_githooks_dir(
        self, default_shellhook: str
    ) -> None:
        """Only a scaffold-shaped repo (a ``.githooks/`` dir at toplevel) is touched."""
        assert "/.githooks" in default_shellhook

    def test_default_shellhook_guards_on_main_worktree(
        self, default_shellhook: str
    ) -> None:
        """A linked worktree (owned by justfile.worktree) is left alone.

        The guard compares the worktree git-dir with the common git-dir; they
        differ only in a linked worktree, so the wiring runs solely in the main
        checkout and never re-fights the worktree's deliberate unset.
        """
        assert "--git-common-dir" in default_shellhook

    def test_default_shellhook_never_unsets_hookspath(
        self, default_shellhook: str
    ) -> None:
        """The wiring only ever *sets* ``.githooks``; it never unsets/uninstalls (#908)."""
        assert "--unset" not in default_shellhook
        assert "uninstall" not in default_shellhook


def test_docs_hook_asset_matches_definition(rendered_portable):
    docs = rendered_portable["docs"]
    assert docs == json.loads((REPO_ROOT / "assets/docs-hooks.json").read_text())
    ids = {h["id"] for repo in docs["repos"] for h in repo["hooks"]}
    assert ids == {
        "typstyle-check",
        "typst-compile",
        "typst-content",
        "typst-preview-pins",
        "forbid-generated-pdf",
        "glossary-schema",
        "glossary-terms",
    }
    assert not ids.intersection(_normalize(rendered_portable["scaffold"])["hooks"])


def test_docs_module_activates_generated_hooks():
    expr = f"""let
      f = builtins.getFlake "path:{REPO_ROOT}";
      pkgs = import f.inputs.nixpkgs {{ system = builtins.currentSystem; overlays = [ f.overlays.default ]; }};
      shell = f.lib.mkProjectShell {{ inherit pkgs; modules = [ "docs" ]; hooks = {{ }}; }};
    in shell.hooksConfigFile"""
    result = _run_nix(
        ["build", "--impure", "--no-link", "--print-out-paths", "--expr", expr],
        timeout=1800,
    )
    assert result.returncode == 0, result.stderr
    config = yaml.safe_load(Path(result.stdout.strip()).read_text())
    hooks = _normalize(config)["hooks"]
    assert "typst-compile" in hooks
    assert "glossary-schema" in hooks
    assert "glossary-terms" in hooks
    assert "generated" in hooks["end-of-file-fixer"]["exclude"]


def test_docs_committed_config_does_not_enable_generated_installation():
    expr = f"""let
      f = builtins.getFlake "path:{REPO_ROOT}";
      pkgs = import f.inputs.nixpkgs {{ system = builtins.currentSystem; overlays = [ f.overlays.default ]; }};
    in (f.lib.mkProjectShell {{ inherit pkgs; modules = [ "docs" ]; }}).shellHook"""
    result = _run_nix(["eval", "--raw", "--impure", "--expr", expr])
    assert result.returncode == 0, result.stderr
    assert "Refusing to install" not in result.stdout
    assert "installing generated .pre-commit-config.yaml" not in result.stdout
