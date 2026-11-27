"""Runtime configuration and default budgets (spec §17)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Budget:
    max_active_runs: int = 1
    max_patch_attempts: int = 3
    max_model_calls: int = 12
    run_wall_clock_s: int = 30 * 60
    check_timeout_s: int = 120
    max_source_bytes: int = 20 * 1024 * 1024
    max_source_files: int = 2000
    max_edit_files: int = 5
    max_changed_lines: int = 300
    max_output_bytes: int = 64 * 1024
    max_excerpt_bytes: int = 12 * 1024

    def as_dict(self) -> dict:
        return asdict(self)


@dataclass
class Settings:
    home: Path = field(default_factory=lambda: Path(os.environ.get("RENAT_HOME", PROJECT_ROOT / "renat-home")))
    executor: str = field(default_factory=lambda: os.environ.get("RENAT_EXECUTOR", "local"))
    repair_sprite: str = field(default_factory=lambda: os.environ.get("RENAT_REPAIR_SPRITE", ""))
    agent_sprite: str = field(default_factory=lambda: os.environ.get("RENAT_AGENT_SPRITE", ""))
    model_provider: str = field(default_factory=lambda: os.environ.get("RENAT_MODEL_PROVIDER", "ollama"))
    model: str = field(default_factory=lambda: os.environ.get("RENAT_MODEL", "renat-coder"))
    ollama_url: str = field(default_factory=lambda: os.environ.get("RENAT_OLLAMA_URL", "http://127.0.0.1:11434"))
    openai_base_url: str = field(default_factory=lambda: os.environ.get("RENAT_OPENAI_BASE_URL", ""))
    github_gateway: str = field(default_factory=lambda: os.environ.get(
        "RENAT_GITHUB_GATEWAY", "https://api.sprites.dev/v1/gateway/github"))
    wheelhouse: Path = field(default_factory=lambda: PROJECT_ROOT / "wheelhouse")
    wheelhouse_lock: Path = field(default_factory=lambda: PROJECT_ROOT / "wheelhouse.lock")
    # Disclosed override: RENAT_RUN_WALL_CLOCK_S (recorded in the run's budget record) for slow in-Sprite CPU models.
    budget: Budget = field(default_factory=lambda: Budget(
        run_wall_clock_s=int(os.environ.get("RENAT_RUN_WALL_CLOCK_S") or 30 * 60)))

    @property
    def db_path(self) -> Path:
        return self.home / "renat.sqlite3"

    @property
    def runs_dir(self) -> Path:
        return self.home / "runs"

    def ensure(self) -> None:
        self.home.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
