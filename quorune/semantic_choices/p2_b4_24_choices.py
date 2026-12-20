"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-144``
(``p2-b4-24``).

1. ``ZaffaiMagecraftChoiceHandler`` — Prompts controller via ``ObjectChoice``
   to scry 1 (keep top card on top or put on bottom; auto-continues if library
   is empty). On resolution also creates a 4/4 blue and red Elemental creature
   token if the triggering spell's mana value is 5+, and deals 10 damage to a
   deterministically chosen random opponent if its mana value is 10+.
2. ``NikoChapter1ChoiceHandler`` — Auto-continues with ``NikoChapter1Intent``
   to gain 2 life for each foretold card owned by the controller in exile.
3. ``NikoChapter2ChoiceHandler`` — Auto-continues with ``NikoChapter2Intent``
   to add ``{W}{U}`` restricted to foretelling cards or casting spells that
   have foretell.
4. ``NikoChapter3ChoiceHandler`` — Prompts controller via ``ObjectChoice`` to
   choose target card with foretell in their graveyard to return to their hand
   (auto-continues if no legal targets).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_24_runtime import (
    NIKO_CHAPTER_1_CAPABILITY,
    NIKO_CHAPTER_1_HANDLER_ID,
    NIKO_CHAPTER_1_OP,
    NIKO_CHAPTER_2_CAPABILITY,
    NIKO_CHAPTER_2_HANDLER_ID,
    NIKO_CHAPTER_2_OP,
    NIKO_CHAPTER_3_CAPABILITY,
    NIKO_CHAPTER_3_HANDLER_ID,
    NIKO_CHAPTER_3_OP,
    NIKO_DEFIES_DESTINY_NAME,
    ZAFFAI_CAPABILITY,
    ZAFFAI_HANDLER_ID,
    ZAFFAI_NAME,
    ZAFFAI_OP,
    NikoChapter1Intent,
    NikoChapter2Intent,
    NikoChapter3Intent,
    ZaffaiMagecraftIntent,
    legal_graveyard_foretell_cards,
    top_n_library_cards,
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
        raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if raw is None:
        return ()
    return tuple(str(ref) for ref in raw if ref is not None and str(ref))


# ---------------------------------------------------------------------------
# 1. Zaffai, Thunder Conductor — Magecraft
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ZaffaiMagecraftChoiceHandler:
    operation: str = ZAFFAI_OP
    handler_id: str = ZAFFAI_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.magecraft_scry_token_random_damage"
    rule_references: tuple[str, ...] = ("111", "120", "603.2", "701.18", "707.10")
    capability_dependencies: tuple[str, ...] = (ZAFFAI_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
        "_actor",
        "_source_ref",
        "_spell_mana_value",
        "_spell_ref",
        "_spell_is_copy",
        "_scry_candidate_refs",
    )
    private_data: tuple[str, ...] = ("_scry_candidate_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "spell_mana_value",
        "spell_is_copy",
        "candidate_refs",
    )
    mutation_path: tuple[str, ...] = ("zones.library", "zones.battlefield", "players.life")
    replay_fixture: str = "zaffai-thunder-conductor-magecraft"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Zaffai, Thunder Conductor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Zaffai, Thunder Conductor requires an actor")

        raw_mv = effect.get("_spell_mana_value", effect.get("spell_mana_value", 0))
        spell_mv = int(raw_mv) if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool) else 0
        spell_mv = max(0, spell_mv)
        spell_ref = str(effect.get("_spell_ref") or effect.get("spell_ref") or "")
        spell_is_copy = bool(effect.get("_spell_is_copy", effect.get("spell_is_copy", False)))
        ordinal_raw = effect.get("_ordinal", effect.get("ordinal", 1))
        ordinal = int(ordinal_raw) if isinstance(ordinal_raw, int) and ordinal_raw >= 1 else 1

        top_cards = top_n_library_cards(context, actor, 1)
        candidate_refs = tuple(card.ref for card in top_cards)
        if not candidate_refs:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                preparation_intents=(
                    ZaffaiMagecraftIntent(
                        actor=actor,
                        source_ref=source_ref,
                        spell_mana_value=spell_mv,
                        top_refs=(),
                        bottom_refs=(),
                        spell_ref=spell_ref,
                        spell_is_copy=spell_is_copy,
                        ordinal=ordinal,
                    ),
                ),
                auto_continue=AutoContinue(reason="empty_library_scry"),
            )

        cont = dict(effect)
        cont["_spell_mana_value"] = spell_mv
        cont["_spell_ref"] = spell_ref
        cont["_spell_is_copy"] = spell_is_copy
        cont["_ordinal"] = ordinal
        cont["_scry_candidate_refs"] = list(candidate_refs)

        request = SemanticChoiceRequest(
            prompt=(
                f"{ZAFFAI_NAME}: scry 1. Choose whether to put the top card on the "
                "bottom of your library (leave unselected to keep on top)."
            ),
            choice=ObjectChoice(
                field_name="bottom_refs",
                legal_refs=candidate_refs,
                zones=("library",),
                minimum=0,
                maximum=len(candidate_refs),
                optional=True,
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "card_name": ZAFFAI_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "spell_mana_value": spell_mv,
                    "spell_is_copy": spell_is_copy,
                    "candidate_refs": candidate_refs,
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
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Zaffai, Thunder Conductor"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        raw_mv = effect.get("_spell_mana_value", effect.get("spell_mana_value", 0))
        spell_mv = max(0, int(raw_mv)) if isinstance(raw_mv, (int, float)) and not isinstance(raw_mv, bool) else 0
        spell_ref = str(effect.get("_spell_ref") or effect.get("spell_ref") or "")
        spell_is_copy = bool(effect.get("_spell_is_copy", effect.get("spell_is_copy", False)))
        ordinal_raw = effect.get("_ordinal", effect.get("ordinal", 1))
        ordinal = int(ordinal_raw) if isinstance(ordinal_raw, int) and ordinal_raw >= 1 else 1

        candidate_refs = tuple(effect.get("_scry_candidate_refs") or ())
        candidate_set = set(candidate_refs)

        bottom_selected = _extract_selected_refs(response, "bottom_refs")
        seen: set[str] = set()
        for ref in bottom_selected:
            if ref not in candidate_set:
                raise SemanticChoiceError(
                    f"Zaffai scry choice contains unknown ref: {ref!r}"
                )
            if ref in seen:
                raise SemanticChoiceError(
                    f"Zaffai scry choice contains duplicate ref: {ref!r}"
                )
            seen.add(ref)

        top_refs = tuple(ref for ref in candidate_refs if ref not in seen)
        return SemanticChoiceCompletion(
            intents=(
                ZaffaiMagecraftIntent(
                    actor=actor,
                    source_ref=source_ref,
                    spell_mana_value=spell_mv,
                    top_refs=top_refs,
                    bottom_refs=bottom_selected,
                    spell_ref=spell_ref,
                    spell_is_copy=spell_is_copy,
                    ordinal=ordinal,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# 2. Niko Defies Destiny — Chapter I
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NikoChapter1ChoiceHandler:
    operation: str = NIKO_CHAPTER_1_OP
    handler_id: str = NIKO_CHAPTER_1_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.chapter_1_gain_life_per_foretold"
    rule_references: tuple[str, ...] = ("119", "702.143", "714")
    capability_dependencies: tuple[str, ...] = (NIKO_CHAPTER_1_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = ("players.life",)
    replay_fixture: str = "niko-defies-destiny-chapter-1"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter I)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Niko Defies Destiny (Chapter I) requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                NikoChapter1Intent(actor=actor, source_ref=source_ref),
            ),
            auto_continue=AutoContinue(reason="niko_chapter_1_auto_life_gain"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Niko Defies Destiny (Chapter I) has no interactive choice step"
        )


# ---------------------------------------------------------------------------
# 3. Niko Defies Destiny — Chapter II
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NikoChapter2ChoiceHandler:
    operation: str = NIKO_CHAPTER_2_OP
    handler_id: str = NIKO_CHAPTER_2_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.chapter_2_add_restricted_wu"
    rule_references: tuple[str, ...] = ("106", "702.143", "714")
    capability_dependencies: tuple[str, ...] = (NIKO_CHAPTER_2_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
        "_actor",
        "_source_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "controller")
    mutation_path: tuple[str, ...] = ("players.mana_pool", "players.stats")
    replay_fixture: str = "niko-defies-destiny-chapter-2"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter II)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Niko Defies Destiny (Chapter II) requires an actor")
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(dict(effect)),
            preparation_intents=(
                NikoChapter2Intent(actor=actor, source_ref=source_ref),
            ),
            auto_continue=AutoContinue(reason="niko_chapter_2_auto_add_mana"),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        context: Any,
        response: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError(
            "Niko Defies Destiny (Chapter II) has no interactive choice step"
        )


# ---------------------------------------------------------------------------
# 4. Niko Defies Destiny — Chapter III
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class NikoChapter3ChoiceHandler:
    operation: str = NIKO_CHAPTER_3_OP
    handler_id: str = NIKO_CHAPTER_3_HANDLER_ID
    schema_version: int = 1
    family: str = "saga.chapter_3_return_foretell_from_graveyard"
    rule_references: tuple[str, ...] = ("400.7", "702.143", "714")
    capability_dependencies: tuple[str, ...] = (NIKO_CHAPTER_3_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_24_version",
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
    mutation_path: tuple[str, ...] = ("zones.graveyard", "zones.hand")
    replay_fixture: str = "niko-defies-destiny-chapter-3"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_144",)

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation | AutoContinue:
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter III)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        if not actor:
            raise SemanticChoiceError("Niko Defies Destiny (Chapter III) requires an actor")

        candidates = legal_graveyard_foretell_cards(context, actor)
        if not candidates:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(dict(effect)),
                auto_continue=AutoContinue(reason="no_legal_foretell_targets"),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"{NIKO_DEFIES_DESTINY_NAME} III: choose target card with foretell "
                "in your graveyard to return to your hand."
            ),
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=candidates,
                zones=("graveyard",),
                minimum=1,
                maximum=1,
            ),
            public_context=FrozenMap(
                {
                    "card_name": NIKO_DEFIES_DESTINY_NAME,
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
        if effect.get("p2_b4_24_version") != 1:
            raise SemanticChoiceError(
                "Unsupported p2_b4_24_version for Niko Defies Destiny (Chapter III)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        candidates = set(legal_graveyard_foretell_cards(context, actor))

        selected = _extract_selected_refs(response, "target_ref")
        if len(selected) != 1 or selected[0] not in candidates:
            raise SemanticChoiceError(
                f"Niko Defies Destiny III requires one legal foretell target; got {selected!r}"
            )
        return SemanticChoiceCompletion(
            intents=(
                NikoChapter3Intent(
                    actor=actor,
                    source_ref=source_ref,
                    target_ref=selected[0],
                ),
            ),
        )


P2_B4_24_CHOICE_HANDLERS = (
    ZaffaiMagecraftChoiceHandler(),
    NikoChapter1ChoiceHandler(),
    NikoChapter2ChoiceHandler(),
    NikoChapter3ChoiceHandler(),
)
