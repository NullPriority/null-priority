"""Consolidated P2 Stage B choices module: damage_removal_06_choices.

Bundles: p2_b4_51_choices, p2_b7_23_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_ashes_magus_runtime import (
    FROM_THE_ASHES_CAPABILITY,
    FROM_THE_ASHES_HANDLER_ID,
    FROM_THE_ASHES_NAME,
    FROM_THE_ASHES_OP,
    FROM_THE_ASHES_SEARCH_HANDLER_ID,
    FROM_THE_ASHES_SEARCH_OP,
    FROM_THE_ASHES_SHUFFLE_HANDLER_ID,
    FROM_THE_ASHES_SHUFFLE_OP,
    FromTheAshesDestroyIntent,
    FromTheAshesSearchIntent,
    FromTheAshesShuffleIntent,
    MAGUS_OF_THE_ARENA_CAPABILITY,
    MAGUS_OF_THE_ARENA_HANDLER_ID,
    MAGUS_OF_THE_ARENA_NAME,
    MAGUS_OF_THE_ARENA_OP,
    MagusOfTheArenaFightIntent,
    _apnap_players,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    basic_land_refs_in_library,
    destroyable_nonbasic_lands_by_controller,
    legal_creatures_controlled_by,
    legal_opponents_for,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_resolve_actor_d65c6cbd as _resolve_actor
from ..semantic_runtime.damage_removal_draconic_riddle_runtime import (
    DRACONIC_ROAR_BONUS_DAMAGE,
    DRACONIC_ROAR_CAPABILITY,
    DRACONIC_ROAR_DAMAGE,
    DRACONIC_ROAR_HANDLER_ID,
    DRACONIC_ROAR_NAME,
    DRACONIC_ROAR_OP,
    DRACONIC_ROAR_REVEAL_CAPABILITY,
    DRACONIC_ROAR_REVEAL_HANDLER_ID,
    DRACONIC_ROAR_REVEAL_OP,
    RIDDLE_OF_LIGHTNING_CAPABILITY,
    RIDDLE_OF_LIGHTNING_HANDLER_ID,
    RIDDLE_OF_LIGHTNING_NAME,
    RIDDLE_OF_LIGHTNING_OP,
    RIDDLE_OF_LIGHTNING_SCRY_AMOUNT,
    DraconicRoarIntent,
    DraconicRoarRevealCostIntent,
    RiddleOfLightningIntent,
    draconic_roar_cast_rider,
    draconic_roar_controls_dragon,
    draconic_roar_dragon_hand_refs,
    draconic_roar_legal_creature_refs,
    riddle_legal_target_tokens,
    riddle_top_library_refs,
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


# === p2_b4_51_choices ===
def _resolve_source_ids(effect: Mapping[str, Any], context: Any) -> tuple[str, str]:
    source_ref = str(effect.get("_source_ref") or "")
    source_oid = str(effect.get("_source_object_id") or "")
    if source_ref and not source_oid:
        card = _card_by_object_id_or_ref(context, source_ref)
        if card is not None:
            source_oid = str(getattr(card, "object_id", "") or "")
    elif source_oid and not source_ref:
        card = _card_by_object_id_or_ref(context, source_oid)
        if card is not None:
            source_ref = str(getattr(card, "ref", "") or "")
    return source_oid, source_ref




def _extract_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        return tuple(str(x) for x in response if x is not None and str(x))
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "target_refs", "refs", "chosen_ref", "target_ref", "object_ref"):
            if key in response:
                return _extract_refs(response[key], field_name)
        return ()
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_optional_ref(response: Any, field_name: str) -> str | None:
    refs = _extract_refs(response, field_name)
    return refs[0] if refs else None


# ---------------------------------------------------------------------------
# 1. From the Ashes — destroy phase + queue APNAP searches + shuffle
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromTheAshesChoiceHandler:
    operation: str = FROM_THE_ASHES_OP
    handler_id: str = FROM_THE_ASHES_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.destroy_nonbasic_lands_basic_search"
    rule_references: tuple[str, ...] = ("101.4", "608.2f", "701.7", "701.19", "701.20")
    capability_dependencies: tuple[str, ...] = (FROM_THE_ASHES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_51_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "from_the_ashes_destroy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_171",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_51_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_51_version for From the Ashes")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        grouped = destroyable_nonbasic_lands_by_controller(context)
        ordered_controllers = _apnap_players(context, list(grouped.keys()))
        destroyed_counts = tuple((ctrl, len(grouped[ctrl])) for ctrl in ordered_controllers)
        target_oids = tuple(oid for ctrl in ordered_controllers for oid in grouped[ctrl])

        intent = FromTheAshesDestroyIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            destroyed_counts=destroyed_counts,
            target_object_ids=target_oids,
            turn_sequence=turn_seq,
        )

        prepend: list[FrozenMap] = []
        for ctrl, count in destroyed_counts:
            prepend.append(
                FrozenMap(
                    {
                        "op": FROM_THE_ASHES_SEARCH_OP,
                        "p2_b4_51_version": 1,
                        "player": ctrl,
                        "_actor": ctrl,
                        "_source_object_id": source_oid,
                        "_source_ref": source_ref,
                        "max_search": count,
                    }
                )
            )
        if ordered_controllers:
            prepend.append(
                FrozenMap(
                    {
                        "op": FROM_THE_ASHES_SHUFFLE_OP,
                        "p2_b4_51_version": 1,
                        "player": actor,
                        "_actor": actor,
                        "_source_object_id": source_oid,
                        "_source_ref": source_ref,
                        "affected_players": ordered_controllers,
                    }
                )
            )

        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="from_the_ashes_destroy_and_queue_searches",
                prepend_effects=tuple(prepend),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. From the Ashes — per-player optional basic land search
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromTheAshesSearchChoiceHandler:
    operation: str = FROM_THE_ASHES_SEARCH_OP
    handler_id: str = FROM_THE_ASHES_SEARCH_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.from_the_ashes_library_search"
    rule_references: tuple[str, ...] = ("701.19", "701.19b", "701.20")
    capability_dependencies: tuple[str, ...] = (FROM_THE_ASHES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_51_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "max_search",
        "selected_refs",
        "did_search",
    )
    private_data: tuple[str, ...] = ("library_basic_land_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "max_search",
    )
    mutation_path: tuple[str, ...] = ("cards.zone", "players.stats")
    replay_fixture: str = "from_the_ashes_search"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_171",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_51_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_51_version for From the Ashes search")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        max_search = max(0, int(effect.get("max_search", 0) or 0))
        turn_seq = _current_turn_sequence(context)

        if "selected_refs" in effect or "did_search" in effect:
            selected = _extract_refs(effect.get("selected_refs"), "selected_refs")
            if len(selected) > max_search:
                raise SemanticChoiceError(
                    f"Too many basic lands selected for {FROM_THE_ASHES_NAME}: {len(selected)} > {max_search}"
                )
            did_search = bool(effect.get("did_search")) if "did_search" in effect else bool(selected)
            if selected:
                legal = basic_land_refs_in_library(context, actor)
                for ref in selected:
                    if ref not in legal:
                        raise SemanticChoiceError(f"Illegal basic land ref for {FROM_THE_ASHES_NAME}: {ref}")
            intent = FromTheAshesSearchIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                max_search=max_search,
                selected_refs=selected,
                did_search=did_search,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_from_the_ashes_search",
                    prepend_effects=(),
                ),
            )

        legal = basic_land_refs_in_library(context, actor)
        if max_search <= 0:
            intent = FromTheAshesSearchIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                max_search=0,
                selected_refs=(),
                did_search=False,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_search_allowance",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="selected_refs",
            legal_refs=legal,
            zones=("library",),
            minimum=0,
            maximum=min(max_search, len(legal)) if legal else 0,
            optional=True,
            distinct=True,
            visibility="actor_private",
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{FROM_THE_ASHES_NAME}: You may search your library for up to "
                f"{max_search} basic land card(s) and put them onto the battlefield."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": FROM_THE_ASHES_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "max_search": max_search,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": FROM_THE_ASHES_SEARCH_OP,
                    "p2_b4_51_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "max_search": max_search,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        max_search = max(0, int(effect.get("max_search", 0) or 0))
        turn_seq = _current_turn_sequence(context)

        declined = False
        explicit_did_search: bool | None = None
        if isinstance(response, Mapping):
            if response.get("decline") is True or response.get("skip") is True:
                declined = True
            if "did_search" in response:
                explicit_did_search = bool(response.get("did_search"))

        selected = () if declined else _extract_refs(response, "selected_refs")
        if len(selected) > max_search:
            raise SemanticChoiceError(
                f"Too many basic lands selected for {FROM_THE_ASHES_NAME}: {len(selected)} > {max_search}"
            )
        if selected:
            legal = basic_land_refs_in_library(context, actor)
            for ref in selected:
                if ref not in legal:
                    raise SemanticChoiceError(f"Illegal basic land ref for {FROM_THE_ASHES_NAME}: {ref}")

        if declined:
            did_search = False
        elif explicit_did_search is not None:
            did_search = explicit_did_search or bool(selected)
        else:
            did_search = bool(selected)

        intent = FromTheAshesSearchIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            max_search=max_search,
            selected_refs=selected,
            did_search=did_search,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. From the Ashes — shuffle players who searched
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FromTheAshesShuffleChoiceHandler:
    operation: str = FROM_THE_ASHES_SHUFFLE_OP
    handler_id: str = FROM_THE_ASHES_SHUFFLE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.from_the_ashes_shuffle"
    rule_references: tuple[str, ...] = ("701.20",)
    capability_dependencies: tuple[str, ...] = (FROM_THE_ASHES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_51_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "affected_players",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("players.zones", "players.stats")
    replay_fixture: str = "from_the_ashes_shuffle"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_171",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_51_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_51_version for From the Ashes shuffle")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        affected = tuple(str(s) for s in (effect.get("affected_players") or ()))
        turn_seq = _current_turn_sequence(context)
        intent = FromTheAshesShuffleIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            affected_players=affected,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="from_the_ashes_shuffle_searched_players",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        return SemanticChoiceCompletion(intents=(), prepend_effects=())


# ---------------------------------------------------------------------------
# 4. Magus of the Arena — tap target creature you control and opponent's
#    choice creature they control; they fight
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MagusOfTheArenaChoiceHandler:
    operation: str = MAGUS_OF_THE_ARENA_OP
    handler_id: str = MAGUS_OF_THE_ARENA_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.tap_and_fight"
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "701.12", "701.21")
    capability_dependencies: tuple[str, ...] = (MAGUS_OF_THE_ARENA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_51_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
        "own_target_ref",
        "own_target_object_id",
        "opponent_seat",
        "opponent_target_ref",
        "opponent_target_object_id",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "own_target_ref",
        "opponent_seat",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.tapped", "cards.marked_damage", "players.stats")
    replay_fixture: str = "magus_of_the_arena_fight"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_171",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_51_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_51_version for Magus of the Arena")
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)

        own_target_ref = str(effect.get("own_target_ref") or "")
        own_target_oid = str(effect.get("own_target_object_id") or "")
        opponent_seat = str(effect.get("opponent_seat") or "")
        opp_target_ref = str(effect.get("opponent_target_ref") or "")
        opp_target_oid = str(effect.get("opponent_target_object_id") or "")

        if own_target_ref and not own_target_oid:
            card = _card_by_object_id_or_ref(context, own_target_ref)
            if card is not None:
                own_target_oid = str(getattr(card, "object_id", "") or "")
        if opp_target_ref and not opp_target_oid:
            card = _card_by_object_id_or_ref(context, opp_target_ref)
            if card is not None:
                opp_target_oid = str(getattr(card, "object_id", "") or "")

        # Pre-supplied resolution path (supports fizzle / one-target-left tests).
        if ("own_target_ref" in effect and "opponent_target_ref" in effect) or (
            own_target_ref and opp_target_ref
        ):
            intent = MagusOfTheArenaFightIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                own_target_ref=own_target_ref,
                own_target_object_id=own_target_oid,
                opponent_seat=opponent_seat,
                opponent_target_ref=opp_target_ref,
                opponent_target_object_id=opp_target_oid,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_magus_of_the_arena_targets",
                    prepend_effects=(),
                ),
            )

        # Step 1: Controller chooses a target creature they control first (ruling 2007-02-01).
        if not own_target_ref:
            own_legal = legal_creatures_controlled_by(context, actor)
            if not own_legal:
                intent = MagusOfTheArenaFightIntent(
                    controller=actor,
                    source_ref=source_ref,
                    source_object_id=source_oid,
                    own_target_ref="",
                    opponent_seat=opponent_seat,
                    opponent_target_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_own_creatures",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="own_target_ref",
                legal_refs=own_legal,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
                controller_relation="self",
            )
            request = SemanticChoiceRequest(
                prompt=f"{MAGUS_OF_THE_ARENA_NAME}: Choose target creature you control.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": MAGUS_OF_THE_ARENA_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "own_target_ref": "",
                        "opponent_seat": opponent_seat,
                        "legal_refs": own_legal,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": MAGUS_OF_THE_ARENA_OP,
                        "p2_b4_51_version": 1,
                        "_actor": actor,
                        "_source_object_id": source_oid,
                        "_source_ref": source_ref,
                        "opponent_seat": opponent_seat,
                    }
                ),
                preparation_intents=(),
                auto_continue=None,
            )

        # Step 2: Chosen opponent chooses a target creature they control.
        if not opponent_seat:
            opponents = legal_opponents_for(context, actor)
            opponent_seat = next(
                (opp for opp in opponents if legal_creatures_controlled_by(context, opp)),
                opponents[0] if opponents else "",
            )
        opp_legal = legal_creatures_controlled_by(context, opponent_seat) if opponent_seat else ()
        if not opp_legal:
            intent = MagusOfTheArenaFightIntent(
                controller=actor,
                source_ref=source_ref,
                source_object_id=source_oid,
                own_target_ref=own_target_ref,
                own_target_object_id=own_target_oid,
                opponent_seat=opponent_seat,
                opponent_target_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=None,
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent_creatures",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="opponent_target_ref",
            legal_refs=opp_legal,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
            controller_relation="opponent",
        )
        request = SemanticChoiceRequest(
            prompt=f"{MAGUS_OF_THE_ARENA_NAME}: {opponent_seat} chooses target creature they control.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": MAGUS_OF_THE_ARENA_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "own_target_ref": own_target_ref,
                    "opponent_seat": opponent_seat,
                    "legal_refs": opp_legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAGUS_OF_THE_ARENA_OP,
                    "p2_b4_51_version": 1,
                    "_actor": actor,
                    "_source_object_id": source_oid,
                    "_source_ref": source_ref,
                    "own_target_ref": own_target_ref,
                    "own_target_object_id": own_target_oid,
                    "opponent_seat": opponent_seat,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        actor = _resolve_actor(effect, context)
        source_oid, source_ref = _resolve_source_ids(effect, context)
        turn_seq = _current_turn_sequence(context)
        own_target_ref = str(effect.get("own_target_ref") or "")
        own_target_oid = str(effect.get("own_target_object_id") or "")
        opponent_seat = str(effect.get("opponent_seat") or "")

        if not own_target_ref:
            chosen_own = _extract_optional_ref(response, "own_target_ref")
            own_legal = legal_creatures_controlled_by(context, actor)
            if not chosen_own or chosen_own not in own_legal:
                raise SemanticChoiceError(f"Illegal own target creature for {MAGUS_OF_THE_ARENA_NAME}: {chosen_own}")
            card = _card_by_object_id_or_ref(context, chosen_own)
            chosen_own_oid = str(getattr(card, "object_id", "") or "") if card is not None else ""
            if not opponent_seat:
                opponents = legal_opponents_for(context, actor)
                opponent_seat = next(
                    (opp for opp in opponents if legal_creatures_controlled_by(context, opp)),
                    opponents[0] if opponents else "",
                )
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": MAGUS_OF_THE_ARENA_OP,
                            "p2_b4_51_version": 1,
                            "player": actor,
                            "_actor": actor,
                            "_source_object_id": source_oid,
                            "_source_ref": source_ref,
                            "own_target_ref": chosen_own,
                            "own_target_object_id": chosen_own_oid,
                            "opponent_seat": opponent_seat,
                        }
                    ),
                ),
            )

        chosen_opp = _extract_optional_ref(response, "opponent_target_ref")
        opp_legal = legal_creatures_controlled_by(context, opponent_seat) if opponent_seat else ()
        if not chosen_opp or chosen_opp not in opp_legal:
            raise SemanticChoiceError(
                f"Illegal opponent target creature for {MAGUS_OF_THE_ARENA_NAME}: {chosen_opp}"
            )
        opp_card = _card_by_object_id_or_ref(context, chosen_opp)
        chosen_opp_oid = str(getattr(opp_card, "object_id", "") or "") if opp_card is not None else ""

        intent = MagusOfTheArenaFightIntent(
            controller=actor,
            source_ref=source_ref,
            source_object_id=source_oid,
            own_target_ref=own_target_ref,
            own_target_object_id=own_target_oid,
            opponent_seat=opponent_seat,
            opponent_target_ref=chosen_opp,
            opponent_target_object_id=chosen_opp_oid,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_51_CHOICE_HANDLERS = (
    FromTheAshesChoiceHandler(),
    FromTheAshesSearchChoiceHandler(),
    FromTheAshesShuffleChoiceHandler(),
    MagusOfTheArenaChoiceHandler(),
)


# === p2_b7_23_choices ===
def _extract_optional_single_ref(response: Any, field_name: str) -> str | None:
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
            f"Expected at most 1 object ref for '{field_name}', got {response!r}"
        )
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_optional_single_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(
        f"Expected optional single object ref for '{field_name}', got {response!r}"
    )


def _extract_single_ref(response: Any, field_name: str) -> str:
    ref = _extract_optional_single_ref(response, field_name)
    if not ref:
        raise SemanticChoiceError(
            f"Expected single object ref for '{field_name}', got {response!r}"
        )
    return ref


def _extract_ref_list(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)) and all(isinstance(r, str) for r in response):
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "bottom_order", "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_ref_list(response[key], field_name)
        return ()
    raise SemanticChoiceError(
        f"Expected list of refs for '{field_name}', got {response!r}"
    )


def _extract_target_token(response: Any) -> str:
    if isinstance(response, str) and response:
        return response
    if isinstance(response, Mapping):
        for key in ("target_token", "target", "value", "choice"):
            val = response.get(key)
            if isinstance(val, str) and val:
                return val
    raise SemanticChoiceError(f"Expected target token string, got {response!r}")


def _parse_target_token(token: str) -> tuple[str, str | None, str | None]:
    if token.startswith("player:"):
        return "player", None, token[len("player:"):]
    if token.startswith("card:"):
        return "card", token[len("card:"):], None
    raise SemanticChoiceError(f"Invalid target token format: {token!r}")


# ---------------------------------------------------------------------------
# Draconic Roar — additional cost reveal
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DraconicRoarRevealCostChoiceHandler:
    handler_id: str = DRACONIC_ROAR_REVEAL_HANDLER_ID
    operation: str = DRACONIC_ROAR_REVEAL_OP
    capability: str = DRACONIC_ROAR_REVEAL_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 118.8",
        "CR 400.7",
        "CR 601.2b",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (DRACONIC_ROAR_REVEAL_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        controlled_on_cast = bool(
            effect["controlled_dragon_on_cast"]
            if "controlled_dragon_on_cast" in effect
            else draconic_roar_controls_dragon(host_or_query, controller)
        )

        if "revealed_dragon_ref" in effect:
            rev_ref = str(effect["revealed_dragon_ref"]) if effect["revealed_dragon_ref"] else None
            intent = DraconicRoarRevealCostIntent(
                controller=controller,
                source_ref=source_ref,
                revealed_dragon_ref=rev_ref,
                controlled_dragon_on_cast=controlled_on_cast,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="reveal_cost_already_specified"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        dragon_refs = draconic_roar_dragon_hand_refs(host_or_query, controller)
        if not dragon_refs:
            intent = DraconicRoarRevealCostIntent(
                controller=controller,
                source_ref=source_ref,
                revealed_dragon_ref=None,
                controlled_dragon_on_cast=controlled_on_cast,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_dragon_cards_in_hand"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{DRACONIC_ROAR_NAME}: As an additional cost to cast this spell, "
                "you may reveal a Dragon card from your hand."
            ),
            choice=ObjectChoice(
                field_name="revealed_dragon_ref",
                zones=("hand",),
                legal_refs=dragon_refs,
                minimum=0,
                maximum=min(1, len(dragon_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRACONIC_ROAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_dragon_on_cast": controlled_on_cast,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "controlled_dragon_on_cast": controlled_on_cast,
                }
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
        controlled_on_cast = bool(effect.get("controlled_dragon_on_cast", False))
        rev_ref = _extract_optional_single_ref(response, "revealed_dragon_ref")
        if rev_ref is not None and rev_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal Dragon reveal choice for {DRACONIC_ROAR_NAME}: {rev_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DraconicRoarRevealCostIntent(
                    controller=controller,
                    source_ref=source_ref,
                    revealed_dragon_ref=rev_ref,
                    controlled_dragon_on_cast=controlled_on_cast,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Draconic Roar — spell resolution
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class DraconicRoarChoiceHandler:
    handler_id: str = DRACONIC_ROAR_HANDLER_ID
    operation: str = DRACONIC_ROAR_OP
    capability: str = DRACONIC_ROAR_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 120.3",
        "CR 400.7",
        "CR 608.2b",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (DRACONIC_ROAR_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        damage = int(effect.get("damage", DRACONIC_ROAR_DAMAGE))
        bonus_damage = int(effect.get("bonus_damage", DRACONIC_ROAR_BONUS_DAMAGE))

        rider = draconic_roar_cast_rider(host_or_query, controller, source_ref)
        revealed_dragon = bool(
            effect.get("revealed_dragon")
            or (rider.get("revealed_dragon") if rider else False)
        )
        revealed_dragon_ref = (
            str(effect["revealed_dragon_ref"])
            if effect.get("revealed_dragon_ref")
            else (rider.get("revealed_dragon_ref") if rider else None)
        )
        controlled_on_cast = bool(
            effect["controlled_dragon_on_cast"]
            if "controlled_dragon_on_cast" in effect
            else (
                rider.get("controlled_dragon_on_cast")
                if rider
                else draconic_roar_controls_dragon(host_or_query, controller)
            )
        )

        target_ref = effect.get("target_ref")
        if target_ref:
            intent = DraconicRoarIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=str(target_ref),
                revealed_dragon=revealed_dragon,
                revealed_dragon_ref=revealed_dragon_ref,
                controlled_dragon_on_cast=controlled_on_cast,
                damage=damage,
                bonus_damage=bonus_damage,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_already_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        legal_creatures = draconic_roar_legal_creature_refs(host_or_query)
        if not legal_creatures:
            intent = DraconicRoarIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=None,
                revealed_dragon=revealed_dragon,
                revealed_dragon_ref=revealed_dragon_ref,
                controlled_dragon_on_cast=controlled_on_cast,
                damage=damage,
                bonus_damage=bonus_damage,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=f"{DRACONIC_ROAR_NAME}: Choose target creature to deal {damage} damage to.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_creatures,
                minimum=1,
                maximum=min(1, len(legal_creatures)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": DRACONIC_ROAR_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "revealed_dragon": revealed_dragon,
                    "controlled_dragon_on_cast": controlled_on_cast,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "revealed_dragon": revealed_dragon,
                    "revealed_dragon_ref": revealed_dragon_ref,
                    "controlled_dragon_on_cast": controlled_on_cast,
                    "damage": damage,
                    "bonus_damage": bonus_damage,
                }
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
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature target for {DRACONIC_ROAR_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                DraconicRoarIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    revealed_dragon=bool(effect.get("revealed_dragon", False)),
                    revealed_dragon_ref=effect.get("revealed_dragon_ref"),
                    controlled_dragon_on_cast=bool(effect.get("controlled_dragon_on_cast", False)),
                    damage=int(effect.get("damage", DRACONIC_ROAR_DAMAGE)),
                    bonus_damage=int(effect.get("bonus_damage", DRACONIC_ROAR_BONUS_DAMAGE)),
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Riddle of Lightning
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RiddleOfLightningChoiceHandler:
    handler_id: str = RIDDLE_OF_LIGHTNING_HANDLER_ID
    operation: str = RIDDLE_OF_LIGHTNING_OP
    capability: str = RIDDLE_OF_LIGHTNING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.4",
        "CR 120.3",
        "CR 202.3",
        "CR 401.4",
        "CR 608.2b",
        "CR 701.16",
        "CR 701.18",
    )
    capability_dependencies: tuple[str, ...] = (RIDDLE_OF_LIGHTNING_CAPABILITY,)

    def _resolve_target_from_effect(
        self,
        effect: Mapping[str, Any],
    ) -> tuple[str, str | None, str | None]:
        if effect.get("target_token"):
            return _parse_target_token(str(effect["target_token"]))
        target_kind = str(effect.get("target_kind") or "")
        if target_kind == "player" and effect.get("target_seat"):
            return "player", None, str(effect["target_seat"])
        if target_kind == "card" and effect.get("target_ref"):
            return "card", str(effect["target_ref"]), None
        if effect.get("target_seat"):
            return "player", None, str(effect["target_seat"])
        if effect.get("target_ref"):
            return "card", str(effect["target_ref"]), None
        return "", None, None

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        scry_amount = int(effect.get("scry_amount", RIDDLE_OF_LIGHTNING_SCRY_AMOUNT))

        target_kind, target_ref, target_seat = self._resolve_target_from_effect(effect)

        # Step 1: Choose any target if not already bound.
        if not target_kind:
            legal_tokens = riddle_legal_target_tokens(host_or_query)
            if not legal_tokens:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="no_legal_targets"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(),
                )
            request = SemanticChoiceRequest(
                prompt=f"{RIDDLE_OF_LIGHTNING_NAME}: Choose any target.",
                choice=ScalarChoice(
                    field_name="target_token",
                    legal_values=legal_tokens,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": RIDDLE_OF_LIGHTNING_NAME,
                        "capability": self.capability,
                        "controller": controller,
                        "source_ref": source_ref,
                        "step": "choose_target",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "scry_amount": scry_amount,
                        "_step": "choose_target",
                    }
                ),
            )

        # Step 2: Scry 3 (choose which top cards go to the bottom of the library).
        top_refs = riddle_top_library_refs(host_or_query, controller, scry_amount)
        if not top_refs:
            intent = RiddleOfLightningIntent(
                controller=controller,
                source_ref=source_ref,
                target_kind=target_kind,
                target_ref=target_ref,
                target_seat=target_seat,
                scry_amount=scry_amount,
                top_order=(),
                bottom_order=(),
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="library_empty"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        if "bottom_order" in effect or "top_order" in effect:
            bottom_order = tuple(str(r) for r in (effect.get("bottom_order") or ()))
            top_order = tuple(str(r) for r in (effect.get("top_order") or ()))
            intent = RiddleOfLightningIntent(
                controller=controller,
                source_ref=source_ref,
                target_kind=target_kind,
                target_ref=target_ref,
                target_seat=target_seat,
                scry_amount=scry_amount,
                top_order=top_order,
                bottom_order=bottom_order,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="scry_order_already_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{RIDDLE_OF_LIGHTNING_NAME}: Scry {len(top_refs)}. "
                "Choose any number of cards to put on the bottom of your library; "
                "the rest stay on top in any order."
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
                    "card_name": RIDDLE_OF_LIGHTNING_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_kind": target_kind,
                    "target_ref": target_ref,
                    "target_seat": target_seat,
                    "scry_count": len(top_refs),
                    "step": "scry",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_kind": target_kind,
                    "target_ref": target_ref,
                    "target_seat": target_seat,
                    "scry_amount": scry_amount,
                    "_step": "scry",
                }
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
        scry_amount = int(effect.get("scry_amount", RIDDLE_OF_LIGHTNING_SCRY_AMOUNT))
        step = str(effect.get("_step") or "scry")

        if step == "choose_target":
            token = _extract_target_token(response)
            if token not in request.choice.legal_values:
                raise SemanticChoiceError(
                    f"Illegal target for {RIDDLE_OF_LIGHTNING_NAME}: {token!r}"
                )
            target_kind, target_ref, target_seat = _parse_target_token(token)
            next_effect: dict[str, Any] = {
                "op": self.operation,
                "controller": controller,
                "source_ref": source_ref,
                "target_kind": target_kind,
                "target_ref": target_ref,
                "target_seat": target_seat,
                "scry_amount": scry_amount,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(next_effect),),
            )

        legal_refs = request.choice.legal_refs
        bottom_refs = _extract_ref_list(response, "bottom_refs")
        if len(set(bottom_refs)) != len(bottom_refs):
            raise SemanticChoiceError(
                f"Duplicate card refs in scry bottom selection for {RIDDLE_OF_LIGHTNING_NAME}"
            )
        for ref in bottom_refs:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal scry card ref for {RIDDLE_OF_LIGHTNING_NAME}: {ref!r}"
                )

        bottom_set = set(bottom_refs)
        default_top = tuple(r for r in legal_refs if r not in bottom_set)
        top_order = default_top
        if isinstance(response, Mapping) and "top_order" in response:
            raw_top = response.get("top_order")
            if isinstance(raw_top, (list, tuple)) and all(isinstance(r, str) for r in raw_top):
                cand_top = tuple(raw_top)
                if set(cand_top) != set(default_top) or len(cand_top) != len(default_top):
                    raise SemanticChoiceError(
                        f"Illegal scry top_order for {RIDDLE_OF_LIGHTNING_NAME}: {raw_top!r}"
                    )
                top_order = cand_top

        target_kind = str(effect.get("target_kind") or "")
        target_ref = effect.get("target_ref")
        target_seat = effect.get("target_seat")
        return SemanticChoiceCompletion(
            intents=(
                RiddleOfLightningIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_kind=target_kind,
                    target_ref=str(target_ref) if target_ref else None,
                    target_seat=str(target_seat) if target_seat else None,
                    scry_amount=scry_amount,
                    top_order=top_order,
                    bottom_order=bottom_refs,
                ),
            ),
        )


P2_B7_23_CHOICE_HANDLERS = (
    DraconicRoarRevealCostChoiceHandler(),
    DraconicRoarChoiceHandler(),
    RiddleOfLightningChoiceHandler(),
)


__all__ = [
    "FromTheAshesChoiceHandler",
    "FromTheAshesSearchChoiceHandler",
    "FromTheAshesShuffleChoiceHandler",
    "MagusOfTheArenaChoiceHandler",
    "P2_B4_51_CHOICE_HANDLERS",
]
