from collections.abc import Mapping
from typing import Any

from ConfigSpace import Configuration

from acclingo.tae.clasp_tae import ClaspTAE, RunnerResult


class TemplateTAE(ClaspTAE):
    """Starting point for a custom target runner."""

    def run(
        self,
        config: Configuration | Mapping[str, Any],
        instance: str | None = None,
        budget: float | None = None,
        seed: int | None = None,
        additional_info: dict[str, Any] | None = None,
    ) -> RunnerResult:
        """Execute a target trial and return its SMAC result."""
        raise NotImplementedError("Implement the solver invocation and return its cost")
