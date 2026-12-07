"""Library resolution for `use:` (design 6.11).

Supported entries:
  - std                                  built-in judges for the ten dimensions
  - checks/statistics.yaml               a file in the project, from the project folder
  - file: checks/shared.yaml / as: safety   prefixed as safety.<word>

Libraries are always local: nothing is fetched over the network. Finding and loading
the files is done by `loader.load_reachable` (design 6.2); this module turns their
definitions into the words in scope.
"""

from __future__ import annotations

from pathlib import Path

from agenteval.language.schema.common import UseEntry
from agenteval.language.schema.define import Definition


def resolve_use(entries: list[UseEntry], project: Path) -> dict[str, Definition]:
    """Load every entry's words. `std` or a path to a local `define:` file only;
    anything else (such as a URL or `github:`) is a validation error."""
    raise NotImplementedError
