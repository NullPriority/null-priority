"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-140``
(``p2-b4-20``).

1. ``LivingLoreEtbExileChoiceHandler`` — Replacement effect as Living Lore enters
   the battlefield: prompts controller via ``ObjectChoice`` to choose an instant
   or sorcery card from their graveyard to exile. Auto-continues if none exist.
2. ``LivingLoreCdaChoiceHandler`` — Auto-continues with ``LivingLoreCdaIntent``
   to evaluate Living Lore's power and toughness equal to the exiled card's MV.
3. ``LivingLoreCombatDamageChoiceHandler`` — Triggered ability when Living Lore
   deals combat damage: prompts controller to optionally sacrifice it and, if
   sacrificed, cast the exiled card without paying its mana cost.
4. ``MuseVortexChoiceHandler`` — Exiles the top X cards of the controller's
   library, prompts controller to optionally cast an instant or sorcery spell
   with mana value X or less without paying its mana cost, then moves remaining
   exiled instants/sorceries to hand and the rest to the bottom of the library
   in a deterministic random order.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_20_runtime import (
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
        raise SemanticChoiceError(
            f"Unsupported choice response: {type(response).__name__}"
        )
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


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
