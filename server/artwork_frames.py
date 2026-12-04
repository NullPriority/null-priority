"""Validated display settings captured by an approved artwork revision."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Literal, cast


RulesTreatment = Literal["paper", "glass", "over-art"]
_COLORS = ("edge", "metal", "inlay", "paper")
_TREATMENTS = {"paper", "glass", "over-art"}
_HEX_COLOR = re.compile(r"#[0-9A-Fa-f]{6}")
_FRAME_LINE = re.compile(
    r"^Frame template:[ \t]*enamel[ \t]+(#[0-9a-f]{6})[ \t]+(#[0-9a-f]{6})"
    r"[ \t]+(#[0-9a-f]{6})[ \t]+(#[0-9a-f]{6})[ \t]*$",
    re.ASCII | re.IGNORECASE | re.MULTILINE,
)
_RULES_LINE = re.compile(
    r"^Rules treatment:[ \t]*(paper|glass|over-art)[ \t]*$",
    re.ASCII | re.IGNORECASE | re.MULTILINE,
)


@dataclass(frozen=True, slots=True)
class ArtworkFrame:
    edge: str
    metal: str
    inlay: str
    paper: str
    rules: RulesTreatment

    def payload(self) -> dict[str, str | int]:
        return {
            "version": 1, "template": "enamel", "edge": self.edge, "metal": self.metal,
            "inlay": self.inlay, "paper": self.paper, "rules": self.rules,
        }

    def serialized(self) -> str:
        return json.dumps(self.payload(), sort_keys=True, separators=(",", ":"))

    @classmethod
    def from_brief(cls, brief: str) -> ArtworkFrame | None:
        text = brief.replace("\r\n", "\n")
        frame = _FRAME_LINE.search(text)
        if frame is None:
            return None
        rules = _RULES_LINE.search(text)
        return cls(*(color.upper() for color in frame.groups()),
                   cast(RulesTreatment, rules.group(1).lower() if rules is not None else "paper"))

    @classmethod
    def from_storage(cls, encoded: str | None) -> ArtworkFrame | None:
        if encoded is None:
            return None
        try:
            value = json.loads(encoded)
        except (TypeError, ValueError):
            return None
        if not isinstance(value, dict) or set(value) != {"version", "template", "rules", *_COLORS}:
            return None
        if type(value["version"]) is not int or value["version"] != 1 or value["template"] != "enamel":
            return None
        colors = [value[key] for key in _COLORS]
        if any(not isinstance(color, str) or _HEX_COLOR.fullmatch(color) is None for color in colors):
            return None
        treatment = value["rules"]
        if not isinstance(treatment, str) or treatment not in _TREATMENTS:
            return None
        return cls(*(color.upper() for color in colors), cast(RulesTreatment, treatment))


ARTWORK_MIN_ZOOM = 100
ARTWORK_MAX_ZOOM = 200


@dataclass(frozen=True, slots=True)
class ArtworkCrop:
    x: int = 50
    y: int = 50
    zoom: int = ARTWORK_MIN_ZOOM

    def __post_init__(self) -> None:
        if any(type(value) is not int or not 0 <= value <= 100 for value in (self.x, self.y)):
            raise ValueError("Artwork position must be a whole percentage.")
        if type(self.zoom) is not int or not ARTWORK_MIN_ZOOM <= self.zoom <= ARTWORK_MAX_ZOOM:
            raise ValueError("Artwork zoom must be between 100% and 200%.")

    def payload(self) -> dict[str, int]:
        return {"x": self.x, "y": self.y, "zoom": self.zoom}

    def serialized(self) -> str:
        return json.dumps({"version": 1, **self.payload()}, separators=(",", ":"))

    @classmethod
    def from_storage(cls, encoded: str | None) -> ArtworkCrop | None:
        if encoded is None:
            return None
        try:
            value = json.loads(encoded)
            if not isinstance(value, dict) or set(value) != {"version", "x", "y", "zoom"}:
                return None
            if type(value["version"]) is not int or value["version"] != 1:
                return None
            return cls(value["x"], value["y"], value["zoom"])
        except (TypeError, ValueError):
            return None
