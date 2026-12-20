"""Consolidated P2 Stage B choices module: combat_triggers_12_choices.

Bundles: p2_b4_28_choices, p2_b6_42_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_13_runtime import (
    EVER_AFTER_CAPABILITY,
    EVER_AFTER_HANDLER_ID,
    EVER_AFTER_NAME,
    EVER_AFTER_OP,
    NASCENT_METAMORPH_CAPABILITY,
    NASCENT_METAMORPH_HANDLER_ID,
    NASCENT_METAMORPH_NAME,
    NASCENT_METAMORPH_OP,
    EverAfterIntent,
    NascentMetamorphIntent,
    _current_turn_sequence,
    legal_ever_after_targets,
    legal_opponents,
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
from .semantic_choice_helpers_01 import shared_extract_selected_refs_0afef171 as _extract_selected_refs
from ..semantic_runtime.combat_triggers_hexgold_chandra_runtime import (
    CHANDRAS_PYRELING_CAPABILITY,
    CHANDRAS_PYRELING_HANDLER_ID,
    CHANDRAS_PYRELING_NAME,
    CHANDRAS_PYRELING_OP,
    ChandrasPyrelingIntent,
    HEXGOLD_SLASH_CAPABILITY,
    HEXGOLD_SLASH_HANDLER_ID,
    HEXGOLD_SLASH_NAME,
    HEXGOLD_SLASH_OP,
    HexgoldSlashIntent,
    legal_battlefield_creatures,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)


# === p2_b4_28_choices ===
def _extract_player(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        for key in (field_name, "target_opponent", "opponent", "player", "value"):
            val = response.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
        return ""
    if isinstance(response, str):
        return response.strip()
    if response is None:
        return ""
    raise SemanticChoiceError(f"Unsupported player choice response: {type(response).__name__}")


# ---------------------------------------------------------------------------
# 1. Ever After
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class EverAfterChoiceHandler:
    operation: str = EVER_AFTER_OP
    handler_id: str = EVER_AFTER_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.return_up_to_two_black_zombies_self_bottom"
    rule_references: tuple[str, ...] = (
        "105.1",
        "205.1b",
        "400.7",
        "608.2b",
        "608.2m",
        "613.1d",
        "613.1e",
    )
    capability_dependencies: tuple[str, ...] = (EVER_AFTER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_28_version",
        "_actor",
        "_source_ref",
        "target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "ever_after_return_black_zombies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_148",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Ever After"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        preset_targets = tuple(
            str(r) for r in (effect.get("target_refs") or ()) if r
        )
        if preset_targets:
            capped = preset_targets[:2]
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EVER_AFTER_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": capped,
                    }
                ),
                preparation_intents=(
                    EverAfterIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=capped,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{EVER_AFTER_NAME}: targets pre-selected on cast",
                    prepend_effects=(),
                ),
            )

        candidates = legal_ever_after_targets(context, actor)
        candidate_refs = tuple(str(c.ref) for c in candidates)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": EVER_AFTER_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_refs": (),
                    }
                ),
                preparation_intents=(
                    EverAfterIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_refs=(),
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{EVER_AFTER_NAME}: no creature cards in graveyard",
                    prepend_effects=(),
                ),
            )

        max_select = min(2, len(candidate_refs))
        choice = ObjectChoice(
            field_name="target_refs",
            legal_refs=candidate_refs,
            zones=("graveyard",),
            minimum=0,
            maximum=max_select,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose up to {max_select} target creature card(s) in your graveyard for {EVER_AFTER_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": EVER_AFTER_NAME,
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
                    "op": EVER_AFTER_OP,
                    "p2_b4_28_version": 1,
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
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Ever After"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        selected = _extract_selected_refs(response, "target_refs")
        legal_refs = {str(c.ref) for c in legal_ever_after_targets(context, actor)}
        valid_unique: list[str] = []
        seen: set[str] = set()
        for ref in selected:
            if ref in legal_refs and ref not in seen:
                seen.add(ref)
                valid_unique.append(ref)
        valid_unique = valid_unique[:2]

        return SemanticChoiceCompletion(
            intents=(
                EverAfterIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_refs=tuple(valid_unique),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Nascent Metamorph
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NascentMetamorphChoiceHandler:
    operation: str = NASCENT_METAMORPH_OP
    handler_id: str = NASCENT_METAMORPH_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack_or_block_reveal_copy_eot"
    rule_references: tuple[str, ...] = (
        "400.7",
        "508.1m",
        "509.1h",
        "603.2",
        "613.1a",
        "707.2",
    )
    capability_dependencies: tuple[str, ...] = (NASCENT_METAMORPH_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_28_version",
        "_actor",
        "_source_ref",
        "target_opponent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_opponents",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "nascent_metamorph_reveal_copy"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_148",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Nascent Metamorph"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        opponents = legal_opponents(context, actor)
        preset_opponent = str(effect.get("target_opponent") or "").strip()
        if preset_opponent:
            chosen = preset_opponent if preset_opponent in opponents else ""
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": NASCENT_METAMORPH_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": chosen,
                    }
                ),
                preparation_intents=(
                    NascentMetamorphIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent=chosen,
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{NASCENT_METAMORPH_NAME}: target opponent pre-selected",
                    prepend_effects=(),
                ),
            )

        if not opponents:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": NASCENT_METAMORPH_OP,
                        "p2_b4_28_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "target_opponent": "",
                    }
                ),
                preparation_intents=(
                    NascentMetamorphIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_opponent="",
                        turn_sequence=turn_seq,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason=f"{NASCENT_METAMORPH_NAME}: no legal opponents",
                    prepend_effects=(),
                ),
            )

        choice = ScalarChoice(
            field_name="target_opponent",
            legal_values=opponents,
            nonempty=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target opponent for {NASCENT_METAMORPH_NAME}",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": NASCENT_METAMORPH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_opponents": opponents,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": NASCENT_METAMORPH_OP,
                    "p2_b4_28_version": 1,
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
        if effect.get("p2_b4_28_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_28_version for Nascent Metamorph"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        opponents = set(legal_opponents(context, actor))
        selected = _extract_player(response, "target_opponent")
        if selected and selected not in opponents:
            raise SemanticChoiceError(
                f"Illegal target opponent {selected!r} for {NASCENT_METAMORPH_NAME}"
            )

        return SemanticChoiceCompletion(
            intents=(
                NascentMetamorphIntent(
                    actor=actor,
                    source_ref=source_ref,
                    target_opponent=selected,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_28_CHOICE_HANDLERS = (
    EverAfterChoiceHandler(),
    NascentMetamorphChoiceHandler(),
)


# === p2_b6_42_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return "" if response.lower() in ("", "decline", "none") else response
    if isinstance(response, (list, tuple)):
        if len(response) != 1 or not isinstance(response[0], str):
            raise SemanticChoiceError(
                f"Expected single string ref for '{field_name}', got {response!r}"
            )
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Unsupported object choice response for '{field_name}': {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# Hexgold Slash handler
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class HexgoldSlashChoiceHandler:
    handler_id: str = HEXGOLD_SLASH_HANDLER_ID
    operation: str = HEXGOLD_SLASH_OP
    capability: str = HEXGOLD_SLASH_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3", "CR 608.2", "CR 702.164")
    capability_dependencies: tuple[str, ...] = (HEXGOLD_SLASH_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("player") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or "")

        if target_ref:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="target_prebound"),
                continuation_effect=FrozenMap({}),
            )

        legal_refs = legal_battlefield_creatures(host_or_query)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_creatures"),
                continuation_effect=FrozenMap({}),
            )

        choice = ObjectChoice(
            field_name="target",
            zones=("battlefield",),
            legal_refs=legal_refs,
            minimum=1,
            maximum=min(1, len(legal_refs)),
        )
        request = SemanticChoiceRequest(
            prompt=f"{HEXGOLD_SLASH_NAME}: Choose target creature to deal 2 damage to (4 if it has toxic).",
            choice=choice,
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_object_id": source_object_id,
                    "source_ref": source_ref,
                    "stack_ref": stack_ref,
                    "legal_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("player") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")

        target_ref = _extract_single_ref(response, "target")
        if target_ref and not effect.get("target_ref"):
            legal_refs = legal_battlefield_creatures(host_or_query)
            if legal_refs and target_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{HEXGOLD_SLASH_NAME}: illegal creature target {target_ref!r}"
                )

        intent = HexgoldSlashIntent(
            controller=controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
            target_ref=target_ref,
            stack_ref=stack_ref,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# Chandra's Pyreling handler
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class ChandrasPyrelingChoiceHandler:
    handler_id: str = CHANDRAS_PYRELING_HANDLER_ID
    operation: str = CHANDRAS_PYRELING_OP
    capability: str = CHANDRAS_PYRELING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 603.2", "CR 613.4c", "CR 702.4")
    capability_dependencies: tuple[str, ...] = (CHANDRAS_PYRELING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="triggered_effect_no_choice"),
            continuation_effect=FrozenMap({}),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("player") or getattr(item, "controller", "") or "")
        source_object_id = str(
            effect.get("source_object_id") or getattr(item, "source_object_id", "") or ""
        )
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        stack_ref = str(effect.get("stack_ref") or getattr(item, "ref", "") or "")
        raw_amount = effect.get("damage_amount", 0)
        damage_amount = int(raw_amount) if isinstance(raw_amount, int) and not isinstance(raw_amount, bool) else 0
        intent = ChandrasPyrelingIntent(
            controller=controller,
            source_object_id=source_object_id,
            source_ref=source_ref,
            stack_ref=stack_ref,
            damage_source_ref=str(effect.get("damage_source_ref") or ""),
            damaged_player=str(effect.get("damaged_player") or ""),
            damage_amount=damage_amount,
            is_combat=bool(effect.get("is_combat", False)),
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
            prepend_effects=(),
        )


P2_B6_42_CHOICE_HANDLERS: tuple[Any, ...] = (
    HexgoldSlashChoiceHandler(),
    ChandrasPyrelingChoiceHandler(),
)


__all__ = [
    "ChandrasPyrelingChoiceHandler",
    "HexgoldSlashChoiceHandler",
    "P2_B6_42_CHOICE_HANDLERS",
]
