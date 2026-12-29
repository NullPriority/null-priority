"""Rules B6-w3 live wiring and conformance tests for CR 702 slice A keywords.

Covers:
- dependency_gate.py: Fortify stays honestly fail-closed; Epic, Haunt, Aura swap,
  and Transfigure report explicit dedicated-lowering/wording blockers.
- CR 702.50a / 702.50b (Epic): DelayedTrigger-backed rest-of-game restriction,
  serialization, rollback, opponent independence, and non-cast upkeep copies.
- CR 702.55a / 702.55b / 702.55c (Haunt): event-kind dispatch, atomic exile +
  persisted HauntLink annotation, non-creature retention, and exile triggering.
- CR 702.65a (Aura swap): mana-paid stack-mediated dispatch via ZoneExchangePlan.
- CR 702.71a (Transfigure): mana-paid sorcery-speed stack-mediated sacrifice,
  same-MV creature search, shuffle, fail-to-find, and non-card object exclusion.
"""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import test_created_entry_aura_attachment as aura_fixture
from common import ROOT, keep_all, load_assets, make_session
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.dependency_gate import keyword_dependency_gate
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import haunt
from quorune.rules.aura_swap import (
    AURA_SWAP_CAPABILITY,
    AURA_SWAP_HANDLER_ID,
    aura_swap_candidate_ids,
    build_aura_swap_activation_spec,
    can_pay_aura_swap_cost,
    dispatch_aura_swap,
    parse_aura_swap_line,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.epic import (
    EPIC_CAPABILITY,
    EPIC_DELAYED_TRIGGER_KIND,
    EPIC_HANDLER_ID,
    EPIC_UPKEEP_EVENT_KIND,
    EpicSpellSnapshot,
    active_epic_triggers,
    can_cast_spell_under_epic_state,
    create_epic_snapshot,
    dispatch_epic_upkeep_copies,
    schedule_epic_delayed_trigger,
)
from quorune.rules.haunt import (
    HAUNT_CAPABILITY,
    HAUNT_LINK_FIELD,
    can_exiled_card_haunt_trigger,
    current_haunt_link,
    dispatch_haunt_event,
    haunt_legal_target_ids,
    haunted_object,
    resolve_haunt_trigger,
)
from quorune.rules.transfigure import (
    TRANSFIGURE_CAPABILITY,
    build_transfigure_activation_spec,
    can_pay_transfigure_cost,
    dispatch_transfigure,
    parse_transfigure_line,
    transfigure_candidate_ids,
)
from quorune.util import normalize_mana_bundle
from native_database_fixture import finish_bound_native_database, native_database_teardown
from scenario_protocol_fixture import prepare_checkpoint
from scripts.build_test_database import build_fixture_database
from session_fixture_support import make_filler_deck, make_kept_session_engine


class B6w3DependencyGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def _gate(self, material_line: str, mechanics: tuple[str, ...]):
        return keyword_dependency_gate(
            material_line=material_line,
            mechanics=mechanics,
            trusted_mechanics=frozenset(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_fortify_gate_remains_fail_closed_without_registry_capability(self):
        # attachment.fortify.fixed_mana is now registered (P2_wire_sa_77_capabilities.json);
        # confirm the closure stays fail-closed when it is absent from a registry snapshot.
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from common import ROOT

        closure = self.registry.closure(("attachment.fortify.fixed_mana",), profile="commander_review")
        self.assertTrue(closure.trusted)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        stripped = deepcopy(raw)
        stripped["capabilities"] = [row for row in stripped["capabilities"] if row["id"] != "attachment.fortify.fixed_mana"]
        missing_closure = CapabilityRegistry(stripped).closure(("attachment.fortify.fixed_mana",), profile="commander_review")
        self.assertIn("missing:attachment.fortify.fixed_mana", missing_closure.blockers)
        gate = self._gate("Fortify {3}", ("fortify",))
        self.assertEqual(("mechanic:fortify-dedicated-lowering-required",), gate.blockers)

    def test_epic_haunt_aura_swap_transfigure_gates_validate_wording(self):
        cases = (
            ("Epic", ("epic",), ("mechanic:epic-dedicated-lowering-required",), (EPIC_CAPABILITY,)),
            ("Epic twice", ("epic",), ("mechanic:epic-unsupported-wording",), (EPIC_CAPABILITY,)),
            ("Haunt", ("haunt",), ("mechanic:haunt-dedicated-lowering-required",), (HAUNT_CAPABILITY,)),
            ("Haunt 2", ("haunt",), ("mechanic:haunt-unsupported-wording",), (HAUNT_CAPABILITY,)),
            ("Aura swap {2}{U}", ("aura swap",), ("mechanic:aura-swap-dedicated-lowering-required",), (AURA_SWAP_CAPABILITY,)),
            ("Aura swap {X}", ("aura swap",), ("mechanic:aura-swap-unsupported-wording",), (AURA_SWAP_CAPABILITY,)),
            ("Transfigure {1}{B}{B}", ("transfigure",), ("mechanic:transfigure-dedicated-lowering-required",), (TRANSFIGURE_CAPABILITY,)),
            ("Transfigure {X}", ("transfigure",), ("mechanic:transfigure-unsupported-wording",), (TRANSFIGURE_CAPABILITY,)),
        )
        for line, mechanics, blockers, caps in cases:
            with self.subTest(line=line):
                gate = self._gate(line, mechanics)
                self.assertEqual(blockers, gate.blockers)
                self.assertEqual(caps, gate.capabilities)


class B6w3EpicLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        return make_kept_session_engine(make_session, keep_all, self.db, self.mishra, self.zimone, seed=seed)

    def test_epic_delayed_trigger_restriction_upkeep_copies_and_rollback(self):
        engine = self._make_engine(7025011)
        snap = create_epic_snapshot(
            source_object_id="obj:epic1",
            source_logical_object_id="log:epic1",
            controller="A",
            name="Eternal Dominion",
            type_line="Sorcery",
            mana_cost="{7}{U}{U}{U}",
            keywords=("Epic",),
            oracle_text="Search target opponent's library for an artifact card.\nEpic",
            targets=("B",),
        )
        self.assertEqual(snap, EpicSpellSnapshot.from_dict(snap.to_dict()))

        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "A"))
        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "B"))

        # Transaction rollback restores delayed_triggers and cast permission cleanly.
        before = authoritative_state_hash(engine.state)
        try:
            with engine.transaction():
                schedule_epic_delayed_trigger(engine, snap)
                self.assertFalse(can_cast_spell_under_epic_state(engine.state, "A"))
                raise RuntimeError("rollback")
        except RuntimeError:
            pass
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "A"))

        trigger = schedule_epic_delayed_trigger(engine, snap)
        self.assertFalse(trigger.once)
        self.assertIsNone(trigger.expires_turn_sequence)
        self.assertEqual(EPIC_UPKEEP_EVENT_KIND, trigger.event_kind)
        self.assertEqual({"step": "upkeep", "active_player": "A"}, trigger.condition)
        self.assertEqual(EPIC_DELAYED_TRIGGER_KIND, trigger.stack_template["kind"])
        self.assertEqual((trigger,), active_epic_triggers(engine.state, "A"))
        self.assertFalse(can_cast_spell_under_epic_state(engine.state, "A"))
        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "B"))

        # Opponent upkeep produces no epic copy.
        self.assertEqual((), dispatch_epic_upkeep_copies(engine, active_seat="B"))
        self.assertEqual([], engine.state.stack)

        # Invalid retargeting rolls back with zero stack mutation.
        before_stack = authoritative_state_hash(engine.state)
        with self.assertRaises(ValueError):
            dispatch_epic_upkeep_copies(
                engine,
                active_seat="A",
                new_targets_by_trigger_id={trigger.trigger_id: ("A", "B")},
            )
        self.assertEqual(before_stack, authoritative_state_hash(engine.state))

        # Controller upkeep puts a non-cast copy without epic onto the stack.
        copies = dispatch_epic_upkeep_copies(
            engine,
            active_seat="A",
            new_targets_by_trigger_id={trigger.trigger_id: ("B",)},
        )
        self.assertEqual(1, len(copies))
        item = copies[0]
        self.assertEqual("spell_copy", item.kind)
        self.assertEqual(EPIC_HANDLER_ID, item.semantic_key)
        self.assertEqual(["B"], item.targets)
        self.assertFalse(item.context["is_cast"])
        self.assertFalse(item.context["has_epic"])
        self.assertIn(item, engine.state.stack)

        # Second epic spell stacks independently on controller's upkeep.
        snap2 = create_epic_snapshot(
            source_object_id="obj:epic2",
            source_logical_object_id="log:epic2",
            controller="A",
            name="Enduring Ideal",
            type_line="Sorcery",
            mana_cost="{5}{W}{W}",
            keywords=("Epic",),
            oracle_text="Search your library for an enchantment card.\nEpic",
        )
        schedule_epic_delayed_trigger(engine, snap2)
        engine.state.stack.clear()
        copies2 = dispatch_epic_upkeep_copies(engine, active_seat="A")
        self.assertEqual(2, len(copies2))
        self.assertEqual(["Eternal Dominion", "Enduring Ideal"], [c.label for c in copies2])


class B6w3HauntLiveTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        return make_kept_session_engine(make_session, keep_all, self.db, self.mishra, self.zimone, seed=seed)

    def test_haunt_dispatch_link_persistence_non_creature_retention_and_exile_trigger(self):
        engine = self._make_engine(7025511)
        creature_haunter = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        )
        spell_haunter = next(
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and any(t in (engine._effective_card_data(c).get("type_line") or "") for t in ("Instant", "Sorcery"))
        )
        target = next(
            c for c in engine.state.cards.values()
            if c.owner == "B" and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        )
        non_creature = next(
            c for c in engine.state.cards.values()
            if c.owner == "B" and "Creature" not in (engine._effective_card_data(c).get("type_line") or "")
        )
        engine.move_card(creature_haunter.object_id, "graveyard", log=False, semantic_events=False)
        engine.move_card(spell_haunter.object_id, "graveyard", log=False, semantic_events=False)
        engine.move_card(target.object_id, "battlefield", log=False, semantic_events=False)
        engine.move_card(non_creature.object_id, "battlefield", log=False, semantic_events=False)

        legal_targets = haunt_legal_target_ids(engine)
        self.assertIn(target.object_id, legal_targets)
        self.assertNotIn(non_creature.object_id, legal_targets)

        # Mismatched event kinds and non-creature targets fail closed with zero mutation.
        before = authoritative_state_hash(engine.state)
        self.assertIsNone(
            dispatch_haunt_event(
                engine,
                event_kind="spell_resolution_to_graveyard",
                source_object_id=creature_haunter.object_id,
                target_object_id=target.object_id,
            )
        )
        self.assertIsNone(
            dispatch_haunt_event(
                engine,
                event_kind="permanent_dies",
                source_object_id=creature_haunter.object_id,
                target_object_id=non_creature.object_id,
            )
        )
        self.assertIsNone(
            resolve_haunt_trigger(engine, creature_haunter.object_id, target.object_id, from_zone="hand")
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Permanent dies -> exiles haunting card and persists link annotation.
        link = dispatch_haunt_event(
            engine,
            event_kind="permanent_dies",
            source_object_id=creature_haunter.object_id,
            target_object_id=target.object_id,
        )
        self.assertIsNotNone(link)
        exiled = engine.state.cards[creature_haunter.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertIn(HAUNT_LINK_FIELD, exiled.annotations)
        self.assertEqual(link, current_haunt_link(engine.state, exiled))
        self.assertTrue(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, target.object_id))
        self.assertFalse(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, non_creature.object_id))

        # CR 702.55b: haunted link still refers to the targeted object after it ceases to be a creature.
        with patch.object(engine, "_effective_card_data", return_value={"type_line": "Artifact"}):
            self.assertIs(target, haunted_object(engine.state, link))
            self.assertTrue(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, target.object_id))
            self.assertIsNone(haunted_object(engine.state, link, host=engine, require_still_creature=True))

        # Spell resolution -> exiles spell haunting target creature.
        spell_link = dispatch_haunt_event(
            engine,
            event_kind="spell_resolution_to_graveyard",
            source_object_id=spell_haunter.object_id,
            target_object_id=target.object_id,
        )
        self.assertIsNotNone(spell_link)
        self.assertEqual("exile", engine.state.cards[spell_haunter.object_id].zone)

        # Leaving exile ends the haunt link (CR 702.55b/c).
        engine.move_card(exiled.object_id, "graveyard", log=False, semantic_events=False)
        self.assertIsNone(current_haunt_link(engine.state, engine.state.cards[exiled.object_id]))
        self.assertFalse(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, target.object_id))


class HauntTriggerTests(InheritedNativeFixture, unittest.TestCase):
    """CR 702.55 and the February 2006 ruling on independent mode choices."""

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH

        # Each lane supplies its own catalog through MTG_CARD_DB.
        cls.db = CardDatabase(DB_PATH)
        cls.registry = load_default_capability_registry()
        cls.deck = make_filler_deck("Linked Haunt", "Isamaru, Hound of Konda", "Plains", 30)

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _scene(self, seed, *, owner="A", zone="battlefield"):
        game = self.session(seed)
        source = self.add(game.engine, "Orzhov Pontiff", seat=owner, zone=zone)
        self.assert_closed(game, source)
        return game, source

    def _start(self, game, **mana):
        for seat, pool in mana.items():
            game.state.players[seat].mana_pool.update(pool)
        self.prepare(game)
        self.checkpoint(game)

    def _choice(self, game, seat):
        pending = self.resolve(game)
        self.assertIsNotNone(pending)
        self.assertEqual(("semantic.target", [seat]), (pending.kind, pending.actors))
        for other in "ABCD":
            if other != seat:
                self.assertIsNone(game.packet("pilot:" + other, full=True)["decision"])
        return game.packet("pilot:" + seat, full=True)["decision"]["ctx"]["target_schema"]

    def _reject(self, game, seat, **fields):
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:" + seat, {"action_id": "choose", **fields}).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def _mode(self, game, seat, mode):
        schema = self._choice(game, seat)
        self.assertEqual(["mode_1", "mode_2"], schema["legal_modes"])
        self.assertEqual((1, 1, []), (schema["min_modes"], schema["max_modes"], schema["legal_refs"]))
        result = game.act("pilot:" + seat, {"action_id": "choose", "modes": [mode], "targets": []})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([mode], game.state.stack[-1].modes)

    def _stats(self, game, card):
        return tuple(game.engine._numeric_stat(card.object_id, name) for name in ("power", "toughness"))

    def test_exact_haunt_programs_and_withdrawn_dependencies(self):
        record = self.db.lookup("Orzhov Pontiff", fuzzy=False)
        self.assertIn("The mode chosen when this creature enters may be different than the mode chosen "
                      "when the creature it haunts is put into a graveyard.",
                      [ruling.comment for ruling in self.db.rulings(record)])
        for profile in ("traditional", "commander_duel", "commander_review"):
            with self.subTest(profile=profile):
                options = {"capability_registry": self.registry, "capability_profile": profile}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                keyword, entry, departure = ir.faces[0].nodes
                self.assertEqual(("permanent.graveyard.self", "battlefield"), (keyword.event, keyword.active_zone))
                self.assertEqual(["creature"], keyword.target_schema["types_any"])
                self.assertEqual(1, keyword.target_schema["count"])
                self.assertEqual(("permanent.enter.self", "battlefield"), (entry.event, entry.active_zone))
                self.assertEqual(("permanent.graveyard", "exile"), (departure.event, departure.active_zone))
                self.assertEqual(entry.span, departure.span)
                self.assertEqual(record.oracle_text.split("\n", 1)[1], entry.text)
                self.assertEqual(record.oracle_text.split("\n", 1)[0], keyword.text)
                self.assertEqual(entry.target_schema, departure.target_schema)
                for before, after in (("Haunt ", "Haunt 2 "), ("it haunts", "you control"),
                                      ("+1/+1", "+2/+2"), ("don't control", "control")):
                    variant = replace(record, oracle_text=record.oracle_text.replace(before, after))
                    self.assertNotEqual("exact", compile_oracle_card(variant, **options).status)
        game, source = self._scene(70255401)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertEqual(3, len(programs))
        self.assertEqual(3, len({program.ability_id for program in programs}))
        for program in programs:
            self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
            binding = bind_semantic_program_runtime(program, capability_registry=self.registry, profile="commander_review")
            self.assertTrue(binding["strict"], binding)
        for capability in (HAUNT_CAPABILITY, haunt.HAUNT_MODES_CAPABILITY, "target.revalidate_resolution",
                           "choice.modal.fixed_nonrepeating", "continuous.resolution.fixed_characteristics_until_end_of_turn"):
            self.assert_shared_capability_required(record.oracle_id, capability)

    def test_entry_and_linked_death_choose_fresh_modes_and_replay(self):
        game, source = self._scene(70255402, zone="hand")
        own = self.add(game.engine, "Grizzly Bears", ref="own-bear")
        target = self.add(game.engine, "Grizzly Bears", seat="B", ref="haunted-bear")
        other = self.add(game.engine, "Grizzly Bears", seat="C", ref="other-bear")
        small = self.add(game.engine, "Gladecover Scout", seat="D")
        first = self.add(game.engine, "Murder", seat="B", zone="hand", ref="first-murder")
        second = self.add(game.engine, "Murder", seat="C", zone="hand", ref="second-murder")
        pull = self.add(game.engine, "Pull from Eternity", seat="D", zone="hand")
        self._start(game, A={"C": 1, "W": 1, "B": 1}, B={"C": 1, "B": 2},
                    C={"C": 1, "B": 2}, D={"W": 1})
        self.cast_for(game, "A", source)
        self._choice(game, "A")
        for seat, modes in (("C", ["mode_1"]), ("A", []), ("A", ["mode_1", "mode_1"]),
                            ("A", ["mode_1", "mode_2"]), ("A", ["mode_3"])):
            self._reject(game, seat, modes=modes, targets=[])
        self._reject(game, "A", modes=["mode_1"], targets=[own.ref])
        game = self.replay(game, load=True)
        self._mode(game, "A", "mode_1")
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self._stats(game, source))
        self.assertEqual((3, 3), self._stats(game, own))
        self.assertEqual((2, 2), self._stats(game, target))
        self.cast_for(game, "B", first, [source.ref])
        self._choice(game, "A")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        game = self.replay(game, load=True)
        self.target(game, "A", [target.ref])
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        exiled = game.state.cards[source.object_id]
        self.assertEqual("exile", exiled.zone)
        link = current_haunt_link(game.state, exiled)
        self.assertIsNotNone(link)
        self.assertEqual(game.state.cards[target.object_id].logical_object_id, link.haunted_target.logical_object_id)
        game = self.replay(game, load=True)
        self.cast_for(game, "C", second, [target.ref])
        self._mode(game, "A", "mode_2")
        self.cast_for(game, "D", pull, [source.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual((3, 3), self._stats(game, own))
        self.assertEqual((1, 1), self._stats(game, other))
        self.assertEqual("graveyard", game.state.cards[small.object_id].zone)
        self.replay(game, load=True)

    def test_trigger_targets_previous_controller_and_illegal_responses(self):
        game, source = self._scene(70255403, owner="B")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        target = self.add(game.engine, "Grizzly Bears", ref="legal-bear")
        enemy = self.add(game.engine, "Grizzly Bears", seat="D", ref="enemy-bear")
        guard = self.add(game.engine, "Knight of Glory", seat="C")
        scout = self.add(game.engine, "Gladecover Scout", seat="B")
        first = self.add(game.engine, "Murder", seat="C", zone="hand", ref="kill-stolen")
        second = self.add(game.engine, "Murder", seat="D", zone="hand", ref="kill-haunted")
        self._start(game, A={"C": 2, "R": 1}, C={"C": 1, "B": 2}, D={"C": 1, "B": 2})
        self.cast_for(game, "A", theft, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[source.object_id].controller)
        self.cast_for(game, "C", first, [source.ref])
        legal = self._choice(game, "A")["legal_refs"]
        self.assertEqual({target.ref, enemy.ref}, set(legal))
        for refs in ([], [source.ref], [target.ref, enemy.ref], [guard.ref], [scout.ref], ["B"]):
            self._reject(game, "A", targets=refs)
        self._reject(game, "B", targets=[target.ref])
        self.target(game, "A", [target.ref])
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "D", second, [target.ref])
        self._choice(game, "B")
        self._reject(game, "A", modes=["mode_1"], targets=[])
        self._mode(game, "B", "mode_1")
        self.assertIsNone(self.resolve(game))
        self.assertEqual((2, 2), self._stats(game, scout))
        self.assertEqual((2, 2), self._stats(game, enemy))
        self.replay(game, load=True)

    def test_departure_reentry_and_no_legal_haunt_target(self):
        for index, case in enumerate(("none", "replaced", "cremate", "blink_before", "blink_after", "pull", "other")):
            with self.subTest(case=case):
                game, source = self._scene(70255410 + index)
                kill = self.add(game.engine, "Murder", zone="hand", ref="kill-source")
                if case == "replaced":
                    self.add(game.engine, "Rest in Peace", seat="C")
                if case != "none":
                    target = self.add(game.engine, "Grizzly Bears", seat="B", ref="target-bear")
                if case in {"blink_before", "blink_after"}:
                    blink = self.add(game.engine, "Cloudshift", zone="hand", seat="B")
                if case == "cremate":
                    remove = self.add(game.engine, "Cremate", zone="hand", seat="C")
                if case == "pull":
                    remove = self.add(game.engine, "Pull from Eternity", zone="hand", seat="C")
                if case in {"blink_after", "pull", "other"}:
                    second = self.add(game.engine, "Murder", zone="hand", seat="D", ref="kill-again")
                if case == "other":
                    other = self.add(game.engine, "Grizzly Bears", seat="D", ref="unrelated-bear")
                self._start(game, A={"C": 1, "B": 2}, B={"W": 1}, C={"W": 1, "B": 1}, D={"C": 1, "B": 2})
                self.cast_for(game, "A", kill, [source.ref])
                if case not in {"none", "replaced"}:
                    self._choice(game, "A")
                    self.target(game, "A", [target.ref])
                if case == "cremate":
                    self.cast_for(game, "C", remove, [source.ref])
                elif case == "blink_before":
                    self.cast_for(game, "B", blink, [target.ref])
                self.assertIsNone(self.resolve(game))
                exiled = game.state.cards[source.object_id]
                if case in {"blink_after", "pull", "other"}:
                    link = current_haunt_link(game.state, exiled)
                    self.assertIsNotNone(link)
                    if case == "blink_after":
                        self.cast_for(game, "B", blink, [target.ref])
                        self.assertIsNone(self.resolve(game))
                        self.assertNotEqual(link.haunted_target.logical_object_id,
                                            game.state.cards[target.object_id].logical_object_id)
                    elif case == "pull":
                        self.cast_for(game, "C", remove, [source.ref])
                        self.assertIsNone(self.resolve(game))
                        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    self.cast_for(game, "D", second, [(other if case == "other" else target).ref])
                    self.assertIsNone(self.resolve(game))
                else:
                    self.assertEqual("exile" if case in {"replaced", "cremate"} else "graveyard", exiled.zone)
                    self.assertIsNone(current_haunt_link(game.state, exiled))
                self.assertFalse(game.state.stack)
                self.replay(game, load=True)

        # CR 702.55b keeps the link to the object after it ceases to be a creature.
        game, source = self._scene(70255417)
        bomb = self.add(game.engine, "Lifespark Spellbomb")
        land = self.add(game.engine, "Forest", seat="C", ref="temporary-creature")
        kill = self.add(game.engine, "Murder", zone="hand")
        rain = self.add(game.engine, "Stone Rain", seat="B", zone="hand")
        for index in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"rain-mana-{index}")
        self._start(game, A={"G": 1, "B": 2, "C": 1})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        animate = next(row for row in actions if row["id"].startswith(f"activate:{bomb.ref}:")
                       and "land" in str(row).casefold())
        result = game.act("pilot:A", {"action_id": animate["id"], "targets": [land.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", kill, [source.ref])
        self._choice(game, "A")
        self.target(game, "A", [land.ref])
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.phase == "precombat_main")
        types = game.engine._type_parts(game.engine._effective_card_data(game.state.cards[land.object_id])["type_line"])[0]
        self.assertNotIn("creature", types)
        self.cast_for(game, "B", rain, [land.ref])
        self._mode(game, "A", "mode_1")
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_fixed_creature_sets_expire_and_survive_source_departure(self):
        for mode in ("mode_1", "mode_2"):
            with self.subTest(mode=mode):
                game, source = self._scene(70255420 + int(mode[-1]), zone="hand")
                own = self.add(game.engine, "Grizzly Bears", ref="already-controlled")
                foreign = self.add(game.engine, "Grizzly Bears", seat="B", ref="originally-foreign")
                returning = self.add(game.engine, "Grizzly Bears", seat="C", ref="will-return")
                late = self.add(game.engine, "Grizzly Bears", zone="hand", ref="late-entrant")
                theft = self.add(game.engine, "Act of Treason", zone="hand")
                blink = self.add(game.engine, "Cloudshift", seat="C", zone="hand")
                bounce = self.add(game.engine, "Unsummon", seat="D", zone="hand")
                self._start(game, A={"C": 4, "W": 1, "B": 1, "G": 1, "R": 1}, C={"W": 1}, D={"U": 1})
                self.cast_for(game, "A", source)
                self._mode(game, "A", mode)
                self.cast_for(game, "D", bounce, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertIsNone(self.resolve(game))
                positive = mode == "mode_1"
                self.assertEqual((3, 3) if positive else (2, 2), self._stats(game, own))
                for body in (foreign, returning):
                    self.assertEqual((2, 2) if positive else (1, 1), self._stats(game, body))
                self.cast_for(game, "A", theft, [foreign.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual("A", game.state.cards[foreign.object_id].controller)
                self.assertEqual((2, 2) if positive else (1, 1), self._stats(game, foreign))
                self.cast_for(game, "C", blink, [returning.ref])
                self.assertIsNone(self.resolve(game))
                self.assertEqual((2, 2), self._stats(game, returning))
                self.cast_for(game, "A", late)
                self.assertIsNone(self.resolve(game))
                self.assertEqual((2, 2), self._stats(game, late))
                turn = game.state.turn_sequence
                # The bounced source is back in hand. Discard before the
                # control and stat effects expire during the cleanup step.
                self.until(game, lambda current: current.state.pending_decision.kind == "cleanup.discard")
                principal, = game.pending_principals()
                self.assertEqual("pilot:A", principal)
                cleanup = game.packet(principal, full=True)["decision"]["ctx"]
                selected = [row["id"] for row in cleanup["hand"][:cleanup["count"]]]
                result = game.act(principal, {"action_id": "discard", "cards": selected})
                self.assertTrue(result.ok, result.summary)
                self.until(game, lambda current: current.state.turn_sequence > turn)
                self.assertEqual("B", game.state.cards[foreign.object_id].controller)
                for body in (own, foreign, returning, late):
                    self.assertEqual((2, 2), self._stats(game, body))
                self.replay(game, load=True)

    def test_haunt_identity_and_mode_mutants_fail_closed(self):
        game, source = self._scene(70255430)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        death = next(p for p in programs if p.event == "permanent.graveyard.self")
        linked = next(p for p in programs if p.active_zone == "exile")
        changed = deepcopy(linked.target_schema)
        changed["modes"]["mode_2"]["effects"][0]["power"] = 1
        for variant in (
            replace(death, target_schema={**death.target_schema, "count": 2}),
            replace(death, effects=[{**death.effects[0], haunt.HAUNT_MOVE: True}]),
            replace(linked, event_condition=None), replace(linked, active_zone="battlefield"),
            replace(linked, target_schema=changed),
            replace(linked, capability_dependencies=[], capability_closure=None),
        ):
            binding = bind_semantic_program_runtime(variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(binding["strict"], binding)
        # Mutate the actual producer and link owner independently. Each must
        # change a legal play's expected outcome, without a harness exception.
        witness = "test_entry_and_linked_death_choose_fresh_modes_and_replay"
        for method in ("_persist_link", "haunted_departure_holds"):
            with patch.object(haunt, method, return_value=None):
                self.assert_mutation_detected(type(self)(witness))
        for mode in ("mode_1", "mode_2"):
            schema = haunt.haunt_modes()
            schema["modes"][mode]["effects"][0]["power"] = 0
            with patch.object(haunt, "haunt_modes", return_value=schema):
                self.assert_mutation_detected(type(self)(witness))


class HauntLinkedEffectTests(InheritedNativeFixture, unittest.TestCase):
    """CR 702.55a–c and 400.7. Only the linked incarnation can repeat the entry effect."""

    _choice = HauntTriggerTests._choice
    _reject = HauntTriggerTests._reject
    _stats = HauntTriggerTests._stats

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        support = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        legalities = {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal",
            "competitivebrawl": "not_legal", "duel": "legal", "future": "not_legal",
            "gladiator": "not_legal", "historic": "not_legal", "legacy": "legal",
            "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal",
            "pioneer": "not_legal", "predh": "legal", "premodern": "not_legal",
            "standard": "not_legal", "standardbrawl": "not_legal", "timeless": "not_legal",
            "tlr": "not_legal", "vintage": "legal",
        }
        common = {
            "layout": "normal", "keywords": ["Flying", "Haunt"], "produced_mana": [],
            "loyalty": None, "defense": None, "faces": [],
        }
        prefix = ("Flying\nHaunt (When this creature dies, exile it haunting target creature.)\n"
                  "When this creature enters or the creature it haunts dies, ")
        document = {
            "schema_version": 1,
            "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [
                {
                    **common, "name": "Blind Hunter", "oracle_id": "a731f5bc-892c-4857-9590-4fa31c1caf00",
                    "oracle_text": prefix + "target player loses 2 life and you gain 2 life.",
                    "type_line": "Creature \u2014 Bat", "mana_cost": "{2}{W}{B}", "cmc": 4.0,
                    "power": "2", "toughness": "2", "colors": ["B", "W"], "color_identity": ["B", "W"],
                    "released_at": "2024-01-12",
                    "legalities": {**legalities, "pauper": "legal", "paupercommander": "legal"},
                },
                {
                    **common, "name": "Belfry Spirit", "oracle_id": "c171065f-7947-4161-a481-1ea2d3ce8422",
                    "oracle_text": prefix + "create two 1/1 black Bat creature tokens with flying.",
                    "type_line": "Creature \u2014 Spirit", "mana_cost": "{3}{W}{W}", "cmc": 5.0,
                    "power": "1", "toughness": "1", "colors": ["W"], "color_identity": ["W"],
                    "released_at": "2006-02-03", "legalities": legalities,
                },
                *(support[name] for name in ("Mountain", "Plains", "Swamp", "Lightning Bolt", "Cloudshift", "Counterspell")),
            ],
            "rulings": [],
        }
        cards = folder / "linked-haunt.json"
        cards.write_text(json.dumps(document), encoding="utf-8")
        path = folder / "linked-haunt.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", cards], path)
        finish_bound_native_database(cls, path, deck_name="Haunt linked effects")

    def test_flying_haunt_and_both_trigger_zones_have_distinct_trusted_nodes(self):
        game = self.session(70255500)
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        for name in ("Blind Hunter", "Belfry Spirit"):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                face, = ir.faces
                flying, keyword, entry, linked = face.nodes
                self.assertEqual(4, len({node.node_id for node in face.nodes}))
                self.assertEqual("Flying", flying.text)
                self.assertEqual("front:n2", keyword.node_id)
                self.assertEqual(haunt.HAUNT_EVENT, keyword.event)
                self.assertEqual(haunt.haunt_target_schema(), keyword.target_schema)
                self.assertEqual(entry.span, linked.span)
                self.assertEqual(record.oracle_text.splitlines()[2], entry.text)
                self.assertEqual(entry.effects, linked.effects)
                self.assertEqual(entry.target_schema, linked.target_schema)
                for node, zone, event in ((entry, "battlefield", "permanent.enter.self"),
                                          (linked, "exile", "permanent.graveyard")):
                    self.assertEqual(f"front:n3:active-zone:{zone}", node.node_id)
                    self.assertEqual((zone, event), (node.active_zone, node.event))
                    self.assertEqual(haunt.HAUNT_EFFECT_TEMPLATE, node.template_id)
                self.assertIsNone(entry.event_condition)
                self.assertEqual(haunt.haunted_departure_condition(), linked.event_condition)
                for before, after in (("Haunt ", "Haunt 2 "), ("it haunts", "it enchants")):
                    variant = replace(record, oracle_text=record.oracle_text.replace(before, after))
                    self.assertNotEqual("exact", compile_oracle_card(variant, **options).status)

                source = self.add(game.engine, name, zone="hand")
                self.assert_closed(game, source)
                programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertEqual(4, len({program.ability_id for program in programs}))
                for program in programs:
                    self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
                    binding = bind_semantic_program_runtime(program, capability_registry=self.registry,
                                                            profile="commander_review")
                    self.assertTrue(binding["strict"], binding)
                exiled, = (program for program in programs if program.active_zone == "exile")
                denied = bind_semantic_program_runtime(replace(exiled, event_condition=None),
                                                       capability_registry=self.registry, profile="commander_review")
                self.assertFalse(denied["strict"], denied)

    def _player_choice(self, game, player, creature):
        self.assertEqual(set("ABCD"), set(self._choice(game, "A")["legal_refs"]))
        self._reject(game, "A", targets=[creature.ref])
        self._reject(game, "A", targets=["C", "D"])
        self.target(game, "A", [player])

    def _assert_results(self, game, *, life, bats):
        self.assertEqual(life, tuple(game.state.players[seat].life for seat in "ABCD"))
        tokens = [card for card in game.state.cards.values() if card.zone == "battlefield" and card.is_token]
        self.assertEqual(bats, len(tokens))
        for token in tokens:
            self.assertEqual(("A", "A"), (token.owner, token.controller))
            self.assertIn("creature", game.engine._effective_type_parts(token)[0])
            self.assertIn("bat", game.engine._effective_type_parts(token)[1])
            self.assertEqual({"B"}, set(game.engine._effective_card_data(token)["colors"]))
            self.assertEqual((1, 1), self._stats(game, token))
            self.assertIn("flying", game.engine._combat_keywords(token))
        return {card.ref for card in tokens}

    def _play(self, seed, name, *, lands, targeted, blink=None):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, name, zone="hand")
        victim = self.add(game.engine, "Grizzly Bears", seat="B", ref="haunt-target")
        other = self.add(game.engine, "Grizzly Bears", seat="D", ref="unlinked-bear")
        private = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="hidden-response")
        mana = [self.add(game.engine, land, ref=f"source-land-{i}") for i, land in enumerate(lands)]
        bolts = []
        for i in range(3):
            self.add(game.engine, "Mountain", seat="C", ref=f"bolt-land-{i}")
            bolts.append(self.add(game.engine, "Lightning Bolt", seat="C", zone="hand", ref=f"bolt-{i}"))
        if blink:
            self.add(game.engine, "Plains", seat="B", ref="blink-land")
            shift = self.add(game.engine, "Cloudshift", seat="B", zone="hand")
        prepare_checkpoint(self, game, source)
        self.cast_for(game, "A", source)
        self.assertTrue(all(game.state.cards[land.object_id].tapped for land in mana))
        if targeted:
            self._player_choice(game, "D", victim)
        self.assertIsNone(self.resolve(game))
        entered = game.state.cards[source.object_id]
        self.assertEqual("battlefield", entered.zone)
        self.assertIn("flying", game.engine._combat_keywords(entered))
        self.assertEqual((2, 2) if targeted else (1, 1), self._stats(game, entered))
        initial = {"life": (42, 40, 40, 38), "bats": 0} if targeted else {"life": (40,) * 4, "bats": 2}
        tokens = self._assert_results(game, **initial)

        self.cast_for(game, "C", bolts[0], [entered.ref])
        choices = self._choice(game, "A")
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual({victim.ref, other.ref, *tokens}, set(choices["legal_refs"]))
        self._reject(game, "A", targets=["B"])
        self._reject(game, "A", targets=[victim.ref, other.ref])
        self.target(game, "A", [victim.ref])
        original = game.state.cards[victim.object_id].logical_object_id
        if blink == "before":
            self.cast_for(game, "B", shift, [victim.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        haunting = game.state.cards[source.object_id]
        link = current_haunt_link(game.state, haunting)
        if blink == "before":
            self.assertEqual("graveyard", haunting.zone)
            self.assertIsNone(link)
        else:
            self.assertEqual("exile", haunting.zone)
            self.assertIsNotNone(link)
            self.assertEqual(haunting.logical_object_id, link.haunting_card.logical_object_id)
            self.assertEqual((victim.object_id, original),
                             (link.haunted_target.object_id, link.haunted_target.logical_object_id))
        if blink == "after":
            self.cast_for(game, "B", shift, [victim.ref])
            self.assertIsNone(self.resolve(game))
            self.assertIsNone(haunted_object(game.state, link))
        if blink:
            self.assertNotEqual(original, game.state.cards[victim.object_id].logical_object_id)

        self.cast_for(game, "C", bolts[1], [other.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual(tokens, self._assert_results(game, **initial))
        self.cast_for(game, "C", bolts[2], [game.state.cards[victim.object_id].ref])
        if targeted and not blink:
            self._player_choice(game, "C", victim)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        if blink:
            self.assertEqual(tokens, self._assert_results(game, **initial))
        elif targeted:
            self._assert_results(game, life=(44, 40, 38, 38), bats=0)
        else:
            self.assertLess(tokens, self._assert_results(game, life=(40,) * 4, bats=4))
        for seat in "ABC":
            self.assertNotIn(private.ref, json.dumps(game.packet("pilot:" + seat, full=True)))
        self.replay(game, load=True)

    def test_entry_and_linked_death_drain_different_players_or_create_two_more_flying_bats(self):
        with self.subTest(card="Blind Hunter"):
            self._play(70255501, "Blind Hunter", lands=["Plains"] * 3 + ["Swamp"], targeted=True)
        with self.subTest(card="Belfry Spirit"):
            self._play(70255502, "Belfry Spirit", lands=["Plains"] * 5, targeted=False)

    def test_blink_before_haunt_resolution_or_after_exile_prevents_the_second_effect(self):
        with self.subTest(card="Blind Hunter", blink="before"):
            self._play(70255503, "Blind Hunter", lands=["Plains"] * 3 + ["Swamp"], targeted=True, blink="before")
        with self.subTest(card="Belfry Spirit", blink="after"):
            self._play(70255504, "Belfry Spirit", lands=["Plains"] * 5, targeted=False, blink="after")


class B6w3AuraSwapDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = aura_fixture.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_aura_swap_dispatch_mana_payment_exchange_decline_and_foreign_owner(self):
        desc = build_aura_swap_activation_spec("Aura swap {2}{U}")
        self.assertIsNotNone(desc)
        self.assertEqual(AURA_SWAP_CAPABILITY, desc["capability_id"])
        self.assertEqual(AURA_SWAP_HANDLER_ID, desc["handler_id"])
        spec = parse_aura_swap_line("Aura swap {2}{U}")

        game, old, target = self.runtime.begin(7026511)
        old = game.state.cards[old.object_id]
        target = game.state.cards[target.object_id]
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="b6w3-swap-in")
        old_logical = old.logical_object_id
        new_logical = new.logical_object_id

        # Insufficient mana fails closed without touching mana or zones.
        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 1, "C": 1})
        self.assertFalse(can_pay_aura_swap_cost(game.engine, "A", spec))
        before = authoritative_state_hash(game.state)
        self.assertFalse(dispatch_aura_swap(game.engine, "A", old.object_id, new.object_id, spec=spec))
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Sufficient mana pays cost, resolves via stack, and commits simultaneous exchange.
        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 1, "C": 2})
        self.assertTrue(can_pay_aura_swap_cost(game.engine, "A", spec))
        self.assertEqual((new.object_id,), aura_swap_candidate_ids(game.engine, "A", old.object_id))
        self.assertTrue(dispatch_aura_swap(game.engine, "A", old.object_id, new.object_id, spec=spec))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(i.semantic_key == AURA_SWAP_HANDLER_ID for i in game.state.stack))
        self.assertEqual("hand", game.state.cards[old.object_id].zone)
        self.assertIsNone(game.state.cards[old.object_id].attached_to)
        self.assertNotEqual(old_logical, game.state.cards[old.object_id].logical_object_id)
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual(target.object_id, game.state.cards[new.object_id].attached_to)
        self.assertNotEqual(new_logical, game.state.cards[new.object_id].logical_object_id)
        self.assertEqual([new.object_id], game.state.cards[target.object_id].attachments)

        # Optional decline pays activation cost, resolves via stack, leaves zones intact.
        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 2, "C": 1})
        self.assertFalse(
            dispatch_aura_swap(game.engine, "A", new.object_id, old.object_id, spec=spec, accept=False)
        )
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(i.semantic_key == AURA_SWAP_HANDLER_ID for i in game.state.stack))
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual("hand", game.state.cards[old.object_id].zone)

        # CR 702.65b: controller who does not own the Aura activates & pays cost, but exchange has no effect.
        swapped = game.state.cards[new.object_id]
        game.state.players["A"].zones["battlefield"].remove(swapped.object_id)
        game.state.players["B"].zones["battlefield"].append(swapped.object_id)
        swapped.controller = "B"
        game.state.players["B"].mana_pool = normalize_mana_bundle({"U": 1, "C": 2})
        self.assertFalse(dispatch_aura_swap(game.engine, "B", new.object_id, old.object_id, spec=spec))
        self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
        self.assertFalse(any(i.semantic_key == AURA_SWAP_HANDLER_ID for i in game.state.stack))
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual("hand", game.state.cards[old.object_id].zone)


class B6w3TransfigureDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.priority_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        return engine

    def test_transfigure_dispatch_cost_sorcery_speed_search_shuffle_and_fail_to_find(self):
        desc = build_transfigure_activation_spec("Transfigure {1}{B}{B}")
        self.assertIsNotNone(desc)
        self.assertEqual(TRANSFIGURE_CAPABILITY, desc["capability_id"])
        self.assertTrue(desc["sorcery_speed_only"])
        spec = parse_transfigure_line("Transfigure {1}{B}{B}")

        engine = self._make_engine(7027111)
        creatures = [
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        ]
        by_mv: dict[int, list] = {}
        for c in creatures:
            mv = engine._effective_card_data(c).get("mana_value")
            if isinstance(mv, (int, float)) and float(mv).is_integer():
                by_mv.setdefault(int(mv), []).append(c)
        mv, pair = next((k, v) for k, v in by_mv.items() if len(v) >= 2)
        source, match_card = pair[0], pair[1]
        wrong_mv_card = next(
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and engine._effective_card_data(c).get("mana_value") != mv
        )
        engine.move_card(source.object_id, "battlefield", log=False, semantic_events=False)

        # Insufficient mana fails closed with unchanged state.
        engine.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2})
        self.assertFalse(can_pay_transfigure_cost(engine, "A", spec))
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            (False, None),
            dispatch_transfigure(engine, "A", source.object_id, match_card.object_id, spec=spec),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Wrong MV fails closed with unchanged state.
        engine.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2, "C": 1})
        self.assertTrue(can_pay_transfigure_cost(engine, "A", spec))
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            (False, None),
            dispatch_transfigure(engine, "A", source.object_id, wrong_mv_card.object_id, spec=spec),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Non-card object (token) cannot be returned as a transfigure candidate.
        token_match = engine.state.cards[match_card.object_id]
        with patch.object(type(token_match), "is_card_object", new=False):
            self.assertNotIn(match_card.object_id, transfigure_candidate_ids(engine, "A", mv))

        # Combat phase blocks activation with unchanged state.
        engine.state.phase = "combat"
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            (False, None),
            dispatch_transfigure(engine, "A", source.object_id, match_card.object_id, spec=spec),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.phase = "precombat_main"

        # Valid activation pays mana, sacrifices source, enters same-MV creature, pops stack, shuffles.
        with patch.object(engine, "shuffle_library", wraps=engine.shuffle_library) as shuffle_spy:
            committed, entered = dispatch_transfigure(
                engine,
                "A",
                source.object_id,
                match_card.object_id,
                spec=spec,
            )
        self.assertTrue(committed)
        self.assertEqual(match_card.object_id, entered)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))
        self.assertEqual([], engine.state.stack)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual("battlefield", match_card.zone)
        shuffle_spy.assert_called_once_with("A", reason="transfigure")

        # Fail-to-find still pays mana, sacrifices source, and shuffles library.
        engine2 = self._make_engine(7027112)
        src2 = next(
            c for c in engine2.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and "Creature" in (engine2._effective_card_data(c).get("type_line") or "")
        )
        engine2.move_card(src2.object_id, "battlefield", log=False, semantic_events=False)
        engine2.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2, "C": 1})
        lib_len = len(engine2.state.players["A"].zones["library"])
        with patch.object(engine2, "shuffle_library", wraps=engine2.shuffle_library) as shuffle_spy2:
            committed2, entered2 = dispatch_transfigure(engine2, "A", src2.object_id, None, spec=spec)
        self.assertTrue(committed2)
        self.assertIsNone(entered2)
        self.assertEqual(0, sum(engine2.state.players["A"].mana_pool.values()))
        self.assertEqual("graveyard", src2.zone)
        self.assertEqual(lib_len, len(engine2.state.players["A"].zones["library"]))
        shuffle_spy2.assert_called_once_with("A", reason="transfigure")


if __name__ == "__main__":
    unittest.main()
