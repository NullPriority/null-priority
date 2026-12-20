"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-151``
(``p2-b4-31``).

1. ``BaneOfTheLivingMorphXChoiceHandler`` — Variable-X Morph ``{X}{B}{B}``
   special-action bridge (CR 107.3c, 702.37, 702.37f).
2. ``BaneOfTheLivingTriggerChoiceHandler`` — Turn-face-up trigger bridge
   delegating to ``resolve_bane_of_the_living`` (CR 603.2, 611.2c, 613.4c,
   702.37f, 708.8).
3. ``BoneyardParleyChoiceHandler`` — Multi-phase handler:
   - ``init`` / ``target``: controller selects up to 5 target creature cards
     in graveyards (``ObjectChoice``, min 0, max 5) and exiles them.
   - ``choose_opponent``: when multiple opponents exist, controller chooses
     which opponent separates the cards (auto-selected when exactly one).
   - ``separate``: chosen opponent separates exiled cards into ``pile_1`` and
     ``pile_2`` (piles can be empty).
   - ``choose``: controller chooses ``"pile_1"`` or ``"pile_2"``.
   - Emits ``BoneyardParleyIntent`` to put chosen pile onto battlefield under
     controller's control and the rest into their owners' graveyards.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_31_runtime import (
    BANE_MORPH_X_CAPABILITY,
    BANE_MORPH_X_HANDLER_ID,
    BANE_MORPH_X_OP,
    BANE_TRIGGER_CAPABILITY,
    BANE_TRIGGER_HANDLER_ID,
    BANE_TRIGGER_OP,
    BONEYARD_PARLEY_CAPABILITY,
    BONEYARD_PARLEY_HANDLER_ID,
    BONEYARD_PARLEY_MAX_TARGETS,
    BONEYARD_PARLEY_NAME,
    BONEYARD_PARLEY_OP,
    BONEYARD_PARLEY_PILE_CHOICES,
    BaneOfTheLivingMorphXIntent,
    BaneOfTheLivingTriggerIntent,
    BoneyardParleyExileIntent,
    BoneyardParleyIntent,
    graveyard_creature_refs,
    ordered_opponents,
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


def _normalize_ref_list(raw: Any, legal_set: set[str], *, field_name: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        items = [raw]
    elif isinstance(raw, (list, tuple)):
        items = list(raw)
    else:
        raise SemanticChoiceError(f"{field_name} must be a list or tuple of object refs")
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if type(item) is not str or not item:
            raise SemanticChoiceError(f"{field_name} entries must be non-empty strings")
        if item not in legal_set:
            raise SemanticChoiceError(f"Illegal ref {item!r} in {field_name}")
        if item in seen:
            raise SemanticChoiceError(f"Duplicate ref {item!r} in {field_name}")
        seen.add(item)
        result.append(item)
    return tuple(result)


def _host_from_context(context: Any) -> Any:
    query = getattr(context, "query", None)
    if query is not None:
        host = getattr(query, "host", None)
        if host is not None:
            return host
    return getattr(context, "host", None)


# ---------------------------------------------------------------------------
# 1. Bane of the Living — Morph {X}{B}{B}
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BaneOfTheLivingMorphXChoiceHandler:
    operation: str = BANE_MORPH_X_OP
    handler_id: str = BANE_MORPH_X_HANDLER_ID
    schema_version: int = 1
    family: str = "keyword.morph.variable_x"
    rule_references: tuple[str, ...] = ("107.3c", "702.37", "702.37f")
    capability_dependencies: tuple[str, ...] = (BANE_MORPH_X_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_31_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "announced_x",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("announced_x",)
    mutation_path: tuple[str, ...] = ("cards",)
    replay_fixture: str = "bane_of_the_living_morph_x"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_151",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_31_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_31_version for Bane of the Living morph")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Bane of the Living morph requires a valid controller")
        announced_x = effect.get("announced_x", 0)
        if type(announced_x) is not int or announced_x < 0:
            raise SemanticChoiceError("announced_x must be a nonnegative integer")
        intent = BaneOfTheLivingMorphXIntent(
            controller=controller,
            source_ref=str(effect.get("_source_ref") or ""),
            source_object_id=str(effect.get("_source_object_id") or "") or None,
            announced_x=announced_x,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="bane_of_the_living_morph_x_recorded"),
            continuation_effect=None,
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Bane of the Living morph handler does not expect a choice response")


# ---------------------------------------------------------------------------
# 2. Bane of the Living — Turn-face-up Trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BaneOfTheLivingTriggerChoiceHandler:
    operation: str = BANE_TRIGGER_OP
    handler_id: str = BANE_TRIGGER_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.morph_flip.all_creatures_minus_x"
    rule_references: tuple[str, ...] = ("107.3c", "603.2", "611.2c", "613.4c", "702.37f", "708.8")
    capability_dependencies: tuple[str, ...] = (BANE_TRIGGER_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_31_version",
        "_actor",
        "_source_ref",
        "_source_object_id",
        "_source_logical_object_id",
        "_source_stack_ref",
        "announced_x",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("announced_x",)
    mutation_path: tuple[str, ...] = ("continuous_effects",)
    replay_fixture: str = "bane_of_the_living_trigger"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_151",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_31_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_31_version for Bane of the Living trigger")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Bane of the Living trigger requires a valid controller")
        announced_x = effect.get("announced_x", 0)
        if type(announced_x) is not int or announced_x < 0:
            raise SemanticChoiceError("announced_x must be a nonnegative integer")
        intent = BaneOfTheLivingTriggerIntent(
            controller=controller,
            source_ref=str(effect.get("_source_ref") or ""),
            source_object_id=str(effect.get("_source_object_id") or "") or None,
            source_logical_object_id=str(effect.get("_source_logical_object_id") or "") or None,
            source_stack_ref=str(effect.get("_source_stack_ref") or "") or None,
            announced_x=announced_x,
        )
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="bane_of_the_living_trigger_resolved"),
            continuation_effect=None,
            preparation_intents=(intent,),
        )

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Bane of the Living trigger handler does not expect a choice response")


# ---------------------------------------------------------------------------
# 3. Boneyard Parley
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BoneyardParleyChoiceHandler:
    operation: str = BONEYARD_PARLEY_OP
    handler_id: str = BONEYARD_PARLEY_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.exile_graveyard_piles"
    rule_references: tuple[str, ...] = ("115.1a", "400.7", "608.2c", "700.3")
    capability_dependencies: tuple[str, ...] = (BONEYARD_PARLEY_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_31_version",
        "_actor",
        "_source_ref",
        "_phase",
        "_legal_targets",
        "_exiled_refs",
        "_opponents",
        "_opponent",
        "_pile_1",
        "_pile_2",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "phase",
        "legal_refs",
        "opponents",
        "opponent",
        "pile_1",
        "pile_2",
    )
    mutation_path: tuple[str, ...] = ("zones",)
    replay_fixture: str = "boneyard_parley_piles"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_151",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_31_version") != 1:
            raise SemanticChoiceError("Unsupported p2_b4_31_version for Boneyard Parley")
        controller = effect.get("_actor") or effect.get("player") or getattr(context, "actor", None)
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Boneyard Parley requires a valid controller")

        phase = effect.get("_phase", "init")
        host = _host_from_context(context)

        if phase == "init":
            if host is None:
                raise SemanticChoiceError("Boneyard Parley init phase requires host context")
            legal_targets = graveyard_creature_refs(host)
            opponents = ordered_opponents(host, controller)
            if not legal_targets or not opponents:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="boneyard_parley_no_targets_or_opponents"),
                    continuation_effect=None,
                )
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "target",
                    "_legal_targets": legal_targets,
                    "_opponents": opponents,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(
                    reason="boneyard_parley_begin_targeting",
                    prepend_effects=(continuation,),
                ),
                continuation_effect=continuation,
            )

        if phase == "target":
            legal_targets = tuple(effect.get("_legal_targets") or ())
            if not legal_targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="boneyard_parley_no_targets"),
                    continuation_effect=None,
                )
            max_targets = min(BONEYARD_PARLEY_MAX_TARGETS, len(legal_targets))
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "target",
                    "_legal_targets": legal_targets,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BONEYARD_PARLEY_NAME}: Exile up to {max_targets} target creature card(s) "
                        "from graveyards."
                    ),
                    choice=ObjectChoice(
                        field_name="targets",
                        legal_refs=legal_targets,
                        zones=("graveyard",),
                        visibility="public",
                        minimum=0,
                        maximum=max_targets,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "target",
                            "legal_refs": legal_targets,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "choose_opponent":
            opponents = tuple(effect.get("_opponents") or ())
            if not opponents:
                raise SemanticChoiceError("Boneyard Parley choose_opponent has no opponents")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose_opponent",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=f"{BONEYARD_PARLEY_NAME}: Choose an opponent to separate the cards into two piles.",
                    choice=ScalarChoice(
                        field_name="opponent",
                        legal_values=opponents,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "choose_opponent",
                            "opponents": opponents,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "separate":
            exiled_refs = tuple(effect.get("_exiled_refs") or ())
            opp = effect.get("_opponent")
            if type(opp) is not str or not opp:
                raise SemanticChoiceError("Boneyard Parley separate phase requires an opponent")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": opp,
                    "_actor": controller,
                    "_phase": "separate",
                    "_opponent": opp,
                    "_exiled_refs": exiled_refs,
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BONEYARD_PARLEY_NAME}: {opp}, select exiled cards to place in Pile 1 "
                        "(remaining cards go in Pile 2; piles can be empty)."
                    ),
                    choice=ObjectChoice(
                        field_name="pile_1",
                        legal_refs=exiled_refs,
                        zones=("exile",),
                        visibility="public",
                        minimum=0,
                        maximum=len(exiled_refs),
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "separate",
                            "opponent": opp,
                            "legal_refs": exiled_refs,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        if phase == "choose":
            pile_1 = tuple(effect.get("_pile_1") or ())
            pile_2 = tuple(effect.get("_pile_2") or ())
            opp = str(effect.get("_opponent") or "")
            continuation = FrozenMap(
                {
                    **dict(effect),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose",
                }
            )
            return SemanticChoicePreparation(
                request=SemanticChoiceRequest(
                    prompt=(
                        f"{BONEYARD_PARLEY_NAME}: Choose a pile to put onto the battlefield "
                        "under your control (the other pile goes to owners' graveyards)."
                    ),
                    choice=ScalarChoice(
                        field_name="chosen_pile",
                        legal_values=BONEYARD_PARLEY_PILE_CHOICES,
                        value_type="string",
                        nonempty=True,
                    ),
                    public_context=FrozenMap(
                        {
                            "card_name": BONEYARD_PARLEY_NAME,
                            "phase": "choose",
                            "opponent": opp,
                            "pile_1": pile_1,
                            "pile_2": pile_2,
                        }
                    ),
                ),
                continuation_effect=continuation,
            )

        raise SemanticChoiceError(f"Unknown Boneyard Parley phase: {phase!r}")

    def complete(
        self,
        continuation: Any,
        response: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoiceCompletion:
        if not isinstance(response, Mapping):
            raise SemanticChoiceError("Boneyard Parley response must be a mapping")
        controller = continuation.get("_actor") or continuation.get("player")
        if type(controller) is not str or not controller:
            raise SemanticChoiceError("Boneyard Parley continuation missing controller")
        phase = continuation.get("_phase")
        source_ref = str(continuation.get("_source_ref") or "")

        if phase == "target":
            legal_targets = tuple(continuation.get("_legal_targets") or ())
            chosen = _normalize_ref_list(
                response.get("targets"),
                set(legal_targets),
                field_name="targets",
            )
            if len(chosen) > BONEYARD_PARLEY_MAX_TARGETS:
                raise SemanticChoiceError(
                    f"Boneyard Parley can target at most {BONEYARD_PARLEY_MAX_TARGETS} creature cards"
                )
            if not chosen:
                return SemanticChoiceCompletion(intents=(), prepend_effects=())

            exile_intent = BoneyardParleyExileIntent(
                controller=controller,
                target_refs=chosen,
                source_ref=source_ref,
            )
            opponents = tuple(continuation.get("_opponents") or ())
            if len(opponents) == 1:
                opp = opponents[0]
                next_eff = FrozenMap(
                    {
                        **dict(continuation),
                        "player": opp,
                        "_actor": controller,
                        "_phase": "separate",
                        "_exiled_refs": chosen,
                        "_opponent": opp,
                    }
                )
            else:
                next_eff = FrozenMap(
                    {
                        **dict(continuation),
                        "player": controller,
                        "_actor": controller,
                        "_phase": "choose_opponent",
                        "_exiled_refs": chosen,
                    }
                )
            return SemanticChoiceCompletion(
                intents=(exile_intent,),
                prepend_effects=(next_eff,),
            )

        if phase == "choose_opponent":
            opponents = tuple(continuation.get("_opponents") or ())
            opp = response.get("opponent")
            if type(opp) is not str or opp not in opponents:
                raise SemanticChoiceError(
                    f"Invalid opponent {opp!r}; must be one of {opponents}"
                )
            next_eff = FrozenMap(
                {
                    **dict(continuation),
                    "player": opp,
                    "_actor": controller,
                    "_phase": "separate",
                    "_opponent": opp,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_eff,))

        if phase == "separate":
            exiled_refs = tuple(continuation.get("_exiled_refs") or ())
            legal_set = set(exiled_refs)
            pile_1 = _normalize_ref_list(
                response.get("pile_1"),
                legal_set,
                field_name="pile_1",
            )
            if "pile_2" in response and response["pile_2"] is not None:
                pile_2 = _normalize_ref_list(
                    response.get("pile_2"),
                    legal_set,
                    field_name="pile_2",
                )
                if set(pile_1) & set(pile_2):
                    raise SemanticChoiceError("Cards cannot be placed in both piles")
                if set(pile_1) | set(pile_2) != legal_set:
                    raise SemanticChoiceError("Every exiled card must be placed into a pile")
            else:
                pile_1_set = set(pile_1)
                pile_2 = tuple(ref for ref in exiled_refs if ref not in pile_1_set)
            next_eff = FrozenMap(
                {
                    **dict(continuation),
                    "player": controller,
                    "_actor": controller,
                    "_phase": "choose",
                    "_pile_1": pile_1,
                    "_pile_2": pile_2,
                }
            )
            return SemanticChoiceCompletion(intents=(), prepend_effects=(next_eff,))

        if phase == "choose":
            chosen_pile = response.get("chosen_pile")
            if type(chosen_pile) is not str or chosen_pile not in BONEYARD_PARLEY_PILE_CHOICES:
                raise SemanticChoiceError(
                    f"Invalid chosen_pile {chosen_pile!r}; must be one of {BONEYARD_PARLEY_PILE_CHOICES}"
                )
            intent = BoneyardParleyIntent(
                controller=controller,
                opponent=str(continuation.get("_opponent") or ""),
                pile_1=tuple(continuation.get("_pile_1") or ()),
                pile_2=tuple(continuation.get("_pile_2") or ()),
                chosen_pile=chosen_pile,
                source_ref=source_ref,
            )
            return SemanticChoiceCompletion(intents=(intent,), prepend_effects=())

        raise SemanticChoiceError(f"Unknown Boneyard Parley phase: {phase!r}")


P2_B4_31_CHOICE_HANDLERS = (
    BaneOfTheLivingMorphXChoiceHandler(),
    BaneOfTheLivingTriggerChoiceHandler(),
    BoneyardParleyChoiceHandler(),
)
