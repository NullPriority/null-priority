"""Stage B runtime handlers, binders, intents, and static hooks for P2 Bundle ``p2-b2-25`` (``p2-sb-39``).

Covers 3 cards (``activation.tap_untap_cost`` batch):
1. Wayta, Trainer Prodigy (``e507df33-d150-4b21-8ddb-90799f412dd8``, ``{R}{G}{W}``)
   - Haste (already exact).
   - ``{2}{G}, {T}``: Target creature you control fights another target creature.
     Costs ``{2}`` less to activate if it targets two creatures you control.
     (CR 601.2c, 601.2f, 602.2b, 608.2b, 701.14a, 701.14b, 120.8)
   - Static: If a creature you control being dealt damage causes a triggered ability
     of a permanent you control to trigger, that ability triggers an additional time.
     (CR 603.2d; Scryfall 2023-11-10: additive across multiple copies, damage-dealt
     triggers only — never lifelink/life-gain triggers — independent instances.)
2. Sergeant John Benton (``987a0b61-2ce4-47bd-8f5e-1e7bf01d0869``, ``{1}{G}{W}``)
   - Trample, haste (already exact).
   - Share Intelligence — Whenever Sergeant John Benton deals combat damage to a player,
     you and that player each draw that many cards.
     (CR 101.4 APNAP draw order; skips departed damaged player; no-op on 0 damage.)
3. Sontaran General (``76a416fa-d97b-4c24-af41-b2382f1fd546``, ``{4}{R}``)
   - Trample, haste (already exact).
   - Battalion — Whenever this creature and at least two other creatures attack, for each
     opponent, goad up to one target creature that player controls. Those creatures can't
     block this turn.
     (CR 508.1a, 608.2b, 701.15a, 701.15b; goad lasts until controller's next turn while
     ``cant_block`` lasts until end of turn.)
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..ability_fragments import StaticComponentSpec, canonical_ability_fragments
from ..received_damage_model import RECEIVED_COMBAT_DAMAGE_EVENT, RECEIVED_DAMAGE_EVENT
from ..trigger_participation import (
    StaticTriggerParticipation,
    TriggerMultiplierPredicate,
    TriggerMultiplierSpec,
)
from .context import ReadOnlyHandlerContext, SemanticNodeError
from .intents import IntentPlan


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

WAYTA_NAME = "Wayta, Trainer Prodigy"
WAYTA_ORACLE_ID = "e507df33-d150-4b21-8ddb-90799f412dd8"
WAYTA_FIGHT_OP = "p2_b2_25_wayta_fight"
WAYTA_FIGHT_HANDLER_ID = "activation.p2-b2-25.wayta-fight.v1"
WAYTA_FIGHT_CAPABILITY = "activation.tap_untap_cost.wayta_fight"
WAYTA_FIGHT_TEMPLATE_ID = "p2-b2-25-wayta-fight-v1"
WAYTA_FIGHT_DEPS: tuple[str, ...] = (
    "damage.amount.positive",
    "damage.result.creature_mark",
    "target.revalidate_resolution",
)
WAYTA_MULTIPLIER_HANDLER_ID = "ability.static.p2-b2-25.damage-trigger-multiplier.v1"
WAYTA_MULTIPLIER_CAPABILITY = "trigger.multiplier.controlled_creature_damaged"
WAYTA_MULTIPLIER_TEMPLATE_ID = "p2-b2-25-wayta-damage-trigger-multiplier-v1"
WAYTA_MULTIPLIER_DEPS: tuple[str, ...] = (
    "trigger.participation.typed_source_event",
    "trigger.event.normalized_received_damage",
)

BENTON_NAME = "Sergeant John Benton"
BENTON_ORACLE_ID = "987a0b61-2ce4-47bd-8f5e-1e7bf01d0869"
BENTON_DRAW_OP = "p2_b2_25_sergeant_john_benton_draw"
BENTON_DRAW_HANDLER_ID = "trigger.p2-b2-25.sergeant-john-benton-draw.v1"
BENTON_DRAW_CAPABILITY = "trigger.combat_damage.shared_card_draw"
BENTON_DRAW_TEMPLATE_ID = "p2-b2-25-sergeant-john-benton-draw-v1"
BENTON_DRAW_DEPS: tuple[str, ...] = (
    "zone.draw.library_to_hand",
    "trigger.placement.apnap",
)

SONTARAN_NAME = "Sontaran General"
SONTARAN_ORACLE_ID = "76a416fa-d97b-4c24-af41-b2382f1fd546"
SONTARAN_BATTALION_OP = "p2_b2_25_sontaran_general_battalion"
SONTARAN_BATTALION_HANDLER_ID = "choice.p2-b2-25.sontaran-general-battalion.v1"
SONTARAN_BATTALION_CAPABILITY = "trigger.battalion.per_opponent_goad_cant_block"
SONTARAN_BATTALION_TEMPLATE_ID = "p2-b2-25-sontaran-general-battalion-v1"
SONTARAN_BATTALION_DEPS: tuple[str, ...] = (
    "combat.goad.fixed_instruction",
    "combat.declaration.temporary_blocker_predicate",
    "target.revalidate_resolution",
    "trigger.placement.apnap",
)

P2_B2_25_OPS = frozenset({
    WAYTA_FIGHT_OP,
    BENTON_DRAW_OP,
    SONTARAN_BATTALION_OP,
})

P2_B2_25_CAPABILITIES: tuple[str, ...] = (
    WAYTA_FIGHT_CAPABILITY,
    WAYTA_MULTIPLIER_CAPABILITY,
    BENTON_DRAW_CAPABILITY,
    SONTARAN_BATTALION_CAPABILITY,
)

P2_B2_25_ORACLE_IDS: dict[str, str] = {
    WAYTA_NAME: WAYTA_ORACLE_ID,
    BENTON_NAME: BENTON_ORACLE_ID,
    SONTARAN_NAME: SONTARAN_ORACLE_ID,
}

_WAYTA_DAMAGE_EVENTS = frozenset({
    "damage.dealt",
    "damage.dealt.self",
    RECEIVED_DAMAGE_EVENT,
    f"{RECEIVED_DAMAGE_EVENT}.self",
    RECEIVED_COMBAT_DAMAGE_EVENT,
    f"{RECEIVED_COMBAT_DAMAGE_EVENT}.self",
})


# ---------------------------------------------------------------------------
# Internal helpers
# ---------------------------------------------------------------------------



def _card_by_ref(host: Any, ref: str) -> Any | None:
    return next((c for c in host.state.cards.values() if c.ref == ref), None)




def _is_creature_on_battlefield(host: Any, card: Any | None) -> bool:
    if card is None or card.zone != "battlefield" or card.phased_out:
        return False
    eff = host._effective_card_data(card)
    types, _, _ = host._type_parts(str(eff.get("type_line") or ""))
    return "creature" in types


def is_legal_goad_target_p2_b2_25(host: Any, card: Any | None, actor: str) -> bool:
    """Return True if ``card`` is a legal goad target controlled by an opponent of ``actor``."""
    if not _is_creature_on_battlefield(host, card):
        return False
    if card.controller == actor or card.controller not in host.active_seats:
        return False
    eff = host._effective_card_data(card)
    keywords = {str(k).casefold() for k in (eff.get("keywords") or ())}
    if "shroud" in keywords or "hexproof" in keywords:
        return False
    return True


def _source_static_handler_entries(
    host: Any,
    card: Any,
    characteristics: Mapping[str, Any] | None,
    handler_id: str,
) -> list[Mapping[str, Any]]:
    semantics = getattr(host, "semantics", None)
    if semantics is None or not callable(getattr(host, "semantic_program_is_current_trusted", None)):
        return []
    data = characteristics if characteristics is not None else host._effective_card_data(card)
    matched: list[Mapping[str, Any]] = []
    seen_keys: set[str] = set()
    for fragment in canonical_ability_fragments(data.get("ability_fragments", ())):
        if not isinstance(fragment, StaticComponentSpec) or fragment.semantic_key in seen_keys:
            continue
        seen_keys.add(fragment.semantic_key)
        program = semantics.get(fragment.semantic_key)
        if program is None or not host.semantic_program_is_current_trusted(program):
            continue
        if program.active_zone != "battlefield":
            continue
        for descriptor in program.handlers:
            if isinstance(descriptor, Mapping) and descriptor.get("handler_id") == handler_id:
                matched.append(descriptor)
    return matched


def _apnap_seats_from_active(state: Any, active_seats: tuple[str, ...] | set[str], subset: tuple[str, ...]) -> tuple[str, ...]:
    order = list(state.turn_order)
    active_player = state.active_player
    if active_player in order:
        idx = order.index(active_player)
        rotated = order[idx:] + order[:idx]
    else:
        rotated = order
    wanted = set(subset)
    live = set(active_seats)
    return tuple(s for s in rotated if s in wanted and s in live)


# ---------------------------------------------------------------------------
# 1. Wayta, Trainer Prodigy — cost calculation & static trigger multiplier
# ---------------------------------------------------------------------------

def wayta_fight_effective_mana_cost(
    host: Any,
    controller: str,
    target_refs: tuple[str, ...] | list[str],
) -> dict[str, int]:
    """Compute Wayta's activated ability mana cost after CR 601.2c -> 601.2f target selection.

    Base cost is ``{2}{G}``. If it targets two distinct creatures controlled by
    ``controller``, it costs ``{2}`` less to activate (``{G}``).
    """
    base = {"G": 1, "GENERIC": 2}
    if len(target_refs) != 2 or target_refs[0] == target_refs[1]:
        return base
    c0 = _card_by_ref(host, target_refs[0])
    c1 = _card_by_ref(host, target_refs[1])
    if (
        _is_creature_on_battlefield(host, c0)
        and _is_creature_on_battlefield(host, c1)
        and c0.controller == controller
        and c1.controller == controller
    ):
        return {"G": 1}
    return base


@dataclass(frozen=True, slots=True)
class WaytaDamageTriggerMultiplierStaticHandler:
    handler_id: str = WAYTA_MULTIPLIER_HANDLER_ID
    schema_version: int = 1
    family: str = "ability.static.controlled_creature_damaged_trigger_multiplier"
    event: str = "characteristics.evaluate"
    rule_references: tuple[str, ...] = ("603.2d",)
    capability_dependencies: tuple[str, ...] = ("trigger.participation.typed_source_event",)

    def validate(self, value: Any) -> bool:
        expected = {
            "handler_id": self.handler_id,
            "schema_version": 1,
            "event": "characteristics.evaluate",
        }
        if not isinstance(value, Mapping) or type(value.get("schema_version")) is not int or dict(value) != expected:
            raise SemanticNodeError("Wayta damage trigger multiplier requires its exact static descriptor")
        return True

    def lower(self, value: Any, context: Any) -> tuple[Any, ...]:
        del context
        self.validate(value)
        return ()


def wayta_damage_trigger_participations(
    host: Any,
    *,
    source: Any,
    controller: str,
    event: str,
    context: Mapping[str, Any] | None,
    candidates: Any,
    source_characteristics: Mapping[str, Any] | None,
    active_zone: str,
    prevention_only: bool,
) -> tuple[StaticTriggerParticipation, ...]:
    """Return one additional trigger participation per active Wayta controlled by ``controller``.

    Per Scryfall 2023-11-10 rulings (CR 603.2d):
    - Only applies when a creature ``controller`` controls being dealt damage causes a
      triggered ability of a permanent ``controller`` controls to trigger.
    - Non-damage events (e.g. lifelink life-gain triggers like Ajani's Pridemate) are excluded.
    - N copies of Wayta cause 1 + N total triggers (additive, never multiplicative).
    - Each additional instance is triggered independently (not copied).
    """
    if prevention_only or active_zone != "battlefield":
        return ()
    if event not in _WAYTA_DAMAGE_EVENTS:
        return ()
    if not isinstance(context, Mapping):
        return ()
    if context.get("target_kind") != "permanent":
        return ()
    amount = context.get("amount")
    if type(amount) is not int or amount <= 0:
        return ()
    target_controller = context.get("target_controller") or context.get("controller")
    if target_controller != controller:
        return ()
    target_types = {str(t).casefold() for t in (context.get("target_types") or context.get("types") or ())}
    if "creature" not in target_types:
        return ()
    if source.controller != controller:
        return ()
    active_seats = getattr(host, "active_seats", None)
    if active_seats is not None and controller not in active_seats:
        return ()
    semantics = getattr(host, "semantics", None)
    if semantics is None:
        return ()
    programs_for_handler = getattr(semantics, "programs_for_handler", None)
    if callable(programs_for_handler) and not programs_for_handler(WAYTA_MULTIPLIER_HANDLER_ID):
        return ()

    spec = TriggerMultiplierSpec(
        TriggerMultiplierPredicate.TYPED_SOURCE_EVENT,
        schema_version=2,
        rule="controlled_permanent_source",
    )
    result: list[StaticTriggerParticipation] = []
    for modifier in candidates:
        if modifier.zone != "battlefield" or modifier.phased_out or modifier.controller != controller:
            continue
        view = (source_characteristics or {}).get(modifier.object_id)
        entries = _source_static_handler_entries(
            host, modifier, view, WAYTA_MULTIPLIER_HANDLER_ID
        )
        for _ in entries:
            result.append(
                StaticTriggerParticipation(
                    modifier.object_id,
                    modifier.logical_object_id,
                    controller,
                    "battlefield",
                    spec,
                )
            )
    return tuple(result)


# ---------------------------------------------------------------------------
# Intents
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WaytaFightIntent:
    actor: str
    stack_ref: str
    first_ref: str
    first_logical_id: str
    second_ref: str
    second_logical_id: str
    reason: str = WAYTA_NAME


@dataclass(frozen=True, slots=True)
class SergeantJohnBentonDrawIntent:
    actor: str
    stack_ref: str
    damaged_player: str
    amount: int
    reason: str = BENTON_NAME


@dataclass(frozen=True, slots=True)
class SontaranGeneralBattalionIntent:
    actor: str
    stack_ref: str
    source_object_id: str
    source_logical_object_id: str
    targets: tuple[tuple[str, str, str], ...]
    reason: str = SONTARAN_NAME


P2_B2_25_INTENT_TYPES = (
    WaytaFightIntent,
    SergeantJohnBentonDrawIntent,
    SontaranGeneralBattalionIntent,
)


# ---------------------------------------------------------------------------
# Occurrence binders (invoked from stack_effect_binding.py)
# ---------------------------------------------------------------------------

def bind_p2_b2_25_effect(host: Any, item: Any, raw_effect: Mapping[str, Any]) -> dict[str, Any] | None:
    """Bind resolving ``p2-b2-25`` stack items to their exact committed facts."""
    op = raw_effect.get("op")
    if op not in P2_B2_25_OPS:
        return None
    if item.context.get("currently_resolving") is not True:
        raise ValueError(f"{op} requires a currently resolving stack item")

    if op == WAYTA_FIGHT_OP:
        if item.kind not in {"activated_ability", "activated_ability_copy"}:
            raise ValueError("Wayta fight requires a resolving activated ability")
        targets = tuple(item.targets or ())
        if len(targets) != 2:
            raise ValueError("Wayta fight requires exactly two targets")
        c0 = _card_by_ref(host, targets[0])
        c1 = _card_by_ref(host, targets[1])
        return {
            **dict(raw_effect),
            "_controller": item.controller,
            "_stack_ref": item.ref,
            "_first_ref": targets[0],
            "_first_logical_id": c0.logical_object_id if c0 is not None else "",
            "_second_ref": targets[1],
            "_second_logical_id": c1.logical_object_id if c1 is not None else "",
        }

    if op == BENTON_DRAW_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("Sergeant John Benton requires a resolving triggered ability")
        if item.context.get("target_kind") != "player" or not item.context.get("combat"):
            return {**dict(raw_effect), "_noop": True}
        damaged_player = item.context.get("target")
        amount = item.context.get("amount")
        if type(damaged_player) is not str or not damaged_player:
            raise ValueError("Sergeant John Benton requires the damaged player")
        if type(amount) is not int:
            raise ValueError("Sergeant John Benton requires an integer combat damage amount")
        if amount <= 0:
            return {**dict(raw_effect), "_noop": True}
        return {
            **dict(raw_effect),
            "_controller": item.controller,
            "_stack_ref": item.ref,
            "_damaged_player": damaged_player,
            "_amount": amount,
        }

    if op == SONTARAN_BATTALION_OP:
        if item.kind not in {"triggered_ability", "triggered_ability_copy"}:
            raise ValueError("Sontaran General battalion requires a resolving triggered ability")
        src_obj_id = str(item.source_object_id or "")
        src_logical_id = str(item.context.get("source_logical_object_id") or "")
        if not src_logical_id and src_obj_id:
            src_card = host.state.cards.get(src_obj_id)
            if src_card is not None:
                src_logical_id = str(src_card.logical_object_id or "")
        bound: dict[str, Any] = {
            **dict(raw_effect),
            "controller": item.controller,
            "stack_ref": item.ref,
            "source_object_id": src_obj_id,
            "source_logical_object_id": src_logical_id,
        }
        prebound = tuple(item.targets or ())
        if prebound:
            bound["prebound_targets"] = prebound
        return bound

    return None


# ---------------------------------------------------------------------------
# Semantic node handlers (registered in default_semantic_handler_registry)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WaytaFightHandler:
    operation: str = WAYTA_FIGHT_OP
    handler_id: str = WAYTA_FIGHT_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.tap_untap_cost.fight"
    rule_references: tuple[str, ...] = ("601.2c", "601.2f", "602.2b", "608.2b", "701.14a", "701.14b", "120.8")
    capability_dependencies: tuple[str, ...] = WAYTA_FIGHT_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        if effect.get("_noop") is True:
            return IntentPlan(self.operation, self.handler_id, ())
        stack_ref = effect.get("_stack_ref") or (context.source.stack_ref if context.source is not None else None)
        if not stack_ref:
            raise SemanticNodeError("Wayta fight requires a resolving stack item")
        controller = str(effect.get("_controller") or context.actor)
        first_ref = effect.get("_first_ref")
        second_ref = effect.get("_second_ref")
        if type(first_ref) is not str or not first_ref or type(second_ref) is not str or not second_ref:
            raise SemanticNodeError("Wayta fight requires two bound creature target refs")
        intent = WaytaFightIntent(
            actor=controller,
            stack_ref=str(stack_ref),
            first_ref=first_ref,
            first_logical_id=str(effect.get("_first_logical_id") or ""),
            second_ref=second_ref,
            second_logical_id=str(effect.get("_second_logical_id") or ""),
            reason=context.default_reason or WAYTA_NAME,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


@dataclass(frozen=True, slots=True)
class SergeantJohnBentonDrawHandler:
    operation: str = BENTON_DRAW_OP
    handler_id: str = BENTON_DRAW_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.combat_damage.shared_draw"
    rule_references: tuple[str, ...] = ("101.4", "603.2", "608.2c")
    capability_dependencies: tuple[str, ...] = BENTON_DRAW_DEPS

    def lower(self, effect: Mapping[str, Any], context: ReadOnlyHandlerContext) -> IntentPlan:
        stack_ref = effect.get("_stack_ref") or (context.source.stack_ref if context.source is not None else None)
        controller = str(effect.get("_controller") or context.actor)
        if effect.get("_noop") is True:
            noop_intent = SergeantJohnBentonDrawIntent(
                actor=controller,
                stack_ref=str(stack_ref or ""),
                damaged_player="",
                amount=0,
                reason=context.default_reason or BENTON_NAME,
            )
            return IntentPlan(self.operation, self.handler_id, (noop_intent,))
        if not stack_ref:
            raise SemanticNodeError("Sergeant John Benton requires a resolving stack item")
        damaged_player = effect.get("_damaged_player")
        amount = effect.get("_amount")
        if type(damaged_player) is not str or not damaged_player:
            raise SemanticNodeError("Sergeant John Benton requires a bound damaged player")
        if type(amount) is not int or amount <= 0:
            raise SemanticNodeError("Sergeant John Benton requires a positive combat damage amount")
        intent = SergeantJohnBentonDrawIntent(
            actor=controller,
            stack_ref=str(stack_ref),
            damaged_player=damaged_player,
            amount=amount,
            reason=context.default_reason or BENTON_NAME,
        )
        return IntentPlan(self.operation, self.handler_id, (intent,))


P2_B2_25_HANDLERS = (
    WaytaFightHandler(),
    SergeantJohnBentonDrawHandler(),
)


# ---------------------------------------------------------------------------
# Intent executors (invoked from creation_execution.py)
# ---------------------------------------------------------------------------

def execute_p2_b2_25_intent(sink: Any, intent: Any) -> tuple[str, Any]:
    if isinstance(intent, WaytaFightIntent):
        return intent.actor, _execute_wayta_fight(sink, intent)
    if isinstance(intent, SergeantJohnBentonDrawIntent):
        return intent.actor, _execute_sergeant_john_benton_draw(sink, intent)
    if isinstance(intent, SontaranGeneralBattalionIntent):
        return intent.actor, _execute_sontaran_general_battalion(sink, intent)
    raise SemanticNodeError(f"Unsupported p2-b2-25 intent: {type(intent).__name__}")


def _execute_wayta_fight(sink: Any, intent: WaytaFightIntent) -> dict[str, Any]:
    """Resolve Wayta's fight ability (CR 701.14a, 701.14b, 608.2b, 120.8)."""
    from ..creature_power_damage import resolve_simultaneous_fights

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"activated_ability", "activated_ability_copy"}),
    )

    if intent.first_ref == intent.second_ref:
        return {"fought": False, "fizzled": True, "reason": "targets_must_be_distinct", "dealt": ()}

    c0 = _card_by_ref(sink, intent.first_ref)
    c1 = _card_by_ref(sink, intent.second_ref)

    first_legal = (
        c0 is not None
        and _is_creature_on_battlefield(sink, c0)
        and (not intent.first_logical_id or c0.logical_object_id == intent.first_logical_id)
        and c0.controller == intent.actor
    )
    second_legal = (
        c1 is not None
        and _is_creature_on_battlefield(sink, c1)
        and (not intent.second_logical_id or c1.logical_object_id == intent.second_logical_id)
    )

    if not first_legal or not second_legal:
        return {
            "fought": False,
            "fizzled": (not first_legal and not second_legal),
            "first_legal": first_legal,
            "second_legal": second_legal,
            "dealt": (),
        }

    amounts = resolve_simultaneous_fights(
        sink,
        ((c0.ref, c1.ref),),
        actor=intent.actor,
        reason=intent.reason,
        batch_ref=intent.stack_ref,
        effect={},
    )
    sink._log(
        intent.actor,
        "wayta.fight",
        f"{c0.ref} fights {c1.ref}.",
        {
            "first": c0.ref,
            "second": c1.ref,
            "amounts": list(amounts),
            "cost_reduced": (c0.controller == intent.actor and c1.controller == intent.actor),
        },
        importance=1,
        changed_objects=[c0.ref, c1.ref],
    )
    return {
        "fought": True,
        "fizzled": False,
        "first": c0.ref,
        "second": c1.ref,
        "dealt": amounts,
    }


def _execute_sergeant_john_benton_draw(sink: Any, intent: SergeantJohnBentonDrawIntent) -> dict[str, Any]:
    """Resolve Share Intelligence (CR 101.4 APNAP draw order)."""
    if intent.amount <= 0 or not intent.damaged_player:
        return {"amount": 0, "draw_order": (), "drawn_by_player": {}}
    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )

    seats_raw = (intent.actor,) if intent.actor == intent.damaged_player else (intent.actor, intent.damaged_player)
    draw_order = _apnap_seats_from_active(sink.state, sink.active_seats, seats_raw)
    drawn_by_player: dict[str, int] = {}
    for seat in draw_order:
        drawn_refs = sink.draw(seat, intent.amount, reason=intent.reason)
        drawn_by_player[seat] = len(drawn_refs) if drawn_refs is not None else 0
    sink._log(
        intent.actor,
        "sergeant_john_benton.share_intelligence",
        f"Share Intelligence: each drawn {intent.amount} card(s).",
        {
            "amount": intent.amount,
            "damaged_player": intent.damaged_player,
            "draw_order": list(draw_order),
            "drawn_by_player": drawn_by_player,
        },
        importance=1,
        changed_players=list(draw_order),
    )
    return {
        "amount": intent.amount,
        "draw_order": draw_order,
        "drawn_by_player": drawn_by_player,
    }


def _execute_sontaran_general_battalion(sink: Any, intent: SontaranGeneralBattalionIntent) -> dict[str, Any]:
    """Resolve Sontaran General's battalion trigger (CR 701.15a, 701.15b, 608.2b).

    Each still-legal targeted creature is:
    - Goaded until ``intent.actor``'s next turn (``_apply_goad``).
    - Prohibited from blocking until end of turn (``cant_block``).
    """
    from ..continuous_effect_model import ContinuousEffectDuration, ContinuousObjectIdentity
    from ..continuous_effect_state import ResolutionEffectSource, create_resolution_declaration_rule_effect
    from ..effect_runtime.state_and_permissions import _apply_goad
    from ..rules.temporary_declaration_restrictions import temporary_declaration_restriction

    _current_resolving_item(
        sink,
        intent.stack_ref,
        intent.actor,
        frozenset({"triggered_ability", "triggered_ability_copy"}),
    )

    source = ResolutionEffectSource(
        object_id=intent.source_object_id or None,
        logical_object_id=intent.source_logical_object_id or None,
        stack_ref=intent.stack_ref,
    )
    affected_refs: list[str] = []
    skipped_refs: list[str] = []
    seen_opponents: set[str] = set()

    for target_ref, expected_logical_id, expected_opponent in intent.targets:
        card = _card_by_ref(sink, target_ref)
        if (
            card is None
            or (expected_logical_id and card.logical_object_id != expected_logical_id)
            or not is_legal_goad_target_p2_b2_25(sink, card, intent.actor)
            or (expected_opponent and card.controller != expected_opponent)
            or card.controller in seen_opponents
        ):
            skipped_refs.append(target_ref)
            continue
        seen_opponents.add(card.controller)
        _apply_goad(
            sink,
            {"op": "goad", "card": card.ref},
            actor=intent.actor,
            operation="goad",
            reason=intent.reason,
        )
        create_resolution_declaration_rule_effect(
            sink,
            source=source,
            targets=(ContinuousObjectIdentity(card.object_id, card.logical_object_id),),
            restriction=temporary_declaration_restriction("cant_block"),
            live_query=None,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        affected_refs.append(card.ref)

    sink._log(
        intent.actor,
        "sontaran_general.battalion",
        f"Sontaran General goaded and prevented blocking for {len(affected_refs)} creature(s).",
        {
            "goaded_and_cant_block": affected_refs,
            "skipped": skipped_refs,
        },
        importance=1,
        changed_objects=affected_refs,
    )
    return {
        "goaded_and_cant_block": tuple(affected_refs),
        "skipped": tuple(skipped_refs),
    }


__all__ = [
    "BENTON_DRAW_CAPABILITY",
    "BENTON_DRAW_DEPS",
    "BENTON_DRAW_HANDLER_ID",
    "BENTON_DRAW_OP",
    "BENTON_DRAW_TEMPLATE_ID",
    "BENTON_NAME",
    "BENTON_ORACLE_ID",
    "P2_B2_25_CAPABILITIES",
    "P2_B2_25_HANDLERS",
    "P2_B2_25_INTENT_TYPES",
    "P2_B2_25_OPS",
    "P2_B2_25_ORACLE_IDS",
    "SONTARAN_BATTALION_CAPABILITY",
    "SONTARAN_BATTALION_DEPS",
    "SONTARAN_BATTALION_HANDLER_ID",
    "SONTARAN_BATTALION_OP",
    "SONTARAN_BATTALION_TEMPLATE_ID",
    "SONTARAN_NAME",
    "SONTARAN_ORACLE_ID",
    "SergeantJohnBentonDrawHandler",
    "SergeantJohnBentonDrawIntent",
    "SontaranGeneralBattalionIntent",
    "WAYTA_FIGHT_CAPABILITY",
    "WAYTA_FIGHT_DEPS",
    "WAYTA_FIGHT_HANDLER_ID",
    "WAYTA_FIGHT_OP",
    "WAYTA_FIGHT_TEMPLATE_ID",
    "WAYTA_MULTIPLIER_CAPABILITY",
    "WAYTA_MULTIPLIER_DEPS",
    "WAYTA_MULTIPLIER_HANDLER_ID",
    "WAYTA_MULTIPLIER_TEMPLATE_ID",
    "WAYTA_NAME",
    "WAYTA_ORACLE_ID",
    "WaytaDamageTriggerMultiplierStaticHandler",
    "WaytaFightHandler",
    "WaytaFightIntent",
    "bind_p2_b2_25_effect",
    "execute_p2_b2_25_intent",
    "is_legal_goad_target_p2_b2_25",
    "wayta_damage_trigger_participations",
    "wayta_fight_effective_mana_cost",
]
