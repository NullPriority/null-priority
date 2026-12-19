"""Read-only fields for an authorized card inspector."""

from __future__ import annotations

from typing import Any, Callable, Mapping

from .continuous_effect_model import ContinuousEffect, Layer
from .conditional_exile_model import (
    CONDITIONAL_EXILE_BINDINGS, conditional_return_objects, source_conditional_bindings,
)
from .object_query import exact_numeric_characteristic
from .counter_names import power_toughness_counter_modifier
from .model import CardInstance
from .riot import RIOT_ENTRY_HANDLER_ID, RIOT_GRANTED_COMPONENT_PREFIX
from .util import truncate


def oracle_fields(text: str) -> dict[str, str]:
    compact = text.replace("\n", " / ")
    return {"o": truncate(compact, 520), **({"o_full": text} if len(compact) > 520 else {})}


def remember_printed_values(card: CardInstance, display: dict[str, Any]) -> bool:
    if card.zone != "battlefield" or card.face_down or card.phased_out:
        return False
    display["_printed_rules"] = display["o"]
    display["_printed_stats"] = (display["p"], display["q"])
    display["_printed_keywords"] = display["k"]
    return True


def remember_effective_values(
    display: dict[str, Any], evaluated: Mapping[str, Any], fallback_effects: list[ContinuousEffect] | None,
) -> None:
    if effects := evaluated.get("_display_effects") or fallback_effects:
        display["_display_effects"] = effects
    display["_current_non_keyword_abilities"] = bool(evaluated.get("activated_abilities") or evaluated.get("ability_fragments"))


def _inspectable_merge(card: CardInstance) -> bool:
    storage = card.permanent_composition
    return bool(storage and storage.merges and not storage.melded_face and not card.phased_out
                and (card.face_down or not any(part.card_state.get("face_down") for part in storage.parts)))


def _public_components(card: CardInstance) -> list[dict[str, Any]]:
    """Only current, face-up copiable characteristics. Never serialize physical snapshots."""
    storage = card.permanent_composition
    if card.face_down or not _inspectable_merge(card):
        return []
    # Copy display fields verbatim. Only the rules engine interprets them.
    names = {"name": "n", "oracle_text": "o", "mana_cost": "m", "type_line": "t"}
    return [
        {**{wire: part.copiable_values.get(key, "") for key, wire in names.items()},
         "k": list(part.copiable_values.get("keywords") or ())}
        for part in storage.parts
    ]


def _rule_changes(
    card: CardInstance, effects: tuple[ContinuousEffect, ...], public_source: Callable[[str], dict[str, str]],
    current: str, keywords: set[str], printed_keywords: set[str],
) -> list[dict[str, Any]]:
    """Describe applied operations without forwarding arbitrary descriptors or source identities."""
    rows = []
    for effect in effects:
        if effect.layer not in (Layer.ABILITY, Layer.TEXT):
            continue
        for operation in effect.operations:
            op = operation.op
            if op == "remove_all_abilities":
                rows.clear()
            elif op not in {"add_ability", "remove_ability", "prohibit_ability", "replace_text", "add_rules_text"}:
                continue
            row = {"operation": op, "duration": effect.duration.value, "origin": effect.origin.value}
            if op in {"add_ability", "remove_ability", "prohibit_ability"}:
                key = operation.value.casefold()
                if (key in keywords) != (op == "add_ability"):
                    continue
                if op != "add_ability" and key not in printed_keywords:
                    continue
                if (card.object_id, card.logical_object_id, key) in effect.denied_keyword_grants:
                    continue
                row["value"] = operation.value
            elif op == "add_rules_text":
                if operation.value not in current.splitlines():
                    continue
                row["value"] = operation.value
            elif op == "replace_text":
                after = operation.value["to"]
                if after not in current:
                    continue
                # Do not project replacement strings from a private descriptor.
            if effect.origin.value == "replacement":
                # Replacement grants store the effect identity, not an object ID. Only the
                # intrinsic Riot contract binds that identity to this entering permanent.
                if effect.source_id.startswith(f"{RIOT_ENTRY_HANDLER_ID}:{card.ref}:"):
                    row["mechanic"] = "Riot"
                    if f":{RIOT_GRANTED_COMPONENT_PREFIX}" not in effect.source_id:
                        row.update(public_source(card.object_id))
            elif effect.effect_id == f"{card.object_id}:keyword-counters":
                row["origin"] = "counter"
            elif effect.effect_id != f"{card.object_id}:keywords":
                row.update(public_source(effect.source_id))
            rows.append(row)
    return rows


def build_card_inspection(
    card: CardInstance, effective: Mapping[str, Any], obj: Mapping[str, Any],
    public_source: Callable[[str], dict[str, str]],
    counter_origins: Callable[[CardInstance, str, int], list[dict[str, Any]]] | None = None,
) -> dict[str, Any]:
    effects = effective.get("_display_effects", ())
    ability_operations = [op.op for effect in effects if effect.layer is Layer.ABILITY for op in effect.operations]
    current = effective["o"]
    printed = effective.get("_printed_rules", current)
    changes: dict[str, Any] = {}
    if ability_operations or effective["k"] != effective.get("_printed_keywords", effective["k"]):
        changes["keywords"] = list(effective["k"])
    if "remove_all_abilities" in ability_operations and not effective.get("_current_non_keyword_abilities"):
        # Layer six can grant fresh abilities after a wipe. The underlying Oracle field still
        # contains removed rules, so publish only later grants alongside the evaluated keywords.
        grants = []
        for effect in effects:
            if effect.layer is Layer.ABILITY:
                for op in effect.operations:
                    if op.op == "remove_all_abilities":
                        grants.clear()
                    elif op.op == "add_rules_text" and op.value in current.splitlines():
                        grants.append(op.value)
        changes.update(text_mode="override", text="\n".join(dict.fromkeys(grants)))
    elif any(op not in {"add_ability", "add_rules_text"} for op in ability_operations):
        changes["text_mode"] = "unavailable"
    elif current != printed:
        changes.update(text_mode="override", text=current)
    if (card.is_token and current and "text_mode" not in changes
            and current.replace("\n", " / ") != obj.get("o")):
        changes.update(text_mode="override", text=current)
    if effects and (rows := _rule_changes(
        card, effects, public_source, current, {k.casefold() for k in effective["k"]},
        {k.casefold() for k in effective.get("_printed_keywords", ())},
    )):
        changes["changes"] = rows
    if (card.permanent_composition and not card.annotations.get("copy_overrides")
            and (parts := _public_components(card)) and parts[0]["n"] == effective["n"]):
        changes["components"] = parts
    if "p" not in obj or "q" not in obj:
        return changes

    base = effective.get("_printed_stats", (None, None))
    reasons = []
    for effect in effects:
        if effect.layer not in {Layer.COPY, Layer.POWER_TOUGHNESS}:
            continue
        source = public_source(effect.source_id)
        for operation in effect.operations:
            if effect.layer is Layer.COPY and operation.op != "copy_values":
                continue
            row: dict[str, Any] = {"operation": operation.op, "duration": effect.duration.value}
            if operation.op in {"modify_power_toughness", "set_power_toughness"}:
                row.update(p=operation.value[0], q=operation.value[1])
            elif operation.op == "set_power":
                row["p"] = operation.value
            elif operation.op == "set_toughness":
                row["q"] = operation.value
            row.update(source)
            if effect.origin.value == "replacement":
                row["origin"] = "replacement"
            reasons.append(row)
    counter_delta = [power_toughness_counter_modifier(card.counters, stat) for stat in ("power", "toughness")]
    if any(counter_delta):
        attributed = []
        if counter_origins:
            for name, count in card.counters.items():
                p, q = (power_toughness_counter_modifier({name: 1}, stat) for stat in ("power", "toughness"))
                if not (p or q):
                    continue
                rows = counter_origins(card, name, count)
                if not rows:
                    attributed.clear()
                    break
                attributed.extend(dict(row, operation="counters", counter=name, p=p, q=q) for row in rows)
        reasons.extend(attributed or [{"operation": "counters", "p": counter_delta[0], "q": counter_delta[1]}])
    duration = card.annotations.get("until_end_of_turn") or {}
    if any(duration.get(stat, 0) for stat in ("power", "toughness")):
        reasons.append({"operation": "modify_power_toughness", "duration": "until_end_of_turn",
                        "p": duration.get("power", 0), "q": duration.get("toughness", 0)})
    if reasons or tuple(str(value) for value in base) != (str(obj["p"]), str(obj["q"])):
        changes["stats"] = {"base": list(base), "reasons": reasons}
    return changes


def _project_permanent_designations(obj, card, *, visible, cards, is_public):
    if card.zone == "battlefield":
        if card.phased_out:
            obj["phased_out"] = True
        if visible and not card.face_down and is_public(card):
            from .linked_ability_exile_state import public_linked_exile_refs

            links = list(public_linked_exile_refs(card, cards, is_public))
            if CONDITIONAL_EXILE_BINDINGS in card.annotations:
                links.extend(
                    linked.ref for binding in source_conditional_bindings(card)
                    for linked in conditional_return_objects(binding, cards)
                    if is_public(linked)
                )
            if links:
                obj["linked_exile"] = list(dict.fromkeys(links))
    if visible and card.zone == "battlefield" and "chosen_number" in card.annotations:
        from .entry_designations import EntryDesignationKind, validate_designation
        obj["chosen_number"] = int(validate_designation(
            EntryDesignationKind.NUMBER_ONE_TO_TEN, card.annotations["chosen_number"],
        ))
    from .permanent_designations import current_solved

    if visible and not card.phased_out and obj.get("stickers"):
        from .rules.name_stickers import printed_markers

        visible_slots = {row["sticker"] for row in obj["stickers"]}
        if markers := printed_markers(card, visible_slots=visible_slots):
            obj["printed_markers"] = markers
    if current_solved(card):
        obj["solved"] = True
    if card.monstrous_value is not None:
        obj["monstrous"] = card.monstrous_value
    if card.suspected_at is not None:
        obj["suspected"] = True
    if card.renowned:
        obj["renowned"] = True
    if card.harnessed:
        obj["harnessed"] = True
    from .saddle import is_saddled
    if is_saddled(card):
        obj["saddled"] = True


class CardInspectionProjection:
    """Read-only, visibility-scoped inspection data for the current projection."""

    def _marked_damage_sources(self, card: CardInstance) -> list[dict[str, Any]]:
        """Only explain marks reconciled to this public incarnation this turn."""
        remaining = card.marked_damage
        rows = []
        for event in reversed(self.state.events[-512:]):
            if event.turn_sequence != self.state.turn_sequence or remaining <= 0:
                break
            if event.code not in {"combat.damage", "effect.damage", "effect.damage.fixed_set"}:
                continue
            if not self._event_visible(event, "spectator"):
                continue
            hits = event.details.get("damage_events") or (event.details.get("damage_event"),)
            for hit in hits:
                if (not isinstance(hit, Mapping) or hit.get("target_kind") != "permanent"
                        or hit.get("target_logical_object_id") != card.logical_object_id
                        or hit.get("target_object_id") != card.object_id):
                    continue
                amount = hit.get("amount")
                if type(amount) is not int or amount <= 0:
                    continue
                if amount > remaining or hit.get("source_controller") not in self.state.players:
                    return []
                row = {"operation": "damage", "amount": amount, "seat": hit["source_controller"],
                       "combat": bool(hit.get("combat"))}
                source = self.state.cards.get(hit.get("source_object_id"))
                if (source and source.ref == hit.get("source") and source.zone in {"battlefield", "graveyard", "exile", "command"}
                        and hit.get("source_zone") in {"battlefield", "stack"}):
                    row.update(self._inspection_source(source.object_id))
                rows.append(row)
                remaining -= amount
        return rows[::-1] if remaining == 0 else []

    def _counter_origins(self, card: CardInstance, name: str, count: int) -> list[dict[str, Any]]:
        # Reconcile only a contiguous public placement history for this incarnation.
        # After a removal we cannot say which indistinguishable counters survived.
        remaining = count
        rows = []
        moved = set()
        for event in reversed(self.state.events[-512:]):
            if event.code == "zone.move":
                moved.update(event.changed_objects)
                if card.object_id in moved or event.details.get("object") == card.ref:
                    break
            if event.code == "replacement.apply":
                data = event.details
                if (data.get("object") == card.ref and data.get("source") == card.ref
                        and data.get("destination") == "battlefield"
                        and self._event_visible(event, "spectator")):
                    entries = [entry for entry in data.get("counters") or ()
                               if isinstance(entry, Mapping) and entry.get("name") == name]
                    if len(entries) == 1 and entries[0].get("amount") == remaining:
                        rows.append({**self._inspection_source(card.object_id), "count": remaining,
                                     "origin": "entry"})
                        return rows[::-1]
            if event.code != "counter.add":
                continue
            data = event.details
            if data.get("object") != card.ref or data.get("counter") != name:
                continue
            if not self._event_visible(event, "spectator"):
                break
            amount = data.get("placed")
            if amount == 0:
                continue
            if (type(amount) is not int or not 0 < amount <= remaining or data.get("after") != remaining
                    or data.get("before") != remaining - amount):
                break
            ref = data.get("source")
            source = self._event_public_source(ref) if isinstance(ref, str) and ref else None
            if source is None or source.object_id in moved:
                break
            identity = self._inspection_source(source.object_id)
            if not identity:
                break
            if event.actor in self.state.players:
                identity["seat"] = event.actor
            rows.append({**identity, "count": amount})
            remaining -= amount
            if not remaining:
                return rows[::-1]
        return []

    def _inspection_source(self, source_id: str) -> dict[str, str]:
        source = self.state.cards.get(source_id)
        if source is not None and not source.face_down and self._event_card_public(source):
            return {"source": self._effective(source)["n"], "source_ref": source.ref}
        return {}

    def _add_printed_sides(self, obj, card, principal):
        """Physical inspection is independent of the current characteristic face."""
        if card.permanent_composition is not None:
            # Visibility belongs to the carrier. Detached snapshots may still
            # remember a public stack zone even while the carrier is hidden.
            storage = card.permanent_composition
            if not self._card_visible(card, principal) or not _inspectable_merge(card):
                return
            if card.face_down:
                # Only a live carrier can confer private inspection. The
                # projector checks controller and delegated seat visibility.
                state = getattr(self, "state", None)
                if (state is None or state.cards.get(card.object_id) is not card
                        or card.zone != "battlefield" or card.annotations.get("hidden_after_owner_left")):
                    return
            sides = []
            for part, component in zip(storage.parts, storage.topology.components, strict=True):
                row = {}
                if not component.is_token:
                    physical = part.detached_card()
                    if physical.object_kind == "card" and not physical.annotations.get("hidden_after_owner_left"):
                        CardInspectionProjection._printed_record(self, row, physical)
                sides.append(row)
            if any(sides):
                obj["component_printed_sides"] = sides
            return
        if card.is_token or card.object_kind != "card" or not self._card_visible(card, principal):
            return
        CardInspectionProjection._printed_record(self, obj, card)

    def _printed_record(self, obj, card):
        from .carddb import PhysicalLayout

        try:
            record = self.card_db.by_oracle_id(card.oracle_id)
        except KeyError:
            return
        if record is None or record.oracle_id != card.oracle_id:
            return
        layout = PhysicalLayout.read(record.layout)
        if layout.double_faced and len(record.faces) == 2:
            keys = ("name", "mana_cost", "type_line", "oracle_text", "power", "toughness", "loyalty", "defense")
            sides = [{key: face[key] for key in keys if isinstance(face.get(key), str)}
                     for face in record.faces]
            if all(side.get("name") and side.get("type_line") for side in sides):
                obj["printed_sides"] = sides
        elif layout is PhysicalLayout.MELD and card.printing is not None and len(card.printing.faces) == 2:
            # Refer only to this printing. Never follow all_parts to a partner or result.
            obj["printed_side_indices"] = [0, 1]

    def _add_activation_rows(self, obj, card, principal):
        self._add_printed_sides(obj, card, principal)
        # Private planning hints. Reuse the engine's current catalog, including
        # layer changes and grants. Only an issued offer authorizes a command.
        if (self.activation_inspector is not None and not card.face_down
                and card.zone in {"hand", "battlefield"}
                and self.seat_for(principal) == card.controller):
            obj["incarnation"] = card.zone_change_counter
            if card.zone == "battlefield" and not card.phased_out:
                rows = self.activation_inspector(card)
                if rows:
                    obj["activation_rows"] = rows

    def _public_saddle_payments(self, card: CardInstance) -> int:
        """Count public payments by this payer since its last zone change."""
        from .errors import GameRuleError
        from .saddle import SaddlePayment

        count = 0
        for event in reversed(self.state.events):
            if event.turn_sequence != self.state.turn_sequence:
                break
            if event.code not in {"zone.move", "cost.saddle"}:
                continue
            if not isinstance(event.changed_objects, (list, tuple)):
                return 0
            if card.object_id not in event.changed_objects:
                continue
            if event.code == "zone.move":
                break
            if not self._event_visible(event, "spectator"):
                continue
            try:
                payments = SaddlePayment.from_event(event)
            except GameRuleError:
                return 0
            # commit_crew_cost writes changed_objects in the same order as refs.
            payment = payments[event.changed_objects.index(card.object_id)]
            if payment.payer_ref != card.ref or payment.actor not in self.state.players:
                return 0
            count += 1
        return count

    def _add_battlefield_details(self, obj, card, effective):
        if not card.phased_out and (count := self._public_saddle_payments(card)):
            obj["saddle_payments_this_turn"] = count
        characteristics = {
            "type_line": effective["t"],
            "power": effective["p"],
            "toughness": effective["q"],
        }
        temporary_pt: dict[str, int] = {}
        layered_temporary = effective.get("temporary_pt", {})
        legacy_temporary = card.annotations.get("until_end_of_turn") or {}
        for key, stat in (("p", "power"), ("q", "toughness")):
            current = exact_numeric_characteristic(card, characteristics, stat)
            if current is None:
                continue
            obj[key] = current
            adjustment = 0 if f"continuous_{stat}" in card.annotations else layered_temporary.get(key, 0)
            if adjustment is not None:
                delta = adjustment + int(legacy_temporary.get(stat, 0))
                if delta and not card.phased_out:
                    temporary_pt[key] = delta
        if temporary_pt:
            obj["temp_pt"] = temporary_pt
        # The control timestamp stays private. Publish only the
        # current restriction, after all effective haste grants.
        if (not card.phased_out and self.summoning_sickness_resolver is not None
                and self.summoning_sickness_resolver(card)):
            obj["summoning_sick"] = 1
        if not card.phased_out and (display := build_card_inspection(
            card, effective, obj, self._inspection_source, self._counter_origins,
        )):
            obj["display_v1"] = display
