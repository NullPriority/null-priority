"""Consolidated P2 Stage B choices module: damage_removal_07_choices.

Bundles: p2_b3_27_choices, p2_b4_26_choices, p2_b6_59_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import TargetPlayerDamageGroup
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.damage_removal_enter_explosion_runtime import (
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
from ..semantic_runtime.damage_removal_channeled_crystalline_runtime import (
    CHANNELED_FORCE_COST_CAPABILITY,
    CHANNELED_FORCE_COST_HANDLER_ID,
    CHANNELED_FORCE_COST_OP,
    CHANNELED_FORCE_NAME,
    CHANNELED_FORCE_RESOLVE_CAPABILITY,
    CHANNELED_FORCE_RESOLVE_HANDLER_ID,
    CHANNELED_FORCE_RESOLVE_OP,
    CRYSTALLINE_RESONANCE_CAPABILITY,
    CRYSTALLINE_RESONANCE_HANDLER_ID,
    CRYSTALLINE_RESONANCE_NAME,
    CRYSTALLINE_RESONANCE_OP,
    ChanneledForceAdditionalCostIntent,
    ChanneledForceResolveIntent,
    CrystallineResonanceCycleCopyIntent,
    _current_turn_sequence,
    legal_creatures_and_planeswalkers,
    legal_hand_cards,
    legal_other_permanents,
    recorded_channeled_force_x,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_09_runtime import (
    KAMIS_FLARE_CAPABILITY,
    KAMIS_FLARE_HANDLER_ID,
    KAMIS_FLARE_NAME,
    KAMIS_FLARE_OP,
    OLD_RUTSTEIN_CAPABILITY,
    OLD_RUTSTEIN_HANDLER_ID,
    OLD_RUTSTEIN_NAME,
    OLD_RUTSTEIN_OP,
    KamisFlareResolveIntent,
    OldRutsteinMillIntent,
    _legal_kamis_flare_target_refs,
)
from .semantic_choice_helpers_01 import shared_extract_single_ref_da9b516e as _extract_single_ref


# === p2_b3_27_choices ===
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


# === p2_b4_26_choices ===
def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "discard_refs",
            "card_refs",
            "selected_refs",
            "target_refs",
            "refs",
        ):
            if key in response:
                raw = response[key]
                break
        else:
            for key in ("target_ref", "copy_target_ref", "damage_target_ref", "object_ref", "selected_ref"):
                if key in response:
                    val = response[key]
                    raw = () if val is None or val == "" else (val,)
                    break
            else:
                raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,) if response else ()
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


# ---------------------------------------------------------------------------
# 1. Channeled Force — additional cost (discard X cards)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChanneledForceAdditionalCostChoiceHandler:
    operation: str = CHANNELED_FORCE_COST_OP
    handler_id: str = CHANNELED_FORCE_COST_HANDLER_ID
    schema_version: int = 1
    family: str = "cost.additional_discard_x_cards"
    rule_references: tuple[str, ...] = ("107.3a", "118.8", "601.2b", "601.2h", "701.8")
    capability_dependencies: tuple[str, ...] = (CHANNELED_FORCE_COST_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_26_version",
        "_actor",
        "_source_ref",
        "x_value",
    )
    private_data: tuple[str, ...] = ("discard_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "channeled_force_additional_cost"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_146",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        hand_cards = legal_hand_cards(context, actor)
        hand_refs = tuple(str(c.ref) for c in hand_cards)

        preset_raw = effect.get("discard_refs", effect.get("card_refs"))
        if preset_raw is not None:
            preset_refs = tuple(str(r) for r in preset_raw if r)
            x_val = int(effect.get("x_value", len(preset_refs)))
            intent = ChanneledForceAdditionalCostIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=max(0, x_val),
                discard_refs=preset_refs,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHANNELED_FORCE_COST_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": max(0, x_val),
                        "discard_refs": preset_refs,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CHANNELED_FORCE_NAME}: discards pre-selected",
                    prepend_effects=(),
                ),
            )

        x_raw = effect.get("x_value")
        if x_raw is not None:
            x_val = max(0, int(x_raw))
            if x_val == 0 or not hand_refs:
                intent = ChanneledForceAdditionalCostIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=0,
                    discard_refs=(),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": CHANNELED_FORCE_COST_OP,
                            "p2_b4_26_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "x_value": 0,
                            "discard_refs": (),
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason=f"{CHANNELED_FORCE_NAME}: X is 0 (no discards)",
                        prepend_effects=(),
                    ),
                )
            minimum = min(x_val, len(hand_refs))
            maximum = min(x_val, len(hand_refs))
        else:
            if not hand_refs:
                intent = ChanneledForceAdditionalCostIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=0,
                    discard_refs=(),
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": CHANNELED_FORCE_COST_OP,
                            "p2_b4_26_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "x_value": 0,
                            "discard_refs": (),
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason=f"{CHANNELED_FORCE_NAME}: hand empty (X=0)",
                        prepend_effects=(),
                    ),
                )
            minimum = 0
            maximum = len(hand_refs)
            x_val = maximum

        choice = ObjectChoice(
            field_name="discard_refs",
            legal_refs=hand_refs,
            zones=("hand",),
            minimum=minimum,
            maximum=maximum,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Discard {minimum} to {maximum} card(s) for {CHANNELED_FORCE_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CHANNELED_FORCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_val,
                    "hand_size": len(hand_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHANNELED_FORCE_COST_OP,
                    "p2_b4_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_val,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (additional cost)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        selected = _extract_selected_refs(response, "discard_refs")
        legal_refs = {str(c.ref) for c in legal_hand_cards(context, actor)}
        valid_unique: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref in legal_refs and ref not in seen:
                seen.add(ref)
                valid_unique.append(ref)

        x_raw = effect.get("x_value")
        if x_raw is not None:
            x_cap = max(0, int(x_raw))
            valid_unique = valid_unique[:x_cap]

        intent = ChanneledForceAdditionalCostIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=len(valid_unique),
            discard_refs=tuple(valid_unique),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Channeled Force — resolution (draw X, deal X to up to 1 creature/PW)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ChanneledForceResolveChoiceHandler:
    operation: str = CHANNELED_FORCE_RESOLVE_OP
    handler_id: str = CHANNELED_FORCE_RESOLVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.draw_x_and_deal_x_damage"
    rule_references: tuple[str, ...] = ("107.3a", "119.3", "120.3", "121.1", "608.2")
    capability_dependencies: tuple[str, ...] = (CHANNELED_FORCE_RESOLVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_26_version",
        "_actor",
        "_source_ref",
        "x_value",
        "target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "target_player",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "cards.marked_damage",
        "cards.counters",
    )
    replay_fixture: str = "channeled_force_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_146",)

    def _resolve_x_value(
        self,
        effect: Mapping[str, Any],
        context: Any,
        *,
        actor: str,
        source_ref: str,
    ) -> int:
        if "x_value" in effect and effect["x_value"] is not None:
            return max(0, int(effect["x_value"]))
        recorded = recorded_channeled_force_x(
            context,
            actor=actor,
            source_ref=source_ref,
        )
        if recorded is not None:
            return max(0, recorded)
        return 0

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        x_val = self._resolve_x_value(
            effect,
            context,
            actor=actor,
            source_ref=source_ref,
        )
        target_player = str(effect.get("target_player") or actor)

        has_damage_target_key = "damage_target_ref" in effect
        skip_damage = bool(effect.get("skip_damage_target", False))
        damage_target_ref = (
            str(effect["damage_target_ref"])
            if effect.get("damage_target_ref")
            else None
        )

        candidates = legal_creatures_and_planeswalkers(context)
        candidate_refs = tuple(str(c.ref) for c in candidates)

        if has_damage_target_key or skip_damage or not candidate_refs:
            intent = ChanneledForceResolveIntent(
                actor=actor,
                source_ref=source_ref,
                x_value=x_val,
                target_player=target_player,
                damage_target_ref=None if skip_damage else damage_target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CHANNELED_FORCE_RESOLVE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_val,
                        "target_player": target_player,
                        "damage_target_ref": None if skip_damage else damage_target_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CHANNELED_FORCE_NAME}: resolving draw X and optional damage",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="damage_target_ref",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Choose up to one target creature or planeswalker for "
                f"{CHANNELED_FORCE_NAME} ({x_val} damage)"
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CHANNELED_FORCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_val,
                    "target_player": target_player,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CHANNELED_FORCE_RESOLVE_OP,
                    "p2_b4_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_val,
                    "target_player": target_player,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Channeled Force (resolve)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        x_val = self._resolve_x_value(
            effect,
            context,
            actor=actor,
            source_ref=source_ref,
        )
        target_player = str(effect.get("target_player") or actor)

        selected = _extract_selected_refs(response, "damage_target_ref")
        legal_refs = {str(c.ref) for c in legal_creatures_and_planeswalkers(context)}
        chosen_ref: str | None = None
        for ref in selected:
            if ref in legal_refs:
                chosen_ref = ref
                break

        intent = ChanneledForceResolveIntent(
            actor=actor,
            source_ref=source_ref,
            x_value=x_val,
            target_player=target_player,
            damage_target_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Crystalline Resonance — cycle trigger copy
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrystallineResonanceCycleCopyChoiceHandler:
    operation: str = CRYSTALLINE_RESONANCE_OP
    handler_id: str = CRYSTALLINE_RESONANCE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.cycle_copy_permanent_until_next_turn"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.2",
        "611.2a",
        "613.1a",
        "702.29",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (CRYSTALLINE_RESONANCE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_26_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "crystalline_resonance_cycle_copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_146",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Crystalline Resonance"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        declined = bool(effect.get("decline", False)) or effect.get("should_copy") is False
        if declined:
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                should_copy=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRYSTALLINE_RESONANCE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "should_copy": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CRYSTALLINE_RESONANCE_NAME}: controller declined copy",
                    prepend_effects=(),
                ),
            )

        preset_target = effect.get("target_ref") or effect.get("copy_target_ref")
        if preset_target:
            target_ref = str(preset_target)
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                should_copy=True,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRYSTALLINE_RESONANCE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "should_copy": True,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CRYSTALLINE_RESONANCE_NAME}: target pre-selected",
                    prepend_effects=(),
                ),
            )

        candidates = legal_other_permanents(context, source_ref)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                should_copy=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRYSTALLINE_RESONANCE_OP,
                        "p2_b4_26_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "should_copy": False,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{CRYSTALLINE_RESONANCE_NAME}: no other permanents to copy",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=candidate_refs,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may choose another target permanent for "
                f"{CRYSTALLINE_RESONANCE_NAME} to copy until your next turn"
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CRYSTALLINE_RESONANCE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidate_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRYSTALLINE_RESONANCE_OP,
                    "p2_b4_26_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_26_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_26_version for Crystalline Resonance"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if isinstance(response, Mapping) and (
            response.get("decline") is True or response.get("should_copy") is False
        ):
            intent = CrystallineResonanceCycleCopyIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                should_copy=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(
                intents=(intent,),
                prepend_effects=(),
            )

        selected = _extract_selected_refs(response, "target_ref")
        legal_refs = {str(c.ref) for c in legal_other_permanents(context, source_ref)}
        chosen_ref: str | None = None
        for ref in selected:
            if ref in legal_refs:
                chosen_ref = ref
                break

        intent = CrystallineResonanceCycleCopyIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=chosen_ref,
            should_copy=chosen_ref is not None,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_26_CHOICE_HANDLERS: tuple[Any, ...] = (
    ChanneledForceAdditionalCostChoiceHandler(),
    ChanneledForceResolveChoiceHandler(),
    CrystallineResonanceCycleCopyChoiceHandler(),
)


# === p2_b6_59_choices ===
class KamisFlareChoiceHandler:
    handler_id: str = KAMIS_FLARE_HANDLER_ID
    operation: str = KAMIS_FLARE_OP
    capability: str = KAMIS_FLARE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 120.3", "CR 608.2", "CR 700.9")
    capability_dependencies: tuple[str, ...] = (KAMIS_FLARE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = _legal_kamis_flare_target_refs(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{KAMIS_FLARE_NAME}: choose target creature or planeswalker.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": KAMIS_FLARE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        legal_refs = request.choice.legal_refs
        if target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {KAMIS_FLARE_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                KamisFlareResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
        )


class OldRutsteinChoiceHandler:
    handler_id: str = OLD_RUTSTEIN_HANDLER_ID
    operation: str = OLD_RUTSTEIN_OP
    capability: str = OLD_RUTSTEIN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 111.10", "CR 503.1", "CR 603.1", "CR 701.13")
    capability_dependencies: tuple[str, ...] = (OLD_RUTSTEIN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="no_choice_required"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                OldRutsteinMillIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id")
            or getattr(item, "source_object_id", "")
            or ""
        )
        return SemanticChoiceCompletion(
            intents=(
                OldRutsteinMillIntent(
                    controller=controller,
                    source_ref=source_ref,
                    source_object_id=source_object_id,
                ),
            ),
        )


P2_B6_59_CHOICE_HANDLERS = (
    KamisFlareChoiceHandler(),
    OldRutsteinChoiceHandler(),
)


__all__ = [
    "EnterTheGodEternalsChoiceHandler",
    "ExplosionOfRichesChoiceHandler",
    "ExplosionOfRichesTriggerChoiceHandler",
    "P2_B3_27_CHOICE_HANDLERS",
]
