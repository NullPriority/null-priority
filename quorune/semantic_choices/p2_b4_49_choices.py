"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-169``
(``p2-b4-49``).

1. ``CapriciousEfreetUpkeepChoiceHandler`` — Prompts controller via
   ``ObjectChoice`` to choose target nonland permanent they control (and
   accepts up to two distinct nonland permanent refs they don't control),
   or auto-continues if pre-supplied / no legal own permanent exists.
2. ``CruelUltimatumChoiceHandler`` — Prompts controller via ``ScalarChoice``
   to pick a target opponent, or auto-continues if pre-supplied / no legal
   opponent exists.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_49_runtime import (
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
