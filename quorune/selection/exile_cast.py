from __future__ import annotations

from ..target_source import spell_targeting_source
from ..rules.casting.face_queries import prospective_cast_card

"""Typed public choice owner for one-shot casts from exile during resolution."""

import copy
import hashlib
from typing import Any, Mapping, Sequence

from ..cast_timing import type_line_has_card_type
from ..cast_lifecycles import (
    FixedCastLifecycleError,
    FixedCastLifecycleKind,
    FixedCastLifecycleSpec,
    REBOUND_CAST_SEMANTIC_KEY,
    REBOUND_EXILE_CAST_PRODUCER,
    SUSPEND_HASTE_CONTEXT_FIELD,
)
from ..compiled_madness import compiled_fixed_madness_spec
from ..errors import GameRuleError, StateInvariantError
from ..model import CardInstance, StackItem
from ..replacement.immutable import FrozenMap, thaw_value
from ..rules.symbol_mana_value import mana_value_of_cost
from ..rules.casting.model import CastProposalError
from ..rules.casting.proposal import _aura_spell_target_schema
from ..rules.linked_exile_copy_cast import LINKED_EXILE_CAST_PRODUCER, require_linked_copy_cast
from ..rules import possibility_storm as storm
from ..rules.legendary_hand_reveal import (
    CAPABILITY as LEGENDARY_HAND_REVEAL, PRODUCER as LEGENDARY_HAND_REVEAL_PRODUCER,
    begin_legendary_hand_reveal, require_legendary_exile_choice,
)
from ..semantic_runtime.intents import MadnessChoiceIntent
from ..stack_resolution import complete_stack_resolution
from ..suspend import (
    SUSPEND_CAST_SEMANTIC_KEY,
    SUSPEND_EXILE_CAST_PRODUCER,
)
from ..util import stable_json
from ..zone_transitions import ZoneTransitionOwner
from ..cipher_model import CIPHER_CAST_PRODUCER, CIPHER_TRIGGER_KEY
from ..paradigm_model import PARADIGM_CAST_PRODUCER, PARADIGM_TRIGGER_KEY
from .model import (
    SelectionContinuation,
    SelectionContract,
    SelectionModelError,
    decode_selection_continuation,
)


EXILE_CAST_OPERATION_ID = "selection.nontarget.exile-cast.v1"
EXILE_CAST_PRODUCER_CASCADE = "cascade"
_ONE_SHOT_EXILE_CAST_PRODUCERS = frozenset(
    {
        EXILE_CAST_PRODUCER_CASCADE, storm.PRODUCER,
        REBOUND_EXILE_CAST_PRODUCER,
        SUSPEND_EXILE_CAST_PRODUCER,
        CIPHER_CAST_PRODUCER,
        PARADIGM_CAST_PRODUCER,
        LINKED_EXILE_CAST_PRODUCER,
        LEGENDARY_HAND_REVEAL_PRODUCER,
    }
)
from .fixed_resolving_cast import PUBLIC_COST_OPTION_FIELDS as _PUBLIC_COST_OPTION_FIELDS


def _one_shot_semantic_key(producer: str) -> str:
    return {
        EXILE_CAST_PRODUCER_CASCADE: "builtin:cascade",
        REBOUND_EXILE_CAST_PRODUCER: REBOUND_CAST_SEMANTIC_KEY,
        SUSPEND_EXILE_CAST_PRODUCER: SUSPEND_CAST_SEMANTIC_KEY,
        CIPHER_CAST_PRODUCER: CIPHER_TRIGGER_KEY,
        PARADIGM_CAST_PRODUCER: PARADIGM_TRIGGER_KEY,
    }.get(producer, "")


def _one_shot_log_code(producer: str) -> str:
    return {
        EXILE_CAST_PRODUCER_CASCADE: "cascade.resolve", storm.PRODUCER: "hand.cast.prefix.resolve",
        REBOUND_EXILE_CAST_PRODUCER: "rebound.cast.resolve",
        SUSPEND_EXILE_CAST_PRODUCER: "suspend.cast.resolve",
        CIPHER_CAST_PRODUCER: "cipher.cast.resolve",
        PARADIGM_CAST_PRODUCER: "paradigm.cast.resolve",
        LINKED_EXILE_CAST_PRODUCER: "linked.exile.copy.cast.resolve",
        LEGENDARY_HAND_REVEAL_PRODUCER: "legendary.reveal.resolve",
    }.get(producer, "")


def _identity(card: CardInstance) -> dict[str, Any]:
    return {
        "object_id": card.object_id,
        "logical_object_id": card.logical_object_id,
        "ref": card.ref,
        "owner": card.owner,
    }


def _options_fingerprint(options: Sequence[Mapping[str, Any]]) -> str:
    return hashlib.sha256(stable_json(list(options)).encode("utf-8")).hexdigest()


class OneShotExileCastChoiceOwnerMixin:
    """Issue and commit a source-pinned cast-or-decline exile permission."""

    def _remove_resolving_choice_item(
        self,
        item: StackItem,
        *,
        required: bool = True,
    ) -> None:
        if item in self.state.stack:
            complete_stack_resolution(
                self,
                item=item,
                destination=None,
                prepared_replacement=None,
            )
            return
        if required:
            raise StateInvariantError("Choice resolution left the stack early")

    def _finish_siege_defeated_resolution(
        self,
        item: StackItem,
        *,
        outcome: str,
        card: CardInstance | None = None,
        cast_stack_ref: str | None = None,
    ) -> None:
        self._remove_resolving_choice_item(item, required=False)
        self._log(
            item.controller,
            "battle.siege_defeated.resolve",
            f"Resolved {item.ref}: {item.label} ({outcome}).",
            {
                "stack": item.ref,
                "battle": card.ref if card is not None else None,
                "outcome": outcome,
                "cast_stack": cast_stack_ref,
            },
            importance=2,
            changed_objects=[card.object_id] if card is not None else [],
            changed_players=[item.controller],
        )
        if self._stabilize():
            return
        self._grant_priority(self.state.active_player)

    def _begin_siege_defeated_resolution(self, item: StackItem) -> None:
        """Resolve the intrinsic CR 310.12b Siege ability natively."""

        card = self.state.cards.get(item.source_object_id or "")
        expected_logical_object_id = str(
            item.context.get("source_logical_object_id") or ""
        )
        if (
            card is None
            or card.zone != "battlefield"
            or card.logical_object_id != expected_logical_object_id
        ):
            self._finish_siege_defeated_resolution(
                item,
                outcome="source_unavailable",
                card=card,
            )
            return
        self.move_card(
            card.object_id,
            "exile",
            reason="Siege defeated trigger",
            semantic_events=True,
        )
        if card.zone != "exile":
            self._finish_siege_defeated_resolution(
                item,
                outcome="exile_failed",
                card=card,
            )
            return
        record = self.card_record(card)
        can_cast_transformed = bool(
            card.is_card_object
            and record is not None
            and record.layout == "transform"
            and len(record.faces) >= 2
            and str(record.faces[1].get("name") or "")
        )
        if not can_cast_transformed:
            self._finish_siege_defeated_resolution(
                item,
                outcome="exiled_not_castable_transformed",
                card=card,
            )
            return
        transformed_face_data = dict(record.faces[1])
        transformed_face = str(transformed_face_data["name"])
        semantic_key = f"{record.oracle_id}:spell:{transformed_face}"
        program = self.semantics.get(semantic_key)
        transformed_types, _, _ = self._type_parts(
            str(transformed_face_data.get("type_line") or "")
        )
        if transformed_types.intersection({"instant", "sorcery"}) and (
            program is None
            or (
                program.target_schema is None
                and not self.semantic_program_is_current_trusted(program)
            )
        ):
            self.permissions.issue(
                kind="arbiter.resolve",
                role="arbiter",
                actors=["arbiter"],
                allowed_actions=[
                    "resolve",
                    "register_and_resolve",
                    "counter_as_rule",
                    "fizzle",
                ],
                payload_by_actor={
                    "arbiter": {
                        "stack": item.ref,
                        "label": item.label,
                        "controller": item.controller,
                        "semantic_key": item.semantic_key,
                        "default_destination": None,
                        "reason": (
                            "transformed Siege spell lacks trusted typed "
                            "cast semantics"
                        ),
                        "battle": card.ref,
                        "transformed_face": transformed_face,
                    }
                },
            )
            return
        options = self._cast_cost_options(
            item.controller,
            card,
            program,
            hint=True,
            force_without_mana_cost=True,
            ignore_timing=True,
        )
        public_options: list[dict[str, Any]] = []
        for option in options:
            target_specification = (
                dict(option["target_schema"])
                if isinstance(option.get("target_schema"), Mapping)
                else program.target_schema if program is not None else None
            )
            public_target_schema = None
            if target_specification is not None:
                public_target_schema = self._public_target_schema(
                    item.controller,
                    target_specification,
                    acting_source=spell_targeting_source(self,prospective_cast_card(self,card,transformed_face)), source_ref=card.ref,
                    announcing_targets=True,
                )
                if public_target_schema is None:
                    continue
            public_option = {
                key: copy.deepcopy(value)
                for key, value in option.items()
                if key in _PUBLIC_COST_OPTION_FIELDS
            }
            if public_target_schema is not None:
                public_option["target_schema"] = public_target_schema
            public_options.append(public_option)
        if not public_options:
            self._finish_siege_defeated_resolution(
                item,
                outcome="exiled_cast_unavailable",
                card=card,
            )
            return
        self._begin_siege_defeated_choice(
            item=item,
            card=card,
            name=record.name,
            transformed_face=transformed_face,
            public_options=public_options,
        )

    def _begin_intrinsic_exile_cast_resolution(self, item: StackItem) -> bool:
        program = self.semantics.get(item.semantic_key) if item.semantic_key else None
        if program is not None and storm.POSSIBILITY_STORM_CAPABILITY in program.capability_dependencies:
            storm.begin_storm(self, item)
            return True
        if program is not None and LEGENDARY_HAND_REVEAL in program.capability_dependencies:
            begin_legendary_hand_reveal(self, item)
            return True
        if item.semantic_key == PARADIGM_TRIGGER_KEY:
            from ..rules.paradigm import begin_paradigm_copy_cast
            begin_paradigm_copy_cast(self, item)
            return True
        if str(item.semantic_key or '').startswith(CIPHER_TRIGGER_KEY + ':'):
            from ..rules.cipher import begin_cipher_copy_cast
            begin_cipher_copy_cast(self, item)
            return True
        if item.semantic_key == "builtin:siege-defeated":
            self._begin_siege_defeated_resolution(item)
            return True
        from ..cascade import CASCADE_SEMANTIC_KEY, begin_cascade_resolution

        if item.semantic_key == CASCADE_SEMANTIC_KEY:
            begin_cascade_resolution(self, item)
            return True
        from ..suspend import (
            resolve_suspend_cast_trigger,
            resolve_suspend_upkeep_trigger,
            SUSPEND_UPKEEP_SEMANTIC_KEY,
        )

        if item.semantic_key == SUSPEND_UPKEEP_SEMANTIC_KEY:
            resolve_suspend_upkeep_trigger(self, item)
            return True
        if item.semantic_key == SUSPEND_CAST_SEMANTIC_KEY:
            resolve_suspend_cast_trigger(self, item)
            return True
        if item.semantic_key == REBOUND_CAST_SEMANTIC_KEY:
            from ..rules.staged_cast_lifecycles import resolve_rebound_cast_trigger

            resolve_rebound_cast_trigger(self, item)
            return True
        return False

    @staticmethod
    def _cast_faces(
        record: Any,
        *,
        required_face: str | None,
    ) -> tuple[Mapping[str, Any] | None, ...]:
        if not record.faces:
            return (None,) if required_face is None else ()
        if required_face is not None:
            return tuple(
                face
                for face in record.faces
                if str(face.get("name") or "").casefold()
                == required_face.casefold()
            )
        if record.layout in {"adventure", "modal_dfc", "split"}:
            return tuple(record.faces)
        return (record.faces[0],)

    def _one_shot_exile_cast_options(
        self,
        *,
        actor: str,
        card: CardInstance,
        maximum_mana_value: float | None,
        required_face: str | None = None,
        producer: str | None = None,
        instant_or_sorcery_only: bool = False,
    ) -> tuple[dict[str, Any], ...]:
        record = self.card_record(card)
        if record is None or card.zone != "exile":
            return ()
        result: list[dict[str, Any]] = []
        for face in self._cast_faces(record, required_face=required_face):
            face_name = str(face.get("name") or "") if face else None
            type_line = (
                str(face.get("type_line") or "") if face else record.type_line
            )
            if type_line_has_card_type(type_line, "land"):
                continue
            mana_cost = (
                str(face.get("mana_cost") or "") if face else record.mana_cost
            )
            try:
                resulting_mana_value = mana_value_of_cost(mana_cost)
            except GameRuleError:
                continue
            if (
                maximum_mana_value is not None
                and resulting_mana_value >= maximum_mana_value
            ):
                continue
            semantic_key = (
                f"{record.oracle_id}:spell:{face_name or 'front'}"
            )
            program = self.semantics.get(semantic_key)
            is_instant_or_sorcery = any(
                type_line_has_card_type(type_line, card_type)
                for card_type in ("instant", "sorcery")
            )
            if instant_or_sorcery_only and not is_instant_or_sorcery:
                continue
            if program is not None and not self.semantic_program_is_current_trusted(
                program
            ):
                continue
            if program is None and (
                is_instant_or_sorcery or not self._trusted_generic_spell(record)
            ):
                continue
            from ..rules.casting.proposal import _static_cast_rule_state
            prohibition, _permissions = _static_cast_rule_state(self, actor,
                prospective_cast_card(self, card, face_name), face=face,
                face_name=face_name, face_down=False)
            if prohibition is not None:
                continue
            options = self._cast_cost_options(
                actor,
                card,
                program,
                hint=True,
                force_without_mana_cost=True,
                cast_type_line=type_line,
                ignore_timing=True,
            )
            for option in options:
                target_specification = (
                    dict(option["target_schema"])
                    if isinstance(option.get("target_schema"), Mapping)
                    else program.target_schema if program is not None else None
                )
                public_target_schema = None
                if target_specification is not None:
                    public_target_schema = self._public_target_schema(
                        actor,
                        target_specification,
                        acting_source=spell_targeting_source(self,prospective_cast_card(self,card,face_name)), source_ref=card.ref,
                        announcing_targets=True,
                    )
                    if public_target_schema is None:
                        continue
                public_option = {
                    key: copy.deepcopy(value)
                    for key, value in option.items()
                    if key in _PUBLIC_COST_OPTION_FIELDS
                }
                public_option["mana_value"] = resulting_mana_value
                if face_name is not None:
                    public_option["face"] = face_name
                if public_target_schema is not None:
                    public_option["target_schema"] = public_target_schema
                result.append(public_option)
        if producer == SUSPEND_EXILE_CAST_PRODUCER:
            from ..rules.land_play_permissions import resolving_exile_land_play_options

            result.extend(resolving_exile_land_play_options(self, actor, card))
        return tuple(result)

    def _madness_exile_cast_options(
        self,
        *,
        actor: str,
        card: CardInstance,
        raw_spec: Any,
    ) -> tuple[dict[str, Any], ...]:
        try:
            spec = FixedCastLifecycleSpec.from_dict(raw_spec)
        except (FixedCastLifecycleError, TypeError):
            return ()
        if (
            spec.kind is not FixedCastLifecycleKind.MADNESS
            or card.zone != "exile"
            or card.owner != actor
            or compiled_fixed_madness_spec(self, card) != spec
        ):
            return ()
        from .fixed_resolving_cast import fixed_resolving_cast_options
        return fixed_resolving_cast_options(
            self, actor=actor, card=card, cost_option=spec.fixed_cost_option(),
            option_id=FixedCastLifecycleKind.MADNESS.value,
        )

    def madness_choice_intent(self, intent: MadnessChoiceIntent) -> None:
        if not isinstance(intent, MadnessChoiceIntent):
            raise GameRuleError("Madness choice intent is malformed")
        item = next(
            (
                value
                for value in self.state.stack
                if value.ref == intent.source.stack_ref
                and value.controller == intent.actor
            ),
            None,
        )
        card = self.state.cards.get(intent.source.object_id or "")
        current = bool(
            item is not None
            and card is not None
            and card.zone == "exile"
            and card.ref == intent.source.card_ref
            and card.logical_object_id == intent.source.logical_object_id
            and card.owner == intent.actor
        )
        if not current:
            if intent.choice == "cast":
                raise GameRuleError("The Madness card incarnation changed")
            return
        assert item is not None and card is not None
        options = self._madness_exile_cast_options(
            actor=intent.actor,
            card=card,
            raw_spec=intent.lifecycle.to_dict(),
        )
        if _options_fingerprint(options) != intent.options_fingerprint:
            raise GameRuleError("Madness cast options changed")
        if intent.choice == "decline":
            from ..rules.discarded_card_exile import pin_discarded_madness_arrival

            exile_counter = card.zone_change_counter
            self.move_card(
                card.object_id,
                "graveyard",
                reason="Madness cast declined",
                semantic_events=True,
            )
            pin_discarded_madness_arrival(self, card, exile_counter)
            return
        if not options:
            raise GameRuleError("The Madness cast is not currently payable")
        response = dict(thaw_value(intent.response))
        requested_face = str(response.get("face") or "") or None
        matches = [
            option
            for option in options
            if requested_face is None or option.get("face") == requested_face
        ]
        if len(matches) != 1:
            raise GameRuleError("Select one current Madness cast option")
        before_stack_refs = {value.ref for value in self.state.stack}
        response.update(
            {
                "card": card.ref,
                "from": "exile",
                "cost_option": FixedCastLifecycleKind.MADNESS.value,
                "auto_pay": True,
            }
        )
        if matches[0].get("face") is not None:
            response["face"] = matches[0]["face"]
        self._cast(
            intent.actor,
            response,
            authorized_from_zone="exile",
            authorized_cost_option=intent.lifecycle.fixed_cost_option(),
            ignore_priority=True,
            ignore_timing=True,
            during_resolution=True,
        )
        cast_item = next(
            (
                value
                for value in reversed(self.state.stack)
                if value.ref not in before_stack_refs
                and value.kind == "spell"
                and value.card_object_id == card.object_id
            ),
            None,
        )
        if cast_item is None:
            raise StateInvariantError("The Madness choice created no spell")

    def _begin_one_shot_exile_cast_choice(
        self,
        *,
        item: StackItem,
        card: CardInstance,
        cleanup_cards: Sequence[CardInstance],
        maximum_mana_value: float | None,
        producer: str,
    ) -> None:
        if producer not in _ONE_SHOT_EXILE_CAST_PRODUCERS:
            raise StateInvariantError("Unsupported one-shot exile-cast producer")
        actor = (storm.require_storm_choice(self, item, card, cleanup_cards)
                 if producer == storm.PRODUCER else item.controller)
        linked_copy = producer == LINKED_EXILE_CAST_PRODUCER
        if linked_copy:
            require_linked_copy_cast(self, item, card, actor=actor)
            if cleanup_cards or maximum_mana_value is not None:
                raise GameRuleError("A linked copy has no search or exile cleanup")
        if producer == LEGENDARY_HAND_REVEAL_PRODUCER:
            require_legendary_exile_choice(self, item, card, cleanup_cards)
            if maximum_mana_value is not None:
                raise GameRuleError("The exiled legendary card has no face-specific cast ceiling")
        options = self._one_shot_exile_cast_options(
            actor=actor,
            card=card,
            producer=producer,
            maximum_mana_value=maximum_mana_value,
            **({"instant_or_sorcery_only": True} if linked_copy else {}),
        )
        if not options:
            raise StateInvariantError("One-shot exile-cast choice requires a current legal cast option")
        cleanup = [_identity(candidate) for candidate in cleanup_cards]
        continuation = SelectionContinuation(
            contract=SelectionContract.NONTARGET_CHOICE,
            operation_id=EXILE_CAST_OPERATION_ID,
            actor=actor,
            state_revision=self.state.revision,
            stack_ref=item.ref,
            source_ref=card.ref,
            visibility="public",
            payload=FrozenMap(
                {
                    "schema_version": 1,
                    "producer": producer,
                    "resolution_stack_id": item.stack_id,
                    "candidate": _identity(card),
                    "cleanup": cleanup,
                    "maximum_mana_value": maximum_mana_value,
                    "options_fingerprint": _options_fingerprint(options),
                }
            ),
        )
        self.permissions.issue(
            kind="selection.exile_cast",
            role="pilot",
            actors=[actor],
            allowed_actions=["choose"],
            payload_by_actor={
                actor: {
                    "stack": item.ref,
                    "card": card.ref,
                    "name": self.display_name(card.object_id),
                    "cast_options": [copy.deepcopy(value) for value in options],
                    "prompt": (
                        "Play this exiled card?" if any(row.get("kind") == "land" for row in options)
                        else "Cast this exiled card without paying its mana cost?"
                    ),
                    "legal_actions": [
                        {
                            "id": "cast",
                            "action": "choose",
                            "choice": "cast",
                            "choice_schema": {
                                "choice": "cast",
                                "cast_options": [
                                    copy.deepcopy(value) for value in options
                                ],
                            },
                        },
                        {
                            "id": "decline",
                            "action": "choose",
                            "choice": "decline",
                            "choice_schema": {"choice": "decline"},
                        },
                    ],
                }
            },
            continuation={"selection": continuation.to_dict()},
        )

    def _decode_one_shot_exile_cast_choice(
        self,
        decision: Any,
    ) -> tuple[SelectionContinuation, dict[str, Any]]:
        try:
            selection = decode_selection_continuation(
                decision.continuation,
                expected_contract=SelectionContract.NONTARGET_CHOICE,
                expected_operation_id=EXILE_CAST_OPERATION_ID,
            )
        except SelectionModelError as exc:
            raise GameRuleError(str(exc)) from exc
        actor = decision.actors[0]
        if selection.actor != actor:
            raise GameRuleError("Exile-cast choice actor changed")
        if selection.state_revision != decision.created_revision:
            raise GameRuleError("Exile-cast choice state revision changed")
        if selection.visibility != "public":
            raise GameRuleError("Exile-cast choice visibility changed")
        payload = thaw_value(selection.payload)
        expected = {
            "schema_version",
            "producer",
            "resolution_stack_id",
            "candidate",
            "cleanup",
            "maximum_mana_value",
            "options_fingerprint",
        }
        if not isinstance(payload, dict) or set(payload) != expected:
            raise GameRuleError("Exile-cast continuation is malformed")
        if payload["schema_version"] != 1:
            raise GameRuleError("Unsupported exile-cast continuation version")
        if payload["producer"] not in _ONE_SHOT_EXILE_CAST_PRODUCERS:
            raise GameRuleError("Exile-cast producer changed")
        return selection, payload

    def _current_exiled_identity(
        self,
        raw: Mapping[str, Any],
    ) -> CardInstance:
        if not isinstance(raw, Mapping) or set(raw) != {
            "object_id",
            "logical_object_id",
            "ref",
            "owner",
        } or any(type(value) is not str or not value.strip() for value in raw.values()):
            raise GameRuleError("Exiled object identity is malformed")
        card = self.state.cards.get(raw["object_id"])
        if card is None or card.zone != "exile" or _identity(card) != dict(raw):
            raise GameRuleError("Exiled object identity changed")
        return card

    def _finish_one_shot_exile_cast_resolution(
        self,
        *,
        item: StackItem,
        producer: str,
        cleanup_cards: Sequence[CardInstance],
        outcome: str,
        candidate_ref: str | None,
        cast_stack_ref: str | None = None,
    ) -> None:
        if producer not in _ONE_SHOT_EXILE_CAST_PRODUCERS:
            raise StateInvariantError("Unsupported one-shot exile-cast producer")
        if producer in {CIPHER_CAST_PRODUCER, PARADIGM_CAST_PRODUCER} and outcome == 'declined' and candidate_ref is not None:
            candidate = next((value for value in self.state.cards.values() if value.ref == candidate_ref), None)
            if candidate is not None and candidate.is_card_copy:
                self.move_card(candidate.object_id, 'outside',
                    reason='Cipher copy cast declined' if producer == CIPHER_CAST_PRODUCER else 'Paradigm copy cast declined', log=False)
        owners = {card.owner for card in cleanup_cards}
        if len(owners) > 1:
            raise StateInvariantError("Exile-cast cleanup must have one owner")
        if cleanup_cards:
            ZoneTransitionOwner(self).move_exiled_cards_to_library_bottom_random(
                [card.object_id for card in cleanup_cards],
                owner=next(iter(owners)),
                randomization_key=item.stack_id,
                reason=("Legendary cast prefix random-bottom cleanup" if producer == LEGENDARY_HAND_REVEAL_PRODUCER
                        else "Hand cast random-bottom cleanup" if producer == storm.PRODUCER
                        else "Cascade random-bottom cleanup"),
            )
        self._remove_resolving_choice_item(item)
        self._log(
            item.controller,
            _one_shot_log_code(producer),
            f"Resolved {item.ref}: {item.label} ({outcome}).",
            {
                "stack": item.ref,
                "candidate": candidate_ref,
                "outcome": outcome,
                "cast_stack": cast_stack_ref,
                "bottom_count": len(cleanup_cards),
            },
            importance=2,
            changed_objects=[card.object_id for card in cleanup_cards],
            changed_players=[item.controller],
        )
        if self._stabilize():
            return
        self._grant_priority(self.state.active_player)

    def _one_shot_exile_selection(self, selection, payload, actor, producer, *, linked_copy, legendary_prefix):
        expected_semantic_key = _one_shot_semantic_key(producer)
        item = next(
            (
                candidate
                for candidate in self.state.stack
                if candidate.ref == selection.stack_ref
                and candidate.stack_id == payload["resolution_stack_id"]
                and (producer == storm.PRODUCER or linked_copy or legendary_prefix or candidate.semantic_key == expected_semantic_key
                     or producer == CIPHER_CAST_PRODUCER
                     and str(candidate.semantic_key or '').startswith(CIPHER_TRIGGER_KEY + ':'))
                and (producer == storm.PRODUCER or candidate.controller == actor)
            ),
            None,
        )
        if item is None:
            raise GameRuleError("The exile-cast trigger is no longer on the stack")
        candidate = self._current_exiled_identity(payload["candidate"])
        if linked_copy:
            require_linked_copy_cast(self, item, candidate, actor=actor)
        cleanup_rows = payload["cleanup"]
        if not isinstance(cleanup_rows, list) or (
            producer == EXILE_CAST_PRODUCER_CASCADE and not cleanup_rows
        ) or (linked_copy and cleanup_rows):
            raise GameRuleError("Exile-cast cleanup identities are malformed")
        cleanup_cards = tuple(
            self._current_exiled_identity(row) for row in cleanup_rows
        )
        if producer == storm.PRODUCER and storm.require_storm_choice(self, item, candidate, cleanup_cards) != actor:
            raise GameRuleError("Only the original caster can cast the shared-type card")
        if legendary_prefix:
            require_legendary_exile_choice(self, item, candidate, cleanup_cards)
        if ((producer == EXILE_CAST_PRODUCER_CASCADE and candidate not in cleanup_cards)
                or candidate.ref != selection.source_ref):
            raise GameRuleError("Exile-cast candidate detached from cleanup")
        return item, candidate, cleanup_cards

    def _complete_one_shot_exile_cast_choice(self, decision: Any) -> None:
        selection, payload = self._decode_one_shot_exile_cast_choice(decision)
        actor = decision.actors[0]
        producer = str(payload["producer"])
        linked_copy = producer == LINKED_EXILE_CAST_PRODUCER
        legendary_prefix = producer == LEGENDARY_HAND_REVEAL_PRODUCER
        item, candidate, cleanup_cards = self._one_shot_exile_selection(
            selection, payload, actor, producer, linked_copy=linked_copy, legendary_prefix=legendary_prefix,
        )
        maximum = payload["maximum_mana_value"]
        if (
            producer == EXILE_CAST_PRODUCER_CASCADE
            and (type(maximum) not in {int, float} or maximum <= 0)
        ) or (producer != EXILE_CAST_PRODUCER_CASCADE and maximum is not None):
            raise GameRuleError("Exile-cast mana-value boundary is malformed")
        options = self._one_shot_exile_cast_options(
            actor=actor,
            card=candidate,
            producer=producer,
            maximum_mana_value=(
                float(maximum) if maximum is not None else None
            ),
            **({"instant_or_sorcery_only": True} if linked_copy else {}),
        )
        if _options_fingerprint(options) != payload["options_fingerprint"]:
            raise GameRuleError("Exile-cast options changed")
        response = decision.responses[actor]
        choice = str(response.get("choice") or response.get("option") or "")
        if choice not in {"cast", "decline"}:
            raise GameRuleError("Choose whether to cast the exiled card")
        if choice == "decline":
            self._finish_one_shot_exile_cast_resolution(
                item=item,
                producer=payload["producer"],
                cleanup_cards=cleanup_cards,
                outcome="declined",
                candidate_ref=candidate.ref,
            )
            return
        cast_response = dict(response.get("cast") or {})
        cast_response.update(
            {
                key: copy.deepcopy(value)
                for key, value in response.items()
                if key not in {"action", "cast", "choice", "choice_schema", "option"}
            }
        )
        if (linked_copy or legendary_prefix or producer == storm.PRODUCER) and (
            cast_response.get("card", candidate.ref) != candidate.ref
            or type(cast_response.get("x", 0)) is not int or cast_response.get("x", 0) != 0
        ):
            raise GameRuleError("This free cast requires the offered card and zero X")
        requested_face = str(cast_response.get("face") or "") or None
        requested_option = str(cast_response.get("cost_option") or "") or None
        matches = [
            option
            for option in options
            if (requested_face is None or option.get("face") == requested_face)
            and (requested_option is None or option.get("id") == requested_option)
        ]
        if len(matches) != 1:
            raise GameRuleError("Select one current exile-cast option")
        selected_option = matches[0]
        if selected_option.get("kind") == "land":
            from ..rules.library_selection import LibrarySelectionObjectIdentity
            from ..semantic_choices.fixed_top_exile import _land_play_intent
            from ..semantic_choices.model import SemanticChoiceError

            if (producer != SUSPEND_EXILE_CAST_PRODUCER or cleanup_cards
                    or item.source_object_id != candidate.object_id
                    or item.context.get("source_logical_object_id") != candidate.logical_object_id
                    or self.state.stack[-1] is not item):
                raise GameRuleError("The suspended land no longer matches its trigger")
            identity = LibrarySelectionObjectIdentity(
                candidate.object_id, candidate.logical_object_id, candidate.ref,
            )
            try:
                intent = _land_play_intent(actor, item.ref, identity, selected_option, cast_response)
            except SemanticChoiceError as exc:
                raise GameRuleError(str(exc)) from exc
            # Intrinsic triggers bypass the generic resolving-effects loop.
            item.context["currently_resolving"] = True
            self._play_land(actor, {}, resolving=intent)
            self._finish_one_shot_exile_cast_resolution(
                item=item, producer=producer, cleanup_cards=(),
                outcome="played_land", candidate_ref=candidate.ref,
            )
            return
        before_stack_refs = {candidate_item.ref for candidate_item in self.state.stack}
        cast_response.update(
            {
                "card": candidate.ref,
                "from": "exile",
                "auto_pay": True,
                "cost_option": selected_option.get("id"),
            }
        )
        if selected_option.get("face") is not None:
            cast_response["face"] = selected_option["face"]
        self._cast(
            actor,
            cast_response,
            authorized_from_zone="exile",
            force_without_mana_cost=True,
            ignore_priority=True,
            ignore_timing=True,
            during_resolution=True,
        )
        cast_item = next(
            (
                candidate_item
                for candidate_item in reversed(self.state.stack)
                if candidate_item.ref not in before_stack_refs
                and candidate_item.kind == "spell"
                and candidate_item.card_object_id == candidate.object_id
            ),
            None,
        )
        if cast_item is None:
            raise StateInvariantError("The exile-cast choice created no spell")
        if producer == SUSPEND_EXILE_CAST_PRODUCER and type_line_has_card_type(
                str(self._effective_card_data(candidate).get("type_line", "")), "creature"):
            cast_item.context[SUSPEND_HASTE_CONTEXT_FIELD] = copy.deepcopy(
                item.context.get("suspend_spec")
            )
        self._finish_one_shot_exile_cast_resolution(
            item=item,
            producer=payload["producer"],
            cleanup_cards=tuple(
                card for card in cleanup_cards if card is not candidate
            ),
            outcome="cast",
            candidate_ref=candidate.ref,
            cast_stack_ref=cast_item.ref,
        )


__all__ = [
    "EXILE_CAST_OPERATION_ID",
    "EXILE_CAST_PRODUCER_CASCADE",
    "OneShotExileCastChoiceOwnerMixin",
    "mana_value_of_cost",
]
