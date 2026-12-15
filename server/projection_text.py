"""Compact repeated, authorized display text for negotiated game streams."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable
from typing import Any

DISPLAY_TEXT_PROTOCOL = "commander.display-text.v1"
_MIN_REPEAT_LENGTH = 128
_TEXT_PATH = "/display_v1/text"
_DISPLAY_PATH = "/display_v1"


def _legacy_rules_path(path: str) -> bool:
    if not path.endswith("/o"):
        return False
    parts = path.split("/")
    return len(parts) == 6 and parts[1] == "players" and parts[3] == "bf"


def _rewrite_display(value: Any, replace: Callable[[Any], Any]) -> Any:
    if not isinstance(value, dict) or value.get("text_mode") != "override" or "text" not in value:
        return value
    replacement = replace(value["text"])
    return value if replacement is value["text"] else {**value, "text": replacement}


def _walk_state(value: Any, replace: Callable[[Any], Any]) -> Any:
    if isinstance(value, list):
        updated = None
        for index, item in enumerate(value):
            child = _walk_state(item, replace)
            if child is not item:
                if updated is None:
                    updated = value.copy()
                updated[index] = child
        return value if updated is None else updated
    if not isinstance(value, dict):
        return value
    updated = None
    for name, item in value.items():
        if name == "display_v1":
            child = _rewrite_display(item, replace)
        elif name == "o" and isinstance(value.get("id"), str) and not value.get("fd") and value.get("n") != "?":
            child = replace(item)
        else:
            child = _walk_state(item, replace)
        if child is not item:
            if updated is None:
                updated = value.copy()
            updated[name] = child
    return value if updated is None else updated


def _rewrite_packet(packet: dict[str, Any], replace: Callable[[Any], Any]) -> dict[str, Any]:
    if packet.get("mode") == "full":
        state = packet.get("state")
        updated = _walk_state(state, replace)
        return packet if updated is state else {**packet, "state": updated}
    if packet.get("mode") != "delta":
        return packet
    changes = packet.get("patch") or ()
    patch = None
    for index, change in enumerate(changes):
        if change["op"] == "remove":
            continue
        value, path = change["value"], change["path"]
        if path.endswith(_TEXT_PATH) or _legacy_rules_path(path):
            updated = replace(value)
        elif path.endswith(_DISPLAY_PATH):
            updated = _rewrite_display(value, replace)
        else:
            updated = _walk_state(value, replace)
        if updated is not value:
            if patch is None:
                patch = list(changes)
            patch[index] = {**change, "value": updated}
    return packet if patch is None else {**packet, "patch": patch}


def projection_with_display_text(frame: dict[str, Any], enabled: bool) -> dict[str, Any]:
    """Encode a transport frame without rewriting the packet held by the view owner."""
    if not enabled:
        return frame
    packet = frame["packet"]
    counts: Counter[str] = Counter()

    def count_text(text: Any) -> Any:
        if isinstance(text, str) and len(text) >= _MIN_REPEAT_LENGTH:
            counts[text] += 1
        return text

    _rewrite_packet(packet, count_text)
    texts = [text for text, count in counts.items() if count > 1]
    if not texts:
        return frame
    refs = {text: index for index, text in enumerate(texts)}

    def replace_text(text: Any) -> Any:
        index = refs.get(text) if isinstance(text, str) else None
        return text if index is None else {"text_ref": index}

    return {**frame, "packet": _rewrite_packet(packet, replace_text), "display_texts_v1": texts}
