"""Consolidated P2 Stage B choices module: draw_library_03_choices.

Bundles: p2_b3_05_choices, p2_b3_52_choices, p2_b4_45_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import TargetPlayerDamageGroup
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.draw_library_07_runtime import (
    TRAVERSE_ETERNITY_DEPS,
    TRAVERSE_ETERNITY_HANDLER_ID,
    TRAVERSE_ETERNITY_OP,
    TRUTH_OR_CONSEQUENCES_CHOICES,
    TRUTH_OR_CONSEQUENCES_DEPS,
    TRUTH_OR_CONSEQUENCES_HANDLER_ID,
    TRUTH_OR_CONSEQUENCES_OP,
    TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_HANDLER_ID,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
    TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.draw_library_zurzoth_crooked_runtime import (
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
from ..semantic_runtime.draw_library_blatant_firemind_runtime import (
    BLATANT_THIEVERY_CAPABILITY,
    BLATANT_THIEVERY_HANDLER_ID,
    BLATANT_THIEVERY_NAME,
    BLATANT_THIEVERY_OP,
    FIREMIND_CAPABILITY,
    FIREMIND_HANDLER_ID,
    FIREMIND_MANA_VALUES,
    FIREMIND_NAME,
    FIREMIND_OP,
    BlatantThieveryIntent,
    FiremindsForesightIntent,
    _card_by_ref,
    _card_mana_value,
    _current_turn_sequence,
    legal_blatant_thievery_targets_by_opponent,
    legal_fireminds_foresight_targets_by_mv,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b3_05_choices ===
# ---------------------------------------------------------------------------
# 1. Traverse Eternity — draw equal to greatest historic permanent MV
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TraverseEternityDrawChoiceHandler:
    operation: str = TRAVERSE_ETERNITY_OP
    handler_id: str = TRAVERSE_ETERNITY_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("121.1", "202.3e", "608.2c", "608.2h", "700.6")
    capability_dependencies: tuple[str, ...] = TRAVERSE_ETERNITY_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_05_version",
        "player",
        "draw_count",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ("draw",)
    replay_fixture: str = "traverse-eternity"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_65",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        draw_count = effect.get("draw_count")
        if (
            effect.get("p2_b3_05_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(draw_count) is not int
            or draw_count < 0
        ):
            raise SemanticChoiceError("Traverse Eternity effect is malformed")
        if draw_count == 0:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No historic permanents with mana value > 0 controlled for Traverse Eternity.",
                ),
            )
        prepend = (
            FrozenMap(
                {
                    "op": "draw",
                    "player": player,
                    "count": draw_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            auto_continue=AutoContinue(
                reason=f"Traverse Eternity draws {draw_count} card(s).",
                prepend_effects=prepend,
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Traverse Eternity does not accept a player choice response")


# ---------------------------------------------------------------------------
# 2. Truth or Consequences — Secret council voting
# ---------------------------------------------------------------------------

def _truth_or_consequences_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, int, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    caster = effect.get("_caster", effect.get("player"))
    damage_per_consequences = effect.get("damage_per_consequences", 3)
    if (
        effect.get("p2_b3_05_version") != 1
        or type(caster) is not str
        or caster not in query.active_seats
        or type(damage_per_consequences) is not int
        or damage_per_consequences < 1
    ):
        raise SemanticChoiceError("Truth or Consequences effect is malformed")
    raw_order = effect.get("_order")
    if raw_order is None:
        order = tuple(query.apnap_order)
    else:
        if (
            not isinstance(raw_order, (list, tuple))
            or any(type(seat) is not str or not seat for seat in raw_order)
            or len(set(raw_order)) != len(raw_order)
        ):
            raise SemanticChoiceError("Truth or Consequences voter order is malformed")
        order = tuple(raw_order)
    raw_votes = effect.get("_votes", ())
    if not isinstance(raw_votes, (list, tuple)):
        raise SemanticChoiceError("Truth or Consequences votes are malformed")
    votes: list[tuple[str, str]] = []
    seen_voters: set[str] = set()
    for row in raw_votes:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[0] not in order
            or row[1] not in TRUTH_OR_CONSEQUENCES_CHOICES
            or row[0] in seen_voters
        ):
            raise SemanticChoiceError("Truth or Consequences vote record is malformed")
        seen_voters.add(row[0])
        votes.append((row[0], row[1]))
    active = set(query.active_seats)
    next_voter = next((seat for seat in order if seat in active and seat not in seen_voters), None)
    return caster, damage_per_consequences, order, tuple(votes), next_voter


def _truth_or_consequences_resolution_effects(
    *,
    caster: str,
    votes: tuple[tuple[str, str], ...],
    damage_per_consequences: int,
) -> tuple[int, int, tuple[FrozenMap, ...]]:
    truth_count = sum(1 for _, choice in votes if choice == "truth")
    consequences_count = sum(1 for _, choice in votes if choice == "consequences")
    prepend: list[FrozenMap] = []
    if truth_count > 0:
        prepend.append(
            FrozenMap(
                {
                    "op": "draw",
                    "player": caster,
                    "count": truth_count,
                }
            )
        )
    prepend.append(
        FrozenMap(
            {
                "op": TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
                "p2_b3_05_version": 1,
                "player": caster,
                "consequences_votes": consequences_count,
                "damage_per_consequences": damage_per_consequences,
            }
        )
    )
    return truth_count, consequences_count, tuple(prepend)


@dataclass(frozen=True, slots=True)
class TruthOrConsequencesSecretCouncilChoiceHandler:
    operation: str = TRUTH_OR_CONSEQUENCES_OP
    handler_id: str = TRUTH_OR_CONSEQUENCES_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "120.1", "120.2", "121.1", "608.2c")
    capability_dependencies: tuple[str, ...] = TRUTH_OR_CONSEQUENCES_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_05_version",
        "player",
        "damage_per_consequences",
        "_caster",
        "_order",
        "_votes",
    )
    private_data: tuple[str, ...] = ("_votes",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "voter",
        "voter_count",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(votes_revealed)",
        "draw",
        "damage_fixed_set",
    )
    replay_fixture: str = "truth-or-consequences"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_65",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, damage_per_consequences, order, votes, next_voter = _truth_or_consequences_state(
            effect, context.query
        )
        active = set(context.query.active_seats)
        active_order = tuple(seat for seat in order if seat in active)
        if next_voter is None:
            truth_count, consequences_count, prepend = _truth_or_consequences_resolution_effects(
                caster=caster,
                votes=votes,
                damage_per_consequences=damage_per_consequences,
            )
            reveal = RecordChoiceIntent(
                actor=caster,
                event_code=TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
                message=self._reveal_summary(votes),
                details=FrozenMap(
                    {
                        "votes": votes,
                        "truth_votes": truth_count,
                        "consequences_votes": consequences_count,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(reveal,),
                auto_continue=AutoContinue(
                    reason="All secret council votes for Truth or Consequences have been revealed.",
                    prepend_effects=prepend,
                ),
            )
        continuation = FrozenMap(
            {
                "op": TRUTH_OR_CONSEQUENCES_OP,
                "p2_b3_05_version": 1,
                "player": next_voter,
                "damage_per_consequences": damage_per_consequences,
                "_caster": caster,
                "_order": order,
                "_votes": votes,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secret council — Secretly vote for truth or consequences.",
                choice=ScalarChoice(
                    field_name="vote",
                    legal_values=TRUTH_OR_CONSEQUENCES_CHOICES,
                    value_type="string",
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "voter": next_voter,
                        "voter_count": len(active_order),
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
        caster, damage_per_consequences, order, votes, next_voter = _truth_or_consequences_state(
            continuation.effect, query
        )
        if next_voter is None:
            raise SemanticChoiceError("All Truth or Consequences votes have already been cast")
        if set(response) - {"vote", "action_id", "action", "choice_schema"}:
            raise SemanticChoiceError("Unexpected fields in Truth or Consequences vote response")
        if response.get("action", "choose") != "choose":
            raise SemanticChoiceError("Players cannot abstain from Truth or Consequences")
        voted = response.get("vote")
        if type(voted) is not str or voted not in TRUTH_OR_CONSEQUENCES_CHOICES:
            raise SemanticChoiceError(
                f"Player {next_voter!r} must vote for 'truth' or 'consequences' (got {voted!r})"
            )
        updated_votes = (*votes, (next_voter, voted))
        voted_seats = {seat for seat, _ in updated_votes}
        active = set(query.active_seats)
        remaining = next((seat for seat in order if seat in active and seat not in voted_seats), None)
        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": TRUTH_OR_CONSEQUENCES_OP,
                    "p2_b3_05_version": 1,
                    "player": remaining,
                    "damage_per_consequences": damage_per_consequences,
                    "_caster": caster,
                    "_order": order,
                    "_votes": updated_votes,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        truth_count, consequences_count, prepend = _truth_or_consequences_resolution_effects(
            caster=caster,
            votes=updated_votes,
            damage_per_consequences=damage_per_consequences,
        )
        reveal = RecordChoiceIntent(
            actor=caster,
            event_code=TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
            message=self._reveal_summary(updated_votes),
            details=FrozenMap(
                {
                    "votes": updated_votes,
                    "truth_votes": truth_count,
                    "consequences_votes": consequences_count,
                }
            ),
        )
        return SemanticChoiceCompletion(
            intents=(reveal,),
            prepend_effects=prepend,
        )

    @staticmethod
    def _reveal_summary(votes: tuple[tuple[str, str], ...]) -> str:
        parts = ", ".join(f"{voter} voted for {choice}" for voter, choice in votes)
        return f"Truth or Consequences votes revealed: {parts}."


# ---------------------------------------------------------------------------
# 3. Truth or Consequences — Random opponent damage follow-up
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TruthOrConsequencesRandomDamageChoiceHandler:
    operation: str = TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP
    handler_id: str = TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("120.1", "120.2", "608.2c")
    capability_dependencies: tuple[str, ...] = ("damage.batch.fixed_set",)
    continuation_fields: tuple[str, ...] = (
        "p2_b3_05_version",
        "player",
        "consequences_votes",
        "damage_per_consequences",
        "chosen_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = (
        "RecordChoiceIntent(opponent_chosen)",
        "damage_fixed_set",
    )
    replay_fixture: str = "truth-or-consequences"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_65",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        consequences_votes = effect.get("consequences_votes")
        damage_per_consequences = effect.get("damage_per_consequences")
        chosen_opponent = effect.get("chosen_opponent")
        if (
            effect.get("p2_b3_05_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or type(consequences_votes) is not int
            or consequences_votes < 0
            or type(damage_per_consequences) is not int
            or damage_per_consequences < 1
            or (chosen_opponent is not None and type(chosen_opponent) is not str)
        ):
            raise SemanticChoiceError("Truth or Consequences random damage effect is malformed")
        if chosen_opponent is None or chosen_opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No active opponent available for Truth or Consequences.",
                ),
            )
        total_damage = consequences_votes * damage_per_consequences
        chosen_intent = RecordChoiceIntent(
            actor=player,
            event_code=TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
            message=(
                f"Truth or Consequences chose opponent {chosen_opponent} at random "
                f"({total_damage} damage)."
            ),
            details=FrozenMap(
                {
                    "opponent": chosen_opponent,
                    "consequences_votes": consequences_votes,
                    "damage": total_damage,
                }
            ),
        )
        prepend: tuple[FrozenMap, ...] = ()
        if total_damage > 0:
            prepend = (
                FrozenMap(
                    {
                        "op": "damage_fixed_set",
                        "source": "$source",
                        "amount": total_damage,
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
                reason=f"Truth or Consequences deals {total_damage} damage to {chosen_opponent}.",
                prepend_effects=prepend,
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Truth or Consequences random damage does not accept a player choice response"
        )


P2_B3_05_CHOICE_HANDLERS = (
    TraverseEternityDrawChoiceHandler(),
    TruthOrConsequencesSecretCouncilChoiceHandler(),
    TruthOrConsequencesRandomDamageChoiceHandler(),
)


# === p2_b3_52_choices ===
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
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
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
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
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
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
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


# === p2_b4_45_choices ===
def _extract_refs_list(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "chosen_refs",
            "refs",
        ):
            if key in response:
                return _extract_refs_list(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ()
        return ()
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _validate_blatant_thievery_targets(
    targets_by_opp: Mapping[str, tuple[str, ...]],
    chosen_refs: tuple[str, ...],
) -> tuple[str, ...]:
    ref_to_opp: dict[str, str] = {}
    for opp, refs in targets_by_opp.items():
        for ref in refs:
            ref_to_opp[ref] = opp
    seen_opps: set[str] = set()
    validated: list[str] = []
    for ref in chosen_refs:
        opp = ref_to_opp.get(ref)
        if opp is None:
            raise SemanticChoiceError(
                f"Illegal target for {BLATANT_THIEVERY_NAME}: {ref}"
            )
        if opp in seen_opps:
            raise SemanticChoiceError(
                f"Multiple targets chosen for opponent {opp} on {BLATANT_THIEVERY_NAME}"
            )
        seen_opps.add(opp)
        validated.append(ref)
    return tuple(validated)


def _map_firemind_choices_by_mv(
    context: Any,
    legal_by_mv: Mapping[int, tuple[str, ...]],
    chosen_mv3: str | None,
    chosen_mv2: str | None,
    chosen_mv1: str | None,
    chosen_refs: tuple[str, ...] = (),
) -> tuple[str | None, str | None, str | None]:
    slots: dict[int, str | None] = {
        3: chosen_mv3 or None,
        2: chosen_mv2 or None,
        1: chosen_mv1 or None,
    }
    for mv, ref in list(slots.items()):
        if ref is None:
            continue
        if ref not in legal_by_mv.get(mv, ()):
            raise SemanticChoiceError(
                f"Illegal instant card (MV {mv}) for {FIREMIND_NAME}: {ref}"
            )
    for ref in chosen_refs:
        card = _card_by_ref(context, ref)
        mv = _card_mana_value(context, card) if card is not None else None
        if mv not in FIREMIND_MANA_VALUES or ref not in legal_by_mv.get(mv, ()):
            raise SemanticChoiceError(
                f"Illegal instant card for {FIREMIND_NAME}: {ref}"
            )
        if slots[mv] is not None and slots[mv] != ref:
            raise SemanticChoiceError(
                f"Multiple instant cards with mana value {mv} selected for {FIREMIND_NAME}"
            )
        slots[mv] = ref
    return slots[3], slots[2], slots[1]


# ---------------------------------------------------------------------------
# 1. Blatant Thievery
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BlatantThieveryChoiceHandler:
    operation: str = BLATANT_THIEVERY_OP
    handler_id: str = BLATANT_THIEVERY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.gain_control_target_permanent_per_opponent"
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "608.2b",
        "611.2a",
        "613.1b",
    )
    capability_dependencies: tuple[str, ...] = (BLATANT_THIEVERY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_45_version",
        "_actor",
        "_source_ref",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "opponents",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.controller",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "blatant_thievery_steal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_165",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Blatant Thievery"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        targets_by_opp = legal_blatant_thievery_targets_by_opponent(context, actor)
        opponents_with_targets = tuple(
            opp for opp, refs in targets_by_opp.items() if refs
        )
        all_legal = tuple(
            ref
            for opp in opponents_with_targets
            for ref in targets_by_opp[opp]
        )

        # Pre-supplied choice via targets_by_opponent or target_refs.
        if "targets_by_opponent" in effect or "target_refs" in effect:
            raw_refs: list[str] = []
            if isinstance(effect.get("targets_by_opponent"), Mapping):
                for opp in opponents_with_targets:
                    chosen = effect["targets_by_opponent"].get(opp)
                    if chosen:
                        raw_refs.append(str(chosen))
                for opp, chosen in effect["targets_by_opponent"].items():
                    if opp not in opponents_with_targets and chosen:
                        raw_refs.append(str(chosen))
            elif effect.get("target_refs") is not None:
                raw_refs = list(
                    _extract_refs_list(effect.get("target_refs"), "target_refs")
                )
            validated = _validate_blatant_thievery_targets(
                targets_by_opp, tuple(raw_refs)
            )
            intent = BlatantThieveryIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=validated,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BLATANT_THIEVERY_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": validated,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_targets",
                    prepend_effects=(),
                ),
            )

        if not all_legal:
            intent = BlatantThieveryIntent(
                actor=actor,
                source_ref=source_ref,
                target_refs=(),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BLATANT_THIEVERY_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_permanents",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=all_legal,
            zones=("battlefield",),
            minimum=len(opponents_with_targets),
            maximum=len(opponents_with_targets),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"For each opponent, choose target permanent that player "
                f"controls for {BLATANT_THIEVERY_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": BLATANT_THIEVERY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "opponents": opponents_with_targets,
                    "legal_refs": all_legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BLATANT_THIEVERY_OP,
                    "p2_b4_45_version": 1,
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
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Blatant Thievery"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        targets_by_opp = legal_blatant_thievery_targets_by_opponent(context, actor)
        chosen_refs = _extract_refs_list(response, "target_refs")
        validated = _validate_blatant_thievery_targets(targets_by_opp, chosen_refs)
        turn_seq = _current_turn_sequence(context)
        intent = BlatantThieveryIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=validated,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Firemind's Foresight
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FiremindsForesightChoiceHandler:
    operation: str = FIREMIND_OP
    handler_id: str = FIREMIND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.library_tutor_instants_3_2_1_and_shuffle"
    rule_references: tuple[str, ...] = ("400.7", "701.19", "701.19b", "701.20")
    capability_dependencies: tuple[str, ...] = (FIREMIND_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_45_version",
        "_actor",
        "_source_ref",
        "chosen_mv3",
        "chosen_mv2",
        "chosen_mv1",
    )
    private_data: tuple[str, ...] = ("library_candidates",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_values",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.hand",
        "players.stats",
    )
    replay_fixture: str = "fireminds_foresight_tutor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_165",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Firemind's Foresight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_by_mv = legal_fireminds_foresight_targets_by_mv(context, actor)
        all_legal = tuple(
            ref for mv in FIREMIND_MANA_VALUES for ref in legal_by_mv[mv]
        )

        # Pre-supplied choice via chosen_mv{3,2,1} or chosen_refs.
        if any(
            k in effect
            for k in ("chosen_mv3", "chosen_mv2", "chosen_mv1", "chosen_refs")
        ):
            mv3, mv2, mv1 = _map_firemind_choices_by_mv(
                context,
                legal_by_mv,
                str(effect["chosen_mv3"]) if effect.get("chosen_mv3") else None,
                str(effect["chosen_mv2"]) if effect.get("chosen_mv2") else None,
                str(effect["chosen_mv1"]) if effect.get("chosen_mv1") else None,
                _extract_refs_list(effect.get("chosen_refs"), "chosen_refs"),
            )
            intent = FiremindsForesightIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_mv3=mv3,
                chosen_mv2=mv2,
                chosen_mv1=mv1,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIREMIND_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_mv3": mv3,
                        "chosen_mv2": mv2,
                        "chosen_mv1": mv1,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        if not all_legal:
            intent = FiremindsForesightIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_mv3=None,
                chosen_mv2=None,
                chosen_mv1=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": FIREMIND_OP,
                        "p2_b4_45_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_mv3": None,
                        "chosen_mv2": None,
                        "chosen_mv1": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_instants_in_library",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_refs",
            legal_refs=all_legal,
            zones=("library",),
            minimum=0,
            maximum=len(FIREMIND_MANA_VALUES),
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"Search your library for up to one instant card each with "
                f"mana values 3, 2, and 1 for {FIREMIND_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FIREMIND_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mana_values": FIREMIND_MANA_VALUES,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FIREMIND_OP,
                    "p2_b4_45_version": 1,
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
        if effect.get("p2_b4_45_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_45_version for Firemind's Foresight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal_by_mv = legal_fireminds_foresight_targets_by_mv(context, actor)

        if isinstance(response, Mapping) and any(
            k in response for k in ("chosen_mv3", "chosen_mv2", "chosen_mv1")
        ):
            mv3, mv2, mv1 = _map_firemind_choices_by_mv(
                context,
                legal_by_mv,
                str(response["chosen_mv3"]) if response.get("chosen_mv3") else None,
                str(response["chosen_mv2"]) if response.get("chosen_mv2") else None,
                str(response["chosen_mv1"]) if response.get("chosen_mv1") else None,
            )
        else:
            chosen_refs = _extract_refs_list(response, "chosen_refs")
            mv3, mv2, mv1 = _map_firemind_choices_by_mv(
                context,
                legal_by_mv,
                None,
                None,
                None,
                chosen_refs,
            )

        turn_seq = _current_turn_sequence(context)
        intent = FiremindsForesightIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_mv3=mv3,
            chosen_mv2=mv2,
            chosen_mv1=mv1,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_45_CHOICE_HANDLERS = (
    BlatantThieveryChoiceHandler(),
    FiremindsForesightChoiceHandler(),
)


__all__ = [
    "P2_B3_05_CHOICE_HANDLERS",
    "TraverseEternityDrawChoiceHandler",
    "TruthOrConsequencesRandomDamageChoiceHandler",
    "TruthOrConsequencesSecretCouncilChoiceHandler",
]
