"""Stage B semantic choice handlers for P2 Batch 3 ``p2-sb-103``
(``p2-b3-43``).

1. ``ContractualSafeguardAddendumChoiceHandler`` — If cast during controller's
   main phase, puts a shield counter on a creature the controller controls.
   Auto-continues if not cast in own main phase, or if 0 or 1 creature is
   controlled. Presents ``ObjectChoice`` if 2+ creatures are controlled.

2. ``ContractualSafeguardSpreadChoiceHandler`` — Chooses a creature you control
   with at least one counter on it. Auto-continues if 0 or 1 qualifying
   creature exists. If the chosen creature has 1 counter kind, immediately
   emits ``ContractualSafeguardSpreadIntent``; if 2+ counter kinds, prepends
   ``CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP``.

3. ``ContractualSafeguardSpreadKindChoiceHandler`` — Presents a
   ``ScalarChoice`` over the counter kinds currently on the chosen creature,
   then emits ``ContractualSafeguardSpreadIntent``.

4. ``CrypticPursuitDiesChoiceHandler`` — Auto-continues when a face-down
   creature you control dies by emitting ``CrypticPursuitExileIntent`` if the
   trigger indicates a face-down creature died.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b3_43_runtime import (
    CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY,
    CONTRACTUAL_SAFEGUARD_ADDENDUM_HANDLER_ID,
    CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
    CONTRACTUAL_SAFEGUARD_NAME,
    CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,
    CONTRACTUAL_SAFEGUARD_SPREAD_HANDLER_ID,
    CONTRACTUAL_SAFEGUARD_SPREAD_KIND_HANDLER_ID,
    CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
    CONTRACTUAL_SAFEGUARD_SPREAD_OP,
    CRYPTIC_PURSUIT_DIES_CAPABILITY,
    CRYPTIC_PURSUIT_DIES_HANDLER_ID,
    CRYPTIC_PURSUIT_DIES_OP,
    CRYPTIC_PURSUIT_NAME,
    ContractualSafeguardShieldIntent,
    ContractualSafeguardSpreadIntent,
    CrypticPursuitExileIntent,
    is_creature_row,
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


def _creature_rows(query: Any, actor: str) -> tuple[Any, ...]:
    rows = query.objects(zones=("battlefield",), controller=actor)
    result = [
        row
        for row in rows
        if getattr(row, "controller", None) == actor and is_creature_row(row)
    ]
    return tuple(sorted(result, key=lambda r: str(r.ref)))


def _row_counter_kinds(row: Any) -> tuple[str, ...]:
    counters = getattr(row, "counters", None) or {}
    if not isinstance(counters, Mapping):
        return ()
    return tuple(
        sorted(
            str(kind)
            for kind, count in counters.items()
            if int(count or 0) > 0
        )
    )


def _creatures_with_counters(query: Any, actor: str) -> tuple[tuple[Any, tuple[str, ...]], ...]:
    out = []
    for row in _creature_rows(query, actor):
        kinds = _row_counter_kinds(row)
        if kinds:
            out.append((row, kinds))
    return tuple(out)


def _selected_object_ref(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
        else:
            val = response.get("selected") or response.get("objects") or response.get("refs")
    else:
        val = getattr(response, field_name, None) or getattr(response, "selected", None)
    if isinstance(val, (list, tuple)):
        if len(val) != 1:
            raise SemanticChoiceError("Expected exactly one selected object")
        val = val[0]
    if not isinstance(val, str) or not val:
        raise SemanticChoiceError("Selected object ref must be a non-empty string")
    return val


def _selected_scalar(response: Any, field_name: str) -> str:
    if isinstance(response, Mapping):
        if field_name in response:
            val = response[field_name]
        elif "value" in response:
            val = response["value"]
        else:
            val = response.get("choice")
    else:
        val = getattr(response, field_name, None) or getattr(response, "value", None)
    if not isinstance(val, str) or not val:
        raise SemanticChoiceError("Selected scalar choice must be a non-empty string")
    return val


# ---------------------------------------------------------------------------
# 1. Contractual Safeguard — Addendum
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardAddendumChoiceHandler:
    operation: str = CONTRACTUAL_SAFEGUARD_ADDENDUM_OP
    handler_id: str = CONTRACTUAL_SAFEGUARD_ADDENDUM_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.addendum_shield_counter"
    rule_references: tuple[str, ...] = ("122.1", "122.1c", "505.1")
    capability_dependencies: tuple[str, ...] = (CONTRACTUAL_SAFEGUARD_ADDENDUM_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "in_own_main_phase")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "contractual-safeguard-addendum"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard addendum version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        if not actor:
            raise SemanticChoiceError("Contractual Safeguard addendum requires an actor")
        source_ref = str(effect.get("_source_ref") or "")
        in_main = bool(effect.get("_in_own_main_phase", False))
        if not in_main:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="Contractual Safeguard addendum did not trigger (not cast during your main phase).",
                ),
            )
        rows = _creature_rows(context.query, actor)
        if not rows:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="No creature controlled for Contractual Safeguard shield counter.",
                ),
            )
        if len(rows) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(
                    ContractualSafeguardShieldIntent(
                        actor=actor,
                        target_ref=str(rows[0].ref),
                        source_ref=source_ref,
                        amount=1,
                    ),
                ),
                auto_continue=AutoContinue(
                    reason="Only one creature controlled; placing shield counter on it.",
                ),
            )
        candidates = tuple(str(r.ref) for r in rows)
        continuation = FrozenMap({
            "op": CONTRACTUAL_SAFEGUARD_ADDENDUM_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_candidates": candidates,
        })
        choice = ObjectChoice(
            field_name="creature",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            visibility="actor_private",
            controller_relation="you",
        )
        request = SemanticChoiceRequest(
            prompt=f"{CONTRACTUAL_SAFEGUARD_NAME}: Choose a creature you control to get a shield counter.",
            choice=choice,
            public_context=FrozenMap({
                "card_name": CONTRACTUAL_SAFEGUARD_NAME,
                "in_own_main_phase": True,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        if continuation.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard addendum continuation version is invalid")
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        candidates = tuple(str(c) for c in (continuation.get("_candidates") or ()))
        selected = _selected_object_ref(response, "creature")
        if selected not in candidates:
            raise SemanticChoiceError(f"Selected creature {selected!r} is not a valid candidate")
        current_refs = {str(r.ref) for r in _creature_rows(query, actor)}
        if selected not in current_refs:
            raise SemanticChoiceError(f"Selected creature {selected!r} is no longer controlled")
        return SemanticChoiceCompletion(
            intents=(
                ContractualSafeguardShieldIntent(
                    actor=actor,
                    target_ref=selected,
                    source_ref=source_ref,
                    amount=1,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 2. Contractual Safeguard — Choose creature with counter
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardSpreadChoiceHandler:
    operation: str = CONTRACTUAL_SAFEGUARD_SPREAD_OP
    handler_id: str = CONTRACTUAL_SAFEGUARD_SPREAD_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.spread_counter_kind"
    rule_references: tuple[str, ...] = ("122.1", "608.2d")
    capability_dependencies: tuple[str, ...] = (CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_candidates",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "contractual-safeguard-spread"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        if not actor:
            raise SemanticChoiceError("Contractual Safeguard spread requires an actor")
        source_ref = str(effect.get("_source_ref") or "")
        with_counters = _creatures_with_counters(context.query, actor)
        if not with_counters:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="No creature you control has any counters.",
                ),
            )
        if len(with_counters) == 1:
            row, kinds = with_counters[0]
            if len(kinds) == 1:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap({
                        "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
                        "p2_b3_43_version": 1,
                    }),
                    preparation_intents=(
                        ContractualSafeguardSpreadIntent(
                            actor=actor,
                            source_creature_ref=str(row.ref),
                            counter_kind=kinds[0],
                            source_ref=source_ref,
                        ),
                    ),
                    auto_continue=AutoContinue(
                        reason=f"Only one creature with counters ({kinds[0]}); spreading to each other creature.",
                    ),
                )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="One creature with multiple counter kinds; choosing counter kind.",
                    prepend_effects=(
                        FrozenMap({
                            "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                            "p2_b3_43_version": 1,
                            "_actor": actor,
                            "_source_ref": source_ref,
                            "_source_creature_ref": str(row.ref),
                            "_counter_kinds": kinds,
                        }),
                    ),
                ),
            )
        candidates = tuple(str(row.ref) for row, _ in with_counters)
        continuation = FrozenMap({
            "op": CONTRACTUAL_SAFEGUARD_SPREAD_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_candidates": candidates,
        })
        choice = ObjectChoice(
            field_name="creature",
            legal_refs=candidates,
            zones=("battlefield",),
            minimum=1,
            maximum=1,
            visibility="actor_private",
            controller_relation="you",
        )
        request = SemanticChoiceRequest(
            prompt=f"{CONTRACTUAL_SAFEGUARD_NAME}: Choose a creature you control with a counter on it.",
            choice=choice,
            public_context=FrozenMap({"card_name": CONTRACTUAL_SAFEGUARD_NAME}),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        if continuation.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread continuation version is invalid")
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        candidates = tuple(str(c) for c in (continuation.get("_candidates") or ()))
        selected = _selected_object_ref(response, "creature")
        if selected not in candidates:
            raise SemanticChoiceError(f"Selected creature {selected!r} is not a valid candidate")
        matching = [
            (row, kinds)
            for row, kinds in _creatures_with_counters(query, actor)
            if str(row.ref) == selected
        ]
        if not matching:
            raise SemanticChoiceError(f"Selected creature {selected!r} no longer has counters")
        _row, kinds = matching[0]
        if len(kinds) == 1:
            return SemanticChoiceCompletion(
                intents=(
                    ContractualSafeguardSpreadIntent(
                        actor=actor,
                        source_creature_ref=selected,
                        counter_kind=kinds[0],
                        source_ref=source_ref,
                    ),
                )
            )
        return SemanticChoiceCompletion(
            intents=(),
            prepend_effects=(
                FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                    "p2_b3_43_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_source_creature_ref": selected,
                    "_counter_kinds": kinds,
                }),
            ),
        )


# ---------------------------------------------------------------------------
# 3. Contractual Safeguard — Choose counter kind on chosen creature
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class ContractualSafeguardSpreadKindChoiceHandler:
    operation: str = CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP
    handler_id: str = CONTRACTUAL_SAFEGUARD_SPREAD_KIND_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.spread_counter_kind_select"
    rule_references: tuple[str, ...] = ("122.1", "608.2d")
    capability_dependencies: tuple[str, ...] = (CONTRACTUAL_SAFEGUARD_SPREAD_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_source_creature_ref",
        "_counter_kinds",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_creature_ref")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "contractual-safeguard-spread-kind"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread kind version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        source_creature_ref = str(effect.get("_source_creature_ref") or "")
        kinds = tuple(str(k) for k in (effect.get("_counter_kinds") or ()))
        if not kinds:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(reason="No counter kinds available on chosen creature."),
            )
        if len(kinds) == 1:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(
                    ContractualSafeguardSpreadIntent(
                        actor=actor,
                        source_creature_ref=source_creature_ref,
                        counter_kind=kinds[0],
                        source_ref=source_ref,
                    ),
                ),
                auto_continue=AutoContinue(reason=f"Only one counter kind ({kinds[0]}); spreading."),
            )
        continuation = FrozenMap({
            "op": CONTRACTUAL_SAFEGUARD_SPREAD_KIND_OP,
            "p2_b3_43_version": 1,
            "_actor": actor,
            "_source_ref": source_ref,
            "_source_creature_ref": source_creature_ref,
            "_counter_kinds": kinds,
        })
        choice = ScalarChoice(
            field_name="counter_kind",
            legal_values=kinds,
        )
        request = SemanticChoiceRequest(
            prompt=f"{CONTRACTUAL_SAFEGUARD_NAME}: Choose a kind of counter to put on each other creature you control.",
            choice=choice,
            public_context=FrozenMap({
                "card_name": CONTRACTUAL_SAFEGUARD_NAME,
                "source_creature_ref": source_creature_ref,
            }),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=continuation,
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        if continuation.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Contractual Safeguard spread kind continuation version is invalid")
        actor = str(continuation.get("_actor") or "")
        source_ref = str(continuation.get("_source_ref") or "")
        source_creature_ref = str(continuation.get("_source_creature_ref") or "")
        kinds = tuple(str(k) for k in (continuation.get("_counter_kinds") or ()))
        selected = _selected_scalar(response, "counter_kind")
        if selected not in kinds:
            raise SemanticChoiceError(f"Counter kind {selected!r} is not on the chosen creature")
        return SemanticChoiceCompletion(
            intents=(
                ContractualSafeguardSpreadIntent(
                    actor=actor,
                    source_creature_ref=source_creature_ref,
                    counter_kind=selected,
                    source_ref=source_ref,
                ),
            )
        )


# ---------------------------------------------------------------------------
# 4. Cryptic Pursuit — Face-down creature dies trigger
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class CrypticPursuitDiesChoiceHandler:
    operation: str = CRYPTIC_PURSUIT_DIES_OP
    handler_id: str = CRYPTIC_PURSUIT_DIES_HANDLER_ID
    schema_version: int = 1
    family: str = "trigger.dies_face_down_exile_cast"
    rule_references: tuple[str, ...] = ("400.7", "603.6c", "700.4", "708.1")
    capability_dependencies: tuple[str, ...] = (CRYPTIC_PURSUIT_DIES_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b3_43_version",
        "_actor",
        "_source_ref",
        "_died_card_ref",
        "_died_card_owner",
        "_died_logical_object_id",
        "_was_face_down",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name",)
    mutation_path: tuple[str, ...] = ("move_card", "annotations")
    replay_fixture: str = "cryptic-pursuit-dies"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_103",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b3_43_version") != 1:
            raise SemanticChoiceError("Cryptic Pursuit dies effect version is invalid")
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        died_card_ref = str(effect.get("_died_card_ref") or "")
        died_card_owner = str(effect.get("_died_card_owner") or actor)
        died_logical_id = str(effect.get("_died_logical_object_id") or "")
        was_face_down = bool(effect.get("_was_face_down", True))
        if not was_face_down or not died_card_ref:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap({
                    "op": CRYPTIC_PURSUIT_DIES_OP,
                    "p2_b3_43_version": 1,
                }),
                preparation_intents=(),
                auto_continue=AutoContinue(
                    reason="Cryptic Pursuit trigger skipped (not a face-down creature or missing ref).",
                ),
            )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap({
                "op": CRYPTIC_PURSUIT_DIES_OP,
                "p2_b3_43_version": 1,
            }),
            preparation_intents=(
                CrypticPursuitExileIntent(
                    actor=actor,
                    died_card_ref=died_card_ref,
                    died_card_owner=died_card_owner,
                    died_logical_object_id=died_logical_id,
                    source_ref=source_ref,
                ),
            ),
            auto_continue=AutoContinue(
                reason=f"{CRYPTIC_PURSUIT_NAME}: checking whether died face-down card is an instant or sorcery.",
            ),
        )

    def complete(
        self,
        continuation: Mapping[str, Any],
        response: Any,
        query: Any,
    ) -> SemanticChoiceCompletion:
        raise SemanticChoiceError("Cryptic Pursuit dies trigger auto-continues and expects no response")


P2_B3_43_CHOICE_HANDLERS = (
    ContractualSafeguardAddendumChoiceHandler(),
    ContractualSafeguardSpreadChoiceHandler(),
    ContractualSafeguardSpreadKindChoiceHandler(),
    CrypticPursuitDiesChoiceHandler(),
)

__all__ = [
    "ContractualSafeguardAddendumChoiceHandler",
    "ContractualSafeguardSpreadChoiceHandler",
    "ContractualSafeguardSpreadKindChoiceHandler",
    "CrypticPursuitDiesChoiceHandler",
    "P2_B3_43_CHOICE_HANDLERS",
]
