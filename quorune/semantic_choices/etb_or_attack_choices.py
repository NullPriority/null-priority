"""Interactive resolution choices for ETB-or-attack triggers (CR 603.2 / 608.2h / 702.4 / 702.143d)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..replacement.immutable import FrozenMap
from ..rules.etb_or_attack_triggers import (
    DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES,
    DISTINCT_POWERS_DOUBLE_STRIKE_FIELD,
    DISTINCT_POWERS_DOUBLE_STRIKE_MECHANIC,
    DISTINCT_POWERS_DOUBLE_STRIKE_OP,
    DRAW_EXILE_FORETELL_DEPENDENCIES,
    DRAW_EXILE_FORETELL_FIELD,
    DRAW_EXILE_FORETELL_MECHANIC,
    DRAW_EXILE_FORETELL_OP,
    live_battlefield_creatures_with_powers,
    validate_distinct_power_creature_choices,
)
from ..semantic_runtime.domain_intent import DomainEffectIntent
from .model import (
    ObjectChoice,
    SemanticChoiceError,
    SemanticChoicePreparation,
    automatic_preparation,
    intent_completion,
    requested_preparation,
)


def _live_host(context: Any) -> Any:
    from .extended_resolution_choices import shared_host_from_context_29cd3880

    host = shared_host_from_context_29cd3880(context)
    if host is None:
        raise SemanticChoiceError("ETB-or-attack trigger choice requires a live host context")
    return host


@dataclass(frozen=True, slots=True)
class EtbOrAttackDistinctPowersDoubleStrikeChoiceHandler:
    """Interactive choice for any number of creatures with different powers (CR 608.2h / 702.4)."""

    operation: str = DISTINCT_POWERS_DOUBLE_STRIKE_OP
    handler_id: str = "choice.etb_or_attack.distinct_powers_double_strike.v1"
    schema_version: int = 1
    family: str = "trigger.etb_or_attack.distinct_powers_double_strike"
    rule_references: tuple[str, ...] = ("CR 510.1", "CR 510.4", "CR 603.2", "CR 608.2h", "CR 611.2c", "CR 613.1f", "CR 702.4")
    capability_dependencies: tuple[str, ...] = DISTINCT_POWERS_DOUBLE_STRIKE_DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op", DISTINCT_POWERS_DOUBLE_STRIKE_FIELD, "controller", "eligible_refs", "eligible_powers",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", DISTINCT_POWERS_DOUBLE_STRIKE_OP)
    replay_fixture: str = DISTINCT_POWERS_DOUBLE_STRIKE_MECHANIC
    test_modules: tuple[str, ...] = ("tests.test_etb_or_attack_triggers_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(context.actor or effect.get("controller") or context.stack_controller)
        if controller != context.stack_controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller may choose creatures for double strike")
        creatures = live_battlefield_creatures_with_powers(host)
        eligible_refs = tuple(row["ref"] for row in creatures)
        eligible_powers = tuple(int(row["power"]) for row in creatures)
        cont = FrozenMap({
            "op": DISTINCT_POWERS_DOUBLE_STRIKE_OP,
            DISTINCT_POWERS_DOUBLE_STRIKE_FIELD: effect[DISTINCT_POWERS_DOUBLE_STRIKE_FIELD],
            "controller": controller,
            "eligible_refs": eligible_refs,
            "eligible_powers": eligible_powers,
        })
        if not eligible_refs:
            return automatic_preparation(
                continuation_effect=cont,
                reason="No creatures on the battlefield for double strike.",
            )
        return requested_preparation(
            prompt="Choose any number of creatures with different powers to gain double strike until end of turn.",
            choice=ObjectChoice(
                field_name="chosen_refs",
                legal_refs=eligible_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=len(set(eligible_powers)),
                optional=True,
                distinct=True,
                visibility="public",
            ),
            public_context=FrozenMap({
                "operation": DISTINCT_POWERS_DOUBLE_STRIKE_OP,
                "powers": dict(zip(eligible_refs, eligible_powers)),
            }),
            continuation_effect=cont,
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return self.prepare_with_host(_live_host(context), effect, context)

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        del host
        return self.complete(continuation, response, query)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        eff = continuation.effect
        controller = str(eff["controller"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and controller not in active_seats:
            raise SemanticChoiceError("Trigger controller is no longer active")
        raw_choice = response.get("chosen_refs")
        if raw_choice is None:
            chosen_refs: tuple[str, ...] = ()
        elif isinstance(raw_choice, (list, tuple)):
            chosen_refs = tuple(str(r) for r in raw_choice)
        elif isinstance(raw_choice, str) and raw_choice:
            chosen_refs = (raw_choice,)
        else:
            raise SemanticChoiceError(f"Invalid chosen_refs response: {raw_choice!r}")
        power_by_ref = dict(zip(eff["eligible_refs"], eff["eligible_powers"]))
        try:
            validated = validate_distinct_power_creature_choices(power_by_ref, chosen_refs)
        except Exception as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return intent_completion(
            intent=DomainEffectIntent(
                operation=DISTINCT_POWERS_DOUBLE_STRIKE_OP,
                actor=controller,
                effect=FrozenMap({
                    "op": DISTINCT_POWERS_DOUBLE_STRIKE_OP,
                    DISTINCT_POWERS_DOUBLE_STRIKE_FIELD: eff[DISTINCT_POWERS_DOUBLE_STRIKE_FIELD],
                    "controller": controller,
                    "chosen_refs": list(validated),
                }),
                reason=DISTINCT_POWERS_DOUBLE_STRIKE_OP,
            )
        )


@dataclass(frozen=True, slots=True)
class EtbOrAttackDrawExileForetellChoiceHandler:
    """2-stage choice: draw first, then privately exile one card from hand face down as foretold (CR 702.143d)."""

    operation: str = DRAW_EXILE_FORETELL_OP
    handler_id: str = "choice.etb_or_attack.draw_exile_foretell.v1"
    schema_version: int = 1
    family: str = "trigger.etb_or_attack.draw_exile_foretell"
    rule_references: tuple[str, ...] = ("CR 118.6", "CR 121.1", "CR 400.7", "CR 406.3a", "CR 603.2", "CR 702.143a", "CR 702.143d")
    capability_dependencies: tuple[str, ...] = DRAW_EXILE_FORETELL_DEPENDENCIES
    continuation_fields: tuple[str, ...] = (
        "op", DRAW_EXILE_FORETELL_FIELD, "controller", "_stage", "legal_hand_refs",
    )
    private_data: tuple[str, ...] = ("legal_hand_refs",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_refs")
    mutation_path: tuple[str, ...] = ("DomainEffectIntent", DRAW_EXILE_FORETELL_OP)
    replay_fixture: str = DRAW_EXILE_FORETELL_MECHANIC
    test_modules: tuple[str, ...] = ("tests.test_etb_or_attack_triggers_e2e",)

    def prepare_with_host(self, host: Any, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = str(context.actor or effect.get("controller") or context.stack_controller)
        if controller != context.stack_controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Only the trigger controller may choose a card from their hand to foretell")
        stage = effect.get("_stage")
        base = {
            "op": DRAW_EXILE_FORETELL_OP,
            DRAW_EXILE_FORETELL_FIELD: effect[DRAW_EXILE_FORETELL_FIELD],
            "controller": controller,
        }
        if stage in (None, "draw"):
            return automatic_preparation(
                reason="Draw a card before choosing a card from hand to exile face down as foretold.",
                continuation_effect=FrozenMap({**base, "_stage": "choose"}),
                prepend_effects=(
                    FrozenMap({"op": "draw", "player": controller, "count": 1}),
                    FrozenMap({**base, "_stage": "choose"}),
                ),
            )
        hand_ids = tuple(host.state.players[controller].zones.get("hand", ()))
        legal_hand_refs = tuple(
            host.state.cards[oid].ref for oid in hand_ids if oid in host.state.cards
        )
        cont = FrozenMap({**base, "_stage": "choose", "legal_hand_refs": legal_hand_refs})
        if not legal_hand_refs:
            return automatic_preparation(
                continuation_effect=cont,
                reason="Controller's hand is empty; nothing to exile face down.",
            )
        return requested_preparation(
            prompt="Choose a card from your hand to exile face down as foretold.",
            choice=ObjectChoice(
                field_name="exile_ref",
                legal_refs=legal_hand_refs,
                zones=("hand",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap({"operation": DRAW_EXILE_FORETELL_OP}),
            continuation_effect=cont,
        )

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        return self.prepare_with_host(_live_host(context), effect, context)

    def complete_with_host(self, host: Any, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        del host
        return self.complete(continuation, response, query)

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        eff = continuation.effect
        controller = str(eff["controller"])
        active_seats = getattr(query, "active_seats", None)
        if active_seats is not None and controller not in active_seats:
            raise SemanticChoiceError("Trigger controller is no longer active")
        raw = response.get("exile_ref")
        if isinstance(raw, (list, tuple)) and len(raw) == 1:
            raw = raw[0]
        if not isinstance(raw, str) or not raw or raw not in eff["legal_hand_refs"]:
            raise SemanticChoiceError(f"Invalid exile_ref choice from hand: {raw!r}")
        return intent_completion(
            intent=DomainEffectIntent(
                operation=DRAW_EXILE_FORETELL_OP,
                actor=controller,
                effect=FrozenMap({
                    "op": DRAW_EXILE_FORETELL_OP,
                    DRAW_EXILE_FORETELL_FIELD: eff[DRAW_EXILE_FORETELL_FIELD],
                    "controller": controller,
                    "exile_ref": raw,
                    "skip_draw": True,
                }),
                reason=DRAW_EXILE_FORETELL_OP,
            )
        )
