"""Consolidated P2 Stage B choices module: reanimate_graveyard_03_choices.

Bundles: p2_b3_18_choices, p2_b4_05_choices, p2_b4_09_choices, p2_b7_30_choices, p2_b7_32_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.reanimate_graveyard_01_runtime import (
    TRAP_TRESPASSERS_DEPS,
    TRAP_TRESPASSERS_NAME,
    TRAP_TRESPASSERS_OP,
    TRAP_TRESPASSERS_VOTE_HANDLER_ID,
    TrapTrespassersRecordVoteIntent,
    TrapTrespassersRevealAndApplyIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.reanimate_graveyard_sinister_sudden_runtime import (
    SINISTER_WALTZ_CAPABILITY,
    SINISTER_WALTZ_HANDLER_ID,
    SINISTER_WALTZ_NAME,
    SINISTER_WALTZ_OP,
    SUDDEN_SALVATION_CAPABILITY,
    SUDDEN_SALVATION_HANDLER_ID,
    SUDDEN_SALVATION_NAME,
    SUDDEN_SALVATION_OP,
    SinisterWaltzIntent,
    SuddenSalvationIntent,
    sinister_waltz_legal_refs,
    sudden_salvation_legal_refs,
)
from ..semantic_runtime.reanimate_graveyard_ghouls_hour_runtime import (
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
from ..semantic_runtime.reanimate_graveyard_thassa_growth_runtime import (
    GROWTH_CYCLE_CAPABILITY,
    GROWTH_CYCLE_HANDLER_ID,
    GROWTH_CYCLE_NAME,
    GROWTH_CYCLE_OP,
    THASSAS_INTERVENTION_CAPABILITY,
    THASSAS_INTERVENTION_HANDLER_ID,
    THASSAS_INTERVENTION_MAX_TO_HAND,
    THASSAS_INTERVENTION_MODE_COUNTER,
    THASSAS_INTERVENTION_MODE_LOOK,
    THASSAS_INTERVENTION_NAME,
    THASSAS_INTERVENTION_OP,
    GrowthCyclePumpIntent,
    ThassasInterventionCounterIntent,
    ThassasInterventionLookIntent,
    _can_pay_generic_mana,
    _find_stack_item,
    _is_spell_stack_item,
    _resolve_mode,
    _resolve_target_ref,
    _resolve_x_value,
    _top_library_refs,
)
from ..semantic_runtime.reanimate_graveyard_03_runtime import (
    ENGULF_THE_SHORE_CAPABILITY,
    ENGULF_THE_SHORE_HANDLER_ID,
    ENGULF_THE_SHORE_NAME,
    ENGULF_THE_SHORE_OP,
    GRUESOME_MENAGERIE_CAPABILITY,
    GRUESOME_MENAGERIE_HANDLER_ID,
    GRUESOME_MENAGERIE_MANA_VALUES,
    GRUESOME_MENAGERIE_NAME,
    GRUESOME_MENAGERIE_OP,
    EngulfTheShoreIntent,
    GruesomeMenagerieIntent,
    gruesome_menagerie_candidates,
)


# === p2_b3_18_choices ===
def _eligible_opponent_creatures(query: Any, controller: str) -> FrozenMap[str, str]:
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if getattr(row, "phased_out", False):
            continue
        if getattr(row, "controller", None) == controller:
            continue
        types = {str(t).casefold() for t in (getattr(row, "types", None) or ())}
        if "creature" in types:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(dict(sorted(rows.items())))


def _extract_voted_ref(response: Mapping[str, Any]) -> str:
    raw = response.get("creature")
    if isinstance(raw, (list, tuple)):
        if len(raw) != 1 or type(raw[0]) is not str or not raw[0]:
            raise SemanticChoiceError("Secret council vote must select exactly one creature ref")
        return raw[0]
    if type(raw) is str and raw:
        return raw
    raise SemanticChoiceError("Secret council vote must select a creature ref")


@dataclass(frozen=True, slots=True)
class TrapTheTrespassersVoteChoiceHandler:
    requires_round_responder: bool = True
    operation: str = TRAP_TRESPASSERS_OP
    handler_id: str = TRAP_TRESPASSERS_VOTE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("608.2", "701.38", "122.1d")
    capability_dependencies: tuple[str, ...] = TRAP_TRESPASSERS_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b3_18_version",
        "controller",
        "player",
        "_order",
        "_index",
        "_ballot_id",
        "_candidates",
        "_stack_ref",
    )
    private_data: tuple[str, ...] = ("unrevealed secret council ballots",)
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema")
    mutation_path: tuple[str, ...] = (
        "TrapTrespassersRecordVoteIntent",
        "TrapTrespassersRevealAndApplyIntent",
    )
    replay_fixture: str = "trap-the-trespassers-secret-council"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_78",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("op") != self.operation or effect.get("p2_b3_18_version") != 1:
            raise SemanticChoiceError("Trap the Trespassers secret council effect is malformed")

        controller = effect.get("controller")
        if type(controller) is not str or not controller:
            controller = context.stack_controller
        if controller != context.stack_controller or controller not in context.query.active_seats:
            raise SemanticChoiceError("Trap the Trespassers requires the active spell controller")

        raw_order = effect.get("_order")
        if raw_order is None:
            order = tuple(context.query.apnap_order)
            index = 0
            ballot_id = f"trap:{context.stack_ref}"
            candidates = _eligible_opponent_creatures(context.query, controller)
        else:
            if not isinstance(raw_order, (list, tuple)) or not raw_order:
                raise SemanticChoiceError("Invalid APNAP voter order in secret council continuation")
            order = tuple(str(seat) for seat in raw_order)
            raw_index = effect.get("_index", 0)
            if isinstance(raw_index, bool) or not isinstance(raw_index, int) or not (0 <= raw_index < len(order)):
                raise SemanticChoiceError("Invalid voter index in secret council continuation")
            index = raw_index
            raw_ballot_id = effect.get("_ballot_id")
            if type(raw_ballot_id) is not str or not raw_ballot_id:
                raise SemanticChoiceError("Missing ballot_id in secret council continuation")
            ballot_id = raw_ballot_id
            raw_candidates = effect.get("_candidates")
            if not isinstance(raw_candidates, Mapping):
                raise SemanticChoiceError("Missing candidate map in secret council continuation")
            candidates = FrozenMap(dict(sorted((str(k), str(v)) for k, v in raw_candidates.items())))

        if not order or set(order) != set(context.query.active_seats):
            raise SemanticChoiceError("Secret council requires current APNAP order")

        cont = FrozenMap({
            "op": self.operation,
            "p2_b3_18_version": 1,
            "controller": controller,
            "player": order[index],
            "_order": order,
            "_index": index,
            "_ballot_id": ballot_id,
            "_candidates": candidates,
            "_stack_ref": context.stack_ref,
        })

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=cont,
                auto_continue=AutoContinue(
                    reason="No creatures controlled by opponents; no secret council votes cast."
                ),
            )

        voter = order[index]
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Secretly vote for a creature the spell's controller doesn't control.",
                choice=ObjectChoice(
                    "creature",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                ),
                public_context=FrozenMap({
                    "stack": context.stack_ref,
                    "secret_council": True,
                    "voter": voter,
                    "votes_cast": index,
                    "total_voters": len(order),
                }),
            ),
            continuation_effect=cont,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = effect.get("controller")
        voter = effect.get("player")
        raw_order = effect.get("_order")
        index = effect.get("_index")
        ballot_id = effect.get("_ballot_id")
        candidates = effect.get("_candidates")
        stack_ref = effect.get("_stack_ref")

        if (
            effect.get("op") != self.operation
            or effect.get("p2_b3_18_version") != 1
            or type(controller) is not str
            or controller != continuation.semantic_frame.controller
            or type(voter) is not str
            or stack_ref != continuation.stack_ref
            or not isinstance(raw_order, (list, tuple))
            or not raw_order
            or isinstance(index, bool)
            or not isinstance(index, int)
            or not (0 <= index < len(raw_order))
            or raw_order[index] != voter
            or type(ballot_id) is not str
            or not ballot_id
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Trap the Trespassers secret council continuation is invalid")

        order = tuple(str(seat) for seat in raw_order)
        voted_ref = _extract_voted_ref(response)
        if voted_ref not in candidates:
            raise SemanticChoiceError(f"Voted creature {voted_ref!r} is not a legal candidate")
        expected_lid = str(candidates[voted_ref])

        record_intent = TrapTrespassersRecordVoteIntent(
            actor=controller,
            stack_ref=str(stack_ref),
            ballot_id=ballot_id,
            voter=voter,
            voted_ref=voted_ref,
            expected_logical_id=expected_lid,
        )

        next_index = index + 1
        if next_index < len(order):
            next_effect = FrozenMap({
                "op": self.operation,
                "p2_b3_18_version": 1,
                "controller": controller,
                "player": order[next_index],
                "_order": order,
                "_index": next_index,
                "_ballot_id": ballot_id,
                "_candidates": FrozenMap(dict(sorted((str(k), str(v)) for k, v in candidates.items()))),
                "_stack_ref": stack_ref,
            })
            return SemanticChoiceCompletion(
                intents=(record_intent,),
                prepend_effects=(next_effect,),
            )

        reason = getattr(continuation.semantic_frame, "label", None) or TRAP_TRESPASSERS_NAME
        reveal_intent = TrapTrespassersRevealAndApplyIntent(
            actor=controller,
            stack_ref=str(stack_ref),
            ballot_id=ballot_id,
            order=order,
            candidates=tuple(sorted((str(k), str(v)) for k, v in candidates.items())),
            reason=str(reason),
        )
        return SemanticChoiceCompletion(
            intents=(record_intent, reveal_intent),
        )


P2_B3_18_CHOICE_HANDLERS = (TrapTheTrespassersVoteChoiceHandler(),)


# === p2_b4_05_choices ===
def _normalize_target_refs(raw: Any, *, field_name: str, minimum: int, maximum: int) -> tuple[str, ...]:
    if raw is None:
        refs: tuple[str, ...] = ()
    elif isinstance(raw, str):
        refs = (raw,) if raw else ()
    elif isinstance(raw, (list, tuple)):
        if any(type(r) is not str or not r for r in raw):
            raise SemanticChoiceError(f"{field_name} entries must be nonempty strings")
        refs = tuple(raw)
    else:
        raise SemanticChoiceError(f"{field_name} must be a sequence of object refs")

    if len(set(refs)) != len(refs):
        raise SemanticChoiceError(f"{field_name} targets must be distinct")
    if len(refs) < minimum or len(refs) > maximum:
        raise SemanticChoiceError(
            f"{field_name} requires between {minimum} and {maximum} targets, got {len(refs)}"
        )
    return refs


# ---------------------------------------------------------------------------
# 1. Sinister Waltz
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SinisterWaltzChoiceHandler:
    operation: str = SINISTER_WALTZ_OP
    handler_id: str = SINISTER_WALTZ_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.graveyard_random_reanimate_bottom"
    rule_references: tuple[str, ...] = ("115.1a", "608.2b", "701.17")
    capability_dependencies: tuple[str, ...] = (SINISTER_WALTZ_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_05_version",
        "_actor",
        "_source_ref",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_targets")
    mutation_path: tuple[str, ...] = ("zone",)
    replay_fixture: str = "sinister-waltz"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_125",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_05_version") != 1:
            raise SemanticChoiceError("Sinister Waltz effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sinister Waltz requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Sinister Waltz requires a valid source_ref")

        legal_targets = sinister_waltz_legal_refs(context, actor)
        if len(legal_targets) < 3:
            # Cannot legally choose three targets; no-op auto-continue.
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="sinister_waltz_insufficient_targets"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_targets": legal_targets,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SINISTER_WALTZ_NAME}: Choose three target creature cards in your "
                    "graveyard."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=legal_targets,
                    zones=("graveyard",),
                    visibility="public",
                    minimum=3,
                    maximum=3,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SINISTER_WALTZ_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal_targets,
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
        if "target_refs" not in response:
            raise SemanticChoiceError("Sinister Waltz requires 'target_refs'")
        refs = _normalize_target_refs(
            response["target_refs"],
            field_name="target_refs",
            minimum=3,
            maximum=3,
        )
        legal = tuple(continuation.get("_legal_targets", ()))
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not legal for {SINISTER_WALTZ_NAME}"
                )

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        intent = SinisterWaltzIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Sudden Salvation
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SuddenSalvationChoiceHandler:
    operation: str = SUDDEN_SALVATION_OP
    handler_id: str = SUDDEN_SALVATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.graveyard_return_tapped_draw_per_opponent"
    rule_references: tuple[str, ...] = ("115.1a", "121.1", "400.7", "608.2b")
    capability_dependencies: tuple[str, ...] = (SUDDEN_SALVATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_05_version",
        "_actor",
        "_source_ref",
        "_legal_targets",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_targets")
    mutation_path: tuple[str, ...] = ("zone", "draw")
    replay_fixture: str = "sudden-salvation"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_125",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_05_version") != 1:
            raise SemanticChoiceError("Sudden Salvation effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Sudden Salvation requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Sudden Salvation requires a valid source_ref")

        legal_targets = sudden_salvation_legal_refs(context)
        if not legal_targets:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="sudden_salvation_no_legal_targets"),
            )

        max_targets = min(3, len(legal_targets))
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_targets": legal_targets,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SUDDEN_SALVATION_NAME}: Choose up to three target permanent cards in "
                    "graveyards that were put there from the battlefield this turn."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=legal_targets,
                    zones=("graveyard",),
                    visibility="public",
                    minimum=0,
                    maximum=max_targets,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SUDDEN_SALVATION_NAME,
                        "source_ref": source_ref,
                        "legal_targets": legal_targets,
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
        raw = response.get("target_refs", ())
        legal = tuple(continuation.get("_legal_targets", ()))
        max_targets = min(3, len(legal))
        refs = _normalize_target_refs(
            raw,
            field_name="target_refs",
            minimum=0,
            maximum=max_targets,
        )
        for ref in refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not legal for {SUDDEN_SALVATION_NAME}"
                )

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        intent = SuddenSalvationIntent(
            actor=actor,
            source_ref=source_ref,
            target_refs=refs,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B4_05_CHOICE_HANDLERS = (
    SinisterWaltzChoiceHandler(),
    SuddenSalvationChoiceHandler(),
)


# === p2_b4_09_choices ===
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


# === p2_b7_30_choices ===
def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


def _extract_bool(response: Any, field_name: str) -> bool:
    if isinstance(response, bool):
        return response
    if isinstance(response, str):
        norm = response.strip().lower()
        if norm in ("pay", "yes", "true", "1"):
            return True
        if norm in ("decline", "no", "false", "0"):
            return False
    if isinstance(response, Mapping):
        for key in (field_name, "value", "choice", "selected"):
            if key in response:
                return _extract_bool(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected pay/decline choice for '{field_name}', got {response!r}"
    )


class ThassasInterventionChoiceHandler:
    handler_id: str = THASSAS_INTERVENTION_HANDLER_ID
    operation: str = THASSAS_INTERVENTION_OP
    capability: str = THASSAS_INTERVENTION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.3a",
        "CR 118.12",
        "CR 401.3",
        "CR 608.2",
        "CR 700.2",
        "CR 701.6a",
    )
    capability_dependencies: tuple[str, ...] = (THASSAS_INTERVENTION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_mode(effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["x_value"] = x_value
        cont["mode"] = mode

        if mode == THASSAS_INTERVENTION_MODE_COUNTER:
            target_ref = _resolve_target_ref(effect, item)
            cont["target_ref"] = target_ref
            _idx, target_item = _find_stack_item(host_or_query, target_ref)
            if target_item is None or not _is_spell_stack_item(target_item):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="target_spell_missing"),
                    continuation_effect=FrozenMap(cont),
                )
            tax = max(0, 2 * x_value)
            target_controller = str(getattr(target_item, "controller", "") or "")
            cont["tax"] = tax
            cont["target_controller"] = target_controller
            if tax == 0:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="tax_is_zero"),
                    continuation_effect=FrozenMap(cont),
                )
            if not _can_pay_generic_mana(host_or_query, target_controller, tax):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="cannot_pay_tax"),
                    continuation_effect=FrozenMap(cont),
                )
            request = SemanticChoiceRequest(
                prompt=(
                    f"{THASSAS_INTERVENTION_NAME}: {target_controller} may pay "
                    f"{{{tax}}} to keep target spell from being countered."
                ),
                choice=ScalarChoice(
                    field_name="pay_tax",
                    legal_values=("pay", "decline"),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": THASSAS_INTERVENTION_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "target_controller": target_controller,
                        "target_ref": target_ref,
                        "source_ref": source_ref,
                        "mode": mode,
                        "x_value": x_value,
                        "tax": tax,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        # Look mode: top X cards of controller's library.
        looked_refs = _top_library_refs(host_or_query, controller, x_value)
        cont["looked_refs"] = looked_refs
        if not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_cards_to_look_at"),
                continuation_effect=FrozenMap(cont),
            )
        max_take = min(THASSAS_INTERVENTION_MAX_TO_HAND, len(looked_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{THASSAS_INTERVENTION_NAME}: look at the top {len(looked_refs)} "
                f"card(s) and choose up to {max_take} to put into your hand."
            ),
            choice=ObjectChoice(
                field_name="hand_refs",
                zones=("library",),
                legal_refs=looked_refs,
                minimum=0,
                maximum=max_take,
            ),
            public_context=FrozenMap(
                {
                    "card_name": THASSAS_INTERVENTION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "mode": mode,
                    "x_value": x_value,
                    "max_to_hand": max_take,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        x_value = _resolve_x_value(effect, item)
        mode = _resolve_mode(effect, item)

        if mode == THASSAS_INTERVENTION_MODE_COUNTER:
            target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
            if response is None:
                tax = max(0, 2 * x_value)
                pay_tax = tax == 0
            else:
                pay_tax = _extract_bool(response, "pay_tax")
            intent = ThassasInterventionCounterIntent(
                controller=controller,
                source_ref=source_ref,
                source_object_id=source_object_id,
                target_ref=target_ref,
                x_value=x_value,
                pay_tax=pay_tax,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        looked_refs = tuple(effect.get("looked_refs") or _top_library_refs(host_or_query, controller, x_value))
        hand_refs = _extract_ref_tuple(response, "hand_refs")
        if len(hand_refs) > THASSAS_INTERVENTION_MAX_TO_HAND:
            raise SemanticChoiceError(
                f"{THASSAS_INTERVENTION_NAME} allows putting at most "
                f"{THASSAS_INTERVENTION_MAX_TO_HAND} cards into hand, got {len(hand_refs)}"
            )
        looked_set = set(looked_refs)
        for ref in hand_refs:
            if ref not in looked_set:
                raise SemanticChoiceError(
                    f"Card ref '{ref}' is not among the looked cards for {THASSAS_INTERVENTION_NAME}"
                )
        intent_look = ThassasInterventionLookIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            x_value=x_value,
            looked_refs=looked_refs,
            hand_refs=hand_refs,
        )
        return SemanticChoiceCompletion(intents=(intent_look,))


class GrowthCycleChoiceHandler:
    handler_id: str = GROWTH_CYCLE_HANDLER_ID
    operation: str = GROWTH_CYCLE_OP
    capability: str = GROWTH_CYCLE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 608.2", "CR 611.2", "CR 613.4c")
    capability_dependencies: tuple[str, ...] = (GROWTH_CYCLE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = _resolve_target_ref(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        if source_object_id:
            cont["source_object_id"] = source_object_id
        cont["target_ref"] = target_ref
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="resolve_growth_cycle_pump"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        target_ref = str(effect.get("target_ref") or _resolve_target_ref(effect, item))
        intent = GrowthCyclePumpIntent(
            controller=controller,
            source_ref=source_ref,
            source_object_id=source_object_id,
            target_ref=target_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B7_30_CHOICE_HANDLERS: tuple[Any, ...] = (
    ThassasInterventionChoiceHandler(),
    GrowthCycleChoiceHandler(),
)


# === p2_b7_32_choices ===
def _extract_selected_ref(response: Any) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in ("selected_ref", "ref", "value", "choice"):
            if key in response:
                return _extract_selected_ref(response[key])
        for key in ("selected_refs", "refs", "values"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and len(val) == 1 and isinstance(val[0], str):
                return val[0]
    raise SemanticChoiceError(
        f"Expected single creature card ref for '{GRUESOME_MENAGERIE_NAME}', got {response!r}"
    )


def _normalize_chosen_refs(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, tuple):
        return tuple(str(r) for r in raw if r)
    if isinstance(raw, (list, set, frozenset)):
        return tuple(str(r) for r in raw if r)
    return ()


@dataclass(frozen=True)
class GruesomeMenagerieChoiceHandler:
    handler_id: str = GRUESOME_MENAGERIE_HANDLER_ID
    operation: str = GRUESOME_MENAGERIE_OP
    capability: str = GRUESOME_MENAGERIE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 202.3",
        "CR 400.7",
        "CR 608.2",
        "CR 610.3",
    )
    capability_dependencies: tuple[str, ...] = (GRUESOME_MENAGERIE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        chosen_refs = _normalize_chosen_refs(effect.get("chosen_refs"))
        mv_step = int(effect.get("mv_step", 1) or 1)

        max_mv = GRUESOME_MENAGERIE_MANA_VALUES[-1]
        while mv_step <= max_mv:
            legal_refs = gruesome_menagerie_candidates(
                host_or_query,
                controller,
                mv_step,
                excluded_refs=chosen_refs,
            )
            if legal_refs:
                continuation = dict(effect)
                continuation["controller"] = controller
                continuation["source_ref"] = source_ref
                continuation["mv_step"] = mv_step
                continuation["chosen_refs"] = chosen_refs
                continuation["legal_refs"] = legal_refs

                request = SemanticChoiceRequest(
                    prompt=(
                        f"{GRUESOME_MENAGERIE_NAME}: Choose a creature card with mana value "
                        f"{mv_step} in your graveyard."
                    ),
                    choice=ObjectChoice(
                        field_name="selected_ref",
                        legal_refs=legal_refs,
                        zones=("graveyard",),
                        minimum=1,
                        maximum=min(1, len(legal_refs)),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": GRUESOME_MENAGERIE_NAME,
                            "capability": self.capability,
                            "controller": controller,
                            "source_ref": source_ref,
                            "mana_value": mv_step,
                            "chosen_refs": chosen_refs,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(continuation),
                )
            mv_step += 1

        reason = (
            "gruesome_menagerie_return_chosen"
            if chosen_refs
            else "gruesome_menagerie_no_eligible_creatures"
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason=reason),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                GruesomeMenagerieIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_refs=chosen_refs,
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
        mv_step = int(effect.get("mv_step", 1) or 1)
        chosen_refs = _normalize_chosen_refs(effect.get("chosen_refs"))
        legal_refs = tuple(effect.get("legal_refs") or getattr(request.choice, "legal_refs", ()))

        selected_ref = _extract_selected_ref(response)
        if selected_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature card selection {selected_ref!r} for {GRUESOME_MENAGERIE_NAME} "
                f"(mana value {mv_step})"
            )

        updated_chosen = chosen_refs + (selected_ref,)
        max_mv = GRUESOME_MENAGERIE_MANA_VALUES[-1]
        if mv_step < max_mv:
            next_effect = dict(effect)
            next_effect["controller"] = controller
            next_effect["source_ref"] = source_ref
            next_effect["mv_step"] = mv_step + 1
            next_effect["chosen_refs"] = updated_chosen
            next_effect.pop("legal_refs", None)
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                GruesomeMenagerieIntent(
                    controller=controller,
                    source_ref=source_ref,
                    chosen_refs=updated_chosen,
                ),
            ),
        )


@dataclass(frozen=True)
class EngulfTheShoreChoiceHandler:
    handler_id: str = ENGULF_THE_SHORE_HANDLER_ID
    operation: str = ENGULF_THE_SHORE_OP
    capability: str = ENGULF_THE_SHORE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 305.6",
        "CR 400.7",
        "CR 608.2",
        "CR 701.1",
    )
    capability_dependencies: tuple[str, ...] = (ENGULF_THE_SHORE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="engulf_the_shore_bounce_creatures"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                EngulfTheShoreIntent(
                    controller=controller,
                    source_ref=source_ref,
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
        raise SemanticChoiceError(
            f"{ENGULF_THE_SHORE_NAME} has no interactive choice to complete"
        )


P2_B7_32_CHOICE_HANDLERS = (
    GruesomeMenagerieChoiceHandler(),
    EngulfTheShoreChoiceHandler(),
)


__all__ = [
    "P2_B3_18_CHOICE_HANDLERS",
    "TrapTheTrespassersVoteChoiceHandler",
]
