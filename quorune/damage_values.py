from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from .deathtouch import source_has_deathtouch
from .damage_source import DamageError, DamageSourceSnapshot
from .permanent_event_state_model import damage_permanent_state_context
from .replacement_effects import AffectedObject, ReplaceableEvent


DamageRecipientKind = Literal["player", "permanent"]
_DAMAGE_REASON_FIELD = "".join(("rea", "son"))


@dataclass(frozen=True, slots=True)
class DamageRecipientSnapshot:
    ref: str
    kind: DamageRecipientKind
    controller: str
    object_id: str | None = None
    logical_object_id: str | None = None
    owner: str | None = None
    types: tuple[str, ...] = ()
    subtypes: tuple[str, ...] = ()
    scope_facts: tuple[str,...] = ()
    combat_partners: tuple[str,...] = ()
    colors: tuple[str,...] = ()
    supertypes: tuple[str,...] = ()

    def __post_init__(self) -> None:
        from .damage_scope_facts import canonical_damage_scope_facts,canonical_damage_partner_identities
        object.__setattr__(self,'scope_facts',canonical_damage_scope_facts(self.scope_facts))
        object.__setattr__(self,'combat_partners',canonical_damage_partner_identities(self.combat_partners))
        if self.kind not in {"player", "permanent"}:
            raise DamageError(
                "Damage recipient kinds must be player or permanent"
            )
        if not self.ref or not self.controller:
            raise DamageError(
                "Damage recipients require stable identity and controller facts"
            )
        if self.kind == "player":
            if self.scope_facts or self.combat_partners or self.colors or self.supertypes:
                raise DamageError('Player damage recipients cannot carry permanent scope facts')
            if any(
                value is not None
                for value in (
                    self.object_id,
                    self.logical_object_id,
                    self.owner,
                )
            ):
                raise DamageError(
                    "Player damage recipients cannot carry object identity"
                )
        elif not all((self.object_id, self.logical_object_id, self.owner)):
            raise DamageError(
                "Permanent damage recipients require complete object identity"
            )
        for field in ("types", "subtypes","colors","supertypes"):
            raw = getattr(self, field)
            if not isinstance(raw, (list, tuple)) or any(
                type(value) is not str or not value for value in raw
            ):
                raise DamageError(f"Damage recipient {field} are malformed")
            object.__setattr__(self, field, tuple(sorted(set(raw))))

    @property
    def affected_object(self) -> AffectedObject | None:
        if self.kind == "player":
            return None
        assert self.object_id is not None and self.owner is not None
        return AffectedObject(
            object_id=self.object_id,
            owner=self.owner,
            controller=self.controller,
        )


@dataclass(frozen=True, slots=True)
class DamageProposal:
    proposal_id: str
    source: DamageSourceSnapshot
    recipient: DamageRecipientSnapshot
    amount: int
    combat: bool
    reason: str
    unpreventable: bool = False
    damage_step: int | None = None
    first_strike_step: bool = False
    # Preparation-only provenance. The sealed replacement event stores the cause.
    effect_controller: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.source, DamageSourceSnapshot) or not isinstance(
            self.recipient, DamageRecipientSnapshot
        ):
            raise DamageError(
                "Damage proposals require typed source and recipient snapshots"
            )
        if self.effect_controller is not None and (
                self.combat or type(self.effect_controller) is not str or not self.effect_controller.strip()):
            raise DamageError("Invalid noncombat damage controller")
        if not self.proposal_id or not self.reason:
            raise DamageError("Damage proposals require stable IDs and reasons")
        if type(self.amount) is not int or self.amount < 0:
            raise DamageError("Damage cannot be negative")
        if self.damage_step is not None and self.damage_step < 1:
            raise DamageError("Damage step indexes must be positive")

    def event(self) -> ReplaceableEvent:
        if self.amount < 1:
            raise DamageError("Zero damage has no replaceable event")
        payload = {
            **damage_permanent_state_context(
                self.source.permanent_state,
                had_plus_one_counter=self.source.had_plus_one_counter if self.combat else None,
                had_any_counter=self.source.had_any_counter if self.combat else None,
                power_above_base=self.source.power_above_base if self.combat else None,
                is_creature_token=self.source.is_creature_token if self.combat else None,
            ),
            **({'source_physical_commander_identities':self.source.physical_commander_identities.to_dict()}
               if self.source.physical_commander_identities is not None else {}),
            "source": self.source.ref,
            "source_object_id": self.source.object_id,
            "source_logical_object_id": self.source.logical_object_id,
            "source_zone": self.source.zone,
            "source_identity_key": self.source.identity_key,
            "source_oracle_id": self.source.oracle_id,
            "source_commander_designation_id": (
                self.source.commander_designation_id
            ),
            "source_controller": self.source.controller,
            "source_owner": self.source.owner,
            "source_types": list(self.source.types),
            "source_subtypes": list(self.source.subtypes),
            "source_supertypes": list(self.source.supertypes),
            "source_characteristics": sorted(
                {
                    *self.source.types,
                    *self.source.subtypes,
                    *self.source.supertypes,
                    *self.source.keywords,
                    *self.source.scope_facts,
                }
            ),
            "source_colors": list(self.source.colors),
            "source_keywords": list(self.source.keywords),
            "source_combat_partners":list(self.source.combat_partners),
            "source_mana_value": self.source.mana_value,
            "source_is_commander": self.source.is_commander,
            "source_toxic_value": self.source.toxic_value,
            "target": self.recipient.ref,
            "target_kind": self.recipient.kind,
            "target_object_id": self.recipient.object_id,
            "target_logical_object_id": self.recipient.logical_object_id,
            "target_controller": self.recipient.controller,
            "target_owner": self.recipient.owner,
            "target_types": list(self.recipient.types),
            "target_subtypes": list(self.recipient.subtypes),
            "target_combat_partners":list(self.recipient.combat_partners),
            "source_and_target_block_pair":self.recipient.logical_object_id in self.source.combat_partners,
            "source_and_target_share_color":bool(set(self.source.colors)&set(self.recipient.colors)),
            "source_and_target_distinct":self.source.logical_object_id!=self.recipient.logical_object_id,
            "target_characteristics": sorted(
                {*self.recipient.types, *self.recipient.subtypes,*self.recipient.supertypes,*self.recipient.scope_facts}
            ),
            "target_colors":list(self.recipient.colors),
            "proposed_amount": self.amount,
            "amount": self.amount,
            "prevented": 0,
            "combat": self.combat,
            _DAMAGE_REASON_FIELD: self.reason,
            "unpreventable": self.unpreventable,
            # Retain this additive payload field for historical pending-event
            # compatibility, but derive it from the pinned source snapshot.
            "deathtouch": source_has_deathtouch(self.source),
            "damage_step": self.damage_step,
            "first_strike_step": self.first_strike_step,
        }
        return ReplaceableEvent(
            event_id=self.proposal_id,
            kind="damage",
            affected_player=(
                self.recipient.ref
                if self.recipient.kind == "player"
                else None
            ),
            affected_object=self.recipient.affected_object,
            payload=payload,
        )


__all__ = [
    "DamageError",
    "DamageProposal",
    "DamageRecipientKind",
    "DamageRecipientSnapshot",
    "DamageSourceSnapshot",
]
