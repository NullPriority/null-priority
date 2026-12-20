"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-87``
(``p2-b3-27``).

1. ``EnterTheGodEternalsChoiceHandler`` — Resolves Enter the God-Eternals:
   deals 4 damage to target creature, controller gains life equal to damage
   dealt, target player mills four cards, and controller amasses Zombies 4.
   If controller controls 2 or more Army permanents, prompts controller via
   ``ObjectChoice`` to choose which Army receives the counters.
2. ``ExplosionOfRichesChoiceHandler`` — Controller draws a card, then each
   other active player in APNAP order may draw a card (``"draw"`` or
   ``"decline"``). After all opponents decide, prepends their chosen draws
   and one ``ExplosionOfRichesTriggerChoiceHandler`` per card drawn this way.
3. ``ExplosionOfRichesTriggerChoiceHandler`` — Auto-continues each reflexive
   trigger by recording the deterministically chosen random active opponent
   via ``RecordChoiceIntent`` and prepending ``damage_fixed_set`` dealing 5
   damage to that opponent.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import TargetPlayerDamageGroup
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.p2_b3_27_runtime import (
    ENTER_THE_GOD_ETERNALS_AMASS_COUNT,
    ENTER_THE_GOD_ETERNALS_CAPABILITY,
    ENTER_THE_GOD_ETERNALS_DAMAGE_AMOUNT,
    ENTER_THE_GOD_ETERNALS_HANDLER_ID,
    ENTER_THE_GOD_ETERNALS_MILL_COUNT,
    ENTER_THE_GOD_ETERNALS_NAME,
    ENTER_THE_GOD_ETERNALS_OP,
    EXPLOSION_OF_RICHES_CAPABILITY,
    EXPLOSION_OF_RICHES_CHOICES,
    EXPLOSION_OF_RICHES_DAMAGE_AMOUNT,
    EXPLOSION_OF_RICHES_DRAWS_EVENT,
    EXPLOSION_OF_RICHES_HANDLER_ID,
    EXPLOSION_OF_RICHES_NAME,
    EXPLOSION_OF_RICHES_OP,
    EXPLOSION_OF_RICHES_OPPONENT_CHOSEN_EVENT,
    EXPLOSION_OF_RICHES_TRIGGER_HANDLER_ID,
    EXPLOSION_OF_RICHES_TRIGGER_OP,
    EnterTheGodEternalsIntent,
    is_army_row,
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


def _army_candidates(query: Any, actor: str) -> tuple[str, ...]:
    rows = query.objects(zones=("battlefield",), controller=actor)
    refs = [
        str(row.ref)
        for row in rows
        if getattr(row, "controller", None) == actor and is_army_row(row)
    ]
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# 1. Enter the God-Eternals
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EnterTheGodEternalsChoiceHandler:
    operation: str = ENTER_THE_GOD_ETERNALS_OP
    handler_id: str = ENTER_THE_GOD_ETERNALS_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.damage_gain_mill_amass"
    rule_references: tuple[str, ...] = ("120.3", "608.2b", "701.13", "701.44")
    capability_dependencies: tuple[str, ...] = (ENTER_THE_GOD_ETERNALS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_27_version",
        "_actor",
        "_target_creature_ref",
        "_target_creature_logical_id",
        "_target_player",
        "_source_object_id",
        "_source_logical_object_id",
        "_army_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_creature_ref", "target_player")
    mutation_path: tuple[str, ...] = ("marked_damage", "life_gain", "move_card", "create_tokens")
    replay_fixture: str = "enter-the-god-eternals"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_87",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_27_version") != 1:
            raise SemanticChoiceError("Enter the God-Eternals effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Enter the God-Eternals requires a valid actor")

        target_creature_ref = effect.get("_target_creature_ref")
        target_creature_logical_id = effect.get("_target_creature_logical_id")
        target_player = effect.get("_target_player")
        army_candidates = _army_candidates(context.query, actor)

        if len(army_candidates) >= 2:
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_army_candidates": army_candidates,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{ENTER_THE_GOD_ETERNALS_NAME}: Choose an Army you control "
                        f"to put {ENTER_THE_GOD_ETERNALS_AMASS_COUNT} +1/+1 counters on."
                    ),
                    choice=ObjectChoice(
                        "army",
                        army_candidates,
                        ("battlefield",),
                        minimum=1,
                        maximum=1,
                        optional=False,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": ENTER_THE_GOD_ETERNALS_NAME,
                            "target_creature_ref": target_creature_ref,
                            "target_player": target_player,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        chosen_army_ref = army_candidates[0] if len(army_candidates) == 1 else None
        intent = EnterTheGodEternalsIntent(
            actor=actor,
            target_creature_ref=target_creature_ref,
            expected_creature_logical_id=target_creature_logical_id,
            target_player=target_player,
            chosen_army_ref=chosen_army_ref,
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
            damage_amount=ENTER_THE_GOD_ETERNALS_DAMAGE_AMOUNT,
            mill_count=ENTER_THE_GOD_ETERNALS_MILL_COUNT,
            amass_count=ENTER_THE_GOD_ETERNALS_AMASS_COUNT,
            reason=ENTER_THE_GOD_ETERNALS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{ENTER_THE_GOD_ETERNALS_NAME}: deal 4 damage to target creature, "
                    "gain life equal to damage dealt, target player mills four cards, "
                    "and amass Zombies 4."
                ),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        actor = effect.get("_actor")
        candidates = effect.get("_army_candidates")
        if (
            effect.get("p2_b3_27_version") != 1
            or type(actor) is not str
            or not actor
            or not isinstance(candidates, (list, tuple))
            or not candidates
        ):
            raise SemanticChoiceError("Enter the God-Eternals continuation is invalid")

        raw_selected = response.get("army", ())
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
            raise SemanticChoiceError("Choose exactly one Army permanent to amass onto")
        selected = raw_selected[0]
        if type(selected) is not str or selected not in candidates:
            raise SemanticChoiceError(f"Object {selected!r} is not an eligible Army you control")

        return SemanticChoiceCompletion(
            intents=(
                EnterTheGodEternalsIntent(
                    actor=actor,
                    target_creature_ref=effect.get("_target_creature_ref"),
                    expected_creature_logical_id=effect.get("_target_creature_logical_id"),
                    target_player=effect.get("_target_player"),
                    chosen_army_ref=selected,
                    source_object_id=effect.get("_source_object_id"),
                    source_logical_object_id=effect.get("_source_logical_object_id"),
                    damage_amount=ENTER_THE_GOD_ETERNALS_DAMAGE_AMOUNT,
                    mill_count=ENTER_THE_GOD_ETERNALS_MILL_COUNT,
                    amass_count=ENTER_THE_GOD_ETERNALS_AMASS_COUNT,
                    reason=ENTER_THE_GOD_ETERNALS_NAME,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Explosion of Riches — caster draw + opponents may draw
# ---------------------------------------------------------------------------

def _explosion_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, str, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    caster = effect.get("_caster", effect.get("player"))
    phase = str(effect.get("_phase") or "caster_draw")
    if (
        effect.get("p2_b3_27_version") != 1
        or type(caster) is not str
        or caster not in query.active_seats
    ):
        raise SemanticChoiceError("Explosion of Riches effect is malformed")
    raw_order = effect.get("_order")
    active = set(query.active_seats)
    if raw_order is None:
        order = tuple(seat for seat in query.apnap_order if seat != caster and seat in active)
    else:
        if (
            not isinstance(raw_order, (list, tuple))
            or any(type(seat) is not str or not seat for seat in raw_order)
            or len(set(raw_order)) != len(raw_order)
        ):
            raise SemanticChoiceError("Explosion of Riches opponent order is malformed")
        order = tuple(raw_order)
    raw_decisions = effect.get("_decisions", ())
    if not isinstance(raw_decisions, (list, tuple)):
        raise SemanticChoiceError("Explosion of Riches decisions are malformed")
    decisions: list[tuple[str, str]] = []
    seen: set[str] = set()
    for row in raw_decisions:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[0] not in order
            or row[1] not in EXPLOSION_OF_RICHES_CHOICES
            or row[0] in seen
        ):
            raise SemanticChoiceError("Explosion of Riches decision record is malformed")
        seen.add(row[0])
        decisions.append((row[0], row[1]))
    next_opponent = next((seat for seat in order if seat in active and seat not in seen), None)
    return caster, phase, order, tuple(decisions), next_opponent


def _explosion_followup_effects(
    *,
    caster: str,
    decisions: tuple[tuple[str, str], ...],
) -> tuple[int, tuple[FrozenMap, ...]]:
    draw_seats = [seat for seat, choice in decisions if choice == "draw"]
    # Controller always drew 1 card during caster_draw phase.
    total_draws = 1 + len(draw_seats)
    prepend: list[FrozenMap] = []
    for seat in draw_seats:
        prepend.append(
            FrozenMap(
                {
                    "op": "draw",
                    "player": seat,
                    "count": 1,
                }
            )
        )
    for idx in range(total_draws):
        prepend.append(
            FrozenMap(
                {
                    "op": EXPLOSION_OF_RICHES_TRIGGER_OP,
                    "p2_b3_27_version": 1,
                    "player": caster,
                    "draw_index": idx,
                    "damage_amount": EXPLOSION_OF_RICHES_DAMAGE_AMOUNT,
                }
            )
        )
    return total_draws, tuple(prepend)


@dataclass(frozen=True, slots=True)
class ExplosionOfRichesChoiceHandler:
    operation: str = EXPLOSION_OF_RICHES_OP
    handler_id: str = EXPLOSION_OF_RICHES_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("120.1", "121.1", "603.12", "608.2c")
    capability_dependencies: tuple[str, ...] = (EXPLOSION_OF_RICHES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_27_version",
        "player",
        "_caster",
        "_phase",
        "_order",
        "_decisions",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "responder",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "draw",
        "RecordChoiceIntent(draws_resolved)",
        "damage_fixed_set",
    )
    replay_fixture: str = "explosion-of-riches"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_87",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, phase, order, decisions, next_opponent = _explosion_state(effect, context.query)
        if phase == "caster_draw":
            prepend = (
                FrozenMap({"op": "draw", "player": caster, "count": 1}),
                FrozenMap(
                    {
                        "op": EXPLOSION_OF_RICHES_OP,
                        "p2_b3_27_version": 1,
                        "player": next_opponent or caster,
                        "_caster": caster,
                        "_phase": "opponents_decide",
                        "_order": order,
                        "_decisions": (),
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason=f"{EXPLOSION_OF_RICHES_NAME}: controller draws a card.",
                    prepend_effects=prepend,
                ),
            )

        if next_opponent is None:
            total_draws, prepend = _explosion_followup_effects(
                caster=caster,
                decisions=decisions,
            )
            rec = RecordChoiceIntent(
                actor=caster,
                event_code=EXPLOSION_OF_RICHES_DRAWS_EVENT,
                message=(
                    f"{EXPLOSION_OF_RICHES_NAME}: {total_draws} card(s) drawn this way; "
                    f"queueing {total_draws} random damage trigger(s)."
                ),
                details=FrozenMap(
                    {
                        "caster": caster,
                        "decisions": decisions,
                        "total_draws": total_draws,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(rec,),
                auto_continue=AutoContinue(
                    reason=f"{EXPLOSION_OF_RICHES_NAME} resolves opponent draws and triggers.",
                    prepend_effects=prepend,
                ),
            )

        continuation = FrozenMap(
            {
                "op": EXPLOSION_OF_RICHES_OP,
                "p2_b3_27_version": 1,
                "player": next_opponent,
                "_caster": caster,
                "_phase": "opponents_decide",
                "_order": order,
                "_decisions": decisions,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{EXPLOSION_OF_RICHES_NAME}: You may draw a card. "
                    "Whenever a card is drawn this way, it deals 5 damage to an "
                    "opponent chosen at random."
                ),
                choice=ScalarChoice(
                    field_name="choice",
                    legal_values=EXPLOSION_OF_RICHES_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "responder": next_opponent,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        caster, _, order, decisions, next_opponent = _explosion_state(continuation.effect, query)
        if next_opponent is None:
            raise SemanticChoiceError("All Explosion of Riches opponents have already decided")
        chosen = response.get("choice")
        if type(chosen) is not str or chosen not in EXPLOSION_OF_RICHES_CHOICES:
            raise SemanticChoiceError(
                f"Explosion of Riches choice must be one of {EXPLOSION_OF_RICHES_CHOICES}, got {chosen!r}"
            )
        new_decisions = (*decisions, (next_opponent, chosen))
        active = set(query.active_seats)
        seen = {seat for seat, _ in new_decisions}
        following = next((seat for seat in order if seat in active and seat not in seen), None)
        if following is not None:
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": EXPLOSION_OF_RICHES_OP,
                            "p2_b3_27_version": 1,
                            "player": following,
                            "_caster": caster,
                            "_phase": "opponents_decide",
                            "_order": order,
                            "_decisions": new_decisions,
                        }
                    ),
                ),
            )

        total_draws, prepend = _explosion_followup_effects(
            caster=caster,
            decisions=new_decisions,
        )
        rec = RecordChoiceIntent(
            actor=caster,
            event_code=EXPLOSION_OF_RICHES_DRAWS_EVENT,
            message=(
                f"{EXPLOSION_OF_RICHES_NAME}: {total_draws} card(s) drawn this way; "
                f"queueing {total_draws} random damage trigger(s)."
            ),
            details=FrozenMap(
                {
                    "caster": caster,
                    "decisions": new_decisions,
                    "total_draws": total_draws,
                }
            ),
        )
        return SemanticChoiceCompletion(
            intents=(rec,),
            prepend_effects=prepend,
        )


# ---------------------------------------------------------------------------
# 3. Explosion of Riches — reflexive random-opponent damage trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ExplosionOfRichesTriggerChoiceHandler:
    operation: str = EXPLOSION_OF_RICHES_TRIGGER_OP
    handler_id: str = EXPLOSION_OF_RICHES_TRIGGER_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.1", "120.2", "603.12")
    capability_dependencies: tuple[str, ...] = ("damage.batch.fixed_set",)
    continuation_fields: tuple[str, ...] = (
        "p2_b3_27_version",
        "player",
        "draw_index",
        "damage_amount",
        "chosen_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(opponent_chosen)",
        "damage_fixed_set",
    )
    replay_fixture: str = "explosion-of-riches"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_87",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        draw_index = effect.get("draw_index", 0)
        damage_amount = effect.get("damage_amount", EXPLOSION_OF_RICHES_DAMAGE_AMOUNT)
        chosen_opponent = effect.get("chosen_opponent")
        if (
            effect.get("p2_b3_27_version") != 1
            or type(player) is not str
            or player not in context.query.active_seats
            or type(draw_index) is not int
            or draw_index < 0
            or type(damage_amount) is not int
            or damage_amount < 1
            or (chosen_opponent is not None and type(chosen_opponent) is not str)
        ):
            raise SemanticChoiceError("Explosion of Riches trigger effect is malformed")
        if chosen_opponent is None or chosen_opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No active opponent available for Explosion of Riches trigger.",
                ),
            )
        chosen_intent = RecordChoiceIntent(
            actor=player,
            event_code=EXPLOSION_OF_RICHES_OPPONENT_CHOSEN_EVENT,
            message=(
                f"{EXPLOSION_OF_RICHES_NAME} trigger #{draw_index + 1} chose opponent "
                f"{chosen_opponent} at random ({damage_amount} damage)."
            ),
            details=FrozenMap(
                {
                    "opponent": chosen_opponent,
                    "draw_index": draw_index,
                    "damage": damage_amount,
                }
            ),
        )
        prepend = (
            FrozenMap(
                {
                    "op": "damage_fixed_set",
                    "source": "$source",
                    "amount": damage_amount,
                    "groups": (
                        TargetPlayerDamageGroup(
                            target=chosen_opponent,
                            schema_version=1,
                            allow_controller=False,
                        ).to_dict(),
                    ),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(chosen_intent,),
            auto_continue=AutoContinue(
                reason=f"{EXPLOSION_OF_RICHES_NAME} deals {damage_amount} damage to {chosen_opponent}.",
                prepend_effects=prepend,
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError(
            "Explosion of Riches trigger does not accept a player choice response"
        )


P2_B3_27_CHOICE_HANDLERS: tuple[Any, ...] = (
    EnterTheGodEternalsChoiceHandler(),
    ExplosionOfRichesChoiceHandler(),
    ExplosionOfRichesTriggerChoiceHandler(),
)

__all__ = [
    "EnterTheGodEternalsChoiceHandler",
    "ExplosionOfRichesChoiceHandler",
    "ExplosionOfRichesTriggerChoiceHandler",
    "P2_B3_27_CHOICE_HANDLERS",
]
