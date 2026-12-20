"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-129`` (``p2-b4-09``).

1. ``GhoulsNightOutChoiceHandler`` — For each active player in APNAP order,
   if that player has any creature cards in their graveyard, prompts the
   caster via ``ObjectChoice`` to choose one creature card from that player's
   graveyard (skipping players with no creature cards). On the final player's
   selection, emits ``GhoulsNightOutIntent`` to put all chosen cards onto the
   battlefield simultaneously under the caster's control as black Zombies with
   decayed.

2. ``HourOfEternityChoiceHandler`` — If targets were not pre-bound from the
   stack item, prompts the caster via ``ObjectChoice`` to choose X distinct
   creature cards from their graveyard (or auto-continues if X == 0 or the
   graveyard has no creature cards). If targets were pre-bound from the stack
   item, presents a single-option confirmation choice whose completion emits
   ``HourOfEternityIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_09_runtime import (
    GHOULS_NIGHT_OUT_HANDLER_ID,
    GHOULS_NIGHT_OUT_NAME,
    GHOULS_NIGHT_OUT_OP,
    GhoulsNightOutIntent,
    HOUR_OF_ETERNITY_HANDLER_ID,
    HOUR_OF_ETERNITY_NAME,
    HOUR_OF_ETERNITY_OP,
    HourOfEternityIntent,
    active_players_apnap,
    graveyard_creature_refs,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# ---------------------------------------------------------------------------
# 1. Ghouls' Night Out
# ---------------------------------------------------------------------------

def _ghouls_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], tuple[str, ...], tuple[str, ...]]:
    actor = effect.get("_actor") or effect.get("player")
    if type(actor) is not str or not actor:
        raise SemanticChoiceError("Ghouls' Night Out requires a valid controller")
    source_ref = effect.get("_source_ref") or effect.get("_stack_ref") or "ghouls-night-out"
    raw_order = effect.get("_order")
    if raw_order is None:
        order = active_players_apnap(query, actor)
    else:
        if not isinstance(raw_order, (list, tuple)) or any(
            type(seat) is not str or not seat for seat in raw_order
        ):
            raise SemanticChoiceError("Ghouls' Night Out player order is malformed")
        order = tuple(raw_order)
    raw_processed = effect.get("_processed", ())
    raw_chosen = effect.get("_chosen_refs", ())
    if not isinstance(raw_processed, (list, tuple)) or not isinstance(raw_chosen, (list, tuple)):
        raise SemanticChoiceError("Ghouls' Night Out continuation state is malformed")
    return (
        actor,
        str(source_ref),
        order,
        tuple(str(s) for s in raw_processed),
        tuple(str(r) for r in raw_chosen),
    )


def _has_future_candidates(query: Any, order: tuple[str, ...], processed: set[str]) -> bool:
    for seat in order:
        if seat in processed:
            continue
        if graveyard_creature_refs(query, seat):
            return True
    return False


@dataclass(frozen=True, slots=True)
class GhoulsNightOutChoiceHandler:
    operation: str = GHOULS_NIGHT_OUT_OP
    handler_id: str = GHOULS_NIGHT_OUT_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("101.4", "608.2c", "613.1d", "613.1e", "613.1f", "702.147")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_09_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_order",
        "_processed",
        "_chosen_refs",
        "_current_seat",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "current_player",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("GhoulsNightOutIntent",)
    replay_fixture: str = "ghouls-night-out"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_09_version") != 1:
            raise SemanticChoiceError("Ghouls' Night Out requires p2_b4_09_version == 1")
        actor, source_ref, order, processed, chosen = _ghouls_state(effect, context.query)
        processed_set = set(processed)
        new_processed = list(processed)

        for seat in order:
            if seat in processed_set:
                continue
            candidates = graveyard_creature_refs(context.query, seat)
            if not candidates:
                new_processed.append(seat)
                processed_set.add(seat)
                continue
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_order"] = order
            cont["_processed"] = tuple(new_processed)
            cont["_chosen_refs"] = chosen
            cont["_current_seat"] = seat
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{GHOULS_NIGHT_OUT_NAME}: Choose a creature card in "
                        f"{seat}'s graveyard to put onto the battlefield under your control."
                    ),
                    choice=ObjectChoice(
                        field_name="card_ref",
                        legal_refs=candidates,
                        zones=("graveyard",),
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GHOULS_NIGHT_OUT_NAME,
                            "current_player": seat,
                            "source_ref": source_ref,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                reason=f"{GHOULS_NIGHT_OUT_NAME}: no creature cards in any player's graveyard.",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor, source_ref, order, processed, chosen = _ghouls_state(effect, query)
        current_seat = effect.get("_current_seat")
        if type(current_seat) is not str or not current_seat:
            raise SemanticChoiceError("Ghouls' Night Out continuation missing _current_seat")

        raw_sel = response.get("card_ref")
        if isinstance(raw_sel, (list, tuple)):
            if len(raw_sel) != 1 or type(raw_sel[0]) is not str:
                raise SemanticChoiceError("Ghouls' Night Out expects exactly one card_ref")
            selected = raw_sel[0]
        elif type(raw_sel) is str:
            selected = raw_sel
        else:
            raise SemanticChoiceError("Ghouls' Night Out response missing card_ref")

        legal = set(graveyard_creature_refs(query, current_seat))
        if selected not in legal:
            raise SemanticChoiceError(
                f"Selected card {selected!r} is not a creature card in {current_seat}'s graveyard"
            )

        next_processed = (*processed, current_seat)
        next_chosen = (*chosen, selected)
        if not _has_future_candidates(query, order, set(next_processed)):
            intent = GhoulsNightOutIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_refs=next_chosen,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        next_effect = {
            "op": GHOULS_NIGHT_OUT_OP,
            "p2_b4_09_version": 1,
            "player": actor,
            "_actor": actor,
            "_source_ref": source_ref,
            "_order": order,
            "_processed": next_processed,
            "_chosen_refs": next_chosen,
        }
        return SemanticChoiceCompletion(prepend_effects=(FrozenMap(next_effect),))


# ---------------------------------------------------------------------------
# 2. Hour of Eternity
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HourOfEternityChoiceHandler:
    operation: str = HOUR_OF_ETERNITY_OP
    handler_id: str = HOUR_OF_ETERNITY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("107.3a", "111.1", "608.2c", "707.2", "707.9b")
    capability_dependencies: tuple[str, ...] = ()
    continuation_fields: tuple[str, ...] = (
        "p2_b4_09_version",
        "player",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x_value",
        "_target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "x_value",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("HourOfEternityIntent",)
    replay_fixture: str = "hour-of-eternity"
    test_modules: tuple[str, ...] = ()

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_09_version") != 1:
            raise SemanticChoiceError("Hour of Eternity requires p2_b4_09_version == 1")
        actor = effect.get("_actor") or effect.get("player")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hour of Eternity requires a valid controller")
        source_ref = str(effect.get("_source_ref") or effect.get("_stack_ref") or "hour-of-eternity")
        x_val = effect.get("_x_value")
        pre_targets = effect.get("_target_refs")

        if isinstance(pre_targets, (list, tuple)) and len(pre_targets) > 0:
            refs = tuple(str(r) for r in pre_targets if type(r) is str and r)
            eff_x = x_val if (type(x_val) is int and x_val >= 0) else len(refs)
            cont = dict(effect)
            cont["_actor"] = actor
            cont["_source_ref"] = source_ref
            cont["_x_value"] = eff_x
            cont["_target_refs"] = refs
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{HOUR_OF_ETERNITY_NAME}: Confirm resolving with {len(refs)} "
                        "targeted creature card(s) in your graveyard."
                    ),
                    choice=ScalarChoice(
                        field_name="confirm",
                        legal_values=("resolve",),
                        value_type="string",
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": HOUR_OF_ETERNITY_NAME,
                            "x_value": eff_x,
                            "target_refs": refs,
                            "source_ref": source_ref,
                        }
                    ),
                ),
                continuation_effect=FrozenMap(cont),
            )

        candidates = graveyard_creature_refs(context.query, actor)
        if x_val == 0 or not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason=f"{HOUR_OF_ETERNITY_NAME}: no creature cards chosen to exile.",
                    prepend_effects=(),
                ),
            )

        if type(x_val) is int and x_val > 0:
            req_count = min(x_val, len(candidates))
            min_count = req_count
            max_count = req_count
        else:
            min_count = 0
            max_count = len(candidates)

        cont = dict(effect)
        cont["_actor"] = actor
        cont["_source_ref"] = source_ref
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{HOUR_OF_ETERNITY_NAME}: Choose "
                    f"{max_count if min_count == max_count else f'up to {max_count}'} "
                    "target creature card(s) in your graveyard to exile."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=candidates,
                    zones=("graveyard",),
                    minimum=min_count,
                    maximum=max_count,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": HOUR_OF_ETERNITY_NAME,
                        "x_value": x_val if type(x_val) is int else max_count,
                        "source_ref": source_ref,
                    }
                ),
            ),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect if hasattr(continuation, "effect") else continuation
        actor = effect.get("_actor") or effect.get("player")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hour of Eternity requires a valid controller")
        source_ref = str(effect.get("_source_ref") or effect.get("_stack_ref") or "hour-of-eternity")
        x_val = effect.get("_x_value")

        pre_targets = effect.get("_target_refs")
        if isinstance(pre_targets, (list, tuple)) and len(pre_targets) > 0 and "confirm" in response:
            if response.get("confirm") != "resolve":
                raise SemanticChoiceError("Hour of Eternity confirmation must be 'resolve'")
            refs = tuple(str(r) for r in pre_targets if type(r) is str and r)
            eff_x = x_val if (type(x_val) is int and x_val >= 0) else len(refs)
            return SemanticChoiceCompletion(
                intents=(
                    HourOfEternityIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=refs,
                        x_value=eff_x,
                    ),
                )
            )

        raw_refs = response.get("target_refs", ())
        if isinstance(raw_refs, str):
            refs = (raw_refs,) if raw_refs else ()
        elif isinstance(raw_refs, (list, tuple)):
            if any(type(r) is not str or not r for r in raw_refs):
                raise SemanticChoiceError("Hour of Eternity target_refs must contain valid strings")
            refs = tuple(raw_refs)
        else:
            raise SemanticChoiceError("Hour of Eternity target_refs is malformed")

        if len(set(refs)) != len(refs):
            raise SemanticChoiceError("Hour of Eternity target_refs must be distinct")

        legal = set(graveyard_creature_refs(query, actor))
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Selected card {ref!r} is not a creature card in {actor}'s graveyard"
                )

        if type(x_val) is int and x_val >= 0:
            expected = min(x_val, len(legal))
            if len(refs) != expected:
                raise SemanticChoiceError(
                    f"Hour of Eternity requires {expected} target(s), got {len(refs)}"
                )
            eff_x = x_val
        else:
            eff_x = len(refs)

        intent = HourOfEternityIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=refs,
            x_value=eff_x,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_09_CHOICE_HANDLERS = (
    GhoulsNightOutChoiceHandler(),
    HourOfEternityChoiceHandler(),
)
