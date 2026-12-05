"""AXTree Accessibility Compactor: deterministic pruning and [ref=N] indexing."""
from .core import (
    AXTreeCompactor,
    CompactionResult,
    CompactNode,
    RefTarget,
    Viewport,
)

__version__ = "0.1.0"
__all__ = [
    "AXTreeCompactor",
    "CompactionResult",
    "CompactNode",
    "RefTarget",
    "Viewport",
]
