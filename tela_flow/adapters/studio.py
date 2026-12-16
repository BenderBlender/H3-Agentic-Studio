"""Dependency-injected bridge between Tela Flow and Tela Studio (`studio/app.py`)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable


@dataclass
class StudioServices:
    queue: Any = None
    tasks: Any = None
    thermal: Any = None
    warm_server: Any = None
    load_config: Callable[[], dict[str, Any]] | None = None
    run_doctor: Callable[[str], dict[str, Any]] | None = None
    compile_video: Callable[..., dict[str, Any]] | None = None
    thermal_env: Callable[..., dict[str, str]] | None = None

    def runtime_context(self) -> dict[str, Any]:
        cfg = self.load_config() if self.load_config else {}
        return {"config": cfg}
