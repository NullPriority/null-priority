"""Consolidated P2 Stage B choices module: tokens_counters_06_choices.

Bundles: p2_b2_30_choices, p2_b4_29_choices, p2_b4_30_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_13_runtime import (
    FLOOD_OF_MARS_HANDLER_ID,
    FLOOD_OF_MARS_NAME,
    FLOOD_OF_MARS_OP,
    FLOOD_OF_MARS_RUNTIME_DEPS,
    FloodOfMarsAttackIntent,
    GENESIS_CH4_HANDLER_ID,
    GENESIS_CH4_OP,
    GENESIS_CH4_RUNTIME_DEPS,
    GENESIS_CHOICE_DESTROY_DALEKS,
    GENESIS_CHOICE_DESTROY_NON_DALEKS,
    GENESIS_NAME,
    GenesisCh4VillainousIntent,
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
from .semantic_choice_helpers_01 import shared_is_targetable_by_9f2f4d26 as _is_targetable_by
from ..semantic_runtime.tokens_counters_netherborn_selective_runtime import (
    NETHERBORN_ALTAR_CAPABILITY,
    NETHERBORN_ALTAR_HANDLER_ID,
    NETHERBORN_ALTAR_NAME,
    NETHERBORN_ALTAR_OP,
    SELECTIVE_ADAPTATION_CAPABILITY,
    SELECTIVE_ADAPTATION_HANDLER_ID,
    SELECTIVE_ADAPTATION_KEYWORDS,
    SELECTIVE_ADAPTATION_NAME,
    SELECTIVE_ADAPTATION_OP,
    SELECTIVE_ADAPTATION_REVEAL_COUNT,
    NetherbornAltarIntent,
    SelectiveAdaptationIntent,
    _card_by_object_id_or_ref,
    _current_turn_sequence,
    card_selective_adaptation_keywords,
    commanders_in_command_zone,
    default_selective_adaptation_assignments,
    top_library_cards,
    validate_selective_adaptation_assignments,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.tokens_counters_03_runtime import (
    TAYAM_ACTIVATE_CAPABILITY,
    TAYAM_ACTIVATE_HANDLER_ID,
    TAYAM_ACTIVATE_OP,
    TAYAM_ETB_CAPABILITY,
    TAYAM_ETB_HANDLER_ID,
    TAYAM_ETB_OP,
    TAYAM_NAME,
    ZENITH_FLARE_CAPABILITY,
    ZENITH_FLARE_HANDLER_ID,
    ZENITH_FLARE_NAME,
    ZENITH_FLARE_OP,
    TayamEtbVigilanceCounterIntent,
    TayamMillReturnIntent,
    TayamPayAndMillIntent,
    TayamReturnPermanentIntent,
    ZenithFlareIntent,
    eligible_tayam_graveyard_cards,
    legal_zenith_flare_targets,
    normalize_counter_removals,
)


# === p2_b2_30_choices ===
def _reason(continuation: Any, default: str) -> str:
    frame = getattr(continuation, "semantic_frame", None)
    label = getattr(frame, "label", None)
    return str(label) if isinstance(label, str) and label else default




def _is_creature_or_land_row(row: Any) -> bool:
    types = {str(t).casefold() for t in row.types}
    return "creature" in types or "land" in types


# ---------------------------------------------------------------------------
# 1. Genesis of the Daleks — Chapter IV
# ---------------------------------------------------------------------------

def _genesis_options(stack_ref: str, opponent: str, controller: str) -> tuple[str, str]:
    return (
        (
            f"A. Destroy all Dalek creatures and each of {controller}'s opponents loses life "
            f"equal to the total power of Daleks that died this turn ({stack_ref}/{opponent})"
        ),
        f"B. Destroy all non-Dalek creatures ({stack_ref}/{opponent})",
    )


@dataclass(frozen=True, slots=True)
class GenesisCh4VillainousChoiceHandler:
    requires_round_responder: bool = True
    operation: str = GENESIS_CH4_OP
    handler_id: str = GENESIS_CH4_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("700.4", "701.8", "701.55a", "701.55b", "714.2b")
    capability_dependencies: tuple[str, ...] = GENESIS_CH4_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_30_version",
        "player",
        "controller",
        "opponent",
        "target_opponent",
        "started",
        "stack_ref",
        "_opponent_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("prompt", "legal_actions.choice_schema.legal_values")
    mutation_path: tuple[str, ...] = ("GenesisCh4VillainousIntent",)
    replay_fixture: str = "genesis-of-the-daleks-ch4"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_45",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        controller = context.stack_controller
        if "started" not in effect:
            if context.actor != controller or controller not in context.query.active_seats:
                raise SemanticChoiceError(
                    f"Only the resolving controller starts {GENESIS_NAME} chapter IV"
                )
            preset_opponent = effect.get("target_opponent")
            if isinstance(preset_opponent, str) and preset_opponent != controller:
                if preset_opponent not in context.query.active_seats:
                    return SemanticChoicePreparation(
                        request=None,
                        continuation_effect=FrozenMap(dict(effect)),
                        auto_continue=AutoContinue(reason="Target opponent is no longer in the game."),
                    )
                round_eff = FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "opponent": preset_opponent,
                    "player": preset_opponent,
                    "started": True,
                    "stack_ref": context.stack_ref,
                })
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason=f"Offer {GENESIS_NAME} villainous choice to {preset_opponent}",
                        prepend_effects=(round_eff,),
                    ),
                )
            opponents = tuple(sorted(p for p in context.query.active_seats if p != controller))
            if not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(reason=f"No legal opponent for {GENESIS_NAME} chapter IV."),
                )
            if len(opponents) == 1:
                chosen = opponents[0]
                round_eff = FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "opponent": chosen,
                    "player": chosen,
                    "started": True,
                    "stack_ref": context.stack_ref,
                })
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(dict(effect)),
                    auto_continue=AutoContinue(
                        reason=f"Offer {GENESIS_NAME} villainous choice to {chosen}",
                        prepend_effects=(round_eff,),
                    ),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{GENESIS_NAME} (IV): Choose target opponent to face a villainous choice.",
                    choice=ScalarChoice("value", opponents),
                    public_context=FrozenMap({"stack_ref": context.stack_ref}),
                ),
                continuation_effect=FrozenMap({
                    **dict(effect),
                    "controller": controller,
                    "stack_ref": context.stack_ref,
                    "_opponent_candidates": opponents,
                }),
            )

        opponent = effect.get("opponent")
        if (
            type(opponent) is not str
            or effect.get("stack_ref") != context.stack_ref
            or context.actor != opponent
        ):
            raise SemanticChoiceError(f"Wrong actor for {GENESIS_NAME} villainous choice")
        if opponent not in context.query.active_seats:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="Target opponent departed."),
            )
        options = _genesis_options(context.stack_ref, opponent, str(effect["controller"]))
        # Scryfall 2023-10-13: Both options are always legal even if impossible.
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{GENESIS_NAME} (IV): Face a villainous choice — destroy all Dalek creatures "
                    f"and each of {effect['controller']}'s opponents loses life equal to the total "
                    f"power of Daleks that died this turn, or destroy all non-Dalek creatures."
                ),
                choice=ScalarChoice("value", options),
                public_context=FrozenMap({
                    "opponent": opponent,
                    "controller": str(effect["controller"]),
                    "stack_ref": context.stack_ref,
                }),
            ),
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        controller = str(effect["controller"])
        stack_ref = str(effect["stack_ref"])

        if "started" not in effect:
            candidates = tuple(effect.get("_opponent_candidates") or ())
            chosen = response.get("value")
            if type(chosen) is not str or chosen not in candidates:
                raise SemanticChoiceError(f"Choose a legal target opponent for {GENESIS_NAME}")
            if chosen not in query.active_seats:
                return SemanticChoiceCompletion()
            round_eff = FrozenMap({
                "op": GENESIS_CH4_OP,
                "p2_b2_30_version": 1,
                "controller": controller,
                "opponent": chosen,
                "player": chosen,
                "started": True,
                "stack_ref": stack_ref,
            })
            return SemanticChoiceCompletion(prepend_effects=(round_eff,))

        opponent = str(effect["opponent"])
        options = _genesis_options(stack_ref, opponent, controller)
        value = response.get("value")
        if value not in options:
            raise SemanticChoiceError(f"Choose one of the two {GENESIS_NAME} villainous options")
        choice_key = (
            GENESIS_CHOICE_DESTROY_DALEKS
            if value == options[0]
            else GENESIS_CHOICE_DESTROY_NON_DALEKS
        )
        intent = GenesisCh4VillainousIntent(
            actor=controller,
            chooser=opponent,
            stack_ref=stack_ref,
            choice=choice_key,
            reason=_reason(continuation, GENESIS_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. The Flood of Mars — Water Always Wins
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FloodOfMarsAttackChoiceHandler:
    operation: str = FLOOD_OF_MARS_OP
    handler_id: str = FLOOD_OF_MARS_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("122.1", "305.7", "603.2", "613.1a", "613.1d", "707.2")
    capability_dependencies: tuple[str, ...] = FLOOD_OF_MARS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_30_version",
        "player",
        "controller",
        "stack_ref",
        "counter",
        "source_object_id",
        "source_ref",
        "source_logical_object_id",
        "source_snapshot",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = ("FloodOfMarsAttackIntent",)
    replay_fixture: str = "the-flood-of-mars"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_45",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        player = effect.get("player")
        counter = str(effect.get("counter") or "flood")
        source_oid = effect.get("source_object_id")
        if (
            type(player) is not str
            or player != context.actor
            or player not in context.query.active_seats
            or counter != "flood"
        ):
            raise SemanticChoiceError(f"{FLOOD_OF_MARS_NAME} attack trigger effect is malformed")

        candidates: dict[str, str] = {}
        for row in context.query.objects(zones=("battlefield",)):
            if row.phased_out:
                continue
            if source_oid and row.object_id == source_oid:
                continue
            if not _is_creature_or_land_row(row):
                continue
            if not _is_targetable_by(row, player):
                continue
            candidates[row.ref] = row.logical_object_id

        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason=f"No legal creature or land target for {FLOOD_OF_MARS_NAME}."),
            )
        legal_refs = tuple(sorted(candidates))
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FLOOD_OF_MARS_NAME}: Put a flood counter on another target creature or land. "
                    "If it's a creature, it becomes a copy of this creature. "
                    "If it's a land, it becomes an Island in addition to its other types."
                ),
                choice=ObjectChoice(
                    "cards",
                    legal_refs,
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"counter": counter}),
            ),
            continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap(candidates)}),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        player = effect.get("player")
        counter = str(effect.get("counter") or "flood")
        source_oid = effect.get("source_object_id")
        candidates = effect.get("_candidates")
        if (
            type(player) is not str
            or player not in query.active_seats
            or counter != "flood"
            or not isinstance(candidates, Mapping)
        ):
            raise SemanticChoiceError(f"{FLOOD_OF_MARS_NAME} continuation is invalid")

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError("Choose exactly one target creature or land")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(f"Card {ref!r} is not a legal target creature or land")
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.logical_object_id != expected_logical
            or (source_oid and row.object_id == source_oid)
            or not _is_creature_or_land_row(row)
            or not _is_targetable_by(row, player)
        ):
            return SemanticChoiceCompletion()

        intent = FloodOfMarsAttackIntent(
            actor=player,
            stack_ref=str(effect.get("stack_ref") or continuation.stack_ref),
            source_object_id=source_oid if isinstance(source_oid, str) and source_oid else None,
            source_logical_object_id=(
                effect.get("source_logical_object_id")
                if isinstance(effect.get("source_logical_object_id"), str)
                else None
            ),
            source_copy_snapshot=effect.get("source_snapshot"),
            target_ref=ref,
            expected_logical_object_id=expected_logical,
            counter=counter,
            reason=_reason(continuation, FLOOD_OF_MARS_NAME),
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_30_CHOICE_HANDLERS = (
    GenesisCh4VillainousChoiceHandler(),
    FloodOfMarsAttackChoiceHandler(),
)


# === p2_b4_29_choices ===
def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "target_refs" in response:
            raw = response["target_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "commander_ref" in response:
            raw = (response["commander_ref"],)
        elif "battlefield_ref" in response:
            raw = (response["battlefield_ref"],)
        elif "object_ref" in response:
            raw = (response["object_ref"],)
        elif "selected_ref" in response:
            raw = (response["selected_ref"],)
        else:
            raw = ()
    elif isinstance(response, (list, tuple)):
        raw = response
    elif isinstance(response, str):
        raw = (response,)
    elif response is None:
        raw = ()
    else:
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


# ---------------------------------------------------------------------------
# 1. Netherborn Altar
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NetherbornAltarChoiceHandler:
    operation: str = NETHERBORN_ALTAR_OP
    handler_id: str = NETHERBORN_ALTAR_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.commander_to_hand_soul_counter_life_loss"
    rule_references: tuple[str, ...] = ("122.1", "602.2", "608.2h", "903.3", "903.8")
    capability_dependencies: tuple[str, ...] = (NETHERBORN_ALTAR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_29_version",
        "_actor",
        "_source_ref",
        "commander_ref",
        "last_known_soul_counters",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "commander_options",
        "last_known_soul_counters",
    )
    mutation_path: tuple[str, ...] = ("players.zones", "players.life", "players.stats")
    replay_fixture: str = "netherborn_altar_commander_to_hand"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_149",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Netherborn Altar"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        lki = effect.get("last_known_soul_counters")
        lki_int = int(lki) if lki is not None else None

        legal = commanders_in_command_zone(context, actor)
        legal_refs = tuple(str(c.ref) for c in legal)

        preselected = str(effect.get("commander_ref") or "")
        if preselected and preselected in legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="commander_already_selected",
                    prepend_effects=(),
                ),
                continuation_effect=dict(effect),
            )

        if len(legal_refs) <= 1:
            chosen = legal_refs[0] if legal_refs else ""
            updated = dict(effect)
            updated["commander_ref"] = chosen
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "single_commander_in_command_zone"
                        if chosen
                        else "no_commander_in_command_zone"
                    ),
                    prepend_effects=(),
                ),
                continuation_effect=updated,
            )

        choice = ObjectChoice(
            field_name="commander_ref",
            legal_refs=legal_refs,
            zones=("command",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        public_context = FrozenMap(
            {
                "card_name": NETHERBORN_ALTAR_NAME,
                "source_ref": source_ref,
                "actor": actor,
                "commander_options": legal_refs,
                "last_known_soul_counters": lki_int,
            }
        )
        request = SemanticChoiceRequest(
            prompt="Choose a commander in your command zone to put into your hand.",
            choice=choice,
            public_context=public_context,
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=dict(effect),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Netherborn Altar"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        lki = effect.get("last_known_soul_counters")
        lki_int = int(lki) if lki is not None else None

        legal = commanders_in_command_zone(context, actor)
        legal_refs = tuple(str(c.ref) for c in legal)

        chosen_ref = ""
        if response is not None:
            refs = _extract_selected_refs(response, "commander_ref")
            if refs:
                chosen_ref = refs[0]
        if not chosen_ref:
            chosen_ref = str(effect.get("commander_ref") or "")
        if not chosen_ref and len(legal_refs) == 1:
            chosen_ref = legal_refs[0]

        if legal_refs:
            if not chosen_ref:
                raise SemanticChoiceError(
                    "Must choose a commander in the command zone"
                )
            if chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Selected ref {chosen_ref} is not a legal commander in command zone"
                )
        else:
            chosen_ref = ""

        intent = NetherbornAltarIntent(
            actor=actor,
            source_ref=source_ref,
            commander_ref=chosen_ref,
            last_known_soul_counters=lki_int,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Selective Adaptation
# ---------------------------------------------------------------------------

def _revealed_cards_for_effect(context: Any, actor: str, effect: Mapping[str, Any]) -> tuple[Any, ...]:
    raw_refs = effect.get("revealed_refs")
    if raw_refs:
        cards = []
        for ref in raw_refs:
            card = _card_by_object_id_or_ref(context, str(ref))
            if card is not None:
                cards.append(card)
        return tuple(cards)
    return top_library_cards(context, actor, SELECTIVE_ADAPTATION_REVEAL_COUNT)


@dataclass(frozen=True, slots=True)
class SelectiveAdaptationChoiceHandler:
    operation: str = SELECTIVE_ADAPTATION_OP
    handler_id: str = SELECTIVE_ADAPTATION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.reveal_seven_keyword_select_split"
    rule_references: tuple[str, ...] = ("400.7", "608.2", "701.16", "702.1")
    capability_dependencies: tuple[str, ...] = (SELECTIVE_ADAPTATION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_29_version",
        "_actor",
        "_source_ref",
        "revealed_refs",
        "keyword_assignments",
        "battlefield_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "revealed_refs",
        "matching_refs",
        "keyword_options",
    )
    mutation_path: tuple[str, ...] = ("players.zones", "players.stats")
    replay_fixture: str = "selective_adaptation_reveal_split"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_149",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Selective Adaptation"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        revealed = _revealed_cards_for_effect(context, actor, effect)
        revealed_refs = tuple(str(c.ref) for c in revealed)
        updated = dict(effect)
        updated["revealed_refs"] = revealed_refs

        if not revealed_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="library_empty",
                    prepend_effects=(),
                ),
                continuation_effect=updated,
            )

        keyword_options_pairs: list[tuple[str, tuple[str, ...]]] = []
        matching_refs: list[str] = []
        seen_matching: set[str] = set()
        for kw in SELECTIVE_ADAPTATION_KEYWORDS:
            matches = tuple(
                str(c.ref)
                for c in revealed
                if kw in card_selective_adaptation_keywords(context, c)
            )
            if matches:
                keyword_options_pairs.append((kw, matches))
                for r in matches:
                    if r not in seen_matching:
                        seen_matching.add(r)
                        matching_refs.append(r)

        if not matching_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="no_matching_keyword_cards",
                    prepend_effects=(),
                ),
                continuation_effect=updated,
            )

        if effect.get("keyword_assignments"):
            raw_ka = effect["keyword_assignments"]
            if isinstance(raw_ka, Mapping):
                chosen_refs = tuple(str(v) for v in raw_ka.values() if v)
            else:
                chosen_refs = tuple(str(v) for _k, v in raw_ka if v)
            bf_ref = str(effect.get("battlefield_ref") or "")
            if len(chosen_refs) <= 1 or (bf_ref and bf_ref in chosen_refs):
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="choices_already_supplied",
                        prepend_effects=(),
                    ),
                    continuation_effect=updated,
                )
            choice = ObjectChoice(
                field_name="battlefield_ref",
                legal_refs=chosen_refs,
                zones=("library",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            public_context = FrozenMap(
                {
                    "card_name": SELECTIVE_ADAPTATION_NAME,
                    "source_ref": source_ref,
                    "actor": actor,
                    "stage": "battlefield",
                    "revealed_refs": revealed_refs,
                    "chosen_refs": chosen_refs,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt="Choose one of the chosen cards to put onto the battlefield.",
                    choice=choice,
                    public_context=public_context,
                ),
                auto_continue=None,
                continuation_effect=updated,
            )

        choice = ObjectChoice(
            field_name="selected_refs",
            legal_refs=tuple(matching_refs),
            zones=("library",),
            minimum=0,
            maximum=min(len(SELECTIVE_ADAPTATION_KEYWORDS), len(matching_refs)),
            distinct=True,
        )
        public_context = FrozenMap(
            {
                "card_name": SELECTIVE_ADAPTATION_NAME,
                "source_ref": source_ref,
                "actor": actor,
                "stage": "keywords",
                "revealed_refs": revealed_refs,
                "matching_refs": tuple(matching_refs),
                "keyword_options": FrozenMap({k: v for k, v in keyword_options_pairs}),
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt="Choose up to one card per listed keyword from the revealed cards.",
                choice=choice,
                public_context=public_context,
            ),
            auto_continue=None,
            continuation_effect=updated,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_29_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_29_version for Selective Adaptation"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        revealed = _revealed_cards_for_effect(context, actor, effect)
        revealed_refs = tuple(str(c.ref) for c in revealed)

        stage = ""
        if request is not None and isinstance(request.public_context, Mapping):
            stage = str(request.public_context.get("stage") or "")

        assignments_pairs: tuple[tuple[str, str], ...] = ()
        battlefield_ref = str(effect.get("battlefield_ref") or "")

        if stage == "battlefield":
            raw_ka = effect.get("keyword_assignments") or ()
            if isinstance(raw_ka, Mapping):
                ka_map = {str(k).strip().lower(): str(v) for k, v in raw_ka.items()}
            else:
                ka_map = {str(k).strip().lower(): str(v) for k, v in raw_ka}
            try:
                assignments_pairs = validate_selective_adaptation_assignments(
                    context,
                    revealed,
                    ka_map,
                )
            except Exception as exc:
                raise SemanticChoiceError(str(exc)) from exc
            chosen_refs = tuple(r for _kw, r in assignments_pairs)
            bf_refs = _extract_selected_refs(response, "battlefield_ref")
            if bf_refs:
                battlefield_ref = bf_refs[0]
            if not battlefield_ref or battlefield_ref not in chosen_refs:
                raise SemanticChoiceError(
                    "battlefield_ref must be one of the chosen cards"
                )
        else:
            raw_assignments: Mapping[str, str] | None = None
            if isinstance(response, Mapping):
                if "battlefield_ref" in response and response["battlefield_ref"]:
                    battlefield_ref = str(response["battlefield_ref"])
                if "keyword_assignments" in response:
                    ka = response["keyword_assignments"]
                    if isinstance(ka, Mapping):
                        raw_assignments = ka
                    elif isinstance(ka, (list, tuple)):
                        raw_assignments = {str(k): str(v) for k, v in ka}

            if raw_assignments is not None:
                try:
                    assignments_pairs = validate_selective_adaptation_assignments(
                        context,
                        revealed,
                        raw_assignments,
                    )
                except Exception as exc:
                    raise SemanticChoiceError(str(exc)) from exc
            elif effect.get("keyword_assignments"):
                raw_ka = effect["keyword_assignments"]
                ka_map = (
                    {str(k): str(v) for k, v in raw_ka.items()}
                    if isinstance(raw_ka, Mapping)
                    else {str(k): str(v) for k, v in raw_ka}
                )
                try:
                    assignments_pairs = validate_selective_adaptation_assignments(
                        context,
                        revealed,
                        ka_map,
                    )
                except Exception as exc:
                    raise SemanticChoiceError(str(exc)) from exc
            elif response is not None:
                selected_refs = _extract_selected_refs(response, "selected_refs")
                if selected_refs:
                    # Validate each selected ref is in revealed and has at least one listed keyword;
                    # assign each card to one unique keyword it possesses.
                    by_ref = {str(c.ref): c for c in revealed}
                    used_kws: set[str] = set()
                    pairs: list[tuple[str, str]] = []
                    seen_refs: set[str] = set()
                    for ref in selected_refs:
                        if ref in seen_refs:
                            raise SemanticChoiceError(
                                f"Card {ref} cannot be chosen multiple times"
                            )
                        card = by_ref.get(ref)
                        if card is None:
                            raise SemanticChoiceError(
                                f"Card {ref} is not among the revealed cards"
                            )
                        kws = card_selective_adaptation_keywords(context, card)
                        available = [kw for kw in kws if kw not in used_kws]
                        if not available:
                            raise SemanticChoiceError(
                                f"Card {ref} has no remaining eligible listed keyword"
                            )
                        used_kws.add(available[0])
                        seen_refs.add(ref)
                        pairs.append((available[0], ref))
                    assignments_pairs = tuple(pairs)
            else:
                assignments_pairs = default_selective_adaptation_assignments(
                    context,
                    revealed,
                )

            chosen_refs = tuple(r for _kw, r in assignments_pairs)
            if chosen_refs:
                if battlefield_ref and battlefield_ref not in chosen_refs:
                    raise SemanticChoiceError(
                        f"battlefield_ref {battlefield_ref} must be one of the chosen cards"
                    )
                if not battlefield_ref:
                    battlefield_ref = chosen_refs[0]
            else:
                battlefield_ref = ""

        intent = SelectiveAdaptationIntent(
            actor=actor,
            source_ref=source_ref,
            revealed_refs=revealed_refs,
            keyword_assignments=assignments_pairs,
            battlefield_ref=battlefield_ref,
            turn_sequence=_current_turn_sequence(context),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_29_CHOICE_HANDLERS: tuple[Any, ...] = (
    NetherbornAltarChoiceHandler(),
    SelectiveAdaptationChoiceHandler(),
)


# === p2_b4_30_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "selected_ref", "target_ref", "object_ref", "return_ref"):
            val = response.get(key)
            if val is not None and str(val):
                return str(val)
        for key in ("selected_refs", "target_refs", "refs"):
            val = response.get(key)
            if isinstance(val, (list, tuple)) and val:
                return str(val[0])
        return ""
    if isinstance(response, (list, tuple)):
        return str(response[0]) if response else ""
    if isinstance(response, str):
        return response
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Tayam, Luminous Enigma — ETB vigilance counter replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TayamEtbVigilanceCounterChoiceHandler:
    operation: str = TAYAM_ETB_OP
    handler_id: str = TAYAM_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.etb_additional_vigilance_counter"
    rule_references: tuple[str, ...] = ("122.1", "614.1c", "614.12")
    capability_dependencies: tuple[str, ...] = (TAYAM_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_30_version",
        "_actor",
        "_source_ref",
        "entering_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "entering_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "tayam_etb_vigilance_counter"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_150",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (ETB vigilance counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TAYAM_ETB_OP,
                    "p2_b4_30_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "entering_ref": entering_ref,
                }
            ),
            preparation_intents=(
                TayamEtbVigilanceCounterIntent(
                    actor=actor,
                    source_ref=source_ref,
                    entering_ref=entering_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TAYAM_NAME}: apply ETB vigilance counter replacement",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (ETB vigilance counter)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        entering_ref = str(effect.get("entering_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                TayamEtbVigilanceCounterIntent(
                    actor=actor,
                    source_ref=source_ref,
                    entering_ref=entering_ref,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Tayam, Luminous Enigma — activated mill 3 + return permanent MV <= 3
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TayamMillReturnChoiceHandler:
    operation: str = TAYAM_ACTIVATE_OP
    handler_id: str = TAYAM_ACTIVATE_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.remove_counters_mill_return_mv3"
    rule_references: tuple[str, ...] = ("122.1", "202.3", "602.2", "608.2c", "701.13")
    capability_dependencies: tuple[str, ...] = (TAYAM_ACTIVATE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_30_version",
        "_actor",
        "_source_ref",
        "phase",
        "counter_removals",
        "return_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.counters", "players.zones", "players.stats")
    replay_fixture: str = "tayam_mill_return_mv3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_150",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (mill and return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        phase = str(effect.get("phase") or "mill_and_return")
        removals = normalize_counter_removals(effect.get("counter_removals"))
        return_ref = str(effect.get("return_ref") or "")

        # Phase 2: after milling 3, choose a permanent card with MV <= 3 from graveyard.
        if phase == "return":
            candidates = eligible_tayam_graveyard_cards(context, actor)
            candidate_refs = tuple(str(c.ref) for c in candidates)
            if not candidate_refs:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": TAYAM_ACTIVATE_OP,
                            "p2_b4_30_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "phase": "return",
                            "return_ref": "",
                        }
                    ),
                    preparation_intents=(
                        TayamReturnPermanentIntent(
                            actor=actor,
                            source_ref=source_ref,
                            return_ref="",
                        ),
                    ),
                    auto_continue=AutoContinue(
                        reason=f"{TAYAM_NAME}: no eligible permanent card with MV <= 3 in graveyard",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="return_ref",
                legal_refs=candidate_refs,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose a permanent card with mana value 3 or less from your graveyard for {TAYAM_NAME}",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TAYAM_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "candidate_refs": candidate_refs,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TAYAM_ACTIVATE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "phase": "return",
                    }
                ),
                auto_continue=None,
            )

        # Single-shot path when return_ref is already provided.
        if return_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": TAYAM_ACTIVATE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "phase": "mill_and_return",
                        "counter_removals": removals,
                        "return_ref": return_ref,
                    }
                ),
                preparation_intents=(
                    TayamMillReturnIntent(
                        actor=actor,
                        source_ref=source_ref,
                        counter_removals=removals,
                        return_ref=return_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{TAYAM_NAME}: mill 3 and return pre-selected permanent card",
                    prepend_effects=(),
                ),
            )

        # Two-phase CR 608.2c path: pay 3 counters & mill 3 now, then choose return card.
        followup = FrozenMap(
            {
                "op": TAYAM_ACTIVATE_OP,
                "p2_b4_30_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "phase": "return",
            }
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": TAYAM_ACTIVATE_OP,
                    "p2_b4_30_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "phase": "mill_and_return",
                    "counter_removals": removals,
                }
            ),
            preparation_intents=(
                TayamPayAndMillIntent(
                    actor=actor,
                    source_ref=source_ref,
                    counter_removals=removals,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{TAYAM_NAME}: remove 3 counters and mill 3 before choosing graveyard card",
                prepend_effects=(followup,),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Tayam (mill and return)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        phase = str(effect.get("phase") or "return")
        selected = _extract_single_ref(response, "return_ref")

        if phase == "return":
            legal_refs = {c.ref for c in eligible_tayam_graveyard_cards(context, actor)}
            chosen = selected if selected in legal_refs else ""
            return SemanticChoiceCompletion(
                intents=(
                    TayamReturnPermanentIntent(
                        actor=actor,
                        source_ref=source_ref,
                        return_ref=chosen,
                    ),
                ),
                prepend_effects=(),
            )

        removals = normalize_counter_removals(effect.get("counter_removals"))
        return SemanticChoiceCompletion(
            intents=(
                TayamMillReturnIntent(
                    actor=actor,
                    source_ref=source_ref,
                    counter_removals=removals,
                    return_ref=selected,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Zenith Flare
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZenithFlareChoiceHandler:
    operation: str = ZENITH_FLARE_OP
    handler_id: str = ZENITH_FLARE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.cycling_count_damage_and_lifegain"
    rule_references: tuple[str, ...] = ("115.4", "119.3", "608.2b", "702.29")
    capability_dependencies: tuple[str, ...] = (ZENITH_FLARE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_30_version",
        "_actor",
        "_source_ref",
        "target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("players.life", "cards.marked_damage", "cards.counters", "players.stats")
    replay_fixture: str = "zenith_flare_cycling_damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_150",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Zenith Flare"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ZENITH_FLARE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": target_ref,
                    }
                ),
                preparation_intents=(
                    ZenithFlareIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=target_ref,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ZENITH_FLARE_NAME}: target pre-selected on cast",
                    prepend_effects=(),
                ),
            )

        candidates = legal_zenith_flare_targets(context)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": ZENITH_FLARE_OP,
                        "p2_b4_30_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_ref": "",
                    }
                ),
                preparation_intents=(
                    ZenithFlareIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref="",
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{ZENITH_FLARE_NAME}: no legal targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_ref",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose any target for {ZENITH_FLARE_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": ZENITH_FLARE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": ZENITH_FLARE_OP,
                    "p2_b4_30_version": 1,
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
        if effect.get("p2_b4_30_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_30_version for Zenith Flare"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        target_ref = _extract_single_ref(response, "target_ref")
        return SemanticChoiceCompletion(
            intents=(
                ZenithFlareIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=target_ref,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_30_CHOICE_HANDLERS = (
    TayamEtbVigilanceCounterChoiceHandler(),
    TayamMillReturnChoiceHandler(),
    ZenithFlareChoiceHandler(),
)


__all__ = [
    "FloodOfMarsAttackChoiceHandler",
    "GenesisCh4VillainousChoiceHandler",
    "P2_B2_30_CHOICE_HANDLERS",
]
