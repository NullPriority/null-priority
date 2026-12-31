"""Semantic choice handlers for Cabal Therapy (choose target player, name a
nonland card on resolution, reveal hand and discard all copies atomically;
Flashback—Sacrifice a creature) and Last Rites (choose target player, discard
any number of cards, reveal target player's hand, choose and discard a nonland
card from it for each card discarded this way).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.named_card_hand_discard_and_self_discard_strip import (
    CABAL_THERAPY_CAPABILITY,
    CABAL_THERAPY_FLASHBACK_CAPABILITY,
    CABAL_THERAPY_FLASHBACK_HANDLER_ID,
    CABAL_THERAPY_FLASHBACK_OP,
    CABAL_THERAPY_HANDLER_ID,
    CABAL_THERAPY_NAME,
    CABAL_THERAPY_OP,
    CabalTherapyFlashbackIntent,
    CabalTherapyIntent,
    LAST_RITES_CAPABILITY,
    LAST_RITES_HANDLER_ID,
    LAST_RITES_NAME,
    LAST_RITES_OP,
    LastRitesIntent,
    all_hand_refs_for,
    is_legal_target_player,
    is_nonland_card_name,
    legal_creature_sacrifice_refs,
    legal_nonland_card_names,
    legal_player_seats,
    nonland_hand_refs_for,
)
from .model import (
    ObjectChoice,
    ScalarChoice,
    SemanticChoiceCompletion,
    SemanticChoiceError,
    SemanticChoicePreparation,
    SemanticChoiceRequest,
    automatic_preparation,
    choice_source_binding,
    intent_completion,
    shared_continuation_phase_controller_source,
)
from .response_extraction import shared_extract_single_ref_da9b516e as _extract_single_ref, shared_extract_str_01e289f5 as _extract_str
from .response_ref_lists import shared_extract_validated_ref_list


def _extract_ref_tuple(payload: Mapping[str, Any], field_name: str) -> tuple[str, ...]:
    return shared_extract_validated_ref_list(
        payload,
        field_name,
        seq_mode="sequence_strip",
        strip=True,
        bad_payload_error="Expected list or tuple of refs for {field!r}, got {type}",
    )


# ---------------------------------------------------------------------------
# Cabal Therapy (spell resolution)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CabalTherapyChoiceHandler:
    handler_id: str = CABAL_THERAPY_HANDLER_ID
    operation: str = CABAL_THERAPY_OP
    capability: str = CABAL_THERAPY_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 201.4",
        "CR 608.2b",
        "CR 701.8",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (CABAL_THERAPY_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller, source_ref = choice_source_binding(effect, item)
        target_player = str(effect.get("target_player") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))
        cast_with_flashback = bool(effect.get("cast_with_flashback", False))

        # Step 1: choose target player (may be any player, including yourself).
        if not target_player:
            return self._prepare_choose_player(
                host_or_query, effect, controller, source_ref, cast_with_flashback
            )

        # Target already bound: verify legality as Cabal Therapy resolves (CR 608.2b).
        if target_illegal or not is_legal_target_player(host_or_query, target_player):
            return automatic_preparation(
                reason="cabal_therapy_target_illegal",
                intent=CabalTherapyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    chosen_card_name="",
                    had_target=had_target,
                    target_illegal=True,
                    cast_with_flashback=cast_with_flashback,
                ),
            )

        # Step 2 (2016-06-08 ruling): name a nonland card AS Cabal Therapy resolves.
        if "chosen_card_name" in effect:
            chosen_name = str(effect.get("chosen_card_name") or "").strip()
            if not is_nonland_card_name(host_or_query, chosen_name):
                raise SemanticChoiceError(
                    f"{CABAL_THERAPY_NAME}: illegal card name {chosen_name!r} "
                    "(must be a nonland card name, CR 201.4)"
                )
            return automatic_preparation(
                reason="cabal_therapy_card_name_bound",
                intent=CabalTherapyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    chosen_card_name=chosen_name,
                    had_target=had_target,
                    target_illegal=False,
                    cast_with_flashback=cast_with_flashback,
                ),
            )

        raw_names = effect.get("legal_card_names")
        if raw_names is not None:
            legal_names = tuple(
                str(n).strip()
                for n in raw_names
                if str(n).strip() and is_nonland_card_name(host_or_query, str(n))
            )
        else:
            legal_names = legal_nonland_card_names(host_or_query)

        if not legal_names:
            raise SemanticChoiceError(
                f"{CABAL_THERAPY_NAME}: no legal nonland card names available"
            )

        continuation = {
            "op": CABAL_THERAPY_OP,
            "phase": "choose_card_name",
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "had_target": had_target,
            "legal_card_names": legal_names,
            "cast_with_flashback": cast_with_flashback,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{CABAL_THERAPY_NAME}: Choose a nonland card name. "
                f"{target_player} will reveal their hand and discard all cards "
                "with that name."
            ),
            choice=ScalarChoice(
                field_name="chosen_card_name",
                legal_values=legal_names,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_player": target_player,
                    "phase": "choose_card_name",
                    "atomic_reveal_and_discard": True,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def _prepare_choose_player(
        self,
        host_or_query: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
        cast_with_flashback: bool,
    ) -> SemanticChoicePreparation:
        players = legal_player_seats(host_or_query)
        if not players:
            return automatic_preparation(
                reason="cabal_therapy_no_legal_player",
                intent=CabalTherapyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player="",
                    chosen_card_name="",
                    had_target=False,
                    target_illegal=True,
                    cast_with_flashback=cast_with_flashback,
                ),
            )
        continuation: dict[str, Any] = {
            "op": CABAL_THERAPY_OP,
            "phase": "choose_player",
            "controller": controller,
            "source_ref": source_ref,
            "legal_players": players,
            "cast_with_flashback": cast_with_flashback,
        }
        if "legal_card_names" in effect:
            continuation["legal_card_names"] = tuple(effect["legal_card_names"])
        request = SemanticChoiceRequest(
            prompt=(
                f"{CABAL_THERAPY_NAME}: Choose target player to reveal their "
                "hand."
            ),
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=players,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "phase": "choose_player",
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
        continuation_effect: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        phase, controller, source_ref = shared_continuation_phase_controller_source(continuation_effect)
        cast_with_flashback = bool(
            continuation_effect.get("cast_with_flashback", False)
        )

        if phase == "choose_player":
            legal_players = tuple(continuation_effect.get("legal_players") or ())
            chosen_player = _extract_str(payload, "target_player")
            if not chosen_player or chosen_player not in legal_players:
                raise SemanticChoiceError(
                    f"{CABAL_THERAPY_NAME}: illegal target player {chosen_player!r}"
                )
            next_effect: dict[str, Any] = {
                "op": CABAL_THERAPY_OP,
                "controller": controller,
                "source_ref": source_ref,
                "target_player": chosen_player,
                "had_target": True,
                "cast_with_flashback": cast_with_flashback,
            }
            if "legal_card_names" in continuation_effect:
                next_effect["legal_card_names"] = tuple(
                    continuation_effect["legal_card_names"]
                )
            return SemanticChoiceCompletion(
                prepend_effects=(FrozenMap(next_effect),),
            )

        if phase == "choose_card_name":
            target_player = str(continuation_effect.get("target_player") or "")
            had_target = bool(continuation_effect.get("had_target", True))
            chosen_name = _extract_str(payload, "chosen_card_name").strip()
            if not is_nonland_card_name(host_or_query, chosen_name):
                raise SemanticChoiceError(
                    f"{CABAL_THERAPY_NAME}: chosen card name {chosen_name!r} "
                    "must be a nonland card name (CR 201.4)"
                )
            legal_names = tuple(continuation_effect.get("legal_card_names") or ())
            if legal_names and chosen_name not in legal_names:
                raise SemanticChoiceError(
                    f"{CABAL_THERAPY_NAME}: {chosen_name!r} is not in legal_card_names"
                )
            return intent_completion(
                intent=CabalTherapyIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    chosen_card_name=chosen_name,
                    had_target=had_target,
                    target_illegal=False,
                    cast_with_flashback=cast_with_flashback,
                ),
            )

        raise SemanticChoiceError(
            f"{CABAL_THERAPY_NAME}: unknown choice phase {phase!r}"
        )


# ---------------------------------------------------------------------------
# Cabal Therapy (Flashback—Sacrifice a creature)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CabalTherapyFlashbackChoiceHandler:
    handler_id: str = CABAL_THERAPY_FLASHBACK_HANDLER_ID
    operation: str = CABAL_THERAPY_FLASHBACK_OP
    capability: str = CABAL_THERAPY_FLASHBACK_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 601.2b",
        "CR 601.2f",
        "CR 701.17a",
        "CR 702.34a",
    )
    capability_dependencies: tuple[str, ...] = (CABAL_THERAPY_FLASHBACK_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller, source_ref = choice_source_binding(effect, item)
        exile_on_leave_stack = bool(effect.get("exile_on_leave_stack", True))
        legal_creatures = legal_creature_sacrifice_refs(host_or_query, controller)

        if "sacrificed_creature_ref" in effect:
            chosen_ref = str(effect.get("sacrificed_creature_ref") or "")
            if not chosen_ref or chosen_ref not in legal_creatures:
                raise SemanticChoiceError(
                    f"{CABAL_THERAPY_NAME}: illegal flashback sacrifice ref "
                    f"{chosen_ref!r}"
                )
            return automatic_preparation(
                reason="cabal_therapy_flashback_cost_bound",
                intent=CabalTherapyFlashbackIntent(
                    controller=controller,
                    source_ref=source_ref,
                    sacrificed_creature_ref=chosen_ref,
                    exile_on_leave_stack=exile_on_leave_stack,
                ),
            )

        if not legal_creatures:
            raise SemanticChoiceError(
                f"{CABAL_THERAPY_NAME}: no legal creature to sacrifice for flashback"
            )

        continuation = {
            "op": CABAL_THERAPY_FLASHBACK_OP,
            "phase": "choose_sacrifice",
            "controller": controller,
            "source_ref": source_ref,
            "legal_creatures": legal_creatures,
            "exile_on_leave_stack": exile_on_leave_stack,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{CABAL_THERAPY_NAME} (Flashback): Sacrifice a creature you "
                "control to cast this card from your graveyard."
            ),
            choice=ObjectChoice(
                field_name="sacrificed_creature_ref",
                legal_refs=legal_creatures,
                zones=("battlefield",),
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "source_ref": source_ref,
                    "phase": "choose_sacrifice",
                    "exile_on_leave_stack": exile_on_leave_stack,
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
        continuation_effect: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        exile_on_leave_stack = bool(
            continuation_effect.get("exile_on_leave_stack", True)
        )
        legal_creatures = tuple(continuation_effect.get("legal_creatures") or ())
        chosen_ref = _extract_single_ref(payload, "sacrificed_creature_ref")
        if not chosen_ref or chosen_ref not in legal_creatures:
            raise SemanticChoiceError(
                f"{CABAL_THERAPY_NAME}: illegal flashback sacrifice ref {chosen_ref!r}"
            )
        return intent_completion(
            intent=CabalTherapyFlashbackIntent(
                controller=controller,
                source_ref=source_ref,
                sacrificed_creature_ref=chosen_ref,
                exile_on_leave_stack=exile_on_leave_stack,
            ),
        )


# ---------------------------------------------------------------------------
# Last Rites
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class LastRitesChoiceHandler:
    handler_id: str = LAST_RITES_HANDLER_ID
    operation: str = LAST_RITES_OP
    capability: str = LAST_RITES_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 608.2b",
        "CR 701.8",
        "CR 701.16",
    )
    capability_dependencies: tuple[str, ...] = (LAST_RITES_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller, source_ref = choice_source_binding(effect, item)
        target_player = str(effect.get("target_player") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        # Step 1: choose target player (any player, including yourself).
        if not target_player:
            return self._prepare_choose_player(host_or_query, controller, source_ref)

        # Target bound: verify legality as Last Rites resolves (CR 608.2b).
        if target_illegal or not is_legal_target_player(host_or_query, target_player):
            return automatic_preparation(
                reason="last_rites_target_illegal",
                intent=LastRitesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    self_discard_refs=(),
                    target_discard_refs=(),
                    had_target=had_target,
                    target_illegal=True,
                ),
            )

        controller_hand = all_hand_refs_for(host_or_query, controller)

        # Step 2: controller chooses any number (0..len(hand)) of cards to discard.
        if "self_discard_refs" not in effect:
            if not controller_hand:
                self_discard_refs: tuple[str, ...] = ()
            else:
                return self._prepare_self_discard(
                    controller, source_ref, target_player, had_target, controller_hand
                )
        else:
            raw_self = effect.get("self_discard_refs") or ()
            self_discard_refs = tuple(str(r) for r in raw_self if r)
            if len(set(self_discard_refs)) != len(self_discard_refs):
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: duplicate card ref in self_discard_refs"
                )
            hand_set = set(controller_hand)
            for ref in self_discard_refs:
                if ref not in hand_set:
                    raise SemanticChoiceError(
                        f"{LAST_RITES_NAME}: self-discard ref {ref!r} is not in "
                        f"{controller!r}'s hand"
                    )

        return self._prepare_target_discard(
            host_or_query, effect, controller, source_ref, target_player, had_target, self_discard_refs
        )

    def _prepare_choose_player(
        self,
        host_or_query: Any,
        controller: str,
        source_ref: str,
    ) -> SemanticChoicePreparation:
        players = legal_player_seats(host_or_query)
        if not players:
            return automatic_preparation(
                reason="last_rites_no_legal_player",
                intent=LastRitesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player="",
                    self_discard_refs=(),
                    target_discard_refs=(),
                    had_target=False,
                    target_illegal=True,
                ),
            )
        continuation = {
            "op": LAST_RITES_OP,
            "phase": "choose_player",
            "controller": controller,
            "source_ref": source_ref,
            "legal_players": players,
        }
        request = SemanticChoiceRequest(
            prompt=f"{LAST_RITES_NAME}: Choose target player to reveal their hand.",
            choice=ScalarChoice(
                field_name="target_player",
                legal_values=players,
                nonempty=True,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "phase": "choose_player",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def _prepare_self_discard(
        self,
        controller: str,
        source_ref: str,
        target_player: str,
        had_target: bool,
        controller_hand: tuple[str, ...],
    ) -> SemanticChoicePreparation:
        continuation = {
            "op": LAST_RITES_OP,
            "phase": "choose_self_discard",
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "had_target": had_target,
            "legal_self_discard_refs": controller_hand,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{LAST_RITES_NAME}: Discard any number of cards from "
                "your hand."
            ),
            choice=ObjectChoice(
                field_name="self_discard_refs",
                legal_refs=controller_hand,
                zones=("hand",),
                minimum=0,
                maximum=len(controller_hand),
                visibility="actor_private",
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_player": target_player,
                    "phase": "choose_self_discard",
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            continuation_effect=FrozenMap(continuation),
        )

    def _prepare_target_discard(
        self,
        host_or_query: Any,
        effect: Mapping[str, Any],
        controller: str,
        source_ref: str,
        target_player: str,
        had_target: bool,
        self_discard_refs: tuple[str, ...],
    ) -> SemanticChoicePreparation:
        # Step 3: reveal target player's hand (excluding controller's own
        # already-discarded cards when target_player == controller).
        exclude_self = self_discard_refs if target_player == controller else ()
        available_nonland = nonland_hand_refs_for(
            host_or_query,
            target_player,
            exclude_refs=exclude_self,
        )
        revealed_refs = tuple(
            r
            for r in all_hand_refs_for(host_or_query, target_player)
            if r not in set(exclude_self)
        )
        required_count = min(len(self_discard_refs), len(available_nonland))

        if required_count == 0:
            return automatic_preparation(
                reason="last_rites_zero_target_discards",
                intent=LastRitesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    self_discard_refs=self_discard_refs,
                    target_discard_refs=(),
                    had_target=had_target,
                    target_illegal=False,
                ),
            )

        if "target_discard_refs" in effect:
            raw_target = effect.get("target_discard_refs") or ()
            target_discard_refs = tuple(str(r) for r in raw_target if r)
            if len(set(target_discard_refs)) != len(target_discard_refs):
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: duplicate ref in target_discard_refs"
                )
            if len(target_discard_refs) != required_count:
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: must choose exactly {required_count} "
                    f"nonland card(s), got {len(target_discard_refs)}"
                )
            nonland_set = set(available_nonland)
            for ref in target_discard_refs:
                if ref not in nonland_set:
                    raise SemanticChoiceError(
                        f"{LAST_RITES_NAME}: illegal target discard ref {ref!r} "
                        "(must be a nonland card in target player's revealed hand)"
                    )
            return automatic_preparation(
                reason="last_rites_discards_bound",
                intent=LastRitesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    self_discard_refs=self_discard_refs,
                    target_discard_refs=target_discard_refs,
                    had_target=had_target,
                    target_illegal=False,
                ),
            )

        continuation = {
            "op": LAST_RITES_OP,
            "phase": "choose_target_discard",
            "controller": controller,
            "source_ref": source_ref,
            "target_player": target_player,
            "had_target": had_target,
            "self_discard_refs": self_discard_refs,
            "revealed_refs": revealed_refs,
            "legal_target_discard_refs": available_nonland,
            "required_count": required_count,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{LAST_RITES_NAME}: Choose {required_count} nonland card(s) "
                f"from {target_player}'s revealed hand to discard."
            ),
            choice=ObjectChoice(
                field_name="target_discard_refs",
                legal_refs=available_nonland,
                zones=("hand",),
                minimum=required_count,
                maximum=required_count,
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_player": target_player,
                    "phase": "choose_target_discard",
                    "self_discarded_count": len(self_discard_refs),
                    "required_count": required_count,
                    "revealed_refs": revealed_refs,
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
        continuation_effect: Mapping[str, Any],
        payload: Mapping[str, Any],
    ) -> SemanticChoiceCompletion:
        phase, controller, source_ref = shared_continuation_phase_controller_source(continuation_effect)

        if phase == "choose_player":
            legal_players = tuple(continuation_effect.get("legal_players") or ())
            chosen_player = _extract_str(payload, "target_player")
            if not chosen_player or chosen_player not in legal_players:
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: illegal target player {chosen_player!r}"
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": LAST_RITES_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "target_player": chosen_player,
                            "had_target": True,
                        }
                    ),
                ),
            )

        if phase == "choose_self_discard":
            target_player = str(continuation_effect.get("target_player") or "")
            had_target = bool(continuation_effect.get("had_target", True))
            legal_self = set(
                continuation_effect.get("legal_self_discard_refs") or ()
            )
            chosen_self = _extract_ref_tuple(payload, "self_discard_refs")
            if len(set(chosen_self)) != len(chosen_self):
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: duplicate card ref in self_discard_refs"
                )
            for ref in chosen_self:
                if ref not in legal_self:
                    raise SemanticChoiceError(
                        f"{LAST_RITES_NAME}: illegal self-discard ref {ref!r}"
                    )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": LAST_RITES_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "target_player": target_player,
                            "had_target": had_target,
                            "self_discard_refs": chosen_self,
                        }
                    ),
                ),
            )

        if phase == "choose_target_discard":
            target_player = str(continuation_effect.get("target_player") or "")
            had_target = bool(continuation_effect.get("had_target", True))
            self_discard_refs = tuple(
                continuation_effect.get("self_discard_refs") or ()
            )
            legal_target = set(
                continuation_effect.get("legal_target_discard_refs") or ()
            )
            required_count = int(continuation_effect.get("required_count") or 0)
            chosen_target = _extract_ref_tuple(payload, "target_discard_refs")
            if len(set(chosen_target)) != len(chosen_target):
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: duplicate card ref in target_discard_refs"
                )
            if len(chosen_target) != required_count:
                raise SemanticChoiceError(
                    f"{LAST_RITES_NAME}: must choose exactly {required_count} "
                    f"nonland card(s), got {len(chosen_target)}"
                )
            for ref in chosen_target:
                if ref not in legal_target:
                    raise SemanticChoiceError(
                        f"{LAST_RITES_NAME}: illegal target discard ref {ref!r}"
                    )
            return intent_completion(
                intent=LastRitesIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_player=target_player,
                    self_discard_refs=self_discard_refs,
                    target_discard_refs=chosen_target,
                    had_target=had_target,
                    target_illegal=False,
                ),
            )

        raise SemanticChoiceError(f"{LAST_RITES_NAME}: unknown choice phase {phase!r}")


NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS: tuple[Any, ...] = (
    CabalTherapyChoiceHandler(),
    CabalTherapyFlashbackChoiceHandler(),
    LastRitesChoiceHandler(),
)

__all__: Sequence[str] = (
    "CabalTherapyChoiceHandler",
    "CabalTherapyFlashbackChoiceHandler",
    "LastRitesChoiceHandler",
    "NAMED_CARD_HAND_DISCARD_AND_SELF_DISCARD_STRIP_CHOICE_HANDLERS",
)
