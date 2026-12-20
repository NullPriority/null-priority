"""Consolidated P2 Stage B choices module: draw_library_04_choices.

Bundles: p2_b2_05_choices, p2_b5_46_choices, p2_b7_05_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..fixed_damage_set_model import (
    PermanentControllerRelation,
    PermanentDamageGroup,
    TargetPlayerDamageGroup,
)
from ..object_predicate import ObjectQuerySpec
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.intents import RecordChoiceIntent
from ..semantic_runtime.draw_library_04_runtime import (
    MISSION_BRIEFING_HANDLER_ID,
    MISSION_BRIEFING_NAME,
    MISSION_BRIEFING_OP,
    MISSION_BRIEFING_RUNTIME_DEPS,
    MOB_VERDICT_HANDLER_ID,
    MOB_VERDICT_OP,
    MOB_VERDICT_REVEAL_EVENT,
    MOB_VERDICT_RUNTIME_DEPS,
    MissionBriefingGrantIntent,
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
from ..semantic_runtime.draw_library_roku_stand_runtime import (
    ROKUS_MASTERY_CAPABILITY,
    ROKUS_MASTERY_HANDLER_ID,
    ROKUS_MASTERY_NAME,
    ROKUS_MASTERY_OP,
    ROKUS_MASTERY_SCRY_AMOUNT,
    ROKUS_MASTERY_SCRY_THRESHOLD,
    STAND_UNITED_CAPABILITY,
    STAND_UNITED_HANDLER_ID,
    STAND_UNITED_NAME,
    STAND_UNITED_OP,
    STAND_UNITED_POWER_DELTA,
    STAND_UNITED_SCRY_AMOUNT,
    STAND_UNITED_SUBTYPE,
    STAND_UNITED_TOUGHNESS_DELTA,
    RokusMasteryIntent,
    StandUnitedIntent,
    _current_turn_sequence,
    _extract_x_value,
    legal_creature_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_extract_str_01e289f5 as _extract_str
from ..semantic_runtime.draw_library_10_runtime import (
    AETHER_GUST_CAPABILITY,
    AETHER_GUST_HANDLER_ID,
    AETHER_GUST_NAME,
    AETHER_GUST_OP,
    AETHER_GUST_POSITIONS,
    AETHER_GUST_POSITION_HANDLER_ID,
    AETHER_GUST_POSITION_OP,
    MASTERMINDS_ACQUISITION_CAPABILITY,
    MASTERMINDS_ACQUISITION_HANDLER_ID,
    MASTERMINDS_ACQUISITION_MODES,
    MASTERMINDS_ACQUISITION_NAME,
    MASTERMINDS_ACQUISITION_OP,
    MASTERMINDS_ACQUISITION_SEARCH_HANDLER_ID,
    MASTERMINDS_ACQUISITION_SEARCH_OP,
    MASTERMINDS_ACQUISITION_WISH_HANDLER_ID,
    MASTERMINDS_ACQUISITION_WISH_OP,
    AetherGustIntent,
    MastermindsAcquisitionSearchIntent,
    MastermindsAcquisitionWishIntent,
    _card_by_ref,
    _is_legal_aether_gust_card,
    legal_aether_gust_targets,
    legal_masterminds_library_cards,
    legal_masterminds_outside_cards,
)


# === p2_b2_05_choices ===
# ---------------------------------------------------------------------------
# 1. Mission Briefing — choose instant or sorcery in own graveyard
# ---------------------------------------------------------------------------

def _eligible_mission_briefing_cards(query: Any, player: str) -> FrozenMap:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("graveyard",), owner=player):
        if row.owner != player or getattr(row, "token", False):
            continue
        types = {str(t).casefold() for t in row.types}
        if "instant" in types or "sorcery" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class MissionBriefingChoiceHandler:
    operation: str = MISSION_BRIEFING_OP
    handler_id: str = MISSION_BRIEFING_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("400.7", "601.3", "608.2c", "614.6", "701.25")
    capability_dependencies: tuple[str, ...] = MISSION_BRIEFING_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_05_version",
        "player",
        "types_any",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "MissionBriefingGrantIntent(LOYALTY_GRAVEYARD_CAST_FIELD)",
    )
    replay_fixture: str = "mission-briefing"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_20",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        if (
            effect.get("p2_b2_05_version") != 1
            or type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
        ):
            raise SemanticChoiceError("Mission Briefing effect is malformed")
        candidates = _eligible_mission_briefing_cards(context.query, player)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No instant or sorcery card in your graveyard to choose for Mission Briefing.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    "Choose an instant or sorcery card in your graveyard. You may cast it this turn. "
                    "If that spell would be put into your graveyard, exile it instead."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"source": MISSION_BRIEFING_NAME}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": candidates}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b2_05_version") != 1
            or type(player) is not str
            or player not in query.active_seats
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Mission Briefing continuation is invalid")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one instant or sorcery card in your graveyard")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not an eligible instant or sorcery in your graveyard")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("graveyard",))
        if (
            row is None
            or row.owner != player
            or getattr(row, "token", False)
            or row.logical_object_id != expected_logical
            or not ({"instant", "sorcery"} & {str(t).casefold() for t in row.types})
        ):
            return SemanticChoiceCompletion()
        intent = MissionBriefingGrantIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            card_ref=ref,
            expected_logical_object_id=expected_logical,
            source_label=MISSION_BRIEFING_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Mob Verdict — Secret council voting
# ---------------------------------------------------------------------------

def _mob_verdict_state(
    effect: Mapping[str, Any],
    query: Any,
) -> tuple[str, int, int, tuple[str, ...], tuple[tuple[str, str], ...], str | None]:
    caster = effect.get("_caster", effect.get("player"))
    damage_per_vote = effect.get("damage_per_vote", 2)
    draw_per_vote = effect.get("draw_per_vote", 1)
    if (
        effect.get("p2_b2_05_version") != 1
        or type(caster) is not str
        or caster not in query.active_seats
        or type(damage_per_vote) is not int
        or damage_per_vote < 1
        or type(draw_per_vote) is not int
        or draw_per_vote < 1
    ):
        raise SemanticChoiceError("Mob Verdict effect is malformed")
    raw_order = effect.get("_order")
    if raw_order is None:
        order = tuple(query.apnap_order)
    else:
        if (
            not isinstance(raw_order, (list, tuple))
            or any(type(seat) is not str or not seat for seat in raw_order)
            or len(set(raw_order)) != len(raw_order)
        ):
            raise SemanticChoiceError("Mob Verdict voter order is malformed")
        order = tuple(raw_order)
    raw_votes = effect.get("_votes", ())
    if not isinstance(raw_votes, (list, tuple)):
        raise SemanticChoiceError("Mob Verdict votes are malformed")
    votes: list[tuple[str, str]] = []
    seen_voters: set[str] = set()
    for row in raw_votes:
        if (
            not isinstance(row, (list, tuple))
            or len(row) != 2
            or type(row[0]) is not str
            or type(row[1]) is not str
            or row[0] not in order
            or row[1] not in order
            or row[0] == row[1]
            or row[0] in seen_voters
        ):
            raise SemanticChoiceError("Mob Verdict vote record is malformed")
        seen_voters.add(row[0])
        votes.append((row[0], row[1]))
    active = set(query.active_seats)
    next_voter = next((seat for seat in order if seat in active and seat not in seen_voters), None)
    return caster, damage_per_vote, draw_per_vote, order, tuple(votes), next_voter


def _mob_verdict_legal_targets(order: tuple[str, ...], active: set[str], voter: str) -> tuple[str, ...]:
    return tuple(seat for seat in order if seat in active and seat != voter)


def _mob_verdict_resolution_effects(
    *,
    caster: str,
    order: tuple[str, ...],
    votes: tuple[tuple[str, str], ...],
    damage_per_vote: int,
    draw_per_vote: int,
    active: set[str],
) -> tuple[tuple[tuple[str, int], ...], tuple[FrozenMap, ...]]:
    counts_map: dict[str, int] = {seat: 0 for seat in order}
    for _, target in votes:
        counts_map[target] = counts_map.get(target, 0) + 1
    counts = tuple((seat, counts_map[seat]) for seat in order)

    creature_query = ObjectQuerySpec(zones=("battlefield",), types_all=("creature",))
    prepend: list[FrozenMap] = []
    for seat in order:
        if seat == caster or seat not in active:
            continue
        received = counts_map.get(seat, 0)
        if received <= 0:
            continue
        groups = (
            TargetPlayerDamageGroup(
                target=seat,
                schema_version=1,
                allow_controller=False,
            ).to_dict(),
            PermanentDamageGroup(
                query=creature_query,
                controller_relation=PermanentControllerRelation.TARGET_PLAYER,
                target_controller=seat,
            ).to_dict(),
        )
        for _ in range(received):
            prepend.append(
                FrozenMap(
                    {
                        "op": "damage_fixed_set",
                        "source": "$source",
                        "amount": damage_per_vote,
                        "groups": groups,
                    }
                )
            )
    caster_votes = counts_map.get(caster, 0)
    if caster_votes > 0:
        prepend.append(
            FrozenMap(
                {
                    "op": "draw",
                    "player": caster,
                    "count": caster_votes * draw_per_vote,
                }
            )
        )
    return counts, tuple(prepend)


@dataclass(frozen=True, slots=True)
class MobVerdictSecretCouncilChoiceHandler:
    operation: str = MOB_VERDICT_OP
    handler_id: str = MOB_VERDICT_HANDLER_ID
    schema_version: int = 1
    requires_round_responder: bool = True
    rule_references: tuple[str, ...] = ("101.4", "120.1", "120.2", "121.1", "608.2c")
    capability_dependencies: tuple[str, ...] = MOB_VERDICT_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_05_version",
        "player",
        "damage_per_vote",
        "draw_per_vote",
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
        "damage_fixed_set",
        "draw",
    )
    replay_fixture: str = "mob-verdict"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_20",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        caster, damage_per_vote, draw_per_vote, order, votes, next_voter = _mob_verdict_state(
            effect, context.query
        )
        active = set(context.query.active_seats)
        active_order = tuple(seat for seat in order if seat in active)
        if len(active_order) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other player is active to vote for during Mob Verdict.",
                ),
            )
        if next_voter is None:
            counts, prepend = _mob_verdict_resolution_effects(
                caster=caster,
                order=order,
                votes=votes,
                damage_per_vote=damage_per_vote,
                draw_per_vote=draw_per_vote,
                active=active,
            )
            reveal = RecordChoiceIntent(
                actor=caster,
                event_code=MOB_VERDICT_REVEAL_EVENT,
                message=self._reveal_summary(votes),
                details=FrozenMap({"votes": votes, "counts": counts}),
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(reveal,),
                auto_continue=AutoContinue(
                    reason="All secret council votes for Mob Verdict have been revealed.",
                    prepend_effects=prepend,
                ),
            )
        legal_targets = _mob_verdict_legal_targets(order, active, next_voter)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No other player is active to vote for during Mob Verdict.",
                ),
            )
        continuation = FrozenMap(
            {
                "op": MOB_VERDICT_OP,
                "p2_b2_05_version": 1,
                "player": next_voter,
                "damage_per_vote": damage_per_vote,
                "draw_per_vote": draw_per_vote,
                "_caster": caster,
                "_order": order,
                "_votes": votes,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secret council — Secretly vote for another player (you cannot abstain or vote for yourself).",
                choice=ScalarChoice(
                    field_name="voted_player",
                    legal_values=legal_targets,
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
        caster, damage_per_vote, draw_per_vote, order, votes, next_voter = _mob_verdict_state(
            continuation.effect, query
        )
        if next_voter is None:
            raise SemanticChoiceError("All Mob Verdict votes have already been cast")
        if set(response) - {"voted_player", "action_id", "action", "choice_schema"}:
            raise SemanticChoiceError("Unexpected fields in Mob Verdict vote response")
        if response.get("action", "choose") != "choose":
            raise SemanticChoiceError("Players cannot abstain from Mob Verdict")
        voted = response.get("voted_player")
        active = set(query.active_seats)
        legal_targets = _mob_verdict_legal_targets(order, active, next_voter)
        if type(voted) is not str or voted not in legal_targets:
            raise SemanticChoiceError(
                f"Player {next_voter!r} must vote for another active player (got {voted!r})"
            )
        updated_votes = (*votes, (next_voter, voted))
        voted_seats = {seat for seat, _ in updated_votes}
        remaining = next((seat for seat in order if seat in active and seat not in voted_seats), None)
        if remaining is not None:
            next_effect = FrozenMap(
                {
                    "op": MOB_VERDICT_OP,
                    "p2_b2_05_version": 1,
                    "player": remaining,
                    "damage_per_vote": damage_per_vote,
                    "draw_per_vote": draw_per_vote,
                    "_caster": caster,
                    "_order": order,
                    "_votes": updated_votes,
                }
            )
            return SemanticChoiceCompletion(prepend_effects=(next_effect,))
        counts, prepend = _mob_verdict_resolution_effects(
            caster=caster,
            order=order,
            votes=updated_votes,
            damage_per_vote=damage_per_vote,
            draw_per_vote=draw_per_vote,
            active=active,
        )
        reveal = RecordChoiceIntent(
            actor=caster,
            event_code=MOB_VERDICT_REVEAL_EVENT,
            message=self._reveal_summary(updated_votes),
            details=FrozenMap({"votes": updated_votes, "counts": counts}),
        )
        return SemanticChoiceCompletion(
            intents=(reveal,),
            prepend_effects=prepend,
        )

    @staticmethod
    def _reveal_summary(votes: tuple[tuple[str, str], ...]) -> str:
        parts = ", ".join(f"{voter} voted for {target}" for voter, target in votes)
        return f"Mob Verdict votes revealed: {parts}."


# === p2_b5_46_choices ===
def _extract_str_tuple(mapping: Mapping[str, Any], key: str) -> tuple[str, ...]:
    raw = mapping.get(key)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(x) for x in raw if x is not None and str(x))
    return ()


# ---------------------------------------------------------------------------
# 1. Roku's Mastery — X damage to target creature; if X >= 4, scry 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RokusMasteryChoiceHandler:
    operation: str = ROKUS_MASTERY_OP
    handler_id: str = ROKUS_MASTERY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_damage_target_creature_conditional_scry"
    rule_references: tuple[str, ...] = ("107.3a", "115.1", "120.3", "608.2", "701.18")
    capability_dependencies: tuple[str, ...] = (ROKUS_MASTERY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_46_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "x_value",
        "scry_threshold",
        "scry_amount",
        "scry_top_order",
        "scry_bottom_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "scry_threshold",
        "scry_amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.marked_damage",
        "players.zones.library",
    )
    replay_fixture: str = "rokus_mastery_x_damage_conditional_scry"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {ROKUS_MASTERY_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _extract_x_value(effect)
        scry_threshold = int(effect.get("scry_threshold", ROKUS_MASTERY_SCRY_THRESHOLD))
        scry_amount = int(effect.get("scry_amount", ROKUS_MASTERY_SCRY_AMOUNT))
        scry_top = _extract_str_tuple(effect, "scry_top_order")
        scry_bottom = _extract_str_tuple(effect, "scry_bottom_refs")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {ROKUS_MASTERY_NAME}: {target_ref}"
                )
            intent = RokusMasteryIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                x_value=x_value,
                scry_threshold=scry_threshold,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROKUS_MASTERY_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "x_value": x_value,
                        "scry_threshold": scry_threshold,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = RokusMasteryIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                x_value=x_value,
                scry_threshold=scry_threshold,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ROKUS_MASTERY_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                        "x_value": x_value,
                        "scry_threshold": scry_threshold,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature for {ROKUS_MASTERY_NAME} "
                f"(deals {x_value} damage; scry {scry_amount} if X >= {scry_threshold})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": ROKUS_MASTERY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "scry_threshold": scry_threshold,
                    "scry_amount": scry_amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ROKUS_MASTERY_OP,
                    "p2_b5_46_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "x_value": x_value,
                    "scry_threshold": scry_threshold,
                    "scry_amount": scry_amount,
                    "scry_top_order": scry_top,
                    "scry_bottom_refs": scry_bottom,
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
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {ROKUS_MASTERY_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = _extract_x_value(effect)
        scry_threshold = int(effect.get("scry_threshold", ROKUS_MASTERY_SCRY_THRESHOLD))
        scry_amount = int(effect.get("scry_amount", ROKUS_MASTERY_SCRY_AMOUNT))
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {ROKUS_MASTERY_NAME}: {target_ref}"
            )
        scry_top = (
            _extract_str_tuple(response, "scry_top_order")
            if isinstance(response, Mapping) and "scry_top_order" in response
            else _extract_str_tuple(effect, "scry_top_order")
        )
        scry_bottom = (
            _extract_str_tuple(response, "scry_bottom_refs")
            if isinstance(response, Mapping) and "scry_bottom_refs" in response
            else _extract_str_tuple(effect, "scry_bottom_refs")
        )
        intent = RokusMasteryIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            x_value=x_value,
            scry_threshold=scry_threshold,
            scry_amount=scry_amount,
            scry_top_order=scry_top,
            scry_bottom_refs=scry_bottom,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Stand United — +2/+2 until end of turn; if it's an Ally, scry 2
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class StandUnitedChoiceHandler:
    operation: str = STAND_UNITED_OP
    handler_id: str = STAND_UNITED_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_creature_conditional_subtype_scry"
    rule_references: tuple[str, ...] = ("115.1", "608.2", "613.4c", "701.18")
    capability_dependencies: tuple[str, ...] = (STAND_UNITED_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_46_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "power_delta",
        "toughness_delta",
        "subtype",
        "scry_amount",
        "scry_top_order",
        "scry_bottom_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "power_delta",
        "toughness_delta",
        "subtype",
        "scry_amount",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations.pt_modifiers",
        "players.zones.library",
    )
    replay_fixture: str = "stand_united_pump_ally_conditional_scry"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {STAND_UNITED_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        power_delta = int(effect.get("power_delta", STAND_UNITED_POWER_DELTA))
        toughness_delta = int(effect.get("toughness_delta", STAND_UNITED_TOUGHNESS_DELTA))
        subtype = str(effect.get("subtype", STAND_UNITED_SUBTYPE) or STAND_UNITED_SUBTYPE)
        scry_amount = int(effect.get("scry_amount", STAND_UNITED_SCRY_AMOUNT))
        scry_top = _extract_str_tuple(effect, "scry_top_order")
        scry_bottom = _extract_str_tuple(effect, "scry_bottom_refs")
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        if "target_ref" in effect:
            target_ref = _extract_str(effect, "target_ref")
            if target_ref and target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {STAND_UNITED_NAME}: {target_ref}"
                )
            intent = StandUnitedIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                power_delta=power_delta,
                toughness_delta=toughness_delta,
                required_subtype=subtype,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STAND_UNITED_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "power_delta": power_delta,
                        "toughness_delta": toughness_delta,
                        "subtype": subtype,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target_choice",
                    prepend_effects=(),
                ),
            )

        if not legal:
            intent = StandUnitedIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref="",
                power_delta=power_delta,
                toughness_delta=toughness_delta,
                required_subtype=subtype,
                scry_amount=scry_amount,
                scry_top_order=scry_top,
                scry_bottom_refs=scry_bottom,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": STAND_UNITED_OP,
                        "p2_b5_46_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                        "power_delta": power_delta,
                        "toughness_delta": toughness_delta,
                        "subtype": subtype,
                        "scry_amount": scry_amount,
                        "scry_top_order": scry_top,
                        "scry_bottom_refs": scry_bottom,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creature_targets",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose target creature for {STAND_UNITED_NAME} "
                f"(gets +{power_delta}/+{toughness_delta} until end of turn; "
                f"scry {scry_amount} if it's an {subtype.title()})."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                optional=False,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": STAND_UNITED_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "power_delta": power_delta,
                    "toughness_delta": toughness_delta,
                    "subtype": subtype,
                    "scry_amount": scry_amount,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": STAND_UNITED_OP,
                    "p2_b5_46_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "power_delta": power_delta,
                    "toughness_delta": toughness_delta,
                    "subtype": subtype,
                    "scry_amount": scry_amount,
                    "scry_top_order": scry_top,
                    "scry_bottom_refs": scry_bottom,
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
        if effect.get("p2_b5_46_version") != 1:
            raise SemanticChoiceError(f"Unsupported p2_b5_46_version for {STAND_UNITED_NAME}")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        power_delta = int(effect.get("power_delta", STAND_UNITED_POWER_DELTA))
        toughness_delta = int(effect.get("toughness_delta", STAND_UNITED_TOUGHNESS_DELTA))
        subtype = str(effect.get("subtype", STAND_UNITED_SUBTYPE) or STAND_UNITED_SUBTYPE)
        scry_amount = int(effect.get("scry_amount", STAND_UNITED_SCRY_AMOUNT))
        turn_seq = _current_turn_sequence(context)
        legal = legal_creature_targets(context)

        target_ref = _extract_str(response, "target_ref", "selected_refs", "refs")
        if not target_ref or target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal target for {STAND_UNITED_NAME}: {target_ref}"
            )
        scry_top = (
            _extract_str_tuple(response, "scry_top_order")
            if isinstance(response, Mapping) and "scry_top_order" in response
            else _extract_str_tuple(effect, "scry_top_order")
        )
        scry_bottom = (
            _extract_str_tuple(response, "scry_bottom_refs")
            if isinstance(response, Mapping) and "scry_bottom_refs" in response
            else _extract_str_tuple(effect, "scry_bottom_refs")
        )
        intent = StandUnitedIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            power_delta=power_delta,
            toughness_delta=toughness_delta,
            required_subtype=subtype,
            scry_amount=scry_amount,
            scry_top_order=scry_top,
            scry_bottom_refs=scry_bottom,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_46_CHOICE_HANDLERS = (
    RokusMasteryChoiceHandler(),
    StandUnitedChoiceHandler(),
)


# === p2_b7_05_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0] or None
        raise SemanticChoiceError(
            f"Expected at most one ref for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected optional ref for '{field_name}', got {response!r}"
    )


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "mode", "position"):
            if key in response:
                return _extract_scalar_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected scalar value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class AetherGustChoiceHandler:
    handler_id: str = AETHER_GUST_HANDLER_ID
    operation: str = AETHER_GUST_OP
    capability: str = AETHER_GUST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 115.1",
        "CR 400.7",
        "CR 401.2",
        "CR 608.2",
    )
    capability_dependencies: tuple[str, ...] = (AETHER_GUST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_aether_gust_targets(host_or_query, source_ref=source_ref)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_red_or_green_spell_or_permanent"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AETHER_GUST_NAME}: Choose target spell or permanent that's red or green.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield", "stack"),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": AETHER_GUST_NAME,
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
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {AETHER_GUST_NAME}: {target_ref!r}"
            )
        target_card = _card_by_ref(host_or_query, target_ref)
        owner = str(getattr(target_card, "owner", "") or controller)
        follow_up = {
            "op": AETHER_GUST_POSITION_OP,
            "p2_b7_05_version": 1,
            "controller": owner,
            "spell_controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
        }
        return SemanticChoiceCompletion(prepend_effects=(follow_up,))


@dataclass(frozen=True)
class AetherGustPositionChoiceHandler:
    handler_id: str = AETHER_GUST_POSITION_HANDLER_ID
    operation: str = AETHER_GUST_POSITION_OP
    capability: str = AETHER_GUST_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 400.7",
        "CR 401.2",
        "CR 608.2b",
    )
    capability_dependencies: tuple[str, ...] = (AETHER_GUST_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        owner = str(effect.get("controller") or getattr(item, "controller", "") or "")
        spell_controller = str(effect.get("spell_controller") or owner)
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        target_card = _card_by_ref(host_or_query, target_ref)
        if not _is_legal_aether_gust_card(host_or_query, target_card, source_ref=source_ref):
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_no_longer_legal"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{AETHER_GUST_NAME}: Put {target_ref} on the top or bottom of your library.",
            choice=ScalarChoice(
                field_name="position",
                legal_values=AETHER_GUST_POSITIONS,
            ),
            public_context=FrozenMap(
                {
                    "card_name": AETHER_GUST_NAME,
                    "capability": self.capability,
                    "controller": owner,
                    "spell_controller": spell_controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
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
        owner = str(effect.get("controller") or getattr(item, "controller", "") or "")
        spell_controller = str(effect.get("spell_controller") or owner)
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        position = _extract_scalar_value(response, "position")
        if position not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal library position for {AETHER_GUST_NAME}: {position!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                AetherGustIntent(
                    controller=spell_controller,
                    owner=owner,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    position=position,
                ),
            ),
        )


@dataclass(frozen=True)
class MastermindsAcquisitionChoiceHandler:
    handler_id: str = MASTERMINDS_ACQUISITION_HANDLER_ID
    operation: str = MASTERMINDS_ACQUISITION_OP
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 108.5",
        "CR 400.11",
        "CR 608.2c",
        "CR 700.2",
        "CR 701.20",
        "CR 701.23",
    )
    capability_dependencies: tuple[str, ...] = (MASTERMINDS_ACQUISITION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        request = SemanticChoiceRequest(
            prompt=(
                f"{MASTERMINDS_ACQUISITION_NAME}: Choose one — "
                "search_library (Search your library for a card, put it into your hand, then shuffle) or "
                "outside_the_game (Put a card you own from outside the game into your hand)."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=MASTERMINDS_ACQUISITION_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTERMINDS_ACQUISITION_NAME,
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
        mode = _extract_scalar_value(response, "mode")
        if mode not in request.choice.legal_values:
            raise SemanticChoiceError(
                f"Illegal mode for {MASTERMINDS_ACQUISITION_NAME}: {mode!r}"
            )
        follow_up_op = (
            MASTERMINDS_ACQUISITION_SEARCH_OP
            if mode == "search_library"
            else MASTERMINDS_ACQUISITION_WISH_OP
        )
        follow_up = {
            "op": follow_up_op,
            "p2_b7_05_version": 1,
            "controller": controller,
            "source_ref": source_ref,
        }
        return SemanticChoiceCompletion(prepend_effects=(follow_up,))


@dataclass(frozen=True)
class MastermindsAcquisitionSearchChoiceHandler:
    handler_id: str = MASTERMINDS_ACQUISITION_SEARCH_HANDLER_ID
    operation: str = MASTERMINDS_ACQUISITION_SEARCH_OP
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 701.20",
        "CR 701.23",
        "CR 701.23b",
    )
    capability_dependencies: tuple[str, ...] = (MASTERMINDS_ACQUISITION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_masterminds_library_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="library_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MastermindsAcquisitionSearchIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_ref=None,
                        shuffle=True,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MASTERMINDS_ACQUISITION_NAME}: Search your library for a card to put into your hand (you may fail to find).",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("library",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTERMINDS_ACQUISITION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": "search_library",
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
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal library card for {MASTERMINDS_ACQUISITION_NAME}: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MastermindsAcquisitionSearchIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_ref=chosen_ref,
                    shuffle=True,
                ),
            ),
        )


@dataclass(frozen=True)
class MastermindsAcquisitionWishChoiceHandler:
    handler_id: str = MASTERMINDS_ACQUISITION_WISH_HANDLER_ID
    operation: str = MASTERMINDS_ACQUISITION_WISH_OP
    capability: str = MASTERMINDS_ACQUISITION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 108.5",
        "CR 309.2d",
        "CR 400.11",
    )
    capability_dependencies: tuple[str, ...] = (MASTERMINDS_ACQUISITION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        legal_refs = legal_masterminds_outside_cards(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_card_owned_outside_the_game"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    MastermindsAcquisitionWishIntent(
                        controller=controller,
                        source_ref=source_ref,
                        chosen_ref=None,
                    ),
                ),
            )
        request = SemanticChoiceRequest(
            prompt=f"{MASTERMINDS_ACQUISITION_NAME}: Choose a card you own from outside the game to put into your hand.",
            choice=ObjectChoice(
                field_name="chosen_ref",
                zones=("outside",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASTERMINDS_ACQUISITION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": "outside_the_game",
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
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal outside-the-game card for {MASTERMINDS_ACQUISITION_NAME}: {chosen_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MastermindsAcquisitionWishIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_ref=chosen_ref,
                ),
            ),
        )


P2_B7_05_CHOICE_HANDLERS = (
    AetherGustChoiceHandler(),
    AetherGustPositionChoiceHandler(),
    MastermindsAcquisitionChoiceHandler(),
    MastermindsAcquisitionSearchChoiceHandler(),
    MastermindsAcquisitionWishChoiceHandler(),
)


__all__ = [
    "MissionBriefingChoiceHandler",
    "MobVerdictSecretCouncilChoiceHandler",
]
