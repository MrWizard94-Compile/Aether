"""Resolve the CMSP differential baseline without substituting an invalid explicit pin."""
import os
from pathlib import Path


def checkout(parent: Path) -> Path:
    current = os.environ.get("AETHER_CMSP_CHECKOUT")
    legacy = os.environ.get("AETHER_CGP_CHECKOUT")
    if current and legacy and Path(current).resolve() != Path(legacy).resolve():
        raise ValueError("Conflicting CMSP checkout overrides")
    if current or legacy:
        return Path(current or legacy)
    canonical = parent / "Composable-Modularized-Software-Platform"
    if canonical.exists():
        return canonical
    return parent / "Composable-Game-Platform"
