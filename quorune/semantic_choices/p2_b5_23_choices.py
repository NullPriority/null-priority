"""Stage B semantic choice handlers for P2 Batch 5 ``p2-sb-203``
(``p2-b5-23``).

1. ``RestorativeTechniqueChoiceHandler`` — Target player gains 2 life, searches
   their library for a basic land card, puts it onto the battlefield tapped,
   then shuffles. Put a +1/+1 counter on up to one target creature.
2. ``TerrificTeamUpChoiceHandler`` — One or two target creatures you control
   each get +1/+0 until end of turn, then each deals damage equal to its power
   to target creature an opponent controls.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b5_23_runtime import (
    RESTORATIVE_CAPABILITY,
    RESTORATIVE_HANDLER_ID,
    RESTORATIVE_NAME,
    RESTORATIVE_OP,
    TEAM_UP_CAPABILITY,
    TEAM_UP_HANDLER_ID,
    TEAM_UP_NAME,
    TEAM_UP_OP,
    RestorativeTechniqueIntent,
    TerrificTeamUpIntent,
    _current_turn_sequence,
    legal_restorative_basic_lands_in_library,
    legal_restorative_creature_targets,
    legal_restorative_player_targets,
    legal_team_up_attacker_targets,
    legal_team_up_defender_targets,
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


def _extract_single_value(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_value(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        for key in (field_name, "target_ref", "selected_ref", "chosen_ref", "ref"):
            if key in response:
                return _extract_single_value(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_value(response[key], field_name)
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        text = response.strip()
        return (text,) if text else ()
    if isinstance(response, (list, tuple)):
        out: list[str] = []
        for item in response:
            if item:
                val = str(item).strip()
                if val and val not in out:
                    out.append(val)
        return tuple(out)
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_refs",
            "selected_refs",
            "chosen_refs",
            "refs",
        ):
            if key in response:
                return _extract_ref_tuple(response[key], field_name)
        return ()
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Restorative Technique
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class RestorativeTechniqueChoiceHandler:
    operation: str = RESTORATIVE_OP
    handler_id: str = RESTORATIVE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.gain_life_ramp_basic_tapped_counter"
    face_names: frozenset[str] = frozenset({RESTORATIVE_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "119.1",
        "122.1a",
        "608.2b",
        "701.19",
        "701.20",
    )
    capability_dependencies: tuple[str, ...] = (RESTORATIVE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_23_version",
        "_actor",
        "_source_ref",
        "target_player",
        "target_creature_ref",
        "chosen_land_ref",
        "fail_to_find",
        "_creature_step_done",
        "_search_done",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "target_player",
        "legal_players",
        "legal_creatures",
        "legal_lands",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "cards.zone",
        "cards.tapped",
        "cards.counters",
        "players.zones.library",
    )
    replay_fixture: str = "restorative_technique_ramp_and_counter"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_203",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Restorative Technique"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        target_player = str(effect.get("target_player") or "")
        target_creature_ref = str(effect.get("target_creature_ref") or "")
        chosen_land_ref = str(effect.get("chosen_land_ref") or "")
        fail_to_find = bool(effect.get("fail_to_find", False))
        creature_step_done = bool(
            effect.get("_creature_step_done", False) or target_creature_ref
        )
        search_done = bool(
            effect.get("_search_done", False) or chosen_land_ref or fail_to_find
        )

        legal_players = legal_restorative_player_targets(context, actor)
        if not target_player:
            if not legal_players:
                intent = RestorativeTechniqueIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_player="",
                    target_creature_ref="",
                    chosen_land_ref="",
                    fail_to_find=True,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_players",
                        prepend_effects=(),
                    ),
                )
            choice = ScalarChoice(
                field_name="target_player",
                legal_values=legal_players,
                nonempty=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose target player for {RESTORATIVE_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": RESTORATIVE_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_players": legal_players,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": RESTORATIVE_OP,
                        "p2_b5_23_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                auto_continue=None,
            )

        if target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal player target for {RESTORATIVE_NAME}: {target_player}"
            )

        legal_creatures = legal_restorative_creature_targets(context, actor)
        if not creature_step_done:
            if not legal_creatures:
                creature_step_done = True
            else:
                choice = ObjectChoice(
                    field_name="target_creature_ref",
                    legal_refs=legal_creatures,
                    zones=("battlefield",),
                    minimum=0,
                    maximum=1,
                    distinct=True,
                )
                request = SemanticChoiceRequest(
                    prompt=f"Choose up to one target creature for {RESTORATIVE_NAME} (+1/+1 counter).",
                    choice=choice,
                    public_context=FrozenMap(
                        {
                            "card_name": RESTORATIVE_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "target_player": target_player,
                            "legal_creatures": legal_creatures,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            "op": RESTORATIVE_OP,
                            "p2_b5_23_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "target_player": target_player,
                            "_creature_step_done": True,
                        }
                    ),
                    auto_continue=None,
                )

        if target_creature_ref and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {RESTORATIVE_NAME}: {target_creature_ref}"
            )

        legal_lands = legal_restorative_basic_lands_in_library(
            context, target_player
        )
        if not search_done:
            if not legal_lands:
                fail_to_find = True
                search_done = True
            else:
                choice = ObjectChoice(
                    field_name="chosen_land_ref",
                    legal_refs=legal_lands,
                    zones=("library",),
                    minimum=0,
                    maximum=1,
                    distinct=True,
                )
                request = SemanticChoiceRequest(
                    prompt=f"{target_player} may choose a basic land card for {RESTORATIVE_NAME}.",
                    choice=choice,
                    public_context=FrozenMap(
                        {
                            "card_name": RESTORATIVE_NAME,
                            "source_ref": source_ref,
                            "controller": actor,
                            "target_player": target_player,
                            "legal_lands": legal_lands,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    continuation_effect=FrozenMap(
                        {
                            "op": RESTORATIVE_OP,
                            "p2_b5_23_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "target_player": target_player,
                            "target_creature_ref": target_creature_ref,
                            "_creature_step_done": True,
                            "_search_done": True,
                        }
                    ),
                    auto_continue=None,
                )

        if chosen_land_ref and chosen_land_ref not in legal_lands:
            raise SemanticChoiceError(
                f"Illegal basic land choice for {RESTORATIVE_NAME}: {chosen_land_ref}"
            )

        intent = RestorativeTechniqueIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            chosen_land_ref=chosen_land_ref,
            fail_to_find=fail_to_find,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="all_targets_and_search_bound",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Restorative Technique"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        target_player = str(effect.get("target_player") or "")
        target_creature_ref = str(effect.get("target_creature_ref") or "")
        chosen_land_ref = str(effect.get("chosen_land_ref") or "")
        fail_to_find = bool(effect.get("fail_to_find", False))
        creature_step_done = bool(effect.get("_creature_step_done", False))
        search_done = bool(effect.get("_search_done", False))

        if isinstance(response, Mapping):
            if not target_player and response.get("target_player"):
                target_player = str(response["target_player"]).strip()
            if not target_creature_ref and response.get("target_creature_ref"):
                target_creature_ref = _extract_single_value(
                    response, "target_creature_ref"
                )
            if not chosen_land_ref and response.get("chosen_land_ref"):
                chosen_land_ref = _extract_single_value(
                    response, "chosen_land_ref"
                )
            if response.get("fail_to_find") is True:
                fail_to_find = True
        elif response is not None:
            if not target_player:
                target_player = _extract_single_value(response, "target_player")
            elif not search_done and creature_step_done:
                chosen_land_ref = _extract_single_value(
                    response, "chosen_land_ref"
                )
            elif not creature_step_done:
                target_creature_ref = _extract_single_value(
                    response, "target_creature_ref"
                )

        legal_players = legal_restorative_player_targets(context, actor)
        if not target_player or target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal or missing target player for {RESTORATIVE_NAME}: {target_player}"
            )

        legal_creatures = legal_restorative_creature_targets(context, actor)
        if target_creature_ref and target_creature_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"Illegal creature target for {RESTORATIVE_NAME}: {target_creature_ref}"
            )

        legal_lands = legal_restorative_basic_lands_in_library(
            context, target_player
        )
        if chosen_land_ref and chosen_land_ref not in legal_lands:
            raise SemanticChoiceError(
                f"Illegal basic land choice for {RESTORATIVE_NAME}: {chosen_land_ref}"
            )

        intent = RestorativeTechniqueIntent(
            actor=actor,
            source_ref=source_ref,
            target_player=target_player,
            target_creature_ref=target_creature_ref,
            chosen_land_ref=chosen_land_ref,
            fail_to_find=bool(fail_to_find or not chosen_land_ref),
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Terrific Team-Up
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class TerrificTeamUpChoiceHandler:
    operation: str = TEAM_UP_OP
    handler_id: str = TEAM_UP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.pump_one_or_two_bite_target"
    face_names: frozenset[str] = frozenset({TEAM_UP_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "120.1",
        "202.3",
        "514.2",
        "601.2f",
        "608.2b",
        "613.4c",
    )
    capability_dependencies: tuple[str, ...] = (TEAM_UP_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_23_version",
        "_actor",
        "_source_ref",
        "attacker_refs",
        "defender_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_attackers",
        "legal_defenders",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "cards.marked_damage",
        "players.stats",
    )
    replay_fixture: str = "terrific_team_up_pump_and_bite"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_203",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Terrific Team-Up"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        legal_attackers = legal_team_up_attacker_targets(context, actor)
        legal_defenders = legal_team_up_defender_targets(context, actor)

        raw_attackers = effect.get("attacker_refs")
        attacker_refs = _extract_ref_tuple(raw_attackers, "attacker_refs")
        defender_ref = str(effect.get("defender_ref") or "")

        if not attacker_refs:
            if not legal_attackers:
                intent = TerrificTeamUpIntent(
                    actor=actor,
                    source_ref=source_ref,
                    attacker_refs=(),
                    defender_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_attackers",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="attacker_refs",
                legal_refs=legal_attackers,
                zones=("battlefield",),
                minimum=1,
                maximum=min(2, len(legal_attackers)),
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose one or two target creatures you control for {TEAM_UP_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEAM_UP_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_attackers": legal_attackers,
                        "legal_defenders": legal_defenders,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEAM_UP_OP,
                        "p2_b5_23_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "defender_ref": defender_ref,
                    }
                ),
                auto_continue=None,
            )

        if len(attacker_refs) > 2:
            raise SemanticChoiceError(
                f"Too many attackers chosen for {TEAM_UP_NAME}: {len(attacker_refs)}"
            )
        for ref in attacker_refs:
            if ref not in legal_attackers:
                raise SemanticChoiceError(
                    f"Illegal attacker target for {TEAM_UP_NAME}: {ref}"
                )

        if not defender_ref:
            if not legal_defenders:
                intent = TerrificTeamUpIntent(
                    actor=actor,
                    source_ref=source_ref,
                    attacker_refs=attacker_refs,
                    defender_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=None,
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_defenders",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="defender_ref",
                legal_refs=legal_defenders,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose target creature an opponent controls for {TEAM_UP_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": TEAM_UP_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "attacker_refs": attacker_refs,
                        "legal_defenders": legal_defenders,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": TEAM_UP_OP,
                        "p2_b5_23_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "attacker_refs": attacker_refs,
                    }
                ),
                auto_continue=None,
            )

        if defender_ref not in legal_defenders:
            raise SemanticChoiceError(
                f"Illegal defender target for {TEAM_UP_NAME}: {defender_ref}"
            )

        intent = TerrificTeamUpIntent(
            actor=actor,
            source_ref=source_ref,
            attacker_refs=attacker_refs,
            defender_ref=defender_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=None,
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="all_targets_bound",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b5_23_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_23_version for Terrific Team-Up"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        legal_attackers = legal_team_up_attacker_targets(context, actor)
        legal_defenders = legal_team_up_defender_targets(context, actor)

        attacker_refs = _extract_ref_tuple(
            effect.get("attacker_refs"), "attacker_refs"
        )
        defender_ref = str(effect.get("defender_ref") or "")

        if isinstance(response, Mapping):
            if not attacker_refs and response.get("attacker_refs") is not None:
                attacker_refs = _extract_ref_tuple(response, "attacker_refs")
            if not defender_ref and response.get("defender_ref") is not None:
                defender_ref = _extract_single_value(response, "defender_ref")
        elif response is not None:
            if not attacker_refs:
                attacker_refs = _extract_ref_tuple(response, "attacker_refs")
            elif not defender_ref:
                defender_ref = _extract_single_value(response, "defender_ref")

        if not attacker_refs or len(attacker_refs) > 2:
            raise SemanticChoiceError(
                f"{TEAM_UP_NAME} requires 1 or 2 attacker targets, got {len(attacker_refs)}"
            )
        for ref in attacker_refs:
            if ref not in legal_attackers:
                raise SemanticChoiceError(
                    f"Illegal attacker target for {TEAM_UP_NAME}: {ref}"
                )
        if defender_ref and defender_ref not in legal_defenders:
            raise SemanticChoiceError(
                f"Illegal defender target for {TEAM_UP_NAME}: {defender_ref}"
            )

        intent = TerrificTeamUpIntent(
            actor=actor,
            source_ref=source_ref,
            attacker_refs=attacker_refs,
            defender_ref=defender_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_23_CHOICE_HANDLERS = (
    RestorativeTechniqueChoiceHandler(),
    TerrificTeamUpChoiceHandler(),
)
