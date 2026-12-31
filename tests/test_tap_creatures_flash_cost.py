"""Neutral mechanic tests for tap-permanents instant-timing permissions.

Covers CR 113.6e, 118.12, 302.6, 601.2b, 601.2f, 601.2g, 601.2h, 609.4,
701.21a, and 702.8a:
- compiler parsing and closed descriptor/node emission with exact spans
- generalization across counts, permanent types, subtypes, colors, keywords
- fail-closed rejection of malformed specs, descriptors, and unsupported text
- permission handler lowers strictly to instant timing (no real Flash keyword)
- live candidate filtering (controller, self, tapped, phased-out, keywords)
- summoning-sickness independence (CR 302.6) for tap cost payments
- option expansion, finalization (< N / > N / duplicates / foreign rejected)
- sealed payment validation and post-mana revalidation (incarnation pinning)
- atomic commit and rollback restoring exact authoritative_state_hash
- privacy isolation for hidden hand cards vs public battlefield tap targets
- JSON state round-trip replay preserving authoritative_state_hash
"""

from __future__ import annotations

from copy import deepcopy
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.cast_timing import (
    CAST_PERMISSION_ACTIVE_ZONE,
    CAST_PERMISSION_EVENT,
    CastTimingPermission,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.tap_creatures_flash_cost_templates import (
    parse_tap_permanents_flash_spec,
    tap_permanents_flash_descriptor,
    tap_permanents_flash_node,
)
from quorune.entity_models import CardInstance
from quorune.model import GameConfig, GameState, PlayerState, TurnEntry
from quorune.record_checkpoint import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry, read_capability_registry_document
from quorune.rules.tap_creatures_flash_cost import (
    TAP_FLASH_CAPABILITY,
    TAP_FLASH_CHOICE_FIELD,
    TAP_FLASH_FULL_DEPENDENCIES,
    TAP_FLASH_HANDLER,
    TAP_FLASH_OPTION_FIELD,
    TAP_FLASH_TEMPLATE,
    TapPermanentsFlashError,
    TapPermanentsFlashPermissionHandler,
    TapPermanentsFlashSpec,
    commit_tap_permanents_flash_payment,
    compiled_tap_permanents_flash_spec,
    finalize_tap_permanents_flash_selection,
    has_tap_permanents_flash_option,
    tap_permanents_flash_candidates,
    tap_permanents_flash_payment_fact,
    tap_permanents_flash_permission,
    tap_permanents_flash_variants,
    validate_tap_permanents_flash_after_mana_payment,
    validate_tap_permanents_flash_payment,
)
from quorune.semantic_runtime.context import SemanticNodeError

from common import ROOT
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from scripts.build_test_database import build_fixture_database


THREE_FLYERS_LINE = (
    "You may cast this spell as though it had flash by tapping three untapped "
    "creatures you control with flying in addition to paying its other costs."
)


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    owner: str,
    controller: str,
    zone: str,
    *,
    oracle_id: str | None = None,
    tapped: bool = False,
    phased_out: bool = False,
    zone_change_counter: int = 0,
    acquired_control_turn_count: int = 0,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=oracle_id or f"oracle:{object_id}",
        printed_name=name,
        owner=owner,
        controller=controller,
        zone=zone,
        tapped=tapped,
        phased_out=phased_out,
        zone_change_counter=zone_change_counter,
        acquired_control_turn_count=acquired_control_turn_count,
    )


def _make_state(
    *,
    active_player: str = "B",
    phase: str = "precombat_main",
    turn_count: int = 3,
    cards: tuple[CardInstance, ...] = (),
) -> GameState:
    players = {
        seat: PlayerState(seat=seat, name=f"Player {seat}")
        for seat in ("A", "B", "C", "D")
    }
    card_map: dict[str, CardInstance] = {}
    for card in cards:
        card_map[card.object_id] = card
        if card.zone in players[card.controller].zones:
            players[card.controller].zones[card.zone].append(card.object_id)
    state = GameState(
        game_id="tap-flash-unit-game",
        config=GameConfig(),
        players=players,
        cards=card_map,
        deck_names={seat: f"Deck {seat}" for seat in ("A", "B", "C", "D")},
        commander_oracle_ids={seat: [] for seat in ("A", "B", "C", "D")},
        turn_order=["A", "B", "C", "D"],
        current_turn=TurnEntry(turn_id=f"T{turn_count}", player=active_player),
        last_normal_turn_player=active_player,
    )
    state.active_player = active_player
    state.phase = phase
    state.step = "main"
    state.phase_index = 3
    state.turn_sequence = turn_count
    state.tap_state_event_version = 1
    return state


class _StubHost:
    def __init__(
        self,
        state: GameState,
        card_data: dict[str, dict[str, object]],
        programs_by_oracle: dict[str, tuple[object, ...]] | None = None,
    ) -> None:
        self.state = state
        self._card_data = card_data
        self.active_seats = tuple(state.players.keys())
        self.logs: list[dict[str, object]] = []
        self.dispatched_events: list[tuple[str, dict[str, object]]] = []
        self.semantics = SimpleNamespace(
            runtime_handler_programs_for_oracle=lambda oid, active_zone=None, event=None: (
                tuple(
                    p
                    for p in (programs_by_oracle or {}).get(oid, ())
                    if (active_zone is None or p.active_zone == active_zone)
                    and (event is None or p.event == event)
                )
            )
        )

    def card_record(self, card: CardInstance) -> SimpleNamespace:
        data = self._card_data.get(card.object_id, {})
        return SimpleNamespace(
            oracle_id=card.oracle_id,
            name=card.printed_name,
            type_line=str(data.get("type_line") or ""),
            layout="normal",
            faces=(),
        )

    def semantic_program_is_current_trusted(self, program: object) -> bool:
        return bool(getattr(program, "trusted", True))

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        return dict(self._card_data.get(card.object_id, {}))

    @staticmethod
    def _type_parts(type_line: str) -> tuple[set[str], set[str], set[str]]:
        left, _, right = type_line.partition("—")
        supertypes_known = {"basic", "legendary", "snow", "world"}
        left_tokens = {tok.casefold() for tok in left.split() if tok.strip()}
        supertypes = left_tokens & supertypes_known
        types = left_tokens - supertypes
        subtypes = {tok.casefold() for tok in right.split() if tok.strip()}
        return types, subtypes, supertypes

    def _select_cast_face(self, record: object, face: str | None) -> None:
        del record, face
        return None

    def _log(
        self,
        actor: str | None,
        code: str,
        message: str,
        details: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        self.logs.append(
            {
                "actor": actor,
                "code": code,
                "message": message,
                "details": dict(details or {}),
                **kwargs,
            }
        )

    def _dispatch_semantic_event(
        self,
        event: str,
        context: dict[str, object] | None = None,
        **kwargs: object,
    ) -> None:
        del kwargs
        self.dispatched_events.append((event, dict(context or {})))


def _trusted_program(spec: TapPermanentsFlashSpec, *, face_id: str = "front", trusted: bool = True) -> SimpleNamespace:
    descriptor = {
        "handler_id": TAP_FLASH_HANDLER,
        "schema_version": 1,
        "event": CAST_PERMISSION_EVENT,
        "tap_cost": spec.to_dict(),
    }
    return SimpleNamespace(
        active_zone=CAST_PERMISSION_ACTIVE_ZONE,
        event=CAST_PERMISSION_EVENT,
        handlers=(descriptor,),
        provenance={"face_id": face_id},
        trusted=trusted,
    )


def _registry_with_tap_flash(
    *,
    status: str = "trusted",
    blocked_dependency: str | None = None,
    omit: bool = False,
) -> CapabilityRegistry:
    raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
    caps = [dict(row) for row in raw["capabilities"] if row["id"] != TAP_FLASH_CAPABILITY]
    template = next(row for row in caps if row["id"] == "timing.cast.printed_flash")
    if blocked_dependency is not None:
        for row in caps:
            if row["id"] == blocked_dependency:
                row.update(status="blocked", blockers=["Dependency withheld for test"])
    if not omit:
        caps.append(
            {
                **template,
                "id": TAP_FLASH_CAPABILITY,
                "status": status,
                "blockers": [] if status == "trusted" else ["Withheld for test"],
                "dependencies": ["timing.cast.printed_flash", "casting.additional_cost.fixed_tap"],
                "dependency_fail_closed_status": "passed",
                "dependency_fail_closed_rationale": "Test synthetic capability row.",
                "supported_profiles": ["traditional", "commander_duel", "commander_review"],
                "official_rules": ["113.6e", "118.12", "302.6", "601.2b", "601.2f", "702.8a"],
            }
        )
    return CapabilityRegistry({**raw, "capabilities": caps})


class TapPermanentsFlashModelTests(unittest.TestCase):
    def test_spec_round_trip_and_closed_schema_rejection(self) -> None:
        spec = TapPermanentsFlashSpec(
            count=3,
            permanent_types=("creature",),
            keywords_all=("flying",),
        )
        self.assertEqual(spec, TapPermanentsFlashSpec.from_dict(spec.to_dict()))
        self.assertEqual(
            "Tap 3 untapped creatures you control with flying for instant timing",
            spec.label(),
        )
        for kwargs in (
            {"count": 0, "permanent_types": ("creature",)},
            {"count": -1, "permanent_types": ("creature",)},
            {"count": True, "permanent_types": ("creature",)},
            {"count": 1, "permanent_types": ()},
            {"count": 1, "permanent_types": ("sorcery",)},
            {"count": 2, "permanent_types": ("land", "artifact")},
            {"count": 1, "permanent_types": ("creature",), "keywords_all": ("notakeyword",)},
            {"count": 1, "permanent_types": ("artifact",), "subtypes_all": ("faerie",)},
            {"count": 1, "permanent_types": ("creature",), "colors_all": ("Z",)},
            {"count": 1, "permanent_types": ("creature",), "schema_version": True},
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises(TapPermanentsFlashError):
                TapPermanentsFlashSpec(**kwargs)
        for bad in (
            {"schema_version": 1, "count": 3, "permanent_types": ["creature"], "extra": 1},
            {"schema_version": True, "count": 3, "permanent_types": ["creature"]},
            {"schema_version": 1, "count": 3, "permanent_types": ["creature"], "keywords_all": []},
        ):
            with self.subTest(bad=bad), self.assertRaises(TapPermanentsFlashError):
                TapPermanentsFlashSpec.from_dict(bad)

    def test_handler_validates_strictly_and_never_grants_real_flash_keyword(self) -> None:
        spec = TapPermanentsFlashSpec(count=3, permanent_types=("creature",), keywords_all=("flying",))
        handler = TapPermanentsFlashPermissionHandler()
        descriptor = {
            "handler_id": TAP_FLASH_HANDLER,
            "schema_version": 1,
            "event": CAST_PERMISSION_EVENT,
            "tap_cost": spec.to_dict(),
        }
        self.assertEqual(spec, handler.validate(descriptor))
        permission, = handler.lower(descriptor, None)
        self.assertEqual(CastTimingPermission(), permission)
        self.assertEqual(
            {"schema_version": 1, "timing": "instant", "scope": "this_face"},
            permission.to_dict(),
        )
        for bad in (
            {**descriptor, "schema_version": True},
            {**descriptor, "handler_id": "permission.cast.other.v1"},
            {**descriptor, "event": "characteristics.evaluate"},
            {**descriptor, "permission": permission.to_dict()},
        ):
            with self.subTest(bad=bad), self.assertRaises(SemanticNodeError):
                handler.validate(bad)


class TapPermanentsFlashCompilerTests(unittest.TestCase):
    def test_parses_generalized_tap_flash_wordings(self) -> None:
        cases = (
            (
                THREE_FLYERS_LINE,
                TapPermanentsFlashSpec(3, ("creature",), keywords_all=("flying",)),
            ),
            (
                "You may cast this spell as though it had flash by tapping an untapped creature you control.",
                TapPermanentsFlashSpec(1, ("creature",)),
            ),
            (
                "You may cast this spell as though it had flash by tapping two untapped Faerie creatures you control.",
                TapPermanentsFlashSpec(2, ("creature",), subtypes_all=("faerie",)),
            ),
            (
                "You may cast this spell as though it had flash by tapping two untapped blue creatures you control.",
                TapPermanentsFlashSpec(2, ("creature",), colors_all=("U",)),
            ),
            (
                "You may cast this spell as though it had flash by tapping two untapped artifacts or creatures you control in addition to paying its other costs. (Reminder.)",
                TapPermanentsFlashSpec(2, ("artifact", "creature")),
            ),
            (
                "You may cast this spell as though it had flash by tapping 3 untapped creatures you control with flying and vigilance.",
                TapPermanentsFlashSpec(3, ("creature",), keywords_all=("flying", "vigilance")),
            ),
        )
        for text, expected in cases:
            with self.subTest(text=text):
                self.assertEqual(expected, parse_tap_permanents_flash_spec(text))
                descriptor = tap_permanents_flash_descriptor(text)
                self.assertIsNotNone(descriptor)
                self.assertEqual(TAP_FLASH_HANDLER, descriptor["handler_id"])

    def test_fails_closed_on_malformed_or_unsupported_clauses(self) -> None:
        for text in (
            "You may cast this spell as though it had flash by tapping three creatures you control with flying.",
            "You may cast this spell as though it had flash by tapping three tapped creatures you control.",
            "You may cast this spell as though it had flash by tapping X untapped creatures you control.",
            "You may cast this spell as though it had flash by tapping zero untapped creatures you control.",
            "You may cast this spell as though it had flash by tapping three untapped creature you control.",
            "You may cast this spell as though it had flash by tapping an untapped creatures you control.",
            "You may cast this spell as though it had flash by tapping three untapped creatures an opponent controls.",
            "You may cast this spell as though it had flash by tapping three untapped creatures you control with power 4 or greater.",
            "You may cast this spell as though it had flash by tapping three untapped creatures you control and draw a card.",
            "This spell has flash.",
        ):
            with self.subTest(text=text):
                self.assertIsNone(parse_tap_permanents_flash_spec(text))
                self.assertIsNone(tap_permanents_flash_descriptor(text))

    def test_node_emission_preserves_span_and_blocks_missing_capabilities(self) -> None:
        span = SourceSpan(0, len(THREE_FLYERS_LINE), 1)
        residuals: list[object] = []
        node = tap_permanents_flash_node(
            node_id="n0",
            line=THREE_FLYERS_LINE,
            material_line=THREE_FLYERS_LINE,
            span=span,
            capability_registry=load_default_capability_registry(),
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(node)
        self.assertTrue(node.exact)
        self.assertEqual(TAP_FLASH_TEMPLATE, node.template_id)
        self.assertEqual((0, len(THREE_FLYERS_LINE)), (node.span.start, node.span.end))
        self.assertEqual(CAST_PERMISSION_ACTIVE_ZONE, node.active_zone)
        self.assertEqual(set(TAP_FLASH_FULL_DEPENDENCIES), set(node.capability_dependencies))
        self.assertEqual([], residuals)

        # Missing/blocked capability emits a non-exact node with residual.
        for registry in (
            _registry_with_tap_flash(omit=True),
            _registry_with_tap_flash(status="blocked"),
            _registry_with_tap_flash(blocked_dependency="timing.cast.printed_flash"),
        ):
            blocked_residuals: list[object] = []
            blocked_node = tap_permanents_flash_node(
                node_id="n1",
                line=THREE_FLYERS_LINE,
                material_line=THREE_FLYERS_LINE,
                span=span,
                capability_registry=registry,
                capability_profile="commander_review",
                residuals=blocked_residuals,
            )
            self.assertIsNotNone(blocked_node)
            self.assertFalse(blocked_node.exact)
            self.assertTrue(blocked_residuals)


class TapPermanentsFlashRuntimeTests(unittest.TestCase):
    def _scene(
        self,
        *,
        active_player: str = "B",
        flyers: int = 3,
        turn_count: int = 4,
    ) -> tuple[_StubHost, CardInstance, list[CardInstance]]:
        spec = TapPermanentsFlashSpec(3, ("creature",), keywords_all=("flying",))
        spell = _make_card("spell-1", "S-1", "Instant-Option Sorcery", "A", "A", "hand")
        creatures: list[CardInstance] = []
        card_data: dict[str, dict[str, object]] = {
            spell.object_id: {"type_line": "Sorcery", "keywords": []},
        }
        for idx in range(flyers):
            card = _make_card(
                f"flyer-{idx}",
                f"F-{idx}",
                f"Flying Creature {idx}",
                "A",
                "A",
                "battlefield",
                # One creature entered this exact turn (summoning sick) to verify CR 302.6.
                acquired_control_turn_count=turn_count if idx == 0 else 0,
            )
            creatures.append(card)
            card_data[card.object_id] = {"type_line": "Creature — Rogue", "keywords": ["flying"]}

        # Non-eligible distractors: non-flyer, tapped flyer, phased-out flyer, opponent flyer.
        ground = _make_card("ground-1", "G-1", "Ground Creature", "A", "A", "battlefield")
        tapped = _make_card("tapped-1", "T-1", "Tapped Flyer", "A", "A", "battlefield", tapped=True)
        phased = _make_card("phased-1", "P-1", "Phased Flyer", "A", "A", "battlefield", phased_out=True)
        foreign = _make_card("foreign-1", "B-1", "Foreign Flyer", "B", "B", "battlefield")
        secret = _make_card("secret-1", "SEC-1", "Opaque Hand Sentinel", "C", "C", "hand")
        for extra, data in (
            (ground, {"type_line": "Creature — Bear", "keywords": []}),
            (tapped, {"type_line": "Creature — Bird", "keywords": ["flying"]}),
            (phased, {"type_line": "Creature — Bird", "keywords": ["flying"]}),
            (foreign, {"type_line": "Creature — Bird", "keywords": ["flying"]}),
            (secret, {"type_line": "Instant", "keywords": []}),
        ):
            card_data[extra.object_id] = data

        state = _make_state(
            active_player=active_player,
            turn_count=turn_count,
            cards=(spell, *creatures, ground, tapped, phased, foreign, secret),
        )
        host = _StubHost(
            state,
            card_data,
            programs_by_oracle={spell.oracle_id: (_trusted_program(spec),)},
        )
        return host, spell, creatures

    def test_candidates_ignore_summoning_sickness_and_exclude_ineligible_permanents(self) -> None:
        host, spell, creatures = self._scene(flyers=3, turn_count=4)
        spec = compiled_tap_permanents_flash_spec(host, spell)
        self.assertIsNotNone(spec)
        candidates = tap_permanents_flash_candidates(host, "A", spell, spec)
        self.assertEqual([c.ref for c in creatures], [c.ref for c in candidates])
        # Verify the summoning-sick creature (acquired this turn) IS eligible.
        self.assertEqual(host.state.turn_sequence, candidates[0].acquired_control_turn_count)
        self.assertEqual((CastTimingPermission(),), tap_permanents_flash_permission(host, "A", spell))
        self.assertEqual((), tap_permanents_flash_permission(host, "B", spell))

    def test_variants_and_finalization_enforce_exact_n_distinct_permanents(self) -> None:
        base = [{"id": "printed", "kind": "normal", "requirements": {"GENERIC": 4, "B": 2}}]
        # Only 2 flyers -> no paid branch off-turn.
        short_host, short_spell, _ = self._scene(flyers=2)
        self.assertEqual(
            [],
            tap_permanents_flash_variants(
                short_host, "A", short_spell, base, independent_timing_legal=False
            ),
        )

        # 3 flyers off-turn -> only paid branch survives.
        host, spell, creatures = self._scene(flyers=3)
        paid = tap_permanents_flash_variants(
            host, "A", spell, base, independent_timing_legal=False
        )
        self.assertEqual(1, len(paid))
        self.assertTrue(has_tap_permanents_flash_option(paid[0]))
        self.assertEqual(base, tap_permanents_flash_variants(host, "A", spell, base, suppress_source_costs=True))

        # On-turn or ignore_timing retains both branches.
        both = tap_permanents_flash_variants(
            host, "A", spell, base, independent_timing_legal=True
        )
        self.assertEqual(2, len(both))
        self.assertFalse(has_tap_permanents_flash_option(both[0]))

        # Finalize rejects < N, > N, duplicates, foreign, tapped, ground, self-ref.
        refs = [c.ref for c in creatures]
        for bad_refs in (
            refs[:2],
            [*refs, "G-1"],
            [refs[0], refs[0], refs[1]],
            [refs[0], refs[1], "B-1"],
            [refs[0], refs[1], "T-1"],
            [refs[0], refs[1], "P-1"],
            [refs[0], refs[1], "G-1"],
            [refs[0], refs[1], spell.ref],
            "F-0",
        ):
            with self.subTest(bad_refs=bad_refs):
                self.assertIsNone(
                    finalize_tap_permanents_flash_selection(
                        host, "A", spell, paid[0], {TAP_FLASH_CHOICE_FIELD: bad_refs}
                    )
                )

        hinted = finalize_tap_permanents_flash_selection(host, "A", spell, paid[0], {}, hint=True)
        self.assertIsNotNone(hinted)
        self.assertEqual(refs, hinted["recommended_payment_refs"][TAP_FLASH_CHOICE_FIELD])

        finalized = finalize_tap_permanents_flash_selection(
            host, "A", spell, paid[0], {TAP_FLASH_CHOICE_FIELD: refs}
        )
        self.assertIsNotNone(finalized)
        self.assertEqual(
            refs,
            [c.ref for c in validate_tap_permanents_flash_after_mana_payment(host, "A", spell, finalized)],
        )

    def test_commit_taps_atomically_and_rollback_preserves_state_hash(self) -> None:
        host, spell, creatures = self._scene(flyers=3)
        spec = compiled_tap_permanents_flash_spec(host, spell)
        refs = [c.ref for c in creatures]
        paid = tap_permanents_flash_variants(
            host,
            "A",
            spell,
            [{"id": "printed", "kind": "normal", "requirements": {"GENERIC": 4, "B": 2}}],
            independent_timing_legal=False,
        )[0]
        finalized = finalize_tap_permanents_flash_selection(
            host, "A", spell, paid, {TAP_FLASH_CHOICE_FIELD: refs}
        )
        before_hash = authoritative_state_hash(host.state)

        # Forged option on a spell with no compiled spec rejects cleanly with zero mutations.
        no_spec_spell = _make_card("plain-1", "PL-1", "Plain Sorcery", "A", "A", "hand")
        host.state.cards[no_spec_spell.object_id] = no_spec_spell
        no_spec_before_hash = authoritative_state_hash(host.state)
        with self.assertRaises(TapPermanentsFlashError):
            validate_tap_permanents_flash_payment(host, "A", no_spec_spell, finalized)
        self.assertEqual(no_spec_before_hash, authoritative_state_hash(host.state))
        del host.state.cards[no_spec_spell.object_id]
        self.assertEqual(before_hash, authoritative_state_hash(host.state))

        # Stale incarnation (zone_change_counter changed) rejects before tapping any member.
        creatures[2].zone_change_counter += 1
        with self.assertRaises(TapPermanentsFlashError):
            commit_tap_permanents_flash_payment(host, "A", spell, finalized)
        self.assertTrue(all(not c.tapped for c in creatures))
        creatures[2].zone_change_counter -= 1
        self.assertEqual(before_hash, authoritative_state_hash(host.state))

        # One creature becoming tapped after offer rejects atomically; zero new taps occur.
        creatures[1].tapped = True
        mid_hash = authoritative_state_hash(host.state)
        with self.assertRaises(TapPermanentsFlashError):
            commit_tap_permanents_flash_payment(host, "A", spell, finalized)
        self.assertFalse(creatures[0].tapped)
        self.assertFalse(creatures[2].tapped)
        self.assertEqual(mid_hash, authoritative_state_hash(host.state))
        creatures[1].tapped = False

        # Valid commit taps all 3 and emits logs + simultaneous tap-cost event.
        dispatched: list[tuple[tuple[str, ...], bool]] = []
        def _observe_group(_host, cards, *, reason):
            del _host, reason
            members = tuple(cards)
            dispatched.append((tuple(c.ref for c in members), all(c.tapped for c in members)))
        with patch("quorune.rules.tap_creatures_flash_cost.dispatch_tapped_cost_group", side_effect=_observe_group):
            tapped_cards = commit_tap_permanents_flash_payment(host, "A", spell, finalized)
        self.assertEqual(refs, [c.ref for c in tapped_cards])
        self.assertEqual([(tuple(refs), True)], dispatched)
        self.assertTrue(all(c.tapped for c in creatures))
        self.assertEqual(3, sum(1 for row in host.logs if row["code"] == "cost.tap"))

        # Payment snapshot rejects duplicate objects and wrong count.
        fact = tap_permanents_flash_payment_fact(spec, tuple(creatures))
        dup_fact = deepcopy(fact)
        dup_fact["objects"][2] = dict(dup_fact["objects"][0])
        creatures[0].tapped = creatures[1].tapped = creatures[2].tapped = False
        with self.assertRaises(TapPermanentsFlashError):
            validate_tap_permanents_flash_payment(host, "A", spell, {TAP_FLASH_OPTION_FIELD: dup_fact})

    def test_privacy_and_json_round_trip_replay_preserve_hash(self) -> None:
        host, spell, creatures = self._scene(flyers=3)
        paid = tap_permanents_flash_variants(
            host,
            "A",
            spell,
            [{"id": "printed", "kind": "normal", "requirements": {"GENERIC": 4, "B": 2}}],
            independent_timing_legal=False,
        )[0]
        finalized = finalize_tap_permanents_flash_selection(
            host, "A", spell, paid, {TAP_FLASH_CHOICE_FIELD: [c.ref for c in creatures]}
        )
        # Hidden hand cards belonging to other seats never enter tap candidates or payment facts.
        serialized_option = json.dumps(finalized)
        self.assertNotIn("Opaque Hand Sentinel", serialized_option)
        self.assertNotIn("SEC-1", serialized_option)
        self.assertNotIn("secret-1", serialized_option)

        # Commit and verify full JSON state serialization round-trip preserves authoritative_state_hash.
        with patch("quorune.rules.tap_creatures_flash_cost.dispatch_tapped_cost_group"):
            commit_tap_permanents_flash_payment(host, "A", spell, finalized)
        expected_hash = authoritative_state_hash(host.state)
        payload = json.dumps(host.state.to_dict())
        reloaded = GameState.from_dict(json.loads(payload))
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded))
        self.assertTrue(all(reloaded.cards[c.object_id].tapped for c in creatures))
        self.assertFalse(reloaded.cards["ground-1"].tapped)
        self.assertFalse(reloaded.cards["foreign-1"].tapped)


class TapPermanentsFlashNativeReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        temp_dir = Path(cls.temporary.name)
        db_path = temp_dir / "tap-flash-neutral.sqlite3"
        base = json.loads(
            (ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf-8")
        )
        base_cards = [
            row
            for row in base["cards"]
            if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}
        ]
        neutral_cards = [
            {
                "oracle_id": "00000000-0000-4000-8000-000000009701",
                "name": "Generic Tap Flash Creature",
                "mana_cost": "{2}{W}",
                "cmc": 3,
                "type_line": "Creature — Rogue",
                "oracle_text": THREE_FLYERS_LINE,
                "power": "2",
                "toughness": "2",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal"},
            },
            {
                "oracle_id": "00000000-0000-4000-8000-000000009702",
                "name": "Generic Winged Body",
                "mana_cost": "{1}{W}",
                "cmc": 2,
                "type_line": "Creature — Bird",
                "oracle_text": "Flying",
                "power": "1",
                "toughness": "1",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": ["Flying"],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal"},
            },
            {
                "oracle_id": "00000000-0000-4000-8000-000000009703",
                "name": "Generic Ground Body",
                "mana_cost": "{1}{W}",
                "cmc": 2,
                "type_line": "Creature — Bear",
                "oracle_text": "",
                "power": "2",
                "toughness": "2",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal"},
            },
            {
                "oracle_id": "00000000-0000-4000-8000-000000009704",
                "name": "Generic Hidden Sentinel",
                "mana_cost": "{W}",
                "cmc": 1,
                "type_line": "Instant",
                "oracle_text": "Draw a card.",
                "colors": ["W"],
                "color_identity": ["W"],
                "keywords": [],
                "produced_mana": [],
                "layout": "normal",
                "released_at": "2026-01-01",
                "legalities": {"commander": "legal"},
            },
        ]
        fixture_json = temp_dir / "tap-flash-neutral.json"
        fixture_json.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "fixture_kind": "public_exact-list_card_data",
                    "source": "Synthetic neutral tap-flash replay fixtures",
                    "cards": [*base_cards, *neutral_cards],
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        build_fixture_database([fixture_json], db_path)
        attach_fixture_db_deck(
            cls,
            db_path,
            "Neutral Tap Flash",
            commander="Generic Bound Commander",
            land="Generic Bound Plains",
        )

    def _offers(self, session) -> list[dict[str, object]]:
        return session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]

    def _opposing_turn(self, session) -> None:
        land_action = next(row for row in self._offers(session) if row.get("action") == "play_land")
        played = session.act("pilot:A", {"action_id": land_action["id"]})
        self.assertTrue(played.ok, played.summary)
        self.until(
            session,
            lambda current: current.state.active_player == "B"
            and current.state.phase == "precombat_main"
            and current.state.pending_decision is not None
            and current.state.pending_decision.kind == "priority",
        )
        self.priority(session, "A")

    def _build_scene(self, seed: int, *, flyers: int):
        session = self.session(seed)
        source = self.add(session.engine, "Generic Tap Flash Creature", zone="hand")
        creatures = [
            self.add(session.engine, "Generic Winged Body", ref=f"tap-flash-flyer-{idx}")
            for idx in range(flyers)
        ]
        ground = self.add(session.engine, "Generic Ground Body", ref="tap-flash-ground-0")
        plains = [
            self.add(session.engine, "Generic Bound Plains", ref=f"tap-flash-plains-{idx}")
            for idx in range(3)
        ]
        hidden = self.add(
            session.engine,
            "Generic Hidden Sentinel",
            seat="C",
            zone="hand",
            ref="tap-flash-private-c",
        )
        session.state.config.semantic_policy = "trusted_only"
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        return session, source, creatures, ground, plains, hidden

    def test_live_opposing_turn_tap_flash_cast_commit_and_replay_roundtrip(self) -> None:
        session, source, flyers, ground, plains, hidden = self._build_scene(1044101, flyers=3)
        # Mark one flyer as summoning-sick on the opposing turn before checkpointing (CR 302.6).
        self._opposing_turn(session)
        flyers[0].acquired_control_turn_count = session.state.turn_sequence
        self.checkpoint(session)

        offered = next(row for row in self._offers(session) if row["id"] == f"cast:{source.ref}")
        options = offered["cost_options"]
        self.assertEqual(1, len(options))
        paid_option = options[0]
        self.assertIn("+tap-flash", paid_option["id"])
        self.assertNotIn("Generic Hidden Sentinel", json.dumps(offered))
        self.assertNotIn(hidden.ref, json.dumps(offered))

        source_data = session.engine._effective_card_data(session.state.cards[source.object_id])
        self.assertNotIn("flash", {str(k).casefold() for k in source_data.get("keywords", ())})

        flyer_refs = [c.ref for c in flyers]
        before_hash = authoritative_state_hash(session.state)
        for bad_payload in (
            {"action_id": offered["id"], "cost_option": paid_option["id"], "tap_flash_cards": flyer_refs[:2], "pay": "auto"},
            {"action_id": offered["id"], "cost_option": paid_option["id"], "tap_flash_cards": [flyer_refs[0], flyer_refs[1], ground.ref], "pay": "auto"},
            {"action_id": offered["id"], "cost_option": paid_option["id"], "tap_flash_cards": [flyer_refs[0], flyer_refs[0], flyer_refs[1]], "pay": "auto"},
            {"action_id": offered["id"], "cost_option": "printed", "pay": "auto", "ignore_timing": True},
        ):
            with self.subTest(bad_payload=bad_payload):
                rejected = session.act("pilot:A", bad_payload)
                self.assertFalse(rejected.ok)
                self.assertEqual(before_hash, authoritative_state_hash(session.state))

        foreign = session.act(
            "pilot:D",
            {
                "action_id": offered["id"],
                "cost_option": paid_option["id"],
                "tap_flash_cards": flyer_refs,
                "pay": "auto",
            },
        )
        self.assertFalse(foreign.ok)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))

        cast_result = session.act(
            "pilot:A",
            {
                "action_id": offered["id"],
                "cost_option": paid_option["id"],
                "tap_flash_cards": flyer_refs,
                "pay": "auto",
            },
        )
        self.assertTrue(cast_result.ok, cast_result.summary)
        self.assertTrue(all(session.state.cards[c.object_id].tapped for c in flyers))
        self.assertFalse(session.state.cards[ground.object_id].tapped)
        self.assertTrue(all(session.state.cards[p.object_id].tapped for p in plains))
        self.assertEqual(0, sum(session.state.players["A"].mana_pool.values()))
        self.assertEqual("stack", session.state.cards[source.object_id].zone)

        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[source.object_id].zone)
        resolved_data = session.engine._effective_card_data(session.state.cards[source.object_id])
        self.assertNotIn("flash", {str(k).casefold() for k in resolved_data.get("keywords", ())})

        expected_hash = authoritative_state_hash(session.state)
        resumed = self.replay(session, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(resumed.state))
        self.assertTrue(all(resumed.state.cards[c.object_id].tapped for c in flyers))
        self.assertFalse(resumed.state.cards[ground.object_id].tapped)
        self.assertEqual("battlefield", resumed.state.cards[source.object_id].zone)
        resumed_data = resumed.engine._effective_card_data(resumed.state.cards[source.object_id])
        self.assertNotIn("flash", {str(k).casefold() for k in resumed_data.get("keywords", ())})

    def test_live_opposing_turn_tap_flash_unavailable_with_too_few_flyers(self) -> None:
        session, source, _flyers, _ground, _plains, _hidden = self._build_scene(1044102, flyers=2)
        self._opposing_turn(session)
        offered = next(
            (row for row in self._offers(session) if row["id"] == f"cast:{source.ref}"),
            None,
        )
        self.assertIsNone(offered)
        before_hash = authoritative_state_hash(session.state)
        rejected = session.act(
            "pilot:A",
            {"action_id": f"cast:{source.ref}", "pay": "auto", "ignore_timing": True},
        )
        self.assertFalse(rejected.ok)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))
        resumed = self.replay(session, load=True)
        self.assertEqual(before_hash, authoritative_state_hash(resumed.state))


if __name__ == "__main__":
    unittest.main()
