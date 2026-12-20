"""Consolidated P2 Stage B choices module: tokens_counters_01_choices.

Bundles: p2_b4_06_choices, p2_b4_52_choices
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.tokens_counters_urge_biogenic_runtime import (
    BIOGENIC_DIST_FIRST_1_SECOND_2,
    BIOGENIC_DIST_FIRST_2_SECOND_1,
    BIOGENIC_DIST_OPTIONS,
    BIOGENIC_TOTAL_COUNTERS,
    BIOGENIC_UPGRADE_CAPABILITY,
    BIOGENIC_UPGRADE_DIST_HANDLER_ID,
    BIOGENIC_UPGRADE_DIST_OP,
    BIOGENIC_UPGRADE_HANDLER_ID,
    BIOGENIC_UPGRADE_NAME,
    BIOGENIC_UPGRADE_OP,
    URGE_TO_FEED_CAPABILITY,
    URGE_TO_FEED_HANDLER_ID,
    URGE_TO_FEED_NAME,
    URGE_TO_FEED_OP,
    URGE_TO_FEED_TAP_HANDLER_ID,
    URGE_TO_FEED_TAP_OP,
    BiogenicUpgradeIntent,
    UrgeToFeedIntent,
    battlefield_creature_refs,
    untapped_controlled_vampire_refs,
    validate_biogenic_distribution,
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
from ..semantic_runtime.tokens_counters_07_runtime import (
    MARATH_ACT_CAPABILITY,
    MARATH_ACT_HANDLER_ID,
    MARATH_ACT_OP,
    MARATH_ETB_CAPABILITY,
    MARATH_ETB_HANDLER_ID,
    MARATH_ETB_OP,
    MARATH_MODES,
    MARATH_NAME,
    MAYAEL_CAPABILITY,
    MAYAEL_HANDLER_ID,
    MAYAEL_NAME,
    MAYAEL_OP,
    MarathActivatedIntent,
    MarathEtbCountersIntent,
    MayaelActivatedIntent,
    _card_by_ref,
    _current_turn_sequence,
    legal_any_targets_for_marath,
    legal_creatures_for_marath,
    mayael_top_five_and_eligible,
)


# === p2_b4_06_choices ===
def _normalize_ref_list(raw: Any, field_label: str) -> tuple[str, ...]:
    if raw is None:
        return ()
    if isinstance(raw, str):
        return (raw,) if raw else ()
    if isinstance(raw, (list, tuple)):
        out: list[str] = []
        for item in raw:
            if type(item) is not str or not item:
                raise SemanticChoiceError(f"{field_label} entries must be non-empty strings")
            out.append(item)
        return tuple(out)
    raise SemanticChoiceError(f"{field_label} must be a list/tuple of refs")


def _parse_distribution_input(
    raw_dist: Any, target_refs: tuple[str, ...]
) -> tuple[tuple[str, int], ...] | None:
    if raw_dist is None:
        return None
    if isinstance(raw_dist, Mapping):
        pairs = tuple((str(k), int(v)) for k, v in raw_dist.items())
    elif isinstance(raw_dist, (list, tuple)):
        if len(raw_dist) != len(target_refs):
            raise SemanticChoiceError(
                "Biogenic Upgrade distribution length must match chosen targets"
            )
        if all(isinstance(el, (list, tuple)) and len(el) == 2 for el in raw_dist):
            pairs = tuple((str(el[0]), int(el[1])) for el in raw_dist)
        else:
            pairs = tuple((ref, int(amt)) for ref, amt in zip(target_refs, raw_dist))
    else:
        raise SemanticChoiceError("Invalid Biogenic Upgrade distribution format")

    try:
        return validate_biogenic_distribution(target_refs, pairs)
    except Exception as exc:
        raise SemanticChoiceError(str(exc)) from exc


# ---------------------------------------------------------------------------
# 1. Urge to Feed — target selection step
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UrgeToFeedChoiceHandler:
    operation: str = URGE_TO_FEED_OP
    handler_id: str = URGE_TO_FEED_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.targeted_pt_and_optional_tap_counters"
    rule_references: tuple[str, ...] = ("122.1a", "608.2b", "613.4c", "701.21a")
    capability_dependencies: tuple[str, ...] = (URGE_TO_FEED_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_06_version",
        "_actor",
        "_source_ref",
        "_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "legal_creatures")
    mutation_path: tuple[str, ...] = ("continuous_effects", "tapped", "counters")
    replay_fixture: str = "urge-to-feed"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_126",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_06_version") != 1:
            raise SemanticChoiceError("Urge to Feed effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Urge to Feed requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Urge to Feed requires a valid source_ref")

        legal_creatures = battlefield_creature_refs(context)
        bound_target = effect.get("_target_ref")
        if isinstance(bound_target, str) and bound_target:
            if bound_target not in legal_creatures:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    preparation_intents=(
                        UrgeToFeedIntent(
                            actor=actor,
                            source_ref=source_ref,
                            target_ref=bound_target,
                            vampire_refs=(),
                        ),
                    ),
                    auto_continue=AutoContinue(reason="urge_to_feed_illegal_target"),
                )
            next_effect = FrozenMap(
                {
                    "op": URGE_TO_FEED_TAP_OP,
                    "p2_b4_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_target_ref": bound_target,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="urge_to_feed_target_bound",
                    prepend_effects=(next_effect,),
                ),
            )

        if not legal_creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="urge_to_feed_no_legal_creatures"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_creatures": legal_creatures,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=f"{URGE_TO_FEED_NAME}: Choose target creature to get -3/-3 until end of turn.",
                choice=ObjectChoice(
                    field_name="target_ref",
                    legal_refs=legal_creatures,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=1,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": URGE_TO_FEED_NAME,
                        "source_ref": source_ref,
                        "legal_creatures": legal_creatures,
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
        if "target_ref" not in response:
            raise SemanticChoiceError("Urge to Feed requires a 'target_ref' choice")
        refs = _normalize_ref_list(response["target_ref"], "target_ref")
        if len(refs) != 1:
            raise SemanticChoiceError("Urge to Feed requires choosing exactly one target creature")
        chosen_target = refs[0]
        legal = tuple(continuation.get("_legal_creatures", ()))
        if chosen_target not in legal:
            raise SemanticChoiceError(
                f"Target {chosen_target!r} is not a legal creature for {URGE_TO_FEED_NAME}"
            )
        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        next_effect = FrozenMap(
            {
                "op": URGE_TO_FEED_TAP_OP,
                "p2_b4_06_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_target_ref": chosen_target,
            }
        )
        return SemanticChoiceCompletion(
            prepend_effects=(next_effect,),
        )


# ---------------------------------------------------------------------------
# 2. Urge to Feed — optional tap Vampires step
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class UrgeToFeedTapVampiresChoiceHandler:
    operation: str = URGE_TO_FEED_TAP_OP
    handler_id: str = URGE_TO_FEED_TAP_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.optional_tap_vampires_counters"
    rule_references: tuple[str, ...] = ("122.1a", "608.2b", "701.21a")
    capability_dependencies: tuple[str, ...] = (URGE_TO_FEED_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_06_version",
        "_actor",
        "_source_ref",
        "_target_ref",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "target_ref",
        "legal_vampires",
    )
    mutation_path: tuple[str, ...] = ("continuous_effects", "tapped", "counters")
    replay_fixture: str = "urge-to-feed-tap-vampires"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_126",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_06_version") != 1:
            raise SemanticChoiceError("Urge to Feed tap-vampires effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Urge to Feed tap-vampires requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Urge to Feed tap-vampires requires a valid source_ref")
        target_ref = effect.get("_target_ref")
        if type(target_ref) is not str or not target_ref:
            raise SemanticChoiceError("Urge to Feed tap-vampires requires a valid target_ref")

        legal_vampires = untapped_controlled_vampire_refs(context, actor)
        if not legal_vampires:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                preparation_intents=(
                    UrgeToFeedIntent(
                        actor=actor,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        vampire_refs=(),
                    ),
                ),
                auto_continue=AutoContinue(reason="urge_to_feed_no_untapped_vampires"),
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_target_ref": target_ref,
                "_legal_vampires": legal_vampires,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{URGE_TO_FEED_NAME}: You may tap any number of untapped Vampire "
                    "creatures you control to put a +1/+1 counter on each."
                ),
                choice=ObjectChoice(
                    field_name="vampire_refs",
                    legal_refs=legal_vampires,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=0,
                    maximum=len(legal_vampires),
                ),
                public_context=FrozenMap(
                    {
                        "card_name": URGE_TO_FEED_NAME,
                        "source_ref": source_ref,
                        "target_ref": target_ref,
                        "legal_vampires": legal_vampires,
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
        raw_vamps = response.get("vampire_refs", ())
        chosen_refs = _normalize_ref_list(raw_vamps, "vampire_refs")
        if len(set(chosen_refs)) != len(chosen_refs):
            raise SemanticChoiceError("Urge to Feed vampire_refs must be distinct")
        legal = tuple(continuation.get("_legal_vampires", ()))
        for ref in chosen_refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Vampire {ref!r} is not an untapped Vampire you control for {URGE_TO_FEED_NAME}"
                )
        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        target_ref = str(continuation["_target_ref"])
        intent = UrgeToFeedIntent(
            actor=actor,
            source_ref=source_ref,
            target_ref=target_ref,
            vampire_refs=chosen_refs,
        )
        return SemanticChoiceCompletion(
            intents=(intent,),
        )


# ---------------------------------------------------------------------------
# 3. Biogenic Upgrade — target & distribution selection step
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BiogenicUpgradeChoiceHandler:
    operation: str = BIOGENIC_UPGRADE_OP
    handler_id: str = BIOGENIC_UPGRADE_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.distribute_and_double_counters"
    rule_references: tuple[str, ...] = ("122.1a", "601.2d", "608.2b", "701.9e")
    capability_dependencies: tuple[str, ...] = (BIOGENIC_UPGRADE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_06_version",
        "_actor",
        "_source_ref",
        "_target_refs",
        "_distribution",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "legal_creatures",
        "total_counters",
    )
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "biogenic-upgrade"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_126",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_06_version") != 1:
            raise SemanticChoiceError("Biogenic Upgrade effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Biogenic Upgrade requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Biogenic Upgrade requires a valid source_ref")

        raw_bound_targets = effect.get("_target_refs")
        if raw_bound_targets:
            target_refs = _normalize_ref_list(raw_bound_targets, "_target_refs")
            if not (1 <= len(target_refs) <= 3) or len(set(target_refs)) != len(target_refs):
                raise SemanticChoiceError(
                    "Biogenic Upgrade requires 1, 2, or 3 distinct target creatures"
                )
            raw_dist = effect.get("_distribution")
            if raw_dist is not None:
                distribution = _parse_distribution_input(raw_dist, target_refs)
                assert distribution is not None
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    preparation_intents=(
                        BiogenicUpgradeIntent(
                            actor=actor,
                            source_ref=source_ref,
                            distribution=distribution,
                        ),
                    ),
                    auto_continue=AutoContinue(reason="biogenic_upgrade_bound_distribution"),
                )
            if len(target_refs) == 1:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    preparation_intents=(
                        BiogenicUpgradeIntent(
                            actor=actor,
                            source_ref=source_ref,
                            distribution=((target_refs[0], 3),),
                        ),
                    ),
                    auto_continue=AutoContinue(reason="biogenic_upgrade_single_target"),
                )
            if len(target_refs) == 3:
                return SemanticChoicePreparation(
                    request=None,
                    continuation_effect=FrozenMap(effect),
                    preparation_intents=(
                        BiogenicUpgradeIntent(
                            actor=actor,
                            source_ref=source_ref,
                            distribution=((target_refs[0], 1), (target_refs[1], 1), (target_refs[2], 1)),
                        ),
                    ),
                    auto_continue=AutoContinue(reason="biogenic_upgrade_three_targets"),
                )
            next_effect = FrozenMap(
                {
                    "op": BIOGENIC_UPGRADE_DIST_OP,
                    "p2_b4_06_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "_target_refs": target_refs,
                }
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(
                    reason="biogenic_upgrade_choose_two_target_split",
                    prepend_effects=(next_effect,),
                ),
            )

        legal_creatures = battlefield_creature_refs(context)
        if not legal_creatures:
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(effect),
                auto_continue=AutoContinue(reason="biogenic_upgrade_no_legal_creatures"),
            )

        max_targets = min(3, len(legal_creatures))
        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_legal_creatures": legal_creatures,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{BIOGENIC_UPGRADE_NAME}: Choose 1, 2, or 3 target creatures "
                    "to receive and double +1/+1 counters."
                ),
                choice=ObjectChoice(
                    field_name="target_refs",
                    legal_refs=legal_creatures,
                    zones=("battlefield",),
                    visibility="public",
                    minimum=1,
                    maximum=max_targets,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BIOGENIC_UPGRADE_NAME,
                        "source_ref": source_ref,
                        "legal_creatures": legal_creatures,
                        "total_counters": BIOGENIC_TOTAL_COUNTERS,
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
        if "target_refs" not in response:
            raise SemanticChoiceError("Biogenic Upgrade requires a 'target_refs' choice")
        target_refs = _normalize_ref_list(response["target_refs"], "target_refs")
        if not (1 <= len(target_refs) <= 3):
            raise SemanticChoiceError("Biogenic Upgrade requires 1, 2, or 3 target creatures")
        if len(set(target_refs)) != len(target_refs):
            raise SemanticChoiceError("Biogenic Upgrade targets must be distinct")
        legal = tuple(continuation.get("_legal_creatures", ()))
        for ref in target_refs:
            if ref not in legal:
                raise SemanticChoiceError(
                    f"Target {ref!r} is not a legal creature for {BIOGENIC_UPGRADE_NAME}"
                )

        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])

        if "distribution" in response and response["distribution"] is not None:
            distribution = _parse_distribution_input(response["distribution"], target_refs)
            assert distribution is not None
            return SemanticChoiceCompletion(
                intents=(
                    BiogenicUpgradeIntent(
                        actor=actor,
                        source_ref=source_ref,
                        distribution=distribution,
                    ),
                ),
            )

        if len(target_refs) == 1:
            distribution = ((target_refs[0], 3),)
            return SemanticChoiceCompletion(
                intents=(
                    BiogenicUpgradeIntent(
                        actor=actor,
                        source_ref=source_ref,
                        distribution=distribution,
                    ),
                ),
            )
        if len(target_refs) == 3:
            distribution = (
                (target_refs[0], 1),
                (target_refs[1], 1),
                (target_refs[2], 1),
            )
            return SemanticChoiceCompletion(
                intents=(
                    BiogenicUpgradeIntent(
                        actor=actor,
                        source_ref=source_ref,
                        distribution=distribution,
                    ),
                ),
            )

        next_effect = FrozenMap(
            {
                "op": BIOGENIC_UPGRADE_DIST_OP,
                "p2_b4_06_version": 1,
                "_actor": actor,
                "_source_ref": source_ref,
                "_target_refs": target_refs,
            }
        )
        return SemanticChoiceCompletion(
            prepend_effects=(next_effect,),
        )


# ---------------------------------------------------------------------------
# 4. Biogenic Upgrade — 2-target counter split step
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class BiogenicUpgradeDistributionChoiceHandler:
    operation: str = BIOGENIC_UPGRADE_DIST_OP
    handler_id: str = BIOGENIC_UPGRADE_DIST_HANDLER_ID
    schema_version: int = 1
    family: str = "spell.distribute_counters_split"
    rule_references: tuple[str, ...] = ("122.1a", "601.2d", "701.9e")
    capability_dependencies: tuple[str, ...] = (BIOGENIC_UPGRADE_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_06_version",
        "_actor",
        "_source_ref",
        "_target_refs",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = ("card_name", "source_ref", "target_refs", "options")
    mutation_path: tuple[str, ...] = ("counters",)
    replay_fixture: str = "biogenic-upgrade-distribute"
    test_modules: tuple[str, ...] = ("tests.test_p2_sb_126",)

    def prepare(self, effect: Mapping[str, Any], context: Any) -> SemanticChoicePreparation:
        if effect.get("p2_b4_06_version") != 1:
            raise SemanticChoiceError("Biogenic Upgrade distribution effect version is invalid")
        actor = effect.get("_actor") or getattr(context, "actor", None)
        if type(actor) is not str or not actor:
            raise SemanticChoiceError("Biogenic Upgrade distribution requires a valid actor")
        source_ref = effect.get("_source_ref")
        if type(source_ref) is not str or not source_ref:
            raise SemanticChoiceError("Biogenic Upgrade distribution requires a valid source_ref")
        target_refs = _normalize_ref_list(effect.get("_target_refs"), "_target_refs")
        if len(target_refs) != 2:
            raise SemanticChoiceError(
                "Biogenic Upgrade distribution step requires exactly 2 targets"
            )

        continuation = FrozenMap(
            {
                **dict(effect),
                "_actor": actor,
                "_source_ref": source_ref,
                "_target_refs": target_refs,
            }
        )
        return SemanticChoicePreparation(
            request=SemanticChoiceRequest(
                prompt=(
                    f"{BIOGENIC_UPGRADE_NAME}: Choose how to distribute three +1/+1 counters "
                    f"between {target_refs[0]} and {target_refs[1]}."
                ),
                choice=ScalarChoice(
                    field_name="split",
                    legal_values=BIOGENIC_DIST_OPTIONS,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": BIOGENIC_UPGRADE_NAME,
                        "source_ref": source_ref,
                        "target_refs": target_refs,
                        "options": BIOGENIC_DIST_OPTIONS,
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
        target_refs = _normalize_ref_list(continuation.get("_target_refs"), "_target_refs")
        if len(target_refs) != 2:
            raise SemanticChoiceError("Biogenic Upgrade distribution continuation invalid")
        split = response.get("split")
        if split == BIOGENIC_DIST_FIRST_2_SECOND_1:
            distribution = ((target_refs[0], 2), (target_refs[1], 1))
        elif split == BIOGENIC_DIST_FIRST_1_SECOND_2:
            distribution = ((target_refs[0], 1), (target_refs[1], 2))
        else:
            raise SemanticChoiceError(
                f"Biogenic Upgrade split must be one of {BIOGENIC_DIST_OPTIONS!r}"
            )
        actor = str(continuation["_actor"])
        source_ref = str(continuation["_source_ref"])
        return SemanticChoiceCompletion(
            intents=(
                BiogenicUpgradeIntent(
                    actor=actor,
                    source_ref=source_ref,
                    distribution=distribution,
                ),
            ),
        )


P2_B4_06_CHOICE_HANDLERS: tuple[Any, ...] = (
    UrgeToFeedChoiceHandler(),
    UrgeToFeedTapVampiresChoiceHandler(),
    BiogenicUpgradeChoiceHandler(),
    BiogenicUpgradeDistributionChoiceHandler(),
)


# === p2_b4_52_choices ===
def _extract_optional_ref(response: Any, field_name: str) -> str | None:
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
        for key in (
            field_name,
            "selected_refs",
            "target_refs",
            "refs",
            "target_ref",
            "chosen_ref",
            "object_ref",
            "selected_ref",
        ):
            if key in response:
                return _extract_optional_ref(response[key], field_name)
        return None
    raise SemanticChoiceError(f"Unsupported choice response: {type(response).__name__}")


def _extract_mode(response: Any) -> str:
    if isinstance(response, str):
        mode = response.strip().lower()
        if mode in MARATH_MODES:
            return mode
        raise SemanticChoiceError(f"Illegal {MARATH_NAME} mode: {response!r}")
    if isinstance(response, Mapping):
        for key in ("mode", "value", "choice"):
            if key in response and response[key] is not None:
                return _extract_mode(response[key])
    raise SemanticChoiceError(f"Unsupported mode response: {type(response).__name__}")


def _extract_bottom_order(response: Any) -> tuple[str, ...]:
    if isinstance(response, Mapping):
        raw = response.get("bottom_order")
        if isinstance(raw, (list, tuple)):
            return tuple(str(x) for x in raw if x)
    return ()


def _resolve_mana_spent(effect: Mapping[str, Any], context: Any, source_ref: str) -> int:
    if "mana_spent" in effect and effect["mana_spent"] is not None:
        return max(0, int(effect["mana_spent"]))
    card = _card_by_ref(context, source_ref)
    if card is not None:
        anns = getattr(card, "annotations", None)
        if isinstance(anns, Mapping):
            for key in ("mana_spent_to_cast", "total_mana_spent", "mana_spent"):
                if key in anns and anns[key] is not None:
                    return max(0, int(anns[key]))
    return 0


# ---------------------------------------------------------------------------
# 1. Marath, Will of the Wild — ETB counters equal to mana spent to cast it
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarathEtbCountersChoiceHandler:
    operation: str = MARATH_ETB_OP
    handler_id: str = MARATH_ETB_HANDLER_ID
    schema_version: int = 1
    family: str = "static.etb.counters_equal_mana_spent"
    rule_references: tuple[str, ...] = (
        "107.3",
        "122.6",
        "601.2f",
        "614.1c",
    )
    capability_dependencies: tuple[str, ...] = (MARATH_ETB_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_52_version",
        "_actor",
        "_source_ref",
        "mana_spent",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mana_spent",
    )
    mutation_path: tuple[str, ...] = ("state.cards.counters", "players.stats")
    replay_fixture: str = "marath_etb_counters_mana_spent"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (ETB)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context, source_ref)
        turn_seq = _current_turn_sequence(context)
        intent = MarathEtbCountersIntent(
            actor=actor,
            source_ref=source_ref,
            mana_spent=mana_spent,
            turn_sequence=turn_seq,
        )
        return SemanticChoicePreparation(
            request=None,
            continuation_effect=FrozenMap(
                {
                    "op": MARATH_ETB_OP,
                    "p2_b4_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mana_spent": mana_spent,
                }
            ),
            preparation_intents=(intent,),
            auto_continue=AutoContinue(
                reason="deterministic_etb_counters",
                prepend_effects=(),
            ),
        )

    def complete(
        self,
        effect: Mapping[str, Any],
        response: Any,
        context: Any,
    ) -> SemanticChoiceCompletion:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (ETB)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        mana_spent = _resolve_mana_spent(effect, context, source_ref)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                MarathEtbCountersIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mana_spent=mana_spent,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 2. Marath, Will of the Wild — {X}, Remove X +1/+1 counters modal ability
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MarathActivatedChoiceHandler:
    operation: str = MARATH_ACT_OP
    handler_id: str = MARATH_ACT_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.remove_x_counters_modal"
    rule_references: tuple[str, ...] = (
        "107.3",
        "111.1",
        "120.3",
        "122.1a",
        "602.2",
        "700.2",
    )
    capability_dependencies: tuple[str, ...] = (MARATH_ACT_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_52_version",
        "_actor",
        "_source_ref",
        "mode",
        "x_value",
        "target_ref",
        "cost_already_paid",
        "pay_mana_from_pool",
    )
    private_data: tuple[str, ...] = ()
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "mode",
        "x_value",
        "legal_modes",
        "legal_refs",
    )
    mutation_path: tuple[str, ...] = (
        "state.cards.counters",
        "state.cards.marked_damage",
        "players.life",
        "players.mana_pool",
        "players.zones.battlefield",
        "players.stats",
    )
    replay_fixture: str = "marath_activated_modal_x"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (activated)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = int(effect.get("x_value", 0) or 0)
        if x_value < 1:
            raise SemanticChoiceError(f"{MARATH_NAME}: X can't be 0")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        turn_seq = _current_turn_sequence(context)

        raw_mode = effect.get("mode")
        if raw_mode is None:
            request = SemanticChoiceRequest(
                prompt=f"Choose a mode for {MARATH_NAME} (X={x_value}).",
                choice=ScalarChoice(
                    field_name="mode",
                    legal_values=MARATH_MODES,
                ),
                public_context=FrozenMap(
                    {
                        "card_name": MARATH_NAME,
                        "source_ref": source_ref,
                        "controller": actor,
                        "x_value": x_value,
                        "legal_modes": MARATH_MODES,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                continuation_effect=FrozenMap(
                    {
                        "op": MARATH_ACT_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "x_value": x_value,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                auto_continue=None,
            )

        mode = _extract_mode(raw_mode)
        if mode == "token":
            intent = MarathActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                x_value=x_value,
                target_ref=None,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MARATH_ACT_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "x_value": x_value,
                        "target_ref": None,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="token_mode_no_target",
                    prepend_effects=(),
                ),
            )

        legal = (
            legal_creatures_for_marath(context)
            if mode == "counters"
            else legal_any_targets_for_marath(context)
        )
        if "target_ref" in effect and effect.get("target_ref"):
            target_ref = str(effect["target_ref"])
            if target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {MARATH_NAME} ({mode}): {target_ref}"
                )
            intent = MarathActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                mode=mode,
                x_value=x_value,
                target_ref=target_ref,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MARATH_ACT_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "mode": mode,
                        "x_value": x_value,
                        "target_ref": target_ref,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_target",
                    prepend_effects=(),
                ),
            )

        prompt = (
            f"Choose target creature to put {x_value} +1/+1 counter(s) on ({MARATH_NAME})."
            if mode == "counters"
            else f"Choose any target for {MARATH_NAME} to deal {x_value} damage to."
        )
        request = SemanticChoiceRequest(
            prompt=prompt,
            choice=ObjectChoice(
                field_name="target_ref",
                legal_refs=legal,
                zones=("battlefield",) if mode == "counters" else ("battlefield", "players"),
                minimum=1,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MARATH_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "mode": mode,
                    "x_value": x_value,
                    "legal_refs": legal,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MARATH_ACT_OP,
                    "p2_b4_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "mode": mode,
                    "x_value": x_value,
                    "cost_already_paid": cost_already_paid,
                    "pay_mana_from_pool": pay_mana_from_pool,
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
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MARATH_NAME} (activated)"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        x_value = int(effect.get("x_value", 0) or 0)
        if x_value < 1:
            raise SemanticChoiceError(f"{MARATH_NAME}: X can't be 0")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        turn_seq = _current_turn_sequence(context)

        if effect.get("mode") is None:
            mode = _extract_mode(response)
            target_ref = _extract_optional_ref(response, "target_ref") if mode != "token" else None
            if mode != "token" and target_ref is None:
                return SemanticChoiceCompletion(
                    intents=(),
                    prepend_effects=(
                        FrozenMap(
                            {
                                "op": MARATH_ACT_OP,
                                "p2_b4_52_version": 1,
                                "_actor": actor,
                                "_source_ref": source_ref,
                                "mode": mode,
                                "x_value": x_value,
                                "cost_already_paid": cost_already_paid,
                                "pay_mana_from_pool": pay_mana_from_pool,
                            }
                        ),
                    ),
                )
        else:
            mode = _extract_mode(effect["mode"])
            target_ref = _extract_optional_ref(response, "target_ref") if mode != "token" else None

        if mode != "token":
            legal = (
                legal_creatures_for_marath(context)
                if mode == "counters"
                else legal_any_targets_for_marath(context)
            )
            if target_ref is None or target_ref not in legal:
                raise SemanticChoiceError(
                    f"Illegal target for {MARATH_NAME} ({mode}): {target_ref}"
                )

        return SemanticChoiceCompletion(
            intents=(
                MarathActivatedIntent(
                    actor=actor,
                    source_ref=source_ref,
                    mode=mode,
                    x_value=x_value,
                    target_ref=target_ref,
                    cost_already_paid=cost_already_paid,
                    pay_mana_from_pool=pay_mana_from_pool,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


# ---------------------------------------------------------------------------
# 3. Mayael the Anima — top 5, optional creature with power >= 5 to BF
# ---------------------------------------------------------------------------

@dataclass(frozen=True, slots=True)
class MayaelActivatedChoiceHandler:
    operation: str = MAYAEL_OP
    handler_id: str = MAYAEL_HANDLER_ID
    schema_version: int = 1
    family: str = "activated.top_five_creature_power5"
    rule_references: tuple[str, ...] = (
        "401.2",
        "602.2",
        "608.2c",
        "701.1",
        "701.17",
    )
    capability_dependencies: tuple[str, ...] = (MAYAEL_CAPABILITY,)
    continuation_fields: tuple[str, ...] = (
        "op",
        "p2_b4_52_version",
        "_actor",
        "_source_ref",
        "chosen_ref",
        "bottom_order",
        "cost_already_paid",
        "pay_mana_from_pool",
    )
    private_data: tuple[str, ...] = ("looked_refs",)
    projected_fields: tuple[str, ...] = (
        "card_name",
        "source_ref",
        "controller",
        "looked_count",
        "eligible_count",
    )
    mutation_path: tuple[str, ...] = (
        "players.zones.library",
        "players.zones.battlefield",
        "players.mana_pool",
        "players.stats",
    )
    replay_fixture: str = "mayael_top_five_creature_power5"

    def prepare(
        self,
        effect: Mapping[str, Any],
        context: Any,
    ) -> SemanticChoicePreparation:
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MAYAEL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        raw_bottom = effect.get("bottom_order")
        bottom_order = tuple(str(x) for x in raw_bottom) if isinstance(raw_bottom, (list, tuple)) else ()
        turn_seq = _current_turn_sequence(context)

        top_refs, eligible_refs = mayael_top_five_and_eligible(context, actor)

        if "chosen_ref" in effect:
            raw_chosen = effect.get("chosen_ref")
            chosen_ref = str(raw_chosen) if raw_chosen else None
            if chosen_ref is not None and chosen_ref not in eligible_refs:
                raise SemanticChoiceError(
                    f"Illegal creature card for {MAYAEL_NAME}: {chosen_ref}"
                )
            intent = MayaelActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=chosen_ref,
                bottom_order=bottom_order,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAYAEL_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": chosen_ref,
                        "bottom_order": bottom_order,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="presupplied_mayael_choice",
                    prepend_effects=(),
                ),
            )

        if not eligible_refs:
            intent = MayaelActivatedIntent(
                actor=actor,
                source_ref=source_ref,
                chosen_ref=None,
                bottom_order=bottom_order,
                cost_already_paid=cost_already_paid,
                pay_mana_from_pool=pay_mana_from_pool,
                turn_sequence=turn_seq,
            )
            return SemanticChoicePreparation(
                request=None,
                continuation_effect=FrozenMap(
                    {
                        "op": MAYAEL_OP,
                        "p2_b4_52_version": 1,
                        "_actor": actor,
                        "_source_ref": source_ref,
                        "chosen_ref": None,
                        "bottom_order": bottom_order,
                        "cost_already_paid": cost_already_paid,
                        "pay_mana_from_pool": pay_mana_from_pool,
                    }
                ),
                preparation_intents=(intent,),
                auto_continue=AutoContinue(
                    reason="no_eligible_power5_creatures",
                    prepend_effects=(),
                ),
            )

        request = SemanticChoiceRequest(
            prompt=(
                f"You may choose a creature card with power 5 or greater to put "
                f"onto the battlefield ({MAYAEL_NAME})."
            ),
            choice=ObjectChoice(
                field_name="chosen_ref",
                legal_refs=eligible_refs,
                zones=("library",),
                minimum=0,
                maximum=1,
                distinct=True,
            ),
            public_context=FrozenMap(
                {
                    "card_name": MAYAEL_NAME,
                    "source_ref": source_ref,
                    "controller": actor,
                    "looked_count": len(top_refs),
                    "eligible_count": len(eligible_refs),
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(
                {
                    "op": MAYAEL_OP,
                    "p2_b4_52_version": 1,
                    "_actor": actor,
                    "_source_ref": source_ref,
                    "bottom_order": bottom_order,
                    "cost_already_paid": cost_already_paid,
                    "pay_mana_from_pool": pay_mana_from_pool,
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
        if effect.get("p2_b4_52_version") != 1:
            raise SemanticChoiceError(
                f"Unsupported p2_b4_52_version for {MAYAEL_NAME}"
            )
        actor = str(effect.get("_actor") or getattr(context, "actor", "") or "")
        source_ref = str(effect.get("_source_ref") or "")
        cost_already_paid = bool(effect.get("cost_already_paid", False))
        pay_mana_from_pool = bool(effect.get("pay_mana_from_pool", True))
        _, eligible_refs = mayael_top_five_and_eligible(context, actor)
        chosen_ref = _extract_optional_ref(response, "chosen_ref")
        if chosen_ref is not None and chosen_ref not in eligible_refs:
            raise SemanticChoiceError(
                f"Illegal creature card for {MAYAEL_NAME}: {chosen_ref}"
            )
        bottom_order = _extract_bottom_order(response)
        if not bottom_order:
            raw_bottom = effect.get("bottom_order")
            if isinstance(raw_bottom, (list, tuple)):
                bottom_order = tuple(str(x) for x in raw_bottom if x)
        turn_seq = _current_turn_sequence(context)
        return SemanticChoiceCompletion(
            intents=(
                MayaelActivatedIntent(
                    actor=actor,
                    source_ref=source_ref,
                    chosen_ref=chosen_ref,
                    bottom_order=bottom_order,
                    cost_already_paid=cost_already_paid,
                    pay_mana_from_pool=pay_mana_from_pool,
                    turn_sequence=turn_seq,
                ),
            ),
            prepend_effects=(),
        )


P2_B4_52_CHOICE_HANDLERS = (
    MarathEtbCountersChoiceHandler(),
    MarathActivatedChoiceHandler(),
    MayaelActivatedChoiceHandler(),
)
