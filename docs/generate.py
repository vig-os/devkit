#!/usr/bin/env python3
"""Generate documentation from narrative sources and just help output.

This script implements "docs as code" by generating documentation from:
- Narrative markdown files (docs/narrative/)
- Just recipe help output (just --list)

Single source of truth principle: the toolchain is defined by the Nix flake
(`flake.nix` devTools).
"""

import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

import jinja2


def get_just_help() -> str:
    """Extract just --list output."""
    try:
        result = subprocess.run(
            ["just", "--list"],
            capture_output=True,
            text=True,
            check=True,
        )
        return result.stdout
    except (subprocess.CalledProcessError, FileNotFoundError) as e:
        print(f"Error: Could not get just help: {e}", file=sys.stderr)
        sys.exit(1)


def get_version_from_changelog() -> str:
    """Extract version from CHANGELOG.md."""
    changelog = Path(__file__).parent.parent / "CHANGELOG.md"
    if changelog.exists():
        with changelog.open() as f:
            for line in f:
                # Skip unreleased headings (e.g., "TBD") and use latest dated release.
                if line.startswith("## [") and re.search(r"\d{4}-\d{2}-\d{2}", line):
                    version = line.split("[")[1].split("]")[0]
                    return version
    return "dev"


def get_release_date_from_changelog() -> str:
    """Extract release date from CHANGELOG.md."""
    changelog = Path(__file__).parent.parent / "CHANGELOG.md"
    if changelog.exists():
        with changelog.open() as f:
            for line in f:
                if line.startswith("## ["):
                    match = re.search(r"\d{4}-\d{2}-\d{2}", line)
                    if match:
                        return match.group()
    return datetime.now().isoformat(timespec="seconds")


def generate_docs() -> bool:
    """Generate documentation from templates."""
    docs_dir = Path(__file__).parent
    root_dir = docs_dir.parent

    # Set up Jinja2 environment
    env = jinja2.Environment(
        loader=jinja2.FileSystemLoader(docs_dir / "templates"),
        keep_trailing_newline=True,
    )

    # Register helper for including narrative files
    def include_narrative(filename: str) -> str:
        """Include a narrative markdown file, stripping front-matter if present."""
        narrative_file = docs_dir / "narrative" / filename
        if narrative_file.exists():
            content = narrative_file.read_text()
            # Strip YAML front-matter if present
            if content.startswith("---"):
                parts = content.split("---", 2)
                if len(parts) >= 3:
                    content = parts[2]
            return content.strip()
        return f"<!-- Missing: {filename} -->"

    env.globals["include_narrative"] = include_narrative

    # Context for templates
    context = {
        "project_name": "vigOS Development Environment",
        "just_help_output": get_just_help(),
        "version": get_version_from_changelog(),
        "release_date": get_release_date_from_changelog(),
        "release_url": f"https://github.com/vig-os/devkit/releases/tag/{get_version_from_changelog()}",
    }

    # Generate each template
    templates_to_generate = [
        ("README.md.j2", "README.md"),
        ("CONTRIBUTING.md.j2", "CONTRIBUTING.md"),
        ("TESTING.md.j2", "TESTING.md"),
    ]

    generated_count = 0
    for template_name, output_name in templates_to_generate:
        template_path = docs_dir / "templates" / template_name
        if not template_path.exists():
            print(f"Skipping {template_name} (template not found)", file=sys.stderr)
            continue

        try:
            template = env.get_template(template_name)
            output = template.render(**context)

            output_path = root_dir / output_name
            output_path.write_text(output)
            print(f"Generated: {output_name}")
            generated_count += 1
        except Exception as e:
            print(f"Error generating {output_name}: {e}", file=sys.stderr)
            return False

    print(f"\n✓ Generated {generated_count} documentation files")
    return True


if __name__ == "__main__":
    success = generate_docs()
    sys.exit(0 if success else 1)
