"""Shared-mechanic runtime for Morph turn-face-up triggers (p2-morph-flip).

Covers the four turn-face-up trigger families:
- Willbender (#226): change the target of target spell or ability with a single target.
- Chromeshell Crab: optionally exchange control of target creature you control and
  target creature an opponent controls.
- Kheru Spellsnatcher: counter target spell; if countered this way, exile it and
  grant the trigger controller permission to cast it without paying its mana cost
  for as long as it remains exiled (allow_land=False).
- Bane of the Living (#204): all creatures get -X/-X until end of turn, where X is
  the announced value paid for its Morph {X}{B}{B} cost (CR 702.37f; 0 if turned
  face up without paying a variable-X morph cost).

All four share:
- ``permanent.turned_face_up`` source-filtered event normalization (CR 708.8 / 603.2)
- closed versioned trigger binding serialization (``to_dict`` / ``from_dict``)
- multiplayer privacy guards (face-down hidden identity before turning face up)
- delegation to existing engine primitives (``RetargetStackItemIntent``,
  ``execute_permanent_control_exchange``, ``counter_stack_item``,
  ``create_resolution_continuous_effect``).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
import re
from typing import Any

from ..continuous_effect_state import (
    ContinuousEffectDuration,
    ResolutionEffectSource,
    create_resolution_continuous_effect,
)
from ..control_effects import execute_permanent_control_exchange
from ..control_exchange_model import (
    PERMANENT_CONTROL_EXCHANGE_CAPABILITY,
    PERMANENT_CONTROL_EXCHANGE_DEPENDENCIES,
)
from ..errors import GameRuleError
from ..face_up_effect_model import TURN_FACE_UP_EVENT
from ..impulse_access_model import ImpulseAccessDuration
from ..continuous_effects import ContinuousOperation, Layer
from ..model import StackItem
from ..morph import (
    TURN_UP_ANNOUNCED_X_FIELD,
    VARIABLE_X_MORPH_CAPABILITY_ID,
    current_morph_turn_up_x,
    public_face_down_status,
)
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.control_intents import ExchangePermanentControlIntent
from ..semantic_runtime.intents import RetargetStackItemIntent
from ..stack_counter import counter_stack_item
from ..stack_target_change_model import (
    SingleStackTargetChangeSpec,
    matches_single_announced_stack_target,
)
from .counter_spelljack import counter_spelljack_target_schema
from .target_announcements import dispatch_target_announcements


MORPH_FLIP_MECHANIC_FAMILY = "p2-morph-flip"
MORPH_FLIP_TRIGGER_EVENT = TURN_FACE_UP_EVENT
MORPH_FLIP_TRIGGER_OPERATION = "resolve_morph_flip_trigger"

CAPABILITY_RETARGET_SINGLE_TARGET = "trigger.turn_face_up.retarget_single_target"
CAPABILITY_OPTIONAL_CONTROL_EXCHANGE = "trigger.turn_face_up.optional_control_exchange"
CAPABILITY_COUNTER_EXILE_FREE_CAST = "trigger.turn_face_up.counter_exile_free_cast"
CAPABILITY_ALL_CREATURES_MINUS_X = "trigger.turn_face_up.all_creatures_minus_x"

_SPELL_STACK_KINDS = frozenset({"spell", "spell_copy"})


class MorphFlipTriggerKind(StrEnum):
    RETARGET_SINGLE_STACK_ITEM = "retarget_single_stack_item"
    EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE = "exchange_control_own_and_opponent_creature"
    COUNTER_SPELL_EXILE_FREE_CAST = "counter_spell_exile_free_cast"
    ALL_CREATURES_MINUS_X = "all_creatures_minus_x"


def _own_and_opponent_creature_target_schema() -> dict[str, Any]:
    creature = {"zones": ["battlefield"], "categories": ["permanent"], "types_any": ["creature"], "count": 1}
    return {
        "groups": [
            {**creature, "id": "own_creature", "controller_relation": "you"},
            {**creature, "id": "opposing_creature", "controller_relation": "opponent"},
        ],
        "globally_distinct": True,
    }


@dataclass(frozen=True, slots=True)
class MorphFlipTriggerSpec:
    kind: MorphFlipTriggerKind
    oracle_id: str
    card_name: str
    template_id: str
    capability_id: str
    effect_text: str
    optional: bool
    uses_announced_x: bool
    target_schema: Mapping[str, Any] | None
    dependencies: tuple[str, ...]
    official_rules: tuple[str, ...]
    issue_number: int | None = None


WILLBENDER_SPEC = MorphFlipTriggerSpec(
    kind=MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM,
    oracle_id="0aae277e-e58e-4115-b5fd-0459451e17ec",
    card_name="Willbender",
    template_id="morph-flip-retarget-single-target-v1",
    capability_id=CAPABILITY_RETARGET_SINGLE_TARGET,
    effect_text="change the target of target spell or ability with a single target.",
    optional=False,
    uses_announced_x=False,
    target_schema=FrozenMap(SingleStackTargetChangeSpec(spell_or_ability=True).target_schema),
    dependencies=(
        "casting.morph.fixed_mana",
        "target.revalidate_resolution",
        "trigger.event.normalized_target_announcement",
    ),
    official_rules=("115.5", "115.7a", "115.7d", "603.2", "603.3d", "702.37e", "708.8"),
    issue_number=226,
)

CHROMESHELL_CRAB_SPEC = MorphFlipTriggerSpec(
    kind=MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE,
    oracle_id="8cbac2e8-5755-433b-9f42-7fd5c214aab3",
    card_name="Chromeshell Crab",
    template_id="morph-flip-optional-control-exchange-v1",
    capability_id=CAPABILITY_OPTIONAL_CONTROL_EXCHANGE,
    effect_text=(
        "you may exchange control of target creature you control "
        "and target creature an opponent controls."
    ),
    optional=True,
    uses_announced_x=False,
    target_schema=FrozenMap(_own_and_opponent_creature_target_schema()),
    dependencies=(
        "casting.morph.fixed_mana",
        *PERMANENT_CONTROL_EXCHANGE_DEPENDENCIES,
    ),
    official_rules=("603.2", "603.3d", "603.5", "608.2b", "701.10a", "702.37e", "708.8"),
    issue_number=None,
)

KHERU_SPELLSNATCHER_SPEC = MorphFlipTriggerSpec(
    kind=MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST,
    oracle_id="c01411e0-77b2-4e65-a369-5dbe13745769",
    card_name="Kheru Spellsnatcher",
    template_id="morph-flip-counter-exile-free-cast-v1",
    capability_id=CAPABILITY_COUNTER_EXILE_FREE_CAST,
    effect_text=(
        "counter target spell. if that spell is countered this way, exile it instead of "
        "putting it into its owner's graveyard. you may cast that card without paying "
        "its mana cost for as long as it remains exiled."
    ),
    optional=False,
    uses_announced_x=False,
    target_schema=FrozenMap(counter_spelljack_target_schema()),
    dependencies=(
        "casting.morph.fixed_mana",
        "stack.counter.effect",
        "target.revalidate_resolution",
        "zone.change.destination_replacement",
        "casting.permission.one_shot_exile_without_mana",
        "casting.lifecycle.fixed_zone_cast",
    ),
    official_rules=("107.3b", "400.7", "603.2", "603.3d", "701.5a", "702.37e", "708.8"),
    issue_number=None,
)

BANE_OF_THE_LIVING_SPEC = MorphFlipTriggerSpec(
    kind=MorphFlipTriggerKind.ALL_CREATURES_MINUS_X,
    oracle_id="c99e4768-192c-49bf-8f51-c204a2248326",
    card_name="Bane of the Living",
    template_id="morph-flip-all-creatures-minus-x-v1",
    capability_id=CAPABILITY_ALL_CREATURES_MINUS_X,
    effect_text="all creatures get -x/-x until end of turn.",
    optional=False,
    uses_announced_x=True,
    target_schema=None,
    dependencies=(
        VARIABLE_X_MORPH_CAPABILITY_ID,
        "continuous.resolution.fixed_characteristics_until_end_of_turn",
    ),
    official_rules=("107.3c", "603.2", "611.2c", "613.4c", "702.26b", "702.37f", "708.8"),
    issue_number=204,
)

MORPH_FLIP_SPECS: tuple[MorphFlipTriggerSpec, ...] = (
    WILLBENDER_SPEC,
    CHROMESHELL_CRAB_SPEC,
    KHERU_SPELLSNATCHER_SPEC,
    BANE_OF_THE_LIVING_SPEC,
)

SPEC_BY_KIND: dict[MorphFlipTriggerKind, MorphFlipTriggerSpec] = {
    spec.kind: spec for spec in MORPH_FLIP_SPECS
}
SPEC_BY_ORACLE_ID: dict[str, MorphFlipTriggerSpec] = {
    spec.oracle_id: spec for spec in MORPH_FLIP_SPECS
}
SPEC_BY_EFFECT_TEXT: dict[str, MorphFlipTriggerSpec] = {
    spec.effect_text: spec for spec in MORPH_FLIP_SPECS
}

_TURN_FACE_UP_LINE_RE = re.compile(
    r"^when (?P<subject>this creature|this permanent|[^,]+) is turned face up,\s*(?P<body>.+)$",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    return " ".join(text.replace("\u2019", "'").split()).casefold()


def _extract_primary_types(host: Any, card: Any) -> frozenset[str]:
    data = host._effective_card_data(card)
    type_line = str(data.get("type_line") or "")
    type_parts = getattr(host, "_type_parts", None)
    if callable(type_parts):
        return frozenset(str(part).casefold() for part in type_parts(type_line)[0])
    left = type_line.split("\u2014", 1)[0].split("-", 1)[0]
    return frozenset(tok.strip().casefold() for tok in left.split() if tok.strip())


def _is_nonnegative_int(value: Any) -> bool:
    return type(value) is int and value >= 0


def _active_seats(host: Any) -> set[str]:
    active = getattr(host, "active_seats", None)
    if active is not None:
        return set(active)
    return {
        seat for seat, player in host.state.players.items()
        if not getattr(player, "lost", False) and not getattr(player, "eliminated", False)
    }


def match_morph_flip_spec_by_text(
    oracle_text: str,
    *,
    card_name: str | None = None,
) -> MorphFlipTriggerSpec | None:
    """Match a turned-face-up trigger line against the shared morph-flip family."""
    if not isinstance(oracle_text, str) or not oracle_text.strip():
        return None
    normalized_name = _normalize_text(card_name) if card_name else None
    for raw_line in oracle_text.splitlines():
        line = " ".join(raw_line.replace("\u2019", "'").split())
        match = _TURN_FACE_UP_LINE_RE.fullmatch(line)
        if match is None:
            continue
        subject = _normalize_text(match.group("subject"))
        if subject not in {"this creature", "this permanent"} and (
            normalized_name is None or subject != normalized_name
        ):
            continue
        body = _normalize_text(match.group("body"))
        spec = SPEC_BY_EFFECT_TEXT.get(body)
        if spec is not None:
            return spec
    return None


def match_morph_flip_spec_for_card(host: Any, card: Any) -> MorphFlipTriggerSpec | None:
    """Resolve the active morph-flip trigger spec from a permanent's effective data."""
    data = host._effective_card_data(card)
    oracle_text = str(data.get("oracle_text") or "")
    name = str(data.get("name") or getattr(card, "printed_name", "") or "")
    return match_morph_flip_spec_by_text(oracle_text, card_name=name)


@dataclass(frozen=True, slots=True)
class MorphFlipTriggerBinding:
    """Closed, replay-stable trigger binding captured when a morph turns face up."""

    kind: str
    capability_id: str
    controller: str
    source_ref: str
    source_object_id: str
    source_logical_object_id: str
    announced_x: int | None = None
    schema_version: int = 1

    def __post_init__(self) -> None:
        if type(self.schema_version) is not int or self.schema_version != 1:
            raise ValueError("MorphFlipTriggerBinding requires schema_version=1")
        try:
            kind_enum = MorphFlipTriggerKind(self.kind)
        except ValueError as exc:
            raise ValueError(f"Unknown morph-flip trigger kind: {self.kind!r}") from exc
        spec = SPEC_BY_KIND[kind_enum]
        if self.capability_id != spec.capability_id:
            raise ValueError(
                f"Mismatched capability_id {self.capability_id!r} for kind {self.kind!r}"
            )
        for label, value in (
            ("controller", self.controller),
            ("source_ref", self.source_ref),
            ("source_object_id", self.source_object_id),
            ("source_logical_object_id", self.source_logical_object_id),
        ):
            if type(value) is not str or not value:
                raise ValueError(f"MorphFlipTriggerBinding requires non-empty {label}")
        if spec.uses_announced_x:
            if not _is_nonnegative_int(self.announced_x):
                raise ValueError("Variable-X morph-flip trigger requires a nonnegative integer announced_x")
        elif self.announced_x is not None:
            raise ValueError(f"Morph-flip trigger {self.kind!r} does not accept announced_x")

    @property
    def spec(self) -> MorphFlipTriggerSpec:
        return SPEC_BY_KIND[MorphFlipTriggerKind(self.kind)]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "kind": self.kind,
            "capability_id": self.capability_id,
            "controller": self.controller,
            "source_ref": self.source_ref,
            "source_object_id": self.source_object_id,
            "source_logical_object_id": self.source_logical_object_id,
            "announced_x": self.announced_x,
        }

    @classmethod
    def from_dict(cls, value: Any) -> MorphFlipTriggerBinding:
        expected = {
            "schema_version",
            "kind",
            "capability_id",
            "controller",
            "source_ref",
            "source_object_id",
            "source_logical_object_id",
            "announced_x",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("MorphFlipTriggerBinding fields are closed")
        return cls(
            schema_version=value["schema_version"],
            kind=value["kind"],
            capability_id=value["capability_id"],
            controller=value["controller"],
            source_ref=value["source_ref"],
            source_object_id=value["source_object_id"],
            source_logical_object_id=value["source_logical_object_id"],
            announced_x=value["announced_x"],
        )


def collect_morph_flip_triggers(
    host: Any,
    event_facts: Mapping[str, Any],
) -> tuple[dict[str, Any], ...]:
    """Collect typed morph turn-face-up trigger descriptors from a turn-face-up event.

    Reads the permanent's current effective oracle text so copy effects and ability
    removal are honored (CR 613 / 708.8). For variable-X morph triggers (Bane of the
    Living), captures ``announced_x`` from the event facts, falling back to the card's
    bound ``current_morph_turn_up_x`` or ``0`` if turned face up without paying a
    variable-X morph cost (CR 107.3c, 702.37f).
    """
    if not isinstance(event_facts, Mapping):
        raise ValueError("event_facts must be a mapping")
    object_id = event_facts.get("object_id")
    card_ref = event_facts.get("card") or event_facts.get("object_ref")
    card = None
    if isinstance(object_id, str) and object_id:
        card = host.state.cards.get(object_id)
    if card is None and isinstance(card_ref, str) and card_ref:
        card = next(
            (candidate for candidate in host.state.cards.values() if candidate.ref == card_ref),
            None,
        )
    if card is None:
        return ()
    if (
        card.zone != "battlefield"
        or getattr(card, "phased_out", False)
        or getattr(card, "face_down", True) is not False
    ):
        return ()
    expected_logical = event_facts.get("logical_object_id")
    if isinstance(expected_logical, str) and expected_logical and card.logical_object_id != expected_logical:
        return ()
    spec = match_morph_flip_spec_for_card(host, card)
    if spec is None:
        return ()
    controller = event_facts.get("controller") or card.controller
    if type(controller) is not str or not controller or controller != card.controller:
        return ()

    announced_x: int | None = None
    if TURN_UP_ANNOUNCED_X_FIELD in event_facts and event_facts[TURN_UP_ANNOUNCED_X_FIELD] is not None:
        raw_x = event_facts[TURN_UP_ANNOUNCED_X_FIELD]
        if not _is_nonnegative_int(raw_x):
            raise GameRuleError("Announced X must be a nonnegative integer")
        if spec.uses_announced_x:
            announced_x = raw_x
    elif spec.uses_announced_x:
        bound_x = current_morph_turn_up_x(card)
        announced_x = bound_x if bound_x is not None else 0

    binding = MorphFlipTriggerBinding(
        kind=spec.kind.value,
        capability_id=spec.capability_id,
        controller=controller,
        source_ref=card.ref,
        source_object_id=card.object_id,
        source_logical_object_id=card.logical_object_id,
        announced_x=announced_x,
    )
    return (
        {
            "kind": spec.kind.value,
            "template_id": spec.template_id,
            "capability_id": spec.capability_id,
            "controller": controller,
            "source_ref": card.ref,
            "optional": spec.optional,
            "binding": binding.to_dict(),
        },
    )


def build_morph_flip_trigger_items(
    host: Any,
    event_facts: Mapping[str, Any],
    *,
    targets_by_source: Mapping[str, Sequence[str]] | None = None,
) -> list[StackItem]:
    """Build triggered-ability ``StackItem`` objects for collected morph-flip triggers."""
    descriptors = collect_morph_flip_triggers(host, event_facts)
    if not descriptors:
        return []
    seats = list(getattr(host, "seats", ()))
    items: list[StackItem] = []
    for desc in descriptors:
        binding = MorphFlipTriggerBinding.from_dict(desc["binding"])
        spec = binding.spec
        raw_targets = list(targets_by_source.get(binding.source_ref, ())) if targets_by_source else []
        _validate_placement_targets(host, binding, raw_targets)
        ref = host._next_ref("S")
        items.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=binding.controller,
                label=f"{spec.card_name} — turned face up",
                source_object_id=binding.source_object_id,
                semantic_key=f"{MORPH_FLIP_TRIGGER_OPERATION}:{binding.kind}",
                targets=raw_targets,
                visibility=seats,
                context={
                    "op": MORPH_FLIP_TRIGGER_OPERATION,
                    "mechanic_family": MORPH_FLIP_MECHANIC_FAMILY,
                    "template_id": spec.template_id,
                    "source_ref": binding.source_ref,
                    "source_logical_object_id": binding.source_logical_object_id,
                    "morph_flip_binding": binding.to_dict(),
                },
            )
        )
    return items


def _validate_placement_targets(
    host: Any,
    binding: MorphFlipTriggerBinding,
    targets: list[str],
) -> None:
    if not targets:
        return
    kind = MorphFlipTriggerKind(binding.kind)
    if kind is MorphFlipTriggerKind.ALL_CREATURES_MINUS_X:
        raise GameRuleError("Bane of the Living's triggered ability does not take targets")
    if kind is MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM:
        if len(targets) != 1 or targets[0] not in eligible_willbender_stack_targets(host):
            raise GameRuleError("Willbender requires one target spell or ability with a single target")
    elif kind is MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST:
        if len(targets) != 1 or targets[0] not in eligible_kheru_spell_targets(host):
            raise GameRuleError("Kheru Spellsnatcher requires one target spell on the stack")
    elif kind is MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE:
        if len(targets) != 2 or tuple(targets) not in eligible_control_exchange_pairs(host, binding.controller):
            raise GameRuleError(
                "Chromeshell Crab requires one creature you control and one creature an opponent controls"
            )


def eligible_willbender_stack_targets(host: Any) -> tuple[str, ...]:
    """Return refs of stack spells/abilities that currently have exactly one target (CR 115.7a)."""
    return tuple(
        item.ref for item in host.state.stack if matches_single_announced_stack_target(item)
    )


def eligible_kheru_spell_targets(host: Any) -> tuple[str, ...]:
    """Return refs of stack spells (excluding abilities) eligible for Kheru Spellsnatcher."""
    return tuple(item.ref for item in host.state.stack if item.kind in _SPELL_STACK_KINDS)


def eligible_control_exchange_pairs(host: Any, controller: str) -> tuple[tuple[str, str], ...]:
    """Return legal (own_creature_ref, opponent_creature_ref) pairs on the battlefield."""
    active = _active_seats(host)
    if controller not in active:
        return ()
    own_creatures: list[Any] = []
    opp_creatures: list[Any] = []
    for card in host.state.cards.values():
        if card.zone != "battlefield" or getattr(card, "phased_out", False):
            continue
        if "creature" not in _extract_primary_types(host, card):
            continue
        if card.controller == controller:
            own_creatures.append(card)
        elif card.controller in active:
            opp_creatures.append(card)
    own_creatures.sort(key=lambda c: c.ref)
    opp_creatures.sort(key=lambda c: c.ref)
    return tuple((own.ref, opp.ref) for own in own_creatures for opp in opp_creatures)


def project_morph_face_down_privacy(
    host: Any,
    card: Any,
    *,
    viewer_seat: str,
) -> dict[str, Any]:
    """Return privacy-safe projection of a face-down or face-up morph permanent (CR 708.2/708.8)."""
    if getattr(card, "face_down", False):
        if viewer_seat == card.controller:
            printed_oracle_text = ""
            printed_name = getattr(card, "printed_name", "") or ""
            card_db = getattr(host, "card_db", None)
            if card_db is not None and getattr(card, "oracle_id", None):
                rec = card_db.by_oracle_id(card.oracle_id)
                if rec is not None:
                    printed_oracle_text = str(getattr(rec, "oracle_text", "") or "")
                    printed_name = str(getattr(rec, "name", "") or printed_name)
            return {
                "ref": card.ref,
                "face_down": True,
                "redacted": False,
                "controller": card.controller,
                "printed_name": printed_name,
                "oracle_id": card.oracle_id,
                "face_down_status": public_face_down_status(card),
                "has_morph_flip_trigger": match_morph_flip_spec_by_text(
                    printed_oracle_text,
                    card_name=printed_name,
                )
                is not None,
            }
        return {
            "ref": card.ref,
            "face_down": True,
            "redacted": True,
            "controller": card.controller,
            "name": "",
            "power": "2",
            "toughness": "2",
            "types": ["creature"],
            "face_down_status": public_face_down_status(card),
        }
    spec = match_morph_flip_spec_for_card(host, card)
    return {
        "ref": card.ref,
        "face_down": False,
        "redacted": False,
        "controller": card.controller,
        "printed_name": card.printed_name,
        "oracle_id": card.oracle_id,
        "morph_flip_kind": spec.kind.value if spec is not None else None,
    }


def project_morph_flip_trigger_options(
    host: Any,
    binding: MorphFlipTriggerBinding,
    *,
    viewer_seat: str,
) -> dict[str, Any]:
    """Project trigger choices with strict controller/opponent separation."""
    kind = MorphFlipTriggerKind(binding.kind)
    is_controller = viewer_seat == binding.controller
    if kind is MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM:
        eligible: Any = eligible_willbender_stack_targets(host) if is_controller else ()
    elif kind is MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST:
        eligible = eligible_kheru_spell_targets(host) if is_controller else ()
    elif kind is MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE:
        eligible = eligible_control_exchange_pairs(host, binding.controller) if is_controller else ()
    else:
        eligible = ()
    return {
        "kind": binding.kind,
        "capability_id": binding.capability_id,
        "controller": binding.controller,
        "source_ref": binding.source_ref,
        "optional": binding.spec.optional,
        "announced_x": binding.announced_x,
        "can_choose": is_controller,
        "eligible_targets": eligible,
    }


def resolve_willbender_retarget(
    host: Any,
    binding: MorphFlipTriggerBinding,
    *,
    stack_ref: str,
    new_target_ref: str,
    source_stack_ref: str | None = None,
    legal_new_targets: Sequence[str] | None = None,
) -> str:
    """Resolve Willbender: change the single target of a spell or ability (CR 115.7a/d)."""
    if MorphFlipTriggerKind(binding.kind) is not MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM:
        raise ValueError("Binding is not a Willbender retarget trigger")
    target = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if target is None:
        return ""
    if not matches_single_announced_stack_target(target):
        raise GameRuleError("Target spell or ability does not have a single target")
    if type(new_target_ref) is not str or not new_target_ref:
        raise GameRuleError("Willbender requires a valid new target reference")
    if new_target_ref == stack_ref:
        raise GameRuleError("A spell or ability cannot target itself (CR 115.5)")
    current_target = target.targets[0]
    if new_target_ref == current_target:
        raise GameRuleError("Willbender must change the target to a different legal target (CR 115.7a)")
    if legal_new_targets is not None and new_target_ref not in legal_new_targets:
        raise GameRuleError(f"Target {new_target_ref!r} is not a legal target for {stack_ref!r}")

    new_targets = (new_target_ref,)
    existing_groups = target.context.get("target_groups")
    if isinstance(existing_groups, Mapping) and len(existing_groups) == 1:
        only_group = next(iter(existing_groups))
        new_groups = FrozenMap({only_group: (new_target_ref,)})
    else:
        new_groups = FrozenMap({"default": new_targets})

    src_ref = source_stack_ref or binding.source_ref
    retarget_fn = getattr(host, "retarget_stack_item_intent", None)
    if callable(retarget_fn):
        intent = RetargetStackItemIntent(
            actor=binding.controller,
            target_stack_ref=stack_ref,
            targets=new_targets,
            target_groups=new_groups,
            source_stack_ref=src_ref,
        )
        return retarget_fn(intent)

    previous_targets = tuple(target.targets)
    previous_snapshots = target.context.get("target_snapshots", {})
    target.targets = [new_target_ref]
    target.context["target_groups"] = {k: list(v) for k, v in new_groups.items()}
    target_snapshot = getattr(host, "_target_snapshot", None)
    target.context["target_snapshots"] = (
        {new_target_ref: target_snapshot(new_target_ref)} if callable(target_snapshot) else {}
    )
    target.context["targets_revalidated"] = False
    dispatch_target_announcements(
        host,
        target,
        previous_targets=previous_targets,
        previous_target_snapshots=previous_snapshots,
        collect_ward=False,
    )
    host._log(
        binding.controller,
        "stack.retarget",
        f"{binding.controller} changed the target of {target.ref} to {new_target_ref}.",
        {"stack": target.ref, "targets": [new_target_ref], "source": src_ref},
        importance=2,
    )
    return target.ref


def resolve_chromeshell_control_exchange(
    host: Any,
    binding: MorphFlipTriggerBinding,
    *,
    own_creature_ref: str,
    opponent_creature_ref: str,
    accept: bool = True,
    source_stack_ref: str | None = None,
) -> tuple[str, ...]:
    """Resolve Chromeshell Crab: optional exchange of own and opponent creature (CR 701.10a)."""
    if MorphFlipTriggerKind(binding.kind) is not MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE:
        raise ValueError("Binding is not a Chromeshell Crab control exchange trigger")
    if type(accept) is not bool:
        raise ValueError("accept must be a boolean")
    if not accept:
        host._log(
            binding.controller,
            "control.exchange.declined",
            f"{binding.controller} declined to exchange control of {own_creature_ref} and {opponent_creature_ref}.",
            {"source": binding.source_ref, "references": [own_creature_ref, opponent_creature_ref]},
            importance=1,
        )
        return ()
    if own_creature_ref == opponent_creature_ref:
        return ()

    try:
        own_card = host._resolve_object(binding.controller, own_creature_ref, zones={"battlefield"})
        opp_card = host._resolve_object(binding.controller, opponent_creature_ref, zones={"battlefield"})
    except GameRuleError:
        return ()
    active = _active_seats(host)
    if (
        own_card.phased_out
        or opp_card.phased_out
        or "creature" not in _extract_primary_types(host, own_card)
        or "creature" not in _extract_primary_types(host, opp_card)
        or own_card.controller != binding.controller
        or opp_card.controller == binding.controller
        or own_card.controller not in active
        or opp_card.controller not in active
    ):
        return ()

    intent = ExchangePermanentControlIntent(
        actor=binding.controller,
        references=(own_card.ref, opp_card.ref),
        source=ResolutionEffectSource(
            object_id=binding.source_object_id,
            logical_object_id=binding.source_logical_object_id,
            card_ref=binding.source_ref,
            stack_ref=source_stack_ref or binding.source_ref,
        ),
        reason="Chromeshell Crab turn-face-up control exchange",
    )
    return execute_permanent_control_exchange(host, intent)


def resolve_kheru_spellsnatcher(
    host: Any,
    binding: MorphFlipTriggerBinding,
    *,
    stack_ref: str,
    replacement_selections: Sequence[str | None | Mapping[str, Any]] = (),
) -> dict[str, Any]:
    """Resolve Kheru Spellsnatcher: counter spell, exile instead, grant free cast while exiled.

    Differs from Spelljack in setting ``allow_land=False`` because Kheru Spellsnatcher
    permits you to *cast* that card rather than *play* it.
    """
    if MorphFlipTriggerKind(binding.kind) is not MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST:
        raise ValueError("Binding is not a Kheru Spellsnatcher counter trigger")
    target = next((item for item in host.state.stack if item.ref == stack_ref), None)
    if target is None:
        return {"countered": False, "exiled": False, "permission_granted": False, "exiled_ref": None}
    if target.kind not in _SPELL_STACK_KINDS:
        raise GameRuleError("Kheru Spellsnatcher can only counter a spell, not an ability")

    original = host.state.cards.get(target.card_object_id or "")
    physical = original is not None and original.zone == "stack" and original.object_kind == "card"
    txn = getattr(host, "transaction", None)

    def _run() -> dict[str, Any]:
        counter_stack_item(
            host,
            target.ref,
            reason="Kheru Spellsnatcher turn-face-up counter",
            countered_by=binding.source_ref,
            source_controller=binding.controller,
            counter_destination="exile",
            replacement_selections=replacement_selections,
        )
        still_on_stack = any(item.ref == target.ref for item in host.state.stack)
        if still_on_stack:
            return {"countered": False, "exiled": False, "permission_granted": False, "exiled_ref": None}
        exiled = host.state.cards.get(target.card_object_id or "") if physical else None
        if exiled is None or exiled.zone != "exile" or exiled.face_down or not exiled.is_card_object:
            return {"countered": True, "exiled": False, "permission_granted": False, "exiled_ref": None}
        exiled.annotations["temporary_play_permission"] = {
            "player": binding.controller,
            "zone": "exile",
            "allow_land": False,
            "allow_spell": True,
            "without_mana_cost": True,
            "duration": ImpulseAccessDuration.UNTIL_USED.value,
            "not_before_turn_sequence": host.state.turn_sequence,
            "linked_play_incarnation": exiled.logical_object_id,
            "source": binding.source_ref,
        }
        host._log(
            binding.controller,
            "permission.play",
            f"{binding.controller} may cast {exiled.ref} without paying its mana cost while exiled.",
            {
                "player": binding.controller,
                "object": exiled.ref,
                "zone": exiled.zone,
                "allow_land": False,
                "allow_spell": True,
                "without_mana_cost": True,
                "duration": ImpulseAccessDuration.UNTIL_USED.value,
                "reason": "Kheru Spellsnatcher turn-face-up counter",
            },
            importance=2,
            changed_objects=[exiled.object_id],
            changed_players=[binding.controller],
        )
        return {
            "countered": True,
            "exiled": True,
            "permission_granted": True,
            "exiled_ref": exiled.ref,
        }

    if callable(txn):
        with txn():
            return _run()
    return _run()


def resolve_bane_of_the_living(
    host: Any,
    binding: MorphFlipTriggerBinding,
    *,
    source_stack_ref: str | None = None,
) -> tuple[str, ...]:
    """Resolve Bane of the Living: all creatures get -X/-X until end of turn (CR 611.2c, 702.37f)."""
    if MorphFlipTriggerKind(binding.kind) is not MorphFlipTriggerKind.ALL_CREATURES_MINUS_X:
        raise ValueError("Binding is not a Bane of the Living trigger")
    x = binding.announced_x if binding.announced_x is not None else 0
    if not _is_nonnegative_int(x):
        raise GameRuleError("Announced X must be a nonnegative integer")
    if x == 0:
        return ()

    affected = sorted(
        (
            card for card in host.state.cards.values()
            if card.zone == "battlefield"
            and not getattr(card, "phased_out", False)
            and "creature" in _extract_primary_types(host, card)
        ),
        key=lambda c: c.ref,
    )
    if not affected:
        return ()

    source = ResolutionEffectSource(
        object_id=binding.source_object_id,
        logical_object_id=binding.source_logical_object_id,
        card_ref=binding.source_ref,
        stack_ref=source_stack_ref or binding.source_ref,
    )
    create_resolution_continuous_effect(
        host,
        source=source,
        targets=affected,
        layer=Layer.POWER_TOUGHNESS,
        sublayer="7c",
        operations=(ContinuousOperation("modify_power_toughness", [-x, -x]),),
        duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
    )
    affected_refs = tuple(card.ref for card in affected)
    host._log(
        binding.controller,
        "permanent.modify_power_toughness",
        f"All creatures get -{x}/-{x} until end of turn.",
        {
            "source": binding.source_ref,
            "announced_x": x,
            "power_delta": -x,
            "toughness_delta": -x,
            "affected_objects": list(affected_refs),
        },
        importance=2,
        changed_objects=[card.object_id for card in affected],
    )
    return affected_refs


def resolve_morph_flip_trigger(
    host: Any,
    binding: MorphFlipTriggerBinding,
    **kwargs: Any,
) -> Any:
    """Unified dispatcher for all four morph turn-face-up trigger families."""
    kind = MorphFlipTriggerKind(binding.kind)
    if kind is MorphFlipTriggerKind.RETARGET_SINGLE_STACK_ITEM:
        return resolve_willbender_retarget(host, binding, **kwargs)
    if kind is MorphFlipTriggerKind.EXCHANGE_CONTROL_OWN_AND_OPPONENT_CREATURE:
        return resolve_chromeshell_control_exchange(host, binding, **kwargs)
    if kind is MorphFlipTriggerKind.COUNTER_SPELL_EXILE_FREE_CAST:
        return resolve_kheru_spellsnatcher(host, binding, **kwargs)
    if kind is MorphFlipTriggerKind.ALL_CREATURES_MINUS_X:
        return resolve_bane_of_the_living(host, binding, **kwargs)
    raise ValueError(f"Unsupported morph-flip trigger kind: {kind!r}")


__all__ = [
    "BANE_OF_THE_LIVING_SPEC",
    "CAPABILITY_ALL_CREATURES_MINUS_X",
    "CAPABILITY_COUNTER_EXILE_FREE_CAST",
    "CAPABILITY_OPTIONAL_CONTROL_EXCHANGE",
    "CAPABILITY_RETARGET_SINGLE_TARGET",
    "CHROMESHELL_CRAB_SPEC",
    "KHERU_SPELLSNATCHER_SPEC",
    "MORPH_FLIP_MECHANIC_FAMILY",
    "MORPH_FLIP_SPECS",
    "MORPH_FLIP_TRIGGER_EVENT",
    "MORPH_FLIP_TRIGGER_OPERATION",
    "MorphFlipTriggerBinding",
    "MorphFlipTriggerKind",
    "MorphFlipTriggerSpec",
    "PERMANENT_CONTROL_EXCHANGE_CAPABILITY",
    "SPEC_BY_EFFECT_TEXT",
    "SPEC_BY_KIND",
    "SPEC_BY_ORACLE_ID",
    "WILLBENDER_SPEC",
    "build_morph_flip_trigger_items",
    "collect_morph_flip_triggers",
    "eligible_control_exchange_pairs",
    "eligible_kheru_spell_targets",
    "eligible_willbender_stack_targets",
    "match_morph_flip_spec_by_text",
    "match_morph_flip_spec_for_card",
    "project_morph_face_down_privacy",
    "project_morph_flip_trigger_options",
    "resolve_bane_of_the_living",
    "resolve_chromeshell_control_exchange",
    "resolve_kheru_spellsnatcher",
    "resolve_morph_flip_trigger",
    "resolve_willbender_retarget",
]
