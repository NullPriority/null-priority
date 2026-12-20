"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-228``
(``p2-b5-48``).

1. ``EarthRumbleChoiceHandler`` — Earthbend 2 on target land you control, then
   reflexively up to one target creature you control fights target creature an
   opponent controls.
2. ``JetRebelLeaderChoiceHandler`` — Whenever Jet attacks, look at the top five
   cards of your library, optionally put a creature card with mana value 3 or
   less onto the battlefield tapped and attacking, and put the rest on the
   bottom of your library in a random order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_48_runtime import (
    EARTH_RUMBLE_AMOUNT,
    EARTH_RUMBLE_CAPABILITY,
    EARTH_RUMBLE_HANDLER_ID,
    EARTH_RUMBLE_NAME,
    EARTH_RUMBLE_OP,
    JET_LOOK_COUNT,
    JET_MAX_MANA_VALUE,
    JET_REBEL_LEADER_CAPABILITY,
    JET_REBEL_LEADER_HANDLER_ID,
    JET_REBEL_LEADER_NAME,
    JET_REBEL_LEADER_OP,
    EarthRumbleIntent,
    JetRebelLeaderIntent,
    legal_controlled_creature_refs,
    legal_controlled_land_refs,
    legal_jet_creature_refs,
    legal_opponent_creature_refs,
    top_library_cards,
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


# ---------------------------------------------------------------------------
# 1. Earth Rumble (earthbend 2 + reflexive fight)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EarthRumbleChoiceHandler:
    operation: str = EARTH_RUMBLE_OP
    handler_id: str = EARTH_RUMBLE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.earthbend_reflexive_fight"
    rule_references: tuple[str, ...] = ("122.1a", "400.7", "603.12", "701.14", "701.66a")
    capability_dependencies: tuple[str, ...] = (EARTH_RUMBLE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_48_version",
        "_actor",
        "_source_ref",
        "earthbend_amount",
    )
    reads_paths: tuple[str, ...] = ("players.zones.battlefield", "players.stats")
    replay_fixture: str = "earth_rumble_earthbend_fight"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {EARTH_RUMBLE_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        amount = int(effect.get("earthbend_amount", EARTH_RUMBLE_AMOUNT))

        raw_lands = effect.get("legal_land_refs")
        if raw_lands is not None:
            legal_lands = tuple(str(r) for r in raw_lands if r)
        else:
            legal_lands = legal_controlled_land_refs(context, actor)

        legal_ctrl_creatures = tuple(
            str(r)
            for r in (
                effect.get("legal_controller_creature_refs")
                if effect.get("legal_controller_creature_refs") is not None
                else legal_controlled_creature_refs(context, actor)
            )
            if r
        )
        legal_opp_creatures = tuple(
            str(r)
            for r in (
                effect.get("legal_opponent_creature_refs")
                if effect.get("legal_opponent_creature_refs") is not None
                else legal_opponent_creature_refs(context, actor)
            )
            if r
        )

        continuation = FrozenMap(
            {
                "op": EARTH_RUMBLE_OP,
                "p2_b5_48_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "earthbend_amount": amount,
            }
        )

        if not legal_lands:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_legal_land_to_earthbend",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Choose a land you control to earthbend {amount} for {EARTH_RUMBLE_NAME}. "
                "Optionally choose a creature you control and an opponent's creature to fight."
            ),
            choice=ObjectChoice(
                field_name="target_land_ref",
                zones=("battlefield",),
                legal_refs=legal_lands,
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": EARTH_RUMBLE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "earthbend_amount": amount,
                    "legal_land_refs": legal_lands,
                    "legal_controller_creature_refs": legal_ctrl_creatures,
                    "legal_opponent_creature_refs": legal_opp_creatures,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {EARTH_RUMBLE_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        amount = int(effect.get("earthbend_amount", EARTH_RUMBLE_AMOUNT))

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{EARTH_RUMBLE_NAME}: expected mapping response, got {type(response).__name__}"
            )

        legal_lands = set(legal_controlled_land_refs(context, actor))
        target_land_ref = str(response.get("target_land_ref") or "")
        if not target_land_ref or target_land_ref not in legal_lands:
            raise SemanticChoiceError(
                f"{EARTH_RUMBLE_NAME}: target_land_ref {target_land_ref!r} is not a legal land you control"
            )

        fighter_ref = str(response.get("fighter_ref") or "")
        opponent_creature_ref = str(response.get("opponent_creature_ref") or "")

        if fighter_ref:
            legal_fighters = set(legal_controlled_creature_refs(context, actor))
            # Newly earthbent land becomes a creature before the reflexive fight resolves.
            legal_fighters.add(target_land_ref)
            if fighter_ref not in legal_fighters:
                raise SemanticChoiceError(
                    f"{EARTH_RUMBLE_NAME}: fighter_ref {fighter_ref!r} is not a legal creature you control"
                )
        if opponent_creature_ref:
            legal_opps = set(legal_opponent_creature_refs(context, actor))
            if opponent_creature_ref not in legal_opps:
                raise SemanticChoiceError(
                    f"{EARTH_RUMBLE_NAME}: opponent_creature_ref {opponent_creature_ref!r} "
                    "is not a legal creature an opponent controls"
                )

        if not fighter_ref:
            opponent_creature_ref = ""

        intent = EarthRumbleIntent(
            source_ref=source_ref,
            controller=actor,
            target_land_ref=target_land_ref,
            earthbend_amount=amount,
            fighter_ref=fighter_ref,
            opponent_creature_ref=opponent_creature_ref,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Jet, Rebel Leader (attack trigger: look 5, put creature MV <= 3 attacking)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class JetRebelLeaderChoiceHandler:
    operation: str = JET_REBEL_LEADER_OP
    handler_id: str = JET_REBEL_LEADER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attacks_look_put_attacking"
    rule_references: tuple[str, ...] = ("401.3", "508.2", "508.4", "603.2", "701.16")
    capability_dependencies: tuple[str, ...] = (JET_REBEL_LEADER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_48_version",
        "_actor",
        "_source_ref",
        "look_count",
        "max_mana_value",
        "defending_player",
    )
    reads_paths: tuple[str, ...] = ("players.zones.library", "players.zones.battlefield")
    replay_fixture: str = "jet_rebel_leader_attack_trigger"

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {JET_REBEL_LEADER_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        look_count = int(effect.get("look_count", JET_LOOK_COUNT))
        max_mv = int(effect.get("max_mana_value", JET_MAX_MANA_VALUE))
        defending_player = str(effect.get("defending_player") or "")

        looked_cards = top_library_cards(context, actor, look_count)
        looked_refs = tuple(str(getattr(c, "ref", "") or "") for c in looked_cards)
        raw_eligible = effect.get("eligible_creature_refs")
        if raw_eligible is not None:
            eligible_refs = tuple(str(r) for r in raw_eligible if r)
        else:
            eligible_refs = legal_jet_creature_refs(
                context,
                actor,
                look_count=look_count,
                max_mana_value=max_mv,
            )

        continuation = FrozenMap(
            {
                "op": JET_REBEL_LEADER_OP,
                "p2_b5_48_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "look_count": look_count,
                "max_mana_value": max_mv,
                "defending_player": defending_player,
            }
        )

        if not looked_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="empty_library",
                    prepend_effects=(),
                ),
            )

        if not eligible_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=continuation,
                auto_continue=AutoContinue(
                    reason="no_eligible_creature_mv_le_3",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may choose a creature card with mana value {max_mv} or less "
                f"from the top {look_count} cards of your library to put onto the "
                "battlefield tapped and attacking (or leave blank to decline)."
            ),
            choice=ScalarChoice(
                field_name="chosen_ref",
                legal_values=("", *eligible_refs),
            ),
            public_context=FrozenMap(
                {
                    "card_name": JET_REBEL_LEADER_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "look_count": look_count,
                    "max_mana_value": max_mv,
                    "defending_player": defending_player,
                    "looked_refs": looked_refs,
                    "eligible_creature_refs": eligible_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
            auto_continue=None,
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_48_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b5_48_version for {JET_REBEL_LEADER_NAME}"
            )
        actor = str(
            effect.get("_actor")
            or effect.get("controller")
            or getattr(context, "actor", "")
            or ""
        )
        source_ref = str(effect.get("_source_ref") or effect.get("source_ref") or "")
        look_count = int(effect.get("look_count", JET_LOOK_COUNT))
        max_mv = int(effect.get("max_mana_value", JET_MAX_MANA_VALUE))
        defending_player = str(effect.get("defending_player") or "")

        if not isinstance(response, Mapping):
            raise SemanticChoiceError(
                f"{JET_REBEL_LEADER_NAME}: expected mapping response, got {type(response).__name__}"
            )

        chosen_ref = str(response.get("chosen_ref") or "")
        if chosen_ref:
            eligible = set(
                legal_jet_creature_refs(
                    context,
                    actor,
                    look_count=look_count,
                    max_mana_value=max_mv,
                )
            )
            if chosen_ref not in eligible:
                raise SemanticChoiceError(
                    f"{JET_REBEL_LEADER_NAME}: chosen_ref {chosen_ref!r} is not an eligible "
                    f"creature card with mana value {max_mv} or less in the top {look_count} cards"
                )

        intent = JetRebelLeaderIntent(
            source_ref=source_ref,
            controller=actor,
            chosen_ref=chosen_ref,
            defending_player=defending_player,
            look_count=look_count,
            max_mana_value=max_mv,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_48_CHOICE_HANDLERS = (
    EarthRumbleChoiceHandler(),
    JetRebelLeaderChoiceHandler(),
)
