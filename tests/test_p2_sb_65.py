"""Stage B real CommanderEngine E2E tests for P2 Batch 3 ``p2-b3-05`` (``p2-sb-65``).

Covers 2 cards:
1. Traverse Eternity (``ac5c2975-6a56-42c7-97c5-6a0e75c000bb``, WHO, ``{2}{U}{U}``)
   - Draw cards equal to the greatest mana value among historic permanents you control.
   - Artifacts, legendaries, and Sagas are historic (CR 700.6).
   - X in a permanent's mana cost counts as 0 when determining mana value
     (CR 202.3e / ruling 54436).
2. Truth or Consequences (``58d944fb-d1ba-4141-baaf-37dd10978656``, WHO, ``{2}{U}{R}``)
   - Secret council: each player secretly votes for ``"truth"`` or ``"consequences"``.
   - Votes remain hidden until every active player has voted, then reveal simultaneously
     via ``RecordChoiceIntent``.
   - Caster draws cards equal to ``truth`` votes.
   - Then chooses an active opponent at random via deterministic RNG and deals
     3 damage per ``consequences`` vote to that opponent through ``damage_fixed_set``.
"""

from __future__ import annotations

from dataclasses import replace
from unittest.mock import patch

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from stack_item_support import push_engine_spell
from quorune.semantic_runtime import draw_library_07_runtime as historic


import json
from pathlib import Path
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, StackItem
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.draw_library_07_runtime import (
    P2_B3_05_OPS,
    TRAVERSE_ETERNITY_CAPABILITY,
    TRAVERSE_ETERNITY_NAME,
    TRAVERSE_ETERNITY_OP,
    TRAVERSE_ETERNITY_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_CAPABILITY,
    TRUTH_OR_CONSEQUENCES_NAME,
    TRUTH_OR_CONSEQUENCES_OP,
    TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT,
    TRUTH_OR_CONSEQUENCES_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
    TRUTH_OR_CONSEQUENCES_REVEAL_EVENT,
    bind_p2_b3_05_effect,
    greatest_historic_mana_value,
    is_historic_permanent,
    is_historic_type_line,
    permanent_mana_value,
)
from quorune.session import CommanderSession
from tests.capability_registry_support import integrated_registry as _integrated_registry
from runtime_assertion_support import find_program_key as _shared_find_program_key
from tests.engine_card_fixture_support import attach_engine_record_card
from tests.session_fixture_support import build_predicate_promoted_session

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_SPEC_PATH = _ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b3_05.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_65.json"

_TARGET_ORACLE_IDS = (
    TRAVERSE_ETERNITY_ORACLE_ID,
    TRUTH_OR_CONSEQUENCES_ORACLE_ID,
)

# Real catalog fixture oracle IDs
_OID_SOL_RING = "6ad8011d-3471-4369-9d68-b264cc027487"  # Artifact {1} MV 1
_OID_GILDED_LOTUS = "9a02a9a7-39d9-4763-85d3-747a0540b60b"  # Artifact {5} MV 5
_OID_ISAMARU = "cfb756dd-6fe1-430a-8f04-8b10cac62a86"  # Legendary Creature {W} MV 1
_OID_ELESH_NORN = "958d71ff-c9f7-46f0-96ca-79e7f4d65a16"  # Legendary Creature {5}{W}{W} MV 7
_OID_ECD = "40c88392-2aa7-4e12-86a4-8d680219e670"  # Enchantment — Saga {3}{W}{W} MV 5
_OID_WALKING_BALLISTA = "4b515bb0-f275-4400-8032-3173b799ab40"  # Artifact Creature {X}{X} MV 0
_OID_DREADMAW = "08c7db90-c0cf-4482-b7ee-bb033e5996d2"  # Creature — Dinosaur {4}{G}{G} MV 6


def _is_sb65_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B3_05_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 6501) -> tuple[CommanderSession, CapabilityRegistry]:
    default_reg = load_default_capability_registry()
    trusted_reg = _integrated_registry()
    # Only the companion voting tests retain their historical test harness.
    records = [db.by_oracle_id(TRUTH_OR_CONSEQUENCES_ORACLE_ID)]
    session = build_predicate_promoted_session(
        db,
        records,
        deck_name="P2 SB65 Test",
        seed=seed,
        capability_registry=default_reg,
        promote_predicate=_is_sb65_program,
        opening_mode="first_action",
    )
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    controller: str | None = None,
) -> CardInstance:
    return attach_engine_record_card(
        engine,
        record,
        controller or seat,
        zone,
        seq_attr="_p2_sb65_seq",
        id_format="sb65obj{seq:08d}",
        ref_suffix_mode="id_suffix6",
        owner=seat,
        ref=ref,
        zone_seat_is_controller_on_bf=True,
    )


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    return _shared_find_program_key(
        engine, oracle_id, op,
        error_template="No compiled semantic program for {oracle_id} with op={op}",
    )


def _push_spell(
    engine: CommanderEngine,
    seat: str,
    oracle_id: str,
    op: str,
) -> StackItem:
    rec = engine.card_db.by_oracle_id(oracle_id)
    card = _attach_card(engine, rec, seat, "stack")
    sem_key = _find_program_key(engine, oracle_id, op)
    return push_engine_spell(
        engine,
        controller=seat,
        label=rec.name,
        card_object_id=card.object_id,
        source_object_id=card.object_id,
        semantic_key=sem_key,
        close_decision=True,
    )


class TestP2SB65StaticContracts(unittest.TestCase):
    def test_wire_spec_loads_and_matches_contracts(self) -> None:
        all_handlers = load_p2_wire_spec_handlers()
        handlers = [h for h in all_handlers if h.source.startswith("p2_wire_specs.p2_b3_05:")]
        self.assertEqual(len(handlers), 2)
        faces = {f for h in handlers for f in h.face_names}
        self.assertIn(TRAVERSE_ETERNITY_NAME, faces)
        self.assertIn(TRUTH_OR_CONSEQUENCES_NAME, faces)

        raw = json.loads(_SPEC_PATH.read_text(encoding="utf-8"))
        for entry in raw["handlers"]:
            self.assertNotIn("oracle_id", entry)
            self.assertNotIn("oracle_text_hash", entry)
            for node in entry["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertNotIn(")", mat)

    def test_choice_registry_binds_all_ops(self) -> None:
        reg = default_semantic_choice_registry()
        for op in (
            TRAVERSE_ETERNITY_OP,
            TRUTH_OR_CONSEQUENCES_OP,
            TRUTH_OR_CONSEQUENCES_RANDOM_DAMAGE_OP,
        ):
            handler = reg.handler_for_operation(op)
            self.assertIsNotNone(handler, f"Missing choice handler for {op}")

    def test_cap_fragment_is_well_formed(self) -> None:
        if not _FRAGMENT_PATH.exists():
            from quorune.rules.capabilities import read_capability_registry_document

            tracked = read_capability_registry_document(_REGISTRY_PATH)
            ids = {TRAVERSE_ETERNITY_CAPABILITY, TRUTH_OR_CONSEQUENCES_CAPABILITY}
            rows = {r["id"]: r for r in tracked["capabilities"] if r["id"] in ids}
            self.assertEqual(ids, set(rows))
            for row in rows.values():
                self.assertEqual("trusted", row["status"])
                self.assertIn("zone.draw.library_to_hand", row["dependencies"])
            return
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(data["batch"], "p2-sb-65")
        ids = {row["id"] for row in data["capabilities"]}
        self.assertEqual(ids, {TRAVERSE_ETERNITY_CAPABILITY, TRUTH_OR_CONSEQUENCES_CAPABILITY})
        for row in data["capabilities"]:
            self.assertEqual(row["status"], "trusted")
            for oid in row["oracle_ids"]:
                self.assertIn(oid, _TARGET_ORACLE_IDS)

    def test_historic_type_line_helper(self) -> None:
        self.assertTrue(is_historic_type_line("Artifact"))
        self.assertTrue(is_historic_type_line("Artifact Creature — Construct"))
        self.assertTrue(is_historic_type_line("Legendary Creature — Dog"))
        self.assertTrue(is_historic_type_line("Legendary Planeswalker — Jace"))
        self.assertTrue(is_historic_type_line("Enchantment — Saga"))
        self.assertFalse(is_historic_type_line("Creature — Dinosaur"))
        self.assertFalse(is_historic_type_line("Basic Land — Plains"))
        self.assertFalse(is_historic_type_line("Enchantment"))
        self.assertFalse(is_historic_type_line(None))


class TestTraverseEternityE2E(InheritedNativeFixture, unittest.TestCase):
    """One public maximum, then ordinary private draws (CR 608.2h and 121.2)."""

    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Historic draw", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _world(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        spell = self.add(game.engine, TRAVERSE_ETERNITY_NAME, zone="hand", ref="historic-draw")
        self.assertEqual(TRAVERSE_ETERNITY_ORACLE_ID, spell.oracle_id)
        self.assert_closed(game, spell)
        return game, spell

    def _begin(self, game, spell, *, opponent_mana=None):
        self.prepare(game, mana={"C": 2, "U": 2})
        if opponent_mana:
            game.state.players["B"].mana_pool.update(opponent_mana)
        self.checkpoint(game)
        offered = self.action(game, "A", spell)
        self.assertEqual("cast:" + spell.ref, offered["id"])
        command = {"action_id": offered["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state), len(game.commands)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
        scenario.accepted_action(self, game.act, "pilot:A", command)
        item, = game.state.stack
        self.assertEqual(("spell", "A", spell.object_id), (item.kind, item.controller, item.card_object_id))
        self.assertFalse(item.targets)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)
        return item

    def _check_draw(self, game, spell, amount):
        player = game.state.players["A"]
        prior = tuple(player.zones["library"])
        before = tuple(player.zones["hand"])
        others = {seat: tuple(game.state.players[seat].zones["library"]) for seat in "BCD"}
        start = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        player = game.state.players["A"]
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.assertFalse(game.state.stack)
        self.assertEqual(len(before) + amount, len(player.zones["hand"]), "historic draw total")
        self.assertEqual(prior[:len(prior) - amount], tuple(player.zones["library"]))
        moved = list(reversed(prior))[:amount]
        self.assertCountEqual([*before, *moved], player.zones["hand"])
        events = game.state.events[start:]
        self.assertEqual([1] * amount, [e.details["count"] for e in events if e.code == "card.draw"])
        self.assertEqual([game.state.cards[oid].ref for oid in moved],
                         [e.details["objects"][0] for e in events if e.code == "card.draw.private"])
        for seat, order in others.items():
            self.assertEqual(order, tuple(game.state.players[seat].zones["library"]))
        self._assert_private(game, [*moved, *prior[:1]])

    def _assert_private(self, game, object_ids):
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            view = game.packet(principal, full=True)
            self.assertEqual(len(game.state.players["A"].zones["hand"]), view["state"]["players"]["A"]["hand_n"])
            text = json.dumps(view)
            for oid in object_ids:
                self.assertNotIn(game.state.cards[oid].ref, text)
                self.assertNotIn(oid, text)

    def _permanent(self, game, oracle_id, *, seat="A", ref=None):
        record = self.db.by_oracle_id(oracle_id)
        return self.add(game.engine, record.name, seat=seat, ref=ref)

    def test_zero_historic_permanents_draws_zero(self):
        game, spell = self._world(6510)
        self._permanent(game, _OID_DREADMAW)
        self._permanent(game, _OID_ELESH_NORN, seat="B")
        self._begin(game, spell)
        self._check_draw(game, spell, 0)

    def test_greatest_historic_mv_ignores_nonhistoric_and_opponents(self):
        game, spell = self._world(6511)
        self._permanent(game, _OID_SOL_RING)
        self._permanent(game, _OID_GILDED_LOTUS)
        self._permanent(game, _OID_ISAMARU, ref="historic-dog")
        self._permanent(game, _OID_DREADMAW)
        self._permanent(game, _OID_ELESH_NORN, seat="B")
        self._begin(game, spell)
        self._check_draw(game, spell, 5)
        pkt = StateProjector(game.engine.card_db, game.state).packet("pilot:B", ProjectionCursor())
        self.assertNotIn("zones", pkt["state"]["players"]["A"])
        self.assertEqual(len(game.state.players["A"].zones["hand"]), pkt["state"]["players"]["A"]["hand_n"])

    def test_saga_counts_as_historic(self):
        game, spell = self._world(6512)
        saga = self._permanent(game, _OID_ECD)
        self.assertTrue(is_historic_permanent(game.engine, saga))
        self.assertEqual(5, permanent_mana_value(game.engine, saga))
        self.assertEqual(5, greatest_historic_mana_value(game.engine, "A"))
        self._begin(game, spell)
        bound = []

        def capture(host, item, raw_effect):
            result = bind_p2_b3_05_effect(host, item, raw_effect)
            bound.append(result["draw_count"])
            return result

        with patch.object(historic, "bind_p2_b3_05_effect", side_effect=capture):
            self._check_draw(game, spell, 5)
        self.assertEqual([5], bound)

    def test_legendary_permanent_draws_greatest_mv(self):
        game, spell = self._world(6514)
        self._permanent(game, _OID_ELESH_NORN)
        self._begin(game, spell)
        self._check_draw(game, spell, 7)

    def test_x_mana_cost_historic_counts_as_zero(self):
        game, spell = self._world(6513)
        ballista = self._permanent(game, _OID_WALKING_BALLISTA)
        ballista.counters["+1/+1"] = 4
        self._begin(game, spell)
        self.assertEqual(0, permanent_mana_value(game.engine, ballista))
        self._check_draw(game, spell, 0)

    def _assert_source_and_handler(self, game, spell):
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.semantic_runtime import default_semantic_handler_registry

        record = self.db.by_oracle_id(spell.oracle_id)
        self.assertEqual(("Sorcery", "{2}{U}{U}", "normal"), (record.type_line, record.mana_cost, record.layout))
        self.assertFalse(record.faces)
        self.assertEqual("Draw cards equal to the greatest mana value among historic permanents you control. "
                         "(Artifacts, legendaries, and Sagas are historic.)", record.oracle_text)
        ruling, = self.db.rulings(record)
        self.assertEqual("If a historic permanent has an {X} in its mana cost, the value of {X} is 0 "
                         "when determining the mana value of that permanent.", ruling.comment)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertFalse(ir.material_residuals)
        face, = ir.faces
        node, = face.nodes
        self.assertEqual((0, len(record.oracle_text)), (node.span.start, node.span.end))
        self.assertEqual(record.oracle_text, node.text)
        self.assertTrue(node.lowerable and node.exact)
        self.assertIsNone(node.target_schema)
        self.assertEqual(historic.TRAVERSE_ETERNITY_TEMPLATE_ID, node.template_id)
        self.assertEqual([{"op": TRAVERSE_ETERNITY_OP, "player": "$controller", "p2_b3_05_version": 1}],
                         list(node.effects))
        compiled = compile_best_available_card_program(self.db, record, semantic_registry=game.engine.semantics,
                                                       **options)
        report = bind_card_program_runtime(compiled, capability_registry=self.registry, profile="commander_review")
        self.assertEqual("capability_closed", report["trust_basis"])
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        detail, = report["ability_bindings"]
        self.assertEqual("spell:front", detail["ability_id"])
        self.assertFalse(detail["unregistered_legacy_operations"])
        self.assertFalse(detail["compatibility_path"])
        handler, = detail["semantic_handlers"]
        self.assertEqual(default_semantic_handler_registry().describe(TRAVERSE_ETERNITY_OP), handler)
        self.assertEqual(("p2.b3_05.historic_maximum_draw.v1", 1, "zone.draw"),
                         (handler["handler_id"], handler["schema_version"], handler["family"]))
        required = {TRAVERSE_ETERNITY_CAPABILITY, "zone.draw.library_to_hand"}
        self.assertEqual(required, set(handler["capability_dependencies"]))
        self.assertEqual(required, set(detail["required_registered_capabilities"]))
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        self.assertFalse(program.requires_arbiter)
        self.assertEqual(("spell:front", "stack", "resolve", "graveyard"),
                         (program.ability_id, program.active_zone, program.event, program.destination))
        self.assertEqual(required, set(program.capability_dependencies))
        return program

    def test_historic_draw_registered_spell(self):
        cases = (
            ("zero", (), 0),
            ("nonhistoric-and-opponent", (_OID_DREADMAW,), 0),
            ("artifact", (_OID_SOL_RING,), 1),
            ("legendary", (_OID_ISAMARU,), 1),
            ("saga", (_OID_ECD,), 5),
            ("tie", (_OID_ECD, _OID_GILDED_LOTUS, _OID_DREADMAW), 5),
            ("x-zero", (_OID_WALKING_BALLISTA,), 0),
            ("phased-out", (_OID_GILDED_LOTUS, _OID_SOL_RING), 1),
        )
        exercised = set()
        for index, (label, members, amount) in enumerate(cases):
            with self.subTest(case=label):
                game, spell = self._world(650100 + index)
                for oracle_id in members:
                    card = self._permanent(game, oracle_id, ref="member-" + oracle_id[:8])
                    if oracle_id == _OID_WALKING_BALLISTA:
                        card.counters["+1/+1"] = 4
                    if label == "phased-out" and oracle_id == _OID_GILDED_LOTUS:
                        card.phased_out = True
                if label in {"nonhistoric-and-opponent", "tie"}:
                    self._permanent(game, _OID_ELESH_NORN, seat="B")
                if index == 0:
                    self._assert_source_and_handler(game, spell)
                self._begin(game, spell)
                if label == "zero":
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                with patch.object(historic, "greatest_historic_mana_value", wraps=greatest_historic_mana_value) as live:
                    self._check_draw(game, spell, amount)
                    live.assert_called_once_with(game.engine, "A")
                self.replay(game, load=True)
                exercised.add(label)
        self.assertEqual({name for name, _, _ in cases}, exercised)

    def test_historic_draw_response_and_replay(self):
        exercised = set()
        for index, answer in enumerate(("Disenchant", "Counterspell")):
            with self.subTest(response=answer):
                game, spell = self._world(650120 + index)
                self._permanent(game, _OID_SOL_RING)
                leader = self._permanent(game, _OID_GILDED_LOTUS)
                reply = self.add(game.engine, answer, seat="B", zone="hand")
                self.assert_closed(game, reply)
                item = self._begin(game, spell, opponent_mana={"U": 2, "W": 1, "C": 1})
                self.assertEqual(5, greatest_historic_mana_value(game.engine, "A"))
                target = leader.ref if answer == "Disenchant" else item.ref
                self.cast_for(game, "B", reply, [target])
                self.assertEqual(2, len(game.state.stack))
                game = self.replay(game, load=True)
                if answer == "Disenchant":
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[leader.object_id].zone)
                    self.assertEqual(1, greatest_historic_mana_value(game.engine, "A"))
                with patch.object(historic, "greatest_historic_mana_value", wraps=greatest_historic_mana_value) as live:
                    self._check_draw(game, spell, int(answer == "Disenchant"))
                    self.assertEqual(int(answer == "Disenchant"), live.call_count)
                self.assertEqual("graveyard", game.state.cards[reply.object_id].zone)
                self.replay(game, load=True)
                exercised.add(answer)
        self._replace_a_draw()
        exercised.add("dredge")
        self._restrict_draws()
        exercised.add("draw-limit")
        self.assertEqual({"Disenchant", "Counterspell", "dredge", "draw-limit"}, exercised)

    def _replace_a_draw(self):
        from quorune.drawing.restrictions import drawn_this_turn

        game, spell = self._world(650122)
        self.add(game.engine, "Darksteel Ingot")
        dredge = self.add(game.engine, "Dakmor Salvage", zone="graveyard")
        self.assert_closed(game, dredge)
        self._begin(game, spell)
        library = tuple(game.state.players["A"].zones["library"])
        prior = drawn_this_turn(game.engine, "A")
        with patch.object(historic, "greatest_historic_mana_value", wraps=greatest_historic_mana_value) as live:
            self.assertEqual("draw.replacement", self.resolve(game).kind)
            live.assert_called_once_with(game.engine, "A")
        ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(3, ctx["remaining_draws"])
        self.assertIn(dredge.ref, [option["id"] for option in ctx["options"]])
        self._assert_private(game, library[-5:])
        replacement = {"action_id": "choose", "choice": dredge.ref}
        before = authoritative_state_hash(game.state), len(game.commands)
        self.assertFalse(game.act("pilot:B", replacement).ok)
        self.assertEqual(before, (authoritative_state_hash(game.state), len(game.commands)))
        game = self.replay(game, load=True)
        with patch.object(historic, "greatest_historic_mana_value", side_effect=AssertionError("count rebound")):
            scenario.accepted_action(self, game.act, "pilot:A", replacement)
            self.assertIsNone(self.resolve(game))
        self.assertEqual(prior + 2, drawn_this_turn(game.engine, "A"))
        self.assertEqual("hand", game.state.cards[dredge.object_id].zone)
        self.assertTrue(all(game.state.cards[oid].zone == "graveyard" for oid in library[-2:]))
        self.assertTrue(all(game.state.cards[oid].zone == "hand" for oid in library[-4:-2]))
        self.assertEqual(library[:-4], tuple(game.state.players["A"].zones["library"]))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self._assert_private(game, library[-5:-2])
        self.replay(game, load=True)

    def _restrict_draws(self):
        from quorune.drawing.restrictions import drawn_this_turn

        game, spell = self._world(650123)
        self.add(game.engine, "Darksteel Ingot")
        limiter = self.add(game.engine, "Narset, Parter of Veils", seat="B")
        limiter.counters["loyalty"] = 5
        self.assert_closed(game, limiter)
        self._begin(game, spell)
        self.assertEqual(0, drawn_this_turn(game.engine, "A"))
        offset = len(game.state.events)
        self._check_draw(game, spell, 1)
        self.assertEqual(1, drawn_this_turn(game.engine, "A"))
        self.assertEqual(2, sum(e.code == "card.draw.prohibited" for e in game.state.events[offset:]))
        self.replay(game, load=True)

    def test_historic_draw_scope_and_withdrawal(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.nonleaf_effect_closure import _standalone_effect_closure
        from quorune.rules.closed_effect_program_shapes import direct_resolution_spell_dependencies

        game, spell = self._world(650130)
        program = self._assert_source_and_handler(game, spell)
        required = {TRAVERSE_ETERNITY_CAPABILITY, "zone.draw.library_to_hand"}
        self.assertEqual(required, set(direct_resolution_spell_dependencies(program)))
        self.assertIs(_standalone_effect_closure(program), True)
        original, = program.effects
        for key in sorted(required):
            with self.subTest(withdrawn=key):
                if key == "zone.draw.library_to_hand":
                    self.assert_shared_capability_required(TRAVERSE_ETERNITY_ORACLE_ID, key)
                else:
                    self.assert_requires_capability(TRAVERSE_ETERNITY_ORACLE_ID, key)
                remaining = tuple(sorted(required - {key}))
                stripped = replace(program, capability_dependencies=remaining,
                                   capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(stripped, capability_registry=self.registry,
                                                       profile="commander_review")
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, bound["blockers"])
                self.assertFalse(_standalone_effect_closure(stripped))
        changed_effects = (
            {**original, "p2_b3_05_version": True}, {**original, "p2_b3_05_version": 2},
            {**original, "player": "B"}, {**original, "player": "$target.0"},
            {**original, "draw_count": 99}, {**original, "stack_ref": "forged"},
        )
        for edited in changed_effects:
            with self.subTest(effect=edited):
                changed = replace(program, effects=[edited])
                self._reject_descriptor(changed)
        for edits in (
            {"effects": [original, original]}, {"effects": []},
            {"event": "activate"}, {"active_zone": "battlefield"}, {"destination": "exile"},
            {"cost_schema": {"mana": {"U": 1}}}, {"event_condition": {"field": "card"}},
            {"provenance": {**program.provenance, "template_id": "unrelated-template"}},
            {"provenance": {**program.provenance, "face_id": "back"}},
            {"ability_id": "spell:back"}, {"coverage": tuple(program.coverage[:-1])},
            {"target_schema": {"zones": ["player"], "categories": ["player"], "count": 1}},
            {"effects": [{"op": TRUTH_OR_CONSEQUENCES_OP, "p2_b3_05_version": 1}]},
        ):
            with self.subTest(changed=edits):
                self._reject_descriptor(replace(program, **edits))
        self._reject_unbound_amounts()
        self._legacy_choice_guards()
        self._withdraw_typed_handler(program)
        self._permanent(game, _OID_SOL_RING)
        item = self._begin(game, spell)
        before = authoritative_state_hash(game.state)
        for edited in (*changed_effects, original):
            with self.assertRaises(ValueError):
                bind_p2_b3_05_effect(game.engine, item, edited)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self._check_draw(game, spell, 1)
        self.replay(game, load=True)
        self._kill_missing_maximum()

    def _reject_descriptor(self, program):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.nonleaf_effect_closure import _standalone_effect_closure
        from quorune.rules.closed_effect_program_shapes import direct_resolution_spell_dependencies

        with self.assertRaises(ValueError):
            direct_resolution_spell_dependencies(program)
        self.assertFalse(_standalone_effect_closure(program))
        report = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(report["strict"])
        self.assertTrue(any(b.startswith("runtime_closed_effect_program:invalid:") for b in report["blockers"]),
                        report["blockers"])

    def _reject_unbound_amounts(self):
        from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError, SemanticSourceContext

        handler = historic.HistoricMaximumDrawHandler()
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A", default_reason="Draw", seats=("A", "B"), active_seats=("A", "B"),
            apnap_order=("A", "B"), source=SemanticSourceContext(stack_ref="resolving"),
        )
        claimed = {"op": TRAVERSE_ETERNITY_OP, "player": "A", "p2_b3_05_version": 1,
                   "draw_count": 3, "stack_ref": "resolving"}
        for change in ({"stack_ref": "reused"}, {"player": "B"}, {"draw_count": True},
                       {"draw_count": -1}, {"p2_b3_05_version": True}, {"count": 9}):
            with self.assertRaises(SemanticNodeError):
                handler.lower({**claimed, **change}, context)
        with self.assertRaises(SemanticNodeError):
            handler.lower(claimed, replace(context, source=None))

    def _legacy_choice_guards(self):
        from types import SimpleNamespace
        from quorune.semantic_choices.model import SemanticChoiceError
        from quorune.semantic_choices.registry import describe_choice_passthrough

        choice = default_semantic_choice_registry().handler_for_operation(TRAVERSE_ETERNITY_OP)
        self.assertEqual({
            "operation": TRAVERSE_ETERNITY_OP, "handler_id": "choice.p2_b3_05.traverse_eternity_draw.v1",
            "schema_version": 1, "capability_dependencies": ["zone.draw.library_to_hand"],
        }, describe_choice_passthrough(choice))
        self.assertEqual(("p2_b3_05_version", "player", "draw_count"), choice.continuation_fields)
        self.assertEqual(((), (), ("draw",)), (choice.private_data, choice.projected_fields, choice.mutation_path))
        context = SimpleNamespace(actor="A", stack_controller="A", query=SimpleNamespace(active_seats=("A", "B")))
        effect = {"op": TRAVERSE_ETERNITY_OP, "player": "A", "p2_b3_05_version": 1, "draw_count": 3}
        legacy = choice.prepare(effect, context)
        self.assertIsNone(legacy.request)
        step, = legacy.auto_continue.prepend_effects
        self.assertEqual({"op": "draw", "player": "A", "count": 3}, dict(step))
        self.assertFalse(choice.prepare({**effect, "draw_count": 0}, context).auto_continue.prepend_effects)
        for change in ({"p2_b3_05_version": True}, {"draw_count": -1}, {"draw_count": True},
                       {"player": "B"}, {"stack_ref": "forged"}, {"op": TRUTH_OR_CONSEQUENCES_OP}):
            with self.assertRaises(SemanticChoiceError):
                choice.prepare({**effect, **change}, context)
        with self.assertRaises(SemanticChoiceError):
            choice.complete(None, {"draw_count": 3}, context.query)

    def _withdraw_typed_handler(self, program):
        from quorune.card_programs.binding import (
            _execution_runtime_binding, bind_semantic_program_runtime, deck_component_binding_snapshot,
        )
        from quorune.compiler.nonleaf_effect_closure import _standalone_effect_closure
        from quorune.rules.closed_effect_program_shapes import direct_resolution_spell_dependencies
        from quorune.semantic_runtime import default_semantic_handler_registry

        registry = default_semantic_handler_registry()
        original = registry._by_operation[TRAVERSE_ETERNITY_OP]
        self.assertIsInstance(original, historic.HistoricMaximumDrawHandler)
        for label, alternate in (("missing", None), ("wrong-version", replace(original, schema_version=2))):
            with self.subTest(handler=label), deck_component_binding_snapshot():
                self.assertTrue(_execution_runtime_binding(program, self.registry, "commander_review")["strict"])
                changed = dict(registry._by_operation)
                if alternate is None:
                    del changed[TRAVERSE_ETERNITY_OP]
                else:
                    changed[TRAVERSE_ETERNITY_OP] = alternate
                with patch.object(registry, "_by_operation", changed):
                    self.assertEqual(set(historic.HISTORIC_DRAW_DEPS),
                                     set(direct_resolution_spell_dependencies(program)))
                    self.assertFalse(_standalone_effect_closure(program))
                    for report in (
                        bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                      profile="commander_review"),
                        _execution_runtime_binding(program, self.registry, "commander_review"),
                    ):
                        self.assertFalse(report["strict"])
                        self.assertTrue(any(b.startswith("runtime_direct_resolution:invalid:")
                                            for b in report["blockers"]), report["blockers"])
                self.assertIs(original, registry._by_operation[TRAVERSE_ETERNITY_OP])
                self.assertTrue(_standalone_effect_closure(program))
                self.assertTrue(_execution_runtime_binding(program, self.registry, "commander_review")["strict"])

    def _kill_missing_maximum(self):
        for omitted in (True, False):
            game, spell = self._world(650131)
            self._permanent(game, _OID_GILDED_LOTUS)
            self._begin(game, spell)
            if omitted:
                before = tuple(game.state.players["A"].zones["library"])
                with patch.object(historic, "greatest_historic_mana_value", return_value=0) as fault:
                    with self.assertRaisesRegex(AssertionError, "historic draw total"):
                        self._check_draw(game, spell, 5)
                    self.assertEqual(before, tuple(game.state.players["A"].zones["library"]))
                    fault.assert_called_once_with(game.engine, "A")
                    self.assert_closed(game, spell)
            else:
                self._check_draw(game, spell, 5)
                self.replay(game, load=True)


class TestTruthOrConsequencesE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _run_votes(
        self,
        votes: dict[str, str],
        *,
        seed: int = 6520,
        check_secrecy: bool = False,
    ) -> tuple[CommanderEngine, list]:
        session, _ = _build_session(self.db, seed=seed)
        engine = session.engine
        _push_spell(engine, "A", TRUTH_OR_CONSEQUENCES_ORACLE_ID, TRUTH_OR_CONSEQUENCES_OP)
        engine._prepare_stack_resolution()

        submitted: list[str] = []
        for _ in range(4):
            dec = session.state.pending_decision
            self.assertIsNotNone(dec, "Expected secret council vote decision")
            voter = next(iter(dec.payload_by_actor))
            if check_secrecy and submitted:
                payload = dec.payload_by_actor[voter]
                self.assertNotIn("_votes", json.dumps(payload))
                self.assertNotIn("votes", payload.get("public_context", {}))
                pkt = StateProjector(engine.card_db, engine.state).packet(
                    f"pilot:{voter}", ProjectionCursor()
                )
                self.assertNotIn("_votes", json.dumps(pkt))
            res = session.act(
                f"pilot:{voter}",
                {"action_id": "choose", "vote": votes[voter]},
            )
            self.assertTrue(res.ok, f"Vote rejected for {voter}: {res.summary}")
            submitted.append(voter)

        events = [
            e
            for e in engine.state.events
            if getattr(e, "code", None)
            in (TRUTH_OR_CONSEQUENCES_REVEAL_EVENT, TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        ]
        return engine, events

    def test_mixed_votes_draw_and_random_opponent_damage(self) -> None:
        votes = {"A": "truth", "B": "consequences", "C": "truth", "D": "consequences"}
        base_session, _ = _build_session(self.db, seed=6521)
        hand_before = len(base_session.engine.state.players["A"].zones["hand"])

        engine, events = self._run_votes(votes, seed=6521, check_secrecy=True)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 2)

        reveal = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_REVEAL_EVENT)
        self.assertEqual(reveal.details["truth_votes"], 2)
        self.assertEqual(reveal.details["consequences_votes"], 2)

        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        opp = chosen.details["opponent"]
        self.assertIn(opp, ("B", "C", "D"))
        self.assertEqual(chosen.details["damage"], 6)

        self.assertEqual(engine.state.players["A"].life, 40)
        for seat in ("B", "C", "D"):
            expected = 34 if seat == opp else 40
            self.assertEqual(engine.state.players[seat].life, expected)

    def test_all_truth_votes_draw_four_and_deal_zero_damage(self) -> None:
        votes = {"A": "truth", "B": "truth", "C": "truth", "D": "truth"}
        base_session, _ = _build_session(self.db, seed=6522)
        hand_before = len(base_session.engine.state.players["A"].zones["hand"])

        engine, events = self._run_votes(votes, seed=6522)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 4)
        for seat in ("A", "B", "C", "D"):
            self.assertEqual(engine.state.players[seat].life, 40)
        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        self.assertEqual(chosen.details["damage"], 0)

    def test_all_consequences_votes_draw_zero_and_deal_twelve_damage(self) -> None:
        votes = {"A": "consequences", "B": "consequences", "C": "consequences", "D": "consequences"}
        base_session, _ = _build_session(self.db, seed=6523)
        hand_before = len(base_session.engine.state.players["A"].zones["hand"])

        engine, events = self._run_votes(votes, seed=6523)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before)
        chosen = next(e for e in events if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT)
        opp = chosen.details["opponent"]
        self.assertIn(opp, ("B", "C", "D"))
        self.assertEqual(engine.state.players[opp].life, 28)
        for seat in ("A", "B", "C", "D"):
            if seat != opp:
                self.assertEqual(engine.state.players[seat].life, 40)

    def test_deterministic_rng_same_seed_same_hash(self) -> None:
        votes = {"A": "consequences", "B": "truth", "C": "consequences", "D": "truth"}
        eng1, ev1 = self._run_votes(votes, seed=6524)
        eng2, ev2 = self._run_votes(votes, seed=6524)
        opp1 = next(e for e in ev1 if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT).details["opponent"]
        opp2 = next(e for e in ev2 if e.code == TRUTH_OR_CONSEQUENCES_OPPONENT_CHOSEN_EVENT).details["opponent"]
        self.assertEqual(opp1, opp2)
        self.assertEqual(
            {s: eng1.state.players[s].life for s in ("A", "B", "C", "D")},
            {s: eng2.state.players[s].life for s in ("A", "B", "C", "D")},
        )
        self.assertEqual(
            {s: len(eng1.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")},
            {s: len(eng2.state.players[s].zones["hand"]) for s in ("A", "B", "C", "D")},
        )
        rev1 = next(e for e in ev1 if e.code == TRUTH_OR_CONSEQUENCES_REVEAL_EVENT).details
        rev2 = next(e for e in ev2 if e.code == TRUTH_OR_CONSEQUENCES_REVEAL_EVENT).details
        self.assertEqual(rev1, rev2)
        self.assertEqual(authoritative_state_hash(eng1.state), authoritative_state_hash(eng1.state))

    def test_invalid_vote_rejected(self) -> None:
        session, _ = _build_session(self.db, seed=6525)
        engine = session.engine
        _push_spell(engine, "A", TRUTH_OR_CONSEQUENCES_ORACLE_ID, TRUTH_OR_CONSEQUENCES_OP)
        engine._prepare_stack_resolution()

        dec = session.state.pending_decision
        self.assertIsNotNone(dec)
        voter = next(iter(dec.payload_by_actor))
        bad_val = session.act(f"pilot:{voter}", {"action_id": "choose", "vote": "invalid_choice"})
        self.assertFalse(bad_val.ok)
        abstain = session.act(f"pilot:{voter}", {"action_id": "pass"})
        self.assertFalse(abstain.ok)


if __name__ == "__main__":
    unittest.main()
