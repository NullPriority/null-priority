"""Semantic choice handlers for Blightning (target player or planeswalker, then
discard two cards) and Torrent of Souls (optional creature card from graveyard,
target player, and mana-spent check).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from ..replacement.immutable import FrozenMap
from ..semantic_runtime.player_burn_discard_and_reanimate_mana_anthem import (
    BLIGHTNING_CAPABILITY,
    BLIGHTNING_DISCARD_COUNT,
    BLIGHTNING_HANDLER_ID,
    BLIGHTNING_NAME,
    BLIGHTNING_OP,
    TORRENT_OF_SOULS_CAPABILITY,
    TORRENT_OF_SOULS_HANDLER_ID,
    TORRENT_OF_SOULS_NAME,
    TORRENT_OF_SOULS_OP,
    BlightningIntent,
    TorrentOfSoulsIntent,
    evaluate_torrent_mana_spent,
    hand_refs_for,
    legal_blightning_targets,
    legal_reanimate_creature_refs,
    legal_target_player_seats,
    resolve_blightning_target,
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
from .semantic_choice_helpers_01 import (
    shared_extract_selected_refs_895a3c83 as _extract_selected_refs,
    shared_extract_single_ref_da9b516e as _extract_single_ref,
    shared_extract_str_01e289f5 as _extract_str,
)


# ---------------------------------------------------------------------------
# Blightning
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class BlightningChoiceHandler:
    handler_id: str = BLIGHTNING_HANDLER_ID
    operation: str = BLIGHTNING_OP
    capability: str = BLIGHTNING_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 115.1a",
        "CR 120.3a",
        "CR 120.3c",
        "CR 608.2b",
        "CR 701.8a",
    )
    capability_dependencies: tuple[str, ...] = (BLIGHTNING_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        target_ref = str(effect.get("target_ref") or effect.get("target_player") or "")
        prevented_damage = int(effect.get("prevented_damage") or 0)
        redirected_to = str(effect.get("redirected_to") or "")
        had_target = bool(effect.get("had_target", True))
        target_illegal = bool(effect.get("target_illegal", False))

        # Step 1: pick target player or planeswalker if not yet bound.
        if not target_ref:
            targets = legal_blightning_targets(host_or_query, controller)
            if not targets:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(reason="blightning_no_legal_target"),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        BlightningIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref="",
                            had_target=False,
                            target_illegal=True,
                        ),
                    ),
                )
            continuation = {
                "op": BLIGHTNING_OP,
                "phase": "choose_target",
                "controller": controller,
                "source_ref": source_ref,
                "legal_targets": targets,
                "prevented_damage": prevented_damage,
                "redirected_to": redirected_to,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{BLIGHTNING_NAME}: Choose target player or planeswalker "
                    "to be dealt 3 damage."
                ),
                choice=ScalarChoice(
                    field_name="target_ref",
                    legal_values=targets,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "phase": "choose_target",
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        # Target bound: validate legality on resolution (CR 608.2b).
        is_legal, target_kind, discard_player = resolve_blightning_target(
            host_or_query, controller, target_ref
        )
        if target_illegal or not is_legal:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blightning_target_illegal"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BlightningIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        target_kind=target_kind,
                        discard_player="",
                        prevented_damage=prevented_damage,
                        redirected_to=redirected_to,
                        had_target=had_target,
                        target_illegal=True,
                    ),
                ),
            )

        hand_refs = hand_refs_for(host_or_query, discard_player)
        required = min(BLIGHTNING_DISCARD_COUNT, len(hand_refs))

        # Explicit discard choice supplied.
        if "chosen_discard_refs" in effect or bool(effect.get("discard_explicit")):
            raw_chosen = effect.get("chosen_discard_refs") or ()
            chosen = tuple(str(r) for r in raw_chosen if str(r))
            if len(chosen) != required or len(set(chosen)) != len(chosen):
                raise SemanticChoiceError(
                    f"{BLIGHTNING_NAME}: must choose exactly {required} distinct card(s) to discard"
                )
            for ref in chosen:
                if ref not in hand_refs:
                    raise SemanticChoiceError(
                        f"{BLIGHTNING_NAME}: illegal discard ref {ref!r} "
                        f"(not in {discard_player!r}'s hand)"
                    )
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blightning_explicit_discard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BlightningIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        target_kind=target_kind,
                        discard_player=discard_player,
                        chosen_discard_refs=chosen,
                        prevented_damage=prevented_damage,
                        redirected_to=redirected_to,
                        had_target=had_target,
                        target_illegal=False,
                    ),
                ),
            )

        # If hand has <= 2 cards, player must discard all of them (CR 101.3 / 701.8a).
        if len(hand_refs) <= BLIGHTNING_DISCARD_COUNT:
            return SemanticChoicePreparation(
                request=None,
                auto_continue=AutoContinue(reason="blightning_forced_full_hand_discard"),
                continuation_effect=FrozenMap({}),
                preparation_intents=(
                    BlightningIntent(
                        controller=controller,
                        source_ref=source_ref,
                        target_ref=target_ref,
                        target_kind=target_kind,
                        discard_player=discard_player,
                        chosen_discard_refs=hand_refs,
                        prevented_damage=prevented_damage,
                        redirected_to=redirected_to,
                        had_target=had_target,
                        target_illegal=False,
                    ),
                ),
            )

        # Step 2: affected player chooses 2 cards to discard.
        continuation = {
            "op": BLIGHTNING_OP,
            "phase": "choose_discard",
            "controller": controller,
            "source_ref": source_ref,
            "target_ref": target_ref,
            "target_kind": target_kind,
            "discard_player": discard_player,
            "legal_refs": hand_refs,
            "required": required,
            "prevented_damage": prevented_damage,
            "redirected_to": redirected_to,
            "had_target": had_target,
        }
        request = SemanticChoiceRequest(
            prompt=(
                f"{BLIGHTNING_NAME}: {discard_player} chooses {required} cards "
                "to discard."
            ),
            choice=ObjectChoice(
                field_name="chosen_discard_refs",
                legal_refs=hand_refs,
                zones=("hand",),
                minimum=required,
                maximum=required,
                visibility="actor_private",
                owner_relation="self",
            ),
            public_context=FrozenMap(
                {
                    "controller": controller,
                    "target_ref": target_ref,
                    "discard_player": discard_player,
                    "phase": "choose_discard",
                    "required": required,
                }
            ),
        )
        return SemanticChoicePreparation(
            request=request,
            auto_continue=None,
            continuation_effect=FrozenMap(continuation),
            preparation_intents=(),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        phase = str(continuation_effect.get("phase") or "choose_discard")
        prevented_damage = int(continuation_effect.get("prevented_damage") or 0)
        redirected_to = str(continuation_effect.get("redirected_to") or "")

        if phase == "choose_target":
            legal_targets = tuple(
                str(t) for t in (continuation_effect.get("legal_targets") or ()) if str(t)
            )
            chosen_target = _extract_str(
                response, "target_ref", "target", "target_player", "value", "choice"
            )
            if chosen_target not in legal_targets:
                raise SemanticChoiceError(
                    f"{BLIGHTNING_NAME}: illegal target {chosen_target!r}"
                )
            is_legal, target_kind, discard_player = resolve_blightning_target(
                host_or_query, controller, chosen_target
            )
            if not is_legal:
                return SemanticChoiceCompletion(
                    intents=(
                        BlightningIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=chosen_target,
                            target_kind=target_kind,
                            prevented_damage=prevented_damage,
                            redirected_to=redirected_to,
                            had_target=True,
                            target_illegal=True,
                        ),
                    ),
                )
            hand_refs = hand_refs_for(host_or_query, discard_player)
            if len(hand_refs) <= BLIGHTNING_DISCARD_COUNT:
                return SemanticChoiceCompletion(
                    intents=(
                        BlightningIntent(
                            controller=controller,
                            source_ref=source_ref,
                            target_ref=chosen_target,
                            target_kind=target_kind,
                            discard_player=discard_player,
                            chosen_discard_refs=hand_refs,
                            prevented_damage=prevented_damage,
                            redirected_to=redirected_to,
                            had_target=True,
                            target_illegal=False,
                        ),
                    ),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": BLIGHTNING_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "target_ref": chosen_target,
                            "prevented_damage": prevented_damage,
                            "redirected_to": redirected_to,
                            "had_target": True,
                        }
                    ),
                ),
            )

        target_ref = str(continuation_effect.get("target_ref") or "")
        target_kind = str(continuation_effect.get("target_kind") or "")
        discard_player = str(continuation_effect.get("discard_player") or "")
        legal_refs = tuple(
            str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
        )
        required = int(continuation_effect.get("required") or 0)
        had_target = bool(continuation_effect.get("had_target", True))

        chosen = _extract_selected_refs(response, "chosen_discard_refs")
        if len(chosen) != required or len(set(chosen)) != len(chosen):
            raise SemanticChoiceError(
                f"{BLIGHTNING_NAME}: must choose exactly {required} distinct card(s) to discard"
            )
        for ref in chosen:
            if ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{BLIGHTNING_NAME}: illegal discard ref {ref!r} "
                    f"(not in {discard_player!r}'s hand)"
                )
        return SemanticChoiceCompletion(
            intents=(
                BlightningIntent(
                    controller=controller,
                    source_ref=source_ref,
                    target_ref=target_ref,
                    target_kind=target_kind,
                    discard_player=discard_player,
                    chosen_discard_refs=chosen,
                    prevented_damage=prevented_damage,
                    redirected_to=redirected_to,
                    had_target=had_target,
                    target_illegal=False,
                ),
            ),
        )


# ---------------------------------------------------------------------------
# Torrent of Souls
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class TorrentOfSoulsChoiceHandler:
    handler_id: str = TORRENT_OF_SOULS_HANDLER_ID
    operation: str = TORRENT_OF_SOULS_OP
    capability: str = TORRENT_OF_SOULS_CAPABILITY
    schema_version: int = 1
    rule_references: tuple[str, ...] = (
        "CR 107.4e",
        "CR 514.2",
        "CR 608.2b",
        "CR 611.2c",
        "CR 613.1f",
        "CR 613.4c",
        "CR 707.2",
    )
    capability_dependencies: tuple[str, ...] = (TORRENT_OF_SOULS_CAPABILITY,)

    def prepare(
        self,
        host_or_query: Any,
        item: Any,
        effect: Mapping[str, Any],
    ) -> SemanticChoicePreparation:
        controller = str(effect.get("controller") or getattr(item, "controller", "") or "")
        source_ref = str(effect.get("source_ref") or getattr(item, "ref", "") or "")
        raw_mana_spent = (
            effect.get("mana_spent_counts")
            if "mana_spent_counts" in effect
            else getattr(item, "mana_spent_counts", None)
        )
        item_ctx = getattr(item, "context", None)
        is_copy = bool(
            effect.get("is_copy")
            or getattr(item, "is_copy", False)
            or (isinstance(item_ctx, Mapping) and item_ctx.get("is_copy"))
        )
        spent_black, spent_red, normalized_counts = evaluate_torrent_mana_spent(
            raw_mana_spent, is_copy=is_copy
        )
        turn_seq_raw = effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        # Step 1: optional target creature card in controller's graveyard.
        reanimate_explicit = (
            "reanimate_target_ref" in effect or bool(effect.get("reanimate_explicit"))
        )
        reanimate_target_ref = str(effect.get("reanimate_target_ref") or "")
        if not reanimate_explicit:
            legal_gy = legal_reanimate_creature_refs(host_or_query, controller)
            if legal_gy:
                continuation = {
                    "op": TORRENT_OF_SOULS_OP,
                    "phase": "choose_reanimate_target",
                    "controller": controller,
                    "source_ref": source_ref,
                    "legal_refs": legal_gy,
                    "target_player": str(effect.get("target_player") or ""),
                    "spent_black": spent_black,
                    "spent_red": spent_red,
                    "is_copy": is_copy,
                    "mana_spent_counts": normalized_counts,
                    "turn_sequence": turn_seq,
                }
                request = SemanticChoiceRequest(
                    prompt=(
                        f"{TORRENT_OF_SOULS_NAME}: Choose up to one target creature "
                        "card in your graveyard to return to the battlefield if {B} was spent."
                    ),
                    choice=ObjectChoice(
                        field_name="reanimate_target_ref",
                        legal_refs=legal_gy,
                        zones=("graveyard",),
                        minimum=0,
                        maximum=1,
                        visibility="public",
                        owner_relation="self",
                    ),
                    public_context=FrozenMap(
                        {
                            "controller": controller,
                            "phase": "choose_reanimate_target",
                            "spent_black": spent_black,
                            "spent_red": spent_red,
                        }
                    ),
                )
                return SemanticChoicePreparation(
                    request=request,
                    auto_continue=None,
                    continuation_effect=FrozenMap(continuation),
                    preparation_intents=(),
                )

        # Step 2: target player for the creature anthem + haste.
        target_player = str(effect.get("target_player") or "")
        if not target_player:
            legal_players = legal_target_player_seats(host_or_query, controller)
            if not legal_players:
                return SemanticChoicePreparation(
                    request=None,
                    auto_continue=AutoContinue(
                        reason="torrent_of_souls_no_legal_target_player"
                    ),
                    continuation_effect=FrozenMap({}),
                    preparation_intents=(
                        TorrentOfSoulsIntent(
                            controller=controller,
                            source_ref=source_ref,
                            reanimate_target_ref=reanimate_target_ref,
                            target_player="",
                            spent_black=spent_black,
                            spent_red=spent_red,
                            is_copy=is_copy,
                            mana_spent_counts=normalized_counts,
                            turn_sequence=turn_seq,
                            reanimate_had_target=bool(reanimate_target_ref),
                            target_player_illegal=True,
                        ),
                    ),
                )
            continuation = {
                "op": TORRENT_OF_SOULS_OP,
                "phase": "choose_target_player",
                "controller": controller,
                "source_ref": source_ref,
                "reanimate_target_ref": reanimate_target_ref,
                "legal_players": legal_players,
                "spent_black": spent_black,
                "spent_red": spent_red,
                "is_copy": is_copy,
                "mana_spent_counts": normalized_counts,
                "turn_sequence": turn_seq,
            }
            request = SemanticChoiceRequest(
                prompt=(
                    f"{TORRENT_OF_SOULS_NAME}: Choose target player whose creatures "
                    "get +2/+0 and gain haste until end of turn if {R} was spent."
                ),
                choice=ScalarChoice(
                    field_name="target_player",
                    legal_values=legal_players,
                    nonempty=True,
                ),
                public_context=FrozenMap(
                    {
                        "controller": controller,
                        "phase": "choose_target_player",
                        "spent_black": spent_black,
                        "spent_red": spent_red,
                    }
                ),
            )
            return SemanticChoicePreparation(
                request=request,
                auto_continue=None,
                continuation_effect=FrozenMap(continuation),
                preparation_intents=(),
            )

        # Both targets bound: emit intent.
        return SemanticChoicePreparation(
            request=None,
            auto_continue=AutoContinue(reason="torrent_of_souls_targets_bound"),
            continuation_effect=FrozenMap({}),
            preparation_intents=(
                TorrentOfSoulsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimate_target_ref=reanimate_target_ref,
                    target_player=target_player,
                    spent_black=spent_black,
                    spent_red=spent_red,
                    is_copy=is_copy,
                    mana_spent_counts=normalized_counts,
                    turn_sequence=turn_seq,
                    reanimate_had_target=bool(reanimate_target_ref),
                    target_player_illegal=bool(effect.get("target_player_illegal", False)),
                ),
            ),
        )

    def complete(
        self,
        host_or_query: Any,
        request: SemanticChoiceRequest,
        continuation_effect: Mapping[str, Any],
        response: Any,
    ) -> SemanticChoiceCompletion:
        controller = str(continuation_effect.get("controller") or "")
        source_ref = str(continuation_effect.get("source_ref") or "")
        phase = str(continuation_effect.get("phase") or "choose_target_player")
        spent_black = bool(continuation_effect.get("spent_black", False))
        spent_red = bool(continuation_effect.get("spent_red", False))
        is_copy = bool(continuation_effect.get("is_copy", False))
        mana_spent_counts = tuple(continuation_effect.get("mana_spent_counts") or ())
        turn_seq_raw = continuation_effect.get("turn_sequence")
        turn_seq = (
            int(turn_seq_raw)
            if isinstance(turn_seq_raw, int) and not isinstance(turn_seq_raw, bool)
            else None
        )

        if phase == "choose_reanimate_target":
            legal_refs = tuple(
                str(r) for r in (continuation_effect.get("legal_refs") or ()) if str(r)
            )
            chosen_ref = ""
            if isinstance(response, Mapping):
                raw = response.get("reanimate_target_ref")
                if raw is None or raw == "" or raw == [] or raw == ():
                    chosen_ref = ""
                else:
                    chosen_ref = _extract_single_ref(response, "reanimate_target_ref")
            elif response is not None and response != "":
                chosen_ref = _extract_single_ref(response, "reanimate_target_ref")
            if chosen_ref and chosen_ref not in legal_refs:
                raise SemanticChoiceError(
                    f"{TORRENT_OF_SOULS_NAME}: illegal graveyard target {chosen_ref!r}"
                )
            existing_player = str(continuation_effect.get("target_player") or "")
            if existing_player:
                return SemanticChoiceCompletion(
                    intents=(
                        TorrentOfSoulsIntent(
                            controller=controller,
                            source_ref=source_ref,
                            reanimate_target_ref=chosen_ref,
                            target_player=existing_player,
                            spent_black=spent_black,
                            spent_red=spent_red,
                            is_copy=is_copy,
                            mana_spent_counts=mana_spent_counts,
                            turn_sequence=turn_seq,
                            reanimate_had_target=bool(chosen_ref),
                            target_player_illegal=False,
                        ),
                    ),
                )
            return SemanticChoiceCompletion(
                prepend_effects=(
                    FrozenMap(
                        {
                            "op": TORRENT_OF_SOULS_OP,
                            "controller": controller,
                            "source_ref": source_ref,
                            "reanimate_target_ref": chosen_ref,
                            "reanimate_explicit": True,
                            "mana_spent_counts": dict(mana_spent_counts),
                            "is_copy": is_copy,
                            "turn_sequence": turn_seq,
                        }
                    ),
                ),
            )

        legal_players = tuple(
            str(s) for s in (continuation_effect.get("legal_players") or ()) if str(s)
        )
        chosen_player = _extract_str(
            response, "target_player", "player", "value", "choice"
        )
        if chosen_player not in legal_players:
            raise SemanticChoiceError(
                f"{TORRENT_OF_SOULS_NAME}: illegal target player {chosen_player!r}"
            )
        reanimate_target_ref = str(continuation_effect.get("reanimate_target_ref") or "")
        return SemanticChoiceCompletion(
            intents=(
                TorrentOfSoulsIntent(
                    controller=controller,
                    source_ref=source_ref,
                    reanimate_target_ref=reanimate_target_ref,
                    target_player=chosen_player,
                    spent_black=spent_black,
                    spent_red=spent_red,
                    is_copy=is_copy,
                    mana_spent_counts=mana_spent_counts,
                    turn_sequence=turn_seq,
                    reanimate_had_target=bool(reanimate_target_ref),
                    target_player_illegal=False,
                ),
            ),
        )


PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS: tuple[Any, ...] = (
    BlightningChoiceHandler(),
    TorrentOfSoulsChoiceHandler(),
)


def register_player_burn_discard_and_reanimate_mana_anthem_choices(
    registry: Any,
) -> None:
    """Register Blightning and Torrent of Souls choice handlers."""
    for handler in PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS:
        registry.register(handler)


__all__ = (
    "BlightningChoiceHandler",
    "TorrentOfSoulsChoiceHandler",
    "PLAYER_BURN_DISCARD_AND_REANIMATE_MANA_ANTHEM_CHOICE_HANDLERS",
    "register_player_burn_discard_and_reanimate_mana_anthem_choices",
)
