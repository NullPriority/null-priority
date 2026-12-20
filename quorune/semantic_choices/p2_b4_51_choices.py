"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-171``
(``p2-b4-51``).

1. ``FromTheAshesChoiceHandler`` — Destroys all nonbasic lands simultaneously
   (respecting indestructible), queues per-controller basic land searches in
   APNAP order, and queues a final shuffle for players who searched.
2. ``FromTheAshesSearchChoiceHandler`` — Optional ``actor_private`` library
   search for up to ``max_search`` basic land cards (fail-to-find supported).
3. ``FromTheAshesShuffleChoiceHandler`` — Auto-continues with
   ``FromTheAshesShuffleIntent`` shuffling only players who searched.
4. ``MagusOfTheArenaChoiceHandler`` — Controller picks their target creature
   first, then chosen opponent picks a target creature they control (tapped
   creatures legal); resolves tap and fight.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_51_runtime import (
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


def _resolve_actor(effect: Mapping[str, Any], context: Any) -> str:
    actor = str(effect.get("_actor") or effect.get("player") or getattr(context, "actor", "") or "")
    if actor == "$controller":
        return str(getattr(context, "actor", "") or "")
    return actor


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

__all__ = [
    "FromTheAshesChoiceHandler",
    "FromTheAshesSearchChoiceHandler",
    "FromTheAshesShuffleChoiceHandler",
    "MagusOfTheArenaChoiceHandler",
    "P2_B4_51_CHOICE_HANDLERS",
]
