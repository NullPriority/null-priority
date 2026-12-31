from __future__ import annotations

from dataclasses import replace
import hashlib
import json
from typing import Any, Callable, Iterable, Mapping, Sequence

from .semantic_runtime.player_designation_projection import is_public_companion, public_player_designations
from .announced_counter_allocation import public_target_allocation_shares
from .card_inspection_projection import (
    CardInspectionProjection, oracle_fields, remember_effective_values, remember_printed_values,
)
from .carddb import CardDatabase
from .characteristic_evaluation import evaluate_card_characteristics
from .permissions import CapabilityManager, turn_view_is_live, is_public_visibility
from .continuous_effect_state import active_resolution_effects
from .continuous_stat_operations import has_expiring_stat_effect
from .emblem_program_model import EMBLEM_PROGRAM_ANNOTATION
from .event_log_projection import (
    CardEventPresentation, TargetActivity, activity_event_page, combat_activity_detail,
    library_placement_presentation, live_event_tail, present_card_event, public_activity_cards,
    public_activity_identity, public_activity_target_label, public_attack_assignments, public_event_source,
)
from .omen import omen_characteristic_face
from .rules.face_characteristic_values import current_face_mana_value, printed_face_colors
from .model import (
    CardInstance,
    Event,
    StackItem,
    GameState,
    PLAYER_COUNTERS_FIELD,
)
from .projection_decisions import (
    _search_presentation,
    present_authorized_library_choices,
    present_resolution_choice,
    present_trigger_order,
    project_decision,
    search_preview_cards,
)
from .projection_events import (
    combat_hits_before,
    departure_event_summary,
    event_summary,
    outside_event,
    subsequent_public_events,
    zone_event_summary,
)
from .projection_objects import (
    _DISPLAY_FIELDS,
    _NATIVE_MERGE_DISPLAY,
    _commander_damage_rows,
    _generic_player_counter_rows,
    _public_mana_detail,
    project_object,
)
from .protocol import detach_projection, projected_oracle_prefixes
from .projection_packets import ProjectionCursor, ProjectionPacketOwner
from .stack_trace_projection import build_public_stack_traces
from .turn_priority_model import upcoming_turn_player
from .util import stable_json
from .rules.exile_piles import EXILE_PILE_TAG_ANNOTATION
from .zone_projection import project_zone
from .zone_object_state import _LIBRARY_EXILE_STAY, face_down_exile_viewers
from .team import TeamLedger


class StateProjector(CardInspectionProjection, ProjectionPacketOwner):
    """Build small, permission-aware LLM/client views of authoritative state."""

    def __init__(
        self,
        card_db: CardDatabase,
        state: GameState,
        *,
        characteristic_resolver: (
            Callable[[CardInstance], Mapping[str, Any] | tuple[Mapping[str, Any], dict[str, int | None] | None]]
            | None
        ) = None,
        action_explanation_resolver: (
            Callable[[str], Mapping[str, Mapping[str, Any]]] | None
        ) = None,
        library_top_visibility_resolver: (
            Callable[[str, str | None], bool] | None
        ) = None,
        land_play_count_resolver: Callable[[str], int] | None = None,
        read_scope: Callable | None = None,
        hand_visibility_resolver: Callable[[str], bool] | None = None,
        goading_players_resolver: Callable[[CardInstance], tuple[str, ...]] | None = None,
        activation_inspector: Callable[[CardInstance], list[dict[str, Any]]] | None = None,
        summoning_sickness_resolver: Callable[[CardInstance], bool] | None = None,
        stack_effects_resolver: Callable[[str], Sequence[Mapping[str, Any]]] | None = None,
        stack_program_resolver: Callable[[str], Any] | None = None,
        counterable_stack_resolver: Callable[[Sequence[Mapping]], dict[str, list[str]]] | None = None,
        land_entry_life_resolver: Callable[[CardRecord], int] | None = None,
        unblockable_attackers_resolver: Callable[[Iterable[str]], tuple[str, ...]] | None = None,
        priority_offer_presenter: Callable[[str, Sequence[dict]], None] | None = None,
        damage_offer_presenter: Callable[[str, list[dict]], None] | None = None,
        stack_rules_text_resolver: Callable[[Any], dict[str, str]] | None = None,
    ):
        self.stack_rules_text_resolver = stack_rules_text_resolver
        self.card_db = card_db
        self.state = state
        self.activity_decisions: Callable[[], Sequence[Mapping]] = tuple
        self._target_activity = TargetActivity()
        self._snapshot_epoch: object | None = None
        self._snapshot_identity: tuple[int, int, int] | None = None
        self._principal_snapshots: dict[str, tuple[dict[str, Any], str]] = {}
        self._oracle_prefix_index: dict[str, str | None] | None = None
        self._definition_snapshot: dict[str, dict[str, Any]] = {}
        self._display_characteristics: dict[str, dict[str, Any]] = {}
        self._packet_view_seats: dict[tuple[str, bool], frozenset[str]] | None = None
        self._packet_hand_public: dict[str, bool] | None = None
        self._sharing_observation_inputs = False

        self._emblem_display_cache: dict[tuple[str, str, tuple[str, ...]], dict[str, str]] = {}
        self.characteristic_resolver = characteristic_resolver
        self.action_explanation_resolver = action_explanation_resolver
        self.library_top_visibility_resolver = (
            library_top_visibility_resolver
        )
        self.land_play_count_resolver = land_play_count_resolver
        self._projection_read_scope = read_scope
        self._land_play_snapshot: dict[str, int] = {}
        self.hand_visibility_resolver = hand_visibility_resolver
        self.goading_players_resolver = goading_players_resolver
        self.activation_inspector = activation_inspector
        self.summoning_sickness_resolver = summoning_sickness_resolver
        self.stack_effects_resolver = stack_effects_resolver
        self.stack_program_resolver = stack_program_resolver
        self.counterable_stack_resolver = counterable_stack_resolver
        self.land_entry_life_resolver = land_entry_life_resolver
        self.unblockable_attackers_resolver = unblockable_attackers_resolver
        self.priority_offer_presenter = priority_offer_presenter
        self.damage_offer_presenter = damage_offer_presenter

    @staticmethod
    def seat_for(principal: str) -> str | None:
        return principal.split(":", 1)[1] if principal.startswith("pilot:") else None

    def _view_seats_for(self, principal: str, *, include_search_scope: bool = True) -> set[str]:
        """Return every seat whose private information this principal may see.

        A pilot keeps access for their authenticated seat while controlling
        another player. The live grant also exposes the controlled player's
        information, including between that player's decisions (CR 723.4, 723.8).
        """

        cache = self._packet_view_seats
        if cache is not None:
            key = (principal, include_search_scope)
            cached = cache.get(key)
            if cached is not None:
                return set(cached)
        seats: set[str] = set()
        own_seat = self.seat_for(principal)
        if own_seat in self.state.players:
            seats.add(own_seat)
            seats.update(
                player_seat
                for player_seat in self.state.players
                if turn_view_is_live(self.state, player_seat, own_seat)
            )
        capability = CapabilityManager(self.state).capability_for(principal)
        if capability is not None and capability.actor in self.state.players:
            from .library_search_control import pending_library_search_control

            if (include_search_scope or pending_library_search_control(
                    self.state, self.state.pending_decision, capability.actor) is None):
                seats.add(capability.actor)
        if cache is not None:
            cache[(principal, include_search_scope)] = frozenset(seats)
        return seats

    def _event_visible(self, event: Event | StackItem, principal: str, seats: set[str] | None = None) -> bool:
        if principal in {"analyst", "admin"}:
            return True
        if not event.visibility:
            return True
        if principal == "spectator":
            return is_public_visibility(event.visibility, self.state.players)
        if self._outside_event(event):
            return principal in event.visibility or self.seat_for(principal) in event.visibility
        if seats is None:
            seats = self._view_seats_for(principal, include_search_scope=False)
        return principal in event.visibility or any(
            seat in event.visibility for seat in seats
        )

    def _attacked_last_turn(self, card: CardInstance) -> bool:
        """Read public declarations only. The event journal follows rollback and replay."""
        previous = self.state.turn_sequence - 1
        if previous < 1 or card.entered_battlefield_turn_sequence > previous:
            return False
        for event in reversed(self.state.events):
            if event.turn_sequence < previous:
                break
            # A physical reference can be reused after blinking in the
            # same turn. Never cross a public change of battlefield incarnation.
            if (event.code == "zone.move" and card.object_id in event.changed_objects
                    and self._event_visible(event, "spectator")
                    and (event.details.get("from") == "battlefield")
                        != (event.details.get("to") == "battlefield")):
                return False
            if (event.turn_sequence == previous and event.code == "combat.attack"
                    and self._event_visible(event, "spectator")
                    and card.object_id in event.changed_objects
                    and any(ref == card.ref for ref, _ in public_attack_assignments(event))):
                return True
        return False

    def _has_stale_public_reveal(self, card: CardInstance) -> bool:
        # Entering a public zone (exile, command, graveyard) face up sets
        # revealed_to to every seat. If the card is later face down without a
        # structured grant, that blanket reveal is stale and must not expose
        # the hidden face to unauthorized viewers.
        players = self.state.players
        return len(players) > 1 and set(players).issubset(card.revealed_to)

    def _face_down_exile_viewers(self, card: CardInstance) -> frozenset[str]:
        viewers = face_down_exile_viewers(self.state, card)
        if not viewers:
            return viewers
        from .private_opponent_library_cast_model import (
            has_private_opponent_library_cast_designation,
        )
        from .rules.private_opponent_top_exile import has_private_top_exile_designation

        # Structured grants already ignore blanket known_to/revealed_to lists
        # inside face_down_exile_viewers (including Hideaway multi-viewer looks).
        if (
            _LIBRARY_EXILE_STAY in card.annotations
            or has_private_opponent_library_cast_designation(card)
            or has_private_top_exile_designation(card)
        ):
            return viewers
        # CR 406.3: reject a stale public-zone reveal on an unannotated
        # face-down exiled card so no unauthorized seat receives cid/n/defs.
        if self._has_stale_public_reveal(card):
            return frozenset()
        return viewers

    def _process_draw_view(self, card: CardInstance, principal: str) -> dict[str, Any] | None:
        from .rules.casting.commit import (
            PROCESS_DRAW_HOLD_ANNOTATION,
            project_process_draw_for_viewer,
        )

        if PROCESS_DRAW_HOLD_ANNOTATION not in card.annotations:
            return None
        viewer = self.seat_for(principal) or principal
        return project_process_draw_for_viewer(card, viewer=viewer)

    def _card_visible(self, card: CardInstance, principal: str) -> bool:
        if principal in {"analyst", "admin"} or is_public_companion(self.state, card):
            return True
        if (process_view := self._process_draw_view(card, principal)) is not None and process_view.get("face_down"):
            return False
        if card.zone == "library":
            from .semantic_runtime.action_permissions import library_top_held

            library = self.state.players[card.owner].zones["library"]
            if not library or library_top_held(self.state, card.owner):
                return False
            # Ownership alone never exposes the library through source or
            # event lookups. Use the same contiguous knowledge as the snapshot.
            resolver = self.library_top_visibility_resolver
            return any(candidate is card for candidate in self._known_library_top(
                player=self.state.players[card.owner], player_seat=card.owner,
                view_seats=self._view_seats_for(principal),
                public_top=bool(resolver and resolver(card.owner, None)),
            ))
        if card.zone in ("outside", "outside_game"):
            # Control inherits in-game knowledge only. Public companions were
            # handled above and direct independent disclosures still apply.
            seat = self.seat_for(principal)
            return seat in self.state.players and (
                seat == card.owner or seat in card.known_to or seat in card.revealed_to
            )
        if card.zone == "exile" and card.face_down:
            return bool(self._view_seats_for(principal) & self._face_down_exile_viewers(card))
        if card.annotations.get("hidden_after_owner_left"):
            seats = self._view_seats_for(principal)
            return any(
                seat == card.owner
                or seat in card.known_to
                or seat in card.revealed_to
                for seat in seats
            )
        if card.zone in {
            "battlefield",
            "graveyard",
            "exile",
            "command",
            "stack",
        }:
            if not card.face_down:
                return True
            seats = self._view_seats_for(principal)
            # Prior knowledge is not continuing authority to inspect a morph.
            if card.zone == "battlefield":
                return card.controller in seats
            if card.zone == "stack":
                matches = [item for item in self.state.stack if item.card_object_id == card.object_id]
                return (len(matches) == 1 and matches[0].kind == "spell"
                        and matches[0].controller in seats)
            if self._has_stale_public_reveal(card):
                return card.controller in seats
            return any(
                seat == card.controller
                or seat in card.known_to
                or seat in card.revealed_to
                for seat in seats
            )
        seats = self._view_seats_for(principal)
        return any(
            seat == card.owner
            or seat in card.known_to
            or seat in card.revealed_to
            for seat in seats
        ) or (card.zone == 'hand' and (
            self._hand_is_public(card.owner) or self._scoped_hand_card_is_revealed(card)
        ))

    def _hand_is_public(self, owner: str) -> bool:
        resolver = self.hand_visibility_resolver
        if resolver is None:
            return False
        cache = self._packet_hand_public
        if cache is not None:
            cached = cache.get(owner)
            if cached is not None:
                return cached
            result = resolver(owner)
            cache[owner] = result
            return result
        return resolver(owner)

    def _scoped_hand_card_is_revealed(self, card: CardInstance) -> bool:
        from .drawing.captured_hand import captured_draw_is_public
        from .drawing.miracle_triggers import miracle_reveal_active
        from .effect_runtime.hand_inspection import has_current_stack_reveal
        return (
            miracle_reveal_active(self.state, card)
            or captured_draw_is_public(self.state, card)
            or any(has_current_stack_reveal(item, card) for item in self.state.stack
                   if "casting_hand_reveals" in item.context)
        )

    def _effective(self, card: CardInstance) -> dict[str, Any]:
        if not self._sharing_observation_inputs:
            return self._read_effective_display(card)
        key = card.logical_object_id
        if key not in self._display_characteristics:
            self._display_characteristics[key] = self._read_effective_display(card)
        return self._display_characteristics[key]

    def _read_effective_display(self, card: CardInstance) -> dict[str, Any]:
        try:
            record = self.card_db.by_oracle_id(card.oracle_id)
            omen_face = omen_characteristic_face(
                card, record, cast_face_version=getattr(self.state, "cast_face_offers_version", None),
            )
            face_name = omen_face["name"] if omen_face is not None else card.active_face
            face = next(
                (
                    (index, value)
                    for index, value in enumerate(record.faces)
                    if face_name and str(value.get("name") or "") == face_name
                ),
                None,
            )
            face_data = face[1] if face is not None else None
            data: dict[str, Any] = {
                "n": (
                    str(face_data.get("name"))
                    if face_data is not None
                    else record.name
                ),
                "m": (
                    str(face_data.get("mana_cost") or "")
                    if face_data is not None
                    else record.mana_cost
                ),
                "mv": current_face_mana_value(record, omen_face) if omen_face is not None else record.mana_value,
                "t": (
                    str(face_data.get("type_line") or "")
                    if face_data is not None
                    else record.type_line
                ),
                "o": (
                    str(face_data.get("oracle_text") or "")
                    if face_data is not None
                    else record.oracle_text
                ),
                "p": face_data.get("power") if face_data is not None else record.power,
                "q": face_data.get("toughness") if face_data is not None else record.toughness,
                "k": list(record.keywords),
                "colors": list(
                    printed_face_colors(face_data)
                    if face_data is not None
                    else record.colors
                ),
            }
            if face is not None:
                data["face"] = face[0]
        except KeyError:
            token = (
                card.annotations.get("object_characteristics")
                or card.annotations.get("token_characteristics")
                or {}
            )
            data = {
                "n": card.printed_name,
                "m": token.get("mana_cost", ""),
                "mv": token.get("mana_value", 0),
                "t": token.get("type_line", "Token"),
                "o": token.get(
                    "display_text", token.get("oracle_text", "")
                ),
                "p": token.get("power"),
                "q": token.get("toughness"),
                "k": list(token.get("keywords") or []),
                "colors": list(token.get("colors") or []),
            }
        printed_colors = data.pop("colors", [])
        inspect = remember_printed_values(card, data)
        effects_for_display = None
        base = None
        if card.shared_type_doors is not None and not card.face_down:
            from .carddb_characteristics import base_card_characteristics
            from .card_program_faces import current_shared_type_doors
            doors = current_shared_type_doors(card)
            if doors is not None:
                base = base_card_characteristics(card, self.card_db.by_oracle_id(card.oracle_id))
                data.pop("face", None)
                data["room_doors"] = {"locked": list(doors.locked), "unlocked": list(doors.unlocked)}
        if self.characteristic_resolver is not None:
            evaluated = self.characteristic_resolver(card)
            if isinstance(evaluated, tuple):
                evaluated, temporary_pt = evaluated
            else:
                temporary_pt = None
        else:
            if base is None:
                base = {field: data[short] for field, short, _ in _DISPLAY_FIELDS}
                base["colors"] = printed_colors
            effects = active_resolution_effects(self.state, card)
            temporary_pt = (
                {} if card.zone == "battlefield" and not (card.face_down or card.phased_out)
                and has_expiring_stat_effect(effects) else None
            )
            effects_for_display = [] if inspect else None
            evaluated = evaluate_card_characteristics(
                card,
                base,
                runtime_effects=effects,
                dependency_order_version=getattr(self.state, 'continuous_dependency_order_version', None),
                temporary_pt=temporary_pt,
                display_effects=effects_for_display,
            )
        if inspect:
            remember_effective_values(data, evaluated, effects_for_display)
        if temporary_pt:
            data["temporary_pt"] = temporary_pt
        if (base is None and _NATIVE_MERGE_DISPLAY is not None
                and _NATIVE_MERGE_DISPLAY(data, evaluated, _DISPLAY_FIELDS)):
            return data
        characteristic_override = any(
            evaluated.get(field) != (data.get(short) if base is None else base.get(field))
            for field, short, _ in _DISPLAY_FIELDS
        )
        data.update(
            {
                "n": evaluated["name"],
                "m": evaluated["mana_cost"],
                "mv": evaluated["mana_value"],
                "t": evaluated["type_line"],
                "o": evaluated.get(
                    "display_oracle_text", evaluated["oracle_text"]
                ),
                "p": evaluated.get("power"),
                "q": evaluated.get("toughness"),
                "k": list(evaluated.get("keywords") or []),
                "colors": list(evaluated.get("colors") or []),
                "_characteristic_override": characteristic_override,
            }
        )
        return data

    def _emblem_display(self, card: CardInstance) -> dict[str, str]:
        label = str(card.annotations.get("display_label") or "Emblem")
        raw = card.annotations.get(EMBLEM_PROGRAM_ANNOTATION)
        source = raw.get("oracle_id") if isinstance(raw, Mapping) else None
        source_id = source if isinstance(source, str) else ""
        abilities = tuple(text for text in card.annotations.get("emblem_abilities", ()) if isinstance(text, str))
        key = (source_id, label, abilities)
        cached = self._emblem_display_cache.get(key)
        if cached is not None:
            return cached
        result = {"n": label, "kind": "emblem", "t": "Emblem", "o": "\n".join(abilities)}
        try:
            name = f"{self.card_db.by_oracle_id(source_id).name} Emblem" if source_id else label
            printed = self.card_db.lookup(name, fuzzy=False)
        except KeyError:
            printed = None
        def normalized(text: str) -> str:
            return " ".join(text.replace("’", "'").casefold().split())
        if printed is not None and printed.layout == "emblem" and normalized(printed.oracle_text) == normalized(result["o"]):
            result.update(n=printed.name, cid=printed.oracle_id[:8])
        if len(self._emblem_display_cache) >= 128:
            self._emblem_display_cache.clear()
        self._emblem_display_cache[key] = result
        return result

    def _event_card_public(self, card: CardInstance) -> bool:
        return self._card_visible(card, "spectator")

    def _obj(
        self, card: CardInstance, principal: str, *, public_hand: bool = False, known_library_top: bool = False,
    ) -> dict[str, Any]:
        return project_object(
            self, card, principal, public_hand=public_hand, known_library_top=known_library_top,
        )

    def _zone(
        self,
        object_ids: Iterable[str],
        principal: str,
        *,
        public_unordered: bool = False,
        public_hand: bool = False,
    ) -> list[dict[str, Any]]:
        return project_zone(
            self, object_ids, principal, public_unordered=public_unordered, public_hand=public_hand,
        )

    def _decision(self, principal: str) -> dict[str, Any] | None:
        return project_decision(self, principal)

    def _present_resolution_choice(self, decision, context, principal):
        return present_resolution_choice(self, decision, context, principal)

    def _present_trigger_order(self, decision: Any, context: dict[str, Any], actor: str | None) -> None:
        return present_trigger_order(self, decision, context, actor)

    def _present_authorized_library_choices(self, context: dict[str, Any], principal: str) -> None:
        return present_authorized_library_choices(self, context, principal)

    def _search_preview_cards(self, rows, *, show_entry_life: bool) -> list[dict[str, Any]]:
        return search_preview_cards(self, rows, show_entry_life=show_entry_life)

    def _turn_snapshot(self) -> dict[str, Any]:
        from .turn_direction import direction_fields

        graveyard_activity = next((
            event.event_id for event in reversed(self.state.events)
            if (event.code == "card.mill" or event.code == "zone.move" and (
                event.details.get("from") == "graveyard" or event.details.get("to") == "graveyard"
            )) and self._event_visible(event, "spectator")
        ), 0)
        return {
            "seq": self.state.turn_sequence,
            **direction_fields(self.state.turn_reversal_count),
            "active": self.state.active_player,
            "number": self.state.players[self.state.active_player].turns_begun if self.state.active_player else 0,
            "phase": self.state.phase,
            "step": self.state.step,
            "priority": self.state.priority_player,
            "passes": list(self.state.priority_passes),
            "graveyard_activity": graveyard_activity,
            **({"next_player": upcoming_turn_player(self.state)} if self.state.step == "end_step" else {}),
            **({"fast_empty_priority": True} if self.state.config.auto_pass_empty_priority else {}),
            "extra_q": [
                entry.player for entry in reversed(self.state.extra_turns)
                if self.state.departed_turn_boundary_version is None or self.state.players[entry.player].in_game
            ],
        }

    def _stack_touches_graveyard(self, item: StackItem, card: CardInstance | None) -> bool:
        from .rules.effect_shape_walkers import nested_effects

        source = card if card is not None else self.state.cards.get(item.source_object_id)
        if source is None or source.face_down or not self._card_visible(source, "spectator"):
            return False
        effects = self.stack_effects_resolver(item.semantic_key) if item.semantic_key and self.stack_effects_resolver else ()
        for effect in nested_effects((effects, item.context.get("dynamic_effects"))):
            if effect["op"] in {"mill", "reanimate", "exile_graveyard", "exile_opponent_graveyards"}:
                return True
            if any(effect.get(field) == "graveyard" for field in ("origin", "zone", "from", "destination")):
                return True
            moves = effect.get("set")
            if effect["op"] == "move_public_zone_set" and isinstance(moves, Mapping) and moves.get("origin") == "graveyard":
                return True
        return False

    def _source_priority_yield(self, item: StackItem, principal: str) -> dict[str, Any] | None:
        """Offer local consent for the pilot's current public self-exile trigger."""

        pilot_seat = self.seat_for(principal)
        if (pilot_seat not in self.state.players or not self.state.players[pilot_seat].in_game
                or item.controller != pilot_seat or item.kind != "triggered_ability"
                or item.targets or item.modes or not item.source_object_id or not item.semantic_key
                or item.context.get("trigger_target_selection_pending")
                or "target_schema_override" in item.context or "dynamic_effects" in item.context
                or self.stack_program_resolver is None):
            return None
        source = self.state.cards.get(item.source_object_id)
        if (source is None or source.zone != "battlefield" or source.controller != pilot_seat
                or source.phased_out or source.face_down
                or item.context.get("source_logical_object_id") != source.logical_object_id
                or not self._card_visible(source, "spectator")):
            return None
        from .replacement.immutable import freeze_value, thaw_value
        from .rules.cast_or_attack_source_exile import cast_or_attack_source_exile_runtime_dependencies
        from .selection.target_query import current_spell_target_subjects

        program = self.stack_program_resolver(item.semantic_key)
        if (program is None or program.key != item.semantic_key
                or program.trust_level != "trusted" or program.requires_arbiter):
            return None
        try:
            required = cast_or_attack_source_exile_runtime_dependencies(program)
        except (ValueError, TypeError, KeyError):
            return None
        if not required or not set(required) <= set(program.capability_dependencies):
            return None
        if item.context.get("event") not in {"spell.cast", "creature.attacks"}:
            return None
        # Preserve an existing target stop even after a response is revalidated.
        targeted = any(source.ref in waiting.targets or any(
            subject is source for subject in current_spell_target_subjects(self, waiting)
        ) for waiting in self.state.stack)
        # The scope lasts for this physical card in this game. Its exposure
        # still requires the currently live trigger's exact source incarnation.
        scope = stable_json(thaw_value(freeze_value((
            self.state.game_id, pilot_seat, source.object_id, program.key, program.version,
            program.event_condition, program.effects,
        ))))
        return {"id": hashlib.sha256(scope.encode("utf-8")).hexdigest(), "targeted": targeted}

    def _stack_snapshot(self, principal: str) -> list[dict[str, Any]]:
        stack: list[dict[str, Any]] = []
        traces = build_public_stack_traces(
            self.state,
            is_public=lambda item: self._event_visible(item, "spectator"),
            public_card=lambda card: self._card_visible(card, "spectator"),
            card_label=lambda card: self._obj(card, "spectator").get("n"),
        )
        for item in reversed(self.state.stack):
            card = (
                self.state.cards.get(item.card_object_id)
                if item.card_object_id
                else None
            )
            hidden_face_down = bool(
                card is not None
                and card.face_down
                and not self._card_visible(card, principal)
            )
            row = {
                "id": item.ref,
                "kind": item.kind,
                "ctl": item.controller,
                "label": "Face-down spell" if hidden_face_down else item.label,
                **({"targets": item.targets} if item.targets else {}),
                **({"from": "graveyard"} if item.context.get("cast_origin") == "graveyard" else {}),
                **({"graveyard_interaction": True} if self._stack_touches_graveyard(item, card) else {}),
            }
            if not hidden_face_down:
                if item.modes:
                    row["modes"] = list(item.modes)
                if item.x_value is not None:
                    row["x"] = item.x_value
                source = self.state.cards.get(item.source_object_id)
                if card is None and source is not None and self._card_visible(source, principal):
                    visible_source = self._obj(source, principal)
                    row.update({
                        key: visible_source[key] for key in ("cid", "n", "face", "printing")
                        if key in visible_source
                    })
                row.update(public_target_allocation_shares(item))
                if not stack and (scope := self._source_priority_yield(item, principal)) is not None:
                    row["source_priority_yield"] = scope
                if (principal == f"pilot:{item.controller}" and item.kind == "activated_ability"
                        and item.context.get("builtin") == "fetch_land" and not item.targets):
                    row["fetch_search"] = True
            if card is not None:
                row.update(
                    {
                        key: value
                        for key, value in self._obj(card, principal).items()
                        if key != "id"
                    }
                )
            if (self.stack_rules_text_resolver is not None and card is not None
                    and not card.face_down and self._card_visible(card, principal)):
                row.update(self.stack_rules_text_resolver(item))
            if trace := traces.get(item.ref):
                row["trace"] = trace
            stack.append(row)
        return stack

    def _known_library_top(
        self,
        *,
        player: Any,
        player_seat: str,
        view_seats: set[str],
        public_top: bool,
    ) -> list[Any]:
        from .semantic_runtime.action_permissions import library_top_held

        if library_top_held(self.state, player_seat):
            return []
        permission_visible = bool(
            self.library_top_visibility_resolver is not None
            and (
                public_top
                or any(
                    self.library_top_visibility_resolver(player_seat, seat)
                    for seat in view_seats
                )
            )
        )
        known = (
            [self.state.cards[player.zones["library"][-1]]]
            if permission_visible and player.zones["library"]
            else []
        )
        if view_seats:
            for object_id in reversed(
                player.zones["library"][
                    : -1 if permission_visible else None
                ]
            ):
                card = self.state.cards[object_id]
                if not any(
                    seat in card.known_to or seat in card.revealed_to
                    for seat in view_seats
                ):
                    break
                known.append(card)
        return known

    def _hand_summary(self, owner: str, principal: str, view_seats: set[str]) -> dict[str, Any]:
        identities = self.state.players[owner].zones['hand']
        if owner in view_seats or principal in {'analyst', 'admin'}:
            return {'hand': self._zone(identities, principal)}
        # CR 810.5 grants inspection only to the authenticated teammate.
        # Never extend control, search capabilities or private event access.
        if (self._hand_is_public(owner)
                or TeamLedger.read(self.state).may_review_hand(self.state, self.seat_for(principal), owner)):
            return {'known_hand': self._zone(identities, principal, public_unordered=True, public_hand=True)}
        # Public durations and seat-specific disclosures can overlap.
        known = [oid for oid in identities if self._card_visible(self.state.cards[oid], principal)]
        if known:
            return {'known_hand': self._zone(known, principal, public_unordered=True)}
        return {}

    def _exile_piles_summary(
        self, owner: str, principal: str, view_seats: set[str],
    ) -> list[dict[str, Any]]:
        from .rules.exile_piles import partition_exile_piles, project_exile_pile_for_viewer

        exile_ids = self.state.players[owner].zones["exile"]
        if not any(
            (card := self.state.cards.get(oid)) is not None
            and EXILE_PILE_TAG_ANNOTATION in card.annotations
            for oid in exile_ids
        ):
            return []

        partitions = partition_exile_piles(self.state, owner=owner)
        if not partitions:
            return []

        is_privileged = principal in {"analyst", "admin"}
        sorted_keys = sorted(
            partitions,
            key=lambda k: (
                k.source_object_id,
                k.source_logical_object_id,
                k.instruction_id or "",
                k.provenance_kind.value,
                k.pile_id,
            ),
        )
        rows: list[dict[str, Any]] = []
        for pile_key in sorted_keys:
            partition = partitions[pile_key]
            face_down_count = len(partition.face_down)
            face_up_cards = [m.ref for m in partition.face_up]
            if is_privileged:
                visible_fd_cards = [m.ref for m in partition.face_down]
                hidden_fd_count = 0
            elif principal != "spectator" and view_seats:
                allowed_ids: set[str] = set()
                for seat in sorted(view_seats):
                    view = project_exile_pile_for_viewer(
                        self.state, pile=pile_key, viewer=seat,
                    )
                    allowed_ids.update(m.object_id for m in view.visible_face_down_members)
                visible_fd_cards = [
                    m.ref
                    for m in partition.face_down
                    if m.object_id in allowed_ids
                    and (card := self.state.cards.get(m.object_id)) is not None
                    and self._card_visible(card, principal)
                ]
                hidden_fd_count = face_down_count - len(visible_fd_cards)
            else:
                visible_fd_cards = []
                hidden_fd_count = face_down_count

            group = hashlib.sha256(
                f"{pile_key.source_object_id}|{pile_key.source_logical_object_id}|{pile_key.instruction_id or ''}".encode("utf-8")
            ).hexdigest()[:12]
            entry: dict[str, Any] = {
                "group": group,
                "pile_id": pile_key.pile_id,
                "provenance_kind": pile_key.provenance_kind.value,
                "face_down_count": face_down_count,
                "hidden_face_down_count": hidden_fd_count,
                "face_up_count": len(face_up_cards),
                "face_up_cards": face_up_cards,
                "visible_face_down_cards": visible_fd_cards,
            }
            if is_privileged:
                entry["source_object_id"] = pile_key.source_object_id
                entry["source_logical_object_id"] = pile_key.source_logical_object_id
                if pile_key.instruction_id is not None:
                    entry["instruction_id"] = pile_key.instruction_id
            else:
                source_card = self.state.cards.get(pile_key.source_object_id)
                if source_card is not None and self._card_visible(source_card, principal):
                    entry["source_ref"] = source_card.ref
            rows.append(entry)
        return rows

    def _snapshot(self, principal: str) -> dict[str, Any]:
        view_seats = self._view_seats_for(principal)
        players: dict[str, Any] = {}
        for player_seat in self.state.turn_order:
            p = self.state.players[player_seat]
            summary: dict[str, Any] = {
                "life": p.life,
                "poison": p.poison,
                "energy": p.energy,
                "in": 1 if p.in_game else 0,
                "turns_begun": p.turns_begun,
                "hand_n": len(p.zones["hand"]),
                "lib_n": len(p.zones["library"]),
                "mana": {k: v for k, v in p.mana_pool.items() if v},
                "lands": self._observation_land_plays(player_seat, p.land_plays_remaining),
                "bf": self._zone(p.zones["battlefield"], principal),
                "gy": self._zone(p.zones["graveyard"], principal),
                "ex": self._zone(p.zones["exile"], principal, public_unordered=True),
                "cmd": self._zone(p.zones["command"], principal),
            }
            exile_piles = self._exile_piles_summary(player_seat, principal, view_seats)
            if exile_piles:
                summary["exile_piles"] = exile_piles
            from .rules.name_stickers import revealed_sheets

            if (sheets := revealed_sheets(p)) is not None:
                summary["sticker_sheets"] = sheets
            if p.dungeon_journey is not None:
                summary["dungeon_journey"] = p.dungeon_journey.to_dict()
            generic_counters = _generic_player_counter_rows(p)
            summary.update(public_player_designations(p, self.state.cards, self._card_visible, self._obj, principal))
            if generic_counters:
                summary[PLAYER_COUNTERS_FIELD] = generic_counters
            commander_damage = _commander_damage_rows(
                self.state, p.commander_damage_received
            )
            if commander_damage:
                summary["cmd_dmg"] = commander_damage
            restricted_mana = p.stats.get("restricted_mana")
            if restricted_mana:
                summary["restricted_mana"] = restricted_mana
            mana_detail = _public_mana_detail(p)
            if mana_detail:
                summary["mana_detail"] = mana_detail
            if not p.in_game:
                publicly_known_left = [
                    card
                    for card in self.state.cards.values()
                    if card.owner == player_seat
                    and card.zone in ("outside", "outside_game")
                    and self._card_visible(card, principal)
                ]
                if publicly_known_left:
                    summary["left"] = [
                        self._obj(card, principal)
                        for card in sorted(
                            publicly_known_left, key=lambda value: value.ref
                        )
                    ]
            summary.update(self._hand_summary(player_seat, principal, view_seats))
            # A permission to look at your own top card is private. Only
            # mark a continuing public reveal, never a remembered identity.
            public_top = bool(p.zones["library"] and self.library_top_visibility_resolver is not None
                              and self.library_top_visibility_resolver(player_seat, None))
            known_top = self._known_library_top(
                public_top=public_top,
                player=p,
                player_seat=player_seat,
                view_seats=view_seats,
            )
            if known_top:
                if public_top:
                    summary["public_top"] = True
                summary["known_top"] = [
                    self._obj(card, principal, known_library_top=True) for card in known_top[:5]
                ]
            players[player_seat] = summary

        turn = self._turn_snapshot()
        stack = self._stack_snapshot(principal)
        combat = {
            "atk": {
                self.state.cards[oid].ref: defender
                for oid, defender in self.state.combat.attackers.items()
                if oid in self.state.cards
            },
            "blk": {
                self.state.cards[attacker].ref: [self.state.cards[bid].ref for bid in blockers]
                for attacker, blockers in self.state.combat.blockers.items()
                if attacker in self.state.cards
            },
            "damage_step": (
                self.state.combat.damage_step_index + 1
                if (
                    self.state.phase,
                    self.state.step,
                ) == ("combat", "combat_damage")
                else 0
            ),
            "first_strike_step": (
                1 if self.state.combat.first_strike_step else 0
            ),
        }
        if self.state.combat.attack_bands:
            from .banding_model import projected_attack_bands
            combat['bands'] = projected_attack_bands(self.state.combat, self.state.cards)
        snapshot = {
            "rev": self.state.revision,
            "event": self.state.event_sequence,
            "game": {
                "id": self.state.game_id,
                "over": self.state.game_over,
                "winner": self.state.winner,
                "monarch": self.state.monarch,
                **({"initiative": self.state.initiative} if self.state.initiative is not None else {}),
                **(
                    {"day_night": self.state.day_night}
                    if self.state.day_night is not None
                    else {}
                ),
            },
            "turn": turn,
            "players": players,
            "stack": stack,
            "combat": combat,
        }
        pending = self.state.pending_decision
        if pending is not None and pending.kind == "cast.assist" and len(pending.actors) == 1:
            announcement = pending.payload_by_actor.get(pending.actors[0], {}).get("assist_public")
            if isinstance(announcement, Mapping):
                snapshot["assist_cast"] = detach_projection(dict(announcement))
        own_seat = self.seat_for(principal)
        if (
            own_seat in view_seats
            and self.action_explanation_resolver is not None
        ):
            explanations = self.action_explanation_resolver(own_seat)
            if explanations:
                snapshot["action_explanations"] = detach_projection(
                    dict(explanations)
                )
        return snapshot

    def _visible_oracles(self, *views: Any) -> tuple[set[str], set[str]]:
        prefixes = {prefix for prefix in projected_oracle_prefixes(*views) if len(prefix) <= 8}
        if not prefixes:
            return set(), set()
        # A registered collision is independent of which identities occur in
        # this game or which of them this principal can see.
        catalog_collisions = getattr(self.card_db, "ambiguous_projection_prefixes", None)
        ambiguous = catalog_collisions(prefixes) if catalog_collisions is not None else set()
        available = prefixes - ambiguous
        index = self._oracle_prefix_index if self._sharing_observation_inputs else None
        if available and index is None:
            index = {}
            for card in self.state.cards.values():
                oracle_id = card.oracle_id
                key = oracle_id[:8]
                if self._sharing_observation_inputs or key in available:
                    if index.setdefault(key, oracle_id) != oracle_id:
                        index[key] = None
            if self._sharing_observation_inputs:
                self._oracle_prefix_index = index
        found = set()
        if index is not None:
            for prefix in available & index.keys():
                oracle_id = index[prefix]
                if oracle_id is None:
                    ambiguous.add(prefix)
                else:
                    found.add(oracle_id)
        return found, ambiguous

    def _observation_definition(self, oracle_id: str) -> dict[str, Any]:
        if oracle_id not in self._definition_snapshot:
            self._definition_snapshot[oracle_id] = self._definition(oracle_id)
        return detach_projection(self._definition_snapshot[oracle_id])

    def _definition(self, oracle_id: str) -> dict[str, Any]:
        try:
            record = self.card_db.by_oracle_id(oracle_id)
            definition: dict[str, Any] = {
                "cid": oracle_id[:8],
                "n": record.name,
                "m": record.mana_cost,
                "mv": record.mana_value,
                "t": record.type_line,
                "colors": list(record.colors),
                **oracle_fields(record.oracle_text),
                **({"p": record.power, "q": record.toughness} if record.power is not None else {}),
                **({"k": list(record.keywords)} if record.keywords else {}),
                **({"produced_mana": list(record.produced_mana)} if record.produced_mana and record.is_land else {}),
            }
            if record.faces:
                definition["faces"] = [
                    {
                        "n": str(face.get("name") or record.name),
                        "m": str(face.get("mana_cost") or ""),
                        "t": str(face.get("type_line") or ""),
                        **oracle_fields(str(face.get("oracle_text") or "")),
                    }
                    for face in record.faces
                ]
            return definition
        except KeyError:
            return {"cid": oracle_id[:8]}

    def _cast_target_label(self, ref: str) -> str:
        return public_activity_target_label(self.state, ref, self._event_public_source)

    def _event_summary(self, event: Event) -> str:
        return event_summary(self, event)

    def _zone_event_summary(self, event: Event) -> str:
        return zone_event_summary(self, event)

    def _subsequent_public_events(self, event: Event) -> Iterable[Event]:
        return subsequent_public_events(self, event)

    def _combat_hits_before(self, event: Event, target: Any) -> list[tuple[str, int]]:
        return combat_hits_before(self, event, target)

    def _activity_cards(self, event: Event) -> list[dict[str, Any]]:
        if not self._event_visible(event, "spectator"):
            return []
        return public_activity_cards(
            self.state, event, public_card=self._event_card_public, combat_hits_before=self._combat_hits_before,
        )

    def _departure_event_summary(self, event: Event) -> str:
        return departure_event_summary(self, event)

    def _event_public_source(self, ref: str) -> CardInstance | None:
        item = next((row for row in self.state.stack if row.ref == ref), None)
        if item is not None:
            if not self._event_visible(item, "spectator"):
                return None
            source = self.state.cards.get(item.card_object_id or item.source_object_id)
            if source is None or source.face_down:
                return None
            visible = self._card_visible(source, "spectator")
            return source if public_activity_identity(self.state, source, visible) else None
        return next((card for card in self.state.cards.values()
                     if card.ref == ref and not card.face_down and public_activity_identity(self.state, card, self._card_visible(card, "spectator"))), None)

    def _event_presentation(self, event: Event, public: bool) -> CardEventPresentation:
        row = self._target_activity.selection(event, self._cast_target_label) or present_card_event(
            self.state, self.card_db, event, public=public, public_source=self._event_public_source, definition=self._definition,
        ) or CardEventPresentation(
            event.code, event.actor, self._event_summary(event), tuple(self._activity_cards(event)),
            detail=combat_activity_detail(event, self._cast_target_label) if public else "",
        )
        if public and self._event_visible(event, "spectator"):
            source = public_event_source(
                self.state, event, self._target_activity, following_public=self._subsequent_public_events,
                public_card=self._event_card_public,
                public_stack=lambda item: self._event_visible(item, "spectator"),
            )
            if source is not None:
                return replace(row, source=source)
        return row

    @staticmethod
    def _outside_event(event):
        return outside_event(event)

    def _activity_event_visible(self, event: Event, principal: str, seats=None) -> bool:
        if event.visibility and self._outside_event(event):
            return self._event_visible(event, principal, seats)
        if event.code == "decision.response" and self._target_activity.has_selection(event):
            return True
        if event.code == "library.scry" and library_placement_presentation(self.state, event) is not None:
            return True
        return self._event_visible(event, principal, seats)

    def _refresh_target_activity(self) -> None:
        self._target_activity.refresh(
            self.state.events, self.activity_decisions(), self.state.cards,
            is_public=lambda event: self._event_visible(event, "spectator"),
        )

    def _events(self, principal: str, after: int) -> list[dict[str, Any]]:
        self._refresh_target_activity()
        seats = self._view_seats_for(principal, include_search_scope=False)
        return live_event_tail(
            self.state, after=after, principal=principal,
            visible_to_viewer=lambda event: self._activity_event_visible(event, principal, seats),
            is_public=lambda event: self._activity_event_visible(event, "spectator"),
            describe=self._event_presentation, public_card=self._event_card_public, stack_commit=self._target_activity.stack_commit,
        )

    def event_page(
        self,
        principal: str,
        *,
        after: int = 0,
        limit: int = 100,
        newest: bool = False,
        before: int | None = None,
    ) -> dict[str, Any]:
        """Return a compact, visibility-filtered event page.

        This deliberately excludes raw event details.  The browser log is a
        public narrative, not an alternate route to authoritative or private
        state.
        """

        self._refresh_target_activity()
        seats = None if principal in {"spectator", "analyst", "admin"} else self._view_seats_for(
            principal, include_search_scope=False,
        )
        return activity_event_page(
            self.state.events, self.state.event_sequence,
            visible_to_viewer=lambda event: self._activity_event_visible(event, principal, seats),
            describe=lambda event: self._event_presentation(event, self._activity_event_visible(event, "spectator")),
            is_public=lambda event: self._event_visible(event, "spectator"),
            after=after, limit=limit, newest=newest, before=before,
        )

    @staticmethod
    def measure(packet: Mapping[str, Any]) -> dict[str, int]:
        compact = json.dumps(packet, separators=(",", ":"), ensure_ascii=False)
        pretty = stable_json(packet)
        return {
            "compact_chars": len(compact),
            "compact_bytes": len(compact.encode("utf-8")),
            "pretty_chars": len(pretty),
            "estimated_tokens": max(1, len(compact) // 4),
        }


__all__ = [
    "ProjectionCursor",
    "ProjectionPacketOwner",
    "StateProjector",
    "_DISPLAY_FIELDS",
    "_NATIVE_MERGE_DISPLAY",
    "_commander_damage_rows",
    "_generic_player_counter_rows",
    "_public_mana_detail",
    "_search_presentation",
    "public_event_source",
]
