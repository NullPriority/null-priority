"""Control, designations, tokens and changes to permanent characteristics."""

from __future__ import annotations
from .token_creation_intents import execute_controlled_token_copy_intent, execute_token_creation_intent
from ..semantic_runtime.control_intents import (
    DirectionalControlIntent,
    GainControlIntent,
    GainControlSetIntent,
    GainSpellControlIntent,
    ExchangePermanentControlIntent,
    GiveControlIntent,
    GiveControlSetIntent,
    RestoreOwnerControlIntent,
)
from ..continuous_effect_state import ResolutionEffectSource
from ..errors import GameRuleError
from ..destruction_sets import DestructionSetError, resolve_destruction_set
from ..permanent_designations import (
    BecomeMonstrousRequest,
    BecomeRenownedRequest,
    PermanentDesignationError,
    become_monstrous,
    become_renowned,
)
from ..replacement.immutable import thaw_value
from ..semantic_runtime import (
    AddSubtypeIntent,
    BecomeMonstrousIntent,
    BecomeRenownedIntent,
    CopyControlledTokensIntent,
    DestroyPermanentSetIntent,
    CreateTokenIntent,
    GrantZoneObjectKeywordIntent,
    SetCardDesignationIntent,
)
from ..zone_object_keyword_grants import ZoneObjectKeywordGrantError, commit_zone_object_keyword_grant
from ..zone_object_subtype_grants import ZoneObjectSubtypeGrantError, commit_zone_object_subtype_addition

_REASON_FIELD = 'reason'


class PermanentIntentMixin:
    def gain_control_intent(self, intent: GainControlIntent | GiveControlIntent | GainSpellControlIntent):
        from ..control_effects import ControlEffectError, execute_single_control_intent

        try:
            return execute_single_control_intent(self, intent)
        except ControlEffectError as exc:
            raise GameRuleError(str(exc)) from exc

    def gain_control_set_intent(self, intent: GainControlSetIntent | GiveControlSetIntent
                                | RestoreOwnerControlIntent | ExchangePermanentControlIntent | DirectionalControlIntent):
        from ..control_effects import (
            ControlEffectError, execute_control_set, execute_owner_control_restoration,
            execute_permanent_control_exchange, execute_recipient_control_set,
        )
        try:
            if isinstance(intent, DirectionalControlIntent):
                from ..rules.directional_control import execute_directional_control

                return execute_directional_control(self, intent)
            if isinstance(intent, ExchangePermanentControlIntent):
                return execute_permanent_control_exchange(self, intent)
            if isinstance(intent,RestoreOwnerControlIntent):return execute_owner_control_restoration(self,intent)
            if isinstance(intent,GiveControlSetIntent):return execute_recipient_control_set(self,intent)
            return execute_control_set(self,intent)
        except ControlEffectError as exc:
            raise GameRuleError(str(exc)) from exc

    def affected_permanent_active_seats(self) -> tuple[str, ...]:
        return tuple(self.active_seats)

    def affected_permanent_apnap_order(self) -> tuple[str, ...]:
        return tuple(self.apnap_order())

    def affected_permanent_object_rows(self, actor: str):
        return tuple(self._semantic_choice_object_rows(actor))

    def destroy_permanent_set_intent(
        self,
        intent: DestroyPermanentSetIntent,
    ):
        try:
            return resolve_destruction_set(
                self,
                actor=intent.actor,
                ordered_exclusion=intent.ordered_exclusion,
                followup=intent.followup,
                excluded_created_tokens=intent.excluded_created_tokens,
                spec=intent.spec,
                reason=intent.reason,
                source_ref=intent.source_ref,
                regeneration_prohibited=intent.regeneration_prohibited,
                replacement_selections=tuple(
                    thaw_value(value)
                    for value in intent.replacement_selections
                ),
            )
        except DestructionSetError as exc:
            raise GameRuleError(str(exc)) from exc

    def set_card_designation_intent(
        self,
        intent: SetCardDesignationIntent,
    ) -> str:
        if (
            intent.apply_as_subtype
            and intent.designation != "chosen_creature_type"
        ):
            raise GameRuleError(
                "Only a chosen creature type may become a subtype"
            )
        card = self._resolve_object(intent.actor, intent.object_ref)
        annotation_key = intent.designation
        if intent.land_name_scope is not None:
            from ..rules.resolved_land_name import DESIGNATION_FIELD, land_name_designation_fact, program_dependencies

            original, semantic_key = intent.land_name_scope
            program = self.semantics.get(semantic_key)
            if (card.zone != "battlefield" or card.logical_object_id != original or program is None
                    or not self.semantic_program_is_current_trusted(program) or not program_dependencies(program)):
                raise GameRuleError("The linked land-name choice lost its original entry scope")
            card.annotations[DESIGNATION_FIELD] = land_name_designation_fact(card, program, intent.value)
        note = annotation_key == "last_noted_mana_type"
        value = intent.value
        if note:
            from ..rules.noted_mana import linked_note

            value = linked_note(self, card, intent.noted_charge_key, intent.value)
        card.annotations[annotation_key] = value
        if intent.apply_as_subtype:
            card.annotations["chosen_creature_type_adds_subtype"] = True
        event_code, detail_key = {
            "chosen_name": ("card.name.chosen", "card_name"),
            "chosen_color": ("color.chosen", "color"),
            "chosen_number": ("number.chosen", "number"),
            "chosen_creature_type": ("creature_type.chosen", "creature_type"),
            "chosen_basic_land_type": ("land_type.chosen", "basic_land_type"),
            "chosen_faction": ("faction.chosen", "faction"),
            "chosen_jeskai_temur_faction": ("faction.chosen", "faction"),
            "chosen_temur_sultai_faction": ("faction.chosen", "faction"),
            "last_noted_mana_type": ("mana.type.noted", "mana_type"),
        }[annotation_key]
        self._log(
            intent.actor,
            event_code,
            f"{intent.actor} {'noted' if note else 'chose'} {intent.value} for {card.ref}.",
            {
                "source": card.ref,
                detail_key: intent.value,
                "reason": intent.reason,
            },
            importance=2,
            changed_objects=[card.object_id],
        )
        return intent.value

    def become_monstrous_intent(
        self,
        intent: BecomeMonstrousIntent,
    ):
        try:
            return become_monstrous(
                self,
                BecomeMonstrousRequest(
                    actor=intent.actor,
                    object_id=intent.object_id,
                    object_ref=intent.object_ref,
                    logical_object_id=intent.logical_object_id,
                    value=intent.value,
                    reason=intent.reason,
                ),
            )
        except PermanentDesignationError as exc:
            raise GameRuleError(str(exc)) from exc

    def become_renowned_intent(
        self,
        intent: BecomeRenownedIntent,
    ):
        try:
            return become_renowned(
                self,
                BecomeRenownedRequest(
                    actor=intent.actor,
                    object_id=intent.object_id,
                    object_ref=intent.object_ref,
                    logical_object_id=intent.logical_object_id,
                    reason=intent.reason,
                ),
            )
        except PermanentDesignationError as exc:
            raise GameRuleError(str(exc)) from exc

    def create_token_intent(
        self,
        intent: CreateTokenIntent,
    ) -> tuple[str, ...]:
        return execute_token_creation_intent(self, intent)

    def copy_controlled_tokens_intent(
        self,
        intent: CopyControlledTokensIntent,
    ) -> tuple[str, ...]:
        return execute_controlled_token_copy_intent(self, intent)

    def add_subtype_intent(self, intent: AddSubtypeIntent) -> str:
        card = self._resolve_object(
            intent.actor,
            intent.object_ref,
            zones={"battlefield"},
        )
        try:
            effect = commit_zone_object_subtype_addition(
                self,
                card=card,
                source=ResolutionEffectSource(
                    stack_ref=intent.source.stack_ref,
                    object_id=intent.source.object_id,
                    logical_object_id=intent.source.logical_object_id,
                    card_ref=intent.source.card_ref,
                ),
                subtype=intent.subtype,
            )
        except ZoneObjectSubtypeGrantError as exc:
            raise GameRuleError(str(exc)) from exc
        self._log(
            intent.actor,
            "permanent.subtype",
            (
                f"{card.ref} became a {intent.subtype} in addition to its "
                "other types."
            ),
            {
                "object": card.ref,
                "subtype": intent.subtype,
                "continuous_effect": effect.effect_id,
                "reason": intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
        return card.ref

    def grant_zone_object_keyword_intent(
        self,
        intent: GrantZoneObjectKeywordIntent,
    ) -> str | tuple[str, ...]:
        source = ResolutionEffectSource(
            stack_ref=intent.source.stack_ref, object_id=intent.source.object_id,
            logical_object_id=intent.source.logical_object_id, card_ref=intent.source.card_ref,
        )
        if intent.controlled_creature_set:
            from ..zone_object_keyword_grants import commit_controlled_creature_indestructible

            try:
                return commit_controlled_creature_indestructible(self, actor=intent.actor,
                    source=source, reason=intent.reason)
            except ZoneObjectKeywordGrantError as exc:
                raise GameRuleError(str(exc)) from exc
        card = self._resolve_object(
            intent.actor,
            intent.object_ref,
            zones={"battlefield"},
        )
        if card.phased_out:
            raise GameRuleError(
                "Zone-object keyword grants require a phased-in target"
            )
        try:
            commit_zone_object_keyword_grant(
                self,
                card=card,
                source=source,
                keyword=intent.keyword,
            )
        except ZoneObjectKeywordGrantError as exc:
            raise GameRuleError(str(exc)) from exc
        self._log(
            intent.actor,
            "permanent.keyword",
            (
                f"{card.ref} gained {intent.keyword.title()} for this "
                "battlefield incarnation."
            ),
            {
                "object": card.ref,
                "keyword": intent.keyword,
                "duration": "zone_object",
                _REASON_FIELD: intent.reason,
            },
            importance=1,
            changed_objects=[card.object_id],
        )
        return card.ref
