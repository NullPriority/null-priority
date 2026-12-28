from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Protocol

from ..characteristic_evaluation import type_parts
from ..characteristic_read_frames import characteristic_read_method

from ..attachments import (
    attachment_source_allowed,
    validate_attachment_sources,
    attach_objects,
    renew_attachment_stickers,
    artifact_recipient_types,
    attach_to_player,
    attachment_target_ref,
    current_protection_attachment,
    detach_object,
)
from ..model import CardInstance
from ..continuous_effect_model import ContinuousObjectIdentity
from ..protection import (
    ProtectionSource,
    ProtectionVerdict,
    protection_verdict,
)
from ..targets import TargetGroup
from ..target_restrictions import other_aura_prohibited
from ..target_protection_engine_adapter import (
    player_protection_allows_attachment,
)
from ..util import unique_preserving_order
from .grammar import is_aura_type_line
from .model import (
    AuraEntryChoiceRequired,
    AuraEntryOutcome,
    AuraEntryPlan,
    AuraRuleError,
    EnchantSpec,
    LinkedGraveyardCreatureEnchantSpec,
    SimpleEnchantSpec,
    TypedEnchantSpec,
    AuraZoneMovePreflight,
    enchant_spec_from_dict,
)


class AuraRuntimeHost(Protocol):
    state: Any

    def _effective_card_data(self, card: Any) -> Mapping[str, Any]: ...

    def _target_candidate_rows(
        self, controller: str, group: TargetGroup
    ) -> list[dict[str, Any]]: ...

    def _target_row_matches(
        self,
        controller: str,
        group: TargetGroup,
        row: Mapping[str, Any],
        *,
        source_ref: str | None,
        as_target: bool = True,
    ) -> bool: ...

    def _compiled_enchant_spec(
        self,
        card: CardInstance,
        *,
        face_name: str | None = None,
    ) -> EnchantSpec | None: ...

    def _next_zone_timestamp(self) -> int: ...

    def _require_seat(self, seat: str, *, in_game: bool = False) -> Any: ...

    def card_record(self, card: Any) -> Any: ...

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: Mapping[str, Any] | None = None,
        *,
        visibility: Iterable[str] | None = None,
        importance: int = 1,
        changed_objects: Iterable[str] | None = None,
        changed_players: Iterable[str] | None = None,
    ) -> Any: ...


def _protection_allows_attachment(
    host: AuraRuntimeHost,
    aura: CardInstance,
    target: CardInstance,
    *, controller: str, source_data: Mapping[str, Any] | None = None,
) -> bool:
    from ..protection_attachment_exceptions import simultaneous_attachment_protection_sources

    aura_data = host._effective_card_data(aura) if source_data is None else source_data
    relation = current_protection_attachment(
        host.state.cards, aura, target, players=getattr(host.state, "players", None),
    )
    verdict = protection_verdict(
        host._effective_card_data(target),
        ProtectionSource.from_characteristics(aura_data),
        source_player=controller,
        retaining_aura=relation.incarnation if relation is not None else None,
        retaining_attachment=relation,
        simultaneous_sources=simultaneous_attachment_protection_sources(host.state, aura),
    )
    return verdict is ProtectionVerdict.ALLOWED


def aura_target_identities(host: AuraRuntimeHost, refs: tuple[str, ...]) -> dict[str, str]:
    # Keep private identity data out of actor-facing references.
    from ..attachments import attachment_player_matches

    wanted = set(refs)
    identities = {}
    for ref in wanted:
        if ref in host.state.players:
            player = host.state.players[ref]
            if not attachment_player_matches(player, ref) or not player.in_game:
                raise AuraRuleError("Aura player identity changed")
            identities[ref] = "player:" + ref
    for card in host.state.cards.values():
        if card.ref in wanted:
            if host.state.cards.get(card.object_id) is not card or card.ref in identities:
                raise AuraRuleError("Ambiguous Aura target reference")
            identities[card.ref] = "object:" + card.logical_object_id
    if len(identities) != len(wanted):
        raise AuraRuleError("Aura entry target left before attachment")
    return {ref: identities[ref] for ref in refs}


@characteristic_read_method
def legal_aura_target_refs(
    host: AuraRuntimeHost,
    aura: CardInstance,
    spec: EnchantSpec,
    *,
    controller: str,
    as_target: bool,
    prospective_type_line: str | None = None,
    prospective_characteristics: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    # CR 303.4d, 310.10 apply before dispatch to player or object rows.
    source_data = (host._effective_card_data(aura) if prospective_characteristics is None
                   else prospective_characteristics)
    if prospective_type_line is not None:
        source_data = {**source_data, "type_line": prospective_type_line}
    types, subtypes, _ = type_parts(str(source_data.get("type_line") or ""))
    if not attachment_source_allowed(types, subtypes, enchanting=True):
        return ()
    # A dual-role Aura must also be able to equip or fortify its host.
    # Check prospective entry here, before a zone or relation is committed.
    required = artifact_recipient_types(subtypes)
    group = TargetGroup.from_mapping(spec.target_schema(aura))
    refs: list[str] = []
    for row in host._target_candidate_rows(controller, group):
        target = row.get("card")
        if required:
            if not isinstance(target, CardInstance) or target.zone != "battlefield":
                continue
            target_types, _, _ = type_parts(str(host._effective_card_data(target).get("type_line") or ""))
            if not required.issubset(target_types):
                continue
        if isinstance(target, CardInstance):
            if (target.object_id == aura.object_id or target.phased_out
                    or host.state.cards.get(target.object_id) is not target
                    or row.get("ref") != target.ref):
                continue
            if (
                isinstance(spec, LinkedGraveyardCreatureEnchantSpec)
                and not spec.linked_target_allows(aura, target)
            ):
                continue
        elif (row.get("category") != "player"
              or row.get("ref") not in host.state.players
              or not host.state.players[row["ref"]].in_game):
            continue
        elif not player_protection_allows_attachment(
            host,
            str(row["ref"]),
            aura=aura,
            controller=controller,
            source_data=source_data,
        ):
            continue
        if not host._target_row_matches(
            controller,
            group,
            row,
            source_ref=aura.ref,
            as_target=as_target,
        ):
            continue
        if (
            isinstance(target, CardInstance)
            and target.zone == "battlefield"
            and (other_aura_prohibited(host, aura, target)
                 or not _protection_allows_attachment(
                     host, aura, target, controller=controller, source_data=source_data
                 ))
        ):
            continue
        refs.append(str(row["ref"]))
    candidates = tuple(unique_preserving_order(refs))
    # Reject conflicting public identities before exposing a chooser or
    # treating a player and an object as one legal destination.
    if candidates:
        aura_target_identities(host, candidates)
    return candidates


def compiled_enchant_specs(
    host: AuraRuntimeHost,
    aura: CardInstance,
    *,
    face_name: str | None = None,
) -> tuple[EnchantSpec, ...]:
    """CR 702.5c: return all independent Enchant specs on an Aura."""
    multi = getattr(host, "_compiled_enchant_specs", None)
    if callable(multi):
        specs = tuple(
            spec
            for spec in multi(aura, face_name=face_name)
            if spec is not None
        )
        return specs
    spec = host._compiled_enchant_spec(aura, face_name=face_name)
    return (spec,) if spec is not None else ()


@characteristic_read_method
def legal_aura_target_refs_for_specs(
    host: AuraRuntimeHost,
    aura: CardInstance,
    specs: Iterable[EnchantSpec],
    *,
    controller: str,
    as_target: bool,
    prospective_type_line: str | None = None,
    prospective_characteristics: Mapping[str, Any] | None = None,
) -> tuple[str, ...]:
    """CR 702.5c: legal refs must satisfy every Enchant ability on the Aura."""
    spec_tuple = tuple(specs)
    if not spec_tuple:
        return ()
    common: tuple[str, ...] | None = None
    for spec in spec_tuple:
        refs = legal_aura_target_refs(
            host,
            aura,
            spec,
            controller=controller,
            as_target=as_target,
            prospective_type_line=prospective_type_line,
            prospective_characteristics=prospective_characteristics,
        )
        if common is None:
            common = refs
        else:
            allowed = set(refs)
            common = tuple(ref for ref in common if ref in allowed)
        if not common:
            return ()
    return common or ()


def simple_aura_attachment_is_legal(
    host: AuraRuntimeHost,
    aura: CardInstance,
) -> bool | None:
    if aura.attached_to is None:
        return False
    specs = compiled_enchant_specs(host, aura)
    if not specs:
        return None
    target_ref = attachment_target_ref(
        host.state.cards,
        host.state.players,
        aura,
    )
    if target_ref is None:
        return False
    return target_ref in legal_aura_target_refs_for_specs(
        host,
        aura,
        specs,
        controller=aura.controller,
        as_target=False,
    )


_REANIMATING_AURA_DEPARTURE = "aura.reanimation.source_departure"


def reanimate_graveyard_attachment(host, aura, *, actor, reason, effect):
    """Return the Aura's enchanted card and bind its actual battlefield arrival."""
    from ..errors import GameRuleError

    spec = host._compiled_enchant_spec(aura)
    if not isinstance(spec, LinkedGraveyardCreatureEnchantSpec) or spec.link_annotation != effect.get("link_annotation"):
        raise GameRuleError("Graveyard Aura return requires its linked Enchant descriptor")
    creature = host.state.cards.get(aura.attached_to)
    if (
        creature is None
        or creature.zone != "graveyard"
        or aura.object_id not in creature.attachments
        or creature.ref not in legal_aura_target_refs(host, aura, spec, controller=aura.controller, as_target=False)
    ):
        return None
    return return_linked_graveyard_creature(host, aura, creature, spec, actor=actor, reason=reason, effect=effect)


def return_linked_graveyard_creature(host, aura, creature, spec, *, actor, reason, effect):
    from ..trigger_processing import schedule_delayed_trigger

    previous_incarnation = creature.zone_change_counter
    returned = host.move_card(
        creature.object_id,
        "battlefield",
        controller=actor,
        putting_player=actor,
        reason=reason,
        semantic_events=True,
        replacement_selections=tuple(effect.get("_replacement_selections", ())),
    )
    arrived = (
        returned is not None and returned.zone == "battlefield"
        and returned.object_id == creature.object_id
        and returned.zone_change_counter == previous_incarnation + 1
    )
    link = ContinuousObjectIdentity(returned.object_id, returned.logical_object_id).to_dict() if arrived else None
    aura.annotations[spec.link_annotation] = link
    if not arrived:
        if aura.attached_to is not None:
            detach_object(host.state.cards, aura, players=host.state.players)
        return None

    schedule_delayed_trigger(
        host,
        controller=actor,
        label="Sacrifice the creature returned by the Aura",
        event_kind=_REANIMATING_AURA_DEPARTURE,
        condition={"source_incarnation": aura.logical_object_id},
        source_object_id=aura.object_id,
        source_logical_object_id=aura.logical_object_id,
        referred_object_ids=(returned.object_id,),
        stack_template={"context": {"dynamic_effects": [{
            "op": "sacrifice_if_present",
            "card": returned.ref,
            "object_identity": {**link, "object_ref": returned.ref},
            "current_controller_sacrifices": True,
            "sacrifice_replacement_resume": True,
        }]}},
    )
    attached = returned.ref in legal_aura_target_refs(host, aura, spec, controller=aura.controller, as_target=False)
    if attached:
        transition = attach_objects(
            host.state.cards, aura, returned,
            source_timestamp=host._next_zone_timestamp(), players=host.state.players,
        )
        renew_attachment_stickers(host, aura, transition)
    host._log(
        actor, str(effect.get("event_code") or "aura.reanimate"),
        f"{actor} returned {returned.ref} with {aura.ref}.",
        {"aura": aura.ref, "creature": returned.ref, "attached": attached},
        importance=2,
        changed_objects=[aura.object_id, returned.object_id],
        changed_players=[actor],
    )
    return returned.ref


def collect_reanimating_aura_departure(host, occurrence, pending) -> None:
    """Place the once-only delayed ability for the departed Aura incarnation."""
    from ..trigger_processing import TriggerProcessingOwner

    if not host.state.delayed_triggers:
        return
    owner = TriggerProcessingOwner(host)
    for trigger in owner.matching_delayed_triggers(
        _REANIMATING_AURA_DEPARTURE,
        {"source_incarnation": occurrence.previous_logical_object_id},
    ):
        pending.append(owner.materialize_delayed_trigger(trigger))


def effect_aura_target_ref(effect: Mapping[str, Any]) -> str | None:
    """Reserve None for an omitted choice. An explicit null is undefined (303.4i)."""
    if "_aura_target_ref" not in effect:
        return None
    ref = effect["_aura_target_ref"]
    if ref is None:
        return ""
    if type(ref) is not str or not ref:
        from ..errors import GameRuleError

        raise GameRuleError("Reanimation Aura target is malformed")
    return ref


def aura_choice_refs(host, controller: str, refs: tuple[str, ...]) -> tuple[str, ...]:
    """CR 801.5a applies to choices, never to continuing attachment legality."""
    from ..rules.influence import ChoiceKind, InfluenceChoice, influence_snapshot

    ring = influence_snapshot(host.state)
    if ring is None:
        return refs
    wanted = set(refs)
    objects = {card.ref: card for card in host.state.cards.values() if card.ref in wanted}
    players = InfluenceChoice(controller, controller, ChoiceKind.PLAYER)
    cards = InfluenceChoice(controller, controller, ChoiceKind.OBJECT)
    return tuple(ref for ref in refs if (
        players.authorize(ring, ref) if ref in host.state.players
        else ref in objects and cards.authorize(ring, objects[ref])
    ))


def prepare_aura_entry(
    host: AuraRuntimeHost,
    aura: CardInstance,
    *,
    spec: EnchantSpec,
    controller: str,
    target_ref: str | None,
    resolving_as_spell: bool,
    prospective_type_line: str | None = None,
    prospective_characteristics: Mapping[str, Any] | None = None,
) -> AuraEntryPlan:
    if not isinstance(
        spec,
        (
            SimpleEnchantSpec,
            TypedEnchantSpec,
            LinkedGraveyardCreatureEnchantSpec,
        ),
    ):
        raise AuraRuleError(
            "Aura entry requires one trusted compiled Enchant descriptor"
        )
    legal = legal_aura_target_refs(
        host,
        aura,
        spec,
        controller=controller,
        as_target=resolving_as_spell,
        prospective_type_line=prospective_type_line,
        prospective_characteristics=prospective_characteristics,
    )
    if not resolving_as_spell and target_ref is None:
        legal = aura_choice_refs(host, controller, legal)
    identity = {
        "source_object_id": aura.object_id,
        "source_logical_object_id": aura.logical_object_id,
        "source_zone": aura.zone,
        "controller": controller,
        "spec": spec,
        "legal_target_refs": legal,
    }
    if type(target_ref) is str and target_ref and target_ref in legal:
        return AuraEntryPlan(
            **identity,
            outcome=AuraEntryOutcome.ENTER_ATTACHED,
            target_ref=target_ref,
            target_identity=aura_target_identities(host, (target_ref,))[target_ref],
        )
    # CR 303.4f-i. Origin determines where a failed entry goes. Only
    # unspecified, nonspell attachment with candidates can request a choice.
    may_choose = not resolving_as_spell and target_ref is None and bool(legal)
    if aura.zone == "stack" and not may_choose:
        return AuraEntryPlan(
            **identity,
            outcome=AuraEntryOutcome.MOVE_TO_GRAVEYARD,
        )
    pending = AuraEntryPlan(
        **identity,
        outcome=AuraEntryOutcome.REMAIN_IN_ZONE,
    )
    if not may_choose:
        return pending
    raise AuraEntryChoiceRequired(pending)


def prepare_face_up_attachment(host, aura, target_ref: str) -> AuraEntryPlan:
    """CR 303.4k. Read the provisional face inside the flip transaction."""
    from ..errors import GameRuleError

    if (aura.face_down or aura.zone != "battlefield" or aura.attached_to is not None
            or type(target_ref) is not str or not target_ref.strip()):
        raise GameRuleError("Invalid face-up Aura attachment")
    spec = host._compiled_enchant_spec(aura)
    if spec is None:
        raise GameRuleError("Face-up Aura requires a compiled enchant restriction")
    plan = prepare_aura_entry(host, aura, spec=spec, controller=aura.controller,
                              target_ref=target_ref, resolving_as_spell=False)
    if plan.outcome is not AuraEntryOutcome.ENTER_ATTACHED:
        raise GameRuleError("Illegal face-up Aura attachment")
    return plan


def preflight_aura_zone_move(
    host: AuraRuntimeHost,
    aura: CardInstance,
    *,
    destination: str,
    requested_destination: str,
    destination_type_line: str,
    prospective_characteristics: Mapping[str, Any] | None = None,
    enter_face: str | None,
    enchant_spec: EnchantSpec | None,
    controller: str | None,
    target_ref: str | None,
    resolving_as_spell: bool,
    origin: str,
    log: bool,
    error_type: type[Exception],
) -> AuraZoneMovePreflight:
    if (
        destination != "battlefield"
        or not is_aura_type_line(destination_type_line)
        or bool(aura.annotations.get("pending_aura_target"))
    ):
        return AuraZoneMovePreflight(destination)
    spec = enchant_spec or host._compiled_enchant_spec(
        aura,
        face_name=enter_face,
    )
    if spec is None:
        raise error_type(
            "This Aura lacks one trusted compiled Enchant descriptor"
        )
    entry_controller = controller or aura.owner
    host._require_seat(entry_controller)
    try:
        plan = prepare_aura_entry(
            host,
            aura,
            spec=spec,
            controller=entry_controller,
            target_ref=target_ref,
            resolving_as_spell=resolving_as_spell,
            prospective_type_line=destination_type_line if enter_face is not None else None,
            prospective_characteristics=prospective_characteristics,
        )
    except AuraEntryChoiceRequired:
        raise
    except AuraRuleError as exc:
        raise error_type(str(exc)) from exc
    if plan.outcome is AuraEntryOutcome.REMAIN_IN_ZONE:
        if log:
            host._log(
                None,
                "zone.move.prevented",
                (
                    f"{aura.ref} remained in {origin}; it had no "
                    "selected legal object to enchant."
                ),
                {
                    "object": aura.ref,
                    "from": origin,
                    "requested_destination": requested_destination,
                    "rule": "303.4f-g",
                },
                importance=2,
                changed_objects=[aura.object_id],
                changed_players=[aura.owner],
            )
        return AuraZoneMovePreflight(
            destination,
            entry_plan=plan,
            remain_in_origin=True,
        )
    return AuraZoneMovePreflight(
        (
            "graveyard"
            if plan.outcome is AuraEntryOutcome.MOVE_TO_GRAVEYARD
            else destination
        ),
        entry_plan=plan,
    )


def commit_aura_zone_move(
    host: AuraRuntimeHost,
    aura: CardInstance,
    plan: AuraEntryPlan | None,
    *,
    error_type: type[Exception],
    prospective_type_line: str | None = None,
    prospective_characteristics: Mapping[str, Any] | None = None,
) -> None:
    if plan is None or plan.outcome is not AuraEntryOutcome.ENTER_ATTACHED:
        return
    try:
        commit_aura_entry_attachment(
            host, aura, plan,
            prospective_type_line=prospective_type_line,
            prospective_characteristics=prospective_characteristics,
        )
    except AuraRuleError as exc:
        raise error_type(str(exc)) from exc


def aura_resolution_move_kwargs(item: Any) -> dict[str, Any]:
    is_aura = bool(item.context.get("aura_spell"))
    raw_spec = item.context.get("aura_enchant_spec")
    spec = None
    if is_aura:
        if not isinstance(raw_spec, Mapping):
            raise AuraRuleError(
                "A resolving Aura lacks its compiled Enchant descriptor"
            )
        spec = enchant_spec_from_dict(raw_spec)
    return {
        "aura_target_ref": (
            item.targets[0]
            if (is_aura and isinstance(item.targets, (tuple, list))
                and len(item.targets) == 1 and type(item.targets[0]) is str and item.targets[0])
            else None
        ),
        "resolving_as_aura_spell": is_aura,
        "aura_enchant_spec": spec,
    }


def commit_aura_entry_attachment(
    host: AuraRuntimeHost,
    aura: CardInstance,
    plan: AuraEntryPlan,
    *,
    source_timestamp: int | None = None,
    prospective_type_line: str | None = None,
    prospective_characteristics: Mapping[str, Any] | None = None,
) -> None:
    if plan.outcome is not AuraEntryOutcome.ENTER_ATTACHED:
        raise AuraRuleError("Only an entering Aura plan can be committed")
    expected_source = plan.source_logical_object_id
    if plan.source_zone == "stack":
        from ..stack_resolution_authority_model import permanent_entry_counter
        oid, separator, raw = expected_source.rpartition("@")
        if not separator or oid != aura.object_id or not raw.isascii() or not raw.isdecimal():
            raise AuraRuleError("Malformed Aura stack identity")
        counter = permanent_entry_counter(int(raw), host.state.permanent_entry_identity_version)
        expected_source = f"{oid}@{counter}"
    if (
        host.state.cards.get(aura.object_id) is not aura
        or aura.phased_out
        or aura.object_id != plan.source_object_id
        or aura.zone != "battlefield"
        or aura.controller != plan.controller
        or (
            plan.source_zone in {"stack", "battlefield"}
            and aura.logical_object_id
            != expected_source
        )
    ):
        raise AuraRuleError("Aura entry identity changed before attachment")
    # Attachment itself is not targeting. Check current legality before
    # allocating timestamps or mutating either side of the relation.
    ref = plan.target_ref
    if (ref is None or ref not in plan.legal_target_refs
            or plan.target_identity != aura_target_identities(host, (ref,))[ref]):
        raise AuraRuleError("Aura entry target changed or became illegal")
    from contextlib import nullcontext
    from ..protection_attachment_exceptions import committing_simultaneous_attachment
    guard = (
        committing_simultaneous_attachment(host.state, aura)
        if plan.source_zone != "battlefield"
        else nullcontext()
    )
    with guard:
        live_refs = legal_aura_target_refs(
            host, aura, plan.spec, controller=plan.controller, as_target=False,
            prospective_type_line=prospective_type_line,
            prospective_characteristics=prospective_characteristics,
        )
    if ref not in live_refs:
        raise AuraRuleError("Aura entry target changed or became illegal")
    target = next(
        (
            card
            for card in host.state.cards.values()
            if card.ref == plan.target_ref
        ),
        None,
    )
    validate_attachment_sources(host.state.cards, host.state.players, (aura,))
    if target is not None:
        transition = attach_objects(
            host.state.cards,
            aura,
            target,
            source_timestamp=host._next_zone_timestamp() if source_timestamp is None else source_timestamp,
            players=host.state.players,
        )
    elif ref in host.state.players:
        transition = attach_to_player(
            host.state.cards,
            host.state.players,
            aura,
            plan.target_ref,
            source_timestamp=host._next_zone_timestamp() if source_timestamp is None else source_timestamp,
        )
    else:
        raise AuraRuleError("Aura entry target left before attachment")
    if source_timestamp is None:
        renew_attachment_stickers(host, aura, transition)


@dataclass(frozen=True, slots=True)
class MultiRecipientAuraPlan:
    """CR 303.4d: controller choice when an effect would attach an Aura to multiple recipients."""

    source_object_id: str
    source_logical_object_id: str
    chooser: str
    outcome: str
    legal_target_refs: tuple[str, ...]
    target_ref: str | None = None
    target_identity: str | None = None


def prepare_multi_recipient_aura_attachment(
    host: AuraRuntimeHost,
    aura: CardInstance,
    candidate_refs: Iterable[str],
    *,
    specs: Iterable[EnchantSpec] | None = None,
) -> MultiRecipientAuraPlan:
    """CR 303.4d: resolve candidate attachment recipients for a live battlefield Aura.

    An Aura cannot enchant itself, an Aura that is also a creature cannot enchant
    anything, and if a spell or ability would cause an Aura to become attached
    to more than one object or player, the Aura's controller chooses which one.
    """

    if (
        host.state.cards.get(aura.object_id) is not aura
        or aura.zone != "battlefield"
        or aura.phased_out
    ):
        raise AuraRuleError("Multi-recipient Aura attachment requires a live battlefield Aura")
    aura_data = host._effective_card_data(aura)
    types, subtypes, _ = type_parts(str(aura_data.get("type_line") or ""))
    if "aura" not in subtypes:
        raise AuraRuleError("Multi-recipient Aura attachment requires an Aura permanent")
    if not attachment_source_allowed(types, subtypes, enchanting=True):
        raise AuraRuleError("This Aura cannot enchant any object or player")
    resolved_specs = (
        tuple(specs) if specs is not None else compiled_enchant_specs(host, aura)
    )
    if not resolved_specs:
        raise AuraRuleError("This Aura lacks one trusted compiled Enchant descriptor")
    ordered_candidates = tuple(
        unique_preserving_order(str(ref) for ref in candidate_refs if type(ref) is str and ref)
    )
    legal_all = set(
        legal_aura_target_refs_for_specs(
            host,
            aura,
            resolved_specs,
            controller=aura.controller,
            as_target=False,
        )
    )
    legal = tuple(ref for ref in ordered_candidates if ref in legal_all)
    if not legal:
        return MultiRecipientAuraPlan(
            source_object_id=aura.object_id,
            source_logical_object_id=aura.logical_object_id,
            chooser=aura.controller,
            outcome="none",
            legal_target_refs=(),
        )
    if len(legal) == 1:
        ref = legal[0]
        return MultiRecipientAuraPlan(
            source_object_id=aura.object_id,
            source_logical_object_id=aura.logical_object_id,
            chooser=aura.controller,
            outcome="attach",
            legal_target_refs=legal,
            target_ref=ref,
            target_identity=aura_target_identities(host, (ref,))[ref],
        )
    return MultiRecipientAuraPlan(
        source_object_id=aura.object_id,
        source_logical_object_id=aura.logical_object_id,
        chooser=aura.controller,
        outcome="choose",
        legal_target_refs=legal,
    )


def commit_multi_recipient_aura_attachment(
    host: AuraRuntimeHost,
    aura: CardInstance,
    plan: MultiRecipientAuraPlan,
    *,
    chooser: str,
    chosen_ref: str,
    specs: Iterable[EnchantSpec] | None = None,
    source_timestamp: int | None = None,
) -> None:
    """CR 303.4d: commit the Aura controller's chosen attachment recipient atomically."""

    if plan.outcome not in {"attach", "choose"}:
        raise AuraRuleError("No legal recipient is available for this Aura")
    if (
        host.state.cards.get(aura.object_id) is not aura
        or aura.zone != "battlefield"
        or aura.phased_out
        or aura.object_id != plan.source_object_id
        or aura.logical_object_id != plan.source_logical_object_id
        or aura.controller != plan.chooser
    ):
        raise AuraRuleError("Aura identity or controller changed before attachment")
    if chooser != plan.chooser:
        raise AuraRuleError("Only the Aura's controller may choose which recipient it enchants")
    if type(chosen_ref) is not str or chosen_ref not in plan.legal_target_refs:
        raise AuraRuleError("Chosen recipient is not among the legal Aura attachment candidates")
    if plan.outcome == "attach" and chosen_ref != plan.target_ref:
        raise AuraRuleError("Single legal recipient plan cannot attach to a different recipient")
    resolved_specs = (
        tuple(specs) if specs is not None else compiled_enchant_specs(host, aura)
    )
    if not resolved_specs:
        raise AuraRuleError("This Aura lacks one trusted compiled Enchant descriptor")
    live_refs = legal_aura_target_refs_for_specs(
        host,
        aura,
        resolved_specs,
        controller=aura.controller,
        as_target=False,
    )
    if chosen_ref not in live_refs:
        raise AuraRuleError("Chosen recipient is no longer legal for this Aura")
    if plan.target_identity is not None and plan.target_identity != aura_target_identities(host, (chosen_ref,))[chosen_ref]:
        raise AuraRuleError("Chosen recipient identity changed before attachment")
    target = next(
        (card for card in host.state.cards.values() if card.ref == chosen_ref),
        None,
    )
    validate_attachment_sources(host.state.cards, host.state.players, (aura,))
    timestamp = host._next_zone_timestamp() if source_timestamp is None else source_timestamp
    if target is not None:
        transition = attach_objects(
            host.state.cards,
            aura,
            target,
            source_timestamp=timestamp,
            players=host.state.players,
        )
    elif chosen_ref in host.state.players:
        transition = attach_to_player(
            host.state.cards,
            host.state.players,
            aura,
            chosen_ref,
            source_timestamp=timestamp,
        )
    else:
        raise AuraRuleError("Chosen Aura recipient left before attachment")
    if source_timestamp is None:
        renew_attachment_stickers(host, aura, transition)


__all__ = [
    "AuraRuntimeHost",
    "MultiRecipientAuraPlan",
    "commit_aura_entry_attachment",
    "commit_aura_zone_move",
    "commit_multi_recipient_aura_attachment",
    "compiled_enchant_specs",
    "aura_resolution_move_kwargs",
    "legal_aura_target_refs",
    "legal_aura_target_refs_for_specs",
    "prepare_aura_entry",
    "prepare_multi_recipient_aura_attachment",
    "preflight_aura_zone_move",
    "simple_aura_attachment_is_legal",
]
