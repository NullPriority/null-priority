"""Semantic choice handlers for dragon-reveal edict spells
(Foul-Tongue Invocation) and attacking-creature drain spells
(Foul-Tongue Shriek).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.dragon_reveal_edict_and_attack_drain import (
    FOUL_TONGUE_INVOCATION_CAPABILITY,
    FOUL_TONGUE_INVOCATION_HANDLER_ID,
    FOUL_TONGUE_INVOCATION_NAME,
    FOUL_TONGUE_INVOCATION_OP,
    FOUL_TONGUE_SHRIEK_CAPABILITY,
    FOUL_TONGUE_SHRIEK_HANDLER_ID,
    FOUL_TONGUE_SHRIEK_NAME,
    FOUL_TONGUE_SHRIEK_OP,
    FoulTongueInvocationIntent,
    FoulTongueShriekIntent,
    controls_dragon,
    is_dragon_card_in_hand,
    legal_creature_refs_for_player,
    legal_opponents_of,
    legal_players_in_game,
    qualifies_for_dragon_bonus,
)
from ..semantic_runtime.semantic_runtime_helpers_02 import (
    shared_card_by_ref_fb1de3e9 as _card_by_ref,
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
from .semantic_choice_helpers_01 import (
    shared_extract_single_ref_da9b516e as _extract_single_ref,
)


def _extract_scalar_value(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        raw = response.get(field_name)
        if raw is None and "value" in response:
            raw = response.get("value")
        return str(raw) if raw is not None else ""
    if hasattr(response, field_name):
        raw = getattr(response, field_name)
        return str(raw) if raw is not None else ""
    return str(response) if response is not None else ""


# ---------------------------------------------------------------------------
# Foul-Tongue Invocation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FoulTongueInvocationChoiceHandler:
    handler_id: str = FOUL_TONGUE_INVOCATION_HANDLER_ID
    operation: str = FOUL_TONGUE_INVOCATION_OP
    capability: str = FOUL_TONGUE_INVOCATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 118.8",
        "CR 119.1",
        "CR 601.2b",
        "CR 601.2h",
        "CR 701.21",
        "CR 707.10",
    )
    capability_dependencies: tuple[str, ...] = (FOUL_TONGUE_INVOCATION_CAPABILITY,)

    def _resolve_dragon_flags(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        controller: str,
    ) -> tuple[bool, str, bool, bool]:
        is_copy = bool(
            effect.get("is_copy", False)
            or getattr(item, "kind", "") in {"spell_copy", "copy"}
        )
        revealed_dragon_ref = str(effect.get("revealed_dragon_ref") or "")
        revealed_dragon = bool(effect.get("revealed_dragon", False))
        if revealed_dragon_ref:
            card = _card_by_ref(host_or_query, revealed_dragon_ref)
            if card is not None and not is_dragon_card_in_hand(host_or_query, card, controller):
                raise SemanticChoiceError(
                    f"{FOUL_TONGUE_INVOCATION_NAME}: revealed_dragon_ref {revealed_dragon_ref!r} must be a Dragon card in {controller}'s hand"
                )
            revealed_dragon = True
        if "controlled_dragon_on_cast" in effect:
            controlled_dragon_on_cast = bool(effect.get("controlled_dragon_on_cast"))
        else:
            controlled_dragon_on_cast = False if is_copy else controls_dragon(host_or_query, controller)
        return (revealed_dragon, revealed_dragon_ref, controlled_dragon_on_cast, is_copy)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{FOUL_TONGUE_INVOCATION_NAME}: missing controller")

        revealed_dragon, revealed_dragon_ref, controlled_dragon_on_cast, is_copy = (
            self._resolve_dragon_flags(host_or_query, item, effect, controller)
        )
        dragon_bonus = qualifies_for_dragon_bonus(
            revealed_dragon=revealed_dragon,
            controlled_dragon_on_cast=controlled_dragon_on_cast,
            is_copy=is_copy,
        )

        target_player = str(effect.get("target_player") or "")
        if not target_player:
            legal_players = legal_players_in_game(host_or_query)
            if not legal_players:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="foul_tongue_invocation_no_players"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(),
                )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{FOUL_TONGUE_INVOCATION_NAME}: choose target player.",
                    choice=ScalarChoice(
                        field_name="target_player",
                        legal_values=legal_players,
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card": FOUL_TONGUE_INVOCATION_NAME,
                            "controller": controller,
                            "source_ref": source_ref,
                            "stage": "target_player",
                            "dragon_bonus": dragon_bonus,
                            "revealed_dragon": revealed_dragon,
                            "is_copy": is_copy,
                        }
                    ),
                    simultaneous_actors=(controller,),
                ),
                continuation_effect=FrozenMap(
                    {
                        "op": self.operation,
                        "controller": controller,
                        "source_ref": source_ref,
                        "stage": "target_player",
                        "revealed_dragon": revealed_dragon,
                        "revealed_dragon_ref": revealed_dragon_ref,
                        "controlled_dragon_on_cast": controlled_dragon_on_cast,
                        "is_copy": is_copy,
                    }
                ),
                preparation_intents=(),
                auto_continue=None,
            )

        legal_players = legal_players_in_game(host_or_query)
        if legal_players and target_player not in legal_players:
            raise SemanticChoiceError(
                f"{FOUL_TONGUE_INVOCATION_NAME}: illegal target player {target_player!r}"
            )

        legal_creatures = legal_creature_refs_for_player(host_or_query, target_player)
        if not legal_creatures:
            # Ruling: targeting a player who controls no creatures is legal;
            # they sacrifice nothing and controller still gains 4 life if qualified.
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="foul_tongue_invocation_no_creatures"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    FoulTongueInvocationIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        sacrifice_ref="",
                        revealed_dragon=revealed_dragon,
                        revealed_dragon_ref=revealed_dragon_ref,
                        controlled_dragon_on_cast=controlled_dragon_on_cast,
                        is_copy=is_copy,
                    ),
                ),
            )

        if "sacrifice_ref" in effect and effect.get("sacrifice_ref"):
            chosen_ref = str(effect.get("sacrifice_ref"))
            if chosen_ref not in legal_creatures:
                raise SemanticChoiceError(
                    f"{FOUL_TONGUE_INVOCATION_NAME}: illegal sacrifice ref {chosen_ref!r} for {target_player}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="foul_tongue_invocation_explicit_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    FoulTongueInvocationIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_player=target_player,
                        sacrifice_ref=chosen_ref,
                        revealed_dragon=revealed_dragon,
                        revealed_dragon_ref=revealed_dragon_ref,
                        controlled_dragon_on_cast=controlled_dragon_on_cast,
                        is_copy=is_copy,
                    ),
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{FOUL_TONGUE_INVOCATION_NAME}: {target_player} chooses a creature to sacrifice.",
                choice=ObjectChoice(
                    field_name="sacrifice_ref",
                    legal_refs=legal_creatures,
                    zones=("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                    distinct=True,
                ),
                public_context=FrozenMap(
                    {
                        "card": FOUL_TONGUE_INVOCATION_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                        "target_player": target_player,
                        "stage": "sacrifice",
                        "dragon_bonus": dragon_bonus,
                        "revealed_dragon": revealed_dragon,
                        "is_copy": is_copy,
                    }
                ),
                simultaneous_actors=(target_player,),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_player": target_player,
                    "stage": "sacrifice",
                    "revealed_dragon": revealed_dragon,
                    "revealed_dragon_ref": revealed_dragon_ref,
                    "controlled_dragon_on_cast": controlled_dragon_on_cast,
                    "is_copy": is_copy,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation_effect.get("source_ref") or getattr(item, "ref", "") or "")
        stage = str(continuation_effect.get("stage") or "sacrifice")
        revealed_dragon = bool(continuation_effect.get("revealed_dragon", False))
        revealed_dragon_ref = str(continuation_effect.get("revealed_dragon_ref") or "")
        controlled_dragon_on_cast = bool(continuation_effect.get("controlled_dragon_on_cast", False))
        is_copy = bool(continuation_effect.get("is_copy", False))

        if stage == "target_player":
            chosen_player = _extract_scalar_value(response, "target_player")
            legal_players = legal_players_in_game(host_or_query)
            if not chosen_player or (legal_players and chosen_player not in legal_players):
                raise SemanticChoiceError(
                    f"{FOUL_TONGUE_INVOCATION_NAME}: illegal target player {chosen_player!r}"
                )
            next_effect = {
                "op": self.operation,
                "controller": controller,
                "source_ref": source_ref,
                "target_player": chosen_player,
                "revealed_dragon": revealed_dragon,
                "revealed_dragon_ref": revealed_dragon_ref,
                "controlled_dragon_on_cast": controlled_dragon_on_cast,
                "is_copy": is_copy,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(next_effect,),
                repeat_effect=False,
            )

        target_player = str(continuation_effect.get("target_player") or "")
        legal_creatures = legal_creature_refs_for_player(host_or_query, target_player)
        chosen_ref = _extract_single_ref(response, "sacrifice_ref")
        if not chosen_ref or chosen_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"{FOUL_TONGUE_INVOCATION_NAME}: illegal sacrifice ref {chosen_ref!r} for {target_player}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FoulTongueInvocationIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    sacrifice_ref=chosen_ref,
                    revealed_dragon=revealed_dragon,
                    revealed_dragon_ref=revealed_dragon_ref,
                    controlled_dragon_on_cast=controlled_dragon_on_cast,
                    is_copy=is_copy,
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


# ---------------------------------------------------------------------------
# Foul-Tongue Shriek
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FoulTongueShriekChoiceHandler:
    handler_id: str = FOUL_TONGUE_SHRIEK_HANDLER_ID
    operation: str = FOUL_TONGUE_SHRIEK_OP
    capability: str = FOUL_TONGUE_SHRIEK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 119.1",
        "CR 119.3",
        "CR 508.1k",
    )
    capability_dependencies: tuple[str, ...] = (FOUL_TONGUE_SHRIEK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        if not controller:
            raise SemanticChoiceError(f"{FOUL_TONGUE_SHRIEK_NAME}: missing controller")

        opponents = legal_opponents_of(host_or_query, controller)
        target_opponent = str(effect.get("target_opponent") or "")
        if target_opponent:
            if target_opponent == controller or (opponents and target_opponent not in opponents):
                raise SemanticChoiceError(
                    f"{FOUL_TONGUE_SHRIEK_NAME}: illegal target opponent {target_opponent!r}"
                )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="foul_tongue_shriek_target_bound"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    FoulTongueShriekIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_opponent=target_opponent,
                    ),
                ),
            )

        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="foul_tongue_shriek_no_opponents"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{FOUL_TONGUE_SHRIEK_NAME}: choose target opponent.",
                choice=ScalarChoice(
                    field_name="target_opponent",
                    legal_values=opponents,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "card": FOUL_TONGUE_SHRIEK_NAME,
                        "controller": controller,
                        "source_ref": source_ref,
                    }
                ),
                simultaneous_actors=(controller,),
            ),
            continuation_effect=FrozenMap(
                {
                    "op": self.operation,
                    "controller": controller,
                    "source_ref": source_ref,
                }
            ),
            preparation_intents=(),
            auto_continue=None,
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(continuation_effect.get("source_ref") or getattr(item, "ref", "") or "")
        opponents = legal_opponents_of(host_or_query, controller)
        target_opponent = _extract_scalar_value(response, "target_opponent")
        if not target_opponent or target_opponent == controller or (opponents and target_opponent not in opponents):
            raise SemanticChoiceError(
                f"{FOUL_TONGUE_SHRIEK_NAME}: illegal target opponent {target_opponent!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                FoulTongueShriekIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_opponent=target_opponent,
                ),
            ),
            prepend_effects=(),
            repeat_effect=False,
        )


DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS: tuple[Any, ...] = (
    FoulTongueInvocationChoiceHandler(),
    FoulTongueShriekChoiceHandler(),
)

__all__ = (
    "DRAGON_REVEAL_EDICT_AND_ATTACK_DRAIN_CHOICE_HANDLERS",
    "FoulTongueInvocationChoiceHandler",
    "FoulTongueShriekChoiceHandler",
)
