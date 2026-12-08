"""Interpret a saved studio recipe consistently across image passes."""

from dataclasses import dataclass
from typing import Literal
import re


_RECIPE_HEADING = re.compile(r"(?:^|\n\n)Template recipe:\n")
_RECIPE_LINE = re.compile(
    r"^(Illustration|Style blend|Composition|Frame|Rules panel|Lettering|Overart effects|Palette|Lighting|Surface)(?: \[([a-z0-9-]+)\])?: (.+)$"
)
_OVERRIDE = "Custom direction (takes precedence over template styling): "
ARTWORK_DIRECTION_PRIORITY = (
    "Preserve the identified subject and the exact game fields. Apply any custom override to the styling it names. "
    "Use the illustration medium and the palette across the whole image, including the main subject. "
    "A template supplies a visual treatment. Adapt example props, poses or scenery to the actual subject, "
    "or omit them when they do not fit. Keep this recipe's rendering technique, palette, frame geometry, "
    "rules treatment and lettering hierarchy consistent across the deck. Composition and motifs may vary by card. "
    "Follow the selected frame and rules treatment, even if the reference printing uses different ones. "
    "Fit the treatment to this face's actual printed structure. Use layout examples such as chapters, loyalty rows, "
    "or split panels only if the canonical fields call for them. Use the canonical fields for which symbols to draw, "
    "their count, and their field placement. Keep functional symbols and ink contrast independent of the art palette."
)


_DISTANCES = {
    "restyle": (
        "Retain the source scene and broad composition if an image is supplied. Repaint the subject and "
        "setting in the recipe's medium, palette and lighting across the entire illustration."
    ),
    "recompose": (
        "Use a supplied image only to identify recognizable subject features. Change the viewpoint, arrangement "
        "and staging. Build the scene anew in the recipe's medium. Discard the source card's layout."
    ),
    "new-scene": (
        "Design a new illustration from the subject, type, and creative brief. Choose a different viewpoint, "
        "setting and arrangement. If a reference image is supplied, use it for identifying features only. "
        "Avoid reconstructing any familiar printing's composition. Make the recipe's medium and visual motif "
        "part of the subject and scene, from the start."
    ),
    "interpretive": (
        "Interpret the card in a new visual metaphor. You can change the viewpoint, setting, narrative moment, "
        "and literal depiction. Keep cues that tie the image to the named subject or its role. Use any supplied "
        "image for those cues alone. Use the recipe's medium and visual motif throughout the illustration."
    ),
}

_BLEND = {
    "background": "use the secondary style only for the background, keeping the focal subject in the primary style",
    "subject": "use the secondary style only on the focal subject, keeping the environment in the primary style",
    "texture": "use the secondary style as fine surface and print texture, keeping the primary forms and light",
}
_EFFECT = re.compile(r"^(behind|front|weave)/(subtle|balanced|bold)/(auto|left|right|top|bottom); (.+)$")
_DEPTH = {
    "behind": "Keep it in the illustrated scene behind the frame. It must not cover any rail or lettering.",
    "front": "Let the connected effect visibly eclipse the chosen frame edge and reach toward trim. Leave all lettering clear.",
    "weave": "Show one connected form occluded by a frame detail, then reappearing clearly over a separate edge.",
}
_STRENGTH = {
    "subtle": "Use a small, quiet accent.",
    "balanced": "Use a readable accent in proportion to the subject.",
    "bold": "Give it an unmistakable silhouette at card size and a broad crossing; preserve the focal subject and print zones.",
}


def _effect_depth(text: str) -> str:
    placement = _EFFECT.fullmatch(text)
    return placement[1] if placement else "weave"


def _describe_direction(label: str, text: str) -> str:
    if label == "Style blend":
        target, _, detail = text.partition("; ")
        if target in _BLEND and detail:
            return _BLEND[target] + ". Secondary treatment: " + detail
    if label == "Overart effects":
        placement = _EFFECT.fullmatch(text)
        if placement:
            depth, strength, edge, detail = placement.groups()
            position = "" if edge == "auto" else f" Place this effect near the {edge} edge."
            return f"{detail} Placement controls take precedence. {_DEPTH[depth]} {_STRENGTH[strength]}{position}"
    return text

def artwork_brief_base(brief: str) -> str:
    return _RECIPE_HEADING.split(brief, maxsplit=1)[0].strip()


@dataclass(frozen=True, slots=True)
class ArtworkDirection:
    base: str
    parts: tuple[tuple[str, str, str], ...] = ()
    override: str = ""
    creative_distance: str | None = None
    deck_style: str = ""
    lettering_integration: int | None = None
    subject_direction: str = ""

    @property
    def composition_guidance(self) -> str:
        return _DISTANCES.get(self.creative_distance, "")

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
        distance = None
        deck_style = ""
        lettering_integration = None
        subject_direction = ""
        for line in recipe.splitlines():
            if line.startswith("Subject direction: "):
                subject_direction = line.removeprefix("Subject direction: ").strip()
                continue
            if integration := re.fullmatch(r"Lettering integration: ([0-9]|[1-9][0-9]|100)", line):
                lettering_integration = int(integration[1])
                continue
            if line.startswith("Deck style: "):
                deck_style = line.removeprefix("Deck style: ").strip()
                continue
            if line.startswith("Creative distance: "):
                setting = line.removeprefix("Creative distance: ")
                if setting in _DISTANCES:
                    distance = setting
                    continue
            match = _RECIPE_LINE.fullmatch(line)
            if match:
                label, identifier, text = match.groups()
                key = (label, identifier) if label == "Overart effects" else (label, None)
                if label != "Overart effects" or key in parts or sum(k[0] == label for k in parts) < 3:
                    parts[key] = (label, identifier or "", text)
            elif line.strip():
                general.append(line.strip())
        return cls("\n".join(general), tuple(parts.values()), override, distance, deck_style, lettering_integration, subject_direction)

    @property
    def borderless(self) -> bool:
        return any(label == "Frame" and (
            identifier == "borderless" or text.startswith("Carry art to trim.")
        ) for label, identifier, text in self.parts)

    @property
    def integrated_lettering(self) -> bool:
        if self.lettering_integration is not None:
            return self.lettering_integration >= 75
        return any(label == "Lettering" and identifier.startswith("inscribed-")
                   and identifier.endswith("-lettering") for label, identifier, _ in self.parts)

    @property
    def art_led_panel(self) -> bool:
        return any(label == "Rules panel" and identifier in {
            "bare-inscription", "side-caption", "luminous-baseline", "negative-space",
            "panel-veil-continuous", "panel-clear-seamless", "panel-matte-continuous",
        } for label, identifier, _ in self.parts)

    @property
    def glass_opacity(self) -> int | None:
        if re.search(r"\b(?:opaque|translucent|transparent|rules|panel|glass)\b", self.override, re.I):
            return None
        for label, identifier, text in self.parts:
            if label == "Rules panel":
                if identifier == "panel-veil-continuous":
                    return 96
                if identifier == "panel-clear-seamless":
                    return 24
                if identifier == "panel-matte-continuous":
                    return 72
                if identifier == "smoked-glass" or text.startswith("Use a smoked translucent rules panel."):
                    return 204
                if identifier == "frosted-glass" or text.startswith("Use pale frosted glass"):
                    return 217
        return None

    @property
    def needs_foreground(self) -> bool:
        effects = [text for label, _, text in self.parts if label == "Overart effects"]
        return not effects or any(_effect_depth(text) != "behind" for text in effects)

    @property
    def rigid_foreground(self) -> bool:
        crossing = [identifier for label, identifier, text in self.parts
                    if label == "Overart effects" and _effect_depth(text) != "behind"]
        return bool(crossing) and all(identifier == "sword-weave" for identifier in crossing)

    def for_pass(self, *groups: str, include_base: bool = True, foreground_only: bool = False) -> str:
        notes = []
        if include_base and self.base:
            notes.append(self.base)
        if include_base and self.deck_style and (not groups or "Illustration" in groups):
            notes.append("Deck style: " + self.deck_style)
        if self.subject_direction and (not groups or {"Illustration", "Composition"}.intersection(groups)):
            notes.append("Focal subject (controls what to depict): " + self.subject_direction)
        for label, _, text in self.parts:
            if groups and label not in groups:
                continue
            if foreground_only and label == "Overart effects" and _effect_depth(text) == "behind":
                continue
            notes.append(f"{label}: {_describe_direction(label, text)}")
        if self.lettering_integration is not None and (not groups or {"Lettering", "Rules panel", "Frame"}.intersection(groups)):
            level = self.lettering_integration
            if level < 25:
                treatment = "Use clearly separate, calm title and rules fields with crisp boundaries."
            elif level < 75:
                treatment = ("Shape the title and rules fields from the artwork's own material. Continue its grain and "
                             "ornament across their edges while keeping the reading areas quiet.")
            else:
                treatment = ("Set the title and rules into quiet surfaces in the scene. Let the surrounding forms shape the "
                             "reading areas and carry the artwork continuously to trim. Keep every glyph clear.")
            notes.append(f"Lettering integration ({level}/100): {treatment} Preserve all canonical text and symbols.")
        if self.override:
            notes.append("Custom styling override for relevant portions of this pass: " + self.override)
        return "\n".join(notes)

StudioFocus = Literal["foreground", "effects", "style", "frame", "lighting", "composition", "lettering"]
_STUDIO_EDIT = {
    "foreground": (("Overart effects",), "Change only the front effects or cutout. It must register against the supplied frame and existing subject."),
    "effects": (("Overart effects",), "Change only the specified effects and their depth. Keep the character, art composition, frame material, and typography."),
    "style": (("Illustration", "Style blend", "Surface"), "Change only illustration technique and texture. Retain subject, pose, lighting direction, framing, and all printed fields."),
    "frame": (("Frame", "Rules panel"), "Change the rails, corner details, or reading surface named in the notes. Keep the illustration and lettering positions."),
    "lighting": (("Palette", "Lighting"), "Change only lighting and color within the art. Preserve standard mana colors, ink contrast, composition, and structural edges."),
    "composition": (("Composition",), "Reposition or scale only the stated art elements within the trim. Keep the same subject anatomy, framing elements, and printed zones."),
    "lettering": (("Lettering",), "Change only spacing, type style, or text contrast. Preserve the entire painted image, frame, and printed card facts."),
}


def studio_edit_direction(focus: StudioFocus, direction: ArtworkDirection) -> str:
    groups, constraint = _STUDIO_EDIT[focus]
    scoped = direction.for_pass(*groups, include_base=False, foreground_only=focus == "foreground")
    return constraint + ("\nRecipe guidance for this adjustment: " + scoped if scoped else "")
