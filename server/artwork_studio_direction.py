"""Interpret a saved studio recipe consistently across image passes."""

from dataclasses import dataclass
import re


_RECIPE_HEADING = re.compile(r"(?:^|\n\n)Template recipe:\n")
_RECIPE_LINE = re.compile(
    r"^(Illustration|Composition|Frame|Rules panel|Lettering|Overart effects|Palette)(?: \[([a-z0-9-]+)\])?: (.+)$"
)
_OVERRIDE = "Custom direction (takes precedence over template styling): "
ARTWORK_DIRECTION_PRIORITY = (
    "Preserve the identified subject and the exact game fields. Apply any custom override to the styling it names. "
    "Composition controls the placement of existing forms; illustration controls rendering technique. "
    "Frame controls edge structure and the rules-panel choice controls the reading surface. "
    "Palettes color the illustration and ornaments without changing ink contrast, the rules panel, or mana symbols. "
    "Use only effects that connect to the actual subject, setting, or cut edge."
)


def artwork_brief_base(brief: str) -> str:
    return _RECIPE_HEADING.split(brief, maxsplit=1)[0].strip()


@dataclass(frozen=True, slots=True)
class ArtworkDirection:
    base: str
    parts: tuple[tuple[str, str, str], ...] = ()
    override: str = ""

    @classmethod
    def from_brief(cls, brief: str) -> "ArtworkDirection":
        pieces = _RECIPE_HEADING.split(brief, maxsplit=1)
        if len(pieces) == 1:
            return cls(pieces[0])
        base, recipe = pieces
        match = re.search(r"^" + re.escape(_OVERRIDE), recipe, re.MULTILINE)
        override = recipe[match.end():].strip() if match else ""
        if match:
            recipe = recipe[:match.start()]
        general = [base.strip()] if base.strip() else []
        parts = {}
        for line in recipe.splitlines():
            match = _RECIPE_LINE.fullmatch(line)
            if match:
                label, identifier, text = match.groups()
                parts[label] = (label, identifier or "", text)
            elif line.strip():
                general.append(line.strip())
        return cls("\n".join(general), tuple(parts.values()), override)

    @property
    def borderless(self) -> bool:
        return any(label == "Frame" and (
            identifier == "borderless" or text.startswith("Carry art to trim.")
        ) for label, identifier, text in self.parts)

    @property
    def glass_opacity(self) -> int | None:
        if re.search(r"\b(?:opaque|translucent|transparent|rules|panel|glass)\b", self.override, re.I):
            return None
        for label, identifier, text in self.parts:
            if label == "Rules panel":
                if identifier == "smoked-glass" or text.startswith("Use a smoked translucent rules panel."):
                    return 204
                if identifier == "frosted-glass" or text.startswith("Use pale frosted glass"):
                    return 217
        return None

    def for_pass(self, *groups: str, include_base: bool = True) -> str:
        notes = []
        if include_base and self.base:
            notes.append(self.base)
        notes.extend(f"{label}: {text}" for label, _, text in self.parts if not groups or label in groups)
        if self.override:
            notes.append("Custom styling override for relevant portions of this pass: " + self.override)
        return "\n".join(notes)
