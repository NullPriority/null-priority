"""Closed layer-three snapshots for resolution-created text exchanges (CR 701.12h)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass

from .abilities import ActivatedAbility
from .ability_fragments import canonical_ability_fragment_dicts, canonical_ability_fragments
from .continuous_effect_model import (
    ContinuousEffectDuration, ContinuousEffectError, ContinuousEffectOrigin,
    ContinuousObjectIdentity, Layer, TextTransfer,
)
from .object_predicate import ObjectQuerySpec
from .replacement.immutable import thaw_value


CAPABILITY = "trigger.etb.exchange_text_boxes_duration"
OPERATION = "exchange_text_boxes_duration"
SET_TEXT = "set_captured_text_box"
DEPENDENCIES = (
    CAPABILITY, "trigger.event.normalized_zone_change", "trigger.effect.fixed_event",
    "trigger.placement.apnap", "target.revalidate_resolution",
)
TEMPLATE = "entry-exchange-text-boxes-v1"
MECHANIC = "fixed-text-box-exchange"
MECHANICS = (
    MECHANIC, "cr-603-handling-triggered-abilities", "cr-115-targets", "cr-611-continuous-effects",
)
_DURATION = ContinuousEffectDuration.UNTIL_SOURCE_BATTLEFIELD_EXIT
_MASK = TextTransfer.EXCHANGE_BOXES.value


def target_schema():
    return {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 2}


def exchange_instruction():
    return {
        "op": OPERATION, "schema_version": 1, "mode": _MASK,
        "duration": _DURATION.value, "left": "$target.0", "right": "$target.1",
    }


def validate_instruction(effect, *, resolved=False):
    expected = exchange_instruction()
    if not isinstance(effect, Mapping) or set(effect) != set(expected):
        raise ValueError("Text exchange requires a closed instruction")
    if type(effect["schema_version"]) is not int:
        raise ValueError("Text exchange requires a typed version")
    if resolved:
        for field in ("left", "right"):
            ref = effect[field]
            if ref is not None and (type(ref) is not str or not ref or ref.startswith("$")):
                raise ValueError("Text exchange requires resolved creature references")
            expected[field] = ref
        if effect["left"] is not None and effect["left"] == effect["right"]:
            raise ValueError("Text exchange requires distinct creatures")
    if dict(effect) != expected:
        raise ValueError("Text exchange target order, duration, mask or version changed")
    return effect["left"], effect["right"]


@dataclass(frozen=True, slots=True)
class TextBoxExchangeIntent:
    actor: str
    stack_ref: str
    program_key: str
    source: ContinuousObjectIdentity
    recipients: tuple[ContinuousObjectIdentity, ContinuousObjectIdentity]
    refs: tuple[str, str]

    def __post_init__(self):
        if (type(self.refs) is not tuple or type(self.recipients) is not tuple
                or len(self.refs) != 2 or len(self.recipients) != 2
                or not all(type(value) is str and value for value in (
                    self.actor, self.stack_ref, self.program_key, *self.refs))
                or not all(type(value) is ContinuousObjectIdentity for value in (self.source, *self.recipients))
                or self.refs[0] == self.refs[1]
                or self.recipients[0].object_id == self.recipients[1].object_id):
            raise ValueError("Text exchange requires an original source and two distinct target incarnations")

    def commit_payload(self):
        """Freeze only the announced identities. The live owner captures both boxes."""
        return {
            **exchange_instruction(), "left": self.refs[0], "right": self.refs[1],
            "binding": {
                "actor": self.actor, "stack_ref": self.stack_ref, "program_key": self.program_key,
                "source": self.source.to_dict(), "recipients": [key.to_dict() for key in self.recipients],
            },
        }

    @classmethod
    def from_commit(cls, effect, *, actor, operation):
        if type(effect) is not dict or type(operation) is not str or operation != OPERATION:
            raise ValueError("Text exchange requires the registered commit operation")
        instruction = dict(effect)
        binding = instruction.pop("binding", None)
        refs = validate_instruction(instruction, resolved=True)
        if (type(binding) is not dict or set(binding) != {
                "actor", "stack_ref", "program_key", "source", "recipients",
        } or type(actor) is not str or actor != binding["actor"]
                or type(binding["recipients"]) is not list or len(binding["recipients"]) != 2):
            raise ValueError("Malformed announced text exchange")
        return cls(
            binding["actor"], binding["stack_ref"], binding["program_key"],
            ContinuousObjectIdentity.from_dict(binding["source"]),
            tuple(ContinuousObjectIdentity.from_dict(key) for key in binding["recipients"]), refs,
        )


@dataclass(frozen=True, slots=True)
class CapturedTextBox:
    """Neither re-evaluation nor reload reads the original donor."""

    source: ContinuousObjectIdentity
    recipient: ContinuousObjectIdentity
    donor: ContinuousObjectIdentity
    text: str
    executable_text: str
    display_only: bool
    abilities: tuple[str, ...]
    ability_fragments: tuple
    activated_abilities: tuple[ActivatedAbility, ...]

    def __post_init__(self):
        if (not all(type(key) is ContinuousObjectIdentity for key in (self.source, self.recipient, self.donor))
                or self.recipient.object_id == self.donor.object_id
                or type(self.text) is not str or type(self.executable_text) is not str
                or type(self.display_only) is not bool or self.display_only and self.executable_text
                or not all(type(rows) is tuple for rows in (
                    self.abilities, self.ability_fragments, self.activated_abilities))
                or not all(type(name) is str and name for name in self.abilities)
                or not all(type(row) is ActivatedAbility for row in self.activated_abilities)):
            raise ContinuousEffectError("Malformed captured rules-text fields")

    def to_dict(self):
        return {
            "schema_version": 1, "mode": _MASK, "source": self.source.to_dict(),
            "recipient": self.recipient.to_dict(), "donor": self.donor.to_dict(),
            "text": self.text, "executable_text": self.executable_text, "display_only": self.display_only,
            "abilities": list(self.abilities),
            "ability_fragments": canonical_ability_fragment_dicts(self.ability_fragments),
            "activated_abilities": [ability.to_dict() for ability in self.activated_abilities],
        }

    @classmethod
    def from_dict(cls, value):
        fields = {"schema_version", "mode", "source", "recipient", "donor", "text",
                  "executable_text", "display_only", "abilities", "ability_fragments", "activated_abilities"}
        if (not isinstance(value, Mapping) or set(value) != fields or type(value["schema_version"]) is not int
                or value["schema_version"] != 1 or value["mode"] != _MASK
                or any(not isinstance(value[key], (list, tuple))
                       for key in ("abilities", "ability_fragments", "activated_abilities"))):
            raise ContinuousEffectError("Malformed text exchange mask, version or fields")
        try:
            raw = thaw_value(value)
            box = cls(
                *(ContinuousObjectIdentity.from_dict(raw[key]) for key in ("source", "recipient", "donor")),
                raw["text"], raw["executable_text"], raw["display_only"], tuple(raw["abilities"]),
                canonical_ability_fragments(raw["ability_fragments"]),
                tuple(ActivatedAbility.from_dict(row) for row in raw["activated_abilities"]),
            )
            if box.to_dict() != raw:
                raise ValueError("Noncanonical captured abilities")
            return box
        except (KeyError, TypeError, ValueError, AttributeError) as exc:
            raise ContinuousEffectError("Malformed captured text") from exc


def is_captured_text_effect(effect, locked):
    """Only the resolving owner may bind the payload to the stated incarnation."""
    if (effect.origin is not ContinuousEffectOrigin.RESOLUTION or effect.layer is not Layer.TEXT
            or effect.sublayer != "3" or effect.duration is not _DURATION or len(locked) != 1
            or len(effect.operations) != 1 or effect.operations[0].op != SET_TEXT
            or effect.operations[0].field is not None or effect.characteristic_defining
            or effect.applies != ObjectQuerySpec(zones=("battlefield",))):
        return False
    box = CapturedTextBox.from_dict(effect.operations[0].value)
    return (box.source == effect.duration_source and box.source.object_id == effect.source_id
            and locked == (box.recipient,))


def apply_captured_text_box(state, value):
    box = CapturedTextBox.from_dict(value)
    from .all_colors import AllColorsCharacteristicDefinitionSpec
    from .characteristic_fragment_models import ColorlessCharacteristicDefinitionSpec
    from .rules.face_characteristic_values import printed_face_colors

    # A catalog color may already reflect the outgoing definition. Restore
    # the recipient's own symbols and indicator before layer five runs.
    if any(isinstance(fragment, (AllColorsCharacteristicDefinitionSpec, ColorlessCharacteristicDefinitionSpec))
           for fragment in state.ability_fragments):
        state.colors = set(printed_face_colors({
            "mana_cost": state.mana_cost, "color_indicator": state.color_indicator,
        }))
    state.text = box.text
    state.executable_text = box.executable_text
    state._display_only = box.display_only
    state.abilities = list(box.abilities)
    state.ability_fragments = list(box.ability_fragments)
    state.activated_abilities = list(box.activated_abilities)
