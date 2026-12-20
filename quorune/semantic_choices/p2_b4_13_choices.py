"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-133``
(``p2-b4-13``).

1. ``DanseMacabreChoiceHandler`` — Multi-phase resolution:
   - ``phase="sacrifice"``: Prompts each player in APNAP order (skipping
     players with no nontoken creatures) via ``ObjectChoice`` to choose a
     nontoken creature they control. Once all players have chosen, emits
     ``DanseMacabreSacrificeIntent`` to sacrifice them simultaneously, record
     the controller's sacrificed creature's toughness (LKI), roll a d20, and
     queue ``phase="return"`` via ``prepend_effects``.
   - ``phase="return"``: Reads the sacrifice/roll receipt; on 1–14 prompts
     controller to return a creature card put into a graveyard this way
     (mandatory if any exist); on 15+ prompts controller to return up to two
     (optional). Emits ``DanseMacabreReturnIntent``.

2. ``DivinersPortentChoiceHandler`` — Rolls a deterministic d20 and adds the
   number of cards in controller's hand:
   - ``1–14``: Logs the die roll and draws X cards directly via
     ``preparation_intents``.
   - ``15+``: Logs the die roll, queues the built-in ``{"op": "scry", ...}``
     choice followed by ``phase="draw"`` via ``prepend_effects`` to draw X
     cards after scrying.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_13_runtime import (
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
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


def _extract_selected_refs(response: Mapping[str, Any], key: str) -> tuple[str, ...]:
    if key in response:
        raw = response[key]
    elif "selected" in response:
        raw = response["selected"]
    elif "value" in response:
        raw = response["value"]
    else:
        raw = ()
    if raw is None or raw == "":
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if v)
    return ()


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
                        chooser=player,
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
                chooser=actor,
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

__all__ = [
    "DanseMacabreChoiceHandler",
    "DivinersPortentChoiceHandler",
    "P2_B4_13_CHOICE_HANDLERS",
]
