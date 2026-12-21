"""Consolidated P2 Stage B choices module: combat_triggers_08_choices.

Bundles: p2_b2_31_choices, p2_b3_46_choices, p2_b6_01_choices, p2_b7_22_choices, p2_b7_28_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..creature_subtypes import canonical_creature_subtype
from ..replacement.immutable import FrozenMap
from ..semantic_runtime.combat_triggers_04_runtime import (
    ETCHINGS_CHOICE_HANDLER_ID,
    ETCHINGS_NAME,
    ETCHINGS_OP,
    ETCHINGS_RUNTIME_DEPS,
    EtchingsSacrificeAndGrantIntent,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from ..semantic_runtime.combat_triggers_01_runtime import (
    FAMILYS_FAVOR_ATTACK_HANDLER_ID,
    FAMILYS_FAVOR_ATTACK_OP,
    FAMILYS_FAVOR_CAPABILITY,
    FAMILYS_FAVOR_NAME,
    IDENTITY_THIEF_ATTACK_HANDLER_ID,
    IDENTITY_THIEF_ATTACK_OP,
    IDENTITY_THIEF_CAPABILITY,
    IDENTITY_THIEF_NAME,
    FamilysFavorAttackIntent,
    IdentityThiefAttackIntent,
    legal_familys_favor_targets,
    legal_identity_thief_targets,
)
from ..semantic_runtime.combat_triggers_slimy_battlefield_runtime import (
    BATTLEFIELD_SCAVENGER_EXERT_CAPABILITY,
    BATTLEFIELD_SCAVENGER_EXERT_HANDLER_ID,
    BATTLEFIELD_SCAVENGER_EXERT_OP,
    BATTLEFIELD_SCAVENGER_LOOT_CAPABILITY,
    BATTLEFIELD_SCAVENGER_LOOT_HANDLER_ID,
    BATTLEFIELD_SCAVENGER_LOOT_OP,
    BATTLEFIELD_SCAVENGER_NAME,
    BATTLEFIELD_SCAVENGER_OPTION_DECLINE,
    SLIMY_PIPER_CAPABILITY,
    SLIMY_PIPER_HANDLER_ID,
    SLIMY_PIPER_NAME,
    SLIMY_PIPER_OP,
    BattlefieldScavengerExertIntent,
    BattlefieldScavengerLootIntent,
    SlimyPiperAttackIntent,
    _current_turn_sequence,
    legal_discard_refs_in_hand,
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
from .semantic_choice_helpers_01 import shared_extract_str_01e289f5 as _extract_str
from .semantic_choice_helpers_01 import shared_extract_str_tuple_3b3656ea as _extract_str_tuple
from ..semantic_runtime.combat_triggers_19_runtime import (
    EXHUME_CAPABILITY,
    EXHUME_HANDLER_ID,
    EXHUME_NAME,
    EXHUME_OP,
    WILDWOOD_TRACKER_CAPABILITY,
    WILDWOOD_TRACKER_HANDLER_ID,
    WILDWOOD_TRACKER_NAME,
    WILDWOOD_TRACKER_OP,
    ExhumeIntent,
    WildwoodTrackerPumpIntent,
    exhume_graveyard_creature_refs,
    exhume_seat_order,
    wildwood_tracker_should_trigger,
)
from ..semantic_runtime.combat_triggers_mass_cavalcade_runtime import (
    CAVALCADE_OF_CALAMITY_CAPABILITY,
    CAVALCADE_OF_CALAMITY_DAMAGE,
    CAVALCADE_OF_CALAMITY_HANDLER_ID,
    CAVALCADE_OF_CALAMITY_NAME,
    CAVALCADE_OF_CALAMITY_OP,
    MASS_MANIPULATION_CAPABILITY,
    MASS_MANIPULATION_HANDLER_ID,
    MASS_MANIPULATION_NAME,
    MASS_MANIPULATION_OP,
    CavalcadeOfCalamityDamageIntent,
    MassManipulationResolveIntent,
    _card_power,
    _legal_mass_manipulation_refs,
    _resolve_attacked_defender,
    _resolve_attacker_card,
    _resolve_x_value,
)


# === p2_b2_31_choices ===
def _eligible_chosen_type_creatures(
    query: Any,
    actor: str,
    chosen_subtype: str,
) -> FrozenMap:
    target_subtype = chosen_subtype.casefold()
    rows: dict[str, str] = {}
    for row in query.objects(zones=("battlefield",)):
        if row.phased_out or row.controller != actor:
            continue
        types = {str(t).casefold() for t in row.types}
        subtypes = {str(s).casefold() for s in row.subtypes}
        if "creature" in types and target_subtype in subtypes:
            rows[row.ref] = row.logical_object_id
    return FrozenMap(rows)


@dataclass(frozen=True, slots=True)
class EtchingsSacrificeChoiceHandler:
    operation: str = ETCHINGS_OP
    handler_id: str = ETCHINGS_CHOICE_HANDLER_ID
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("602.2", "608.2b", "611.2", "613.1f", "701.17a", "702.12a")
    capability_dependencies: tuple[str, ...] = ETCHINGS_RUNTIME_DEPS
    continuation_fields: tuple[str, ...] = (
        "p2_b2_31_version",
        "actor",
        "target",
        "keyword",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_chosen_creature_type",
        "_target_ref",
        "_target_logical_object_id",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "prompt",
        "legal_actions.choice_schema.legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "ZoneTransitionOwner.move_card(SACRIFICE)",
        "target.temporary_keywords.append(Indestructible)",
    )
    replay_fixture: str = "etchings-of-the-chosen"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_46",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        actor = effect.get("actor") or context.actor
        if type(actor) is not str or actor != context.actor or actor not in context.query.active_seats:
            raise SemanticChoiceError("Etchings of the Chosen effect actor is malformed")

        raw_chosen = effect.get("_chosen_creature_type")
        chosen_subtype = canonical_creature_subtype(raw_chosen) if isinstance(raw_chosen, str) else None
        if chosen_subtype is None:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({**dict(effect), "_candidates": FrozenMap({})}),
                auto_continue=AutoContinue(
                    reason="No creature type was chosen for Etchings of the Chosen.",
                ),
            )

        candidates = _eligible_chosen_type_creatures(context.query, actor, chosen_subtype)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        **dict(effect),
                        "_chosen_creature_type": chosen_subtype,
                        "_candidates": candidates,
                    }
                ),
                auto_continue=AutoContinue(
                    reason=f"No {chosen_subtype} creature you control to sacrifice.",
                ),
            )

        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"Sacrifice a {chosen_subtype} creature you control.",
                choice=ObjectChoice(
                    "cards",
                    tuple(sorted(candidates)),
                    ("battlefield",),
                    minimum=1,
                    maximum=1,
                    optional=False,
                ),
                public_context=FrozenMap({"chosen_creature_type": chosen_subtype}),
            ),
            continuation_effect=FrozenMap(
                {
                    **dict(effect),
                    "_chosen_creature_type": chosen_subtype,
                    "_candidates": candidates,
                }
            ),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        effect = continuation.effect
        actor = effect.get("actor")
        if type(actor) is not str or actor not in query.active_seats:
            raise SemanticChoiceError("Etchings of the Chosen continuation actor is invalid")

        raw_chosen = effect.get("_chosen_creature_type")
        chosen_subtype = canonical_creature_subtype(raw_chosen) if isinstance(raw_chosen, str) else None
        candidates = effect.get("_candidates")
        if chosen_subtype is None or not isinstance(candidates, Mapping) or not candidates:
            intent = EtchingsSacrificeAndGrantIntent(
                actor=actor,
                stack_ref=continuation.stack_ref,
                source_ref=str(effect.get("_source_ref") or ETCHINGS_NAME),
                source_object_id=str(effect.get("_source_object_id") or ""),
                source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
                chosen_creature_type=chosen_subtype or "",
                sacrifice_ref="",
                sacrifice_logical_object_id="",
                target_ref=str(effect.get("_target_ref") or ""),
                target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
                keyword=str(effect.get("keyword") or "Indestructible"),
                reason=ETCHINGS_NAME,
            )
            return SemanticChoiceCompletion(intents=(intent,))

        selected = response.get("cards", ())
        if not isinstance(selected, (list, tuple)) or len(selected) != 1:
            raise SemanticChoiceError(f"Choose exactly one {chosen_subtype} creature to sacrifice")
        ref = selected[0]
        if type(ref) is not str or ref not in candidates:
            raise SemanticChoiceError(
                f"Card {ref!r} is not a legal {chosen_subtype} creature sacrifice choice"
            )
        expected_logical = candidates[ref]
        row = query.object(ref, zones=("battlefield",))
        if (
            row is None
            or row.phased_out
            or row.controller != actor
            or row.logical_object_id != expected_logical
            or "creature" not in {str(t).casefold() for t in row.types}
            or chosen_subtype.casefold() not in {str(s).casefold() for s in row.subtypes}
        ):
            return SemanticChoiceCompletion()

        intent = EtchingsSacrificeAndGrantIntent(
            actor=actor,
            stack_ref=continuation.stack_ref,
            source_ref=str(effect.get("_source_ref") or ETCHINGS_NAME),
            source_object_id=str(effect.get("_source_object_id") or ""),
            source_logical_object_id=str(effect.get("_source_logical_object_id") or ""),
            chosen_creature_type=chosen_subtype,
            sacrifice_ref=ref,
            sacrifice_logical_object_id=expected_logical,
            target_ref=str(effect.get("_target_ref") or ""),
            target_logical_object_id=str(effect.get("_target_logical_object_id") or ""),
            keyword=str(effect.get("keyword") or "Indestructible"),
            reason=ETCHINGS_NAME,
        )
        return SemanticChoiceCompletion(intents=(intent,))


P2_B2_31_CHOICE_HANDLERS = (EtchingsSacrificeChoiceHandler(),)


# === p2_b3_46_choices ===
def _extract_selected_refs(response: Mapping[str, Any], field_name: str) -> tuple[str, ...]:
    raw = response.get(field_name)
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        return tuple(str(v) for v in raw if v)
    raise SemanticChoiceError(f"Choice field {field_name!r} must be a ref string or sequence")


# ---------------------------------------------------------------------------
# 1. Family's Favor — attack trigger target choice
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class FamilysFavorAttackChoiceHandler:
    operation: str = FAMILYS_FAVOR_ATTACK_OP
    handler_id: str = FAMILYS_FAVOR_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.shield_and_draw_grant"
    rule_references: tuple[str, ...] = ("118.12", "122.1c", "508.3c", "603.2")
    capability_dependencies: tuple[str, ...] = (FAMILYS_FAVOR_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_46_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("counters", "annotations")
    replay_fixture: str = "familys-favor-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_106",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_46_version") != 1:
            raise SemanticChoiceError("Family's Favor effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Family's Favor requires a valid actor")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")

        if "_announced_target" in effect or "_damaged_player" in effect:
            if context.actor != actor or context.stack_controller != actor:
                raise SemanticChoiceError("Only the trigger controller can resolve the shield instruction")
            if "_announced_target" in effect:
                grant = FamilysFavorAttackIntent(actor, effect["_announced_target"], source_ref, source_oid)
                return SemanticChoicePreparation(
                    request=None, continuation_effect=FrozenMap(effect), preparation_intents=(grant,),
                    auto_continue=AutoContinue(reason="Place the shield and grant the combat damage ability."),
                )
            row = context.query.object(source_ref, zones=("battlefield",))
            children = ()
            if (row is not None and row.logical_object_id == effect["_source_logical_object_id"]
                    and row.counters.get("shield", 0) > 0):
                children = (
                    FrozenMap({"op": "remove_counters", "card": source_ref, "counter": "shield",
                               "amount": 1, "source": source_ref}),
                    FrozenMap({"op": "draw", "player": actor, "count": 1, "private": True}),
                )
            return SemanticChoicePreparation(
                request=None, continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="Remove one available shield to draw.", prepend_effects=children),
            )

        preset = effect.get("_legal_refs")
        if isinstance(preset, (list, tuple)):
            legal_refs = tuple(str(r) for r in preset if r)
        elif hasattr(context, "state") and hasattr(context.state, "cards"):
            legal_refs = legal_familys_favor_targets(context, actor)
        else:
            legal_refs = ()

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_attacking_creatures"),
                continuation_effect=FrozenMap(dict(effect)),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_source_object_id": source_oid,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{FAMILYS_FAVOR_NAME}: Choose a target attacking creature "
                    "to put a shield counter on."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": FAMILYS_FAVOR_NAME,
                        "source_ref": source_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        source_oid = str(continuation.get("_source_object_id") or "")
        legal_refs = tuple(str(r) for r in (continuation.get("_legal_refs") or ()))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Family's Favor target_ref must be one of {legal_refs!r}"
            )
        intent = FamilysFavorAttackIntent(
            actor=actor,
            target_ref=selected[0],
            source_ref=source_ref,
            source_object_id=source_oid,
        )
        return SemanticChoiceCompletion(intents=(intent,))


# ---------------------------------------------------------------------------
# 2. Identity Thief — attack trigger optional exile + copy + delayed return
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class IdentityThiefAttackChoiceHandler:
    operation: str = IDENTITY_THIEF_ATTACK_OP
    handler_id: str = IDENTITY_THIEF_ATTACK_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.exile_copy_delayed_return"
    rule_references: tuple[str, ...] = ("508.3a", "603.7", "610.3", "707.2")
    capability_dependencies: tuple[str, ...] = (IDENTITY_THIEF_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_46_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_legal_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_refs")
    mutation_path: tuple[str, ...] = ("zones", "annotations")
    replay_fixture: str = "identity-thief-attack"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_106",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_46_version") != 1:
            raise SemanticChoiceError("Identity Thief effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Identity Thief requires a valid actor")
        source_ref = str(effect.get("_source_ref") or "")
        source_oid = str(effect.get("_source_object_id") or "")
        source_lid = str(effect.get("_source_logical_object_id") or "")

        preset = effect.get("_legal_refs")
        if isinstance(preset, (list, tuple)):
            legal_refs = tuple(str(r) for r in preset if r)
        elif hasattr(context, "state") and hasattr(context.state, "cards"):
            legal_refs = legal_identity_thief_targets(context, actor, source_oid)
        else:
            legal_refs = ()

        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_nontoken_creatures"),
                continuation_effect=FrozenMap(dict(effect)),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_source_object_id": source_oid,
                "_source_logical_object_id": source_lid,
                "_legal_refs": legal_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{IDENTITY_THIEF_NAME}: You may exile another target nontoken "
                    "creature to become a copy of it until end of turn."
                ),
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_refs,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=0,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": IDENTITY_THIEF_NAME,
                        "source_ref": source_ref,
                        "legal_refs": legal_refs,
                    }
                ),
            ),
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        query: Any,
    ) -> SemanticChoiceCompletion:
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        source_oid = str(continuation.get("_source_object_id") or "")
        source_lid = str(continuation.get("_source_logical_object_id") or "")
        legal_refs = tuple(str(r) for r in (continuation.get("_legal_refs") or ()))

        selected = _extract_selected_refs(response, "target_ref")
        if not selected:
            return SemanticChoiceCompletion(
                intents=(
                    IdentityThiefAttackIntent(
                        actor=actor,
                        source_object_id=source_oid,
                        source_logical_object_id=source_lid,
                        source_ref=source_ref,
                        target_ref="",
                        may_exile=False,
                    ),
                )
            )
        if len(selected) != 1 or selected[0] not in legal_refs:
            raise SemanticChoiceError(
                f"Identity Thief target_ref must be empty or one of {legal_refs!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                IdentityThiefAttackIntent(
                    actor=actor,
                    source_object_id=source_oid,
                    source_logical_object_id=source_lid,
                    source_ref=source_ref,
                    target_ref=selected[0],
                    may_exile=True,
                ),
            )
        )


P2_B3_46_CHOICE_HANDLERS = (
    FamilysFavorAttackChoiceHandler(),
    IdentityThiefAttackChoiceHandler(),
)


# === p2_b6_01_choices ===
# ---------------------------------------------------------------------------
# 1. Slimy Piper
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class SlimyPiperChoiceHandler:
    operation: str = SLIMY_PIPER_OP
    handler_id: str = SLIMY_PIPER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.attack.self_pump_or_bigger_indestructible"
    rule_references: tuple[str, ...] = ("508.3a", "603.2", "613.1f", "613.4c", "702.12")
    capability_dependencies: tuple[str, ...] = (SLIMY_PIPER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_01_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "creature_count",
        "power_delta",
        "toughness_delta",
        "gains_indestructible",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations.power_mod",
        "cards.annotations.toughness_mod",
        "cards.annotations.temporary_modifiers",
        "cards.annotations.temporary_keywords",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {SLIMY_PIPER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        intent = SlimyPiperAttackIntent(
            actor=actor,
            source_ref=source_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": SLIMY_PIPER_OP,
                    "p2_b6_01_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="slimy_piper_attack_resolved",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {SLIMY_PIPER_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                SlimyPiperAttackIntent(
                    actor=actor,
                    source_ref=source_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Battlefield Scavenger — Optional attack exert
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BattlefieldScavengerExertChoiceHandler:
    operation: str = BATTLEFIELD_SCAVENGER_EXERT_OP
    handler_id: str = BATTLEFIELD_SCAVENGER_EXERT_HANDLER_ID
    schema_version: int = 1
    family: str = "static.combat.attack_exert"
    rule_references: tuple[str, ...] = ("508.1g", "701.43a", "701.43b")
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_SCAVENGER_EXERT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_01_version",
        "_actor",
        "_source_ref",
        "exert_decision",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations.exerted_by",
        "cards.annotations.skip_next_untap_of",
        "players.stats",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (exert)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)

        if "exert_decision" in effect:
            raw_decision = _extract_str(effect, "exert_decision").strip().lower()
            if raw_decision not in ("exert", BATTLEFIELD_SCAVENGER_OPTION_DECLINE):
                raise SemanticChoiceError(
                    f"Illegal exert_decision for {BATTLEFIELD_SCAVENGER_NAME}: {raw_decision!r}"
                )
            intent = BattlefieldScavengerExertIntent(
                actor=actor,
                source_ref=source_ref,
                exert=(raw_decision == "exert"),
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BATTLEFIELD_SCAVENGER_EXERT_OP,
                        "p2_b6_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "exert_decision": raw_decision,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_exert_decision",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=f"{BATTLEFIELD_SCAVENGER_NAME}: exert this creature as it attacks?",
            choice=ScalarChoice(
                field_name="exert_decision",
                legal_values=("exert", BATTLEFIELD_SCAVENGER_OPTION_DECLINE),
            ),
            public_context=FrozenMap(
                {
                    "card_name": BATTLEFIELD_SCAVENGER_NAME,
                    "source_ref": source_ref,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BATTLEFIELD_SCAVENGER_EXERT_OP,
                    "p2_b6_01_version": 1,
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
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (exert)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        decision = _extract_str(response, "exert_decision", "choice", "value").strip().lower()
        if decision not in ("exert", BATTLEFIELD_SCAVENGER_OPTION_DECLINE):
            raise SemanticChoiceError(
                f"Illegal exert_decision for {BATTLEFIELD_SCAVENGER_NAME}: {decision!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BattlefieldScavengerExertIntent(
                    actor=actor,
                    source_ref=source_ref,
                    exert=(decision == "exert"),
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Battlefield Scavenger — Exert trigger (may discard; if you do, draw)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BattlefieldScavengerLootChoiceHandler:
    operation: str = BATTLEFIELD_SCAVENGER_LOOT_OP
    handler_id: str = BATTLEFIELD_SCAVENGER_LOOT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.exert.may_discard_draw"
    rule_references: tuple[str, ...] = ("603.2", "701.8", "701.43a", "121.1")
    capability_dependencies: tuple[str, ...] = (BATTLEFIELD_SCAVENGER_LOOT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b6_01_version",
        "_actor",
        "_source_ref",
        "discard_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "hand_count",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.hand",
        "players.zones.graveyard",
        "players.zones.library",
    )

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (loot)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_discard_refs_in_hand(context, actor)

        if "discard_ref" in effect:
            raw_ref = _extract_str(effect, "discard_ref").strip()
            if not raw_ref or raw_ref.lower() == BATTLEFIELD_SCAVENGER_OPTION_DECLINE:
                chosen_ref: str | None = None
            elif raw_ref in legal_refs:
                chosen_ref = raw_ref
            else:
                raise SemanticChoiceError(
                    f"Illegal discard target for {BATTLEFIELD_SCAVENGER_NAME}: {raw_ref!r}"
                )
            intent = BattlefieldScavengerLootIntent(
                actor=actor,
                source_ref=source_ref,
                discard_ref=chosen_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                        "p2_b6_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "discard_ref": chosen_ref or BATTLEFIELD_SCAVENGER_OPTION_DECLINE,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_discard_ref",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = BattlefieldScavengerLootIntent(
                actor=actor,
                source_ref=source_ref,
                discard_ref=None,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                        "p2_b6_01_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "discard_ref": BATTLEFIELD_SCAVENGER_OPTION_DECLINE,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="empty_hand",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{BATTLEFIELD_SCAVENGER_NAME}: you may discard a card. "
                "If you do, draw a card."
            ),
            choice=ObjectChoice(
                field_name="discard_ref",
                zones=("hand",),
                legal_refs=legal_refs,
                minimum=0,
                maximum=min(1, len(legal_refs)),
                optional=True,
                visibility="actor_private",
                owner_relation="controller",
            ),
            public_context=FrozenMap(
                {
                    "card_name": BATTLEFIELD_SCAVENGER_NAME,
                    "source_ref": source_ref,
                    "hand_count": len(legal_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": BATTLEFIELD_SCAVENGER_LOOT_OP,
                    "p2_b6_01_version": 1,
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
        if effect.get("p2_b6_01_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b6_01_version for {BATTLEFIELD_SCAVENGER_NAME} (loot)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_discard_refs_in_hand(context, actor)

        selected = _extract_str_tuple(
            response, "discard_ref", "selected_refs", "refs", "target_refs"
        )
        if not selected or (
            len(selected) == 1
            and selected[0].strip().lower() == BATTLEFIELD_SCAVENGER_OPTION_DECLINE
        ):
            chosen_ref: str | None = None
        elif len(selected) == 1 and selected[0] in legal_refs:
            chosen_ref = selected[0]
        else:
            raise SemanticChoiceError(
                f"Illegal discard selection for {BATTLEFIELD_SCAVENGER_NAME}: {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                BattlefieldScavengerLootIntent(
                    actor=actor,
                    source_ref=source_ref,
                    discard_ref=chosen_ref,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B6_01_CHOICE_HANDLERS = (
    SlimyPiperChoiceHandler(),
    BattlefieldScavengerExertChoiceHandler(),
    BattlefieldScavengerLootChoiceHandler(),
)


# === p2_b7_22_choices ===
def _extract_single_ref(response: Any, field_name: str) -> str:
    if isinstance(response, str):
        return response
    if (
        isinstance(response, (list, tuple))
        and len(response) == 1
        and isinstance(response[0], str)
    ):
        return response[0]
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "values", "value", "choice"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
    raise SemanticChoiceError(
        f"Expected single object ref for '{field_name}', got {response!r}"
    )


def _normalize_selections(raw: Any) -> tuple[tuple[str, str], ...]:
    if not raw:
        return ()
    out: list[tuple[str, str]] = []
    for entry in raw:
        if isinstance(entry, (list, tuple)) and len(entry) == 2:
            out.append((str(entry[0]), str(entry[1])))
    return tuple(out)


def _next_seat_with_creatures(
    host_or_query: Any,
    remaining_seats: tuple[str, ...],
) -> tuple[str | None, tuple[str, ...], tuple[str, ...]]:
    for idx, seat in enumerate(remaining_seats):
        legal_refs = exhume_graveyard_creature_refs(host_or_query, seat)
        if legal_refs:
            return seat, legal_refs, remaining_seats[idx + 1 :]
    return None, (), ()


@dataclass(frozen=True)
class WildwoodTrackerChoiceHandler:
    handler_id: str = WILDWOOD_TRACKER_HANDLER_ID
    operation: str = WILDWOOD_TRACKER_OP
    capability: str = WILDWOOD_TRACKER_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 508.1",
        "CR 509.1",
        "CR 603.2",
        "CR 603.4",
        "CR 613.4c",
    )
    capability_dependencies: tuple[str, ...] = (WILDWOOD_TRACKER_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        if "condition_met" in effect:
            condition_met = bool(effect["condition_met"])
        else:
            condition_met = wildwood_tracker_should_trigger(
                host_or_query, controller, source_ref
            )
        intent = WildwoodTrackerPumpIntent(
            controller=controller,
            source_ref=source_ref,
            condition_met=condition_met,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(
                reason=(
                    "wildwood_tracker_pump_plus_1_plus_1"
                    if condition_met
                    else "wildwood_tracker_intervening_if_not_met"
                )
            ),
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
            f"{WILDWOOD_TRACKER_NAME} has no interactive choice to complete"
        )


@dataclass(frozen=True)
class ExhumeChoiceHandler:
    handler_id: str = EXHUME_HANDLER_ID
    operation: str = EXHUME_OP
    capability: str = EXHUME_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 101.4",
        "CR 404.1",
        "CR 608.2",
        "CR 701.14",
    )
    capability_dependencies: tuple[str, ...] = (EXHUME_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        raw_seats = effect.get("_remaining_seats")
        if raw_seats is None:
            seat_order = exhume_seat_order(host_or_query, controller)
            remaining_seats = seat_order
        else:
            seat_order = tuple(str(s) for s in (effect.get("_seat_order") or raw_seats))
            remaining_seats = tuple(str(s) for s in raw_seats)
        selections = _normalize_selections(effect.get("_selections"))

        chooser, legal_refs, after_chooser = _next_seat_with_creatures(
            host_or_query, remaining_seats
        )
        if chooser is None:
            intent = ExhumeIntent(
                controller=controller,
                source_ref=source_ref,
                selections=selections,
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason=(
                        "exhume_no_more_choices"
                        if selections
                        else "exhume_no_creature_cards_in_graveyards"
                    )
                ),
                continuation_effect=FrozenMap({}),
                preparation_intents=(intent,),
            )

        continuation = dict(effect)
        continuation["controller"] = controller
        continuation["source_ref"] = source_ref
        continuation["_chooser"] = chooser
        continuation["_seat_order"] = seat_order
        continuation["_remaining_seats"] = after_chooser
        continuation["_selections"] = selections

        # Graveyards are public zones (CR 404.1).
        request = SemanticChoiceRequest(
            prompt=(
                f"{EXHUME_NAME}: {chooser}, choose a creature card from your "
                "graveyard to put onto the battlefield."
            ),
            choice=ObjectChoice(
                field_name="creature_card_ref",
                zones=("graveyard",),
                legal_refs=legal_refs,
                minimum=1,
                maximum=min(1, len(legal_refs)),
            ),
            public_context=FrozenMap(
                {
                    "card_name": EXHUME_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "chooser": chooser,
                    "source_ref": source_ref,
                    "remaining_seats": after_chooser,
                    "selections": selections,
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
        controller = str(
            effect.get("controller") or getattr(item, "controller", "") or ""
        )
        source_ref = str(
            effect.get("source_ref")
            or getattr(item, "source_object_id", "")
            or getattr(item, "ref", "")
            or ""
        )
        chooser = str(
            effect.get("_chooser")
            or request.public_context.get("chooser")
            or controller
        )
        chosen_ref = _extract_single_ref(response, "creature_card_ref")
        if chosen_ref not in request.choice.legal_refs:
            raise SemanticChoiceError(
                f"Illegal creature card choice for {EXHUME_NAME}: {chosen_ref!r}"
            )
        selections = _normalize_selections(effect.get("_selections")) + (
            (chooser, chosen_ref),
        )
        seat_order = tuple(str(s) for s in (effect.get("_seat_order") or ()))
        remaining_seats = tuple(str(s) for s in (effect.get("_remaining_seats") or ()))

        next_chooser, _, _ = _next_seat_with_creatures(host_or_query, remaining_seats)
        if next_chooser is not None:
            next_effect = {
                "op": EXHUME_OP,
                "p2_b7_22_version": 1,
                "controller": controller,
                "source_ref": source_ref,
                "_seat_order": seat_order,
                "_remaining_seats": remaining_seats,
                "_selections": selections,
            }
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        return SemanticChoiceCompletion(
            intents=(
                ExhumeIntent(
                    controller=controller,
                    source_ref=source_ref,
                    selections=selections,
                ),
            ),
        )


P2_B7_22_CHOICE_HANDLERS = (
    WildwoodTrackerChoiceHandler(),
    ExhumeChoiceHandler(),
)


# === p2_b7_28_choices ===
def _extract_ref_tuple(response: Any, field_name: str) -> tuple[str, ...]:
    if response is None:
        return ()
    if isinstance(response, str):
        return (response,) if response else ()
    if isinstance(response, (list, tuple)):
        if not all(isinstance(r, str) for r in response):
            raise SemanticChoiceError(
                f"Expected string refs for '{field_name}', got {response!r}"
            )
        return tuple(response)
    if isinstance(response, Mapping):
        for key in (field_name, "selected_refs", "refs", "value", "choice"):
            if key in response:
                return _extract_ref_tuple(response.get(key), field_name)
    raise SemanticChoiceError(
        f"Expected ref list response for '{field_name}', got {type(response).__name__}"
    )


class MassManipulationChoiceHandler:
    handler_id: str = MASS_MANIPULATION_HANDLER_ID
    operation: str = MASS_MANIPULATION_OP
    capability: str = MASS_MANIPULATION_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 107.3a", "CR 608.2", "CR 613.1b", "CR 701.10")
    capability_dependencies: tuple[str, ...] = (MASS_MANIPULATION_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _resolve_x_value(effect, item)
        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["x_value"] = x_value

        if x_value <= 0:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="x_is_zero"),
                continuation_effect=FrozenMap(cont),
            )

        legal_refs = _legal_mass_manipulation_refs(host_or_query, controller)
        if not legal_refs:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_legal_targets"),
                continuation_effect=FrozenMap(cont),
            )

        target_count = min(x_value, len(legal_refs))
        request = SemanticChoiceRequest(
            prompt=(
                f"{MASS_MANIPULATION_NAME}: choose {target_count} target "
                "creature(s) and/or planeswalker(s) to gain control of."
            ),
            choice=ObjectChoice(
                field_name="target_refs",
                zones=("battlefield",),
                legal_refs=legal_refs,
                minimum=target_count,
                maximum=target_count,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MASS_MANIPULATION_NAME,
                    "capability": self.capability,
                    "controller": controller,
                    "source_ref": source_ref,
                    "x_value": x_value,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        x_value = _resolve_x_value(effect, item)
        if request is None:
            return SemanticChoiceCompletion(
                intents=(
                    MassManipulationResolveIntent(
                        controller=controller,
                        source_ref=source_ref,
                        x_value=x_value,
                        target_refs=(),
                    ),
                ),
                prepend_effects=(),
            )
        legal_refs = tuple(request.choice.legal_refs)
        selected = _extract_ref_tuple(response, "target_refs")
        if len(set(selected)) != len(selected):
            raise SemanticChoiceError(
                f"Duplicate target refs for {MASS_MANIPULATION_NAME}: {selected!r}"
            )
        for ref in selected:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal target ref for {MASS_MANIPULATION_NAME}: {ref!r}"
                )
        expected = int(request.choice.minimum)
        if len(selected) != expected:
            raise SemanticChoiceError(
                f"{MASS_MANIPULATION_NAME} requires {expected} target(s), got {len(selected)}"
            )
        return SemanticChoiceCompletion(
            intents=(
                MassManipulationResolveIntent(
                    controller=controller,
                    source_ref=source_ref,
                    x_value=x_value,
                    target_refs=selected,
                ),
            ),
            prepend_effects=(),
        )


class CavalcadeOfCalamityChoiceHandler:
    handler_id: str = CAVALCADE_OF_CALAMITY_HANDLER_ID
    operation: str = CAVALCADE_OF_CALAMITY_OP
    capability: str = CAVALCADE_OF_CALAMITY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = ("CR 120.3a", "CR 120.3c", "CR 508.1", "CR 603.2")
    capability_dependencies: tuple[str, ...] = (CAVALCADE_OF_CALAMITY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        attacker = _resolve_attacker_card(host_or_query, effect, item)
        attacker_ref = str(
            effect.get("attacker_ref")
            or (getattr(attacker, "ref", "") if attacker is not None else "")
            or ""
        )
        defender_kind = str(effect.get("defender_kind") or "")
        defender_id = str(effect.get("defender_id") or "")
        if not (defender_kind and defender_id):
            defender_kind, defender_id = _resolve_attacked_defender(host_or_query, effect, item)

        cont = dict(effect)
        cont["controller"] = controller
        cont["source_ref"] = source_ref
        cont["attacker_ref"] = attacker_ref
        cont["defender_kind"] = defender_kind
        cont["defender_id"] = defender_id

        if attacker is not None and getattr(attacker, "controller", None) != controller:
            cont["trigger_valid"] = False
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="attacker_not_controlled"),
                continuation_effect=FrozenMap(cont),
            )

        power = _card_power(host_or_query, attacker, effect, item)
        if power is None or power > 1:
            cont["trigger_valid"] = False
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="attacker_power_above_one"),
                continuation_effect=FrozenMap(cont),
            )

        if not (defender_kind and defender_id):
            cont["trigger_valid"] = False
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="no_attacked_defender"),
                continuation_effect=FrozenMap(cont),
            )

        cont["trigger_valid"] = True
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="cavalcade_damage_auto_resolve"),
            continuation_effect=FrozenMap(cont),
        )

    def complete(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
        request: SemanticChoiceRequest | None,
        response: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("trigger_valid") is False:
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        attacker_ref = str(effect.get("attacker_ref") or "")
        defender_kind = str(effect.get("defender_kind") or "")
        defender_id = str(effect.get("defender_id") or "")
        if not (defender_kind and defender_id):
            defender_kind, defender_id = _resolve_attacked_defender(host_or_query, effect, item)
        if not (defender_kind and defender_id):
            return SemanticChoiceCompletion(intents=(), prepend_effects=())
        return SemanticChoiceCompletion(
            intents=(
                CavalcadeOfCalamityDamageIntent(
                    controller=controller,
                    source_ref=source_ref,
                    attacker_ref=attacker_ref,
                    defender_kind=defender_kind,
                    defender_id=defender_id,
                    amount=CAVALCADE_OF_CALAMITY_DAMAGE,
                ),
            ),
            prepend_effects=(),
        )


P2_B7_28_CHOICE_HANDLERS: tuple[Any, ...] = (
    MassManipulationChoiceHandler(),
    CavalcadeOfCalamityChoiceHandler(),
)


__all__ = [
    "EtchingsSacrificeChoiceHandler",
    "P2_B2_31_CHOICE_HANDLERS",
    "FamilysFavorAttackChoiceHandler",
    "IdentityThiefAttackChoiceHandler",
    "P2_B3_46_CHOICE_HANDLERS",
]
