"""Render top named timings and a flame graph from an opt-in native capture."""

import argparse
from collections import defaultdict
from dataclasses import dataclass, field
import html
import json
from pathlib import Path
import re


SCOPE_NAME = re.compile(r"[a-zA-Z0-9_.-]+")


@dataclass
class Frame:
    children: dict = field(default_factory=dict)
    self_ns: int = 0
    calls: int = 0


def read_profile(path):
    raw = json.loads(path.read_text(encoding="utf-8"))
    if raw.get("version") != 1 or not isinstance(raw.get("timing"), dict):
        raise ValueError("unknown native timing report")
    root = Frame()
    paths = set()
    by_scope = defaultdict(lambda: {"calls": 0, "self_ns": 0, "inclusive_ns": 0})
    for row in raw["timing"]["paths"]:
        names = tuple(row["scopes"])
        if not names or names in paths or any(
            not isinstance(name, str) or not SCOPE_NAME.fullmatch(name) for name in names
        ):
            raise ValueError("invalid or duplicated timing scope path")
        paths.add(names)
        for field_name in ("calls", "self_ns", "inclusive_ns"):
            if type(row[field_name]) is not int or row[field_name] < 0:
                raise ValueError(f"invalid timing value {field_name}")
            by_scope[names[-1]][field_name] += row[field_name]
        if row["self_ns"] > row["inclusive_ns"] or row["calls"] == 0:
            raise ValueError("inconsistent timing row")
        node = root
        for name in names:
            node = node.children.setdefault(name, Frame())
        node.self_ns = row["self_ns"]
        node.calls = row["calls"]
    return raw, root, by_scope


def total_time(frame):
    return frame.self_ns + sum(total_time(child) for child in frame.children.values())


def folded(frame, names=()):
    if frame.self_ns:
        yield f"{';'.join(names)} {frame.self_ns}"
    for name, child in sorted(frame.children.items()):
        yield from folded(child, (*names, name))


def flamegraph(root):
    width, bar = 1200, 24
    content = []
    longest = 0

    def draw(frame, left, size, depth):
        nonlocal longest
        longest = max(longest, depth)
        total = total_time(frame)
        if not total:
            return
        for name, child in sorted(frame.children.items()):
            child_ns = total_time(child)
            child_width = size * child_ns / total
            if child_width >= 0.5:
                y = 52 + depth * bar
                color = 16 + sum(map(ord, name)) % 35
                title = html.escape(
                    f"{name} · {child_ns / 1_000_000:.3f} ms inclusive, "
                    f"{child.self_ns / 1_000_000:.3f} ms self, {child.calls:,} calls"
                )
                content.append(
                    f'<g><title>{title}</title><rect x="{left:.3f}" y="{y}" '
                    f'width="{child_width:.3f}" height="21" rx="2" '
                    f'fill="hsl({color}, 69%, 73%)"/>'
                )
                limit = int((child_width - 10) // 7)
                if limit >= 3:
                    label = name if len(name) <= limit else f"{name[:limit - 1]}…"
                    content.append(
                        f'<text x="{left + 5:.3f}" y="{y + 14}">{html.escape(label)}</text>'
                    )
                content.append("</g>")
                draw(child, left, child_width, depth + 1)
            left += child_width

    draw(root, 12, width - 24, 0)
    height = 65 + (longest + 1) * bar
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" aria-label="Native gameplay timing flame graph">'
        '<style>text{font:12px ui-monospace,monospace;fill:#292019}'
        '.title{font:600 18px system-ui,sans-serif}</style>'
        '<rect width="100%" height="100%" fill="#fbf7f1"/>'
        '<text x="12" y="23" class="title">Native gameplay timing</text>'
        '<text x="12" y="42">Calls nest downward. Width is aggregate instrumented wall time.</text>'
        + "".join(content)
        + "</svg>\n"
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profile", type=Path, required=True)
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    profile, root, by_scope = read_profile(args.profile)
    rows = [{"scope": name, **stats} for name, stats in by_scope.items()]
    result = {
        "version": 1,
        "policy": profile.get("policy"),
        "workers": profile.get("workers"),
        "attempts": profile.get("attempts"),
        "catalog_fingerprint": profile.get("catalog_fingerprint"),
        "omitted_spans": profile["timing"]["omitted_spans"],
        "recorded_wall_ns": total_time(root),
        "top20_self": sorted(rows, key=lambda row: (-row["self_ns"], row["scope"]))[:20],
        "top20_inclusive": sorted(rows, key=lambda row: (-row["inclusive_ns"], row["scope"]))[:20],
    }
    args.output_dir.mkdir(parents=True)
    for name, text in (
        ("top20.json", json.dumps(result, indent=2) + "\n"),
        ("scopes.folded", "\n".join(folded(root)) + "\n"),
        ("flame.svg", flamegraph(root)),
    ):
        (args.output_dir / name).write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main()
