"""CLI for AXTree Accessibility Compactor."""
import argparse
import json
from typing import List, Optional
from .core import AXTreeCompactor, Viewport


def _parse_viewport(spec: str) -> Viewport:
    parts = spec.lower().split("x")
    if len(parts) != 2:
        raise argparse.ArgumentTypeError("Viewport must be WxH, e.g. 1280x720")
    return Viewport(width=int(parts[0]), height=int(parts[1]))


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Compact desktop/browser accessibility trees with deterministic [ref=N] IDs")
    parser.add_argument("--tree-file", help="Path to raw AXTree JSON file")
    parser.add_argument("--viewport", default="1280x720", help="Viewport WxH (default: 1280x720)")
    parser.add_argument("--no-static", action="store_true", help="Drop static text nodes")
    parser.add_argument("--format", choices=("text", "json"), default="text", help="Output format")
    args = parser.parse_args(argv)

    if args.tree_file:
        with open(args.tree_file, "r", encoding="utf-8") as fh:
            tree = json.load(fh)
    else:
        tree = {
            "role": "RootWebArea",
            "name": "Settings",
            "bounds": [0, 0, 1280, 720],
            "children": [
                {
                    "role": "generic",
                    "bounds": [0, 0, 1280, 720],
                    "children": [
                        {"role": "heading", "name": "Account", "bounds": [40, 30, 300, 32]},
                        {"role": "textbox", "name": "Display Name", "value": "Ada", "bounds": [40, 80, 260, 36], "focusable": True},
                        {"role": "button", "name": "Save", "bounds": [40, 140, 100, 36], "focusable": True},
                        {"role": "button", "name": "Invisible", "bounds": [0, 0, 0, 0], "hidden": True},
                        {"role": "button", "name": "Offscreen", "bounds": [2000, 100, 80, 30]},
                    ],
                }
            ],
        }

    vp = _parse_viewport(args.viewport)
    compactor = AXTreeCompactor(viewport=vp, include_static_text=not args.no_static)
    res = compactor.compact(tree)

    if args.format == "json":
        payload = {
            "raw_node_count": res.raw_node_count,
            "kept_node_count": res.kept_node_count,
            "ref_count": res.ref_count,
            "reduction_ratio": res.reduction_ratio,
            "refs": {
                str(k): {
                    "role": v.role,
                    "name": v.name,
                    "center": list(v.center) if v.center else None,
                    "states": list(v.states),
                }
                for k, v in res.ref_map.items()
            },
            "compact_text": res.compact_text,
        }
        print(json.dumps(payload, indent=2))
    else:
        print(res.compact_text)
        print(f"\n# nodes: {res.raw_node_count} -> {res.kept_node_count} ({res.ref_count} refs)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
