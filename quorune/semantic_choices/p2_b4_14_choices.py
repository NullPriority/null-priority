"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-134``
(``p2-b4-14``).

1. ``GraveEndeavorChoiceHandler`` — Deterministically rolls two d10; if the
   results differ, pauses for the controller to choose one result for +1/+1
   counters (otherwise auto-continues), then prepends
   ``p2_b4_14_grave_endeavor_return``.
2. ``GraveEndeavorReturnChoiceHandler`` — Pauses for the controller to choose
   a creature card in their graveyard (or auto-continues if none exist), then
   emits ``GraveEndeavorResolveIntent``.
3. ``HellishRebukeChoiceHandler`` — Auto-continues to emit
   ``HellishRebukeIntent``.
4. ``HellishRebukeTriggerChoiceHandler`` — Auto-continues to emit
   ``HellishRebukeTriggerIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..characteristic_evaluation import type_parts
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_14_runtime import (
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
