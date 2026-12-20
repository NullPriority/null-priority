"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-112``
(``p2-b3-52``).

1. ``ZurzothDrawDevilChoiceHandler`` — Auto-continues to emit
   ``ZurzothDrawDevilIntent`` when an opponent draws their first card on a turn
   that isn't theirs.
2. ``ZurzothDevilAttackChoiceHandler`` — Auto-continues to emit
   ``ZurzothDevilAttackIntent`` when one or more Devils you control attack one
   or more players.
3. ``CrookedScalesFlipChoiceHandler`` — Prompts for missing opponent/own
   creature targets via ``ObjectChoice`` (or repeat payment via
   ``ScalarChoice`` when ``flip_lost_pending_payment`` is set), then emits
   ``CrookedScalesFlipIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_52_runtime import (
    CROOKED_SCALES_CAPABILITY,
    CROOKED_SCALES_HANDLER_ID,
    CROOKED_SCALES_NAME,
    CROOKED_SCALES_OP,
    ZURZOTH_DEVIL_ATTACK_CAPABILITY,
    ZURZOTH_DEVIL_ATTACK_HANDLER_ID,
    ZURZOTH_DEVIL_ATTACK_OP,
    ZURZOTH_DRAW_DEVIL_CAPABILITY,
    ZURZOTH_DRAW_DEVIL_HANDLER_ID,
    ZURZOTH_DRAW_DEVIL_OP,
    ZURZOTH_NAME,
    CrookedScalesFlipIntent,
    ZurzothDevilAttackIntent,
    ZurzothDrawDevilIntent,
    is_creature_row,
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
# 1. Zurzoth, Chaos Rider — opponent first off-turn draw -> Devil token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZurzothDrawDevilChoiceHandler:
    operation: str = ZURZOTH_DRAW_DEVIL_OP
    handler_id: str = ZURZOTH_DRAW_DEVIL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.opponent_first_off_turn_draw_token"
    rule_references: tuple[str, ...] = ("111.2", "121.1", "603.2", "603.4")
    capability_dependencies: tuple[str, ...] = (ZURZOTH_DRAW_DEVIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_52_version",
        "_actor",
        "_source_ref",
        "_drawing_player",
        "_active_player",
        "_turn_draw_count",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "drawing_player")
    mutation_path: tuple[str, ...] = ("battlefield", "tokens")
    replay_fixture: str = "zurzoth-draw-devil"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_112",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_52_version") != 1:
            raise SemanticChoiceError("Zurzoth draw-devil effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Zurzoth draw-devil requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Zurzoth draw-devil requires a valid source_ref")
        drawing_player = effect.get("_drawing_player")
        if type(drawing_player) is not str or not drawing_player:
            raise SemanticChoiceError("Zurzoth draw-devil requires a valid drawing_player")

        active_player = effect.get("_active_player")
        turn_draw_count = int(effect.get("_turn_draw_count", 1))
        intent = ZurzothDrawDevilIntent(
            actor=actor,
            source_ref=source_ref,
            drawing_player=drawing_player,
            active_player=active_player if isinstance(active_player, str) else None,
            turn_draw_count=turn_draw_count,
            reason=ZURZOTH_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                intents=(intent,),
                prepend_effects=(),
                reason=f"{ZURZOTH_NAME}: opponent drew first card off-turn",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Zurzoth draw-devil handler auto-continues and does not expect a response")


# ---------------------------------------------------------------------------
# 2. Zurzoth, Chaos Rider — Devils attack players -> draw, random discard
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZurzothDevilAttackChoiceHandler:
    operation: str = ZURZOTH_DEVIL_ATTACK_OP
    handler_id: str = ZURZOTH_DEVIL_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.devils_attack_players_draw_discard_random"
    rule_references: tuple[str, ...] = ("121.1", "508.3a", "603.2", "701.8a")
    capability_dependencies: tuple[str, ...] = (ZURZOTH_DEVIL_ATTACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_52_version",
        "_actor",
        "_source_ref",
        "_attacked_players",
        "_attacking_devil_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "attacked_players")
    mutation_path: tuple[str, ...] = ("hand", "graveyard")
    replay_fixture: str = "zurzoth-devil-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_112",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_52_version") != 1:
            raise SemanticChoiceError("Zurzoth devil-attack effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Zurzoth devil-attack requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Zurzoth devil-attack requires a valid source_ref")

        attacked_raw = effect.get("_attacked_players") or ()
        attacked_players = tuple(str(p) for p in attacked_raw if isinstance(p, str) and p)
        devils_raw = effect.get("_attacking_devil_refs") or ()
        attacking_devil_refs = tuple(str(r) for r in devils_raw if isinstance(r, str) and r)

        intent = ZurzothDevilAttackIntent(
            actor=actor,
            source_ref=source_ref,
            attacked_players=attacked_players,
            attacking_devil_refs=attacking_devil_refs,
            reason=ZURZOTH_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                intents=(intent,),
                prepend_effects=(),
                reason=f"{ZURZOTH_NAME}: Devils attack players",
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del continuation, response, query
        raise SemanticChoiceError("Zurzoth devil-attack handler auto-continues and does not expect a response")


# ---------------------------------------------------------------------------
# 3. Crooked Scales — coin flip destroy or pay {3} and repeat
# ---------------------------------------------------------------------------

def _legal_creature_refs(query: Any, actor: str, *, opponent: bool) -> tuple[str, ...]:
    rows = query.objects(zones=("battlefield",))
    refs: list[str] = []
    for row in rows:
        if not is_creature_row(row):
            continue
        ctrl = getattr(row, "controller", None)
        if opponent and ctrl == actor:
            continue
        if not opponent and ctrl != actor:
            continue
        ref = getattr(row, "ref", None)
        if isinstance(ref, str) and ref:
            refs.append(ref)
    return tuple(sorted(refs))


@dataclass(frozen=True, slots=True)
class CrookedScalesFlipChoiceHandler:
    operation: str = CROOKED_SCALES_OP
    handler_id: str = CROOKED_SCALES_HANDLER_ID
    schema_version: int = 1
    family: str = "activation.coin_flip_destroy_or_pay_repeat"
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "701.7a", "705.1")
    capability_dependencies: tuple[str, ...] = (CROOKED_SCALES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_52_version",
        "_actor",
        "_source_ref",
        "_opponent_creature_ref",
        "_own_creature_ref",
        "_choice_stage",
        "_flip_results",
        "_pay_repeat_choices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "opponent_creature_ref",
        "own_creature_ref",
        "choice_stage",
    )
    mutation_path: tuple[str, ...] = ("battlefield", "graveyard", "mana_pool")
    replay_fixture: str = "crooked-scales-flip"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_112",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_52_version") != 1:
            raise SemanticChoiceError("Crooked Scales effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Crooked Scales requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Crooked Scales requires a valid source_ref")

        opp_ref = effect.get("_opponent_creature_ref")
        own_ref = effect.get("_own_creature_ref")
        flip_results = tuple(bool(x) for x in (effect.get("_flip_results") or ()))
        pay_choices = tuple(bool(x) for x in (effect.get("_pay_repeat_choices") or ()))

        query = getattr(context, "query", None)

        if not (isinstance(opp_ref, str) and opp_ref):
            if query is None:
                raise SemanticChoiceError("Crooked Scales requires query to choose opponent creature target")
            legal = _legal_creature_refs(query, actor, opponent=True)
            if not legal:
                raise SemanticChoiceError("Crooked Scales has no legal opponent creature target")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_choice_stage": "opponent_creature",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{CROOKED_SCALES_NAME}: Choose target creature an opponent controls.",
                    choice=ObjectChoice(
                        field_name="opponent_creature_ref",
                        legal_refs=legal,
                        zones=("battlefield",),
                        visibility="public",
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CROOKED_SCALES_NAME,
                            "source_ref": source_ref,
                            "choice_stage": "opponent_creature",
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if not (isinstance(own_ref, str) and own_ref):
            if query is None:
                raise SemanticChoiceError("Crooked Scales requires query to choose own creature target")
            legal = _legal_creature_refs(query, actor, opponent=False)
            if not legal:
                raise SemanticChoiceError("Crooked Scales has no legal own creature target")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_opponent_creature_ref": opp_ref,
                    "_choice_stage": "own_creature",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{CROOKED_SCALES_NAME}: Choose target creature you control.",
                    choice=ObjectChoice(
                        field_name="own_creature_ref",
                        legal_refs=legal,
                        zones=("battlefield",),
                        visibility="public",
                        minimum=1,
                        maximum=1,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CROOKED_SCALES_NAME,
                            "source_ref": source_ref,
                            "opponent_creature_ref": opp_ref,
                            "choice_stage": "own_creature",
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if effect.get("_flip_lost_pending_payment"):
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_opponent_creature_ref": opp_ref,
                    "_own_creature_ref": own_ref,
                    "_choice_stage": "pay_repeat",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{CROOKED_SCALES_NAME}: You lost the flip. Pay {{3}} and repeat "
                        "with the same targets, or destroy your target creature?"
                    ),
                    choice=ScalarChoice(
                        field_name="pay_repeat",
                        legal_values=("pay", "decline"),
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": CROOKED_SCALES_NAME,
                            "source_ref": source_ref,
                            "opponent_creature_ref": opp_ref,
                            "own_creature_ref": own_ref,
                            "choice_stage": "pay_repeat",
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        intent = CrookedScalesFlipIntent(
            actor=actor,
            source_ref=source_ref,
            opponent_creature_ref=opp_ref,
            own_creature_ref=own_ref,
            pay_repeat=bool(effect.get("_pay_repeat", False)),
            pay_repeat_choices=pay_choices,
            flip_results=flip_results,
            reason=CROOKED_SCALES_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            auto_continue=AutoContinue(
                intents=(intent,),
                prepend_effects=(),
                reason=f"{CROOKED_SCALES_NAME}: resolve coin flip",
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
        source_ref = effect.get("_source_ref")
        stage = effect.get("_choice_stage")
        if (
            effect.get("p2_b3_52_version") != 1
            or type(actor) is not str
            or not actor
            or type(source_ref) is not str
            or not source_ref
        ):
            raise SemanticChoiceError("Crooked Scales continuation is invalid")

        if stage == "opponent_creature":
            chosen = response.get("opponent_creature_ref")
            if isinstance(chosen, (list, tuple)):
                if len(chosen) != 1:
                    raise SemanticChoiceError("Crooked Scales requires exactly 1 opponent creature target")
                chosen = chosen[0]
            if type(chosen) is not str or not chosen:
                raise SemanticChoiceError("Crooked Scales opponent creature target must be a ref string")
            next_effect = dict(effect)
            next_effect["_opponent_creature_ref"] = chosen
            next_effect.pop("_choice_stage", None)
            return SemanticChoiceCompletion(intents=(), prepend_effects=(FrozenMap(next_effect),))

        if stage == "own_creature":
            chosen = response.get("own_creature_ref")
            if isinstance(chosen, (list, tuple)):
                if len(chosen) != 1:
                    raise SemanticChoiceError("Crooked Scales requires exactly 1 own creature target")
                chosen = chosen[0]
            if type(chosen) is not str or not chosen:
                raise SemanticChoiceError("Crooked Scales own creature target must be a ref string")
            opp_ref = effect.get("_opponent_creature_ref")
            if type(opp_ref) is not str or not opp_ref:
                raise SemanticChoiceError("Crooked Scales missing opponent creature target")
            return SemanticChoiceCompletion(
                intents=(
                    CrookedScalesFlipIntent(
                        actor=actor,
                        source_ref=source_ref,
                        opponent_creature_ref=opp_ref,
                        own_creature_ref=chosen,
                        pay_repeat=bool(effect.get("_pay_repeat", False)),
                        pay_repeat_choices=tuple(
                            bool(x) for x in (effect.get("_pay_repeat_choices") or ())
                        ),
                        flip_results=tuple(
                            bool(x) for x in (effect.get("_flip_results") or ())
                        ),
                        reason=CROOKED_SCALES_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        if stage == "pay_repeat":
            answer = response.get("pay_repeat")
            if answer not in ("pay", "decline"):
                raise SemanticChoiceError(
                    f"Invalid pay_repeat choice {answer!r}; must be 'pay' or 'decline'"
                )
            opp_ref = effect.get("_opponent_creature_ref")
            own_ref = effect.get("_own_creature_ref")
            if type(opp_ref) is not str or not opp_ref or type(own_ref) is not str or not own_ref:
                raise SemanticChoiceError("Crooked Scales missing targets in pay_repeat continuation")
            return SemanticChoiceCompletion(
                intents=(
                    CrookedScalesFlipIntent(
                        actor=actor,
                        source_ref=source_ref,
                        opponent_creature_ref=opp_ref,
                        own_creature_ref=own_ref,
                        pay_repeat=(answer == "pay"),
                        pay_repeat_choices=tuple(
                            bool(x) for x in (effect.get("_pay_repeat_choices") or ())
                        ),
                        flip_results=tuple(
                            bool(x) for x in (effect.get("_flip_results") or ())
                        ),
                        reason=CROOKED_SCALES_NAME,
                    ),
                ),
                prepend_effects=(),
            )

        raise SemanticChoiceError(f"Crooked Scales unknown choice stage: {stage!r}")


P2_B3_52_CHOICE_HANDLERS = (
    ZurzothDrawDevilChoiceHandler(),
    ZurzothDevilAttackChoiceHandler(),
    CrookedScalesFlipChoiceHandler(),
)
