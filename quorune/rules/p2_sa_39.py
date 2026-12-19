"""Stage A ``sa-39`` rules and compiler helpers for residual newest Commander precon cards.

Scope (6 cards in wave ``sa-39``):
- ``Krang, the All-Powerful`` (oracle_id ``466d5226-f4c7-4d69-9f56-4f893010127f``):
  already fully lowerable via ``static-trigger-participation-typed-source-event-v2`` and
  ``fixed-counter-public-second-draw-trigger-v1``. Untouched.
- ``Raphael, the Muscle`` (oracle_id ``22008c3b-6e15-41cc-a15c-7871495191aa``):
  already fully lowerable under ``commander_duel`` via
  ``static-double-creature-source-with-counters-v1``, ``create-fixed-mutagen-token-v1``, and
  ``commander-pairing-eligibility-v1``. Untouched.
- ``Heroes in a Half Shell`` (oracle_id ``9f2f12cc-0adb-482d-bbce-05e4ce8850c4``):
  residual node ``front:n2`` only (``front:n1`` keyword list untouched).
- ``Irma, Part-Time Mutant`` (oracle_id ``deda54da-4fcc-4da3-9337-7768a2db3283``):
  residual node ``front:n1``.
- ``Leonardo, the Balance`` (oracle_id ``46ea8d02-b087-44f7-8403-93ffc1d3a8ad``):
  residual node ``front:n1`` only (``front:n2`` and ``front:n3`` untouched).
- ``Mole Module`` (oracle_id ``ba64d3a9-08b4-4b12-b011-e41b00815277``):
  residual node ``front:n2`` only (``front:n1`` Menace and ``front:n3`` Crew 2 untouched).
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import Any

from ..replacement.immutable import FrozenMap

# ---------------------------------------------------------------------------
# Card constants & capabilities
# ---------------------------------------------------------------------------

HEROES_NAME = "Heroes in a Half Shell"
HEROES_ORACLE_ID = "9f2f12cc-0adb-482d-bbce-05e4ce8850c4"
HEROES_CAPABILITY = "trigger.combat_damage.mutant_ninja_turtle_batch_counters_draw"
HEROES_TEMPLATE_ID = "heroes-half-shell-combat-damage-batch-v1"
HEROES_TRIGGER_TEXT = (
    "Whenever one or more Mutants, Ninjas, and/or Turtles you control deal combat damage "
    "to a player, put a +1/+1 counter on each of those creatures and draw a card."
)
HEROES_MARKER_FIELD = "heroes_half_shell_combat_damage_batch_version"
HEROES_OPERATION = "heroes_half_shell_batch_counters_draw"
HEROES_SUBTYPES = frozenset({"mutant", "ninja", "turtle"})
HEROES_DEPENDENCIES = (
    HEROES_CAPABILITY,
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
    "trigger.event.normalized_card_draw",
)

IRMA_NAME = "Irma, Part-Time Mutant"
IRMA_ORACLE_ID = "deda54da-4fcc-4da3-9337-7768a2db3283"
IRMA_CAPABILITY = "trigger.combat_begin.self_copy_target_name_retain_counter"
IRMA_TEMPLATE_ID = "irma-part-time-mutant-combat-copy-v1"
IRMA_TRIGGER_TEXT = (
    "At the beginning of combat on your turn, Irma becomes a copy of up to one other target "
    "creature you control, except her name is Irma, Part-Time Mutant and she has this ability. "
    "Then put a +1/+1 counter on her."
)
IRMA_MARKER_FIELD = "irma_part_time_mutant_combat_copy_version"
IRMA_OPERATION = "irma_combat_begin_copy_and_counter"
IRMA_DEPENDENCIES = (
    IRMA_CAPABILITY,
    "trigger.placement.apnap",
    "counter.producer.fixed_effect",
    "continuous.resolution.controlled_permanent_copy_artifact_exception",
)

LEONARDO_NAME = "Leonardo, the Balance"
LEONARDO_ORACLE_ID = "46ea8d02-b087-44f7-8403-93ffc1d3a8ad"
LEONARDO_CAPABILITY = "trigger.token_enter.once_per_turn_optional_team_counters"
LEONARDO_TEMPLATE_ID = "leonardo-balance-token-entry-counters-v1"
LEONARDO_TRIGGER_TEXT = (
    "Whenever a token you control enters, you may put a +1/+1 counter on each creature "
    "you control. Do this only once each turn."
)
LEONARDO_MARKER_FIELD = "leonardo_balance_token_entry_counters_version"
LEONARDO_OPERATION = "leonardo_token_enter_once_per_turn_counters"
LEONARDO_DEPENDENCIES = (
    LEONARDO_CAPABILITY,
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
    "trigger.usage.once_per_turn_optional_result",
    "counter.producer.fixed_effect",
)

MOLE_MODULE_NAME = "Mole Module"
MOLE_MODULE_ORACLE_ID = "ba64d3a9-08b4-4b12-b011-e41b00815277"
MOLE_MODULE_CAPABILITY = "trigger.combat_damage.mill_four_put_permanent_battlefield"
MOLE_MODULE_TEMPLATE_ID = "mole-module-combat-damage-mill-permanent-v1"
MOLE_MODULE_TRIGGER_TEXT = (
    "Whenever this Vehicle deals combat damage to a player, mill four cards. "
    "You may put a permanent card from among them onto the battlefield."
)
MOLE_MODULE_MARKER_FIELD = "mole_module_combat_damage_mill_version"
MOLE_MODULE_OPERATION = "mole_module_mill_four_put_permanent"
MOLE_MODULE_DEPENDENCIES = (
    MOLE_MODULE_CAPABILITY,
    "trigger.event.normalized_damage",
    "trigger.placement.apnap",
    "trigger.reflexive.mill_then_land_return",
)

PERMANENT_TYPES = frozenset({"artifact", "battle", "creature", "enchantment", "land", "planeswalker"})
_MANA_SYMBOL_RE = re.compile(r"\{([^}]+)\}")


def _normalize_tokens(values: Iterable[str]) -> frozenset[str]:
    return frozenset(
        token.strip().casefold()
        for token in values
        if isinstance(token, str) and token.strip()
    )


def _extract_primary_types(type_line: str) -> frozenset[str]:
    left = type_line.split("—", 1)[0].split("-", 1)[0]
    return _normalize_tokens(left.split())


def _extract_subtypes(type_line: str) -> frozenset[str]:
    if "—" in type_line:
        right = type_line.split("—", 1)[1]
    elif "-" in type_line:
        right = type_line.split("-", 1)[1]
    else:
        return frozenset()
    return _normalize_tokens(right.split())


def _mana_cost_with_x_zero(mana_cost: str | None) -> tuple[str | None, int]:
    """Replace ``{X}`` with ``{0}`` (CR 107.3h / Irma ruling 2026-01-27) and return mana value."""
    if not mana_cost:
        return (None, 0)
    normalized = re.sub(r"\{X\}", "{0}", mana_cost, flags=re.IGNORECASE)
    mv = 0
    for symbol in _MANA_SYMBOL_RE.findall(normalized):
        upper = symbol.strip().upper()
        if upper.isdigit():
            mv += int(upper)
        elif upper == "X":
            mv += 0
        else:
            mv += 1
    return (normalized, mv)


# ---------------------------------------------------------------------------
# Event conditions & effect specs
# ---------------------------------------------------------------------------

def heroes_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "source_controller", "op": "eq", "value": "$source.controller"},
            {"field": "source_subtypes_any", "op": "eq", "value": sorted(HEROES_SUBTYPES)},
        ]
    }


def heroes_effect_spec() -> dict[str, Any]:
    return {"op": HEROES_OPERATION, HEROES_MARKER_FIELD: 1, "counter": "+1/+1", "draw": 1}


def irma_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "player", "op": "eq", "value": "$source.controller"},
            {"field": "step", "op": "eq", "value": "beginning_combat"},
        ]
    }


def irma_effect_spec() -> dict[str, Any]:
    return {
        "op": IRMA_OPERATION,
        IRMA_MARKER_FIELD: 1,
        "retained_name": IRMA_NAME,
        "retains_self_ability": True,
        "counter": "+1/+1",
        "optional_target": True,
    }


def leonardo_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "controller", "op": "eq", "value": "$source.controller"},
            {"field": "token", "op": "truthy", "value": True},
        ]
    }


def leonardo_effect_spec() -> dict[str, Any]:
    return {
        "op": LEONARDO_OPERATION,
        LEONARDO_MARKER_FIELD: 1,
        "counter": "+1/+1",
        "optional": True,
        "once_per_turn": True,
    }


def mole_module_event_condition() -> dict[str, Any]:
    return {
        "all": [
            {"field": "target_kind", "op": "eq", "value": "player"},
            {"field": "combat", "op": "truthy", "value": True},
            {"field": "source_logical_object_id", "op": "eq", "value": "$source.logical_object_id"},
        ]
    }


def mole_module_effect_spec() -> dict[str, Any]:
    return {
        "op": MOLE_MODULE_OPERATION,
        MOLE_MODULE_MARKER_FIELD: 1,
        "mill_count": 4,
        "optional_put_permanent": True,
    }


# ---------------------------------------------------------------------------
# Runtime dependency walkers (used by tests and capability auditing)
# ---------------------------------------------------------------------------

def _nested_effects(program: Any) -> Iterable[Any]:
    from .effect_shape_walkers import nested_effects

    return nested_effects((program.effects, program.handlers))


def heroes_runtime_dependencies(program: Any) -> tuple[str, ...]:
    if not any(
        isinstance(eff, Mapping) and HEROES_MARKER_FIELD in eff
        for eff in _nested_effects(program)
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("damage.dealt.batch", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(heroes_event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(heroes_effect_spec())
    ):
        raise ValueError("Heroes in a Half Shell requires its exact combat-damage batch trigger")
    return HEROES_DEPENDENCIES


def irma_runtime_dependencies(program: Any) -> tuple[str, ...]:
    if not any(
        isinstance(eff, Mapping) and IRMA_MARKER_FIELD in eff
        for eff in _nested_effects(program)
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("step.begin", "battlefield")
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(irma_event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(irma_effect_spec())
    ):
        raise ValueError("Irma, Part-Time Mutant requires its exact beginning-of-combat trigger")
    return IRMA_DEPENDENCIES


def leonardo_runtime_dependencies(program: Any) -> tuple[str, ...]:
    if not any(
        isinstance(eff, Mapping) and LEONARDO_MARKER_FIELD in eff
        for eff in _nested_effects(program)
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("permanent.enter", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(leonardo_event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(leonardo_effect_spec())
    ):
        raise ValueError("Leonardo, the Balance requires its exact token-entry trigger")
    return LEONARDO_DEPENDENCIES


def mole_module_runtime_dependencies(program: Any) -> tuple[str, ...]:
    if not any(
        isinstance(eff, Mapping) and MOLE_MODULE_MARKER_FIELD in eff
        for eff in _nested_effects(program)
    ):
        return ()
    if (
        (program.event, program.active_zone) != ("damage.dealt.self", "battlefield")
        or program.target_schema is not None
        or program.cost_schema is not None
        or program.handlers
        or FrozenMap(program.event_condition or {}) != FrozenMap(mole_module_event_condition())
        or len(program.effects) != 1
        or FrozenMap(program.effects[0]) != FrozenMap(mole_module_effect_spec())
    ):
        raise ValueError("Mole Module requires its exact combat-damage trigger")
    return MOLE_MODULE_DEPENDENCIES


# ---------------------------------------------------------------------------
# Ruling-backed bounded rules helpers
# ---------------------------------------------------------------------------

def qualifying_heroes_damage_batches(
    damage_events: Sequence[Mapping[str, Any]],
    *,
    controller: str,
) -> tuple[dict[str, Any], ...]:
    """Group combat damage events to players per damaged player (2026-01-27 ruling).

    Each returned batch represents one triggered instance on the stack:
    ``{"recipient_id": str, "creature_refs": tuple[str, ...], "draw": 1}``.
    Only positive combat damage dealt to a player by creatures controlled by
    ``controller`` having at least one subtype in Mutant, Ninja, or Turtle counts.
    """
    if not isinstance(controller, str) or not controller:
        raise ValueError("controller must be a non-empty string")
    per_player: dict[str, list[str]] = {}
    seen_per_player: dict[str, set[str]] = {}
    for event in damage_events:
        if not event.get("is_combat"):
            continue
        if event.get("target_kind") != "player":
            continue
        if int(event.get("amount", 0)) <= 0:
            continue
        if event.get("source_controller") != controller:
            continue
        if "creature" not in _extract_primary_types(str(event.get("type_line", ""))):
            continue
        if not (_extract_subtypes(str(event.get("type_line", ""))) & HEROES_SUBTYPES):
            continue
        recipient_id = str(event.get("recipient_id") or "")
        source_ref = str(event.get("source_ref") or "")
        if not recipient_id or not source_ref:
            continue
        seen = seen_per_player.setdefault(recipient_id, set())
        if source_ref not in seen:
            seen.add(source_ref)
            per_player.setdefault(recipient_id, []).append(source_ref)
    return tuple(
        {
            "recipient_id": recipient_id,
            "creature_refs": tuple(sorted(per_player[recipient_id])),
            "draw": 1,
        }
        for recipient_id in sorted(per_player)
    )


@dataclass(frozen=True, slots=True)
class IrmaCopyResolution:
    """Bounded resolution record for Irma, Part-Time Mutant's combat-begin trigger."""

    fizzled: bool
    became_copy: bool
    placed_counter: bool
    triggers_etb: bool
    copiable_values: dict[str, Any] | None


def build_irma_copy_snapshot(
    source_ref: str,
    target_copiable_values: Mapping[str, Any] | None,
    *,
    target_chosen: bool,
    target_is_legal: bool,
) -> IrmaCopyResolution:
    """Resolve Irma's beginning-of-combat trigger honoring all five 2026-01-27 rulings.

    - ``target_chosen=False``: no copy, still places +1/+1 counter on Irma.
    - ``target_chosen=True, target_is_legal=False``: entire ability fizzles (no copy, no counter).
    - Copies printed/underlying copiable values only (strips non-copiable keys like
      ``tapped``, ``counters``, ``attachments``), forces ``name = "Irma, Part-Time Mutant"``,
      retains Irma's combat-begin triggered ability, normalizes ``{X}`` in ``mana_cost`` to 0,
      and never triggers ETB / enters-with effects (``triggers_etb=False``).
    """
    if not isinstance(source_ref, str) or not source_ref:
        raise ValueError("source_ref must be a non-empty string")
    if not target_chosen:
        return IrmaCopyResolution(
            fizzled=False,
            became_copy=False,
            placed_counter=True,
            triggers_etb=False,
            copiable_values=None,
        )
    if not target_is_legal or target_copiable_values is None:
        return IrmaCopyResolution(
            fizzled=True,
            became_copy=False,
            placed_counter=False,
            triggers_etb=False,
            copiable_values=None,
        )
    underlying = target_copiable_values.get("copiable_values")
    base = dict(underlying) if isinstance(underlying, Mapping) else dict(target_copiable_values)
    for non_copiable in ("tapped", "counters", "attachments", "auras", "equipment", "copiable_values"):
        base.pop(non_copiable, None)
    norm_cost, norm_mv = _mana_cost_with_x_zero(base.get("mana_cost"))
    base["name"] = IRMA_NAME
    base["mana_cost"] = norm_cost
    base["mana_value"] = norm_mv
    base["retained_ability"] = IRMA_TRIGGER_TEXT
    base["source_ref"] = source_ref
    return IrmaCopyResolution(
        fizzled=False,
        became_copy=True,
        placed_counter=True,
        triggers_etb=False,
        copiable_values=base,
    )


def resolve_leonardo_token_trigger(
    *,
    is_token: bool,
    event_controller: str,
    source_controller: str,
    accepted: bool,
    used_this_turn: bool,
    controlled_creature_refs: Sequence[str],
) -> dict[str, Any]:
    """Evaluate Leonardo, the Balance's once-per-turn optional token-entry trigger."""
    if not is_token or event_controller != source_controller:
        return {
            "triggered": False,
            "counters_placed": (),
            "used_this_turn": bool(used_this_turn),
        }
    if used_this_turn or not accepted:
        return {
            "triggered": True,
            "counters_placed": (),
            "used_this_turn": bool(used_this_turn),
        }
    refs = tuple(sorted({ref for ref in controlled_creature_refs if isinstance(ref, str) and ref}))
    return {
        "triggered": True,
        "counters_placed": refs,
        "used_this_turn": True,
    }


def eligible_mole_module_permanents(milled_cards: Sequence[Mapping[str, Any]]) -> tuple[dict[str, Any], ...]:
    """Return permanent cards from among the cards milled by Mole Module."""
    eligible: list[dict[str, Any]] = []
    for card in milled_cards:
        if _extract_primary_types(str(card.get("type_line", ""))) & PERMANENT_TYPES:
            eligible.append(dict(card))
    return tuple(eligible)


def resolve_mole_module_trigger(
    milled_cards: Sequence[Mapping[str, Any]],
    *,
    chosen_card_ref: str | None = None,
) -> dict[str, Any]:
    """Resolve Mole Module's mill-four and optional permanent deployment trigger."""
    milled = tuple(dict(card) for card in milled_cards[:4])
    eligible = eligible_mole_module_permanents(milled)
    eligible_refs = {str(card.get("ref") or "") for card in eligible}
    put_onto_battlefield: str | None = None
    if chosen_card_ref is not None:
        if chosen_card_ref not in eligible_refs:
            raise ValueError(f"Chosen card {chosen_card_ref!r} is not an eligible milled permanent")
        put_onto_battlefield = chosen_card_ref
    return {
        "milled_refs": tuple(str(card.get("ref") or "") for card in milled),
        "eligible_permanent_refs": tuple(sorted(eligible_refs - {""})),
        "put_onto_battlefield": put_onto_battlefield,
    }


# ---------------------------------------------------------------------------
# Fail-closed face compilation helper
# ---------------------------------------------------------------------------

def _compile_residual_node_face(
    faces: Sequence[Any],
    *,
    face_name: str,
    node_index: int,
    expected_text: str,
    dependencies: tuple[str, ...],
    template_id: str,
    event: str,
    event_cond: dict[str, Any],
    effect: dict[str, Any],
    mechanics: tuple[str, ...],
    reason: str,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    from ..compiler.dependency_gate import explicit_capabilities_gate
    from ..compiler.ir_model import OracleFaceIR, OracleNode, SourceSpan, append_residual

    updated = []
    for face in faces:
        nodes = list(face.nodes)
        if face.face_name != face_name or node_index >= len(nodes):
            updated.append(face)
            continue
        target = nodes[node_index]
        normalized = " ".join(material_line_for(target.text).split())
        if normalized.casefold() != expected_text.casefold():
            updated.append(face)
            continue
        # Preserve already-exact residual_ids from other nodes untouched.
        old_residual_ids = set(target.residual_ids)
        kept_residuals = [r for r in face.residuals if r.residual_id not in old_residual_ids]
        gate = explicit_capabilities_gate(
            dependencies,
            capability_registry=capability_registry,
            capability_profile=capability_profile,
        )
        closure = gate.closure
        span = SourceSpan(target.span.start, target.span.end, target.span.line)
        text = face.oracle_text[span.start:span.end]
        blocked = (
            (
                append_residual(
                    kept_residuals,
                    kind="dependency_contract",
                    text=text,
                    span=span,
                    reason=reason,
                    blockers=gate.blockers,
                ),
            )
            if gate.blockers
            else ()
        )
        replacement = OracleNode(
            node_id=target.node_id,
            kind="triggered_ability",
            text=text,
            span=span,
            active_zone="battlefield",
            event=event,
            event_condition=event_cond,
            lowerable=False,
            exact=not blocked,
            template_id=template_id,
            effects=(effect,),
            mechanics=mechanics,
            residual_ids=blocked,
            capability_dependencies=gate.capabilities,
            capability_closure=closure.reachable if closure else (),
            capability_profile=closure.profile if closure else None,
            capability_fingerprint=closure.fingerprint if closure else None,
        )
        nodes[node_index] = replacement
        updated.append(
            OracleFaceIR(
                face_id=face.face_id,
                face_name=face.face_name,
                oracle_text=face.oracle_text,
                nodes=tuple(nodes),
                residuals=tuple(kept_residuals),
            )
        )
    return tuple(updated)


def compile_heroes_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    return _compile_residual_node_face(
        faces,
        face_name=HEROES_NAME,
        node_index=1,
        expected_text=HEROES_TRIGGER_TEXT,
        dependencies=HEROES_DEPENDENCIES,
        template_id=HEROES_TEMPLATE_ID,
        event="damage.dealt.batch",
        event_cond=heroes_event_condition(),
        effect=heroes_effect_spec(),
        mechanics=(
            "heroes-half-shell-combat-damage-batch",
            "cr-510-combat-damage-step",
            "cr-603-handling-triggered-abilities",
        ),
        reason=(
            "Heroes in a Half Shell requires per-player combat damage batching for "
            "controlled Mutants, Ninjas, and/or Turtles with +1/+1 counters and card draw."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_irma_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    return _compile_residual_node_face(
        faces,
        face_name=IRMA_NAME,
        node_index=0,
        expected_text=IRMA_TRIGGER_TEXT,
        dependencies=IRMA_DEPENDENCIES,
        template_id=IRMA_TEMPLATE_ID,
        event="step.begin",
        event_cond=irma_event_condition(),
        effect=irma_effect_spec(),
        mechanics=(
            "irma-part-time-mutant-combat-copy",
            "cr-603-handling-triggered-abilities",
            "cr-707-copying-objects",
        ),
        reason=(
            "Irma, Part-Time Mutant requires optional targeted self-copying retaining name "
            "and triggered ability followed by placing a +1/+1 counter on resolution."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_leonardo_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    return _compile_residual_node_face(
        faces,
        face_name=LEONARDO_NAME,
        node_index=0,
        expected_text=LEONARDO_TRIGGER_TEXT,
        dependencies=LEONARDO_DEPENDENCIES,
        template_id=LEONARDO_TEMPLATE_ID,
        event="permanent.enter",
        event_cond=leonardo_event_condition(),
        effect=leonardo_effect_spec(),
        mechanics=(
            "leonardo-balance-token-entry-counters",
            "cr-603-handling-triggered-abilities",
        ),
        reason=(
            "Leonardo, the Balance requires a once-per-turn optional team +1/+1 counter "
            "trigger on controlled token entry."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


def compile_mole_module_faces(
    faces: Sequence[Any],
    *,
    material_line_for: Any,
    capability_registry: Any,
    capability_profile: str,
) -> tuple[Any, ...]:
    return _compile_residual_node_face(
        faces,
        face_name=MOLE_MODULE_NAME,
        node_index=1,
        expected_text=MOLE_MODULE_TRIGGER_TEXT,
        dependencies=MOLE_MODULE_DEPENDENCIES,
        template_id=MOLE_MODULE_TEMPLATE_ID,
        event="damage.dealt.self",
        event_cond=mole_module_event_condition(),
        effect=mole_module_effect_spec(),
        mechanics=(
            "mole-module-combat-damage-mill-permanent",
            "cr-510-combat-damage-step",
            "cr-701-13-mill",
        ),
        reason=(
            "Mole Module requires milling four cards on combat damage to a player and "
            "optionally putting a permanent card from among them onto the battlefield."
        ),
        material_line_for=material_line_for,
        capability_registry=capability_registry,
        capability_profile=capability_profile,
    )


__all__ = [
    "HEROES_CAPABILITY",
    "HEROES_DEPENDENCIES",
    "HEROES_MARKER_FIELD",
    "HEROES_NAME",
    "HEROES_OPERATION",
    "HEROES_ORACLE_ID",
    "HEROES_SUBTYPES",
    "HEROES_TEMPLATE_ID",
    "HEROES_TRIGGER_TEXT",
    "IRMA_CAPABILITY",
    "IRMA_DEPENDENCIES",
    "IRMA_MARKER_FIELD",
    "IRMA_NAME",
    "IRMA_OPERATION",
    "IRMA_ORACLE_ID",
    "IRMA_TEMPLATE_ID",
    "IRMA_TRIGGER_TEXT",
    "IrmaCopyResolution",
    "LEONARDO_CAPABILITY",
    "LEONARDO_DEPENDENCIES",
    "LEONARDO_MARKER_FIELD",
    "LEONARDO_NAME",
    "LEONARDO_OPERATION",
    "LEONARDO_ORACLE_ID",
    "LEONARDO_TEMPLATE_ID",
    "LEONARDO_TRIGGER_TEXT",
    "MOLE_MODULE_CAPABILITY",
    "MOLE_MODULE_DEPENDENCIES",
    "MOLE_MODULE_MARKER_FIELD",
    "MOLE_MODULE_NAME",
    "MOLE_MODULE_OPERATION",
    "MOLE_MODULE_ORACLE_ID",
    "MOLE_MODULE_TEMPLATE_ID",
    "MOLE_MODULE_TRIGGER_TEXT",
    "PERMANENT_TYPES",
    "build_irma_copy_snapshot",
    "compile_heroes_faces",
    "compile_irma_faces",
    "compile_leonardo_faces",
    "compile_mole_module_faces",
    "eligible_mole_module_permanents",
    "heroes_effect_spec",
    "heroes_event_condition",
    "heroes_runtime_dependencies",
    "irma_effect_spec",
    "irma_event_condition",
    "irma_runtime_dependencies",
    "leonardo_effect_spec",
    "leonardo_event_condition",
    "leonardo_runtime_dependencies",
    "mole_module_effect_spec",
    "mole_module_event_condition",
    "mole_module_runtime_dependencies",
    "qualifying_heroes_damage_batches",
    "resolve_leonardo_token_trigger",
    "resolve_mole_module_trigger",
]
