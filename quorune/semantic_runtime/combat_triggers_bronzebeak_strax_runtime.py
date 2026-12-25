"""Stage B runtime handlers, binders, and intents for P2 Bundles ``p2-b2-39`` & ``p2-b2-40`` (``p2-sb-53``).

Covers 2 single-card bundles:
1. Bronzebeak Foragers (``p2-b2-39``, ``0f5f6f3e-1b3c-43e2-b11d-bd454366845c``, ``{3}{W}``)
   - ETB trigger: When this creature enters, for each opponent, exile up to one target
     nonland permanent that player controls until this creature leaves the battlefield.
     (CR 610.3: if Bronzebeak Foragers leaves the battlefield before this resolves,
     none of the targets are exiled; tokens cease to exist and do not return;
     cards removed from exile before LTB do not return — Scryfall 2023-11-10.)
   - Activated ability: ``{X}{W}``: Put target card with mana value X exiled with this
     creature into its owner's graveyard. You gain X life.
     (CR 107.3, 602.2, 608.2b, 610.3.)
2. Strax, Sontaran Nurse (``p2-b2-40``, ``ffde2558-2168-4b40-a31a-86d160bdb289``, ``{3}{R}{G}``)
   - Vigilance, trample (CR 702.19, 702.20).
   - Grenades! — ``{2}, {T}, Sacrifice an artifact``: Choose a player at random. When you do,
     Strax fights another target creature that player controls.
     (CR 602.2, 603.12, 608.2b, 701.14a, 701.14b; Scryfall 2023-10-13: player is chosen
     at random, Strax's controller chooses which of their creatures it fights.)
   - Glory of Battle — Whenever Strax deals damage to a creature, put a +1/+1 counter on Strax.
     (CR 122.1, 603.2; Scryfall 2023-10-13: if Strax takes lethal damage while fighting,
     SBAs destroy Strax before the +1/+1 counter can save it.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from typing import Any

from .context import SemanticNodeError


def _current_resolving_item(
    sink: Any,
    stack_ref: str,
    actor: str,
    allowed_kinds: frozenset[str],
) -> Any:
    """Return the currently resolving stack item matching ``stack_ref`` for ``actor``."""
    for item in reversed(sink.state.stack):
        if item.ref == stack_ref:
            if (
                item.controller != actor
                or item.kind not in allowed_kinds
                or item.context.get("currently_resolving") is not True
            ):
                raise SemanticNodeError("Stack item is not currently resolving for this actor")
            return item
    raise SemanticNodeError(f"Resolving stack item not found: {stack_ref}")

# ---------------------------------------------------------------------------
# Card & capability metadata
# ---------------------------------------------------------------------------

BRONZEBEAK_NAME = "Bronzebeak Foragers"
BRONZEBEAK_ORACLE_ID = "0f5f6f3e-1b3c-43e2-b11d-bd454366845c"
BRONZEBEAK_ETB_OP = "p2_b2_39_bronzebeak_foragers_etb"
BRONZEBEAK_ETB_HANDLER_ID = "choice.p2-b2-39.bronzebeak-foragers-etb.v1"
BRONZEBEAK_ETB_CAPABILITY = "zone.exile_until_source_departure.bronzebeak_foragers"
BRONZEBEAK_ETB_TEMPLATE_ID = "p2-b2-39-bronzebeak-foragers-etb-v1"
BRONZEBEAK_ETB_DEPS: tuple[str, ...] = (
    "zone.exile_until_source_departure.fixed",
    "target.cardinality.any_number",
    "target.set.one_per_player",
    "target.revalidate_resolution",
    "trigger.event.normalized_zone_change",
    "trigger.placement.apnap",
)

BRONZEBEAK_ACTIVATE_OP = "p2_b2_39_bronzebeak_foragers_activate"
BRONZEBEAK_ACTIVATE_HANDLER_ID = "choice.p2-b2-39.bronzebeak-foragers-activate.v1"
BRONZEBEAK_ACTIVATE_CAPABILITY = "activation.mana_cost.bronzebeak_foragers_exiled_mv"
BRONZEBEAK_ACTIVATE_TEMPLATE_ID = "p2-b2-39-bronzebeak-foragers-activate-v1"
BRONZEBEAK_ACTIVATE_DEPS: tuple[str, ...] = (
    "activation.mana_cost.announced_x",
    "life.change.effect",
    "target.revalidate_resolution",
    "zone.exile.linked_ability_pair",
)

STRAX_NAME = "Strax, Sontaran Nurse"
STRAX_ORACLE_ID = "ffde2558-2168-4b40-a31a-86d160bdb289"
STRAX_GRENADES_OP = "p2_b2_40_strax_grenades"
STRAX_GRENADES_HANDLER_ID = "choice.p2-b2-40.strax-grenades.v1"
STRAX_GRENADES_CAPABILITY = "activation.selected_zone_change.strax_grenades"
STRAX_GRENADES_TEMPLATE_ID = "p2-b2-40-strax-grenades-v1"
STRAX_GRENADES_DEPS: tuple[str, ...] = (
    "activation.selected_zone_change.fixed",
    "damage.amount.positive",
    "damage.result.creature_mark",
    "target.revalidate_resolution",
)

P2_B2_39_OPS = frozenset({
    BRONZEBEAK_ETB_OP,
    BRONZEBEAK_ACTIVATE_OP,
    STRAX_GRENADES_OP,
})

P2_B2_39_CAPABILITIES: tuple[str, ...] = (
    BRONZEBEAK_ETB_CAPABILITY,
    BRONZEBEAK_ACTIVATE_CAPABILITY,
    STRAX_GRENADES_CAPABILITY,
)

P2_B2_39_ORACLE_IDS: dict[str, str] = {
    BRONZEBEAK_NAME: BRONZEBEAK_ORACLE_ID,
    STRAX_NAME: STRAX_ORACLE_ID,
}


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------



def _card_by_ref(host: Any, ref: str) -> Any | None:
    return next((c for c in host.state.cards.values() if c.ref == ref), None)


def _source_identity_for_item(host: Any, item: Any) -> tuple[str, str, str]:
    source_oid = str(item.source_object_id or "")
    source_logical = str(item.context.get("source_logical_object_id") or "")
    source_ref = str(item.context.get("source_ref") or "")
    if source_oid:
        card = host.state.cards.get(source_oid)
        if card is not None:
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
            if not source_ref:
                source_ref = str(card.ref or "")
    if not source_oid and source_ref:
        card = _card_by_ref(host, source_ref)
        if card is not None:
            source_oid = str(card.object_id or "")
            if not source_logical:
                source_logical = str(card.logical_object_id or "")
    return source_oid, source_logical, source_ref


def _is_nonland_permanent_on_battlefield(host: Any, card: Any | None) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    eff = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(eff.get("type_line") or ""))
    return "land" not in types




def _is_creature_on_battlefield(host: Any, card: Any | None) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    eff = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(eff.get("type_line") or ""))
    return "creature" in types


def _card_mana_value(host: Any, card: Any) -> int | None:
    eff = host._effective_card_data(card)
    raw = eff.get("mana_value")
    if raw is None:
        raw = eff.get("cmc")
    if raw is None:
        rec = host.card_record(card) if callable(getattr(host, "card_record", None)) else None
        if rec is not None:
            raw = getattr(rec, "mana_value", None)
    if isinstance(raw, bool):
        return None
    if isinstance(raw, int):
        return raw
    if isinstance(raw, float) and raw.is_integer():
        return int(raw)
    return None


def bronzebeak_linked_exiled_cards(host: Any, source_oid: str, source_logical: str) -> list[Any]:
    """Return current exiled cards linked to this exact source incarnation."""
    from ..conditional_exile_model import (
        conditional_return_objects,
        source_conditional_bindings,
    )
    from ..continuous_effect_model import ContinuousObjectIdentity

    source = host.state.cards.get(source_oid)
    if source is None or source.logical_object_id != source_logical:
        return []
    identity = ContinuousObjectIdentity(source_oid, source_logical)
    result: list[Any] = []
    seen: set[str] = set()
    for binding in source_conditional_bindings(source):
        if binding.source != identity:
            continue
        for exiled in conditional_return_objects(binding, host.state.cards):
            if exiled.zone == "exile" and exiled.object_id not in seen:
                seen.add(exiled.object_id)
                result.append(exiled)
    return result




def is_legal_bronzebeak_etb_target(host: Any, card: Any | None, actor: str) -> bool:
    """Return True if ``card`` is a legal Bronzebeak Foragers ETB target."""
    if not _is_nonland_permanent_on_battlefield(host, card):
        return False
    if card.controller == actor or card.controller not in host.active_seats:
        return False
    eff = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def is_legal_strax_fight_target(
    host: Any,
    card: Any | None,
    *,
    actor: str,
    chosen_player: str,
    source_object_id: str,
) -> bool:
    """Return True if ``card`` is another legal creature controlled by ``chosen_player``."""
    if not _is_creature_on_battlefield(host, card):
        return False
    if card.controller != chosen_player or card.object_id == source_object_id:
        return False
    eff = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and card.controller != actor:
        return False
    return True


def deterministic_random_player_p2_b2_40(
    host: Any,
    *,
    stack_ref: str,
    source_object_id: str,
    candidates: tuple[str, ...],
) -> str:
    """Deterministically pick one living seat from ``candidates`` using state seed."""
    ordered = tuple(sorted(candidates))
    if not ordered:
        return ""
    seed_val = getattr(host.state, "rng_seed", 0)
    turn_seq = getattr(host.state, "turn_sequence", 0)
    payload = f"p2_b2_40:strax_grenades:{seed_val}:{turn_seq}:{stack_ref}:{source_object_id}:{','.join(ordered)}"
    digest = sha256(payload.encode("utf-8")).digest()
    idx = int.from_bytes(digest[:8], "big") % len(ordered)
    return ordered[idx]


def _extract_announced_x(item: Any, raw_effect: Mapping[str, Any]) -> int:
    for key in ("announced_x", "x_value", "x"):
        val = item.context.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            return val
    for key in ("announced_x", "x_value", "x"):
        val = raw_effect.get(key)
        if isinstance(val, int) and not isinstance(val, bool) and val >= 0:
            return val
    return 0


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BronzebeakEtbExileIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    targets: tuple[tuple[str, str, str], ...]
    reason: str = BRONZEBEAK_NAME


@dataclass(frozen=True, slots=True)
class BronzebeakActivateIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    source_ref: str
    card_ref: str
    expected_logical_object_id: str
    expected_owner: str
    x_value: int
    reason: str = BRONZEBEAK_NAME


@dataclass(frozen=True, slots=True)
class StraxGrenadesFightIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    chosen_player: str
    target_ref: str
    target_logical_object_id: str
    reason: str = STRAX_NAME


P2_B2_39_INTENT_TYPES = (
    BronzebeakEtbExileIntent,
    BronzebeakActivateIntent,
    StraxGrenadesFightIntent,
)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b2_39_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving ``p2-b2-39`` / ``p2-b2-40`` stack items to committed facts."""
    op = raw_effect.get("op")
    if op not in P2_B2_39_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    if op == BRONZEBEAK_ETB_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("Bronzebeak Foragers ETB requires a resolving triggered ability")
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        bound: dict[str, Any] = {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
        }
        prebound = tuple(item.targets or ())
        if prebound:
            bound["prebound_targets"] = prebound
        return bound

    if op == BRONZEBEAK_ACTIVATE_OP:
        if item.kind not in {"activated_ability", "activated_ability_copy"}:
            raise ValueError("Bronzebeak Foragers activation requires a resolving activated ability")
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        x_value = _extract_announced_x(item, raw_effect)
        linked = bronzebeak_linked_exiled_cards(host, source_oid, source_logical)
        candidates = [
            [card.ref, str(card.logical_object_id), str(card.owner)]
            for card in sorted(linked, key=lambda c: c.ref)
            if _card_mana_value(host, card) == x_value
        ]
        bound = {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
            "x_value": x_value,
            "candidates": candidates,
        }
        prebound = tuple(item.targets or ())
        if prebound:
            bound["prebound_targets"] = prebound
        return bound

    if op == STRAX_GRENADES_OP:
        if item.kind not in {"activated_ability", "activated_ability_copy"}:
            raise ValueError("Strax Grenades! requires a resolving activated ability")
        source_oid, source_logical, source_ref = _source_identity_for_item(host, item)
        active = tuple(sorted(host.active_seats))
        chosen_player = str(item.context.get("chosen_player") or "")
        if not chosen_player or chosen_player not in host.active_seats:
            chosen_player = deterministic_random_player_p2_b2_40(
                host,
                stack_ref=item.ref,
                source_object_id=source_oid,
                candidates=active,
            )
        bound = {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": source_oid,
            "source_logical_object_id": source_logical,
            "source_ref": source_ref,
            "chosen_player": chosen_player,
        }
        prebound = tuple(item.targets or ())
        if prebound:
            bound["prebound_targets"] = prebound
        return bound

    return None


# ---------------------------------------------------------------------------
# Intent executors (invoked from creation_execution.py)
# ---------------------------------------------------------------------------

def execute_p2_b2_39_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, BronzebeakEtbExileIntent):
        return intent.actor, _execute_bronzebeak_etb_exile(sink, intent)
    if isinstance(intent, BronzebeakActivateIntent):
        return intent.actor, _execute_bronzebeak_activate(sink, intent)
    if isinstance(intent, StraxGrenadesFightIntent):
        return intent.actor, _execute_strax_grenades_fight(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-39 intent: {type(intent).__name__}")


def _execute_bronzebeak_etb_exile(sink: Any, intent: BronzebeakEtbExileIntent) -> dict[str, Any]:
    """Simultaneously exile targeted nonland permanents linked to Bronzebeak Foragers (CR 610.3).

    Scryfall 2023-11-10:
    - If Bronzebeak Foragers leaves the battlefield before this resolves, exile nothing.
    - Tokens exiled this way cease to exist and do not return on LTB.
    - Cards that leave exile before LTB (e.g. via the activated ability) do not return.
    """
    from ..conditional_exile_model import ConditionalExileBinding, conditional_source_remains
    from ..continuous_effect_model import ContinuousObjectIdentity
    from ..linked_exile_return_model import ExiledObjectIdentity
    from ..zone_transitions import ZoneTransitionOwner
    from ..zone_trigger_events import ZoneTransitionKind

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )

    source_identity = ContinuousObjectIdentity(intent.source_object_id, intent.source_logical_object_id)
    if not conditional_source_remains(source_identity, sink.state.cards):
        return {"exiled": (), "source_left_early": True}

    to_exile: list[Any] = []
    seen_opponents: set[str] = set()
    for target_ref, expected_logical, expected_opponent in intent.targets:
        card = _card_by_ref(sink, target_ref)
        if (
            card is None
            or (expected_logical and card.logical_object_id != expected_logical)
            or not is_legal_bronzebeak_etb_target(sink, card, intent.actor)
            or (expected_opponent and card.controller != expected_opponent)
            or card.controller in seen_opponents
        ):
            continue
        seen_opponents.add(card.controller)
        to_exile.append(card)

    if not to_exile:
        return {"exiled": (), "source_left_early": False}

    owner = ZoneTransitionOwner(sink)
    changes = [(card.object_id, "exile") for card in to_exile]
    transition_kinds = {card.object_id: ZoneTransitionKind.ORDINARY for card in to_exile}
    exiling_controllers = {card.object_id: intent.actor for card in to_exile}
    owner.move_cards_simultaneously(
        changes,
        reason=intent.reason,
        transition_kinds=transition_kinds,
        exiling_controllers=exiling_controllers,
    )

    exiled_identities: list[ExiledObjectIdentity] = []
    exiled_refs: list[str] = []
    for card in to_exile:
        current = sink.state.cards.get(card.object_id)
        if current is not None and current.zone == "exile":
            exiled_refs.append(current.ref)
            if not current.is_token:
                exiled_identities.append(
                    ExiledObjectIdentity(
                        object_id=current.object_id,
                        ref=current.ref,
                        logical_object_id=current.logical_object_id,
                    )
                )

    if exiled_identities and conditional_source_remains(source_identity, sink.state.cards):
        binding_id = f"{intent.stack_ref}:bronzebeak-foragers-exile"
        binding = ConditionalExileBinding(
            binding_id=binding_id,
            source=source_identity,
            objects=tuple(exiled_identities),
            schema_version=1,
        )
        owner.remember_conditional_exile(binding)

    sink._log(
        intent.actor,
        "bronzebeak_foragers.exile",
        f"Bronzebeak Foragers exiled {len(exiled_refs)} permanent(s).",
        {"exiled": exiled_refs, "binding_source": intent.source_object_id},
        importance=1,
        changed_objects=exiled_refs,
    )
    return {"exiled": tuple(exiled_refs), "source_left_early": False}


def _execute_bronzebeak_activate(sink: Any, intent: BronzebeakActivateIntent) -> dict[str, Any]:
    """Resolve Bronzebeak Foragers' ``{X}{W}`` activated ability (CR 107.3, 608.2b, 610.3)."""
    from .intents import LifeChangeIntent, ZoneMoveIntent

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"activated_ability", "activated_ability_copy"}),
    )

    if not intent.card_ref:
        return {"moved_to_graveyard": None, "life_gained": 0, "fizzled": True}

    linked = bronzebeak_linked_exiled_cards(sink, intent.source_object_id, intent.source_logical_object_id)
    linked_ids = {c.object_id for c in linked}
    card = sink._resolve_object(intent.actor, intent.card_ref, zones={"exile"})
    if (
        card is None
        or card.zone != "exile"
        or card.object_id not in linked_ids
        or (intent.expected_logical_object_id and card.logical_object_id != intent.expected_logical_object_id)
        or (intent.expected_owner and card.owner != intent.expected_owner)
        or _card_mana_value(sink, card) != intent.x_value
    ):
        return {"moved_to_graveyard": None, "life_gained": 0, "fizzled": True}

    zone_intent = ZoneMoveIntent(
        actor=intent.actor,
        object_ref=card.ref,
        expected_zones=("exile",),
        destination="graveyard",
        reason=intent.reason,
        owned_only=False,
        optional_if_missing=True,
        expected_zone_change_counter=card.zone_change_counter,
    )
    sink.move_object_intent(zone_intent)

    after = sink.state.cards.get(card.object_id)
    if after is None or after.zone != "graveyard":
        return {"moved_to_graveyard": None, "life_gained": 0, "fizzled": True}

    life_gained = 0
    if intent.x_value > 0 and intent.actor in sink.state.players and sink.state.players[intent.actor].in_game:
        res = sink.apply_life_change_intent(
            LifeChangeIntent(
                actor=intent.actor,
                player=intent.actor,
                amount=intent.x_value,
                reason=intent.reason,
                source_ref=intent.source_ref or None,
            )
        )
        life_gained = int(res) if type(res) is int else intent.x_value

    sink._log(
        intent.actor,
        "bronzebeak_foragers.process_exiled",
        f"Put {after.ref} into its owner's graveyard and gained {life_gained} life.",
        {"card": after.ref, "x_value": intent.x_value, "life_gained": life_gained},
        importance=1,
        changed_objects=[after.ref],
        changed_players=[intent.actor],
    )
    return {"moved_to_graveyard": after.ref, "life_gained": life_gained, "fizzled": False}


def _execute_strax_grenades_fight(sink: Any, intent: StraxGrenadesFightIntent) -> dict[str, Any]:
    """Resolve Strax's Grenades! fight step (CR 603.12, 608.2b, 701.14a, 701.14b)."""
    from ..creature_power_damage import resolve_simultaneous_fights

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"activated_ability", "activated_ability_copy"}),
    )

    source_card = sink.state.cards.get(intent.source_object_id)
    if (
        source_card is None
        or source_card.logical_object_id != intent.source_logical_object_id
        or not _is_creature_on_battlefield(sink, source_card)
    ):
        return {"fought": False, "chosen_player": intent.chosen_player, "fizzled": True, "dealt": ()}

    if not intent.target_ref:
        return {"fought": False, "chosen_player": intent.chosen_player, "fizzled": False, "dealt": ()}

    target_card = _card_by_ref(sink, intent.target_ref)
    if (
        target_card is None
        or (intent.target_logical_object_id and target_card.logical_object_id != intent.target_logical_object_id)
        or not is_legal_strax_fight_target(
            sink,
            target_card,
            actor=intent.actor,
            chosen_player=intent.chosen_player,
            source_object_id=intent.source_object_id,
        )
    ):
        return {"fought": False, "chosen_player": intent.chosen_player, "fizzled": True, "dealt": ()}

    amounts = resolve_simultaneous_fights(
        sink,
        ((source_card.ref, target_card.ref),),
        actor=intent.actor,
        reason=intent.reason,
        batch_ref=intent.stack_ref,
        effect={},
    )
    sink._log(
        intent.actor,
        "strax_sontaran_nurse.grenades_fight",
        f"Grenades!: {source_card.ref} fights {target_card.ref} (chosen player: {intent.chosen_player}).",
        {
            "chosen_player": intent.chosen_player,
            "source": source_card.ref,
            "target": target_card.ref,
            "amounts": list(amounts),
        },
        importance=1,
        changed_objects=[source_card.ref, target_card.ref],
    )
    return {
        "fought": True,
        "chosen_player": intent.chosen_player,
        "target": target_card.ref,
        "fizzled": False,
        "dealt": amounts,
    }


P2_B2_39_HANDLERS: tuple[Any, ...] = ()

__all__ = [
    "BRONZEBEAK_ACTIVATE_CAPABILITY",
    "BRONZEBEAK_ACTIVATE_DEPS",
    "BRONZEBEAK_ACTIVATE_HANDLER_ID",
    "BRONZEBEAK_ACTIVATE_OP",
    "BRONZEBEAK_ACTIVATE_TEMPLATE_ID",
    "BRONZEBEAK_ETB_CAPABILITY",
    "BRONZEBEAK_ETB_DEPS",
    "BRONZEBEAK_ETB_HANDLER_ID",
    "BRONZEBEAK_ETB_OP",
    "BRONZEBEAK_ETB_TEMPLATE_ID",
    "BRONZEBEAK_NAME",
    "BRONZEBEAK_ORACLE_ID",
    "BronzebeakActivateIntent",
    "BronzebeakEtbExileIntent",
    "P2_B2_39_CAPABILITIES",
    "P2_B2_39_HANDLERS",
    "P2_B2_39_INTENT_TYPES",
    "P2_B2_39_OPS",
    "P2_B2_39_ORACLE_IDS",
    "STRAX_GRENADES_CAPABILITY",
    "STRAX_GRENADES_DEPS",
    "STRAX_GRENADES_HANDLER_ID",
    "STRAX_GRENADES_OP",
    "STRAX_GRENADES_TEMPLATE_ID",
    "STRAX_NAME",
    "STRAX_ORACLE_ID",
    "StraxGrenadesFightIntent",
    "bind_p2_b2_39_effect",
    "bronzebeak_linked_exiled_cards",
    "deterministic_random_player_p2_b2_40",
    "execute_p2_b2_39_intent",
    "is_legal_bronzebeak_etb_target",
    "is_legal_strax_fight_target",
]
