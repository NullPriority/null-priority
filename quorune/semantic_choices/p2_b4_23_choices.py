"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-143``
(``p2-b4-23``).

1. ``SpectralSearchlightChoiceHandler`` — Two-step mana ability (CR 605.1a):
   - Step 1: Controller chooses a player still in the game.
   - Step 2: That chosen player chooses a color (``W``, ``U``, ``B``, ``R``, ``G``)
     and adds one mana of that color to their mana pool.
2. ``WillowduskChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose another target creature (excluding Willowdusk itself); on resolution
   puts ``max(life gained this turn, life lost this turn)`` +1/+1 counters on it.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_23_runtime import (
    MANA_COLORS,
    SPECTRAL_SEARCHLIGHT_CAPABILITY,
    SPECTRAL_SEARCHLIGHT_HANDLER_ID,
    SPECTRAL_SEARCHLIGHT_NAME,
    SPECTRAL_SEARCHLIGHT_OP,
    WILLOWDUSK_CAPABILITY,
    WILLOWDUSK_HANDLER_ID,
    WILLOWDUSK_NAME,
    WILLOWDUSK_OP,
    SpectralSearchlightIntent,
    WillowduskCountersIntent,
    legal_other_battlefield_creatures,
    legal_players_in_game,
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


def _extract_selected_refs(response: Any, field_name: str) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        if field_name in response:
            raw = response[field_name]
        elif "selected_refs" in response:
            raw = response["selected_refs"]
        elif "refs" in response:
            raw = response["refs"]
        elif "target_ref" in response:
            raw = (response["target_ref"],)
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


def _extract_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
        elif "choice" in response:
            val = response["choice"]
        elif "value" in response:
            val = response["value"]
        else:
            val = None
    elif isinstance(response, str):
        val = response
    else:
        val = None
    if not isinstance(val, str) or not val:
        raise SemanticChoiceError(f"Expected non-empty string for {field_name}; got {response!r}")
    return val


# ---------------------------------------------------------------------------
# 1. Spectral Searchlight
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SpectralSearchlightChoiceHandler:
    operation: str = SPECTRAL_SEARCHLIGHT_OP
    handler_id: str = SPECTRAL_SEARCHLIGHT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.choose_player_add_any_color_mana"
    rule_references: tuple[str, ...] = ("106.1", "602.2", "605.1a")
    capability_dependencies: tuple[str, ...] = (SPECTRAL_SEARCHLIGHT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_23_version",
        "_actor",
        "_controller",
        "_source_ref",
        "_chosen_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "step",
        "chosen_player",
        "legal_players",
        "legal_colors",
    )
    mutation_path: tuple[str, ...] = ("players.mana_pool",)
    replay_fixture: str = "spectral-searchlight-choose-player-add-mana"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_143",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Spectral Searchlight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")
        if not actor or not controller:
            raise SemanticChoiceError("Spectral Searchlight requires an actor")

        chosen_player = effect.get("_chosen_player")
        if isinstance(chosen_player, str) and chosen_player:
            # Step 2: The chosen player chooses a color.
            request = SemanticChoiceRequest(
                prompt=(
                    f"Spectral Searchlight: {chosen_player}, choose one color of mana to add."
                ),
                choice=ScalarChoice(
                    field_name="chosen_color",
                    legal_values=MANA_COLORS,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": SPECTRAL_SEARCHLIGHT_NAME,
                        "source_ref": source_ref,
                        "controller": controller,
                        "step": "choose_color",
                        "chosen_player": chosen_player,
                        "legal_colors": MANA_COLORS,
                    }
                ),
            )
            cont = dict(effect)
            cont["_actor"] = chosen_player
            cont["_controller"] = controller
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(cont),
            )

        # Step 1: Controller chooses a player still in the game.
        players = legal_players_in_game(context)
        if not players:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_players_in_game"),
            )

        request = SemanticChoiceRequest(
            prompt="Choose a player to add one mana of any color they choose.",
            choice=ScalarChoice(
                field_name="chosen_player",
                legal_values=players,
            ),
            public_context=FrozenMap(
                {
                    "card_name": SPECTRAL_SEARCHLIGHT_NAME,
                    "source_ref": source_ref,
                    "controller": controller,
                    "step": "choose_player",
                    "legal_players": players,
                }
            ),
        )
        cont = dict(effect)
        cont["_actor"] = controller
        cont["_controller"] = controller
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Spectral Searchlight"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        controller = str(effect.get("_controller") or actor)
        source_ref = str(effect.get("_source_ref") or "")

        chosen_player = effect.get("_chosen_player")
        if isinstance(chosen_player, str) and chosen_player:
            # Step 2 completion: emit the mana-addition intent.
            chosen_color = _extract_scalar(response, "chosen_color")
            if chosen_color not in MANA_COLORS:
                raise SemanticChoiceError(
                    f"Spectral Searchlight requires a color in {MANA_COLORS}; "
                    f"got {chosen_color!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    SpectralSearchlightIntent(
                        actor=controller,
                        source_ref=source_ref,
                        chosen_player=chosen_player,
                        chosen_color=chosen_color,
                    ),
                ),
            )

        # Step 1 completion: validate chosen player and prepend step 2 for that player.
        players = set(legal_players_in_game(context))
        selected_player = _extract_scalar(response, "chosen_player")
        if selected_player not in players:
            raise SemanticChoiceError(
                f"Spectral Searchlight requires a player in game; got {selected_player!r}"
            )
        next_effect = dict(effect)
        next_effect["_controller"] = controller
        next_effect["_actor"] = selected_player
        next_effect["_chosen_player"] = selected_player
        next_effect["_source_ref"] = source_ref
        return SemanticChoiceCompletion(
            prepend_effects=(FrozenMap(next_effect),),
        )


# ---------------------------------------------------------------------------
# 2. Willowdusk, Essence Seer
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class WillowduskChoiceHandler:
    operation: str = WILLOWDUSK_OP
    handler_id: str = WILLOWDUSK_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.sorcery_counters_by_max_life_delta"
    rule_references: tuple[str, ...] = ("122.1a", "307.5", "602.2", "602.5d")
    capability_dependencies: tuple[str, ...] = (WILLOWDUSK_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_23_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("cards.counters",)
    replay_fixture: str = "willowdusk-essence-seer-counters"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_143",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Willowdusk, Essence Seer"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Willowdusk, Essence Seer requires an actor")

        candidates = legal_other_battlefield_creatures(context, source_ref)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_legal_other_creature_targets"),
            )

        request = SemanticChoiceRequest(
            prompt="Choose another target creature for Willowdusk, Essence Seer.",
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=candidates,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": WILLOWDUSK_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "candidate_refs": candidates,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(dict(effect)),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_23_version for Willowdusk, Essence Seer"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        candidates = set(legal_other_battlefield_creatures(context, source_ref))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in candidates:
            raise SemanticChoiceError(
                "Willowdusk, Essence Seer requires one legal other creature target; "
                f"got {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                WillowduskCountersIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
        )


P2_B4_23_CHOICE_HANDLERS = (
    SpectralSearchlightChoiceHandler(),
    WillowduskChoiceHandler(),
)
