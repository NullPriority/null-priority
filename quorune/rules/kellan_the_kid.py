"""Kellan, the Kid: typed nonhand-cast trigger with free permanent cast or fallback land entry.

Printed keywords ("Flying, lifelink") are already recognized by the compiler.

Exact locked-file hook required to activate live commits:
    File: quorune/rules/casting/commit.py (after line 1406, before ``enqueue_trigger_batch``)
        from ..kellan_the_kid import collect_kellan_nonhand_cast_triggers
        trigger_batch.extend(collect_kellan_nonhand_cast_triggers(host, cast_event))
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import copy
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap

CAPABILITY = "trigger.cast.nonhand_free_permanent_or_land_entry"
SOURCE_NAME = "Kellan, the Kid"
KELLAN_TEMPLATE_ID = "kellan-nonhand-cast-followup-v1"
KELLAN_TRIGGER_TEXT = (
    "Whenever you cast a spell from anywhere other than your hand, you may cast a permanent "
    "spell with equal or lesser mana value from your hand without paying its mana cost. "
    "If you don't, you may put a land card from your hand onto the battlefield."
)
OPTION_FIELD = "kellan_free_permanent_cast"
MARKER_FIELD = "kellan_nonhand_cast_version"
OPERATION = "kellan_nonhand_cast_followup"

PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "planeswalker"})
VALID_ACTIONS = frozenset({"cast_permanent", "put_land", "decline"})

DEPENDENCIES = (
    CAPABILITY,
    "trigger.event.normalized_public_action",
    "trigger.placement.apnap",
)

COMMIT_HOOK_SPEC = {
    "file": "quorune/rules/casting/commit.py",
    "after_line": 1406,
    "lines": (
        "from ..kellan_the_kid import collect_kellan_nonhand_cast_triggers",
        "trigger_batch.extend(collect_kellan_nonhand_cast_triggers(host, cast_event))",
    ),
}


def _normalize_types(raw_types: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in raw_types
        if isinstance(token, str) and token.strip()
    )


def _extract_primary_types(type_line: str) -> frozenset[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_types(left.split())


def is_nonhand_origin(origin: Any) -> bool:
    """Return True if a cast origin is anywhere other than hand."""
    return type(origin) is str and bool(origin.strip()) and origin.strip().casefold() != "hand"


def is_castable_permanent_type(card_types: Iterable[str]) -> bool:
    """CR 305.9: lands cannot be cast as spells; only nonland permanent types qualify."""
    normalized = _normalize_types(card_types)
    return "land" not in normalized and bool(normalized & PERMANENT_TYPES)


def is_land_type(card_types: Iterable[str]) -> bool:
    return "land" in _normalize_types(card_types)


@dataclass(frozen=True, slots=True)
class KellanTriggerBinding:
    """Closed binding captured when a player casts a spell from anywhere other than hand."""

    controller: str
    source_ref: str
    triggering_stack_ref: str
    triggering_origin: str
    triggering_mana_value: int
    schema_version: int = 1

    def __post_init__(self) -> None:
        if self.schema_version != 1:
            raise ValueError("KellanTriggerBinding requires schema_version=1")
        for label, value in (
            ("controller", self.controller),
            ("source_ref", self.source_ref),
            ("triggering_stack_ref", self.triggering_stack_ref),
            ("triggering_origin", self.triggering_origin),
        ):
            if type(value) is not str or not value:
                raise ValueError(f"KellanTriggerBinding requires non-empty {label}")
        if not is_nonhand_origin(self.triggering_origin):
            raise ValueError(f"KellanTriggerBinding requires nonhand origin, got {self.triggering_origin!r}")
        if type(self.triggering_mana_value) is not int or self.triggering_mana_value < 0:
            raise ValueError("KellanTriggerBinding requires non-negative integer triggering_mana_value")

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "controller": self.controller,
            "source_ref": self.source_ref,
            "triggering_stack_ref": self.triggering_stack_ref,
            "triggering_origin": self.triggering_origin,
            "triggering_mana_value": self.triggering_mana_value,
        }

    @classmethod
    def from_dict(cls, value: Any) -> KellanTriggerBinding:
        expected = {
            "schema_version",
            "controller",
            "source_ref",
            "triggering_stack_ref",
            "triggering_origin",
            "triggering_mana_value",
        }
        if not isinstance(value, Mapping) or set(value) != expected:
            raise ValueError("KellanTriggerBinding fields are closed")
        return cls(
            schema_version=value["schema_version"],
            controller=value["controller"],
            source_ref=value["source_ref"],
            triggering_stack_ref=value["triggering_stack_ref"],
            triggering_origin=value["triggering_origin"],
            triggering_mana_value=value["triggering_mana_value"],
        )


@dataclass(frozen=True, slots=True)
class KellanChoiceDecision:
    """Closed controller decision for Kellan's triggered ability."""

    action: str
    card_ref: str | None = None

    def __post_init__(self) -> None:
        if self.action not in VALID_ACTIONS:
            raise ValueError(f"Invalid Kellan action: {self.action!r}")
        if self.action == "decline":
            if self.card_ref is not None:
                raise ValueError("Declining Kellan's trigger must not specify a card_ref")
        elif type(self.card_ref) is not str or not self.card_ref:
            raise ValueError(f"Kellan action {self.action!r} requires a non-empty card_ref")


def event_condition() -> dict[str, str]:
    return {"field": "origin", "op": "ne", "value": "hand"}


def effect_spec() -> dict[str, Any]:
    return {"op": OPERATION, MARKER_FIELD: 1}


def uses_kellan_the_kid(effect: Any) -> bool:
    return isinstance(effect, Mapping) and MARKER_FIELD in effect


def kellan_runtime_dependencies(program: Any) -> tuple[str, ...]:
    from .effect_shape_walkers import nested_effects

    if not any(uses_kellan_the_kid(eff) for eff in nested_effects((program.effects, program.handlers))):
        return ()
    if (
        (program.event, program.active_zone) != ("spell.cast", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(effect_spec())
    ):
        raise ValueError("Kellan, the Kid requires its exact nonhand spell.cast trigger")
    return DEPENDENCIES


def _card_name(host: Any, card: Any) -> str:
    data = host._effective_card_data(card)
    return str(data.get("name") or getattr(card, "name", "") or "")


def _card_mana_value(host: Any, card: Any) -> int:
    data = host._effective_card_data(card)
    mv = data.get("mana_value")
    if mv is None:
        mv = data.get("cmc", 0)
    return int(mv)


def _card_types(host: Any, card: Any) -> frozenset[str]:
    data = host._effective_card_data(card)
    return _extract_primary_types(str(data.get("type_line") or ""))


def collect_kellan_nonhand_cast_triggers(host: Any, cast_event: Any) -> tuple[dict[str, Any], ...]:
    """Exact commit hook for ``quorune/rules/casting/commit.py`` line 1406.

    Returns one typed trigger payload per controlled, phased-in Kellan on the battlefield
    when the cast spell originated anywhere other than the caster's hand.
    """
    origin = getattr(cast_event, "origin", None)
    if not is_nonhand_origin(origin):
        return ()
    controller = getattr(cast_event, "controller", None)
    stack_ref = getattr(cast_event, "stack_ref", None)
    mana_value = int(getattr(cast_event, "mana_value", 0))
    if type(controller) is not str or not controller or type(stack_ref) is not str or not stack_ref:
        return ()
    triggers = []
    for card in host.state.cards.values():
        if (
            card.zone != "battlefield"
            or card.controller != controller
            or getattr(card, "phased_out", False)
            or getattr(card, "face_down", False)
            or _card_name(host, card) != SOURCE_NAME
        ):
            continue
        binding = KellanTriggerBinding(
            controller=controller,
            source_ref=card.ref,
            triggering_stack_ref=stack_ref,
            triggering_origin=origin,
            triggering_mana_value=mana_value,
        )
        triggers.append({
            "kind": "kellan_nonhand_cast_trigger",
            "controller": controller,
            "source_ref": card.ref,
            "binding": binding.to_dict(),
        })
    return tuple(sorted(triggers, key=lambda item: item["source_ref"]))


def kellan_nonhand_cast_trigger_items(
    host: Any,
    cast_event: Any,
    *,
    spell_item: Any | None = None,
) -> list[Any]:
    """Build triggered-ability StackItems for active Kellan, the Kid sources."""
    from ..model import StackItem

    descriptors = collect_kellan_nonhand_cast_triggers(host, cast_event)
    if not descriptors:
        return []
    cards_by_ref = {
        str(getattr(src, "ref", "")): src
        for src in getattr(getattr(host, "state", None), "cards", {}).values()
    }
    seats = list(getattr(host, "seats", ()))
    items: list[StackItem] = []
    for desc in descriptors:
        binding = desc["binding"]
        src_card = cards_by_ref.get(binding["source_ref"])
        if src_card is None:
            continue
        ref = host._next_ref("S")
        spell_label = getattr(spell_item, "label", None) if spell_item is not None else None
        label = (
            f"{SOURCE_NAME} — {spell_label}"
            if spell_label
            else f"{SOURCE_NAME} — cast permanent or put land"
        )
        stack_ref = (
            getattr(spell_item, "ref", None)
            if spell_item is not None
            else getattr(cast_event, "stack_ref", None)
        )
        context: dict[str, Any] = {
            "op": OPERATION,
            "source_ref": binding["source_ref"],
            "source_logical_object_id": src_card.logical_object_id,
            "kellan_binding": copy.deepcopy(binding),
        }
        if stack_ref:
            context["stack"] = stack_ref
        items.append(
            StackItem(
                stack_id=host._stable_runtime_id("stack", ref),
                ref=ref,
                kind="triggered_ability",
                controller=desc["controller"],
                label=label,
                source_object_id=src_card.object_id,
                semantic_key=f"{OPERATION}:nonhand_cast",
                visibility=seats,
                context=context,
            )
        )
    return items


def eligible_kellan_permanent_cards(host: Any, controller: str, max_mana_value: int) -> tuple[Any, ...]:
    """Return hand cards castable for free via Kellan (nonland permanent, MV <= max_mana_value)."""
    eligible = []
    for card in host.state.cards.values():
        if card.zone != "hand" or card.owner != controller:
            continue
        types = _card_types(host, card)
        if not is_castable_permanent_type(types):
            continue
        if _card_mana_value(host, card) <= max_mana_value:
            eligible.append(card)
    return tuple(sorted(eligible, key=lambda c: (c.zone_timestamp, c.object_id)))


def eligible_kellan_land_cards(host: Any, controller: str) -> tuple[Any, ...]:
    """Return land cards in controller's hand eligible for Kellan's fallback entry."""
    eligible = []
    for card in host.state.cards.values():
        if card.zone != "hand" or card.owner != controller:
            continue
        if is_land_type(_card_types(host, card)):
            eligible.append(card)
    return tuple(sorted(eligible, key=lambda c: (c.zone_timestamp, c.object_id)))


def project_kellan_choice_options(
    host: Any,
    binding: KellanTriggerBinding,
    *,
    viewer_seat: str,
) -> dict[str, Any]:
    """Privacy-safe projection of Kellan's resolution choice options."""
    permanent_cards = eligible_kellan_permanent_cards(host, binding.controller, binding.triggering_mana_value)
    land_cards = eligible_kellan_land_cards(host, binding.controller)
    if viewer_seat != binding.controller:
        return {
            "controller": binding.controller,
            "triggering_mana_value": binding.triggering_mana_value,
            "redacted": True,
            "cast_permanent_refs": (),
            "put_land_refs": (),
            "allow_decline": False,
        }
    return {
        "controller": binding.controller,
        "triggering_mana_value": binding.triggering_mana_value,
        "redacted": False,
        "cast_permanent_refs": tuple(card.ref for card in permanent_cards),
        "put_land_refs": tuple(card.ref for card in land_cards),
        "allow_decline": True,
    }


def resolve_kellan_choice(
    host: Any,
    binding: KellanTriggerBinding,
    decision: KellanChoiceDecision,
) -> dict[str, Any]:
    """Resolve Kellan's trigger decision with strict legality and fallback invariants.

    - ``cast_permanent`` returns a free-cast descriptor from ``origin='hand'`` (never retriggers Kellan)
      and forbids taking the land fallback ("If you don't, ...").
    - ``put_land`` moves the chosen land from hand onto the battlefield without consuming a land play.
    - ``decline`` leaves the board unchanged.
    """
    if decision.action == "decline":
        return {"action": "decline", "cast_performed": False, "land_put": False}

    if decision.action == "cast_permanent":
        eligible = {
            card.ref: card
            for card in eligible_kellan_permanent_cards(host, binding.controller, binding.triggering_mana_value)
        }
        card = eligible.get(decision.card_ref)
        if card is None:
            raise ValueError(
                f"Card {decision.card_ref!r} is not an eligible hand permanent with MV <= {binding.triggering_mana_value}"
            )
        return {
            "action": "cast_permanent",
            "cast_performed": True,
            "land_put": False,
            "card_ref": card.ref,
            "origin": "hand",
            "without_paying_mana_cost": True,
            "option_marker": {
                OPTION_FIELD: {
                    "schema_version": 1,
                    "source_ref": binding.source_ref,
                    "controller": binding.controller,
                    "triggering_stack_ref": binding.triggering_stack_ref,
                    "card_ref": card.ref,
                }
            },
        }

    # decision.action == "put_land"
    eligible_lands = {card.ref: card for card in eligible_kellan_land_cards(host, binding.controller)}
    land = eligible_lands.get(decision.card_ref)
    if land is None:
        raise ValueError(f"Card {decision.card_ref!r} is not an eligible land card in {binding.controller}'s hand")
    host._remove_from_zone(land)
    host._reset_zone_change(land, "battlefield")
    land.zone = "battlefield"
    land.controller = binding.controller
    return {
        "action": "put_land",
        "cast_performed": False,
        "land_put": True,
        "card_ref": land.ref,
        "counts_as_land_play": False,
    }


def compile_kellan_faces(
    faces: Iterable[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    """Lower Kellan, the Kid's nonhand-cast trigger node under strict capability gating."""
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != SOURCE_NAME or len(nodes) != 2:
            updated.append(face)
            continue
        trigger_line = " ".join(material_line_for(nodes[1].text).split())
        if trigger_line.casefold() != KELLAN_TRIGGER_TEXT.casefold():
            updated.append(face)
            continue
        if nodes[0].residual_ids:
            updated.append(face)
            continue

        residuals: list[Any] = []
        gate = explicit_capabilities_gate(
            DEPENDENCIES,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(nodes[1].span.start, nodes[1].span.end, nodes[1].span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            append_residual(
                residuals,
                kind="dependency_contract",
                text=text,
                span=span,
                reason=(
                    "Kellan, the Kid requires nonhand spell.cast trigger with free permanent cast "
                    "or fallback land entry from hand."
                ),
                blockers=gate.blockers,
            ),
        ) if gate.blockers else ()
        trigger_node = OracleNode(
            node_id=nodes[1].node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event="spell.cast",
            event_condition=event_condition(),
            # Dedicated nonhand-cast StackItem emitter & commit hook; op is not a generic SemanticProgram op.
            lowerable=False,
            exact=not blocked,
            template_id=KELLAN_TEMPLATE_ID,
            effects=(effect_spec(),),
            mechanics=(
                "kellan-nonhand-cast-followup",
                "cr-603-handling-triggered-abilities",
                "cr-118-9-without-paying-mana-cost",
            ),
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=(nodes[0], trigger_node),
                residuals=tuple(residuals),
            )
        )
    return tuple(updated)
