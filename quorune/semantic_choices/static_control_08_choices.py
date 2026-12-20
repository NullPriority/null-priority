"""Consolidated P2 Stage B choices module: static_control_08_choices.

Bundles: p2_b2_22_choices, p2_b3_40_choices, p2_b4_35_choices, p2_b7_17_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.static_control_09_runtime import (
    SUSAN_FOREMAN_CHOICE_HANDLER_ID,
    SUSAN_FOREMAN_NAME,
    SUSAN_FOREMAN_OP,
    SUSAN_FOREMAN_RUNTIME_DEPS,
    SusanForemanPlaneswalkIntent,
    TEGAN_JOVANKA_CHOICE_HANDLER_ID,
    TEGAN_JOVANKA_NAME,
    TEGAN_JOVANKA_OP,
    TEGAN_JOVANKA_RUNTIME_DEPS,
    TeganBraveHeartIntent,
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
from ..semantic_runtime.static_control_03_runtime import (
    GRELL_PHILOSOPHER_CAPABILITY,
    GRELL_PHILOSOPHER_HANDLER_ID,
    GRELL_PHILOSOPHER_NAME,
    GRELL_PHILOSOPHER_OP,
    GrellPhilosopherGrantIntent,
    HAUNTED_ONE_CAPABILITY,
    HAUNTED_ONE_HANDLER_ID,
    HAUNTED_ONE_NAME,
    HAUNTED_ONE_TAP_OP,
    HAUNTED_ONE_UNDYING_HANDLER_ID,
    HAUNTED_ONE_UNDYING_OP,
    HauntedOneTapBuffIntent,
    HauntedOneUndyingReturnIntent,
    is_artifact_card,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.static_control_wall_gyrus_runtime import (
    GYRUS_ATTACK_CAPABILITY,
    GYRUS_ATTACK_HANDLER_ID,
    GYRUS_ATTACK_OP,
    GYRUS_ETB_CAPABILITY,
    GYRUS_ETB_HANDLER_ID,
    GYRUS_ETB_OP,
    GYRUS_NAME,
    WALL_OF_STOLEN_IDENTITY_CAPABILITY,
    WALL_OF_STOLEN_IDENTITY_HANDLER_ID,
    WALL_OF_STOLEN_IDENTITY_NAME,
    WALL_OF_STOLEN_IDENTITY_OP,
    GyrusAttackReanimateIntent,
    GyrusEtbCountersIntent,
    WallOfStolenIdentityCloneIntent,
    _card_by_ref,
    _current_turn_sequence,
    legal_copy_targets_for_wall,
    legal_gyrus_graveyard_targets,
)
from ..semantic_runtime.static_control_15_runtime import (
    IRONSCALE_HYDRA_CAPABILITY,
    IRONSCALE_HYDRA_HANDLER_ID,
    IRONSCALE_HYDRA_NAME,
    IRONSCALE_HYDRA_OP,
    ROOKIE_MISTAKE_CAPABILITY,
    ROOKIE_MISTAKE_HANDLER_ID,
    ROOKIE_MISTAKE_NAME,
    ROOKIE_MISTAKE_OP,
    IronscaleHydraPreventAndCounterIntent,
    RookieMistakeIntent,
    rookie_mistake_legal_creature_refs,
)


# === p2_b2_22_choices ===
# ---------------------------------------------------------------------------
# 1. Susan Foreman — private look-top-two planar deck replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SusanForemanPlanarChoiceHandler:
    operation: str = SUSAN_FOREMAN_OP
    handler_id: str = SUSAN_FOREMAN_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("614.1a", "614.5", "614.7", "901.14", "901.15")
    capability_dependencies: tuple[str, ...] = SUSAN_FOREMAN_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_22_version",
        "player",
        "source_object_id",
        "source_ref",
        "applied_source_ids",
        "top_two",
    )
    private_data: tuple[str, ...] = ("top two planar deck cards",)
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_values",
    )
    mutation_path: tuple[str, ...] = ("SusanForemanPlaneswalkIntent",)
    replay_fixture: str = "susan-foreman-planeswalk"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_42",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_top_two = effect.get("top_two")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_top_two, (list, tuple))
        ):
            raise SemanticChoiceError("Susan Foreman planeswalk effect is malformed")
        top_two = tuple(str(c) for c in raw_top_two if isinstance(c, str) and c)
        if len(top_two) < 2:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="Fewer than two cards in planar deck to reorder before planeswalking.",
                ),
            )
        first, second = top_two[0], top_two[1]
        applied_ids = tuple(
            str(x) for x in (effect.get("applied_source_ids") or ()) if isinstance(x, str) and x
        )
        continuation = FrozenMap({
            "op": SUSAN_FOREMAN_OP,
            "p2_b2_22_version": 1,
            "player": player,
            "source_object_id": str(effect.get("source_object_id") or ""),
            "source_ref": str(effect.get("source_ref") or ""),
            "applied_source_ids": applied_ids,
            "top_two": (first, second),
        })
        # Note: DecisionGroup delivers payload only to payload_by_actor[player].
        # public_context intentionally omits plane names so nothing leaks outside actor view.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{SUSAN_FOREMAN_NAME}: Choose one of the top two cards of your planar deck "
                    "to put on the bottom (the other stays on top), then planeswalk."
                ),
                choice=ScalarChoice("bottom_card", (first, second)),
                public_context=FrozenMap({
                    "operation": SUSAN_FOREMAN_OP,
                    "source_ref": str(effect.get("source_ref") or ""),
                    "count": 2,
                    "visibility": "actor_private",
                }),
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
        effect = continuation.effect
        player = str(effect["player"])
        raw_top_two = effect.get("top_two")
        if not isinstance(raw_top_two, (list, tuple)) or len(raw_top_two) != 2:
            raise SemanticChoiceError("Susan Foreman continuation missing top_two planar cards")
        top_two = (str(raw_top_two[0]), str(raw_top_two[1]))
        chosen_bottom = response.get("bottom_card")
        if type(chosen_bottom) is not str or chosen_bottom not in top_two:
            raise SemanticChoiceError("Choose one of the looked-at top two planar cards")
        applied_ids = tuple(
            str(x) for x in (effect.get("applied_source_ids") or ()) if isinstance(x, str) and x
        )
        intent = SusanForemanPlaneswalkIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            source_object_id=str(effect.get("source_object_id") or ""),
            source_ref=str(effect.get("source_ref") or ""),
            top_two=top_two,
            chosen_bottom=chosen_bottom,
            applied_source_ids=applied_ids,
            reason=SUSAN_FOREMAN_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Tegan Jovanka — Brave Heart targeting choice (CR 508.3d / 700.6)
# ---------------------------------------------------------------------------

def _is_legal_tegan_row(row: Any, actor: str) -> bool:
    """Return True if ``row`` is a legal historic creature target (not shrouded/hexproof)."""
    if row is None or row.phased_out:
        return False
    types = {str(t).casefold() for t in row.types}
    subtypes = {str(s).casefold() for s in row.subtypes}
    supertypes = {str(s).casefold() for s in row.supertypes}
    keywords = {str(k).casefold() for k in getattr(row, "keywords", ())}
    if "creature" not in types:
        return False
    is_historic = (
        "artifact" in types
        or "legendary" in supertypes
        or "saga" in subtypes
    )
    if not is_historic:
        return False
    if "shroud" in keywords:
        return False
    if "hexproof" in keywords and row.controller != actor:
        return False
    return True


def _eligible_tegan_candidates(
    query: Any,
    actor: str,
    attacker_refs: tuple[str, ...],
) -> FrozenMap:
    rows: dict[str, str] = {}
    for ref in attacker_refs:
        row = query.object(ref, zones=("battlefield",))
        if row is not None and _is_legal_tegan_row(row, actor):
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class TeganBraveHeartChoiceHandler:
    operation: str = TEGAN_JOVANKA_OP
    handler_id: str = TEGAN_JOVANKA_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("508.3d", "603.2", "608.2b", "613.1f", "613.4c", "700.6", "702.12")
    capability_dependencies: tuple[str, ...] = TEGAN_JOVANKA_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_22_version",
        "player",
        "attacker_refs",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "ContinuousEffect(Layer.ABILITY add Indestructible)",
        "ContinuousEffect(Layer.POWER_TOUGHNESS modify +1/+1)",
    )
    replay_fixture: str = "tegan-jovanka-brave-heart"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_42",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        raw_refs = effect.get("attacker_refs")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or not isinstance(raw_refs, (list, tuple))
        ):
            raise SemanticChoiceError("Tegan Jovanka Brave Heart effect is malformed")
        attacker_refs = tuple(str(r) for r in raw_refs if type(r) is str and r)
        candidates = _eligible_tegan_candidates(context.query, player, attacker_refs)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(
                    reason="No attacking historic creature to target with Brave Heart.",
                ),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{TEGAN_JOVANKA_NAME}: Choose target attacking historic creature. "
                    "It gets +1/+1 and gains indestructible until end of turn."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
            ),
            continuation_effect=FrozenMap({
                "op": TEGAN_JOVANKA_OP,
                "p2_b2_22_version": 1,
                "player": player,
                "attacker_refs": attacker_refs,
                "_candidates": candidates,
            }),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        del query
        effect = continuation.effect
        player = str(effect["player"])
        candidates = effect.get("_candidates")
        if not isinstance(candidates, Mapping):
            raise SemanticChoiceError("Tegan Jovanka Brave Heart continuation missing candidates")
        selected = response.get("cards")
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one attacking historic creature")
        target_ref = str(selected[0])
        expected_loid = candidates.get(target_ref)
        if not isinstance(expected_loid, str) or not expected_loid:
            raise SemanticChoiceError(f"Illegal Brave Heart target {target_ref!r}")
        intent = TeganBraveHeartIntent(
            actor=player,
            stack_ref=continuation.stack_ref,
            target_ref=target_ref,
            expected_logical_object_id=expected_loid,
            reason=TEGAN_JOVANKA_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_22_CHOICE_HANDLERS: tuple[Any, ...] = (
    SusanForemanPlanarChoiceHandler(),
    TeganBraveHeartChoiceHandler(),
)


# === p2_b3_40_choices ===
def _opponent_artifact_candidates(query: Any, actor: str) -> tuple[str, ...]:
    rows = query.objects(zones=("battlefield",))
    refs = [
        str(row.ref)
        for row in rows
        if getattr(row, "controller", None) != actor
        and not getattr(row, "phased_out", False)
        and is_artifact_card(row)
    ]
    return tuple(sorted(refs))


# ---------------------------------------------------------------------------
# 1. Grell Philosopher
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GrellPhilosopherChoiceHandler:
    operation: str = GRELL_PHILOSOPHER_OP
    handler_id: str = GRELL_PHILOSOPHER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.horrors_gain_artifact_abilities"
    rule_references: tuple[str, ...] = ("603.2", "608.2b", "611.2c", "613.1f", "613.6")
    capability_dependencies: tuple[str, ...] = (GRELL_PHILOSOPHER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_40_version",
        "_actor",
        "_target_artifact_ref",
        "_target_artifact_logical_id",
        "_source_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "target_artifact_ref")
    mutation_path: tuple[str, ...] = ("annotations",)
    replay_fixture: str = "grell-philosopher"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_100",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_40_version") != 1:
            raise SemanticChoiceError("Grell Philosopher effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "controller", "") or "")
        if not actor:
            raise SemanticChoiceError("Grell Philosopher requires a controller")
        target_ref = effect.get("_target_artifact_ref")
        target_logical_id = effect.get("_target_artifact_logical_id")
        source_oid = effect.get("_source_object_id")

        if target_ref:
            intent = GrellPhilosopherGrantIntent(
                actor=actor,
                target_artifact_ref=str(target_ref),
                target_artifact_logical_id=(
                    str(target_logical_id) if target_logical_id is not None else None
                ),
                source_object_id=str(source_oid) if source_oid is not None else None,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason=(
                        f"{GRELL_PHILOSOPHER_NAME}: grant activated abilities of target "
                        "artifact to each Horror you control until end of turn."
                    ),
                ),
            )

        candidates = _opponent_artifact_candidates(context.query, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason=f"{GRELL_PHILOSOPHER_NAME}: no legal opponent artifact targets.",
                ),
            )

        continuation = FrozenMap(
            {
                "op": GRELL_PHILOSOPHER_OP,
                "p2_b3_40_version": 1,
                "_actor": actor,
                "_target_artifact_ref": None,
                "_target_artifact_logical_id": None,
                "_source_object_id": source_oid,
                "_candidates": candidates,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GRELL_PHILOSOPHER_NAME}: Choose target artifact an opponent controls "
                    "for your Horrors to copy its activated abilities until end of turn."
                ),
                choice=ObjectChoice(
                    "artifact",
                    candidates,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    visibility="actor_private",
                ),
                public_context=FrozenMap(
                    {
                        "card_name": GRELL_PHILOSOPHER_NAME,
                        "source_object_id": source_oid,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        candidates = tuple(str(c) for c in (continuation.get("_candidates") or ()))
        raw_selection = response.get("artifact") if isinstance(response, Mapping) else response
        if isinstance(raw_selection, str):
            chosen = (raw_selection,)
        elif isinstance(raw_selection, (list, tuple)):
            chosen = tuple(str(s) for s in raw_selection)
        else:
            raise SemanticChoiceError("Grell Philosopher selection must be an artifact ref")
        if len(chosen) != 1 or chosen[0] not in candidates:
            raise SemanticChoiceError(
                f"Invalid artifact selection {chosen!r} for {GRELL_PHILOSOPHER_NAME}"
            )
        target_ref = chosen[0]
        target_logical_id: str | None = None
        for row in query.objects(zones=("battlefield",)):
            if str(row.ref) == target_ref:
                target_logical_id = getattr(row, "logical_object_id", None)
                break
        return SemanticChoiceCompletion(
            intents=(
                GrellPhilosopherGrantIntent(
                    actor=str(continuation["_actor"]),
                    target_artifact_ref=target_ref,
                    target_artifact_logical_id=target_logical_id,
                    source_object_id=(
                        str(continuation["_source_object_id"])
                        if continuation.get("_source_object_id") is not None
                        else None
                    ),
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Haunted One — tap trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntedOneTapChoiceHandler:
    operation: str = HAUNTED_ONE_TAP_OP
    handler_id: str = HAUNTED_ONE_HANDLER_ID
    schema_version: int = 1
    family: str = "static.commander_tap_buff_undying"
    rule_references: tuple[str, ...] = ("603.2", "611.2c", "613.1f", "613.4c", "702.93")
    capability_dependencies: tuple[str, ...] = (HAUNTED_ONE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_40_version",
        "_actor",
        "_commander_object_id",
        "_commander_logical_id",
        "_source_object_id",
        "_source_logical_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "commander_object_id")
    mutation_path: tuple[str, ...] = ("continuous_effects", "annotations")
    replay_fixture: str = "haunted-one-tap"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_100",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_40_version") != 1:
            raise SemanticChoiceError("Haunted One tap effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "controller", "") or "")
        commander_oid = str(effect.get("_commander_object_id") or "")
        if not actor or not commander_oid:
            raise SemanticChoiceError(
                f"{HAUNTED_ONE_NAME} tap trigger requires actor and commander_object_id"
            )
        intent = HauntedOneTapBuffIntent(
            actor=actor,
            commander_object_id=commander_oid,
            commander_logical_id=effect.get("_commander_logical_id"),
            source_object_id=effect.get("_source_object_id"),
            source_logical_object_id=effect.get("_source_logical_object_id"),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=(
                    f"{HAUNTED_ONE_NAME}: commander and creatures you control sharing a "
                    "creature type with it get +2/+0 and gain undying until end of turn."
                ),
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("HauntedOneTapChoiceHandler auto-continues and accepts no choice")


# ---------------------------------------------------------------------------
# 3. Haunted One — undying return trigger (CR 702.93a)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class HauntedOneUndyingChoiceHandler:
    operation: str = HAUNTED_ONE_UNDYING_OP
    handler_id: str = HAUNTED_ONE_UNDYING_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.undying.return_with_counter"
    rule_references: tuple[str, ...] = ("702.93a", "400.7")
    capability_dependencies: tuple[str, ...] = (HAUNTED_ONE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_40_version",
        "_actor",
        "_card_object_id",
        "_card_logical_id",
        "_plus_one_counters_at_death",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_object_id", "plus_one_counters_at_death")
    mutation_path: tuple[str, ...] = ("move_card", "counters")
    replay_fixture: str = "haunted-one-undying"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_100",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_40_version") != 1:
            raise SemanticChoiceError("Haunted One undying effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "controller", "") or "")
        card_oid = str(effect.get("_card_object_id") or "")
        if not actor or not card_oid:
            raise SemanticChoiceError("Undying trigger requires actor and card_object_id")
        intent = HauntedOneUndyingReturnIntent(
            actor=actor,
            card_object_id=card_oid,
            card_logical_id=effect.get("_card_logical_id"),
            plus_one_counters_at_death=int(effect.get("_plus_one_counters_at_death", 0)),
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="Undying: return creature with a +1/+1 counter if it had none on death.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "HauntedOneUndyingChoiceHandler auto-continues and accepts no choice"
        )


P2_B3_40_CHOICE_HANDLERS = (
    GrellPhilosopherChoiceHandler(),
    HauntedOneTapChoiceHandler(),
    HauntedOneUndyingChoiceHandler(),
)


# === p2_b4_35_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    if response is None:
        return None
    if isinstance(response, str):
        return response or None
    if isinstance(response, (list, tuple)):
        for item in response:
            if item is not None and str(item):
                return str(item)
        return None
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "chosen_ref",
            "target_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return None
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _resolve_mana_spent(effect: Mapping[str, Any], context: Any) -> int:
    for key in ("mana_spent_to_cast", "mana_spent", "total_mana_spent"):
        raw = effect.get(key)
        if raw is not None:
            return max(0, int(raw))
    if "x_value" in effect and effect["x_value"] is not None:
        return max(0, 3 + int(effect["x_value"]))
    source_ref = str(effect.get("_source_ref") or "")
    card = _card_by_ref(context, source_ref)
    if card is not None:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            for key in ("mana_spent_to_cast", "mana_spent", "total_mana_spent"):
                if key in anns and anns[key] is not None:
                    return max(0, int(anns[key]))
    return 0


# ---------------------------------------------------------------------------
# 1. Wall of Stolen Identity — optional clone + reflexive tap & untap lock
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WallOfStolenIdentityChoiceHandler:
    operation: str = WALL_OF_STOLEN_IDENTITY_OP
    handler_id: str = WALL_OF_STOLEN_IDENTITY_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.copy_creature_with_wall_defender_and_lock"
    rule_references: tuple[str, ...] = (
        "400.7",
        "603.12",
        "614.1c",
        "614.12",
        "707.2",
        "707.5",
        "707.9b",
    )
    capability_dependencies: tuple[str, ...] = (WALL_OF_STOLEN_IDENTITY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_35_version",
        "_actor",
        "_source_ref",
        "chosen_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.annotations", "players.stats")
    replay_fixture: str = "wall_of_stolen_identity_clone"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_155",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Wall of Stolen Identity"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        # Pre-supplied choice or explicit decline skips prompt.
        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None:
                legal = legal_copy_targets_for_wall(context, source_ref)
                if chosen_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal copy target for {WALL_OF_STOLEN_IDENTITY_NAME}: {chosen_ref}"
                    )
            intent = WallOfStolenIdentityCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WALL_OF_STOLEN_IDENTITY_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": chosen_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_copy_targets_for_wall(context, source_ref)
        if not legal:
            intent = WallOfStolenIdentityCloneIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": WALL_OF_STOLEN_IDENTITY_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": None,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_creatures_on_battlefield",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="chosen_ref",
            legal_refs=legal,
            zones=("battlefield",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may have {WALL_OF_STOLEN_IDENTITY_NAME} enter as a copy "
                "of a creature on the battlefield (as a Wall with defender)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": WALL_OF_STOLEN_IDENTITY_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": WALL_OF_STOLEN_IDENTITY_OP,
                    "p2_b4_35_version": 1,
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
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Wall of Stolen Identity"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        legal = legal_copy_targets_for_wall(context, source_ref)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal copy target for {WALL_OF_STOLEN_IDENTITY_NAME}: {chosen_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = WallOfStolenIdentityCloneIntent(
            actor=actor,
            source_ref=source_ref,
            chosen_ref=chosen_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Gyrus, Waker of Corpses — ETB +1/+1 counters equal to mana spent
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GyrusEtbCountersChoiceHandler:
    operation: str = GYRUS_ETB_OP
    handler_id: str = GYRUS_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.etb_counters_mana_spent_to_cast"
    rule_references: tuple[str, ...] = ("107.3", "122.6", "614.1c", "614.12")
    capability_dependencies: tuple[str, ...] = (GYRUS_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_35_version",
        "_actor",
        "_source_ref",
        "mana_spent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_spent",
    )
    mutation_path: tuple[str, ...] = ("cards.counters", "players.stats")
    replay_fixture: str = "gyrus_etb_counters_mana_spent"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_155",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (ETB counters)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context)
        turn_seq = _current_turn_sequence(context)
        intent = GyrusEtbCountersIntent(
            actor=actor,
            source_ref=source_ref,
            mana_spent=mana_spent,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": GYRUS_ETB_OP,
                    "p2_b4_35_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mana_spent": mana_spent,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_mana_spent_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        _ = response
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (ETB counters)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context)
        turn_seq = _current_turn_sequence(context)
        intent = GyrusEtbCountersIntent(
            actor=actor,
            source_ref=source_ref,
            mana_spent=mana_spent,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Gyrus, Waker of Corpses — attack trigger exile graveyard + copy token
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GyrusAttackReanimateChoiceHandler:
    operation: str = GYRUS_ATTACK_OP
    handler_id: str = GYRUS_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks.exile_graveyard_creature_token_copy"
    rule_references: tuple[str, ...] = (
        "400.7",
        "508.4",
        "603.2",
        "603.7",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (GYRUS_ATTACK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_35_version",
        "_actor",
        "_source_ref",
        "target_ref",
        "defending_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
        "defending_player",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.graveyard",
        "players.zones.exile",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "gyrus_attack_reanimate_token"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_155",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (attack reanimate)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = (
            str(effect["defending_player"])
            if effect.get("defending_player")
            else None
        )
        turn_seq = _current_turn_sequence(context)

        if "target_ref" in effect:
            raw_target = effect.get("target_ref")
            target_ref = str(raw_target) if raw_target else None
            if target_ref is not None:
                legal = legal_gyrus_graveyard_targets(context, actor, source_ref)
                if target_ref not in legal:
                    raise SemanticChoiceError(
                        f"Illegal graveyard target for {GYRUS_NAME}: {target_ref}"
                    )
            intent = GyrusAttackReanimateIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=target_ref,
                defending_player=defending_player,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GYRUS_ATTACK_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                        "defending_player": defending_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        legal = legal_gyrus_graveyard_targets(context, actor, source_ref)
        if not legal:
            intent = GyrusAttackReanimateIntent(
                actor=actor,
                source_ref=source_ref,
                target_ref=None,
                defending_player=defending_player,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GYRUS_ATTACK_OP,
                        "p2_b4_35_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": None,
                        "defending_player": defending_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_graveyard_creature",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=legal,
            zones=("graveyard",),
            minimum=0,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"You may exile target creature card with lesser power from "
                f"your graveyard for {GYRUS_NAME}."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GYRUS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal,
                    "defending_player": defending_player,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": GYRUS_ATTACK_OP,
                    "p2_b4_35_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "defending_player": defending_player,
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
        if effect.get("p2_b4_35_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_35_version for Gyrus (attack reanimate)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        defending_player = (
            str(effect["defending_player"])
            if effect.get("defending_player")
            else None
        )
        legal = legal_gyrus_graveyard_targets(context, actor, source_ref)
        target_ref = _extract_optional_ref(response, "target_ref")
        if target_ref is not None and target_ref not in legal:
            raise SemanticChoiceError(
                f"Illegal graveyard target for {GYRUS_NAME}: {target_ref}"
            )
        turn_seq = _current_turn_sequence(context)
        intent = GyrusAttackReanimateIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            defending_player=defending_player,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_35_CHOICE_HANDLERS = (
    WallOfStolenIdentityChoiceHandler(),
    GyrusEtbCountersChoiceHandler(),
    GyrusAttackReanimateChoiceHandler(),
)


# === p2_b7_17_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _extract_target_pair(response: Any) -> tuple[str, str]:
    if isinstance(response, Mapping):
        boost = response.get("boost_target_ref")
        shrink = response.get("shrink_target_ref")
        if isinstance(boost, str) and isinstance(shrink, str):
            return boost, shrink
        for key in ("targets", "selected_refs", "refs", "values"):
            if key in response:
                raw = response[key]
                if (
                    isinstance(raw, (list, tuple))
                    and len(raw) == 2
                    and isinstance(raw[0], str)
                    and isinstance(raw[1], str)
                ):
                    return raw[0], raw[1]
    if (
        isinstance(response, (list, tuple))
        and len(response) == 2
        and isinstance(response[0], str)
        and isinstance(response[1], str)
    ):
        return response[0], response[1]
    raise SemanticChoiceError(
        f"Expected two distinct creature target refs for {ROOKIE_MISTAKE_NAME}, got {response!r}"
    )


@dataclass(frozen=True)
class RookieMistakeChoiceHandler:
    handler_id: str = ROOKIE_MISTAKE_HANDLER_ID
    operation: str = ROOKIE_MISTAKE_OP
    capability: str = ROOKIE_MISTAKE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 115.3",
        "CR 608.2b",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (ROOKIE_MISTAKE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        boost_ref = effect.get("boost_target_ref")
        shrink_ref = effect.get("shrink_target_ref")
        if isinstance(boost_ref, str) and isinstance(shrink_ref, str):
            if boost_ref == shrink_ref:
                raise SemanticChoiceError(
                    f"{ROOKIE_MISTAKE_NAME} targets must be distinct, got {boost_ref!r} twice"
                )
            intent = RookieMistakeIntent(
                controller=controller,
                source_ref=source_ref,
                boost_target_ref=boost_ref,
                shrink_target_ref=shrink_ref,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="rookie_mistake_targets_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        legal_refs = rookie_mistake_legal_creature_refs(host_or_query)
        if len(legal_refs) < 2:
            intent = RookieMistakeIntent(
                controller=controller,
                source_ref=source_ref,
                boost_target_ref="",
                shrink_target_ref="",
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="insufficient_distinct_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref

        if isinstance(boost_ref, str) and boost_ref in legal_refs:
            remaining = tuple(r for r in legal_refs if r != boost_ref)
            continuation["boost_target_ref"] = boost_ref
            request = SemanticChoiceRequest(
                prompt=(
                    f"{ROOKIE_MISTAKE_NAME}: Choose another target creature "
                    "to get -2/-0 until end of turn."
                ),
                choice=ObjectChoice(
                    field_name="shrink_target_ref",
                    zones=("battlefield",),
                    legal_refs=remaining,
                    minimum=1,
                    maximum=min(1, len(remaining)),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": ROOKIE_MISTAKE_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "boost_target_ref": boost_ref,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(continuation),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{ROOKIE_MISTAKE_NAME}: Choose a target creature to get +0/+2 "
                "and another target creature to get -2/-0 until end of turn."
            ),
            choice=ObjectChoice(
                field_name="targets",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=2,
                maximum=min(2, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": ROOKIE_MISTAKE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")

        if request.choice.field_name == "shrink_target_ref":
            boost_ref = str(effect.get("boost_target_ref") or "")
            shrink_ref = _extract_single_ref(response, "shrink_target_ref")
            if shrink_ref not in request.choice.legal_refs or shrink_ref == boost_ref:
                raise SemanticChoiceError(
                    f"Illegal shrink target for {ROOKIE_MISTAKE_NAME}: {shrink_ref!r}"
                )
        else:
            boost_ref, shrink_ref = _extract_target_pair(response)
            if boost_ref == shrink_ref:
                raise SemanticChoiceError(
                    f"{ROOKIE_MISTAKE_NAME} requires two distinct target creatures"
                )
            if boost_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal boost target for {ROOKIE_MISTAKE_NAME}: {boost_ref!r}"
                )
            if shrink_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal shrink target for {ROOKIE_MISTAKE_NAME}: {shrink_ref!r}"
                )

        return SemanticChoiceCompletion(
            intents=(
                RookieMistakeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    boost_target_ref=boost_ref,
                    shrink_target_ref=shrink_ref,
                ),
            ),
        )


@dataclass(frozen=True)
class IronscaleHydraChoiceHandler:
    handler_id: str = IRONSCALE_HYDRA_HANDLER_ID
    operation: str = IRONSCALE_HYDRA_OP
    capability: str = IRONSCALE_HYDRA_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1a",
        "CR 615.1",
        "CR 615.12",
    )
    capability_dependencies: tuple[str, ...] = (IRONSCALE_HYDRA_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        recipient_ref = str(effect.get("recipient_ref") or source_ref)
        damage_source_ref = str(effect.get("damage_source_ref") or "")
        damage_amount = int(effect.get("damage_amount", 0) or 0)
        is_combat = bool(effect.get("is_combat", True))
        can_be_prevented = bool(effect.get("can_be_prevented", True))
        source_is_creature = effect.get("source_is_creature")
        if source_is_creature is not None:
            source_is_creature = bool(source_is_creature)
        raw_types = effect.get("source_types") or ()
        source_types = tuple(str(t) for t in raw_types)

        intent = IronscaleHydraPreventAndCounterIntent(
            controller=controller,
            source_ref=source_ref,
            damage_source_ref=damage_source_ref,
            recipient_ref=recipient_ref,
            damage_amount=damage_amount,
            is_combat=is_combat,
            can_be_prevented=can_be_prevented,
            source_is_creature=source_is_creature,
            source_types=source_types,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="ironscale_hydra_replacement"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(intent,),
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
            f"{IRONSCALE_HYDRA_NAME} has no interactive choice to complete"
        )


P2_B7_17_CHOICE_HANDLERS = (
    RookieMistakeChoiceHandler(),
    IronscaleHydraChoiceHandler(),
)


__all__ = [
    "P2_B2_22_CHOICE_HANDLERS",
    "SusanForemanPlanarChoiceHandler",
    "TeganBraveHeartChoiceHandler",
    "GrellPhilosopherChoiceHandler",
    "HauntedOneTapChoiceHandler",
    "HauntedOneUndyingChoiceHandler",
    "P2_B3_40_CHOICE_HANDLERS",
]
