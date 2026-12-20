"""Consolidated P2 Stage B choices module: damage_removal_14_choices.

Bundles: p2_b4_18_choices, p2_b4_49_choices, p2_b7_02_choices, p2_b7_21_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.damage_removal_valiant_vrondiss_runtime import (
    VALIANT_ENDEAVOR_CAPABILITY,
    VALIANT_ENDEAVOR_HANDLER_ID,
    VALIANT_ENDEAVOR_NAME,
    VALIANT_ENDEAVOR_OP,
    VRONDISS_DICE_ROLL_CAPABILITY,
    VRONDISS_DICE_ROLL_HANDLER_ID,
    VRONDISS_DICE_ROLL_OP,
    VRONDISS_ENRAGE_CAPABILITY,
    VRONDISS_ENRAGE_HANDLER_ID,
    VRONDISS_ENRAGE_OP,
    VRONDISS_NAME,
    ValiantEndeavorIntent,
    VrondissDiceRollIntent,
    VrondissEnrageIntent,
    roll_valiant_endeavor_dice,
)
from .model import (
    AutoContinue,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_capricious_cruel_runtime import (
    CAPRICIOUS_EFREET_CAPABILITY,
    CAPRICIOUS_EFREET_HANDLER_ID,
    CAPRICIOUS_EFREET_NAME,
    CAPRICIOUS_EFREET_OP,
    CRUEL_ULTIMATUM_CAPABILITY,
    CRUEL_ULTIMATUM_HANDLER_ID,
    CRUEL_ULTIMATUM_NAME,
    CRUEL_ULTIMATUM_OP,
    CapriciousEfreetUpkeepIntent,
    CruelUltimatumIntent,
    _current_turn_sequence,
    legal_opponent_nonland_targets,
    legal_opponents,
    legal_own_nonland_targets,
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
from ..semantic_runtime.damage_removal_10_runtime import (
    BURN_CAPABILITY,
    BURN_CONTROLLER_DAMAGE,
    BURN_CREATURE_DAMAGE,
    BURN_HANDLER_ID,
    BURN_NAME,
    BURN_OP,
    VENOM_CAPABILITY,
    VENOM_HANDLER_ID,
    VENOM_NAME,
    VENOM_OP,
    BurnTheAccursedIntent,
    VenomConnoisseurIntent,
    legal_burn_the_accursed_targets,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.damage_removal_pestilent_redcap_runtime import (
    PESTILENT_HAZE_CAPABILITY,
    PESTILENT_HAZE_HANDLER_ID,
    PESTILENT_HAZE_MODES,
    PESTILENT_HAZE_NAME,
    PESTILENT_HAZE_OP,
    REDCAP_MELEE_CAPABILITY,
    REDCAP_MELEE_DAMAGE,
    REDCAP_MELEE_HANDLER_ID,
    REDCAP_MELEE_NAME,
    REDCAP_MELEE_OP,
    PestilentHazeIntent,
    RedcapMeleeIntent,
    _card_by_ref,
    is_nonred_permanent,
    legal_controlled_lands,
    legal_redcap_melee_targets,
)


# === p2_b4_18_choices ===
def _extract_scalar(response: Any, field_name: str) -> Any:
    if isinstance(response, Mapping):
        if field_name in response:
            return response[field_name]
        if "value" in response:
            return response["value"]
        if "choice" in response:
            return response["choice"]
        raise SemanticChoiceError(
            f"Response mapping missing expected field {field_name!r}: {dict(response)!r}"
        )
    return response


# ---------------------------------------------------------------------------
# 1. Valiant Endeavor
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ValiantEndeavorChoiceHandler:
    operation: str = VALIANT_ENDEAVOR_OP
    handler_id: str = VALIANT_ENDEAVOR_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.roll_two_d6_destroy_and_create_knights"
    rule_references: tuple[str, ...] = ("111.1", "701.7", "706.2")
    capability_dependencies: tuple[str, ...] = (VALIANT_ENDEAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_18_version",
        "_actor",
        "_source_ref",
        "_roll_results",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "roll_results",
        "sides",
    )
    mutation_path: tuple[str, ...] = (
        "zones.battlefield",
        "zones.graveyard",
        "annotations",
    )
    replay_fixture: str = "valiant-endeavor-roll-two-d6"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_138",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Valiant Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Valiant Endeavor requires an actor")

        raw_rolls = effect.get("_roll_results")
        if (
            isinstance(raw_rolls, (list, tuple))
            and len(raw_rolls) == 2
            and all(type(v) is int and 1 <= v <= 6 for v in raw_rolls)
        ):
            roll_results = (raw_rolls[0], raw_rolls[1])
        else:
            occurrence = roll_valiant_endeavor_dice(
                context, seat=actor, source_ref=source_ref
            )
            roll_results = (occurrence.results[0], occurrence.results[1])

        cont = dict(effect)
        cont["_roll_results"] = list(roll_results)

        if roll_results[0] == roll_results[1]:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(cont),
                preparation_intents=(
                    ValiantEndeavorIntent(
                        actor=actor,
                        source_ref=source_ref,
                        roll_results=roll_results,
                        chosen_index=0,
                    ),
                ),
                auto_continue=AutoContinue(reason="valiant_endeavor_doubles"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"Valiant Endeavor: rolled {roll_results[0]} and {roll_results[1]} on 2d6. "
                "Choose index 0 or 1 for the destroy power threshold "
                "(the other result is the number of 2/2 Knight tokens created)."
            ),
            choice=ScalarChoice(
                field_name="chosen_index",
                legal_values=(0, 1),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VALIANT_ENDEAVOR_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "roll_results": roll_results,
                    "sides": 6,
                }
            ),
        )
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
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Valiant Endeavor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_rolls = effect.get("_roll_results")
        if (
            not isinstance(raw_rolls, (list, tuple))
            or len(raw_rolls) != 2
            or any(type(v) is not int or not (1 <= v <= 6) for v in raw_rolls)
        ):
            raise SemanticChoiceError(
                f"Valiant Endeavor continuation missing valid _roll_results; got {raw_rolls!r}"
            )
        roll_results = (raw_rolls[0], raw_rolls[1])

        chosen_index = _extract_scalar(response, "chosen_index")
        if type(chosen_index) is not int or chosen_index not in (0, 1):
            raise SemanticChoiceError(
                f"Valiant Endeavor requires chosen_index 0 or 1; got {chosen_index!r}"
            )

        return SemanticChoiceCompletion(
            intents=(
                ValiantEndeavorIntent(
                    actor=actor,
                    source_ref=source_ref,
                    roll_results=roll_results,
                    chosen_index=chosen_index,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Vrondiss, Rage of Ancients — Enrage
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VrondissEnrageChoiceHandler:
    operation: str = VRONDISS_ENRAGE_OP
    handler_id: str = VRONDISS_ENRAGE_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.enrage_create_dragon_spirit_token"
    rule_references: tuple[str, ...] = ("111.1", "120.3", "603.2")
    capability_dependencies: tuple[str, ...] = (VRONDISS_ENRAGE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_18_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("zones.battlefield",)
    replay_fixture: str = "vrondiss-enrage-dragon-spirit"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_138",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Enrage)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Vrondiss (Enrage) requires an actor")

        request = SemanticChoiceRequest(
            prompt=(
                "Vrondiss, Rage of Ancients (Enrage): create a 5/4 red and green "
                'Dragon Spirit creature token with "When this token deals damage, '
                'sacrifice it."?'
            ),
            choice=ScalarChoice(
                field_name="create_token",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VRONDISS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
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
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Enrage)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        create_token = _extract_scalar(response, "create_token")
        if type(create_token) is not bool:
            raise SemanticChoiceError(
                f"Vrondiss (Enrage) requires a boolean create_token choice; got {create_token!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                VrondissEnrageIntent(
                    actor=actor,
                    source_ref=source_ref,
                    create_token=create_token,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Vrondiss, Rage of Ancients — Dice Roll self-damage
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class VrondissDiceRollChoiceHandler:
    operation: str = VRONDISS_DICE_ROLL_OP
    handler_id: str = VRONDISS_DICE_ROLL_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.dice_roll_self_damage"
    rule_references: tuple[str, ...] = ("120.3", "603.2", "706.2")
    capability_dependencies: tuple[str, ...] = (VRONDISS_DICE_ROLL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_18_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ("cards.marked_damage",)
    replay_fixture: str = "vrondiss-dice-roll-self-damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_138",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Dice Roll)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Vrondiss (Dice Roll) requires an actor")

        request = SemanticChoiceRequest(
            prompt=(
                "Vrondiss, Rage of Ancients: you rolled one or more dice. "
                "Have Vrondiss deal 1 damage to itself?"
            ),
            choice=ScalarChoice(
                field_name="deal_damage",
                legal_values=(True, False),
            ),
            public_context=FrozenMap(
                {
                    "card_name": VRONDISS_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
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
        if effect.get("p2_b4_18_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_18_version for Vrondiss (Dice Roll)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        deal_damage = _extract_scalar(response, "deal_damage")
        if type(deal_damage) is not bool:
            raise SemanticChoiceError(
                f"Vrondiss (Dice Roll) requires a boolean deal_damage choice; got {deal_damage!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                VrondissDiceRollIntent(
                    actor=actor,
                    source_ref=source_ref,
                    deal_damage=deal_damage,
                ),
            ),
        )


P2_B4_18_CHOICE_HANDLERS = (
    ValiantEndeavorChoiceHandler(),
    VrondissEnrageChoiceHandler(),
    VrondissDiceRollChoiceHandler(),
)


# === p2_b4_49_choices ===
def _extract_optional_str(response: Any, *field_names: str) -> str | None:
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
        for key in field_names:
            if key in response:
                return _extract_optional_str(response[key], *field_names)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_ref_tuple(raw: Any) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        result: list[str] = []
        seen: set[str] = set()
        for item in raw:
            if item is None:
                continue
            s = str(item)
            if s and s not in seen:
                seen.add(s)
                result.append(s)
        return tuple(result)
    raise SemanticChoiceError(f"Unsupported ref list: {type(raw).__name__}")


# ---------------------------------------------------------------------------
# 1. Capricious Efreet — upkeep random destroy trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CapriciousEfreetUpkeepChoiceHandler:
    operation: str = CAPRICIOUS_EFREET_OP
    handler_id: str = CAPRICIOUS_EFREET_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.upkeep.target_and_destroy_random"
    rule_references: tuple[str, ...] = ("603.2", "608.2b", "701.7", "702.12")
    capability_dependencies: tuple[str, ...] = (CAPRICIOUS_EFREET_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_49_version",
        "_actor",
        "_source_ref",
        "own_target_ref",
        "opponent_target_refs",
        "random_index",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_own_refs",
        "legal_opponent_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.battlefield",
        "players.zones.graveyard",
        "players.stats",
    )
    replay_fixture: str = "capricious_efreet_upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_169",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_49_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_49_version for Capricious Efreet"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        raw_rand = effect.get("random_index")
        random_index = int(raw_rand) if raw_rand is not None else None

        legal_own = legal_own_nonland_targets(context, actor)
        legal_opp = legal_opponent_nonland_targets(context, actor)

        if "own_target_ref" in effect:
            raw_own = effect.get("own_target_ref")
            own_target_ref = str(raw_own) if raw_own else None
            if own_target_ref is not None and own_target_ref not in legal_own:
                raise SemanticChoiceError(
                    f"Illegal own nonland target for {CAPRICIOUS_EFREET_NAME}: {own_target_ref}"
                )
            opp_refs = _extract_ref_tuple(effect.get("opponent_target_refs"))
            if len(opp_refs) > 2:
                raise SemanticChoiceError(
                    f"{CAPRICIOUS_EFREET_NAME} accepts at most 2 opponent nonland targets"
                )
            for ref in opp_refs:
                if ref not in legal_opp:
                    raise SemanticChoiceError(
                        f"Illegal opponent nonland target for {CAPRICIOUS_EFREET_NAME}: {ref}"
                    )
            intent = CapriciousEfreetUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                own_target_ref=own_target_ref,
                opponent_target_refs=opp_refs,
                turn_sequence=turn_seq,
                random_index=random_index,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CAPRICIOUS_EFREET_OP,
                        "p2_b4_49_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "own_target_ref": own_target_ref,
                        "opponent_target_refs": opp_refs,
                        "random_index": random_index,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        if not legal_own:
            intent = CapriciousEfreetUpkeepIntent(
                actor=actor,
                source_ref=source_ref,
                own_target_ref=None,
                opponent_target_refs=(),
                turn_sequence=turn_seq,
                random_index=random_index,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CAPRICIOUS_EFREET_OP,
                        "p2_b4_49_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "own_target_ref": None,
                        "opponent_target_refs": (),
                        "random_index": random_index,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_own_permanent",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="own_target_ref",
            legal_refs=legal_own,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=(
                f"{CAPRICIOUS_EFREET_NAME}: choose target nonland permanent you "
                "control (and up to two target nonland permanents you don't control)."
            ),
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CAPRICIOUS_EFREET_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_own_refs": legal_own,
                    "legal_opponent_refs": legal_opp,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CAPRICIOUS_EFREET_OP,
                    "p2_b4_49_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "random_index": random_index,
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
        if effect.get("p2_b4_49_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_49_version for Capricious Efreet"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_rand = effect.get("random_index")
        random_index = int(raw_rand) if raw_rand is not None else None
        legal_own = legal_own_nonland_targets(context, actor)
        legal_opp = legal_opponent_nonland_targets(context, actor)

        own_target_ref = _extract_optional_str(
            response, "own_target_ref", "selected_refs", "target_refs", "refs"
        )
        if not own_target_ref or own_target_ref not in legal_own:
            raise SemanticChoiceError(
                f"Illegal own nonland target for {CAPRICIOUS_EFREET_NAME}: {own_target_ref}"
            )
        opp_refs: tuple[str, ...] = ()
        if isinstance(response, Mapping) and "opponent_target_refs" in response:
            opp_refs = _extract_ref_tuple(response.get("opponent_target_refs"))
            if len(opp_refs) > 2:
                raise SemanticChoiceError(
                    f"{CAPRICIOUS_EFREET_NAME} accepts at most 2 opponent nonland targets"
                )
            for ref in opp_refs:
                if ref not in legal_opp:
                    raise SemanticChoiceError(
                        f"Illegal opponent nonland target for {CAPRICIOUS_EFREET_NAME}: {ref}"
                    )

        turn_seq = _current_turn_sequence(context)
        intent = CapriciousEfreetUpkeepIntent(
            actor=actor,
            source_ref=source_ref,
            own_target_ref=own_target_ref,
            opponent_target_refs=opp_refs,
            turn_sequence=turn_seq,
            random_index=random_index,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Cruel Ultimatum — six-step asymmetric sorcery
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CruelUltimatumChoiceHandler:
    operation: str = CRUEL_ULTIMATUM_OP
    handler_id: str = CRUEL_ULTIMATUM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.cruel_ultimatum_sequence"
    rule_references: tuple[str, ...] = (
        "118.12",
        "119.3",
        "121.1",
        "608.2c",
        "701.9",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (CRUEL_ULTIMATUM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_49_version",
        "_actor",
        "_source_ref",
        "target_opponent",
        "sacrifice_ref",
        "discard_refs",
        "return_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = (
        "players.life",
        "players.zones.battlefield",
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
        "players.stats",
    )
    replay_fixture: str = "cruel_ultimatum_resolve"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_169",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_49_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_49_version for Cruel Ultimatum"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        sac_ref = str(effect["sacrifice_ref"]) if effect.get("sacrifice_ref") else None
        disc_refs = _extract_ref_tuple(effect.get("discard_refs"))
        ret_ref = str(effect["return_ref"]) if effect.get("return_ref") else None
        opps = legal_opponents(context, actor)

        if "target_opponent" in effect:
            raw_opp = effect.get("target_opponent")
            target_opponent = str(raw_opp) if raw_opp else None
            if target_opponent is not None and target_opponent not in opps:
                raise SemanticChoiceError(
                    f"Illegal target opponent for {CRUEL_ULTIMATUM_NAME}: {target_opponent}"
                )
            intent = CruelUltimatumIntent(
                actor=actor,
                source_ref=source_ref,
                target_opponent=target_opponent,
                turn_sequence=turn_seq,
                sacrifice_ref=sac_ref,
                discard_refs=disc_refs,
                return_ref=ret_ref,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRUEL_ULTIMATUM_OP,
                        "p2_b4_49_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": target_opponent,
                        "sacrifice_ref": sac_ref,
                        "discard_refs": disc_refs,
                        "return_ref": ret_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_choice",
                    prepend_effects=(),
                ),
            )

        if not opps:
            intent = CruelUltimatumIntent(
                actor=actor,
                source_ref=source_ref,
                target_opponent=None,
                turn_sequence=turn_seq,
                sacrifice_ref=sac_ref,
                discard_refs=disc_refs,
                return_ref=ret_ref,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": CRUEL_ULTIMATUM_OP,
                        "p2_b4_49_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": None,
                        "sacrifice_ref": sac_ref,
                        "discard_refs": disc_refs,
                        "return_ref": ret_ref,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_opponent",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_opponent",
            legal_values=opps,
        )
        request = SemanticChoiceRequest(
            prompt=f"{CRUEL_ULTIMATUM_NAME}: choose target opponent.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": CRUEL_ULTIMATUM_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_opponents": opps,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": CRUEL_ULTIMATUM_OP,
                    "p2_b4_49_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "sacrifice_ref": sac_ref,
                    "discard_refs": disc_refs,
                    "return_ref": ret_ref,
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
        if effect.get("p2_b4_49_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_49_version for Cruel Ultimatum"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        opps = legal_opponents(context, actor)
        target_opponent = _extract_optional_str(
            response, "target_opponent", "player_id", "player"
        )
        if not target_opponent or target_opponent not in opps:
            raise SemanticChoiceError(
                f"Illegal target opponent for {CRUEL_ULTIMATUM_NAME}: {target_opponent}"
            )
        sac_ref = (
            str(response["sacrifice_ref"])
            if isinstance(response, Mapping) and response.get("sacrifice_ref")
            else (str(effect["sacrifice_ref"]) if effect.get("sacrifice_ref") else None)
        )
        disc_refs = (
            _extract_ref_tuple(response.get("discard_refs"))
            if isinstance(response, Mapping) and "discard_refs" in response
            else _extract_ref_tuple(effect.get("discard_refs"))
        )
        ret_ref = (
            str(response["return_ref"])
            if isinstance(response, Mapping) and response.get("return_ref")
            else (str(effect["return_ref"]) if effect.get("return_ref") else None)
        )
        turn_seq = _current_turn_sequence(context)
        intent = CruelUltimatumIntent(
            actor=actor,
            source_ref=source_ref,
            target_opponent=target_opponent,
            turn_sequence=turn_seq,
            sacrifice_ref=sac_ref,
            discard_refs=disc_refs,
            return_ref=ret_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B4_49_CHOICE_HANDLERS = (
    CapriciousEfreetUpkeepChoiceHandler(),
    CruelUltimatumChoiceHandler(),
)


# === p2_b7_02_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class VenomConnoisseurChoiceHandler:
    handler_id: str = VENOM_HANDLER_ID
    operation: str = VENOM_OP
    capability: str = VENOM_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 603.2",
        "CR 608.2",
        "CR 613.1f",
        "CR 702.2",
    )
    capability_dependencies: tuple[str, ...] = (VENOM_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        intent = VenomConnoisseurIntent(
            controller=controller,
            source_ref=source_ref,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="venom_connoisseur_mandatory_trigger"),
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
            f"{VENOM_NAME} requires no player choice and should not reach complete()"
        )


@dataclass(frozen=True)
class BurnTheAccursedChoiceHandler:
    handler_id: str = BURN_HANDLER_ID
    operation: str = BURN_OP
    capability: str = BURN_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1",
        "CR 120.3",
        "CR 400.7",
        "CR 608.2",
        "CR 614.1a",
    )
    capability_dependencies: tuple[str, ...] = (BURN_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        legal_refs = legal_burn_the_accursed_targets(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creature_targets"),
                continuation_effect=FrozenMap({}),
            )
        request = SemanticChoiceRequest(
            prompt=f"{BURN_NAME}: Choose target creature.",
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BURN_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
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
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", None)
            or getattr(item, "ref", "")
            or ""
        )
        target_ref = _extract_single_ref(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target for {BURN_NAME}: {target_ref!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BurnTheAccursedIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    creature_damage=BURN_CREATURE_DAMAGE,
                    controller_damage=BURN_CONTROLLER_DAMAGE,
                ),
            ),
        )


P2_B7_02_CHOICE_HANDLERS = (
    VenomConnoisseurChoiceHandler(),
    BurnTheAccursedChoiceHandler(),
)


# === p2_b7_21_choices ===
def _extract_single_value(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if isinstance(response, (list, tuple)) and len(response) == 1 and isinstance(response[0], str):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_value(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single value for '{field_name}', got {response!r}"
    )


@dataclass(frozen=True)
class PestilentHazeChoiceHandler:
    handler_id: str = PESTILENT_HAZE_HANDLER_ID
    operation: str = PESTILENT_HAZE_OP
    capability: str = PESTILENT_HAZE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 122.1",
        "CR 306.5",
        "CR 611.2a",
        "CR 700.2",
    )
    capability_dependencies: tuple[str, ...] = (PESTILENT_HAZE_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        preset_mode = effect.get("mode")
        if isinstance(preset_mode, str) and preset_mode in PESTILENT_HAZE_MODES:
            intent = PestilentHazeIntent(
                controller=controller,
                source_ref=source_ref,
                mode=preset_mode,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason=f"mode_preselected:{preset_mode}"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        request = SemanticChoiceRequest(
            prompt=(
                f"{PESTILENT_HAZE_NAME}: Choose one — all creatures get -2/-2 "
                "until end of turn, or remove two loyalty counters from each planeswalker."
            ),
            choice=ScalarChoice(
                field_name="mode",
                legal_values=PESTILENT_HAZE_MODES,
            ),
            public_context=FrozenMap(
                {
                    "card_name": PESTILENT_HAZE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "modes": PESTILENT_HAZE_MODES,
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
        mode = _extract_single_value(response, "mode")
        if mode not in PESTILENT_HAZE_MODES:
            raise SemanticChoiceError(
                f"Illegal mode for {PESTILENT_HAZE_NAME}: {mode!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                PestilentHazeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    mode=mode,
                ),
            ),
        )


@dataclass(frozen=True)
class RedcapMeleeChoiceHandler:
    handler_id: str = REDCAP_MELEE_HANDLER_ID
    operation: str = REDCAP_MELEE_OP
    capability: str = REDCAP_MELEE_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 105.1",
        "CR 120.3",
        "CR 608.2",
        "CR 701.17",
    )
    capability_dependencies: tuple[str, ...] = (REDCAP_MELEE_CAPABILITY,)

    def _prepare_for_target(
        self,
        host_or_query: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
        target_ref: str,
    ) -> SemanticChoicePreparation:
        _, target_card = _card_by_ref(host_or_query, target_ref)
        if target_card is None or getattr(target_card, "zone", None) != "battlefield":
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_target_missing"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        nonred = is_nonred_permanent(host_or_query, target_card)
        if not nonred:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_red_target_no_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        lands = legal_controlled_lands(host_or_query, controller)
        if not lands:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_no_lands_to_sacrifice"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        preset_land = effect.get("sacrifice_land_ref")
        if isinstance(preset_land, str) and preset_land in lands:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref=target_ref,
                sacrifice_land_ref=preset_land,
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_land_preselected"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["target_ref"] = target_ref
        continuation["_stage"] = "sacrifice_land"
        request = SemanticChoiceRequest(
            prompt=(
                f"{REDCAP_MELEE_NAME}: A nonred permanent is dealt 4 damage. "
                "Sacrifice a land you control."
            ),
            choice=ObjectChoice(
                field_name="sacrifice_land_ref",
                zones=("battlefield",),
                legal_refs=lands,
                minimum=1,
                maximum=min(1, len(lands)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": REDCAP_MELEE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "target_ref": target_ref,
                    "stage": "sacrifice_land",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")
        if target_ref:
            return self._prepare_for_target(
                host_or_query, effect, controller, source_ref, target_ref
            )

        targets = legal_redcap_melee_targets(host_or_query)
        if not targets:
            intent = RedcapMeleeIntent(
                controller=controller,
                source_ref=source_ref,
                target_ref="",
                damage=REDCAP_MELEE_DAMAGE,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="redcap_melee_no_legal_targets"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["_stage"] = "target"
        request = SemanticChoiceRequest(
            prompt=(
                f"{REDCAP_MELEE_NAME}: Choose target creature or planeswalker "
                "to deal 4 damage to."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                zones=("battlefield",),
                legal_refs=targets,
                minimum=1,
                maximum=min(1, len(targets)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": REDCAP_MELEE_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "stage": "target",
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
        stage = str(effect.get("_stage") or "target")

        if stage == "sacrifice_land":
            target_ref = str(effect.get("target_ref") or "")
            land_ref = _extract_single_value(response, "sacrifice_land_ref")
            if land_ref not in request.choice.legal_refs:
                raise SemanticChoiceError(
                    f"Illegal land sacrifice choice for {REDCAP_MELEE_NAME}: {land_ref!r}"
                )
            return SemanticChoiceCompletion(
                intents=(
                    RedcapMeleeIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        sacrifice_land_ref=land_ref,
                        damage=REDCAP_MELEE_DAMAGE,
                    ),
                ),
            )

        target_ref = _extract_single_value(response, "target_ref")
        if target_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal target choice for {REDCAP_MELEE_NAME}: {target_ref!r}"
            )
        _, target_card = _card_by_ref(host_or_query, target_ref)
        nonred = target_card is not None and is_nonred_permanent(host_or_query, target_card)
        lands = legal_controlled_lands(host_or_query, controller) if nonred else ()
        if nonred and lands:
            follow_up: dict[str, Any] = {
                "op": REDCAP_MELEE_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_ref": target_ref,
                "p2_b7_21_version": 1,
            }
            return SemanticChoiceCompletion(
                intents=(),
                prepend_effects=(FrozenMap(follow_up),),
            )
        return SemanticChoiceCompletion(
            intents=(
                RedcapMeleeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    damage=REDCAP_MELEE_DAMAGE,
                ),
            ),
        )


P2_B7_21_CHOICE_HANDLERS = (
    PestilentHazeChoiceHandler(),
    RedcapMeleeChoiceHandler(),
)
