from __future__ import annotations
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document
from tests.engine_card_fixture_support import bind_witness_methods

"""Pinned CR 400.7/603.6a/608.2c-d: one private choice, one entry batch."""

from dataclasses import replace
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from common import ROOT
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import _card_payload, build_fixture_database
import test_bound_effect_programs as witnesses
from native_database_fixture import native_database_teardown, finish_bound_native_database


COMMITTED_ENTRY_NAME = "Prepare the Orchard"
COMMITTED_ENTRY_BODY = (
    "You sacrifice a creature. If you do, draw a card, then you may put a "
    "land card and/or a creature card from your hand onto the battlefield."
)
COMMITTED_ENTRY_MODAL = (
    "Choose one —\n"
    "• Tend the Beds — " + COMMITTED_ENTRY_BODY + "\n"
    "• Retrieve the Tools — Return one or two target permanent cards from your graveyard to your hand."
)
DUAL_ENTRY_NAME = "Orchard Rootling"
GRAVEYARD_RESPONSE_NAME = "Clear the Ledger"
AREX = "Lt. Arex, Ever-Adapting"
AREX_ID = "51a2671b-677e-434c-9f1a-d768fe1190c9"
AREX_COST = {"C": 5, "G": 1, "U": 1}


class PrivateHandCollectionCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def compile(self, text, type_line="Sorcery"):
        card = replace(witnesses.record(text, type_line), name="Private Collection Witness")
        return compile_oracle_card(card, capability_registry=self.registry,
                                   capability_profile="commander_review")

    def test_private_collection_grammar_preserves_bounds_and_entry_policy(self):
        for text, maximum, tapped in (
            ("Put up to two creature cards from your hand onto the battlefield.", 2, False),
            ("You may put any number of land cards from your hand onto the battlefield tapped.", None, True),
            ("Put any number of permanent cards from your hand onto the battlefield.", None, False),
            ("Put up to two non-Saga permanent cards from your hand onto the battlefield.", 2, False),
        ):
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                node, = ir.faces[0].nodes
                effect, = node.effects
                self.assertEqual("put_cards_from_hand", effect["op"])
                self.assertEqual(maximum, effect["selection"]["maximum"])
                self.assertEqual(tapped, effect["selection"]["tapped"])
                self.assertEqual(text[node.span.start:node.span.end], node.text)

    def test_private_collection_unsupported_neighbors_remain_material(self):
        for text in (
            "Put two creature cards from your hand onto the battlefield.",
            "Put up to X creature cards from your hand onto the battlefield.",
            "Each player puts any number of creature cards from their hand onto the battlefield.",
            "Put any number of creature cards from your graveyard onto the battlefield.",
            "Put any number of creature cards from your hand onto the battlefield face down.",
            "Put up to two creature cards from your hand onto the battlefield attacking.",
            "Put any number of creature cards with total mana value 6 or less from your hand onto the battlefield.",
        ):
            with self.subTest(text=text):
                self.assertNotEqual("exact", self.compile(text).status)

    def test_draw_then_three_tapped_lands_is_a_closed_self_entry_sequence(self):
        from quorune.private_hand_entry_model import PrivateHandCollectionSpec
        from quorune.rules.private_hand_entry_shapes import (
            DRAW_THEN_LAND_ENTRY_CAPABILITY, private_hand_collection_node_capabilities,
        )

        text = ("When this creature enters, draw three cards. You may put up to three land cards "
                "from your hand onto the battlefield tapped.")
        ir = self.compile(text, "Creature")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertNotIn("closed-effect-program", node.mechanics)
        self.assertIn(DRAW_THEN_LAND_ENTRY_CAPABILITY, private_hand_collection_node_capabilities(
            effects=node.effects, target_schema=None, mechanic_ids=node.mechanics,
        ))
        for marker in ("cr-121-drawing-a-card", "fixed-private-hand-entry", "fixed-public-zone-move"):
            with self.subTest(missing=marker):
                self.assertIn(marker, node.mechanics)
                self.assertFalse(private_hand_collection_node_capabilities(
                    effects=node.effects, target_schema=None,
                    mechanic_ids=tuple(m for m in node.mechanics if m != marker),
                ))
        draw, entry = node.effects
        selection = entry["selection"]
        self.assertEqual(3, PrivateHandCollectionSpec.from_dict(selection).maximum)
        for change in ({"schema_version": 1}, {"maximum": 2}, {"maximum": 3.0}, {"tapped": False}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                PrivateHandCollectionSpec.from_dict({**selection, **change})
        for effects in ((entry,), (entry, draw), ({**draw, "count": 2}, entry),
                        ({**draw, "private": 1}, entry), (draw, {**entry, "player": "$opponent"})):
            self.assertFalse(private_hand_collection_node_capabilities(
                effects=effects, target_schema=None, mechanic_ids=node.mechanics,
            ))
        self.assertIn(DRAW_THEN_LAND_ENTRY_CAPABILITY, node.capability_dependencies)
        for wrong in (text.replace("draw three", "draw two"), text.replace("three land", "three creature"),
                      text.replace("enters", "dies"), text.replace(" tapped", ""), text + " Draw a card."):
            with self.subTest(text=wrong):
                self.assertNotEqual("exact", self.compile(wrong, "Creature").status)

    def test_collection_codec_and_compiler_omission_fail_closed(self):
        from quorune.private_hand_entry_model import PrivateHandCollectionSpec, private_hand_collection_query
        source = PrivateHandCollectionSpec(private_hand_collection_query("creature"), maximum=2).to_dict()
        for change in ({"schema_version": True}, {"maximum": True}, {"maximum": 3},
                       {"tapped": 1}, {"extra": 0}, {"query": {}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                PrivateHandCollectionSpec.from_dict({**source, **change})
        text = "Put up to two creature cards from your hand onto the battlefield."
        self.assertEqual("exact", self.compile(text).status)
        with (
            patch("quorune.compiler.resolution_effect_templates._LAZY_IMPORTS__SOURCE_CONTEXT_RESOLUTION_TEMPLATE", None),
            patch("quorune.compiler.hand_entry_collection_templates.private_hand_collection_template", return_value=None),
        ):
            self.assertNotEqual("exact", self.compile(text).status)

    def test_collection_dependencies_are_required(self):
        from quorune.rules.capabilities import CapabilityRegistry
        from quorune.private_hand_entry_model import PRIVATE_HAND_COLLECTION_CAPABILITY
        text = "Put up to two creature cards from your hand onto the battlefield."
        self.assertEqual("exact", self.compile(text).status)
        for dependency in (PRIVATE_HAND_COLLECTION_CAPABILITY, "zone.change.destination_replacement",
                           "attachment.aura.typed_restriction"):
            raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(row for row in raw["capabilities"] if row["id"] == dependency)
            row.update(status="blocked", blockers=["private collection dependency withdrawn"])
            registry = CapabilityRegistry(raw)
            # This negative fixture isolates dependency withdrawal from an unrelated unverified-index blocker.
            registry.mark_evidence_verified(self.registry.evidence_fingerprint)
            ir = compile_oracle_card(witnesses.record(text, "Sorcery"), capability_registry=registry,
                                     capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def test_private_collection_contexts_keep_complete_bodies_and_nonmana_activation(self):
        body = "Put any number of creature cards from your hand onto the battlefield."
        for text, kind in (
            ("{3}, {T}: " + body, "Artifact"),
            ("Remove a divinity counter from this creature: " + body, "Creature — Spirit"),
            ("Exhaust — {10}{R}{G}: " + body + " (Activate each exhaust ability only once.)", "Creature — Pilot"),
            ("When this creature enters, " + body, "Creature — Dinosaur"),
            ("Choose one —\n• " + body + "\n• Draw a card.", "Sorcery"),
            ("Draw a card, then put any number of creature cards from your hand onto the battlefield.", "Sorcery"),
        ):
            with self.subTest(text=text):
                ir = self.compile(text, kind)
                self.assertEqual("exact", ir.status, ir.material_residuals)


    def test_committed_sacrifice_hand_entry_compiles_only_with_its_closed_roles_and_outcomes(self):
        from quorune.private_hand_entry_model import PrivateHandCollectionSpec
        from quorune.rules.any_number_sacrifice import (
            ANY_NUMBER_SACRIFICE_FIELD, COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY,
        )

        ir = self.compile(COMMITTED_ENTRY_MODAL)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        self.assertIn(COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY, node.capability_dependencies)
        first, second = node.target_schema["modes"].values()
        self.assertEqual([], first["groups"])
        effect, = first["effects"]
        self.assertEqual((["$controller"], "sacrifice", 1),
                         (effect["players"], effect["then"], effect["count"]))
        self.assertEqual(["creature"], effect["predicate"]["types_all"])
        followup = effect[ANY_NUMBER_SACRIFICE_FIELD]["followup"]
        self.assertEqual("$controller", followup["player"])
        spec = PrivateHandCollectionSpec.from_dict(followup["selection"])
        self.assertTrue(spec.one_of_each)
        self.assertEqual([1, 2], [second["min"], second["max"]])
        self.assertEqual("you", second["owner_relation"])
        self.assertIn("planeswalker", second["types_any"])

        for changed in (
            COMMITTED_ENTRY_MODAL.replace("You sacrifice", "Target player sacrifices"),
            COMMITTED_ENTRY_MODAL.replace("If you do, draw a card, then", "Unless you do, draw a card, then"),
            COMMITTED_ENTRY_MODAL.replace("land card and/or a creature card", "land card and/or a land card"),
            COMMITTED_ENTRY_MODAL.replace("from your hand", "from another player's hand"),
            COMMITTED_ENTRY_MODAL + " Rewrite history.",
        ):
            with self.subTest(changed=changed):
                self.assertNotEqual("exact", self.compile(changed).status)
        with patch("quorune.compiler.resolution_effect_templates.committed_sacrifice_hand_entry_template",
                   return_value=None):
            self.assertNotEqual("exact", self.compile(COMMITTED_ENTRY_MODAL).status)



    def test_committed_sacrifice_hand_entry_withdrawal_fails_closed(self):
        from quorune.private_hand_entry_model import PRIVATE_HAND_TYPE_SLOTS_CAPABILITY
        from quorune.rules.any_number_sacrifice import COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY
        from quorune.rules.capabilities import CapabilityRegistry

        self.assertEqual("exact", self.compile(COMMITTED_ENTRY_MODAL).status)
        for dependency in (COMMITTED_SACRIFICE_HAND_ENTRY_CAPABILITY, PRIVATE_HAND_TYPE_SLOTS_CAPABILITY,
                           "choice.affected_player.fixed_sacrifice", "zone.draw.library_to_hand"):
            with self.subTest(dependency=dependency):
                raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
                row = next(row for row in raw["capabilities"] if row["id"] == dependency)
                row.update(status="blocked", blockers=["withdrawn for the private entry dependency witness"])
                registry = CapabilityRegistry(raw)
                registry.mark_evidence_verified(self.registry.evidence_fingerprint)
                ir = compile_oracle_card(witnesses.record(COMMITTED_ENTRY_MODAL, "Sorcery"),
                    capability_registry=registry, capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)


@bind_witness_methods(witnesses.BoundEffectProgramRuntimeTests, "session", "add", "ready", "checkpoint", "resolve", "replay")
class PrivateHandCollectionRuntimeTests(unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        from fixture_db_support import write_fixture_card_subset

        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        path = directory / "private-hand.sqlite3"
        synthetic = directory / "committed-entry-cards.json"
        records = (
            replace(witnesses.record(COMMITTED_ENTRY_MODAL, "Sorcery"),
                    name=COMMITTED_ENTRY_NAME, oracle_id="00000000-0000-4000-8000-000000663001"),
            replace(witnesses.record("", "Land Creature — Forest Plant"),
                    name=DUAL_ENTRY_NAME, oracle_id="00000000-0000-4000-8000-000000663002",
                    mana_cost="", mana_value=0, produced_mana=("G",), power="1", toughness="1"),
            replace(witnesses.record("Exile target card from a graveyard."),
                    name=GRAVEYARD_RESPONSE_NAME, oracle_id="00000000-0000-4000-8000-000000663003"),
        )
        synthetic.write_text(json.dumps({"schema_version": 1, "cards": [_card_payload(card) for card in records]}),
                             encoding="utf-8")
        fixtures = ROOT / "tests/fixtures"
        subsets = [
            write_fixture_card_subset(fixtures, directory, filename, names)
            for filename, names in (
                ("pinned-ci-backfill-part-01-cards.json", {AREX}),
                ("draw-discard-replacement-cards.json", {"Abundance", "Island", "Plains"}),
                ("distinct-land-names-cards.json", {"Field of the Dead"}),
                ("external-entry-tapped-cards.json", {"Vesuva"}),
                ("thespians-stage-cards.json", {"Thespian's Stage"}),
                ("announced-x-source-discard-cards.json", {"Donate"}),
            )
        ]
        build_fixture_database([fixtures / "bound-effect-program-cards.json",
            fixtures / "private-hand-collection-cards.json", synthetic, *subsets], path)
        finish_bound_native_database(cls, path, deck_name="Private collection witness")

    tearDownClass = native_database_teardown()

    def cast(self, session, source, mana):
        action = self.ready(session, source, mana)
        self.checkpoint(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        return self.resolve(session)

    def choose(self, session, refs):
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "cards": refs})
        return self.resolve(session)

    def settle(self, session):
        for _ in range(12):
            decision = self.resolve(session)
            if decision is None:
                return
            self.assertEqual("trigger.order", decision.kind)
            refs = [item.ref for batch in session.state.pending_trigger_batches for item in batch.items]
            principal, = session.pending_principals()
            result = scenario.accepted_action(self, session.act, principal, {"action_id": "order", "triggers": refs})
        self.fail("Collection consequences did not settle")

    def _arex_scene(self, seed, *, draws=("Island", DUAL_ENTRY_NAME, "Generic Bound Plains")):
        session = self.session(seed)
        engine = session.engine
        for oid in tuple(session.state.players["A"].zones["hand"]):
            engine.move_card(oid, "library", log=False)
        source = self.add(engine, AREX, zone="hand", ref="land-count-creature")
        self.assertEqual(AREX_ID, source.oracle_id)
        self.add(engine, "Forest")
        drawn = [self.add(engine, name, zone="library", ref=f"draw-{i}") for i, name in enumerate(reversed(draws))]
        session.state.players["A"].land_plays_remaining = 0
        return session, source, drawn[::-1]

    def _arex_stats(self, session, card):
        return tuple(session.engine._numeric_stat(card.object_id, stat) for stat in ("power", "toughness"))

    def test_distinct_lands_define_both_stats_across_zones(self):
        # Rulings 26041 and 26042. Only the controller's distinct current English names count.
        checked = set()
        for zone in ("library", "hand", "battlefield", "graveyard", "exile", "command"):
            with self.subTest(zone=zone):
                session = self.session(291060)
                engine = session.engine
                source = self.add(engine, AREX, zone=zone)
                self.assertEqual(AREX_ID, source.oracle_id)
                self.add(engine, "Plains", seat="B", ref="foreign-plains")
                self.assertEqual((0, 0), self._arex_stats(session, source))
                self.add(engine, "Forest", ref="forest-one")
                self.add(engine, "Forest", ref="forest-two")
                self.add(engine, "Island")
                self.assertEqual((2, 2), self._arex_stats(session, source))
                checked.add(zone)

        session, source, _ = self._arex_scene(291061)
        engine = session.engine
        action = self.ready(session, source, AREX_COST)
        self.checkpoint(session)
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("stack", session.state.cards[source.object_id].zone)
        self.assertEqual((1, 1), self._arex_stats(session, source))
        checked.add("stack")
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, [])
        self.replay(session, load=True)
        self.assertEqual({"library", "hand", "stack", "battlefield", "graveyard", "exile", "command"}, checked)

        session = self.session(291062)
        engine = session.engine
        source = self.add(engine, AREX)
        forest = self.add(engine, "Forest")
        self.add(engine, "Island")
        stage = self.add(engine, "Thespian's Stage")
        self.add(engine, "Plains", seat="B")
        gift = self.add(engine, "Donate", zone="hand")
        self.ready(session, gift, {"C": 4, "U": 1})
        self.checkpoint(session)
        self.assertEqual((3, 3), self._arex_stats(session, source))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        copy, = (a for a in actions if a["id"].startswith(f"activate:{stage.ref}:") and a.get("target_schema"))
        scenario.accepted_action(self, session.act, "pilot:A",
                                 {"action_id": copy["id"], "targets": [forest.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        self.assertEqual((2, 2), self._arex_stats(session, source))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        donate, = (a for a in actions if a.get("card") == gift.ref)
        scenario.accepted_action(self, session.act, "pilot:A",
                                 {"action_id": donate["id"], "targets": ["B", source.ref], "pay": "auto"})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("B", session.state.cards[source.object_id].controller)
        self.assertEqual((1, 1), self._arex_stats(session, source))
        self.replay(session, load=True)

    def test_distinct_land_creature_tramples_with_current_power(self):
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash
        from test_trample_assignment_integration import TrampleAssignmentIntegrationTests

        session = self.session(291063)
        engine = session.engine
        attacker = self.add(engine, AREX)
        self.assertEqual(AREX_ID, attacker.oracle_id)
        program = compile_best_available_card_program(
            self.db, self.db.lookup(AREX), semantic_registry=engine.semantics,
            capability_registry=self.registry, capability_profile="commander_review",
        )
        binding = bind_card_program_runtime(program, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(binding["strict_capability_ready"])
        self.assertCountEqual(["static:front:n1", "static:front:n2", "trigger:front:n3"],
                              [p.ability_id for p in engine.semantics.programs_for_oracle(AREX_ID)])
        for name in ("Forest", "Island", "Plains", "Generic Bound Plains"):
            self.add(engine, name)
        blocker = self.add(engine, "Generic Collection Watcher", seat="B")
        self.assertEqual((4, 4), self._arex_stats(session, attacker))
        engine.state.phase_index, engine.state.phase, engine.state.step = 7, "combat", "combat_damage"
        attacker.attacking, blocker.blocking = "B", attacker.object_id
        TrampleAssignmentIntegrationTests.combat(
            engine, {attacker.object_id: "B"}, {attacker.object_id: [blocker.object_id]},
        )
        engine._begin_combat_damage()
        self.checkpoint(session)
        before = session.state.players["B"].life

        def assign(amount):
            return {"a": "dmg", "assignments": [
                {"source": attacker.ref, "target": blocker.ref, "amount": amount},
                {"source": attacker.ref, "target": "B", "amount": 4 - amount},
            ]}

        assert_rejected_action_preserves_state_hash(self, session, "pilot:A", assign(2))
        scenario.accepted_action(self, session.act, "pilot:A", assign(3))
        self.assertEqual(before - 1, session.state.players["B"].life)
        self.assertEqual("graveyard", session.state.cards[blocker.object_id].zone)
        self.replay(session, load=True)

    def test_three_draws_finish_before_private_land_selection(self):
        from runtime_assertion_support import pass_all_priority

        session, source, drawn = self._arex_scene(291064)
        engine = session.engine
        murder = self.add(engine, "Murder", seat="B", zone="hand")
        session.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        action = self.ready(session, source, AREX_COST)
        self.checkpoint(session)
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        for seat in "ABCD":
            scenario.accepted_action(self, session.act, f"pilot:{seat}", {"action_id": "pass"})
        trigger, = session.state.stack
        self.assertEqual(("triggered_ability", source.object_id), (trigger.kind, trigger.source_object_id))
        self.assertFalse(session.state.players["A"].zones["hand"])
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "pass"})
        actions = session.packet("pilot:B", full=True)["decision"]["ctx"]["legal"]["actions"]
        kill, = (a for a in actions if a.get("card") == murder.ref)
        scenario.accepted_action(self, session.act, "pilot:B", {
            "action_id": kill["id"], "pay": "auto", "targets": [session.state.cards[source.object_id].ref],
        })
        pass_all_priority(session, stop_stack_len=1)
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.assertFalse(session.state.players["A"].zones["hand"])
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual([c.object_id for c in drawn], session.state.players["A"].zones["hand"])
        self.assertIsNone(self.choose(session, [drawn[1].ref]))
        self.assertTrue(session.state.cards[drawn[1].object_id].tapped)
        self.replay(session, load=True)

        session, source, drawn = self._arex_scene(291065)
        self.add(session.engine, "Abundance")
        self.assertEqual("draw.replacement", self.cast(session, source, AREX_COST).kind)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        replace_draw, = (option["id"] for option in options if option["id"] != "draw")
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": replace_draw})
        self.assertEqual("draw.library_kind", session.state.pending_decision.kind)
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "category": "land"})
        for count in (1, 2):
            self.assertEqual("draw.replacement", session.state.pending_decision.kind)
            self.assertEqual([c.object_id for c in drawn[:count]], session.state.players["A"].zones["hand"])
            scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "choice": "draw"})
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual([c.object_id for c in drawn], session.state.players["A"].zones["hand"])
        self.assertIsNone(self.choose(session, []))
        self.replay(session, load=True)

        session, source, drawn = self._arex_scene(291066, draws=("Generic Bound Body",) * 3)
        self.assertIsNone(self.cast(session, source, AREX_COST))
        self.assertEqual([c.object_id for c in drawn], session.state.players["A"].zones["hand"])
        self.replay(session, load=True)

    def test_up_to_three_lands_enter_tapped_together_and_replay(self):
        checked = set()
        for count in range(4):
            with self.subTest(count=count):
                session, source, drawn = self._arex_scene(291070 + count)
                engine = session.engine
                self.add(engine, "Field of the Dead")
                self.add(engine, "Skyline Cascade")
                self.add(engine, "Generic Bound Plains", ref="existing-basic")
                held = self.add(engine, "Plains", zone="hand", ref="held-plains")
                self.assertEqual("semantic.choice", self.cast(session, source, AREX_COST).kind)
                self.assertEqual((4, 4), self._arex_stats(session, source))
                chosen = [held, *drawn[:2]][:count]
                decision = self.choose(session, [c.ref for c in chosen])
                if count == 3:
                    # All three landfall occurrences see seven names in the same post-entry state.
                    self.assertEqual("trigger.order", decision.kind)
                    self.assertEqual(3, sum(len(batch.items) for batch in session.state.pending_trigger_batches))
                    self.settle(session)
                else:
                    self.assertIsNone(decision)
                zones = session.state.players["A"].zones
                zombies = [oid for oid in zones["battlefield"] if session.state.cards[oid].printed_name == "Zombie Token"]
                self.assertEqual(3 if count == 3 else 0, len(zombies))
                entrants = [session.state.cards[c.object_id] for c in chosen]
                self.assertEqual(1 if count else 0, len({c.zone_timestamp for c in entrants}))
                for card in entrants:
                    self.assertEqual(("battlefield", "A", True), (card.zone, card.controller, card.tapped))
                self.assertEqual((4 + count, 4 + count), self._arex_stats(session, source))
                self.assertEqual(0, session.state.players["A"].land_plays_remaining)
                self.assertEqual({c.object_id for c in [held, *drawn][count:]}, set(zones["hand"]))
                self.replay(session, load=True)
                checked.add(count)
        self.assertEqual({0, 1, 2, 3}, checked)

        session, source, drawn = self._arex_scene(291074)
        vesuva = self.add(session.engine, "Vesuva", zone="hand")
        model = self.add(session.engine, "Plains", seat="B", ref="copy-model")
        self.assertEqual("semantic.choice", self.cast(session, source, AREX_COST).kind)
        group = (vesuva, drawn[0])
        self.assertEqual("replacement.order", self.choose(session, [card.ref for card in group]).kind)
        self.assertEqual(["hand", "hand"], [session.state.cards[c.object_id].zone for c in group])
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        copy = next(row["id"] for row in options if model.ref in row["id"] and not row.get("decline"))
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "replacement": copy})
        self.assertIsNone(self.resolve(session))
        copied, other = [session.state.cards[c.object_id] for c in group]
        self.assertEqual(copied.zone_timestamp, other.zone_timestamp)
        self.assertTrue(copied.tapped and other.tapped)
        self.assertIn("plains", session.engine._effective_type_parts(copied)[1])
        self.replay(session, load=True)

    def test_three_land_choice_rejects_stale_duplicate_and_foreign_refs(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        session, source, drawn = self._arex_scene(291075)
        held = self.add(session.engine, "Plains", zone="hand", ref="old-land")
        other = self.add(session.engine, "Island", seat="B", zone="hand", ref="opponent-land")
        nonland = self.add(session.engine, "Generic Bound Body", zone="hand")
        decision = self.cast(session, source, AREX_COST)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        options = [held.ref, *(c.ref for c in drawn)]
        schema = session.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertCountEqual(options, schema["legal_refs"])
        self.assertEqual((0, 3, True), (schema["minimum"], schema["maximum"], schema["optional"]))
        for seat in "BCD":
            packet = session.packet("pilot:" + seat, full=True)
            self.assertIsNone(packet["decision"])
            for ref in options:
                self.assertNotIn(ref, json.dumps(packet))

        for actor, refs in (("B", [held.ref]), ("A", [other.ref]), ("A", [nonland.ref]),
                            ("A", options), ("A", [held.ref, held.ref])):
            assert_rejected_action_preserves_state_hash(
                self, session, "pilot:" + actor, {"action_id": "choose", "cards": refs},
            )

        stale = self.replay(session, load=True)
        stale.engine.move_card(held.object_id, "library", log=False)
        stale.engine.move_card(held.object_id, "hand", log=False)
        self.assertNotEqual(held.logical_object_id, stale.state.cards[held.object_id].logical_object_id)
        assert_rejected_action_preserves_state_hash(
            self, stale, "pilot:A", {"action_id": "choose", "cards": [held.ref]},
        )
        self.assertIsNone(self.choose(session, [held.ref]))
        self.assertEqual("battlefield", session.state.cards[held.object_id].zone)
        for seat in "BCD":
            view = json.dumps(session.packet("pilot:" + seat, full=True))
            self.assertIn(held.ref, view)
            for card in [*drawn, nonland]:
                self.assertNotIn(card.ref, view)
        self.replay(session, load=True)

    def ghalta_batch(self, seed):
        session = self.session(seed)
        source = self.add(session.engine, "Ghalta, Stampede Tyrant", zone="hand")
        first = self.add(session.engine, "Generic Collection Watcher", zone="hand", ref="first-watcher")
        second = self.add(session.engine, "Generic Collection Watcher", zone="hand", ref="second-watcher")
        private = self.add(session.engine, "Generic Bound Body", seat="B", zone="hand", ref="opponent-private")
        nonmatching = self.add(session.engine, "Generic Bound Growth", zone="hand")
        initial_life = session.state.players["A"].life
        self.assertEqual("semantic.choice", self.cast(session, source, {"G": 8}).kind)
        own = str(session.packet("pilot:A", full=True)["decision"])
        self.assertIn(first.ref, own)
        self.assertNotIn(private.ref, own)
        self.assertNotIn(nonmatching.ref, own)
        self.assertNotIn(first.ref, str(session.packet("pilot:B", full=True)))
        before = authoritative_state_hash(session.state)
        for principal, refs in (("pilot:B", [first.ref]), ("pilot:A", [private.ref]),
                                ("pilot:A", [nonmatching.ref]), ("pilot:A", [first.ref, first.ref])):
            result = session.act(principal, {"action_id": "choose", "cards": refs})
            self.assertFalse(result.ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        session = self.replay(session, load=True)
        self.choose(session, [second.ref, first.ref])
        self.settle(session)
        for card in (first, second):
            self.assertEqual("battlefield", session.state.cards[card.object_id].zone)
            self.assertEqual("A", session.state.cards[card.object_id].controller)
        self.assertEqual(session.state.cards[first.object_id].zone_timestamp,
                         session.state.cards[second.object_id].zone_timestamp)
        self.assertEqual(initial_life + 2, session.state.players["A"].life)
        self.replay(session, load=True)
        return session

    def test_actual_ghalta_private_choice_enters_one_group_and_newcomers_see_each_other(self):
        self.ghalta_batch(291001)

    def test_atomic_entry_omission_mutant_is_killed_by_original_ghalta_actions(self):
        with patch("quorune.semantic_choices.simultaneous_movement.commit_simultaneous_movement", return_value=()):
            with self.assertRaises(AssertionError):
                self.ghalta_batch(291002)

    def test_bounded_selection_rejects_three_and_accepts_zero_without_leaking_hand(self):
        session = self.session(291003)
        source = self.add(session.engine, "Generic Collection Two", zone="hand")
        cards = [self.add(session.engine, "Generic Bound Body", zone="hand", ref=f"candidate-{i}") for i in range(3)]
        self.assertEqual("semantic.choice", self.cast(session, source, {"G": 1}).kind)
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", {"action_id": "choose", "cards": [card.ref for card in cards]})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.choose(session, [])
        self.assertTrue(all(session.state.cards[card.object_id].zone == "hand" for card in cards))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.replay(session, load=True)

    def test_any_number_lands_enter_tapped_and_empty_matching_hand_auto_continues(self):
        for count in (0, 3):
            with self.subTest(count=count):
                session = self.session(291010 + count)
                # Remove the incidental opening lands so the count is the independent premise.
                for oid in tuple(session.state.players["A"].zones["hand"]):
                    session.engine.move_card(oid, "library", log=False)
                source = self.add(session.engine, "Generic Collection Lands", zone="hand")
                cards = [self.add(session.engine, "Generic Bound Plains", zone="hand", ref=f"land-{i}") for i in range(count)]
                decision = self.cast(session, source, {"G": 1})
                if count:
                    self.assertEqual("semantic.choice", decision.kind)
                    self.choose(session, [card.ref for card in cards])
                    self.assertTrue(all(session.state.cards[card.object_id].tapped for card in cards))
                    self.assertEqual(1, len({session.state.cards[card.object_id].zone_timestamp for card in cards}))
                else:
                    self.assertIsNone(decision)
                self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
                self.replay(session, load=True)

    def test_permanent_batch_collects_aura_choices_before_any_member_moves(self):
        session = self.session(291020)
        source = self.add(session.engine, "Generic Collection All", zone="hand")
        body = self.add(session.engine, "Generic Bound Body", seat="B", ref="existing-body")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand", ref="entering-body")
        auras = [self.add(session.engine, "Generic Collection Aura", zone="hand", ref=f"entering-aura-{i}") for i in range(2)]
        self.assertEqual("semantic.choice", self.cast(session, source, {"G": 1}).kind)
        self.assertEqual("aura.entry", self.choose(session, [entrant.ref, *(aura.ref for aura in auras)]).kind)
        for index in range(2):
            self.assertEqual("hand", session.state.cards[entrant.object_id].zone)
            self.assertTrue(all(session.state.cards[aura.object_id].zone == "hand" for aura in auras))
            packet = str(session.packet("pilot:A", full=True)["decision"])
            self.assertNotIn(entrant.ref, packet)
            session = self.replay(session, load=True)
            result = session.act("pilot:A", {"action_id": "choose", "target": body.ref})
            self.assertTrue(result.ok, result.summary)
            self.resolve(session)
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.assertTrue(all(session.state.cards[aura.object_id].attached_to == body.object_id for aura in auras))
        self.assertEqual(4, session.engine._numeric_stat(body.object_id, "power"))
        self.replay(session, load=True)

    def test_simultaneously_entering_scales_does_not_replace_other_entrants_counters(self):
        for existing, expected in ((False, 1), (True, 2)):
            with self.subTest(existing=existing):
                session = self.session(291030 + existing)
                source = self.add(session.engine, "Generic Collection All", zone="hand")
                scales = self.add(session.engine, "Hardened Scales", zone="battlefield" if existing else "hand")
                entrant = self.add(session.engine, "Generic Collection Counter", zone="hand")
                self.cast(session, source, {"G": 1})
                self.choose(session, [entrant.ref] if existing else [scales.ref, entrant.ref])
                self.assertEqual(expected, session.state.cards[entrant.object_id].counters.get("+1/+1", 0))
                self.replay(session, load=True)

    def test_actual_myojin_cast_from_hand_pays_divinity_counter_for_one_collection(self):
        session = self.session(291040)
        source = self.add(session.engine, "Myojin of Life's Web", zone="hand")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand")
        self.cast(session, source, {"G": 9})
        self.assertEqual(1, session.state.cards[source.object_id].counters.get("divinity", 0))
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual(0, session.state.cards[source.object_id].counters.get("divinity", 0))
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, [entrant.ref])
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.replay(session, load=True)

    def test_actual_redshift_exhaust_is_nonmana_and_keeps_once_per_incarnation_limit(self):
        session = self.session(291041)
        source = self.add(session.engine, "Redshift, Rocketeer Chief")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand")
        self.ready(session, source, {"C": 10, "R": 1, "G": 1})
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"] == "activate:" + source.ref + ":ab3")
        self.checkpoint(session)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("hand", session.state.cards[entrant.object_id].zone)
        self.assertTrue(session.state.stack)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.choose(session, [entrant.ref])
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.replay(session, load=True)
        session.engine.state.players["A"].mana_pool.update({"C": 10, "R": 1, "G": 1})
        session.engine.pump()
        actions = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        self.assertFalse(any(row["id"] == action["id"] for row in actions))
        # The availability check uses an unrecorded mana setup; checkpoint before its own save/load.
        self.checkpoint(session)
        self.replay(session, load=True)

    def test_private_entry_group_waits_for_copy_replacement_and_replays_before_commit(self):
        session = self.session(291050)
        source = self.add(session.engine, "Generic Collection All", zone="hand")
        existing = self.add(session.engine, "Generic Bound Body", seat="B", ref="existing-copy-body")
        clone = self.add(session.engine, "Clone", zone="hand")
        entrant = self.add(session.engine, "Generic Collection Counter", zone="hand")
        self.cast(session, source, {"G": 1})
        self.assertEqual("replacement.order", self.choose(session, [clone.ref, entrant.ref]).kind)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "hand" for card in (clone, entrant)))
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertFalse(any(entrant.ref in option["id"] for option in options))
        selected = next(option["id"] for option in options
                        if existing.ref in option["id"] and not option["id"].startswith("decline:"))
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", {"action_id": "choose", "replacement": selected}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", {"action_id": "choose", "replacement": selected})
        self.assertTrue(result.ok, result.summary)
        self.resolve(session)
        self.assertTrue(all(session.state.cards[card.object_id].zone == "battlefield" for card in (clone, entrant)))
        self.assertEqual(1, session.state.cards[entrant.object_id].counters.get("+1/+1", 0))
        self.assertEqual(session.engine._numeric_stat(existing.object_id, "power"),
                         session.engine._numeric_stat(clone.object_id, "power"))
        self.replay(session, load=True)

    def test_aura_without_existing_enchantable_object_stays_in_hand_while_group_enters(self):
        session = self.session(291051)
        source = self.add(session.engine, "Generic Collection All", zone="hand")
        aura = self.add(session.engine, "Generic Collection Aura", zone="hand")
        entrant = self.add(session.engine, "Generic Bound Body", zone="hand")
        self.cast(session, source, {"G": 1})
        self.assertIsNone(self.choose(session, [aura.ref, entrant.ref]))
        self.assertEqual("hand", session.state.cards[aura.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[entrant.object_id].zone)
        self.replay(session, load=True)

    def modal_command(self, session, source, mode, targets=()):
        action = self.ready(session, source, {"G": 1})
        return {"action_id": action["id"], "modes": [mode], "targets": list(targets), "pay": "auto"}

    def test_committed_sacrifice_mode_draws_before_distinct_private_slots_and_replays(self):
        session = self.session(663001)
        engine = session.engine
        source = self.add(engine, COMMITTED_ENTRY_NAME, zone="hand", ref="closed-modal-entry")
        victim = self.add(engine, "Generic Bound Body", ref="eligible-committed-sacrifice")
        foreign = self.add(engine, "Generic Bound Body", seat="B", ref="foreign-committed-sacrifice")
        first = self.add(engine, "Generic Bound Body", zone="hand", ref="private-creature-one")
        extra = self.add(engine, "Generic Bound Body", zone="hand", ref="private-creature-two")
        land = self.add(engine, "Generic Bound Plains", zone="hand", ref="private-ordinary-land")
        other_hand = self.add(engine, "Generic Bound Body", seat="B", zone="hand", ref="foreign-private-creature")
        nonpermanent = self.add(engine, "Generic Bound Growth", zone="hand", ref="private-nonpermanent")
        drawn = self.add(engine, DUAL_ENTRY_NAME, zone="library", ref="private-drawn-dual-card")
        player = session.state.players["A"]
        self.assertEqual(drawn.object_id, player.zones["library"][-1])
        player.land_plays_remaining = 0
        command = self.modal_command(session, source, "mode_1")
        self.checkpoint(session)

        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:A", {**command, "targets": [foreign.ref]}).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertTrue(session.act("pilot:A", command).ok)
        self.assertEqual("choice.apnap", self.resolve(session).kind)
        self.assertEqual("library", session.state.cards[drawn.object_id].zone)
        before = authoritative_state_hash(session.state)
        for actor, refs in (("A", []), ("A", [foreign.ref]), ("B", [victim.ref])):
            self.assertFalse(session.act(f"pilot:{actor}", {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        session = self.replay(session, load=True)
        accepted = session.act("pilot:A", {"action_id": "choose", "cards": [victim.ref]})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual("semantic.choice", self.resolve(session).kind)
        self.assertEqual("graveyard", session.state.cards[victim.object_id].zone)
        self.assertEqual("hand", session.state.cards[drawn.object_id].zone)
        projected = session.packet("pilot:A", full=True)["decision"]["ctx"]
        candidates = {row["id"] for row in projected["objects"]}
        self.assertTrue({first.ref, extra.ref, land.ref, drawn.ref} <= candidates)
        self.assertFalse({other_hand.ref, nonpermanent.ref} & candidates)
        self.assertIn("subset_maxima", json.dumps(projected))
        opponent_packet = json.dumps(session.packet("pilot:B", full=True))
        for private in (first, extra, land, drawn):
            self.assertNotIn(private.ref, opponent_packet)

        before = authoritative_state_hash(session.state)
        for actor, refs in (
            ("A", [first.ref, extra.ref]),
            ("A", [drawn.ref, drawn.ref]),
            ("A", [first.ref, drawn.ref, land.ref]),
            ("A", [other_hand.ref]),
            ("A", [nonpermanent.ref]),
            ("B", [first.ref]),
        ):
            self.assertFalse(session.act(f"pilot:{actor}", {"action_id": "choose", "cards": refs}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))

        declined = self.replay(session, load=True)
        self.assertIsNone(self.choose(declined, []))
        self.assertTrue(all(declined.state.cards[card.object_id].zone == "hand" for card in (drawn, first)))
        self.assertEqual("graveyard", declined.state.cards[victim.object_id].zone)
        self.replay(declined, load=True)

        self.assertIsNone(self.choose(session, [drawn.ref, first.ref]))
        entries = [session.state.cards[card.object_id] for card in (drawn, first)]
        self.assertTrue(all((card.zone, card.controller) == ("battlefield", "A") for card in entries))
        self.assertEqual(entries[0].zone_timestamp, entries[1].zone_timestamp)
        self.assertEqual("battlefield", session.state.cards[foreign.object_id].zone)
        self.assertEqual("hand", session.state.cards[land.object_id].zone)
        self.assertEqual(0, session.state.players["A"].land_plays_remaining)
        self.replay(session, load=True)

    def test_missing_sacrifice_skips_private_draw_and_entry(self):
        session = self.session(663002)
        source = self.add(session.engine, COMMITTED_ENTRY_NAME, zone="hand", ref="empty-commit-mode")
        opponent = self.add(session.engine, "Generic Bound Body", seat="B", ref="only-creature")
        card_to_enter = self.add(session.engine, "Generic Bound Body", zone="hand", ref="untouched-private-card")
        command = self.modal_command(session, source, "mode_1")
        hand_count = len(session.state.players["A"].zones["hand"])
        library = tuple(session.state.players["A"].zones["library"])
        self.checkpoint(session)
        accepted = scenario.accepted_action(self, session.act, "pilot:A", command)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("battlefield", session.state.cards[opponent.object_id].zone)
        self.assertEqual("hand", session.state.cards[card_to_enter.object_id].zone)
        self.assertEqual(hand_count - 1, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(library, tuple(session.state.players["A"].zones["library"]))
        self.replay(session, load=True)

    def test_return_mode_keeps_owned_permanent_bounds_and_each_legal_survivor(self):
        session = self.session(663003)
        source = self.add(session.engine, COMMITTED_ENTRY_NAME, zone="hand", ref="closed-modal-return")
        first = self.add(session.engine, "Generic Bound Body", zone="graveyard", ref="return-survivor")
        lost = self.add(session.engine, "Generic Bound Plains", zone="graveyard", ref="lost-return-target")
        nonpermanent = self.add(session.engine, "Generic Bound Growth", zone="graveyard", ref="not-permanent")
        foreign = self.add(session.engine, "Generic Bound Body", seat="B", zone="graveyard", ref="foreign-grave-card")
        own_creature = self.add(session.engine, "Generic Bound Body", ref="no-branch-sacrifice")
        response = self.add(session.engine, GRAVEYARD_RESPONSE_NAME, seat="B", zone="hand", ref="remove-one-return-target")
        session.state.players["B"].mana_pool["G"] = 1
        command = self.modal_command(session, source, "mode_2", (first.ref, lost.ref))
        self.checkpoint(session)
        before = authoritative_state_hash(session.state)
        for invalid_modes in ([], ["mode_3"], ["mode_1", "mode_2"]):
            self.assertFalse(session.act("pilot:A", {**command, "modes": invalid_modes}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        for invalid_targets in ([], [first.ref, first.ref], [foreign.ref], [nonpermanent.ref],
                                [first.ref, lost.ref, foreign.ref]):
            self.assertFalse(session.act("pilot:A", {**command, "targets": invalid_targets}).ok)
            self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = scenario.accepted_action(self, session.act, "pilot:A", command)

        for _ in range(4):
            if session.state.priority_player == "B":
                break
            passed = session.act(session.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(passed.ok, passed.summary)
        self.assertEqual("B", session.state.priority_player)
        accepted = scenario.accepted_action(self, session.act, "pilot:B", {
            "action_id": f"cast:{response.ref}", "targets": [lost.ref], "pay": "auto",
        })
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("hand", session.state.cards[first.object_id].zone)
        self.assertEqual("exile", session.state.cards[lost.object_id].zone)
        self.assertEqual("graveyard", session.state.cards[foreign.object_id].zone)
        self.assertEqual("battlefield", session.state.cards[own_creature.object_id].zone)
        self.replay(session, load=True)


@bind_witness_methods(PrivateHandCollectionRuntimeTests, "session", "add", "ready", "checkpoint",
                      "resolve", "replay", "cast", "choose", "_arex_scene")
class ThreeLandEntryTests(unittest.TestCase):
    """Use the selected original catalog in both lanes, including the mutation controls."""

    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls):
        from common import DB_PATH
        from quorune.carddb import CardDatabase
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db = cls.enterClassContext(CardDatabase(DB_PATH))
        cls.registry = load_default_capability_registry()
        leader = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Private land entries",
            [DeckEntry(leader, 1, "commander"), DeckEntry("Plains", 99)], [leader])

    def _compile_entry(self):
        record = self.db.by_oracle_id(AREX_ID)
        self.assertEqual(AREX, record.name)
        return compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")

    def test_arex_specialist_requires_each_direct_owner(self):
        from inherited_composition_fixture import InheritedNativeFixture
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.compiler.hand_entry_collection_templates import private_hand_collection_template
        from quorune.rules.private_hand_entry_shapes import (
            DRAW_THEN_LAND_ENTRY_CAPABILITY, DRAW_THEN_LAND_ENTRY_TEMPLATE,
            draw_then_land_entry_runtime_dependencies, private_hand_collection_node_capabilities,
        )

        game, source, _ = self._arex_scene(291080, draws=("Island", "Plains", "Swamp"))
        program, = (p for p in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if p.event == "permanent.enter.self")
        self.assertTrue(game.engine.semantic_program_is_current_trusted(program))
        ir = self._compile_entry()
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = (n for n in ir.faces[0].nodes if n.template_id == DRAW_THEN_LAND_ENTRY_TEMPLATE)
        required = {
            DRAW_THEN_LAND_ENTRY_CAPABILITY, "zone.draw.library_to_hand",
            "zone.move.private_hand_collection", "zone.move.fixed_private_hand_choice",
            "zone.change.destination_replacement", "attachment.aura.typed_restriction",
            "trigger.event.normalized_zone_change", "trigger.placement.apnap",
        }
        self.assertEqual(required, set(draw_then_land_entry_runtime_dependencies(program)))
        self.assertLessEqual(required, set(node.capability_dependencies))
        self.assertNotIn("quantity_expression.distinct_public_names", node.capability_dependencies)
        draw, entry = node.effects
        spec = entry["selection"]
        self.assertEqual((4, 3, True), (spec["schema_version"], spec["maximum"], spec["tapped"]))
        self.assertIsNone(private_hand_collection_template(
            "You may put up to three land cards from your hand onto the battlefield tapped."))
        self.assertFalse(private_hand_collection_node_capabilities(
            effects=(entry,), target_schema=None, mechanic_ids=node.mechanics))
        self.assertFalse(private_hand_collection_node_capabilities(
            effects=(draw, entry), target_schema={"count": 1}, mechanic_ids=node.mechanics))

        def bind(value):
            return bind_semantic_program_runtime(value, capability_registry=self.registry, profile="commander_review")

        self.assertTrue(bind(program)["strict"])
        for key in sorted(required):
            with self.subTest(blocked=key):
                InheritedNativeFixture.assert_shared_capability_required(self, AREX_ID, key)
            with self.subTest(undeclared=key):
                remaining = [k for k in program.capability_dependencies if k != key]
                closure = self.registry.closure(remaining, profile="commander_review").to_dict()
                denied = bind(replace(program, capability_dependencies=remaining, capability_closure=closure))
                self.assertFalse(denied["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, denied["blockers"])
        self.assertTrue(bind(program)["strict"])

    def test_arex_omitted_draw_entry_compiler_is_detected_and_restored(self):
        from quorune.compiler import hand_entry_templates as owner
        from quorune.rules.private_hand_entry_shapes import DRAW_THEN_LAND_ENTRY_TEMPLATE

        original = owner.fixed_draw_then_hand_entry_template
        baseline = self._compile_entry()
        self.assertEqual("exact", baseline.status)
        calls = []

        def omit(text, *, entry_collection=False):
            if entry_collection and " ".join(text.split()).casefold().startswith("draw three cards."):
                calls.append(text)
                return None
            return original(text, entry_collection=entry_collection)

        with patch.object(owner, "fixed_draw_then_hand_entry_template", new=omit):
            absent = self._compile_entry()
            self.assertTrue(calls)
            self.assertNotEqual("exact", absent.status)
            self.assertNotIn(DRAW_THEN_LAND_ENTRY_TEMPLATE, {n.template_id for n in absent.faces[0].nodes})
        self.assertIs(owner.fixed_draw_then_hand_entry_template, original)
        self.assertEqual(baseline.semantic_hash, self._compile_entry().semantic_hash)

    def _play_three_lands(self):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        game, source, drawn = self._arex_scene(291081, draws=("Island", "Plains", "Swamp"))
        held = self.add(game.engine, "Mountain", zone="hand", ref="original-held-land")
        game.state.players["A"].land_plays_remaining = 1
        decision = self.cast(game, source, AREX_COST)
        self.assertEqual(("semantic.choice", ["A"]), (decision.kind, decision.actors))
        expected = [held, *drawn]
        self.assertCountEqual([c.object_id for c in expected],
                              game.state.players["A"].zones["hand"], "third draw missing")
        schema = game.packet("pilot:A", full=True)["decision"]["legal_actions"][0]["choice_schema"]
        self.assertEqual((0, 3, True), (schema["minimum"], schema["maximum"], schema["optional"]),
                         "three-card offer lost")
        self.assertCountEqual([c.ref for c in expected], schema["legal_refs"])
        for seat in "BCD":
            view = game.packet("pilot:" + seat, full=True)
            self.assertIsNone(view["decision"])
            for c in expected:
                self.assertNotIn(c.ref, json.dumps(view))
        chosen = expected[:3]
        refs = [c.ref for c in chosen]
        for seat, cards in (("B", refs), ("A", [c.ref for c in expected]), ("A", [held.ref, held.ref])):
            assert_rejected_action_preserves_state_hash(
                self, game, "pilot:" + seat, {"action_id": "choose", "cards": cards})
        self.assertIsNone(self.choose(game, refs))
        arrivals = [game.state.cards[c.object_id] for c in chosen]
        self.assertEqual([("battlefield", "A")] * 3, [(c.zone, c.controller) for c in arrivals])
        self.assertEqual([True] * 3, [c.tapped for c in arrivals], "tapped instruction lost")
        self.assertEqual(1, len({c.zone_timestamp for c in arrivals}))
        self.assertEqual([drawn[-1].object_id], game.state.players["A"].zones["hand"])
        self.assertEqual(1, game.state.players["A"].land_plays_remaining)
        for seat in "BCD":
            view = json.dumps(game.packet("pilot:" + seat, full=True))
            self.assertNotIn(drawn[-1].ref, view)
            for ref in refs:
                self.assertIn(ref, view)
        self.replay(game, load=True)

    def test_arex_selected_catalog_private_batch_and_replay(self):
        self._play_three_lands()

    def test_arex_runtime_omissions_are_detected_and_restored(self):
        from quorune.semantic_choices import hand_entry_collections as choices
        from quorune.semantic_choices import simultaneous_movement as moves
        from quorune.semantic_runtime import generic

        count, choice, prepare = generic._count, choices.ObjectChoice, moves._prepare_private_hand_entry
        hits = []

        def two_draws(effect):
            n = count(effect)
            if n == 3 and effect.get("op") == "draw" and effect.get("private") is True:
                hits.append("draw")
                return 2
            return n

        def two_slots(**kwargs):
            if kwargs.get("maximum") == 3 and kwargs.get("field_name") == "cards":
                hits.append("limit")
                kwargs["maximum"] = 2
            return choice(**kwargs)

        def untapped(host, intent, cards, entry):
            mover = prepare(host, intent, cards, entry)
            if intent.selection.maximum == 3 and entry.get("tapped") is True:
                hits.append("entry")
                entry["tapped"] = False
            return mover

        self._play_three_lands()
        for label, owner, name, mutant, message in (
            ("draw", generic, "_count", two_draws, "third draw missing"),
            ("limit", choices, "ObjectChoice", two_slots, "three-card offer lost"),
            ("entry", moves, "_prepare_private_hand_entry", untapped, "tapped instruction lost"),
        ):
            with self.subTest(omitted=label):
                hits.clear()
                original = getattr(owner, name)
                with patch.object(owner, name, new=mutant), self.assertRaisesRegex(AssertionError, message):
                    self._play_three_lands()
                self.assertEqual({label}, set(hits))
                self.assertIs(getattr(owner, name), original)
                self._play_three_lands()

if __name__ == "__main__":
    unittest.main()
