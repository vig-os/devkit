<!-- Managed by vigOS devkit — regenerated on upgrade; local edits are lost. -->
<!-- Customize in justfile.project. Bugs / missing tools: https://github.com/vig-os/devkit/issues -->

# Devcontainer Reference

This folder contains everything VS Code needs to launch the
[vigOS development container](https://github.com/vig-os/devkit) inside your project.

- **Version**: This is an unreleased development version

## Lifecycle scripts

1. `.devcontainer/scripts/initialize.sh` – host-side hook that runs before VS Code builds the container.
   - `.devcontainer/scripts/copy-host-user-conf.sh` – copies host git/SSH/GitHub CLI config into `.devcontainer/.conf/`.
2. `.devcontainer/scripts/post-create.sh` – container-side hook that runs when the container is created for the first time.
Add your custom setup commands here to install any dependencies or tools needed for your project.
3. `.devcontainer/scripts/post-attach.sh` – container-side hook that is run every time you launch your project:
   - `scripts/init-git.sh` to initialize or reuse the project repo
   - `scripts/setup-git-conf.sh` to wire up GitHub authentication, commit signing, and allowed signers
   - `scripts/init-precommit.sh` to install the pre-commit hooks that live under `.githooks/`

You rarely need to run these manually; VS Code executes them automatically via `initializeCommand`, `postCreateCommand`, and `postAttachCommand`.
If you do re-run them, make sure to use the same working directory that VS Code would (`project/.devcontainer` on the host
or `/workspace/<project>/.devcontainer` inside the container).

## CLI helper commands

Some `just` recipes call helper commands that are provided by devcontainer bootstrap tooling
rather than repo-local scripts.

- GitHub helper: `gh-issues`
- Label sync helper: `setup-labels` (used as `uv run setup-labels`)

If these are missing, run the devcontainer post-create/bootstrap flow to install the helper CLIs.

## Mounts and multi-root workspaces

This devcontainer supports mounting additional folders/projects through the
layered Docker Compose files that ship with the scaffold:

- `docker-compose.project.yaml` — team-shared overrides (git-tracked, preserved
  on upgrade)
- `docker-compose.local.yaml` — personal overrides (git-ignored, preserved on
  upgrade)

1. **Edit the appropriate override file and add the mounts you need:**

   ```yaml
   services:
     devcontainer:
       volumes:
         - ../other-project:/workspace/other-project:cached
         - ~/shared-libs:/workspace/shared:cached
   ```

   Paths to other mounts can be absolute or relative to the main project folder.
   You can also specify a read-only mount with `ro` instead of `cached`. Put
   team-wide mounts in `docker-compose.project.yaml` and machine-specific ones
   in `docker-compose.local.yaml` (which stays local since it is git-ignored).

1. **Rebuild the devcontainer:**
   In VS Code: `Cmd/Ctrl+Shift+P` → "Dev Containers: Rebuild Container"

1. **Accessing mounted folders:**
   Mounted folders are accessible from the terminal in `/workspace/`:

   ```bash
   # List all workspace folders
   ls -la /workspace/

   # Access mounted project
   cd /workspace/other-project
   ```

1. **Configure VS Code workspace (optional):**
   To browse and edit mounted folders from VS Code's Explorer, copy the workspace example:

   ```bash
   cp workspace.code-workspace.example workspace.code-workspace
   ```

   Then customize the `folders` array in `workspace.code-workspace` to include any mounted
   projects you want to see in the editor. The file is git-ignored, so your personal
   configuration stays local.

## Updating the template

If you synchronize with a newer release of the vigOS devcontainer image,
re-run `init-workspace.sh --force` from the image to refresh this folder.
Commit your project changes first: the force flag overwrites files in
`.devcontainer/`, `.githooks/`, and docs such as this README.
