import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

EFFORTS = ("low", "medium", "high", "xhigh", "max")


@dataclass(frozen=True)
class Settings:
    model: str = "demo"
    claude_model: str = "claude-opus-5-6"
    effort: str = "medium"
    database: Path = Path("bookshop.db")

    def __post_init__(self) -> None:
        if self.model not in ("demo", "claude"):
            raise ValueError(f"BOOKSHOP_MODEL must be demo or claude, not {self.model!r}")
        if self.effort not in EFFORTS:
            raise ValueError(f"BOOKSHOP_EFFORT must be one of {EFFORTS}, not {self.effort!r}")


def from_environment(env: Mapping[str, str] = os.environ) -> Settings:
    return Settings(
        model=env.get("BOOKSHOP_MODEL", Settings.model),
        claude_model=env.get("BOOKSHOP_CLAUDE_MODEL", Settings.claude_model),
        effort=env.get("BOOKSHOP_EFFORT", Settings.effort),
        database=Path(env.get("BOOKSHOP_DB", Settings.database)),
    )
