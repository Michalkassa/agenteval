"""Library resolution for `use:` (design 6.11).

Supported entries:
  - std                                  built-in judges for the ten dimensions
  - checks/statistics.yaml               a local file, relative to the using file
  - file: checks/shared.yaml / as: safety   prefixed as safety.<word>

Libraries are always local: nothing is fetched over the network.
"""

from __future__ import annotations

from pathlib import Path

from agenteval.language.schema.common import UseEntry
from agenteval.language.schema.define import Definition

STD_PATH = Path(__file__).resolve().parent.parent / "std" / "std.yaml"


def resolve_use(entries: list[UseEntry], base_dir: Path) -> dict[str, Definition]:
    """Load every entry's words. `std` or a path to a local `define:` file only;
    anything else (such as a URL or `github:`) is a validation error."""
    raise NotImplementedError
