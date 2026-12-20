"""Consolidated P2 Stage B choices module: p2_damage_removal_12_choices.

Bundles: p2_b4_14_choices, p2_b4_43_choices, p2_b7_08_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_damage_removal_05_runtime import (
    GRAVE_ENDEAVOR_CAPABILITY,
    GRAVE_ENDEAVOR_HANDLER_ID,
    GRAVE_ENDEAVOR_NAME,
    GRAVE_ENDEAVOR_OP,
    GRAVE_ENDEAVOR_RETURN_HANDLER_ID,
    GRAVE_ENDEAVOR_RETURN_OP,
    HELLISH_REBUKE_CAPABILITY,
    HELLISH_REBUKE_HANDLER_ID,
    HELLISH_REBUKE_NAME,
    HELLISH_REBUKE_OP,
    HELLISH_REBUKE_TRIGGER_HANDLER_ID,
    HELLISH_REBUKE_TRIGGER_OP,
    GraveEndeavorResolveIntent,
    HellishRebukeIntent,
    HellishRebukeTriggerIntent,
    roll_two_d10,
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
from ..semantic_runtime.context import SemanticNodeError
from ..semantic_runtime.p2_damage_removal_02_runtime import (
    REVERSE_THE_SANDS_CAPABILITY,
    REVERSE_THE_SANDS_HANDLER_ID,
    REVERSE_THE_SANDS_NAME,
    REVERSE_THE_SANDS_OP,
    WHIMS_OF_THE_FATES_CAPABILITY,
    WHIMS_OF_THE_FATES_HANDLER_ID,
    WHIMS_OF_THE_FATES_NAME,
    WHIMS_OF_THE_FATES_OP,
    ReverseTheSandsIntent,
    WhimsOfTheFatesIntent,
    _current_turn_sequence,
    _in_game_seats,
    battlefield_permanents_controlled_by,
    normalize_life_redistribution,
    normalize_three_piles,
    resolve_whims_player_order,
)
from .model import (
    AutoContinue,
    DecisionMapChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.p2_damage_removal_09_runtime import (
    CLOSING_STATEMENT_CAPABILITY,
    CLOSING_STATEMENT_HANDLER_ID,
    CLOSING_STATEMENT_NAME,
    CLOSING_STATEMENT_OP,
    CONTACT_OTHER_PLANE_CAPABILITY,
    CONTACT_OTHER_PLANE_HANDLER_ID,
    CONTACT_OTHER_PLANE_NAME,
    CONTACT_OTHER_PLANE_OP,
    ClosingStatementResolveIntent,
    ContactOtherPlaneResolveIntent,
    _legal_closing_statement_counter_refs,
    _legal_closing_statement_destroy_refs,
    _library_top_refs,
    _roll_contact_other_plane_d20,
    contact_other_plane_outcome_for_roll,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .p2_choice_helpers_1 import shared_extract_single_ref_da9b516e as _extract_single_ref


# === p2_b4_14_choices ===
def _extract_selected_ref(response: Mapping[str, Any], field_name: str) -> str | None:
    value = response.get(field_name)
    if isinstance(value, str) and value:
        return value
    if isinstance(value, (list, tuple)) and len(value) == 1 and isinstance(value[0], str) and value[0]:
        return value[0]
    return None


def _graveyard_creatures(query: Any, actor: str) -> dict[str, str]:
    """Return ``{ref: object_id}`` for creature cards in ``actor``'s graveyard."""
    candidates: dict[str, str] = {}
    state = getattr(query, "state", None)
    if state is None:
        return candidates
    player = state.players.get(actor)
    if player is None:
        return candidates
    for oid in player.zones.get("graveyard", ()):
        card = state.cards.get(oid)
        if card is None or getattr(card, "zone", None) != "graveyard":
            continue
        if getattr(card, "owner", None) != actor:
            continue
        tl = getattr(card, "type_line", None)
        if not isinstance(tl, str) or not tl.strip():
            ann = getattr(card, "annotations", None)
            if isinstance(ann, Mapping):
                tl = ann.get("type_line", "")
        if not isinstance(tl, str) or not tl.strip():
            db = getattr(query, "db", None)
            if db is not None and getattr(card, "oracle_id", None):
                try:
                    rec = db.by_oracle_id(card.oracle_id)
                    if rec is not None and getattr(rec, "type_line", None):
                        tl = str(rec.type_line)
                except Exception:
                    tl = ""
        if not tl:
            continue
        types, _, _ = type_parts(tl)
        if "creature" in types:
            ref = getattr(card, "ref", None)
            if isinstance(ref, str) and ref:
                candidates[ref] = str(card.object_id)
    return candidates


def _read_seed_and_seq(context: Any, actor: str) -> tuple[Any, int]:
    query = getattr(context, "query", None)
    state = getattr(query, "state", None)
    if state is None:
        state = getattr(context, "state", None)
    seed: Any = 0
    roll_seq = 1
    if state is not None:
        config = getattr(state, "config", None)
        if config is not None and hasattr(config, "seed"):
            seed = config.seed
        player = state.players.get(actor)
        if player is not None:
            roll_seq = int(player.stats.get("die_rolls", 0)) + 1
    return seed, roll_seq


@dataclass(frozen=True, slots=True)
class GraveEndeavorChoiceHandler:
    operation: str = GRAVE_ENDEAVOR_OP
    handler_id: str = GRAVE_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d10_reanimate_drain"
    rule_references: tuple[str, ...] = ("706.2", "122.1a", "119.3")
    capability_dependencies: tuple[str, ...] = (GRAVE_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_14_version",
        "_actor",
        "_source_ref",
        "_rolls",
        "_roll_seq",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "rolls")
    mutation_path: tuple[str, ...] = ("annotations", "zones", "life")
    replay_fixture: str = "grave-endeavor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_134",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_14_version") != 1:
            raise SemanticChoiceError("Grave Endeavor effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Grave Endeavor requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""

        seed, roll_seq = _read_seed_and_seq(context, actor)
        r1, r2 = roll_two_d10(seed, actor, roll_seq)
        rolls = (r1, r2)

        if r1 == r2:
            next_effect = FrozenMap(
                {
                    "op": GRAVE_ENDEAVOR_RETURN_OP,
                    "p2_b4_14_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_rolls": list(rolls),
                    "_roll_seq": roll_seq,
                    "_chosen_result": r1,
                    "_other_result": r2,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                auto_continue=AutoContinue(
                    reason=f"{GRAVE_ENDEAVOR_NAME}: both d10 rolled {r1}",
                    prepend_effects=(next_effect,),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GRAVE_ENDEAVOR_NAME} — You rolled {r1} and {r2}. "
                    "Choose one result for the +1/+1 counters (the other result is X life swing)."
                ),
                choice=ScalarChoice(
                    field_name="result",
                    legal_values=(r1, r2),
                ),
                public_context=FrozenMap(
                    {
                        "source": GRAVE_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "rolls": [r1, r2],
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": GRAVE_ENDEAVOR_OP,
                    "p2_b4_14_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_rolls": list(rolls),
                    "_roll_seq": roll_seq,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref", "")
        rolls = effect.get("_rolls")
        roll_seq = effect.get("_roll_seq")
        if (
            effect.get("p2_b4_14_version") != 1
            or type(actor) is not str
            or not isinstance(rolls, (list, tuple))
            or len(rolls) != 2
            or type(roll_seq) is not int
        ):
            raise SemanticChoiceError("Grave Endeavor continuation is malformed")

        r1, r2 = int(rolls[0]), int(rolls[1])
        chosen = response.get("result")
        if type(chosen) is not int or chosen not in (r1, r2):
            raise SemanticChoiceError(
                f"Selected result {chosen!r} is not one of the rolled d10 values {(r1, r2)!r}"
            )
        other = r2 if chosen == r1 else r1
        next_effect = FrozenMap(
            {
                "op": GRAVE_ENDEAVOR_RETURN_OP,
                "p2_b4_14_version": 1,
                "_actor": actor,
                "_source_ref": str(source_ref) if isinstance(source_ref, str) else "",
                "_rolls": [r1, r2],
                "_roll_seq": roll_seq,
                "_chosen_result": chosen,
                "_other_result": other,
            }
        )
        return SemanticChoiceCompletion(prepend_effects=(next_effect,))


@dataclass(frozen=True, slots=True)
class GraveEndeavorReturnChoiceHandler:
    operation: str = GRAVE_ENDEAVOR_RETURN_OP
    handler_id: str = GRAVE_ENDEAVOR_RETURN_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d10_reanimate_drain"
    rule_references: tuple[str, ...] = ("706.2", "122.1a", "119.3")
    capability_dependencies: tuple[str, ...] = (GRAVE_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_14_version",
        "_actor",
        "_source_ref",
        "_rolls",
        "_roll_seq",
        "_chosen_result",
        "_other_result",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "chosen_result", "other_result")
    mutation_path: tuple[str, ...] = ("zones", "counters", "life", "annotations")
    replay_fixture: str = "grave-endeavor"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_134",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_14_version") != 1:
            raise SemanticChoiceError("Grave Endeavor return effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        rolls = effect.get("_rolls")
        roll_seq = effect.get("_roll_seq")
        chosen_result = effect.get("_chosen_result")
        other_result = effect.get("_other_result")
        source_ref = effect.get("_source_ref", "")
        if (
            type(actor) is not str
            or not actor
            or not isinstance(rolls, (list, tuple))
            or len(rolls) != 2
            or type(roll_seq) is not int
            or type(chosen_result) is not int
            or type(other_result) is not int
        ):
            raise SemanticChoiceError("Grave Endeavor return effect is malformed")
        if not isinstance(source_ref, str):
            source_ref = ""

        query = getattr(context, "query", None)
        candidates = _graveyard_creatures(query, actor) if query is not None else {}
        if not candidates:
            intent = GraveEndeavorResolveIntent(
                actor=actor,
                source_ref=source_ref,
                rolls=(int(rolls[0]), int(rolls[1])),
                roll_seq=roll_seq,
                chosen_result=chosen_result,
                other_result=other_result,
                creature_ref=None,
                expected_logical_id=None,
                reason=GRAVE_ENDEAVOR_NAME,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=f"{GRAVE_ENDEAVOR_NAME}: no creature cards in graveyard",
                ),
            )

        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GRAVE_ENDEAVOR_NAME} — Choose a creature card from your graveyard "
                    f"to return to the battlefield with {chosen_result} +1/+1 counter(s)."
                ),
                choice=ObjectChoice(
                    "creature",
                    legal_refs,
                    ("graveyard",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    owner_relation="actor",
                ),
                public_context=FrozenMap(
                    {
                        "source": GRAVE_ENDEAVOR_NAME,
                        "source_ref": source_ref,
                        "chosen_result": chosen_result,
                        "other_result": other_result,
                    }
                ),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_candidates": candidates,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("_actor")
        source_ref = effect.get("_source_ref", "")
        rolls = effect.get("_rolls")
        roll_seq = effect.get("_roll_seq")
        chosen_result = effect.get("_chosen_result")
        other_result = effect.get("_other_result")
        candidates = effect.get("_candidates")
        if (
            effect.get("p2_b4_14_version") != 1
            or type(actor) is not str
            or not isinstance(rolls, (list, tuple))
            or len(rolls) != 2
            or type(roll_seq) is not int
            or type(chosen_result) is not int
            or type(other_result) is not int
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError("Grave Endeavor return continuation is malformed")

        creature_ref = _extract_selected_ref(response, "creature")
        if creature_ref is None or creature_ref not in candidates:
            raise SemanticChoiceError(
                f"Selected creature {creature_ref!r} is not a legal creature card in graveyard"
            )
        intent = GraveEndeavorResolveIntent(
            actor=actor,
            source_ref=str(source_ref) if isinstance(source_ref, str) else "",
            rolls=(int(rolls[0]), int(rolls[1])),
            roll_seq=roll_seq,
            chosen_result=chosen_result,
            other_result=other_result,
            creature_ref=creature_ref,
            expected_logical_id=str(candidates[creature_ref]),
            reason=GRAVE_ENDEAVOR_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


@dataclass(frozen=True, slots=True)
class HellishRebukeChoiceHandler:
    operation: str = HELLISH_REBUKE_OP
    handler_id: str = HELLISH_REBUKE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.grant_damage_sacrifice_trigger_eot"
    rule_references: tuple[str, ...] = ("611.2c", "603.2", "113.1c")
    capability_dependencies: tuple[str, ...] = (HELLISH_REBUKE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_14_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref")
    mutation_path: tuple[str, ...] = ("stats", "annotations")
    replay_fixture: str = "hellish-rebuke"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_134",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_14_version") != 1:
            raise SemanticChoiceError("Hellish Rebuke effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Hellish Rebuke requires a valid actor")
        source_ref = effect.get("_source_ref")
        if not isinstance(source_ref, str):
            source_ref = ""
        intent = HellishRebukeIntent(
            actor=actor,
            source_ref=source_ref,
            reason=HELLISH_REBUKE_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{HELLISH_REBUKE_NAME}: grant damage-sacrifice trigger until end of turn",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError("Hellish Rebuke does not pause for a player choice")


@dataclass(frozen=True, slots=True)
class HellishRebukeTriggerChoiceHandler:
    operation: str = HELLISH_REBUKE_TRIGGER_OP
    handler_id: str = HELLISH_REBUKE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.grant_damage_sacrifice_trigger_eot"
    rule_references: tuple[str, ...] = ("603.2", "113.1c", "701.17a")
    capability_dependencies: tuple[str, ...] = (HELLISH_REBUKE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_14_version",
        "_actor",
        "_caster",
        "_permanent_object_id",
        "_permanent_ref",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "permanent_ref")
    mutation_path: tuple[str, ...] = ("zones", "life")
    replay_fixture: str = "hellish-rebuke"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_134",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_14_version") != 1:
            raise SemanticChoiceError("Hellish Rebuke trigger effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        caster = effect.get("_caster", "")
        permanent_object_id = effect.get("_permanent_object_id", "")
        permanent_ref = effect.get("_permanent_ref", "")
        source_ref = effect.get("_source_ref", "")
        if (
            type(actor) is not str
            or not actor
            or type(permanent_object_id) is not str
            or not permanent_object_id
        ):
            raise SemanticChoiceError("Hellish Rebuke trigger requires actor and permanent_object_id")
        intent = HellishRebukeTriggerIntent(
            actor=actor,
            caster=str(caster) if isinstance(caster, str) else "",
            permanent_object_id=permanent_object_id,
            permanent_ref=str(permanent_ref) if isinstance(permanent_ref, str) else "",
            source_ref=str(source_ref) if isinstance(source_ref, str) else "",
            reason=HELLISH_REBUKE_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{HELLISH_REBUKE_NAME}: sacrifice permanent and lose 2 life",
            ),
        )

    def complete(self, continuation: Any, response: Mapping[str, Any], query: Any) -> Any:
        raise SemanticChoiceError("Hellish Rebuke trigger does not pause for a player choice")


P2_B4_14_CHOICE_HANDLERS = (
    GraveEndeavorChoiceHandler(),
    GraveEndeavorReturnChoiceHandler(),
    HellishRebukeChoiceHandler(),
    HellishRebukeTriggerChoiceHandler(),
)


# === p2_b4_43_choices ===
def _extract_assignments_map(raw: Any) -> dict[str, Any] | None:
    if raw is None:
        return None
    if isinstance(raw, Mapping):
        if "assignments" in raw and isinstance(raw["assignments"], Mapping):
            return dict(raw["assignments"])
        if "redistribution" in raw and isinstance(raw["redistribution"], Mapping):
            return dict(raw["redistribution"])
        if "life_distribution" in raw and isinstance(raw["life_distribution"], Mapping):
            return dict(raw["life_distribution"])
        return dict(raw)
    raise SemanticChoiceError(
        f"Unsupported Reverse the Sands response: {type(raw).__name__}"
    )


def _pile_map_to_three_piles(
    pile_map: Mapping[str, Any],
    seat: str,
) -> tuple[list[str], list[str], list[str]]:
    buckets: list[list[str]] = [[], [], []]
    label_to_idx = {
        "pile_0": 0,
        "pile_1": 1,
        "pile_2": 2,
        "0": 0,
        "1": 1,
        "2": 2,
    }
    for oid, label in pile_map.items():
        if isinstance(label, int) and not isinstance(label, bool) and label in (0, 1, 2):
            idx = label
        else:
            key = str(label)
            if key not in label_to_idx:
                raise SemanticChoiceError(
                    f"Invalid pile label {label!r} for permanent {oid!r} (player {seat!r})"
                )
            idx = label_to_idx[key]
        buckets[idx].append(str(oid))
    return (buckets[0], buckets[1], buckets[2])


def _normalize_chosen_indices(raw: Any) -> tuple[tuple[str, int], ...]:
    if not raw:
        return ()
    if not isinstance(raw, Mapping):
        raise SemanticChoiceError(
            "chosen_pile_indices must be a mapping from seat to 0, 1, or 2"
        )
    result: list[tuple[str, int]] = []
    for seat, value in raw.items():
        if not isinstance(value, int) or isinstance(value, bool) or value not in (0, 1, 2):
            raise SemanticChoiceError(
                f"Invalid chosen pile index {value!r} for player {seat!r}"
            )
        result.append((str(seat), int(value)))
    return tuple(result)


def _build_whims_intent(
    context: Any,
    actor: str,
    source_ref: str,
    seed_hint: str,
    turn_seq: int,
    raw_piles_by_player: Mapping[str, Any],
    raw_chosen_indices: Mapping[str, Any] | None,
) -> WhimsOfTheFatesIntent:
    ordered_seats = resolve_whims_player_order(context, actor)
    normalized_entries: list[
        tuple[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]]
    ] = []
    for seat in ordered_seats:
        raw_entry = raw_piles_by_player.get(seat)
        if raw_entry is None:
            controlled = battlefield_permanents_controlled_by(context, seat)
            if controlled:
                raise SemanticChoiceError(
                    f"{WHIMS_OF_THE_FATES_NAME}: missing pile separation for player {seat!r}"
                )
            three_piles: tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]] = (
                (),
                (),
                (),
            )
        elif isinstance(raw_entry, Mapping):
            three_piles = normalize_three_piles(
                context, seat, _pile_map_to_three_piles(raw_entry, seat)
            )
        else:
            three_piles = normalize_three_piles(context, seat, raw_entry)
        normalized_entries.append((seat, three_piles))

    chosen_tuple = _normalize_chosen_indices(raw_chosen_indices)
    return WhimsOfTheFatesIntent(
        actor=actor,
        piles_by_player=tuple(normalized_entries),
        chosen_pile_indices=chosen_tuple,
        source_ref=source_ref,
        seed_hint=seed_hint,
        turn_sequence=turn_seq,
    )


# ---------------------------------------------------------------------------
# 1. Reverse the Sands — redistribute any number of players' life totals
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ReverseTheSandsChoiceHandler:
    operation: str = REVERSE_THE_SANDS_OP
    handler_id: str = REVERSE_THE_SANDS_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.redistribute_life_totals"
    rule_references: tuple[str, ...] = ("104.3", "119.5", "119.7", "701.16")
    capability_dependencies: tuple[str, ...] = (REVERSE_THE_SANDS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_43_version",
        "_actor",
        "_source_ref",
        "assignments",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "in_game_seats",
        "current_lives",
    )
    mutation_path: tuple[str, ...] = ("players.life", "players.stats")
    replay_fixture: str = "reverse_the_sands_redistribute"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_163",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Reverse the Sands"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        for key in ("assignments", "redistribution", "life_distribution"):
            if key in effect:
                raw_map = _extract_assignments_map(effect.get(key))
                try:
                    normalized = normalize_life_redistribution(context, raw_map)
                except SemanticNodeError as exc:
                    raise SemanticChoiceError(str(exc)) from exc
                intent = ReverseTheSandsIntent(
                    actor=actor,
                    assignments=normalized,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": REVERSE_THE_SANDS_OP,
                            "p2_b4_43_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "assignments": {seat: life for seat, life in normalized},
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="presupplied_redistribution",
                        prepend_effects=(),
                    ),
                )

        seats = _in_game_seats(context)
        if len(seats) < 2:
            intent = ReverseTheSandsIntent(
                actor=actor,
                assignments=(),
                source_ref=source_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": REVERSE_THE_SANDS_OP,
                        "p2_b4_43_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "assignments": {},
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="fewer_than_two_players_in_game",
                    prepend_effects=(),
                ),
            )

        state = getattr(context, "state", context)
        players = getattr(state, "players", None) or {}
        current_lives = {seat: int(getattr(players[seat], "life", 0)) for seat in seats}

        choice = DecisionMapChoice(
            field_name="assignments",
            legal_refs=seats,
            required=0,
            legal_values=seats,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{REVERSE_THE_SANDS_NAME}: redistribute any number of "
                "players' life totals."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": REVERSE_THE_SANDS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "in_game_seats": list(seats),
                    "current_lives": current_lives,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": REVERSE_THE_SANDS_OP,
                    "p2_b4_43_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Reverse the Sands"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        raw_map = _extract_assignments_map(response)
        try:
            normalized = normalize_life_redistribution(context, raw_map)
        except SemanticNodeError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        intent = ReverseTheSandsIntent(
            actor=actor,
            assignments=normalized,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Whims of the Fates — three piles per player, random sacrifice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WhimsOfTheFatesChoiceHandler:
    operation: str = WHIMS_OF_THE_FATES_OP
    handler_id: str = WHIMS_OF_THE_FATES_HANDLER_ID
    schema_version: int = 1
    family: str = "effect.three_piles_random_sacrifice"
    rule_references: tuple[str, ...] = ("101.4", "701.17", "701.18")
    capability_dependencies: tuple[str, ...] = (WHIMS_OF_THE_FATES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_43_version",
        "_actor",
        "_source_ref",
        "piles_by_player",
        "chosen_pile_indices",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "player_order",
        "active_seat",
        "controlled_object_ids",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "whims_of_the_fates_piles"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_163",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Whims of the Fates"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        seed_hint = str(effect.get("_stack_id") or source_ref)
        turn_seq = _current_turn_sequence(context)

        raw_piles = effect.get("piles_by_player")
        if raw_piles is None:
            raw_piles = effect.get("player_piles")
        raw_chosen = effect.get("chosen_pile_indices")
        if raw_chosen is None:
            raw_chosen = effect.get("random_pile_by_player")

        if isinstance(raw_piles, Mapping):
            try:
                intent = _build_whims_intent(
                    context, actor, source_ref, seed_hint, turn_seq, raw_piles, raw_chosen
                )
            except SemanticNodeError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIMS_OF_THE_FATES_OP,
                        "p2_b4_43_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_piles",
                    prepend_effects=(),
                ),
            )

        ordered_seats = resolve_whims_player_order(context, actor)
        seats_with_permanents = [
            (seat, battlefield_permanents_controlled_by(context, seat))
            for seat in ordered_seats
        ]
        non_empty = [(seat, perms) for seat, perms in seats_with_permanents if perms]
        if not non_empty:
            intent = WhimsOfTheFatesIntent(
                actor=actor,
                piles_by_player=tuple((seat, ((), (), ())) for seat in ordered_seats),
                chosen_pile_indices=_normalize_chosen_indices(raw_chosen),
                source_ref=source_ref,
                seed_hint=seed_hint,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WHIMS_OF_THE_FATES_OP,
                        "p2_b4_43_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_permanents_on_battlefield",
                    prepend_effects=(),
                ),
            )

        active_seat, active_perms = non_empty[0]
        legal_oids = tuple(str(c.object_id) for c in active_perms)
        choice = DecisionMapChoice(
            field_name="piles",
            legal_refs=legal_oids,
            required=len(legal_oids),
            legal_values=("pile_0", "pile_1", "pile_2"),
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{WHIMS_OF_THE_FATES_NAME}: separate all permanents you "
                "control into three piles (pile_0, pile_1, pile_2)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": WHIMS_OF_THE_FATES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "player_order": list(ordered_seats),
                    "active_seat": active_seat,
                    "controlled_object_ids": list(legal_oids),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WHIMS_OF_THE_FATES_OP,
                    "p2_b4_43_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_43_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_43_version for Whims of the Fates"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        seed_hint = str(effect.get("_stack_id") or source_ref)
        turn_seq = _current_turn_sequence(context)

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"Unsupported Whims of the Fates response: {type(response).__name__}"
            )

        raw_piles = response.get("piles_by_player")
        if raw_piles is None:
            raw_piles = response.get("player_piles")
        raw_chosen = response.get("chosen_pile_indices")
        if raw_chosen is None:
            raw_chosen = response.get("random_pile_by_player")
        if raw_chosen is None:
            raw_chosen = effect.get("chosen_pile_indices")

        if isinstance(raw_piles, Mapping):
            try:
                intent = _build_whims_intent(
                    context, actor, source_ref, seed_hint, turn_seq, raw_piles, raw_chosen
                )
            except SemanticNodeError as exc:
                raise SemanticChoiceError(str(exc)) from exc
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        # Single-seat DecisionMapChoice fallback (maps oid -> pile_0/1/2)
        pile_map = response.get("piles") if isinstance(response.get("piles"), Mapping) else response
        ordered_seats = resolve_whims_player_order(context, actor)
        non_empty = [
            seat
            for seat in ordered_seats
            if battlefield_permanents_controlled_by(context, seat)
        ]
        if len(non_empty) > 1:
            raise SemanticChoiceError(
                f"{WHIMS_OF_THE_FATES_NAME}: multiple players control permanents; provide piles_by_player"
            )
        if not non_empty:
            intent = WhimsOfTheFatesIntent(
                actor=actor,
                piles_by_player=tuple((seat, ((), (), ())) for seat in ordered_seats),
                chosen_pile_indices=_normalize_chosen_indices(raw_chosen),
                source_ref=source_ref,
                seed_hint=seed_hint,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        target_seat = non_empty[0]
        raw_piles_by_player = {
            target_seat: _pile_map_to_three_piles(pile_map, target_seat)
        }
        try:
            intent = _build_whims_intent(
                context, actor, source_ref, seed_hint, turn_seq, raw_piles_by_player, raw_chosen
            )
        except SemanticNodeError as exc:
            raise SemanticChoiceError(str(exc)) from exc
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B4_43_CHOICE_HANDLERS = (
    ReverseTheSandsChoiceHandler(),
    WhimsOfTheFatesChoiceHandler(),
)


# === p2_b7_08_choices ===
def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
    if response is None or response == "" or response == [] or response == ():
        return None
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)):
        if len(response) == 0:
            return None
        if len(response) == 1 and isinstance(response[0], str):
            return response[0]
        raise SemanticChoiceError(
            f"Expected at most one ref for '{field_name}', got {len(response)}"
        )
    if isinstance(response, Mapping):
        val = response.get(field_name)
        if val is None or val == "" or val == [] or val == ():
            return None
        if isinstance(val, str):
            return val
        if isinstance(val, (list, tuple)):
            if len(val) == 0:
                return None
            if len(val) == 1 and isinstance(val[0], str):
                return val[0]
        raise SemanticChoiceError(
            f"Expected at most one ref for '{field_name}', got {val!r}"
        )
    raise SemanticChoiceError(
        f"Invalid optional ref response for '{field_name}': {type(response).__name__}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None or response == "" or response == [] or response == ():
        return ()
    raw: Any = response
    if isinstance(response, Mapping):
        raw = response.get(field_name, ())
    if raw is None or raw == "" or raw == [] or raw == ():
        return ()
    if isinstance(raw, str):
        return (raw,)
    if isinstance(raw, (list, tuple)):
        if not all(isinstance(r, str) for r in raw):
            raise SemanticChoiceError(f"All refs in '{field_name}' must be strings")
        return tuple(raw)
    raise SemanticChoiceError(
        f"Expected sequence of refs for '{field_name}', got {type(raw).__name__}"
    )


class ClosingStatementChoiceHandler:
    handler_id: str = CLOSING_STATEMENT_HANDLER_ID
    operation: str = CLOSING_STATEMENT_OP
    capability: str = CLOSING_STATEMENT_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 115.1", "CR 122.1a", "CR 513.1", "CR 601.2f", "CR 608.2", "CR 701.7")
    capability_dependencies: tuple[str, ...] = (CLOSING_STATEMENT_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        phase = str(effect.get("phase") or "destroy")

        if phase == "counter":
            counter_refs = _legal_closing_statement_counter_refs(host_or_query, controller)
            destroy_ref = str(effect.get("destroy_target_ref") or "")
            if not counter_refs:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_optional_counter_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        ClosingStatementResolveIntent(
                            controller=controller,
                            source_ref=source_ref,
                            destroy_target_ref=destroy_ref,
                            counter_target_ref=None,
                        ),
                    ),
                )
            request = SemanticChoiceRequest(
                prompt=f"{CLOSING_STATEMENT_NAME}: put a +1/+1 counter on up to one target creature you control.",
                choice=ObjectChoice(
                    field_name="counter_target_ref",
                    zones=("battlefield",),
                    legal_refs=counter_refs,
                    minimum=0,
                    maximum=min(1, len(counter_refs)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": CLOSING_STATEMENT_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "phase": "counter",
                        "destroy_target_ref": destroy_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(dict(effect)),
            )

        destroy_refs = _legal_closing_statement_destroy_refs(host_or_query, controller)
        if not destroy_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_target"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{CLOSING_STATEMENT_NAME}: choose target creature or planeswalker you don't control to destroy.",
            choice=ObjectChoice(
                field_name="destroy_target_ref",
                zones=("battlefield",),
                legal_refs=destroy_refs,
                minimum=1,
                maximum=min(1, len(destroy_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CLOSING_STATEMENT_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "destroy",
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
        phase = str(effect.get("phase") or "destroy")

        if phase == "counter":
            destroy_ref = str(effect.get("destroy_target_ref") or "")
            counter_ref = _extract_optional_single_ref(response, "counter_target_ref")
            if counter_ref is not None and counter_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal +1/+1 counter target for {CLOSING_STATEMENT_NAME}: {counter_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    ClosingStatementResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        destroy_target_ref=destroy_ref,
                        counter_target_ref=counter_ref,
                    ),
                ),
            )

        destroy_ref = _extract_single_ref(response, "destroy_target_ref")
        if destroy_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal destroy target for {CLOSING_STATEMENT_NAME}: {destroy_ref!r}"
            )

        # Allow combined single-step response containing counter_target_ref
        if isinstance(response, Mapping) and "counter_target_ref" in response:
            counter_ref = _extract_optional_single_ref(response, "counter_target_ref")
            if counter_ref is not None:
                legal_counter_refs = _legal_closing_statement_counter_refs(host_or_query, controller)
                if counter_ref not in legal_counter_refs:
                    raise SemanticChoiceError(
                        f"Illegal +1/+1 counter target for {CLOSING_STATEMENT_NAME}: {counter_ref!r}"
                    )
            return SemanticChoiceCompletion(
                intents=(
                    ClosingStatementResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        destroy_target_ref=destroy_ref,
                        counter_target_ref=counter_ref,
                    ),
                ),
            )

        counter_refs = _legal_closing_statement_counter_refs(host_or_query, controller)
        if counter_refs:
            next_effect = dict(effect)
            next_effect["phase"] = "counter"
            next_effect["controller"] = controller
            next_effect["source_ref"] = source_ref
            next_effect["destroy_target_ref"] = destroy_ref
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ClosingStatementResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    destroy_target_ref=destroy_ref,
                    counter_target_ref=None,
                ),
            ),
        )


class ContactOtherPlaneChoiceHandler:
    handler_id: str = CONTACT_OTHER_PLANE_HANDLER_ID
    operation: str = CONTACT_OTHER_PLANE_OP
    capability: str = CONTACT_OTHER_PLANE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 121.1", "CR 608.2", "CR 701.18", "CR 706.2")
    capability_dependencies: tuple[str, ...] = (CONTACT_OTHER_PLANE_CAPABILITY,)

    def _resolve_roll(
        self,
        host_or_query: Any,
        controller: str,
        source_ref: str,
        effect: Mapping[str, Any],
    ) -> tuple[int, int, int]:
        if "roll_result" in effect and isinstance(effect["roll_result"], int) and not isinstance(effect["roll_result"], bool):
            roll_result = int(effect["roll_result"])
        else:
            roll_result, _occurrence = _roll_contact_other_plane_d20(
                host_or_query,
                controller,
                source_ref,
                effect=effect,
            )
        scry_count, draw_count = contact_other_plane_outcome_for_roll(roll_result)
        return roll_result, scry_count, draw_count

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        roll_result, scry_count, draw_count = self._resolve_roll(
            host_or_query, controller, source_ref, effect
        )

        if scry_count <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_scry_required"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ContactOtherPlaneResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        roll_result=roll_result,
                        scry_count=scry_count,
                        draw_count=draw_count,
                    ),
                ),
            )

        top_refs = _library_top_refs(host_or_query, controller, scry_count)
        if not top_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="empty_library"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    ContactOtherPlaneResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        roll_result=roll_result,
                        scry_count=scry_count,
                        draw_count=draw_count,
                    ),
                ),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["roll_result"] = roll_result
        continuation["scry_count"] = scry_count
        continuation["draw_count"] = draw_count

        request = SemanticChoiceRequest(
            prompt=(
                f"{CONTACT_OTHER_PLANE_NAME}: rolled {roll_result}. "
                f"Scry {scry_count} — choose any number of top cards to put on the bottom of your library."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                zones=("library",),
                legal_refs=top_refs,
                minimum=0,
                maximum=len(top_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": CONTACT_OTHER_PLANE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "roll_result": roll_result,
                    "scry_count": scry_count,
                    "draw_count": draw_count,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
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
        roll_result, scry_count, draw_count = self._resolve_roll(
            host_or_query, controller, source_ref, effect
        )
        legal_refs = request.choice.legal_refs
        bottom_refs = _extract_ref_tuple(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(
                f"Duplicate refs in bottom_refs for {CONTACT_OTHER_PLANE_NAME}"
            )
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal scry bottom ref for {CONTACT_OTHER_PLANE_NAME}: {ref!r}"
                )
        top_order: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "top_order" in response:
            top_order = _extract_ref_tuple(response, "top_order")
            expected_kept = set(legal_refs) - set(bottom_refs)
            if len(set(top_order)) != len(top_order) or set(top_order) != expected_kept:
                raise SemanticChoiceError(
                    f"top_order for {CONTACT_OTHER_PLANE_NAME} must be a permutation of kept scried cards"
                )
        return SemanticChoiceCompletion(
            intents=(
                ContactOtherPlaneResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    roll_result=roll_result,
                    scry_count=scry_count,
                    draw_count=draw_count,
                    bottom_refs=bottom_refs,
                    top_order=top_order,
                ),
            ),
        )


P2_B7_08_CHOICE_HANDLERS = (
    ClosingStatementChoiceHandler(),
    ContactOtherPlaneChoiceHandler(),
)
