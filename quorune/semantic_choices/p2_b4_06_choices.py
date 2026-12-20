"""Stage B semantic choice handlers for P2 Batch 4 ``p2-sb-126``
(``p2-b4-06``).

1. ``UrgeToFeedChoiceHandler`` — Step 1 of Urge to Feed: validates a pre-bound
   ``_target_ref`` or prompts via ``ObjectChoice`` for a target creature on the
   battlefield. If the target is illegal (or no creatures exist), auto-continues
   and the spell fizzles. Otherwise transitions to
   ``UrgeToFeedTapVampiresChoiceHandler``.
2. ``UrgeToFeedTapVampiresChoiceHandler`` — Step 2 of Urge to Feed: prompts
   controller via ``ObjectChoice`` to choose any number (0..N) of untapped
   Vampire creatures they control. If none exist, auto-continues directly to
   ``UrgeToFeedIntent``.
3. ``BiogenicUpgradeChoiceHandler`` — Step 1 of Biogenic Upgrade: validates
   pre-bound ``_target_refs`` (and optional ``_distribution``) or prompts via
   ``ObjectChoice`` for 1, 2, or 3 distinct target creatures. For 1 target
   (3) or 3 targets (1, 1, 1) emits ``BiogenicUpgradeIntent`` directly; for
   2 targets with no explicit ``distribution`` transitions to
   ``BiogenicUpgradeDistributionChoiceHandler``.
4. ``BiogenicUpgradeDistributionChoiceHandler`` — Step 2 of Biogenic Upgrade
   for 2 targets: prompts controller via ``ScalarChoice`` to choose between
   ``first_2_second_1`` and ``first_1_second_2``, then emits
   ``BiogenicUpgradeIntent``.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.p2_b4_06_runtime import (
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
            continuation_effect=FrozenMap(continuation),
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
            continuation_effect=FrozenMap(continuation),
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
                continuation_effect=FrozenMap(continuation),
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
                continuation_effect=FrozenMap(continuation),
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
                continuation_effect=FrozenMap(continuation),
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
            continuation_effect=FrozenMap(continuation),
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
            continuation_effect=FrozenMap(continuation),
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
