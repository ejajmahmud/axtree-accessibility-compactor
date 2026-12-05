"""Core compaction algorithm for desktop and browser accessibility trees."""
from dataclasses import dataclass, field
from typing import Any, Dict, FrozenSet, List, Optional, Sequence, Tuple


INTERACTIVE_ROLES: FrozenSet[str] = frozenset({
    "button",
    "link",
    "textbox",
    "searchbox",
    "combobox",
    "listbox",
    "option",
    "checkbox",
    "radio",
    "switch",
    "slider",
    "spinbutton",
    "tab",
    "menuitem",
    "menuitemcheckbox",
    "menuitemradio",
    "treeitem",
    "gridcell",
})

LANDMARK_ROLES: FrozenSet[str] = frozenset({
    "rootwebarea",
    "application",
    "window",
    "dialog",
    "alertdialog",
    "alert",
    "banner",
    "navigation",
    "main",
    "form",
    "region",
    "table",
    "toolbar",
    "menu",
    "menubar",
    "tablist",
    "heading",
})

DECORATIVE_ROLES: FrozenSet[str] = frozenset({
    "none",
    "presentation",
    "generic",
    "div",
    "span",
    "group",
    "layouttable",
    "layouttablecell",
    "scrollbar",
    "separator",
    "image",
    "img",
})

TEXT_ROLES: FrozenSet[str] = frozenset({"statictext", "text", "label", "inlinetextbox"})


@dataclass(frozen=True)
class Viewport:
    """Screen or browser viewport dimensions in logical pixels."""

    width: int = 1280
    height: int = 720
    x: int = 0
    y: int = 0


@dataclass(frozen=True)
class BoundingBox:
    """Axis-aligned rectangle [x, y, width, height]."""

    x: int
    y: int
    width: int
    height: int

    @property
    def area(self) -> int:
        return max(0, self.width) * max(0, self.height)

    @property
    def center(self) -> Tuple[int, int]:
        return (self.x + self.width // 2, self.y + self.height // 2)

    def intersects(self, vp: Viewport) -> bool:
        if self.width <= 0 or self.height <= 0:
            return False
        x2 = self.x + self.width
        y2 = self.y + self.height
        return not (x2 <= vp.x or self.x >= vp.x + vp.width or y2 <= vp.y or self.y >= vp.y + vp.height)

    def to_list(self) -> List[int]:
        return [self.x, self.y, self.width, self.height]


@dataclass
class CompactNode:
    """Normalized and compacted accessibility node."""

    role: str
    name: str
    ref_id: Optional[int] = None
    value: Optional[str] = None
    bounds: Optional[BoundingBox] = None
    states: Tuple[str, ...] = ()
    children: List["CompactNode"] = field(default_factory=list)


@dataclass(frozen=True)
class RefTarget:
    """Deterministic target record for an assigned [ref=N] ID."""

    ref_id: int
    role: str
    name: str
    bounds: Optional[List[int]]
    center: Optional[Tuple[int, int]]
    states: Tuple[str, ...]
    path: str


@dataclass
class CompactionResult:
    """Output bundle from compacting an accessibility tree."""

    root: Optional[CompactNode]
    compact_text: str
    ref_map: Dict[int, RefTarget]
    raw_node_count: int
    kept_node_count: int
    ref_count: int

    @property
    def reduction_ratio(self) -> float:
        if self.raw_node_count == 0:
            return 0.0
        return round(1.0 - (self.kept_node_count / self.raw_node_count), 4)


def _parse_bounds(raw: Any) -> Optional[BoundingBox]:
    if raw is None:
        return None
    if isinstance(raw, (list, tuple)) and len(raw) == 4:
        return BoundingBox(int(round(raw[0])), int(round(raw[1])), int(round(raw[2])), int(round(raw[3])))
    if isinstance(raw, dict):
        if "width" in raw and "height" in raw:
            return BoundingBox(
                int(round(raw.get("x", 0))),
                int(round(raw.get("y", 0))),
                int(round(raw.get("width", 0))),
                int(round(raw.get("height", 0))),
            )
        if "right" in raw and "bottom" in raw:
            x = int(round(raw.get("left", 0)))
            y = int(round(raw.get("top", 0)))
            return BoundingBox(x, y, int(round(raw["right"] - x)), int(round(raw["bottom"] - y)))
    return None


def _clean_text(value: Any, max_len: int = 100) -> str:
    if value is None:
        return ""
    text = " ".join(str(value).split())
    if len(text) > max_len:
        return text[: max_len - 3] + "..."
    return text


def _extract_states(node: Dict[str, Any]) -> Tuple[str, ...]:
    states: List[str] = []
    raw_states = node.get("states")
    if isinstance(raw_states, (list, tuple, set)):
        for st in raw_states:
            s = str(st).strip().lower()
            if s and s not in states:
                states.append(s)
    for flag in ("disabled", "focused", "checked", "selected", "expanded", "required", "readonly", "modal"):
        val = node.get(flag)
        if val is True and flag not in states:
            states.append(flag)
        elif flag == "checked" and isinstance(val, str) and val.lower() == "mixed":
            states.append("mixed")
    return tuple(sorted(states))


class AXTreeCompactor:
    """Prunes noisy accessibility nodes and emits deterministic [ref=N] outlines."""

    def __init__(
        self,
        viewport: Optional[Viewport] = None,
        include_static_text: bool = True,
        max_name_len: int = 80,
        max_depth: int = 32,
        drop_offscreen: bool = True,
    ) -> None:
        self.viewport = viewport
        self.include_static_text = include_static_text
        self.max_name_len = max_name_len
        self.max_depth = max_depth
        self.drop_offscreen = drop_offscreen

    def _is_hidden(self, node: Dict[str, Any], bounds: Optional[BoundingBox]) -> bool:
        if node.get("hidden") is True or node.get("visible") is False:
            return True
        if node.get("ignored") is True:
            return True
        raw_states = {str(s).lower() for s in (node.get("states") or ())}
        if "invisible" in raw_states or "hidden" in raw_states or "offscreen" in raw_states:
            if self.drop_offscreen:
                return True
        if bounds is not None:
            if bounds.width <= 0 or bounds.height <= 0:
                return True
            if self.drop_offscreen and self.viewport is not None and not bounds.intersects(self.viewport):
                return True
        return False

    def _is_interactive(self, role: str, node: Dict[str, Any], states: Tuple[str, ...]) -> bool:
        if role in INTERACTIVE_ROLES:
            return True
        if node.get("focusable") is True or "focusable" in states or "clickable" in states:
            return role not in LANDMARK_ROLES or bool(_clean_text(node.get("name")))
        return False

    def _compact_rec(
        self,
        node: Dict[str, Any],
        depth: int,
        counter: List[int],
    ) -> List[CompactNode]:
        counter[0] += 1
        if depth > self.max_depth:
            return []

        role = str(node.get("role", "generic")).strip().lower() or "generic"
        name = _clean_text(node.get("name"), self.max_name_len)
        value = _clean_text(node.get("value"), self.max_name_len) or None
        bounds = _parse_bounds(node.get("bounds") or node.get("bbox"))
        states = _extract_states(node)

        if self._is_hidden(node, bounds):
            return []

        raw_children = node.get("children") or []
        compacted_children: List[CompactNode] = []
        seen_static_texts: set = set()
        for child in raw_children:
            if not isinstance(child, dict):
                continue
            for item in self._compact_rec(child, depth + 1, counter):
                if item.role in TEXT_ROLES and not item.children:
                    sig = item.name.lower()
                    if not sig or sig in seen_static_texts:
                        continue
                    seen_static_texts.add(sig)
                compacted_children.append(item)

        interactive = self._is_interactive(role, node, states)
        is_landmark = role in LANDMARK_ROLES
        is_text = role in TEXT_ROLES

        if is_text:
            if not self.include_static_text or not name:
                return compacted_children
            if compacted_children:
                return compacted_children
            return [CompactNode(role=role, name=name, bounds=bounds, states=states)]

        if role in DECORATIVE_ROLES and not interactive:
            if not name and not value:
                return compacted_children
            if len(compacted_children) == 1 and compacted_children[0].name == name:
                return compacted_children
            if not compacted_children and not name:
                return []

        # Collapse pure single-child unnamed landmarks only if generic/region noise
        if role in {"group", "region"} and not name and not interactive and len(compacted_children) == 1:
            return compacted_children

        if not interactive and not is_landmark and not name and not value and not compacted_children:
            return []

        # Deduplicate direct static text matching parent's own accessible name
        if name:
            filtered_children: List[CompactNode] = []
            for ch in compacted_children:
                if ch.role in TEXT_ROLES and not ch.children and ch.name == name:
                    continue
                filtered_children.append(ch)
            compacted_children = filtered_children

        return [
            CompactNode(
                role=role,
                name=name,
                value=value,
                bounds=bounds,
                states=states,
                children=compacted_children,
            )
        ]

    def _assign_refs(
        self,
        node: CompactNode,
        parent_path: str,
        ref_seq: List[int],
        ref_map: Dict[int, RefTarget],
        kept_counter: List[int],
        raw_interactive_hint: bool = False,
    ) -> None:
        kept_counter[0] += 1
        seg = f"{node.role}[{node.name[:24]}]" if node.name else node.role
        path = f"{parent_path}/{seg}" if parent_path else f"/{seg}"

        should_ref = node.role in INTERACTIVE_ROLES or "focusable" in node.states or "clickable" in node.states
        if should_ref or raw_interactive_hint:
            ref_seq[0] += 1
            rid = ref_seq[0]
            node.ref_id = rid
            ref_map[rid] = RefTarget(
                ref_id=rid,
                role=node.role,
                name=node.name,
                bounds=node.bounds.to_list() if node.bounds else None,
                center=node.bounds.center if node.bounds else None,
                states=node.states,
                path=path,
            )

        for child in node.children:
            self._assign_refs(child, path, ref_seq, ref_map, kept_counter)

    def _format_lines(self, node: CompactNode, indent: int, lines: List[str]) -> None:
        pad = "  " * indent
        parts = [f"[{node.role}]"]
        if node.ref_id is not None:
            parts.append(f"[ref={node.ref_id}]")
        if node.name:
            parts.append(repr(node.name))
        if node.value is not None:
            parts.append(f"val={node.value!r}")
        if node.states:
            parts.append(f"({', '.join(node.states)})")
        if node.bounds and node.ref_id is not None:
            cx, cy = node.bounds.center
            parts.append(f"@{cx},{cy}")
        lines.append(pad + " ".join(parts))
        for child in node.children:
            self._format_lines(child, indent + 1, lines)

    def compact(self, tree: Dict[str, Any]) -> CompactionResult:
        """Compact a raw accessibility tree dict and assign deterministic refs."""
        if not isinstance(tree, dict) or not tree:
            return CompactionResult(
                root=None,
                compact_text="",
                ref_map={},
                raw_node_count=0,
                kept_node_count=0,
                ref_count=0,
            )

        raw_counter = [0]
        roots = self._compact_rec(tree, 0, raw_counter)
        if not roots:
            return CompactionResult(
                root=None,
                compact_text="",
                ref_map={},
                raw_node_count=raw_counter[0],
                kept_node_count=0,
                ref_count=0,
            )

        root = roots[0] if len(roots) == 1 else CompactNode(role="root", name="", children=roots)
        ref_seq = [0]
        kept_counter = [0]
        ref_map: Dict[int, RefTarget] = {}
        self._assign_refs(root, "", ref_seq, ref_map, kept_counter)

        lines: List[str] = []
        self._format_lines(root, 0, lines)
        return CompactionResult(
            root=root,
            compact_text="\n".join(lines),
            ref_map=ref_map,
            raw_node_count=raw_counter[0],
            kept_node_count=kept_counter[0],
            ref_count=len(ref_map),
        )
