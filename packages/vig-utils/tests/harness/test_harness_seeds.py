"""The scaffolded harness seeds equal the documented defaults (ADR-harness §1, §2).

The seeded ``docs/process/harness.yaml`` must be the ADR §2 sketch, the same
single source ``test_defaults_equal_the_adr_sketch`` pins the schema defaults
to, so the ADR, the schema and the seed can never drift apart.
"""

from __future__ import annotations

import yaml
from harness_fixtures import ADR_DOC, adr_sketch

SEED = ADR_DOC.parents[2] / "assets/workspace/docs/process/harness.yaml"


def test_the_harness_yaml_seed_equals_the_adr_sketch():
    expected = yaml.safe_load(adr_sketch(ADR_DOC.read_text(encoding="utf-8")))
    assert yaml.safe_load(SEED.read_text(encoding="utf-8")) == expected


def test_the_seed_carries_the_sketch_text_verbatim():
    """Comments included: the seed explains each key the way the ADR does."""
    sketch = adr_sketch(ADR_DOC.read_text(encoding="utf-8"))
    assert sketch in SEED.read_text(encoding="utf-8")
