"""Consolidated P2 Stage B choices module: bounce_exile_04_choices.

Bundles: p2_b3_37_choices, p2_b4_20_choices, p2_b5_12_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.bounce_exile_ruinous_number_runtime import (
    THEIR_NUMBER_IS_LEGION_CAPABILITY,
    THEIR_NUMBER_IS_LEGION_HANDLER_ID,
    THEIR_NUMBER_IS_LEGION_NAME,
    THEIR_NUMBER_IS_LEGION_OP,
    THEIR_NUMBER_IS_LEGION_PERMISSION_HANDLER_ID,
    THEIR_NUMBER_IS_LEGION_PERMISSION_OP,
    THE_RUINOUS_POWERS_CAPABILITY,
    THE_RUINOUS_POWERS_CAST_TRIGGER_HANDLER_ID,
    THE_RUINOUS_POWERS_CAST_TRIGGER_OP,
    THE_RUINOUS_POWERS_HANDLER_ID,
    THE_RUINOUS_POWERS_NAME,
    THE_RUINOUS_POWERS_OP,
    TheRuinousPowersCastTriggerIntent,
    TheRuinousPowersUpkeepIntent,
    TheirNumberIsLegionResolveIntent,
)
from .model import (
    AutoContinue,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
)
from ..semantic_runtime.bounce_exile_living_muse_runtime import (
    LIVING_LORE_CDA_CAPABILITY,
    LIVING_LORE_CDA_HANDLER_ID,
    LIVING_LORE_CDA_OP,
    LIVING_LORE_COMBAT_CAPABILITY,
    LIVING_LORE_COMBAT_HANDLER_ID,
    LIVING_LORE_COMBAT_OP,
    LIVING_LORE_ETB_CAPABILITY,
    LIVING_LORE_ETB_HANDLER_ID,
    LIVING_LORE_ETB_OP,
    LIVING_LORE_NAME,
    MUSE_VORTEX_CAPABILITY,
    MUSE_VORTEX_HANDLER_ID,
    MUSE_VORTEX_NAME,
    MUSE_VORTEX_OP,
    LivingLoreCdaIntent,
    LivingLoreCombatDamageIntent,
    LivingLoreEtbExileIntent,
    MuseVortexIntent,
    living_lore_graveyard_candidates,
    living_lore_link_for_source,
    muse_vortex_castable_refs,
    top_x_library_cards,
)
from .model import (
    AutoContinue,
    ObjectChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
)
from .semantic_choice_helpers_01 import shared_extract_selected_refs_895a3c83 as _extract_selected_refs
from ..semantic_runtime.bounce_exile_gnashing_thranduil_runtime import (
    GNASHING_CAPABILITY,
    GNASHING_HANDLER_ID,
    GNASHING_MODE_MINUS_FIVE,
    GNASHING_MODE_MINUS_ONE_PLAYER,
    GNASHING_MODES,
    GNASHING_NAME,
    GNASHING_OP,
    THRANDUIL_CAPABILITY,
    THRANDUIL_HANDLER_ID,
    THRANDUIL_NAME,
    THRANDUIL_OP,
    GnashingOfTheTeethIntent,
    ThranduilsDecreeIntent,
    _current_turn_sequence,
    _normalize_gnashing_mode,
    legal_gnashing_creature_targets,
    legal_gnashing_player_targets,
    legal_thranduils_decree_targets,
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


# === p2_b3_37_choices ===
@dataclass(frozen=True, slots=True)
class TheRuinousPowersUpkeepChoiceHandler:
    operation: str = THE_RUINOUS_POWERS_OP
    handler_id: str = THE_RUINOUS_POWERS_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.random_opponent_exile_play"
    rule_references: tuple[str, ...] = ("119", "406", "603.2", "603.12")
    capability_dependencies: tuple[str, ...] = (THE_RUINOUS_POWERS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_37_version",
        "_actor",
        "_source_object_id",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "annotations")
    replay_fixture: str = "the-ruinous-powers-upkeep"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError("The Ruinous Powers effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("The Ruinous Powers requires a valid actor")
        intent = TheRuinousPowersUpkeepIntent(
            actor=actor,
            source_object_id=effect.get("_source_object_id"),
            source_ref=effect.get("_source_ref"),
            reason=THE_RUINOUS_POWERS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THE_RUINOUS_POWERS_NAME}: choose an opponent at random and exile top card.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("The Ruinous Powers upkeep trigger has no interactive choice")


@dataclass(frozen=True, slots=True)
class TheRuinousPowersCastTriggerChoiceHandler:
    operation: str = THE_RUINOUS_POWERS_CAST_TRIGGER_OP
    handler_id: str = THE_RUINOUS_POWERS_CAST_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.reflexive_cast_life_loss"
    rule_references: tuple[str, ...] = ("119", "603.12")
    capability_dependencies: tuple[str, ...] = (THE_RUINOUS_POWERS_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_37_version",
        "_actor",
        "owner",
        "card_ref",
        "mana_value",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("owner", "card_ref", "mana_value")
    mutation_path: tuple[str, ...] = ("life_loss",)
    replay_fixture: str = "the-ruinous-powers-cast-trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError("The Ruinous Powers cast trigger version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        owner = effect.get("owner")
        card_ref = effect.get("card_ref")
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("The Ruinous Powers cast trigger requires actor")
        if type(owner) is not str or not owner:
            raise SemanticChoiceError("The Ruinous Powers cast trigger requires owner")
        if type(card_ref) is not str or not card_ref:
            raise SemanticChoiceError("The Ruinous Powers cast trigger requires card_ref")
        mv = int(effect.get("mana_value", 0))
        intent = TheRuinousPowersCastTriggerIntent(
            actor=actor,
            owner=owner,
            card_ref=card_ref,
            mana_value=mv,
            source_ref=effect.get("_source_ref"),
            reason=THE_RUINOUS_POWERS_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THE_RUINOUS_POWERS_NAME}: owner loses life equal to mana value {mv}.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("The Ruinous Powers cast trigger has no interactive choice")


@dataclass(frozen=True, slots=True)
class TheirNumberIsLegionResolveChoiceHandler:
    operation: str = THEIR_NUMBER_IS_LEGION_OP
    handler_id: str = THEIR_NUMBER_IS_LEGION_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.x_tokens_artifact_lifegain_exile"
    rule_references: tuple[str, ...] = ("107.3", "111.2", "119", "406")
    capability_dependencies: tuple[str, ...] = (THEIR_NUMBER_IS_LEGION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_37_version",
        "_actor",
        "x_value",
        "_source_object_id",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "x_value")
    mutation_path: tuple[str, ...] = ("create_tokens", "life_gain", "move_card")
    replay_fixture: str = "their-number-is-legion"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError("Their Number Is Legion effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Their Number Is Legion requires a valid actor")
        x_val = int(effect.get("x_value", 0))
        if x_val < 0:
            raise SemanticChoiceError("Their Number Is Legion requires non-negative x_value")
        intent = TheirNumberIsLegionResolveIntent(
            actor=actor,
            x_value=x_val,
            source_object_id=effect.get("_source_object_id"),
            source_ref=effect.get("_source_ref"),
            reason=THEIR_NUMBER_IS_LEGION_NAME,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason=f"{THEIR_NUMBER_IS_LEGION_NAME}: create {x_val} tapped Necron Warrior tokens, gain life, exile self.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Their Number Is Legion resolve has no interactive choice")


@dataclass(frozen=True, slots=True)
class TheirNumberIsLegionGraveyardPermissionChoiceHandler:
    operation: str = THEIR_NUMBER_IS_LEGION_PERMISSION_OP
    handler_id: str = THEIR_NUMBER_IS_LEGION_PERMISSION_HANDLER_ID
    schema_version: int = 1
    family: str = "static.graveyard_cast_permission"
    rule_references: tuple[str, ...] = ("601.3",)
    capability_dependencies: tuple[str, ...] = (THEIR_NUMBER_IS_LEGION_CAPABILITY,)
    continuation_fields: tuple[str, ...] = ("op", "p2_b3_37_version", "_actor")
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ()
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "their-number-is-legion-permission"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_97",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_37_version") != 1:
            raise SemanticChoiceError(
                "Their Number Is Legion permission version is invalid"
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(),
            auto_continue=AutoContinue(
                reason=f"{THEIR_NUMBER_IS_LEGION_NAME}: static graveyard cast permission marker.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        choice: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Their Number Is Legion permission marker has no interactive choice"
        )


P2_B3_37_CHOICE_HANDLERS: tuple[Any, ...] = (
    TheRuinousPowersUpkeepChoiceHandler(),
    TheRuinousPowersCastTriggerChoiceHandler(),
    TheirNumberIsLegionResolveChoiceHandler(),
    TheirNumberIsLegionGraveyardPermissionChoiceHandler(),
)


# === p2_b4_20_choices ===
def _extract_bool(response: Any, field_name: str, *, default: bool = False) -> bool:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
            if isinstance(val, bool):
                return val
            raise SemanticChoiceError(
                f"Expected bool for {field_name}; got {type(val).__name__}"
            )
        if "confirm" in response and isinstance(response["confirm"], bool):
            return response["confirm"]
        return default
    if isinstance(response, bool):
        return response
    return default


# ---------------------------------------------------------------------------
# 1. Living Lore — ETB exile replacement
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LivingLoreEtbExileChoiceHandler:
    operation: str = LIVING_LORE_ETB_OP
    handler_id: str = LIVING_LORE_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "replacement.etb_exile_instant_or_sorcery"
    rule_references: tuple[str, ...] = ("400.7", "614.1c", "614.12")
    capability_dependencies: tuple[str, ...] = (LIVING_LORE_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_20_version",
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
    mutation_path: tuple[str, ...] = (
        "zones.graveyard",
        "zones.exile",
        "players.stats",
        "annotations",
    )
    replay_fixture: str = "living-lore-etb-exile"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_140",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Living Lore (ETB exile)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Living Lore (ETB exile) requires an actor")

        candidates = living_lore_graveyard_candidates(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    LivingLoreEtbExileIntent(
                        actor=actor,
                        source_ref=source_ref,
                        exiled_card_ref=None,
                    ),
                ),
                auto_continue=AutoContinue(reason="no_instant_or_sorcery_in_graveyard"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{LIVING_LORE_NAME}: choose an instant or sorcery card "
                "from your graveyard to exile."
            ),
            choice=ObjectChoice(
                field_name="exiled_card_ref",
                legal_refs=candidates,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIVING_LORE_NAME,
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
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Living Lore (ETB exile)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        candidates = set(living_lore_graveyard_candidates(context, actor))

        selected = _extract_selected_refs(response, "exiled_card_ref")
        if len(selected) != 1 or selected[0] not in candidates:
            raise SemanticChoiceError(
                f"Living Lore requires one legal instant/sorcery from graveyard; "
                f"got {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                LivingLoreEtbExileIntent(
                    actor=actor,
                    source_ref=source_ref,
                    exiled_card_ref=selected[0],
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Living Lore — CDA (P/T = exiled card's MV)
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LivingLoreCdaChoiceHandler:
    operation: str = LIVING_LORE_CDA_OP
    handler_id: str = LIVING_LORE_CDA_HANDLER_ID
    schema_version: int = 1
    family: str = "static.cda_pt_equal_exiled_mv"
    rule_references: tuple[str, ...] = ("604.3", "613.4a")
    capability_dependencies: tuple[str, ...] = (LIVING_LORE_CDA_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_20_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
    )
    mutation_path: tuple[str, ...] = ()
    replay_fixture: str = "living-lore-cda"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_140",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Living Lore (CDA)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Living Lore (CDA) requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                LivingLoreCdaIntent(
                    actor=actor,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(reason="living_lore_cda_auto"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Living Lore (CDA) has no interactive choice step")


# ---------------------------------------------------------------------------
# 3. Living Lore — Combat damage trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class LivingLoreCombatDamageChoiceHandler:
    operation: str = LIVING_LORE_COMBAT_OP
    handler_id: str = LIVING_LORE_COMBAT_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.combat_damage_sac_cast_exiled"
    rule_references: tuple[str, ...] = ("400.7", "603.2", "608.2g", "701.17")
    capability_dependencies: tuple[str, ...] = (LIVING_LORE_COMBAT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_20_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "exiled_card_ref",
    )
    mutation_path: tuple[str, ...] = (
        "zones.battlefield",
        "zones.graveyard",
        "zones.exile",
        "stack",
    )
    replay_fixture: str = "living-lore-combat-damage"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_140",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Living Lore (combat damage)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Living Lore (combat damage) requires an actor")

        link = living_lore_link_for_source(context, actor, source_ref)
        exiled_ref = link.get("exiled_card_ref") if link is not None else None
        legal_refs = (source_ref,) if source_ref else ()

        request = SemanticChoiceRequest(
            prompt=(
                f"{LIVING_LORE_NAME}: you may sacrifice it. If you do, you may cast "
                "the exiled card without paying its mana cost."
            ),
            choice=ObjectChoice(
                field_name="sacrifice_refs",
                legal_refs=legal_refs,
                zones=("battlefield",),
                minimum=0,
                maximum=1 if legal_refs else 0,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": LIVING_LORE_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "exiled_card_ref": exiled_ref,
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
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Living Lore (combat damage)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")

        if isinstance(response, Mapping) and "sacrifice" in response:
            sacrifice = _extract_bool(response, "sacrifice", default=False)
        else:
            selected = _extract_selected_refs(response, "sacrifice_refs")
            sacrifice = bool(selected and selected[0] == source_ref)

        cast_exiled = _extract_bool(response, "cast_exiled", default=sacrifice)
        if not sacrifice:
            cast_exiled = False

        return SemanticChoiceCompletion(
            intents=(
                LivingLoreCombatDamageIntent(
                    actor=actor,
                    source_ref=source_ref,
                    sacrifice=sacrifice,
                    cast_exiled=cast_exiled,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 4. Muse Vortex — exile X, optionally cast MV <= X, rest hand / bottom random
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MuseVortexChoiceHandler:
    operation: str = MUSE_VORTEX_OP
    handler_id: str = MUSE_VORTEX_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_x_cast_instant_sorcery_rest_hand_bottom"
    rule_references: tuple[str, ...] = ("107.3b", "601.2", "608.2g", "701.10")
    capability_dependencies: tuple[str, ...] = (MUSE_VORTEX_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_20_version",
        "_actor",
        "_source_ref",
        "x_value",
        "_exiled_refs",
        "_castable_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "x_value",
        "exiled_refs",
        "castable_refs",
    )
    mutation_path: tuple[str, ...] = (
        "zones.library",
        "zones.exile",
        "zones.hand",
        "stack",
    )
    replay_fixture: str = "muse-vortex-exile-x-cast"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_140",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Muse Vortex"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Muse Vortex requires an actor")

        raw_x = effect.get("x_value", effect.get("x", 0))
        if isinstance(raw_x, bool) or not isinstance(raw_x, int) or raw_x < 0:
            raise SemanticChoiceError(
                f"Muse Vortex requires non-negative integer x_value; got {raw_x!r}"
            )
        x_value = raw_x

        top_cards = top_x_library_cards(context, actor, x_value)
        exiled_refs = tuple(card.ref for card in top_cards)
        if not exiled_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    MuseVortexIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=x_value,
                        exiled_refs=(),
                        cast_ref=None,
                    ),
                ),
                auto_continue=AutoContinue(reason="muse_vortex_no_cards_exiled"),
            )

        castable_refs = muse_vortex_castable_refs(context, exiled_refs, x_value)
        if not castable_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    MuseVortexIntent(
                        actor=actor,
                        source_ref=source_ref,
                        x_value=x_value,
                        exiled_refs=exiled_refs,
                        cast_ref=None,
                    ),
                ),
                auto_continue=AutoContinue(reason="muse_vortex_no_castable_spell"),
            )

        cont = dict(effect)
        cont["x_value"] = x_value
        cont["_exiled_refs"] = list(exiled_refs)
        cont["_castable_refs"] = list(castable_refs)

        request = SemanticChoiceRequest(
            prompt=(
                f"{MUSE_VORTEX_NAME}: you may cast an instant or sorcery spell with "
                f"mana value {x_value} or less from among the exiled cards without "
                "paying its mana cost."
            ),
            choice=ObjectChoice(
                field_name="cast_ref",
                legal_refs=castable_refs,
                zones=("exile",),
                minimum=0,
                maximum=1,
                optional=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MUSE_VORTEX_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "x_value": x_value,
                    "exiled_refs": exiled_refs,
                    "castable_refs": castable_refs,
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
        if effect.get("p2_b4_20_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_20_version for Muse Vortex"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = effect.get("x_value")
        if isinstance(x_value, bool) or not isinstance(x_value, int) or x_value < 0:
            raise SemanticChoiceError(
                f"Muse Vortex continuation requires valid x_value; got {x_value!r}"
            )
        exiled_refs = tuple(effect.get("_exiled_refs") or ())
        castable_set = set(effect.get("_castable_refs") or ())

        selected = _extract_selected_refs(response, "cast_ref")
        if len(selected) > 1:
            raise SemanticChoiceError(
                f"Muse Vortex allows casting at most one spell; got {selected!r}"
            )
        cast_ref: str | None = None
        if selected:
            if selected[0] not in castable_set:
                raise SemanticChoiceError(
                    f"Muse Vortex cast choice is not eligible: {selected[0]!r}"
                )
            cast_ref = selected[0]

        return SemanticChoiceCompletion(
            intents=(
                MuseVortexIntent(
                    actor=actor,
                    source_ref=source_ref,
                    x_value=x_value,
                    exiled_refs=exiled_refs,
                    cast_ref=cast_ref,
                ),
            ),
        )


P2_B4_20_CHOICE_HANDLERS = (
    LivingLoreEtbExileChoiceHandler(),
    LivingLoreCdaChoiceHandler(),
    LivingLoreCombatDamageChoiceHandler(),
    MuseVortexChoiceHandler(),
)


# === p2_b5_12_choices ===
def _extract_single_ref(response: Any, field_name: str = "target_ref") -> str:
    if response is None:
        return ""
    if isinstance(response, str):
        return response.strip()
    if isinstance(response, (list, tuple)):
        for item in response:
            val = _extract_single_ref(item, field_name)
            if val:
                return val
        return ""
    if isinstance(response, Mapping):
        for key in (
            field_name,
            "target_stack_ref",
            "target_ref",
            "target_player",
            "selected_ref",
            "chosen_ref",
            "ref",
        ):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        for key in ("target_refs", "selected_refs", "chosen_refs", "refs"):
            if key in response:
                return _extract_single_ref(response[key], field_name)
        if response.get("decline") is True or response.get("skip") is True:
            return ""
        return ""
    raise SemanticChoiceError(
        f"Unsupported choice response: {type(response).__name__}"
    )


# ---------------------------------------------------------------------------
# 1. Gnashing of Teeth
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class GnashingOfTheTeethChoiceHandler:
    operation: str = GNASHING_OP
    handler_id: str = GNASHING_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.modal_minus_five_exile_or_wipe_one"
    face_names: frozenset[str] = frozenset({GNASHING_NAME})
    rule_references: tuple[str, ...] = (
        "115.1",
        "400.7",
        "514.2",
        "608.2b",
        "611.2c",
        "613.4c",
        "614.1a",
        "700.2",
        "704.5f",
    )
    capability_dependencies: tuple[str, ...] = (GNASHING_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_12_version",
        "_actor",
        "_source_ref",
        "mode",
        "target_ref",
        "target_player",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "legal_modes",
        "legal_refs",
        "legal_players",
    )
    mutation_path: tuple[str, ...] = (
        "cards.annotations",
        "players.stats",
        "cards.zone",
    )
    replay_fixture: str = "gnashing_of_teeth_modal_removal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_192",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Gnashing of Teeth"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        mode = _normalize_gnashing_mode(effect.get("mode"))
        legal_creatures = legal_gnashing_creature_targets(context, actor)
        legal_players = legal_gnashing_player_targets(context, actor)

        if not mode:
            choice = ScalarChoice(
                field_name="mode",
                legal_values=GNASHING_MODES,
                nonempty=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose a mode for {GNASHING_NAME}.",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": GNASHING_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "legal_modes": GNASHING_MODES,
                        "legal_refs": legal_creatures,
                        "legal_players": legal_players,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                    }
                ),
                auto_continue=None,
            )

        if mode == GNASHING_MODE_MINUS_FIVE:
            if effect.get("target_ref"):
                preset = str(effect["target_ref"])
                if preset not in legal_creatures:
                    raise SemanticChoiceError(
                        f"Illegal creature target for {GNASHING_NAME}: {preset}"
                    )
                intent = GnashingOfTheTeethIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    target_ref=preset,
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": GNASHING_OP,
                            "p2_b5_12_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                            "target_ref": preset,
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="preset_target_bound",
                        prepend_effects=(),
                    ),
                )
            if not legal_creatures:
                intent = GnashingOfTheTeethIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    target_ref="",
                    turn_sequence=turn_seq,
                )
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(
                        {
                            "op": GNASHING_OP,
                            "p2_b5_12_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "mode": mode,
                            "target_ref": "",
                        }
                    ),
                    preparation_intents=(intent,),
                    auto_continue=AutoContinue(
                        reason="no_legal_targets",
                        prepend_effects=(),
                    ),
                )
            choice = ObjectChoice(
                field_name="target_ref",
                legal_refs=legal_creatures,
                zones=("battlefield",),
                minimum=1,
                maximum=1,
                distinct=True,
            )
            request = SemanticChoiceRequest(
                prompt=f"Choose target creature for {GNASHING_NAME} (-5/-5 and exile if dies).",
                choice=choice,
                public_context=FrozenMap(
                    {
                        "card_name": GNASHING_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "mode": mode,
                        "legal_refs": legal_creatures,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                    }
                ),
                auto_continue=None,
            )

        # mode == GNASHING_MODE_MINUS_ONE_PLAYER
        if effect.get("target_player"):
            preset_player = str(effect["target_player"])
            if preset_player not in legal_players:
                raise SemanticChoiceError(
                    f"Illegal player target for {GNASHING_NAME}: {preset_player}"
                )
            intent = GnashingOfTheTeethIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_player=preset_player,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "target_player": preset_player,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_player_bound",
                    prepend_effects=(),
                ),
            )
        if not legal_players:
            intent = GnashingOfTheTeethIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_player="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": GNASHING_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "target_player": "",
                    }
                ),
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
            prompt=f"Choose target player for {GNASHING_NAME} (their creatures get -1/-1).",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": GNASHING_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mode": mode,
                    "legal_players": legal_players,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": GNASHING_OP,
                    "p2_b5_12_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mode": mode,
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
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Gnashing of Teeth"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        turn_seq = _current_turn_sequence(context)
        legal_creatures = legal_gnashing_creature_targets(context, actor)
        legal_players = legal_gnashing_player_targets(context, actor)

        mode = _normalize_gnashing_mode(effect.get("mode"))
        if not mode and isinstance(response, Mapping):
            mode = _normalize_gnashing_mode(response.get("mode"))
        if not mode and isinstance(response, (str, int)):
            mode = _normalize_gnashing_mode(response)
        if not mode:
            raise SemanticChoiceError(f"Illegal or missing mode for {GNASHING_NAME}")

        if mode == GNASHING_MODE_MINUS_FIVE:
            target_ref = str(effect.get("target_ref") or "")
            if not target_ref and response is not None:
                if isinstance(response, Mapping):
                    target_ref = _extract_single_ref(response, "target_ref")
                elif isinstance(response, str) and response != mode:
                    target_ref = response.strip()
            if target_ref and target_ref not in legal_creatures:
                raise SemanticChoiceError(
                    f"Illegal creature target for {GNASHING_NAME}: {target_ref}"
                )
            intent = GnashingOfTheTeethIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                target_ref=target_ref,
                turn_sequence=turn_seq,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        # mode == GNASHING_MODE_MINUS_ONE_PLAYER
        target_player = str(effect.get("target_player") or "")
        if not target_player and response is not None:
            if isinstance(response, Mapping):
                target_player = _extract_single_ref(response, "target_player")
            elif isinstance(response, str) and response != mode:
                target_player = response.strip()
        if target_player and target_player not in legal_players:
            raise SemanticChoiceError(
                f"Illegal player target for {GNASHING_NAME}: {target_player}"
            )
        intent = GnashingOfTheTeethIntent(
            actor=actor,
            source_ref=source_ref,
            mode=mode,
            target_player=target_player,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


# ---------------------------------------------------------------------------
# 2. Thranduil's Decree
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ThranduilsDecreeChoiceHandler:
    operation: str = THRANDUIL_OP
    handler_id: str = THRANDUIL_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.counter_permanent_exile_cast_free"
    face_names: frozenset[str] = frozenset({THRANDUIL_NAME})
    rule_references: tuple[str, ...] = (
        "101.2",
        "115.1",
        "118.9",
        "400.7",
        "608.2b",
        "701.5a",
    )
    capability_dependencies: tuple[str, ...] = (THRANDUIL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b5_12_version",
        "_actor",
        "_source_ref",
        "_source_stack_id",
        "target_stack_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "stack",
        "cards.zone",
        "cards.annotations",
        "players.stats",
    )
    replay_fixture: str = "thranduils_decree_counter_and_steal"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_192",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Thranduil's Decree"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_stack_id = str(effect.get("_source_stack_id") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_thranduils_decree_targets(
            context,
            actor,
            exclude_stack_id=source_stack_id or None,
            exclude_ref=source_ref or None,
        )

        if effect.get("target_stack_ref"):
            preset = str(effect["target_stack_ref"])
            if preset not in legal_refs:
                raise SemanticChoiceError(
                    f"Illegal stack target for {THRANDUIL_NAME}: {preset}"
                )
            intent = ThranduilsDecreeIntent(
                actor=actor,
                source_ref=source_ref,
                source_stack_id=source_stack_id,
                target_stack_ref=preset,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": THRANDUIL_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_stack_id": source_stack_id,
                        "target_stack_ref": preset,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="preset_target_bound",
                    prepend_effects=(),
                ),
            )

        if not legal_refs:
            intent = ThranduilsDecreeIntent(
                actor=actor,
                source_ref=source_ref,
                source_stack_id=source_stack_id,
                target_stack_ref="",
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": THRANDUIL_OP,
                        "p2_b5_12_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "_source_stack_id": source_stack_id,
                        "target_stack_ref": "",
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_legal_targets",
                    prepend_effects=(),
                ),
            )

        choice = ObjectChoice(
            field_name="target_stack_ref",
            legal_refs=legal_refs,
            zones=("stack",),
            minimum=1,
            maximum=1,
            distinct=True,
        )
        request = SemanticChoiceRequest(
            prompt=f"Choose target spell on the stack for {THRANDUIL_NAME}.",
            choice=choice,
            public_context=FrozenMap(
                {
                    "card_name": THRANDUIL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "legal_refs": legal_refs,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": THRANDUIL_OP,
                    "p2_b5_12_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_stack_id": source_stack_id,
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
        if effect.get("p2_b5_12_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b5_12_version for Thranduil's Decree"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_stack_id = str(effect.get("_source_stack_id") or "")
        turn_seq = _current_turn_sequence(context)
        legal_refs = legal_thranduils_decree_targets(
            context,
            actor,
            exclude_stack_id=source_stack_id or None,
            exclude_ref=source_ref or None,
        )

        target_ref = str(effect.get("target_stack_ref") or "")
        if not target_ref and response is not None:
            target_ref = _extract_single_ref(response, "target_stack_ref")
        if target_ref and target_ref not in legal_refs:
            raise SemanticChoiceError(
                f"Illegal stack target for {THRANDUIL_NAME}: {target_ref}"
            )

        intent = ThranduilsDecreeIntent(
            actor=actor,
            source_ref=source_ref,
            source_stack_id=source_stack_id,
            target_stack_ref=target_ref,
            turn_sequence=turn_seq,
        )
        return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())


P2_B5_12_CHOICE_HANDLERS = (
    GnashingOfTheTeethChoiceHandler(),
    ThranduilsDecreeChoiceHandler(),
)


__all__ = [
    "P2_B3_37_CHOICE_HANDLERS",
    "TheRuinousPowersCastTriggerChoiceHandler",
    "TheRuinousPowersUpkeepChoiceHandler",
    "TheirNumberIsLegionGraveyardPermissionChoiceHandler",
    "TheirNumberIsLegionResolveChoiceHandler",
]
