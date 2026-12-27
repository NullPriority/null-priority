"""The original target recipients inherit one public creature chosen during resolution."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.temporary_copy_subject import (
    TEMPORARY_COPY_SUBJECT_CAPABILITY as CAPABILITY, TemporaryCopySubjectScope,
    decode_temporary_copy_subject_effect, temporary_copy_subject_node_capabilities,
)
from quorune.target_count_cost_model import TARGET_COUNT_COST_CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


CYTO = "Cytoshape"
RUSH = "Polymorphous Rush"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests" / "fixtures"


class TemporaryCopySubjectTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        support = {
            "any-number-target-cards.json": {RUSH},
            "temporary-creature-copy-set-cards.json": {"Mirrorweave"},
            "bound-effect-program-cards.json": {"Generic Bound Plains", "Unsummon"},
            "activation-public-state-cards.json": {"Giant Growth"},
            "attached-destruction-set-cards.json": {"Grizzly Bears", "Island"},
            "creature-subtype-addition-cards.json": {"Goblin Piker", "Isamaru, Hound of Konda"},
            "enchant-public-state-cards.json": {"Slippery Bogle"},
            "face-down-method-cards.json": {"Soul Summons"},
        }
        fixtures = [FIXTURES / "temporary-copy-subject-cards.json"]
        for name, names in support.items():
            doc = json.loads((FIXTURES / name).read_bytes())
            doc["cards"] = [row for row in doc["cards"] if row["name"] in names]
            assert {row["name"] for row in doc["cards"]} == names, name
            ids = {row["oracle_id"] for row in doc["cards"]}
            doc["rulings"] = [row for row in doc.get("rulings", ()) if row["oracle_id"] in ids]
            partial = folder / name
            partial.write_text(json.dumps(doc), encoding="utf-8")
            fixtures.append(partial)
        database = folder / "temporary-copy-subject.sqlite3"
        build_fixture_database(fixtures, database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Resolving public copy subjects", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def test_full_originals_bind_the_separate_target_and_choice_and_retain_strive_authority(self):
        for name, scope in ((CYTO, TemporaryCopySubjectScope.NONLEGENDARY_FOR_ONE_TARGET),
                            (RUSH, TemporaryCopySubjectScope.CREATURE_FOR_CONTROLLED_TARGETS)):
            with self.subTest(name=name):
                card = self.db.lookup(name, fuzzy=False)
                ir = compile_oracle_card(card, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                report, registry = register_card(self.db, self.registry, name)
                self.assertTrue(report["strict_capability_ready"], report["blockers"])
                self.assertEqual("capability_closed", report["trust_basis"])
                node, = (n for n in ir.faces[0].nodes if CAPABILITY in n.capability_dependencies)
                effect, = node.effects
                self.assertIs(scope, decode_temporary_copy_subject_effect(effect))
                self.assertEqual(scope.target_schema(), node.target_schema)
                self.assertEqual(name == RUSH, any(TARGET_COUNT_COST_CAPABILITY in n.capability_dependencies
                                                    for n in ir.faces[0].nodes))
                for change in ({"schema_version": True}, {"player": "$target.0"}, {"receivers": "$source.zone_object"},
                               {"scope": "choose_opposing_creature"}):
                    self.assertFalse(temporary_copy_subject_node_capabilities(
                        effects=({**effect, **change},), target_schema=node.target_schema, mechanic_ids=node.mechanics,
                    ))
                schema = deepcopy(node.target_schema)
                schema["supertypes_none"] = ["legendary"]
                self.assertFalse(temporary_copy_subject_node_capabilities(
                    effects=(effect,), target_schema=schema, mechanic_ids=node.mechanics,
                ))
                program, = (p for p in registry.programs_for_oracle(card.oracle_id) if CAPABILITY in p.capability_dependencies)
                deps = tuple(c for c in program.capability_dependencies if c != CAPABILITY)
                undeclared = replace(program, coverage=(), capability_dependencies=deps,
                                     capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                binding = bind_semantic_program_runtime(undeclared, capability_registry=self.registry, profile=PROFILE)
                self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, binding["blockers"])

    def _start(self, game, originals, mana):
        for card in originals:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana=mana)

    def _action(self, game, command, *, actor="A"):
        result = scenario.accepted_action(self, game.act, "pilot:" + actor, command)

    def _reject(self, game, command, *, actor="A"):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)

    def _subject_offer(self, game):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        for seat in "BCD":
            self.assertIsNone(game.packet("pilot:" + seat, full=True)["decision"])
        row, = [action for action in pending.payload_by_actor["A"]["legal_actions"] if action["id"] == "choose"]
        refs = row["choice_schema"]["legal_refs"]
        self.assertEqual(sorted(refs), list(refs))
        return set(refs)

    def _data(self, game, card):
        return game.engine._effective_card_data(game.state.cards[card.object_id])

    def test_actual_cytoshape_targets_the_receiver_and_chooses_a_hexproof_model_later(self):
        game = self.session(70721101)
        spell = self.add(game.engine, CYTO, zone="hand")
        receiver = self.add(game.engine, "Goblin Piker")
        model = self.add(game.engine, "Slippery Bogle", seat="B")
        legend = self.add(game.engine, "Isamaru, Hound of Konda", seat="C", ref="cyto-off-scope")
        hidden = self.add(game.engine, "Grizzly Bears", seat="D", zone="hand", ref="cyto-secret")
        self._start(game, (spell, model), {"C": 1, "G": 1, "U": 1})
        offered = self.action(game, "A", spell)
        command = {"action_id": offered["id"], "pay": "auto"}
        self._reject(game, {**command, "targets": [model.ref]})
        self._action(game, {**command, "targets": [receiver.ref]})
        self.assertEqual({receiver.ref, model.ref}, self._subject_offer(game))
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        self._reject(game, {"action_id": "choose", "card": legend.ref})
        self._reject(game, {"action_id": "choose", "card": model.ref}, actor="B")
        game = self.replay(game, load=True)
        self._action(game, {"action_id": "choose", "card": model.ref})
        self.assertEqual("Slippery Bogle", self._data(game, receiver)["name"])
        self.assertEqual("Slippery Bogle", self._data(game, model)["name"])
        self.assertEqual(receiver.logical_object_id, game.state.cards[receiver.object_id].logical_object_id)
        self.assertIn("hexproof", game.engine._combat_keywords(game.state.cards[receiver.object_id]))
        self.replay(game, load=True)

    def test_actual_face_down_subject_copies_only_the_anonymous_public_values(self):
        game = self.session(70721102)
        spell = self.add(game.engine, CYTO, zone="hand")
        manifest = self.add(game.engine, "Soul Summons", zone="hand")
        receiver = self.add(game.engine, "Goblin Piker")
        hidden = self.add(game.engine, "Giant Growth", zone="library", ref="cyto-manifest-hidden")
        hidden.known_to.clear()
        hidden.revealed_to.clear()
        self._start(game, (spell, manifest), {"C": 2, "W": 1, "G": 1, "U": 1})
        action = self.action(game, "A", manifest)
        self._action(game, {"action_id": action["id"], "pay": "manual", "payment": {"C": 1, "W": 1}})
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[hidden.object_id].face_down)
        action = self.action(game, "A", spell)
        self._action(game, {"action_id": action["id"], "pay": "manual", "payment": {"C": 1, "G": 1, "U": 1},
                            "targets": [receiver.ref]})
        self.assertIn(hidden.ref, self._subject_offer(game))
        game = self.replay(game, load=True)
        self._action(game, {"action_id": "choose", "card": hidden.ref})
        values = self._data(game, receiver)
        self.assertEqual(("", "Creature", [], []), (values["name"], values["type_line"], values["colors"], values["keywords"]))
        self.assertFalse(game.state.cards[receiver.object_id].face_down)
        self.assertEqual((2, 2), tuple(game.engine._numeric_stat(receiver.object_id, field) for field in ("power", "toughness")))
        for seat in "BCD":
            visible = json.dumps(game.packet("pilot:" + seat, full=True)["state"])
            self.assertNotIn("Giant Growth", visible)
            self.assertNotIn(hidden.oracle_id[:8], visible)
        self.replay(game, load=True)

    def test_actual_strive_prices_the_announced_pair_and_copies_only_the_surviving_target(self):
        game = self.session(70721104)
        spell = self.add(game.engine, RUSH, zone="hand")
        first = self.add(game.engine, "Goblin Piker")
        second = self.add(game.engine, "Grizzly Bears")
        model = self.add(game.engine, "Isamaru, Hound of Konda", seat="C", ref="rush-legend-model")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        self._start(game, (spell,), {"C": 3, "U": 2})
        row = self.action(game, "A", spell)
        command = {"action_id": row["id"], "targets": [first.ref, second.ref], "pay": "manual"}
        self._reject(game, {**command, "payment": {"C": 2, "U": 1}})
        self._reject(game, {**command, "targets": [first.ref, model.ref], "payment": {"C": 3, "U": 2}})
        self._action(game, {**command, "payment": {"C": 3, "U": 2}})
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.cast(game, "B", bounce, [first.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[first.object_id].zone)
        self.assertIn(model.ref, self._subject_offer(game))
        game = self.replay(game, load=True)
        self._action(game, {"action_id": "choose", "card": model.ref})
        self.assertEqual("Isamaru, Hound of Konda", self._data(game, second)["name"])
        self.assertIn("legendary", game.engine._effective_type_parts(game.state.cards[second.object_id])[2])
        self.assertEqual("Goblin Piker", self._data(game, first)["name"])
        self.replay(game, load=True)

    def test_zero_target_strive_and_unavailable_cytoshape_model_resolve_without_a_copy(self):
        game = self.session(70721106)
        rush = self.add(game.engine, RUSH, zone="hand")
        model = self.add(game.engine, "Grizzly Bears", seat="B")
        self._start(game, (rush,), {"C": 2, "U": 1})
        self.cast(game, "A", rush, [])
        self.assertEqual({model.ref}, self._subject_offer(game))
        self._action(game, {"action_id": "choose", "card": model.ref})
        self.assertFalse(any(event.code == "permanent.copy" for event in game.state.events))
        self.replay(game, load=True)

        game = self.session(70721107)
        spell = self.add(game.engine, CYTO, zone="hand")
        legend = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="cyto-only-legend")
        self._start(game, (spell,), {"C": 1, "G": 1, "U": 1})
        self.cast(game, "A", spell, [legend.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(any(event.code == "permanent.copy" for event in game.state.events))
        self.assertEqual("graveyard", game.state.cards[spell.object_id].zone)
        self.replay(game, load=True)

    def test_omitting_the_exact_subject_choice_keeps_the_actual_material_results(self):
        with (
            patch("quorune.compiler.resolution_effect_templates._LAZY_IMPORTS__SOURCE_INDEPENDENT_RESOLUTION_TEMPLATE", None),
            patch("quorune.compiler.temporary_self_copy_templates.temporary_copy_subject_template", return_value=None),
        ):
            for name in (CYTO, RUSH):
                report, _ = register_card(self.db, self.registry, name)
                self.assertFalse(report["strict_capability_ready"], report)

    def test_genuine_subject_choice_withdrawal_preserves_the_direct_copy_set(self):
        from capability_evidence_support import build_verified_capability_registry
        from quorune.rules.evidence_storage import read_evidence_document

        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        next(row for row in raw["capabilities"] if row["id"] == CAPABILITY).update(
            status="blocked", blockers=["Scoped resolving temporary copy subject withdrawal"],
        )
        registry = build_verified_capability_registry(raw, declaration_source=declarations)
        closure = registry.closure((CAPABILITY,), profile=PROFILE)
        self.assertIn("status:" + CAPABILITY + ":blocked", closure.blockers)
        self.assertFalse(any("unverified" in blocker for blocker in closure.blockers))
        for name in (CYTO, RUSH):
            report, _ = register_card(self.db, registry, name)
            self.assertFalse(report["strict_capability_ready"], report)
        control, _ = register_card(self.db, registry, "Mirrorweave")
        self.assertTrue(control["strict_capability_ready"], control["blockers"])


class RevealedTopCopyFixture(InheritedNativeFixture):
    source_name = "Vesuvan Drifter"

    @classmethod
    def setUpClass(cls):
        from common import resolve_pinned_card_db

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Combat reveal", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def top(self, game, name, ref="hidden-model", seat="A"):
        card = self.add(game.engine, name, zone="library", seat=seat, ref=ref)
        card.known_to = []
        card.revealed_to = []
        return card

    def scene(self, name="Grizzly Bears", seat="A", seed=707_36218):
        game = self.session(seed)
        source = self.add(game.engine, self.source_name, seat=seat, ref="receiver")
        source.acquired_control_turn_count = -1
        model = self.top(game, name, seat=seat)
        self.assert_closed(game, source)
        return game, source, model

    def combat(self, game, **kwargs):
        scenario.prepare_checkpoint(self, game, **kwargs)
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertTrue(game.state.stack or game.state.pending_decision.kind == "trigger.order")

    def decision(self, game, seat="A"):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        action, = [a for a in pending.payload_by_actor[seat]["legal_actions"] if a["id"] == "choose"]
        self.assertEqual(["reveal", "decline"], list(action["choice_schema"]["legal_values"]))
        return pending

    def choose(self, game, choice="reveal", seat="A"):
        return scenario.accepted_action(self, game.act, "pilot:" + seat, {"action_id": "choose", "choice": choice})

    def copy(self, game, seat="A"):
        self.decision(game, seat)
        self.choose(game, seat=seat)

    def data(self, game, card):
        return game.engine._effective_card_data(game.state.cards[card.object_id])

    def known(self, game, principal="pilot:A", seat="A"):
        player = game.packet(principal, full=True)["state"]["players"][seat]
        return [entry["id"] for entry in player.get("known_top", ())]


class VesuvanDrifterRevealTests(RevealedTopCopyFixture, unittest.TestCase):
    def test_driftercopy_changed_top_before_resolution_decline_and_accept(self):
        for choice in ("reveal", "decline"):
            with self.subTest(choice=choice):
                game, source, old = self.scene()
                self.combat(game)
                new = self.top(game, "Giant Spider", "replacement")
                self.decision(game)
                self.choose(game, choice)
                self.assertEqual(new.printed_name if choice == "reveal" else self.source_name,
                                 self.data(game, source)["name"])
                self.assertEqual([old.object_id, new.object_id], game.state.players["A"].zones["library"][-2:])
                self.assertFalse(old.known_to)
                self.assertEqual(set(game.engine.seats) if choice == "reveal" else set(), set(new.known_to))

    def test_driftercopy_own_top_without_priority_no_stack(self):
        game, _, card = self.scene()
        scenario.prepare_checkpoint(self, game, actor="B", active="B")
        self.assertEqual(["B"], game.state.pending_decision.actors)
        before = authoritative_state_hash(game.state)
        self.assertEqual([card.ref], self.known(game))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.assertFalse(game.state.stack)
        self.assertFalse(card.known_to or card.revealed_to)

    def test_driftercopy_outsider_teammate_spectator_and_reconnect(self):
        game, _, card = self.scene()
        scenario.prepare_checkpoint(self, game)
        from quorune.match_artwork_subject import visible_match_artwork_subject

        game = self.replay(game, load=True)
        from quorune.rules.variant_spec import Attack, Variant, VariantSpec

        game.state.config.multiplayer = VariantSpec(
            Variant.ALTERNATING_TEAMS, tuple("ABCD"), ("X", "Y", "X", "Y"), Attack.MULTIPLE, None, False,
        )
        for viewer_seat in (None, "B", "C", "D"):
            self.assertIsNone(visible_match_artwork_subject(game, card.ref, 0, viewer_seat))
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn(card.ref, packet)
            self.assertNotIn(card.printed_name, packet)
        self.assertEqual([card.ref], self.known(game))

    def test_driftercopy_independent_permission_and_control_transfer(self):
        game, source, card = self.scene()
        other = self.top(game, "Giant Spider", "second", "B")
        scenario.prepare_checkpoint(self, game)
        game.engine.change_control(source.object_id, "B")
        self.assertEqual([], self.known(game))
        self.assertEqual([other.ref], self.known(game, "pilot:B", "B"))
        self.add(game.engine, "The Reality Chip", ref="independent")
        self.assertEqual([card.ref], self.known(game))

    def test_driftercopy_one_public_announcement_and_no_suffix(self):
        game, _, suffix = self.scene()
        top = self.top(game, suffix.printed_name, "public-model")
        order = list(game.state.players["A"].zones["library"])
        self.combat(game)
        self.copy(game)
        events = [e for e in game.state.events if e.code in ("library.top.reveal", "permanent.copy")]
        self.assertEqual(["library.top.reveal", "permanent.copy"], [e.code for e in events])
        self.assertEqual({"player": "A", "card": top.printed_name}, events[0].details)
        self.assertEqual(order, game.state.players["A"].zones["library"])
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertTrue(any(e.get("c") == "library.top.reveal" and top.printed_name in e["s"]
                                for e in packet["events"]))
            self.assertNotIn(suffix.ref, json.dumps(packet))

    def test_driftercopy_decline_hidden_state_and_public_history(self):
        game, source, card = self.scene()
        self.combat(game)
        self.decision(game)
        for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertIsNone(packet["decision"])
            self.assertNotIn(card.ref, json.dumps(packet))
        self.choose(game, "decline")
        self.assertFalse(card.known_to or card.revealed_to)
        self.assertFalse(any(e.code in ("library.top.reveal", "permanent.copy") for e in game.state.events))
        self.assertEqual(self.source_name, self.data(game, source)["name"])
        self.assertNotIn(card.printed_name, json.dumps(game.packet("pilot:B", full=True)))

    def test_driftercopy_reveal_visibility_ends_without_erasing_knowledge(self):
        game, _, card = self.scene()
        card.revealed_to = ["D"]
        self.combat(game)
        self.copy(game)
        self.assertEqual(["D"], card.revealed_to)
        self.assertEqual(set("ABCD"), set(card.known_to))
        self.assertFalse(game.packet("spectator", full=True)["state"]["players"]["A"].get("public_top"))

    def test_driftercopy_empty_library_and_noncreature(self):
        for empty in (True, False):
            game, source, card = self.scene("Forest")
            library = game.state.players["A"].zones["library"]
            for oid in list(library):
                if empty or oid != card.object_id:
                    game.engine.move_card(oid, "graveyard", reason="Deplete library")
            self.combat(game)
            if empty:
                self.assertIsNone(self.resolve(game))
            else:
                self.copy(game)
            self.assertEqual([] if empty else ["Forest"],
                             [e.details["card"] for e in game.state.events if e.code == "library.top.reveal"])
            self.assertEqual(self.source_name, self.data(game, source)["name"])
            self.assertEqual([] if empty else [card.object_id], library)

    def test_driftercopy_same_name_replaced_during_decision(self):
        game, _, top = self.scene()
        self.combat(game)
        self.decision(game)
        prior = top.logical_object_id
        game.engine.move_card(top.object_id, "graveyard", reason="Leave library")
        game.engine.move_card(top.object_id, "library", reason="Return same card")
        self.assertNotEqual(prior, top.logical_object_id)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {"action_id": "choose", "choice": "reveal"})
        self.assertFalse(any(e.code == "library.top.reveal" for e in game.state.events))

    def test_driftercopy_stolen_source_original_chooser_and_library(self):
        game, source, top = self.scene()
        other = self.top(game, "Giant Spider", "other", "B")
        self.combat(game)
        game.engine.change_control(source.object_id, "B")
        self.copy(game)
        self.assertEqual("B", game.state.cards[source.object_id].controller)
        self.assertEqual(top.printed_name, self.data(game, source)["name"])
        self.assertFalse(other.known_to)

    def test_driftercopy_copied_trigger_uses_own_controller_and_same_receiver(self):
        game, source, top = self.scene()
        other = self.top(game, "Giant Spider", "second", "B")
        favor = self.add(game.engine, "Return the Favor", seat="B", zone="hand")
        for index in range(3):
            self.add(game.engine, "Mountain", seat="B", ref=f"red-{index}")
        self.combat(game)
        original, = game.state.stack
        self.priority(game, "B")
        scenario.accepted_action(self, game.act, "pilot:B", {"action_id": "cast:" + favor.ref,
                                 "modes": ["mode_1"], "targets": [original.ref], "pay": "auto"})
        self.copy(game, "B")
        self.assertEqual(other.printed_name, self.data(game, source)["name"])
        self.assertFalse(top.known_to)
        self.copy(game)
        self.assertEqual(top.printed_name, self.data(game, source)["name"])
        self.assertEqual("A", game.state.cards[source.object_id].controller)

    def test_driftercopy_blink_departure_and_phasing_no_new_receiver(self):
        for mode in ("blink", "departure", "phase"):
            with self.subTest(mode=mode):
                game, source, top = self.scene()
                self.combat(game)
                if mode == "phase":
                    source.phased_out = True
                else:
                    game.engine.move_card(source.object_id, "exile", reason="Leave")
                    if mode == "blink":
                        game.engine.move_card(source.object_id, "battlefield", reason="Return")
                decoy = self.add(game.engine, self.source_name, ref="replacement")
                self.copy(game)
                self.assertEqual(set("ABCD"), set(top.known_to))
                for card in (source, decoy):
                    self.assertNotIn("copy_overrides", game.state.cards[card.object_id].annotations)

    def test_driftercopy_both_turns_extra_skipped_and_multiplayer_combat(self):
        from quorune.turn_skip_model import ScheduledTurnSkip, TurnBoundary, TurnSkipSpec

        for active in "ABCD":
            with self.subTest(active=active):
                game, source, top = self.scene()
                self.combat(game, actor=active, active=active)
                self.assertEqual(1, self.trigger_count(game, source))
                game.engine.turn_steps.schedule_extra_combat(active, source="earlier combat grant")
                self.decision(game)
                self.choose(game, "decline")
                self.until(game, lambda g: g.state.step == "declare_attackers")
                self.assertFalse(game.state.stack)
                self.until(game, lambda g: g.state.step == "beginning_combat")
                self.assertEqual(1, self.trigger_count(game, source))
                self.assertEqual(active, game.state.active_player)
                self.assertFalse(top.known_to)
        game, source, top = self.scene()
        game.state.scheduled_turn_skips.append(ScheduledTurnSkip("skip", "A", TurnSkipSpec(TurnBoundary.COMBAT)))
        scenario.prepare_checkpoint(self, game)
        self.until(game, lambda g: g.state.phase == "postcombat_main")
        self.assertFalse(game.state.stack or top.known_to or game.state.scheduled_turn_skips)
        game, source, top = self.scene()
        source.phased_out = True
        scenario.prepare_checkpoint(self, game)
        self.until(game, lambda g: g.state.step == "beginning_combat")
        self.assertFalse(game.state.stack)
        self.add(game.engine, self.source_name, ref="late")
        self.until(game, lambda g: g.state.step == "declare_attackers")
        self.assertFalse(game.state.stack)

    def test_driftercopy_apnap_multiple_sources_order_priority_countered(self):
        game, source, top = self.scene()
        second = self.add(game.engine, self.source_name, ref="second")
        for seat in "BD":
            self.add(game.engine, self.source_name, ref="other-" + seat, seat=seat)
        self.combat(game)
        pending = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (pending.kind, pending.actors))
        group, = [g for g in game.state.pending_trigger_batches[0].groups if g.controller == "A"]
        refs = [item.ref for item in reversed(group.items)]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "order", "triggers": refs})
        self.assertEqual(list("AABD"), [item.controller for item in game.state.stack])
        self.assertEqual({source.object_id, second.object_id}, {i.source_object_id for i in game.state.stack[:2]})
        self.assertEqual("priority", game.state.pending_decision.kind)
        for item in reversed(list(game.state.stack)):
            self.assertFalse(item.targets)
            game.engine._counter_stack_item(item.ref, reason="Counter combat ability")
        self.assertFalse(game.state.stack or top.known_to)
        self.assertFalse(any(e.code == "library.top.reveal" for e in game.state.events))

    def test_driftercopy_forged_actor_receipt_parent_and_model_rejected(self):
        game, _, top = self.scene()
        self.combat(game)
        self.decision(game)
        command = {"action_id": "choose", "choice": "reveal"}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", command)
        from quorune.semantic_choices.temporary_copy_subject import RevealedTopCopyChoiceHandler

        original_complete = RevealedTopCopyChoiceHandler.complete
        # Session expansion strips unrecognized fields. Exercise the actual
        # semantic boundary with corrupted handler input, including a bad tail.
        for key, value in (("model", top.ref), ("values", {"power": "99"}), ("parent", "other"),
                           ("top", top.object_id), ("effects", [{"op": "draw"}]), ("choice", "copy")):
            with self.subTest(key=key):
                seen = []

                def inject(handler, continuation, response, query):
                    seen.append(key)
                    return original_complete(handler, continuation, {**response, key: value}, query)

                with patch.object(RevealedTopCopyChoiceHandler, "complete", inject):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
                self.assertEqual([key], seen)
        saved = deepcopy(game.state.pending_decision.continuation)
        game.state.pending_decision.continuation["remaining"] = [{"op": "draw", "count": 1}]
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
        game.state.pending_decision.continuation = saved
        for key, value in (("parent", {}), ("top", {"ref": top.ref})):
            saved = deepcopy(game.state.pending_decision.continuation)
            game.state.pending_decision.continuation["effect"][key] = value
            assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            game.state.pending_decision.continuation = saved
        for attr, value in (("controller", "D"), ("ref", "wrong-stack"), ("semantic_key", "unknown")):
            original = getattr(game.state.stack[-1], attr)
            with patch.object(game.state.stack[-1], attr, value):
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            setattr(game.state.stack[-1], attr, original)
        self.assertFalse(any(e.code == "library.top.reveal" for e in game.state.events))

    def test_driftercopy_saved_choice_resume_replay_and_duplicate_rejected(self):
        game, source, top = self.scene()
        self.combat(game)
        self.decision(game)
        resumed = self.replay(game, load=True)
        self.assertEqual("semantic.choice", resumed.packet("pilot:A", full=True)["decision"]["kind"])
        self.assertIsNone(resumed.packet("pilot:B", full=True)["decision"])
        self.choose(resumed)
        self.assertEqual(top.printed_name, self.data(resumed, source)["name"])
        assert_rejected_action_preserves_state_hash(self, resumed, "pilot:A",
                                                    {"action_id": "choose", "choice": "reveal"})
        self.replay(resumed, load=True)
        # The session issues no concession capability for a semantic prompt.
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action": "concede_self", "confirm_concede": True, "decision_id": game.state.pending_decision.decision_id,
        })
        game, _, _ = self.scene()
        self.combat(game)
        scenario.accepted_action(self, game.act, "pilot:A",
                                 {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertFalse(game.state.players["A"].in_game)
        self.assertFalse(any(e.code == "library.top.reveal" for e in game.state.events))

    def test_driftercopy_rollback_after_publication_and_copy_write(self):
        from quorune.errors import GameRuleError

        for event in ("library.top.reveal", "permanent.copy"):
            with self.subTest(event=event):
                game, source, top = self.scene()
                self.combat(game)
                self.decision(game)
                reached = []
                log = game.engine._log

                def fault(actor, code, *args, **kwargs):
                    result = log(actor, code, *args, **kwargs)
                    if code == event:
                        reached.append((set(game.state.cards[top.object_id].known_to),
                                        "copy_overrides" in game.state.cards[source.object_id].annotations))
                        raise GameRuleError("Failure after committed disclosure or copy")
                    return result

                with patch.object(game.engine, "_log", side_effect=fault):
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:A",
                                                                {"action_id": "choose", "choice": "reveal"})
                self.assertEqual([(set("ABCD"), event == "permanent.copy")], reached)
                self.assertNotIn(top.printed_name, json.dumps(game.packet("pilot:B", full=True)))
                self.assertEqual("semantic.choice", game.state.pending_decision.kind)
                self.choose(game)
                self.assertEqual(1, sum(e.code == "library.top.reveal" for e in game.state.events))
                self.assertEqual(1, sum(e.code == "permanent.copy" for e in game.state.events))
                self.replay(game, load=True)

    def _announce(self, operation, *, cancel=False):
        from quorune.errors import GameRuleError
        from quorune.semantic_runtime.action_permissions import library_top_held, library_top_visibility
        from quorune.zone_transitions import ZoneTransitionOwner

        game, _, next_card = self.scene()
        next_card.known_to = ["A"]
        if operation == "cast":
            self.add(game.engine, "Thundermane Dragon")
            top = self.top(game, "Rumbling Baloth", "current")
        elif operation == "play_land":
            self.add(game.engine, "Verge Rangers")
            self.add(game.engine, "Island", seat="C")
            top = self.top(game, "Forest", "current")
        else:
            source = self.add(game.engine, "Millikin")
            source.acquired_control_turn_count = -1
            top = self.top(game, "Forest", "current")
        scenario.prepare_checkpoint(self, game, mana={"G": 2, "C": 2})
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        if operation == "activate":
            action = next(row for row in actions if row["id"].startswith("activate:" + source.ref + ":"))
        else:
            action = next(row for row in actions if row.get("kind") == operation and row.get("card") == top.ref)
        command = {"action_id": action["id"]}
        if operation == "cast":
            command.update(pay="manual", payment={"G": 2, "C": 2})
        observed = []
        original = ZoneTransitionOwner._complete_move

        def observe(owner, plan, *args, **kwargs):
            if plan.card.object_id == top.object_id and plan.card.zone != "library":
                observed.append((library_top_held(game.state, "A"), library_top_visibility(game.engine, "A", "A"),
                                 self.known(game)))
                if cancel:
                    raise GameRuleError("Cancel while the new top is held")
            return original(owner, plan, *args, **kwargs)

        cast = game.engine._cast

        def observe_cast(*args, **kwargs):
            result = cast(*args, **kwargs)
            self.assertEqual("stack", game.state.cards[top.object_id].zone)
            observed.append((library_top_held(game.state, "A"), library_top_visibility(game.engine, "A", "A"),
                             self.known(game)))
            return result

        probe = (patch.object(game.engine, "_cast", observe_cast) if operation == "cast"
                 else patch.object(ZoneTransitionOwner, "_complete_move", observe))
        with probe:
            if cancel:
                assert_rejected_action_preserves_state_hash(self, game, "pilot:A", command)
            else:
                scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual([(True, None, [])], observed)
        self.assertFalse(library_top_held(game.state, "A"))
        self.assertEqual(top.ref if cancel else next_card.ref, self.known(game)[0])
        self.assertEqual([], self.known(game, "pilot:B"))

    def test_driftercopy_spell_cost_holds_changed_top_until_complete(self):
        self._announce("cast")

    def test_driftercopy_play_land_and_activate_hold_new_top(self):
        for operation in ("play_land", "activate"):
            with self.subTest(operation=operation):
                self._announce(operation)

    def test_driftercopy_canceled_announcement_restores_visibility(self):
        self._announce("activate", cancel=True)
        game, _, top = self.scene()
        mill = self.add(game.engine, "Millikin")
        mill.acquired_control_turn_count = -1
        self.add(game.engine, "Rest in Peace", seat="B")
        self.add(game.engine, "Leyline of the Void", seat="C")
        scenario.prepare_checkpoint(self, game)
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        action = next(row for row in actions if row["id"].startswith("activate:" + mill.ref + ":"))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": action["id"]})
        self.assertEqual("replacement.order", game.state.pending_decision.kind)
        self.assertEqual([top.ref], self.known(game))
        self.assertNotIn(top.ref, json.dumps(game.packet("pilot:B", full=True)))
        game = self.replay(game, load=True)
        option = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"][0]["id"]
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "choices": {"replacement": option}})
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.assertNotEqual(top.ref, self.known(game)[0])


if __name__ == "__main__":
    unittest.main()
