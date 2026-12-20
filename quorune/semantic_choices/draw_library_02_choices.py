"""Consolidated P2 Stage B choices module: draw_library_02_choices.

Bundles: p2_b1_19_choices, p2_b4_13_choices, p2_b6_15_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.draw_library_02_runtime import (
    DISPERSAL_HANDLER_ID,
    DISPERSAL_OP,
    DISPERSAL_RUNTIME_DEPS,
    DispersalBounceIntent,
    DispersalDiscardIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_row_mana_value_01e1a63a as _row_mana_value
from ..semantic_runtime.draw_library_danse_diviner_runtime import (
    DANSE_MACABRE_CAPABILITY,
    DANSE_MACABRE_HANDLER_ID,
    DANSE_MACABRE_NAME,
    DANSE_MACABRE_OP,
    DIVINERS_PORTENT_CAPABILITY,
    DIVINERS_PORTENT_HANDLER_ID,
    DIVINERS_PORTENT_NAME,
    DIVINERS_PORTENT_OP,
    DanseMacabreReturnIntent,
    DanseMacabreSacrificeIntent,
    DivinersPortentIntent,
    danse_macabre_receipt_for_stack,
    legal_nontoken_creatures,
)
from .semantic_choice_helpers_01 import shared_extract_selected_refs_dffa2074 as _extract_selected_refs
from ..semantic_runtime.draw_library_caparocti_case_runtime import (
    CAPAROCTI_CAPABILITY,
    CAPAROCTI_DISCOVER_HANDLER_ID,
    CAPAROCTI_DISCOVER_OP,
    CAPAROCTI_DISCOVER_VALUE,
    CAPAROCTI_NAME,
    CAPAROCTI_OPTION_CAST,
    CAPAROCTI_OPTION_DECLINE,
    CAPAROCTI_OPTION_HAND,
    CAPAROCTI_TAP_COST_HANDLER_ID,
    CAPAROCTI_TAP_COST_OP,
    CASE_CRIMSON_PULSE_ETB_CAPABILITY,
    CASE_CRIMSON_PULSE_ETB_HANDLER_ID,
    CASE_CRIMSON_PULSE_ETB_OP,
    CASE_CRIMSON_PULSE_NAME,
    CASE_CRIMSON_PULSE_SOLVE_CAPABILITY,
    CASE_CRIMSON_PULSE_SOLVE_HANDLER_ID,
    CASE_CRIMSON_PULSE_SOLVE_OP,
    CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY,
    CASE_CRIMSON_PULSE_UPKEEP_HANDLER_ID,
    CASE_CRIMSON_PULSE_UPKEEP_OP,
    CaparoctiDiscoverIntent,
    CaparoctiTapCostIntent,
    CaseCrimsonPulseEtbIntent,
    CaseCrimsonPulseSolveIntent,
    CaseCrimsonPulseUpkeepIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    is_case_solved,
    legal_caparocti_tap_targets,
    legal_hand_card_refs,
    preview_discover_scan,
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


# === p2_b1_19_choices ===
def _eligible_bounce_candidates(query: Any, seat: str) -> dict[str, str]:
    """Return {ref: logical_object_id} for nonland permanents matching max MV among ALL permanents ``seat`` controls."""
    controlled = [
        row
        for row in query.objects(zones=("battlefield",), controller=seat)
        if not row.phased_out
    ]
    if not controlled:
        return {}
    max_mv = max(_row_mana_value(row) for row in controlled)
    eligible: dict[str, str] = {}
    for row in controlled:
        types = {str(t).casefold() for t in row.types}
        if "land" in types:
            continue
        if _row_mana_value(row) == max_mv:
            eligible[row.ref] = row.logical_object_id
    return eligible


def _eligible_discard_candidates(query: Any, seat: str) -> dict[str, str]:
    """Return {ref: logical_object_id} for cards currently in ``seat``'s hand."""
    return {
        row.ref: row.logical_object_id
        for row in query.objects(zones=("hand",), owner=seat)
    }


def _next_bounce_step(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen_bounces: list[list[str]],
    query: Any,
    stack_ref: str,
    controller: str,
    seat_order: list[str],
    reason: str,
) -> SemanticChoicePreparation:
    while remaining_seats:
        seat = remaining_seats[0]
        if seat not in query.active_seats:
            remaining_seats = remaining_seats[1:]
            continue
        eligible = _eligible_bounce_candidates(query, seat)
        if not eligible:
            remaining_seats = remaining_seats[1:]
            continue
        legal_refs = tuple(sorted(eligible))
        cont = FrozenMap(
            {
                **dict(effect),
                "phase": "bounce",
                "player": seat,
                "_controller": controller,
                "stack_ref": stack_ref,
                "seat_order": seat_order,
                "_current_seat": seat,
                "_remaining_seats": remaining_seats[1:],
                "_chosen_bounces": chosen_bounces,
                "_current_candidates": FrozenMap(eligible),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose a nonland permanent you control with the greatest mana value "
                    "among permanents you control to return to its owner's hand."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="public",
                    controller_relation="actor",
                ),
                public_context=FrozenMap(
                    {
                        "phase": "bounce",
                        "chosen_by_prior_players": [entry[0] for entry in chosen_bounces],
                    }
                ),
            ),
            continuation_effect=cont,
        )

    # All opponents finished choosing bounces; return simultaneously then enter discard phase.
    bounce_intents = (
        (
            DispersalBounceIntent(
                actor=controller,
                stack_ref=stack_ref,
                entries=tuple((entry[0], entry[1]) for entry in chosen_bounces),
                reason=reason,
            ),
        )
        if chosen_bounces
        else ()
    )
    active_discard_seats = [s for s in seat_order if s in query.active_seats]
    prepend = (
        (
            FrozenMap(
                {
                    "op": DISPERSAL_OP,
                    "p2_b1_19_version": 1,
                    "phase": "discard",
                    "player": active_discard_seats[0],
                    "_controller": controller,
                    "stack_ref": stack_ref,
                    "seat_order": seat_order,
                    "_remaining_seats": active_discard_seats,
                    "_chosen_bounces": [],
                    "_chosen_discards": [],
                }
            ),
        )
        if active_discard_seats
        else ()
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=bounce_intents,
        auto_continue=AutoContinue(
            reason="Return chosen nonland permanents simultaneously, then each opponent discards a card.",
            prepend_effects=prepend,
        ),
    )


def _next_discard_step(
    *,
    effect: Mapping[str, Any],
    remaining_seats: list[str],
    chosen_discards: list[list[str]],
    query: Any,
    stack_ref: str,
    controller: str,
    seat_order: list[str],
    reason: str,
) -> SemanticChoicePreparation:
    while remaining_seats:
        seat = remaining_seats[0]
        if seat not in query.active_seats:
            remaining_seats = remaining_seats[1:]
            continue
        eligible = _eligible_discard_candidates(query, seat)
        if not eligible:
            remaining_seats = remaining_seats[1:]
            continue
        legal_refs = tuple(sorted(eligible))
        cont = FrozenMap(
            {
                **dict(effect),
                "phase": "discard",
                "player": seat,
                "_controller": controller,
                "stack_ref": stack_ref,
                "seat_order": seat_order,
                "_current_seat": seat,
                "_remaining_seats": remaining_seats[1:],
                "_chosen_discards": chosen_discards,
                "_current_candidates": FrozenMap(eligible),
            }
        )
        # Privacy (Scryfall 2018-10-05): never reveal prior opponents' chosen discard cards.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose a card in your hand to discard without revealing it.",
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("hand",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                    owner_relation="actor",
                ),
                public_context=FrozenMap({"phase": "discard"}),
            ),
            continuation_effect=cont,
        )

    discard_intents = (
        (
            DispersalDiscardIntent(
                actor=controller,
                stack_ref=stack_ref,
                entries=tuple((entry[0], entry[1], entry[2]) for entry in chosen_discards),
                reason=reason,
            ),
        )
        if chosen_discards
        else ()
    )
    return SemanticChoicePreparation(
        request=None,
        continuation_effect=FrozenMap(dict(effect)),
        preparation_intents=discard_intents,
        auto_continue=AutoContinue(reason="Discard all chosen cards simultaneously."),
    )


@dataclass(frozen=True, slots=True)
class DispersalBounceAndDiscardChoiceHandler:
    operation: str = DISPERSAL_OP
    handler_id: str = DISPERSAL_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "202.3e", "701.9")
    capability_dependencies: tuple[str, ...] = DISPERSAL_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b1_19_version",
        "phase",
        "player",
        "_controller",
        "stack_ref",
        "seat_order",
        "_current_seat",
        "_remaining_seats",
        "_chosen_bounces",
        "_chosen_discards",
        "_current_candidates",
    )
    private_data: tuple[str, ...] = ("_chosen_discards",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "phase",
        "chosen_by_prior_players",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("move_cards_simultaneously (bounce then discard)",)
    replay_fixture: str = "discovery-dispersal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_13",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        phase = str(effect.get("phase") or "bounce")
        controller = str(effect.get("_controller") or context.stack_controller or context.actor)
        stack_ref = str(effect.get("stack_ref") or (context.source.stack_ref if context.source else ""))
        seat_order = [str(s) for s in (effect.get("seat_order") or ())]
        remaining = [str(s) for s in (effect.get("_remaining_seats") or ())]
        if not controller or not stack_ref:
            raise SemanticChoiceError("Dispersal effect is malformed")
        if phase == "bounce":
            chosen_bounces = [list(e) for e in (effect.get("_chosen_bounces") or ())]
            return _next_bounce_step(
                effect=effect,
                remaining_seats=remaining,
                chosen_bounces=chosen_bounces,
                query=context.query,
                stack_ref=stack_ref,
                controller=controller,
                seat_order=seat_order,
                reason=context.stack_label,
            )
        if phase == "discard":
            chosen_discards = [list(e) for e in (effect.get("_chosen_discards") or ())]
            return _next_discard_step(
                effect=effect,
                remaining_seats=remaining,
                chosen_discards=chosen_discards,
                query=context.query,
                stack_ref=stack_ref,
                controller=controller,
                seat_order=seat_order,
                reason=context.stack_label,
            )
        raise SemanticChoiceError(f"Unsupported Dispersal phase {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        eff = dict(continuation.effect)
        phase = str(eff.get("phase") or "")
        seat = eff.get("_current_seat")
        controller = str(eff.get("_controller") or continuation.semantic_frame.controller)
        stack_ref = str(eff.get("stack_ref") or continuation.stack_ref)
        seat_order = [str(s) for s in (eff.get("seat_order") or ())]
        remaining = [str(s) for s in (eff.get("_remaining_seats") or ())]
        candidates = dict(eff.get("_current_candidates") or {})
        if type(seat) is not str or seat not in query.active_seats or not candidates:
            raise SemanticChoiceError("Dispersal continuation is malformed")

        raw_selected = response.get("cards")
        if raw_selected is None and isinstance(response.get("responses"), Mapping):
            seat_resp = response["responses"].get(seat)
            if isinstance(seat_resp, Mapping):
                raw_selected = seat_resp.get("cards")
        if not isinstance(raw_selected, (list, tuple)) or len(raw_selected) != 1:
            raise SemanticChoiceError("Dispersal choice requires exactly one card ref")
        ref = str(raw_selected[0])
        if ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal Dispersal choice")

        if phase == "bounce":
            chosen_bounces = [list(e) for e in (eff.get("_chosen_bounces") or ())]
            chosen_bounces.append([ref, candidates[ref]])
            next_effect = FrozenMap(
                {
                    "op": DISPERSAL_OP,
                    "p2_b1_19_version": 1,
                    "phase": "bounce",
                    "player": remaining[0] if remaining else controller,
                    "_controller": controller,
                    "stack_ref": stack_ref,
                    "seat_order": seat_order,
                    "_remaining_seats": remaining,
                    "_chosen_bounces": chosen_bounces,
                    "_chosen_discards": [],
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))

        if phase == "discard":
            chosen_discards = [list(e) for e in (eff.get("_chosen_discards") or ())]
            chosen_discards.append([seat, ref, candidates[ref]])
            if remaining:
                next_effect = FrozenMap(
                    {
                        "op": DISPERSAL_OP,
                        "p2_b1_19_version": 1,
                        "phase": "discard",
                        "player": remaining[0],
                        "_controller": controller,
                        "stack_ref": stack_ref,
                        "seat_order": seat_order,
                        "_remaining_seats": remaining,
                        "_chosen_bounces": [],
                        "_chosen_discards": chosen_discards,
                    }
                )
                return SemanticChoiceCompletion(prepend_effects=(next_effect,))
            intent = DispersalDiscardIntent(
                actor=controller,
                stack_ref=stack_ref,
                entries=tuple((e[0], e[1], e[2]) for e in chosen_discards),
                reason=continuation.note or "Dispersal",
            )
            return SemanticChoiceCompletion(intents=(intent,))

        raise SemanticChoiceError(f"Unsupported Dispersal phase {phase!r}")


# === p2_b4_13_choices ===
def _card_by_ref(context_or_query: Any, ref: str) -> Any | None:
    state = getattr(context_or_query, "state", context_or_query)
    return next((c for c in state.cards.values() if c.ref == ref), None)


def _is_creature_card(context_or_query: Any, card: Any) -> bool:
    from ..characteristic_evaluation import type_parts

    tl = ""
    eff = getattr(context_or_query, "_effective_card_data", None)
    if callable(eff):
        data = eff(card)
        if isinstance(data, Mapping):
            raw = data.get("type_line")
            if isinstance(raw, str) and raw.strip():
                tl = raw
    if not tl:
        ann = getattr(card, "annotations", None)
        if isinstance(ann, Mapping) and isinstance(ann.get("type_line"), str):
            tl = ann["type_line"]
    if not tl:
        printing = getattr(card, "printing", None)
        if printing is not None and isinstance(getattr(printing, "type_line", None), str):
            tl = printing.type_line
    if not tl:
        return False
    types, _subtypes, _supertypes = type_parts(tl)
    return "creature" in types


# ---------------------------------------------------------------------------
# 1. Danse Macabre
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DanseMacabreChoiceHandler:
    operation: str = DANSE_MACABRE_OP
    handler_id: str = DANSE_MACABRE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.apnap_sac_nontoken_d20_reanimate"
    rule_references: tuple[str, ...] = ("101.4", "608.2h", "701.17", "706.2")
    capability_dependencies: tuple[str, ...] = (DANSE_MACABRE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_13_version",
        "_phase",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_remaining_players",
        "_chosen_sacs",
        "_d20_roll_override",
        "_choosing_player",
        "_eligible_refs",
        "_max_return",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "phase",
        "choosing_player",
        "controller",
        "d20_roll",
        "toughness_modifier",
        "total",
        "outcome_band",
        "max_return",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield", "zones.graveyard", "annotations")
    replay_fixture: str = "danse-macabre-apnap-d20"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_133",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_13_version") != 1:
            raise SemanticChoiceError("Danse Macabre effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        stack_ref = effect.get("_stack_ref")
        if any(type(v) is not str or not v for v in (actor, source_ref, stack_ref)):
            raise SemanticChoiceError("Danse Macabre requires valid actor, source_ref, and stack_ref")

        phase = str(effect.get("_phase") or "sacrifice")
        if phase == "sacrifice":
            return self._prepare_sacrifice(effect, context, actor=actor, source_ref=source_ref, stack_ref=stack_ref)
        if phase == "return":
            return self._prepare_return(effect, context, actor=actor, source_ref=source_ref, stack_ref=stack_ref)
        raise SemanticChoiceError(f"Unknown Danse Macabre phase: {phase!r}")

    def _prepare_sacrifice(
        self,
        effect: Mapping[str, Any],
        context: Any,
        *,
        actor: str,
        source_ref: str,
        stack_ref: str,
    ) -> SemanticChoicePreparation | AutoContinue:
        remaining = tuple(effect.get("_remaining_players") or ())
        chosen_sacs = tuple(
            tuple(pair) for pair in (effect.get("_chosen_sacs") or ())
        )
        override = effect.get("_d20_roll_override")

        # Skip players who control no nontoken creatures.
        while remaining:
            player = remaining[0]
            rest = remaining[1:]
            eligible = legal_nontoken_creatures(context, player)
            if eligible:
                continuation = FrozenMap(
                    {
                        "op": DANSE_MACABRE_OP,
                        "p2_b4_13_version": 1,
                        "_phase": "sacrifice",
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_stack_ref": stack_ref,
                        "_remaining_players": rest,
                        "_chosen_sacs": chosen_sacs,
                        "_d20_roll_override": override,
                        "_choosing_player": player,
                        "_eligible_refs": eligible,
                    }
                )
                return SemanticChoicePreparation(
                    request=SemanticChoiceRequest(
                        prompt=f"{DANSE_MACABRE_NAME}: {player} chooses a nontoken creature to sacrifice.",
                        choice=ObjectChoice(
                            "sacrifice",
                            eligible,
                            ("battlefield",),
                            minimum=1,
                            maximum=1,
                            optional=False,
                            visibility="public",
                        ),
                        public_context=FrozenMap(
                            {
                                "card_name": DANSE_MACABRE_NAME,
                                "phase": "sacrifice",
                                "choosing_player": player,
                                "controller": actor,
                            }
                        ),
                    ),
                    continuation_effect=continuation,
                )
            remaining = rest

        # All players have chosen — execute simultaneous sacrifice + d20 roll, then queue return phase.
        sac_intent = DanseMacabreSacrificeIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            chosen_sacs=chosen_sacs,
            d20_roll_override=override,
        )
        next_effect = FrozenMap(
            {
                "op": DANSE_MACABRE_OP,
                "p2_b4_13_version": 1,
                "_phase": "return",
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=next_effect,
            preparation_intents=(sac_intent,),
            auto_continue=AutoContinue(
                reason=f"{DANSE_MACABRE_NAME}: sacrificing chosen nontoken creatures and rolling d20.",
                prepend_effects=(dict(next_effect),),
            ),
        )

    def _prepare_return(
        self,
        effect: Mapping[str, Any],
        context: Any,
        *,
        actor: str,
        source_ref: str,
        stack_ref: str,
    ) -> SemanticChoicePreparation | AutoContinue:
        state = getattr(context, "state", context)
        receipt = danse_macabre_receipt_for_stack(state, stack_ref)
        if receipt is None:
            return AutoContinue(
                reason=f"{DANSE_MACABRE_NAME}: no sacrifice/roll receipt found.",
                prepend_effects=(),
            )
        sacrificed_refs = tuple(str(r) for r in receipt.get("sacrificed_refs", ()))
        eligible = tuple(
            ref
            for ref in sacrificed_refs
            if (card := _card_by_ref(context, ref)) is not None
            and card.zone == "graveyard"
            and _is_creature_card(context, card)
        )
        total = int(receipt.get("total", 0))
        d20_roll = int(receipt.get("d20_roll", 0))
        toughness_mod = int(receipt.get("toughness_modifier", 0))
        outcome_band = "15+" if total >= 15 else "1-14"

        if not eligible:
            intent = DanseMacabreReturnIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                chosen_refs=(),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{DANSE_MACABRE_NAME} ({outcome_band}, {total}): no creature cards in graveyards to return.",
                    prepend_effects=(),
                ),
            )

        if total >= 15:
            min_choices = 0
            max_choices = min(2, len(eligible))
            optional = True
            prompt = (
                f"{DANSE_MACABRE_NAME} (rolled {d20_roll} + {toughness_mod} = {total}): "
                "Return up to two creature cards put into graveyards this way to the battlefield under your control."
            )
        else:
            min_choices = 1
            max_choices = 1
            optional = False
            prompt = (
                f"{DANSE_MACABRE_NAME} (rolled {d20_roll} + {toughness_mod} = {total}): "
                "Return a creature card put into a graveyard this way to the battlefield under your control."
            )

        continuation = FrozenMap(
            {
                "op": DANSE_MACABRE_OP,
                "p2_b4_13_version": 1,
                "_phase": "return",
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_eligible_refs": eligible,
                "_max_return": max_choices,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=prompt,
                choice=ObjectChoice(
                    "return",
                    eligible,
                    ("graveyard",),
                    minimum=min_choices,
                    maximum=max_choices,
                    optional=optional,
                    visibility="public",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": DANSE_MACABRE_NAME,
                        "phase": "return",
                        "controller": actor,
                        "d20_roll": d20_roll,
                        "toughness_modifier": toughness_mod,
                        "total": total,
                        "outcome_band": outcome_band,
                        "max_return": max_choices,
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
        del query
        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        stack_ref = str(continuation["_stack_ref"])
        phase = str(continuation.get("_phase") or "sacrifice")

        if phase == "sacrifice":
            choosing_player = str(continuation["_choosing_player"])
            eligible = set(str(r) for r in (continuation.get("_eligible_refs") or ()))
            selected = _extract_selected_refs(response, "sacrifice")
            if len(selected) != 1 or selected[0] not in eligible:
                raise SemanticChoiceError(
                    f"{DANSE_MACABRE_NAME}: {choosing_player} must choose exactly one legal nontoken creature"
                )
            chosen_sacs = tuple(
                tuple(pair) for pair in (continuation.get("_chosen_sacs") or ())
            ) + ((choosing_player, selected[0]),)
            remaining = tuple(continuation.get("_remaining_players") or ())
            override = continuation.get("_d20_roll_override")

            if remaining:
                next_effect = {
                    "op": DANSE_MACABRE_OP,
                    "p2_b4_13_version": 1,
                    "_phase": "sacrifice",
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_stack_ref": stack_ref,
                    "_remaining_players": remaining,
                    "_chosen_sacs": chosen_sacs,
                    "_d20_roll_override": override,
                }
                return SemanticChoiceCompletion(
                    intents=(),
                    prepend_effects=(next_effect,),
                )

            sac_intent = DanseMacabreSacrificeIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                chosen_sacs=chosen_sacs,
                d20_roll_override=override,
            )
            return_effect = {
                "op": DANSE_MACABRE_OP,
                "p2_b4_13_version": 1,
                "_phase": "return",
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
            }
            return SemanticChoiceCompletion(
                intents=(sac_intent,),
                prepend_effects=(return_effect,),
            )

        if phase == "return":
            eligible = set(str(r) for r in (continuation.get("_eligible_refs") or ()))
            max_return = int(continuation.get("_max_return", 1))
            selected = _extract_selected_refs(response, "return")
            if len(set(selected)) != len(selected):
                raise SemanticChoiceError(f"{DANSE_MACABRE_NAME}: selected creature refs must be distinct")
            if any(ref not in eligible for ref in selected):
                raise SemanticChoiceError(f"{DANSE_MACABRE_NAME}: invalid graveyard creature ref selected")
            if len(selected) > max_return:
                raise SemanticChoiceError(
                    f"{DANSE_MACABRE_NAME}: may return at most {max_return} creature card(s)"
                )
            if max_return == 1 and eligible and len(selected) != 1:
                raise SemanticChoiceError(
                    f"{DANSE_MACABRE_NAME}: must return a creature card put into a graveyard this way"
                )
            return SemanticChoiceCompletion(
                intents=(
                    DanseMacabreReturnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        stack_ref=stack_ref,
                        chosen_refs=selected,
                    ),
                )
            )

        raise SemanticChoiceError(f"Unknown Danse Macabre completion phase: {phase!r}")


# ---------------------------------------------------------------------------
# 2. Diviner's Portent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class DivinersPortentChoiceHandler:
    operation: str = DIVINERS_PORTENT_OP
    handler_id: str = DIVINERS_PORTENT_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.d20_hand_size_scry_draw_x"
    rule_references: tuple[str, ...] = ("121.1", "701.18", "706.2")
    capability_dependencies: tuple[str, ...] = (DIVINERS_PORTENT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_13_version",
        "_phase",
        "_actor",
        "_source_ref",
        "_stack_ref",
        "_x_value",
        "_d20_roll",
        "_hand_count",
        "_total",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "d20_roll",
        "hand_count",
        "total",
        "outcome_band",
        "x_value",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.hand")
    replay_fixture: str = "diviners-portent-d20-hand-size"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_133",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_13_version") != 1:
            raise SemanticChoiceError("Diviner's Portent effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        source_ref = effect.get("_source_ref")
        stack_ref = effect.get("_stack_ref")
        if any(type(v) is not str or not v for v in (actor, source_ref, stack_ref)):
            raise SemanticChoiceError("Diviner's Portent requires valid actor, source_ref, and stack_ref")

        phase = str(effect.get("_phase") or "roll")
        x_value = int(effect.get("_x_value", 0))
        d20_roll = int(effect.get("_d20_roll", 1))
        hand_count = int(effect.get("_hand_count", 0))
        total = int(effect.get("_total", d20_roll + hand_count))
        outcome_band = "15+" if total >= 15 else "1-14"

        if phase == "draw":
            intent = DivinersPortentIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                d20_roll=d20_roll,
                hand_count=hand_count,
                total=total,
                x_value=x_value,
                log_roll=False,
                draw_x=x_value > 0,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{DIVINERS_PORTENT_NAME} ({outcome_band}, {total}): drawing {x_value} card(s).",
                    prepend_effects=(),
                ),
            )

        if phase != "roll":
            raise SemanticChoiceError(f"Unknown Diviner's Portent phase: {phase!r}")

        if total >= 15 and x_value > 0:
            # Log die roll immediately, then scry X via built-in ScryChoiceHandler, then draw X.
            roll_intent = DivinersPortentIntent(
                actor=actor,
                source_ref=source_ref,
                stack_ref=stack_ref,
                d20_roll=d20_roll,
                hand_count=hand_count,
                total=total,
                x_value=x_value,
                log_roll=True,
                draw_x=False,
            )
            scry_effect = {
                "op": "scry",
                "player": actor,
                "count": x_value,
            }
            draw_effect = {
                "op": DIVINERS_PORTENT_OP,
                "p2_b4_13_version": 1,
                "_phase": "draw",
                "_actor": actor,
                "_source_ref": source_ref,
                "_stack_ref": stack_ref,
                "_x_value": x_value,
                "_d20_roll": d20_roll,
                "_hand_count": hand_count,
                "_total": total,
            }
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(roll_intent,),
                auto_continue=AutoContinue(
                    reason=f"{DIVINERS_PORTENT_NAME}: rolled {d20_roll} + {hand_count} = {total} (15+); scry {x_value}, then draw {x_value}.",
                    prepend_effects=(scry_effect, draw_effect),
                ),
            )

        # 1-14 band OR X == 0: log die roll and draw X (if > 0) directly.
        intent = DivinersPortentIntent(
            actor=actor,
            source_ref=source_ref,
            stack_ref=stack_ref,
            d20_roll=d20_roll,
            hand_count=hand_count,
            total=total,
            x_value=x_value,
            log_roll=True,
            draw_x=x_value > 0,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{DIVINERS_PORTENT_NAME}: rolled {d20_roll} + {hand_count} = {total} ({outcome_band}); draw {x_value}.",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError(f"{DIVINERS_PORTENT_NAME} does not accept direct choice responses")


P2_B4_13_CHOICE_HANDLERS = (
    DanseMacabreChoiceHandler(),
    DivinersPortentChoiceHandler(),
)


# === p2_b6_15_choices ===
def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        if response == CAPAROCTI_OPTION_DECLINE:
            return ()
        return (response,)
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for elem in response:
            if not isinstance(elem, str):
                raise SemanticChoiceError(f"Expected string ref in list, got {type(elem).__name__}")
            if elem != CAPAROCTI_OPTION_DECLINE:
                out.append(elem)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "tap_refs",
            "discard_ref",
            "selected_refs",
            "target_refs",
            "refs",
            "value",
            "choice",
        ):
            if key in response:
                return _extract_refs(response[key], field_name)
    raise SemanticChoiceError(f"Unsupported ref selection response: {type(response).__name__}")


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "discover_action", "action", "value", "choice"):
            if key in response and isinstance(response[key], str):
                return response[key]
    raise SemanticChoiceError(f"Unsupported scalar response: {type(response).__name__}")


@dataclass(frozen=True)
class CaparoctiTapCostChoiceHandler:
    handler_id: str = CAPAROCTI_TAP_COST_HANDLER_ID
    operation: str = CAPAROCTI_TAP_COST_OP
    capability: str = CAPAROCTI_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 508.1m", "CR 603.5", "CR 701.21", "CR 701.55")
    capability_dependencies: tuple[str, ...] = (CAPAROCTI_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        candidates = legal_caparocti_tap_targets(host_or_query, controller)
        if len(candidates) < 2:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="fewer_than_two_untapped_artifacts_or_creatures"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CAPAROCTI_NAME}: You may tap two untapped artifacts and/or creatures you control to discover {CAPAROCTI_DISCOVER_VALUE}.",
            choice=ObjectChoice(
                field_name="tap_refs",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=0,
                maximum=2,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CAPAROCTI_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discover_value": CAPAROCTI_DISCOVER_VALUE,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query)),
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        refs = _extract_refs(response, "tap_refs")
        if len(refs) == 0:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        if len(refs) != 2 or len(set(refs)) != 2:
            raise SemanticChoiceError(f"{CAPAROCTI_NAME}: must tap either 0 (decline) or 2 distinct permanents.")
        legal = set(legal_caparocti_tap_targets(host_or_query, controller))
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(f"{CAPAROCTI_NAME}: illegal tap target {ref!r}.")
        discover_effect = FrozenMap(
            {
                "op": CAPAROCTI_DISCOVER_OP,
                "controller": controller,
                "source_ref": source_ref,
                "discover_value": CAPAROCTI_DISCOVER_VALUE,
                "turn_sequence": turn_seq,
            }
        )
        return SemanticChoiceCompletion(
            intents=(
                CaparoctiTapCostIntent(
                    actor=controller,
                    source_ref=source_ref,
                    tap_refs=refs,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(discover_effect,),
        )


@dataclass(frozen=True)
class CaparoctiDiscoverChoiceHandler:
    handler_id: str = CAPAROCTI_DISCOVER_HANDLER_ID
    operation: str = CAPAROCTI_DISCOVER_OP
    capability: str = CAPAROCTI_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 701.55",)
    capability_dependencies: tuple[str, ...] = (CAPAROCTI_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        discover_value = int(effect.get("discover_value") or CAPAROCTI_DISCOVER_VALUE)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hit_ref, missed_refs = preview_discover_scan(host_or_query, controller, discover_value)
        if hit_ref is None:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_discover_hit"),
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "discover_value": discover_value,
                        "hit_ref": "",
                        "missed_refs": list(missed_refs),
                        "turn_sequence": turn_seq,
                    }
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CAPAROCTI_NAME}: Cast discovered card without paying its mana cost or put it into your hand?",
            choice=ScalarChoice(
                field_name="discover_action",
                legal_values=(CAPAROCTI_OPTION_CAST, CAPAROCTI_OPTION_HAND),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CAPAROCTI_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discover_value": discover_value,
                    "hit_ref": hit_ref,
                    "missed_count": len(missed_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "discover_value": discover_value,
                    "hit_ref": hit_ref,
                    "missed_refs": list(missed_refs),
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        discover_value = int(effect.get("discover_value") or CAPAROCTI_DISCOVER_VALUE)
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hit_ref = str(effect.get("hit_ref") or "") or None
        missed_raw = effect.get("missed_refs") or ()
        if isinstance(missed_raw, (list, tuple)):
            missed_refs = tuple(str(r) for r in missed_raw)
        else:
            missed_refs = ()
        if hit_ref is None:
            return SemanticChoiceCompletion(
                intents=(
                    CaparoctiDiscoverIntent(
                        actor=controller,
                        source_ref=source_ref,
                        hit_ref=None,
                        missed_refs=missed_refs,
                        action="none",
                        discover_value=discover_value,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        action = _extract_scalar(response, "discover_action")
        if action not in (CAPAROCTI_OPTION_CAST, CAPAROCTI_OPTION_HAND):
            raise SemanticChoiceError(f"{CAPAROCTI_NAME}: invalid discover action {action!r}.")
        return SemanticChoiceCompletion(
            intents=(
                CaparoctiDiscoverIntent(
                    actor=controller,
                    source_ref=source_ref,
                    hit_ref=hit_ref,
                    missed_refs=missed_refs,
                    action=action,
                    discover_value=discover_value,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class CaseCrimsonPulseEtbChoiceHandler:
    handler_id: str = CASE_CRIMSON_PULSE_ETB_HANDLER_ID
    operation: str = CASE_CRIMSON_PULSE_ETB_OP
    capability: str = CASE_CRIMSON_PULSE_ETB_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 603.6a", "CR 701.8")
    capability_dependencies: tuple[str, ...] = (CASE_CRIMSON_PULSE_ETB_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hand_refs = legal_hand_card_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_hand_skip_discard"),
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "turn_sequence": turn_seq,
                    }
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CASE_CRIMSON_PULSE_NAME}: Discard a card, then draw two cards.",
            choice=ObjectChoice(
                field_name="discard_ref",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": CASE_CRIMSON_PULSE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        hand_refs = legal_hand_card_refs(host_or_query, controller)
        if not hand_refs:
            return SemanticChoiceCompletion(
                intents=(
                    CaseCrimsonPulseEtbIntent(
                        actor=controller,
                        source_ref=source_ref,
                        discard_ref=None,
                        draw_count=2,
                        turn_sequence=turn_seq,
                    ),
                ),
                prepend_effects=(),
            )
        refs = _extract_refs(response, "discard_ref")
        if len(refs) != 1 or refs[0] not in hand_refs:
            raise SemanticChoiceError(f"{CASE_CRIMSON_PULSE_NAME}: must discard one legal card from hand.")
        return SemanticChoiceCompletion(
            intents=(
                CaseCrimsonPulseEtbIntent(
                    actor=controller,
                    source_ref=source_ref,
                    discard_ref=refs[0],
                    draw_count=2,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class CaseCrimsonPulseSolveChoiceHandler:
    handler_id: str = CASE_CRIMSON_PULSE_SOLVE_HANDLER_ID
    operation: str = CASE_CRIMSON_PULSE_SOLVE_OP
    capability: str = CASE_CRIMSON_PULSE_SOLVE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.4", "CR 719.3a", "CR 719.3b")
    capability_dependencies: tuple[str, ...] = (CASE_CRIMSON_PULSE_SOLVE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="case_solve_no_choice"),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        return SemanticChoiceCompletion(
            intents=(
                CaseCrimsonPulseSolveIntent(
                    actor=controller,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


@dataclass(frozen=True)
class CaseCrimsonPulseUpkeepChoiceHandler:
    handler_id: str = CASE_CRIMSON_PULSE_UPKEEP_HANDLER_ID
    operation: str = CASE_CRIMSON_PULSE_UPKEEP_OP
    capability: str = CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 701.8", "CR 719.3c")
    capability_dependencies: tuple[str, ...] = (CASE_CRIMSON_PULSE_UPKEEP_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        case_card = _card_by_object_id_or_ref(host_or_query, source_ref)
        reason = "case_upkeep_no_choice" if is_case_solved(host_or_query, case_card) else "case_not_solved"
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=reason),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "turn_sequence": turn_seq,
                }
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any = None,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "source_object_id", "") or getattr(item, "ref", "") or "")
        turn_seq = int(effect.get("turn_sequence") or _current_turn_sequence(host_or_query))
        return SemanticChoiceCompletion(
            intents=(
                CaseCrimsonPulseUpkeepIntent(
                    actor=controller,
                    source_ref=source_ref,
                    draw_count=2,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_15_CHOICE_HANDLERS: tuple[Any, ...] = (
    CaparoctiTapCostChoiceHandler(),
    CaparoctiDiscoverChoiceHandler(),
    CaseCrimsonPulseEtbChoiceHandler(),
    CaseCrimsonPulseSolveChoiceHandler(),
    CaseCrimsonPulseUpkeepChoiceHandler(),
)


__all__ = [
    "DispersalBounceAndDiscardChoiceHandler",
    "DanseMacabreChoiceHandler",
    "DivinersPortentChoiceHandler",
    "P2_B4_13_CHOICE_HANDLERS",
]
