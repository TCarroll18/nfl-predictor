"""The two owner's decisions that change player projections: missing corners, and a top receiver out.

Neither has passed the usual test. If both apply to a player, they are multiplied.
"""

from dataclasses import dataclass, field, replace

import pandas as pd

from src import corners, top_receiver


@dataclass(frozen=True)
class Adjustments:
    boost: dict | None = None  # the missing cornerbacks sizes
    missing: dict = field(default_factory=dict)  # {(game, team): its missing starting corners}
    top: dict | None = None  # the top receiver sizes
    out: dict = field(default_factory=dict)  # {(game, team): the top receiver who has just gone out}

    def without_corners(self):
        return replace(self, boost=None)

    def find(self, rows, market_name, is_main):
        """Return what each one adds for each player, such as 0.024 for 2.4%."""
        return pd.DataFrame(
            {
                "corners": corners.find_boost(rows, market_name, self.boost, self.missing),
                "top_out": top_receiver.find_change(rows, market_name, is_main, self.top, self.out),
            }
        )

    def find_all(self, projected, main):
        """The same for a table that mixes stats. `main` is what its main group is called."""
        parts = [self.find(some, name, some["group"] == main) for name, some in projected.groupby("market")]
        return pd.concat(parts).reindex(projected.index)


def multiply(shares):
    return (1 + shares["corners"]) * (1 + shares["top_out"])


def find_versions(shares):
    """The version of an adjusted projection, or None. A top receiver out comes first."""
    versions = pd.Series(None, index=shares.index, dtype=object)
    versions[shares["corners"] != 0] = corners.VERSION
    versions[shares["top_out"] != 0] = top_receiver.VERSION
    return versions
