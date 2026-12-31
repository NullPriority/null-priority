"""Paid and replayed announced-value copies of the controller's graveyard cards."""
import scenario_protocol_fixture as scenario
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from fixture_db_support import write_fixture_card_subset
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_copy import COPIABLE_ORACLE_FIELD
from quorune.granted_activation_model import GrantedActivatedAbilitySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.announced_graveyard_copy import ANNOUNCED_GRAVEYARD_COPY_CAPABILITY
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.evidence import validate_capability_evidence_index
from quorune.rules.evidence_storage import read_evidence_document
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database
from scripts.update_capability_evidence import build_index, discover_tests


class AnnouncedGraveyardCopyTests(InheritedNativeFixture, unittest.TestCase):
    source_name = "Trial Named Mimic"
    two = "Trial Other Form"
    alternate_two = "Ashcoat Bear"
    zero = "Trial Variable Walker"
    expensive = "Trial Distant Sentinel"
    basic = "Generic Bound Plains"
    quarry = "Lazotep Quarry"

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        database = Path(cls.temporary.name) / "announced-graveyard-copy.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database([
            write_fixture_card_subset(fixtures, cls.temporary.name, "pinned-ci-backfill-part-01-cards.json",
                                      {cls.quarry}),
            fixtures / "bound-effect-program-cards.json",
            fixtures / "announced-graveyard-copy-cards.json",
            fixtures / "fixed-qualified-stack-copy-cards.json",
        ], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        commander = "Generic Bound Commander"
        cls.deck = DeckDefinition("Announced graveyard copy", [
            DeckEntry(commander, 1, "commander"), DeckEntry(cls.basic, 30),
        ], [commander])

    def _offers(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return [row for row in actions
                if row["id"].startswith("activate:" + source.ref + ":")
                and row.get("choice_schema", {}).get("x")]

    def _activate(self, game, source, target, amount, **payment):
        offer, = self._offers(game, source)
        result = game.act("pilot:A", {"action_id": offer["id"], "targets": [target.ref],
                                      "pay": "auto", "x": amount, **payment})
        self.assertTrue(result.ok, result.summary)
        item = game.state.stack[-1]
        self.assertEqual(amount, item.x_value)
        self.assertEqual(amount, item.context["target_schema_override"]["mana_value"])
        return item

    def _quarry_game(self, seed):
        game = self.session(seed)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, self.quarry, ref="quarry")
        self.assert_closed(game, source)
        return game, source

    def _deny(self, game, command, actor="A"):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)

    def test_desertcopy_binding_controls(self):
        from quorune.graveyard_exile_token_model import GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY

        card = self.db.lookup(self.quarry)
        self.assertEqual("0d2fa39a-9cac-4a1f-bb1e-b6162e6d5169", card.oracle_id)
        exact = self.assert_requires_capability(card.oracle_id, GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY)
        self.assertEqual(3, len(exact.faces[0].nodes))
        self.assertTrue(all(node.lowerable for node in exact.faces[0].nodes))
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import generated_programs
        from quorune.rules.graveyard_exile_tokens import DESERT_COPY_CAPABILITY

        owner = DESERT_COPY_CAPABILITY
        token = GRAVEYARD_EXILE_COPY_TOKEN_CAPABILITY
        self.assertEqual("announced-graveyard-zombie-copy-v1", exact.faces[0].nodes[2].template_id)
        self.assertIn(token, self.registry.closure((owner,), profile="commander_review").reachable)
        paid, = [p for p in generated_programs(self.db, card, capability_registry=self.registry,
                                               capability_profile="commander_review")
                 if p.ability_id == "ability:ab3"]
        self.assertEqual(("activate", "battlefield"), (paid.event, paid.active_zone))
        self.assertLessEqual({owner, token}, set(paid.capability_dependencies))
        bound = bind_semantic_program_runtime(paid, capability_registry=self.registry, profile="commander_review")
        self.assertTrue(bound["strict"], bound["blockers"])

        # Provisional syntax can still lower. Exercise admission independently of recognition.
        for profile in ("traditional", "commander_duel"):
            limited = compile_oracle_card(card, capability_registry=self.registry, capability_profile=profile)
            colorless, colored, copy = limited.faces[0].nodes
            self.assertTrue(colorless.exact and colored.exact, profile)
            self.assertFalse(copy.exact, profile)
            self.assertNotEqual("exact", limited.status, profile)
            reasons = {b for residual in limited.material_residuals for b in residual.blockers}
            blocked = {f"profile:{key}:{profile}" for key in (owner, token)}
            self.assertLessEqual({"capability:" + b for b in blocked}, reasons)
            denied = bind_semantic_program_runtime(paid, capability_registry=self.registry, profile=profile)
            self.assertFalse(denied["strict"], profile)
            self.assertIn("capability:closure_untrusted", denied["blockers"])
            self.assertLessEqual(blocked, set(denied["capability_closure"]["blockers"]))

        # Withdraw each row in place so a missing parent cannot mask a missing prerequisite.
        for key in (owner, token):
            document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(r for r in document["capabilities"] if r["id"] == key)
            row.update(status="blocked", blockers=["Withdrawn for the paid copy boundary"])
            withheld = CapabilityRegistry(document)
            withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
            denied = bind_semantic_program_runtime(paid, capability_registry=withheld, profile="commander_review")
            self.assertFalse(denied["strict"], key)
            self.assertIn("capability:closure_untrusted", denied["blockers"])
            self.assertIn(f"status:{key}:blocked", denied["capability_closure"]["blockers"])
            limited = compile_oracle_card(card, capability_registry=withheld, capability_profile="commander_review")
            self.assertEqual([True, True, False], [n.exact for n in limited.faces[0].nodes], key)
            self.assertIn(f"capability:status:{key}:blocked",
                          {b for residual in limited.material_residuals for b in residual.blockers})
        self.assertNotEqual("exact", compile_oracle_card(card, capability_registry=None,
                                                        capability_profile="commander_review").status)
        for old, new in (("mana value X", "mana value X or less"), ("your graveyard", "a graveyard"),
                         ("4/4 black Zombie", "5/5 black Zombie"), ("Sacrifice a Desert", "Sacrifice two Deserts"),
                         ("{X}{2}", "{X}{3}"), (" Activate only as a sorcery.", "")):
            with self.subTest(change=old):
                self.assertIn(old, card.oracle_text)
                altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
                ir = compile_oracle_card(altered, capability_registry=self.registry,
                                         capability_profile="commander_review")
                self.assertNotEqual("exact", ir.status)

    def test_desertcopy_tap_colorless(self):
        game, source = self._quarry_game(707501)
        scenario.prepare_checkpoint(self, game, active="B")
        actions = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
        offer, = [row for row in actions if row["id"].startswith(f"activate:{source.ref}:")]
        self.assertTrue(offer["mana_ability"])
        command = {"action_id": offer["id"]}
        self._deny(game, command, "C")
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(1, game.state.players["A"].mana_pool["C"])
        self.assertFalse(game.state.stack)
        self._deny(game, command)
        self.replay(game, load=True)

    def test_desertcopy_creature_mana(self):
        for index, color in enumerate("WUBRG"):
            with self.subTest(color=color):
                game, source = self._quarry_game(707510 + index)
                own = self.add(game.engine, self.two)
                foreign = self.add(game.engine, self.two, seat="D", ref="their-creature")
                scenario.prepare_checkpoint(self, game, active="C")
                rows = game.packet("pilot:A", full=True)["decision"]["legal_actions"]
                offer, = [row for row in rows if row["id"] == f"activate:{source.ref}:ab2"]
                self.assertTrue(offer["mana_ability"])
                options = offer["choice_schema"]["mana_output"]["options"]
                self.assertCountEqual([{symbol: 1} for symbol in "WUBRG"], [row["value"] for row in options])
                command = {"action_id": offer["id"], "cost_cards": [own.ref], "mana_output": {color: 1}}
                for invalid in ([], [source.ref], [foreign.ref], [own.ref, own.ref]):
                    self._deny(game, {**command, "cost_cards": invalid})
                self._deny(game, {**command, "mana_output": {"C": 1}})
                scenario.accepted_action(self, game.act, "pilot:A", command)
                self.assertEqual("graveyard", game.state.cards[own.object_id].zone)
                self.assertEqual("battlefield", game.state.cards[foreign.object_id].zone)
                self.assertTrue(game.state.cards[source.object_id].tapped)
                self.assertFalse(game.state.stack)
                self.assertEqual({color: 1}, {k: v for k, v in game.state.players["A"].mana_pool.items() if v})
                self.replay(game, load=True)

    def test_desertcopy_sorcery_window(self):
        for index, active in enumerate(("B", "A")):
            with self.subTest(active=active):
                game, source = self._quarry_game(707520 + index)
                model = self.add(game.engine, self.two, zone="graveyard")
                spell = self.add(game.engine, "Unsummon", zone="hand")
                body = self.add(game.engine, "Grizzly Bears")
                scenario.prepare_checkpoint(self, game, active=active, mana={"C": 4, "U": 1})
                if active == "A":
                    self.assertEqual(1, len(self._offers(game, source)))
                    self.cast_for(game, "A", spell, [body.ref])
                    self.assertTrue(game.state.stack)
                self.assertEqual([], self._offers(game, source))
                self._deny(game, {"action_id": f"activate:{source.ref}:ab3", "targets": [model.ref],
                                  "cost_cards": [source.ref], "x": 2, "pay": "auto"})

    def test_desertcopy_desert_cost(self):
        game, source = self._quarry_game(707530)
        other = self.add(game.engine, self.quarry, ref="other-desert")
        land = self.add(game.engine, self.basic, ref="ordinary-land")
        foreign = self.add(game.engine, self.quarry, seat="B", ref="foreign-desert")
        model = self.add(game.engine, self.two, zone="graveyard")
        scenario.prepare_checkpoint(self, game, mana={"C": 4})
        offer, = self._offers(game, source)
        command = {"action_id": offer["id"], "targets": [model.ref], "x": 2, "pay": "auto"}
        for refs in ([], [land.ref], [foreign.ref], [source.ref, other.ref]):
            self._deny(game, {**command, "cost_cards": refs})
        self._activate(game, source, model, 2, cost_cards=[other.ref])
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[model.object_id].zone)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[model.object_id].zone)
        self.assertNotIn("copy_overrides", game.state.cards[source.object_id].annotations)
        self.replay(game, load=True)

    def test_desertcopy_exact_mana_value(self):
        game, source = self._quarry_game(707540)
        two = self.add(game.engine, self.two, zone="graveyard")
        zero = self.add(game.engine, self.zero, zone="graveyard")
        high = self.add(game.engine, self.expensive, zone="graveyard")
        land = self.add(game.engine, self.basic, zone="graveyard", ref="not-creature")
        foreign = self.add(game.engine, self.two, zone="graveyard", seat="C", ref="foreign")
        hidden = self.add(game.engine, self.two, zone="hand", seat="D", ref="private-model")
        scenario.prepare_checkpoint(self, game, mana={"C": 4})
        offer, = self._offers(game, source)
        self.assertEqual({two.ref: {"minimum": 2, "maximum": 2}, zero.ref: {"minimum": 0, "maximum": 0}},
                         offer["target_schema"]["x_bounds_by_ref"])
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(game.packet(principal, full=True)))
        for target, value in ((zero, 1), (two, 1), (high, 5), (foreign, 2), (hidden, 2), (land, 0), (two, True)):
            self._deny(game, {"action_id": offer["id"], "cost_cards": [source.ref], "x": value,
                              "targets": [target.ref], "pay": "auto"})
        self._activate(game, source, zero, 0, cost_cards=[source.ref])
        self.assertEqual(2, game.state.players["A"].mana_pool["C"])
        self.assertIsNone(self.resolve(game))
        token, = [card for card in game.state.cards.values() if card.is_token]
        data = game.engine._effective_card_data(token)
        self.assertEqual(("{X}{X}", 0, 4), (data["mana_cost"], int(data["mana_value"]), int(data["power"])))
        self.assertIn("artifact", game.engine._type_parts(data["type_line"])[0])
        self.replay(game, load=True)

    def test_desertcopy_rollback_and_replay(self):
        game, source = self._quarry_game(707550)
        model = self.add(game.engine, self.two, zone="graveyard")
        scenario.prepare_checkpoint(self, game, mana={"C": 4})
        offer, = self._offers(game, source)
        command = {"action_id": offer["id"], "cost_cards": [source.ref], "x": 2, "targets": [model.ref]}
        self._deny(game, {**command, "pay": "auto"}, "B")
        self._deny(game, {**command, "pay": "manual", "payment": {"C": 3}})
        self._activate(game, source, model, 2, cost_cards=[source.ref])
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[model.object_id].zone)
        self.assertEqual(1, sum(card.is_token for card in game.state.cards.values()))
        self.replay(game, load=True)

    def _prepare_source(self, game, source, mana):
        self.assert_closed(game, source)
        source.counters["+1/+1"] = 1
        scenario.prepare_checkpoint(self, game, mana={"C": mana})

    def test_exact_paid_named_copy_preserves_the_object_and_retains_x(self):
        game = self.session(202_300_11)
        engine = game.engine
        source = self.add(engine, self.source_name, ref="NAMED-COPY-SOURCE")
        two = self.add(engine, self.two, zone="graveyard", ref="OWN-TWO")
        zero = self.add(engine, self.zero, zone="graveyard", ref="OWN-X-ZERO")
        expensive = self.add(engine, self.expensive, zone="graveyard", ref="UNAFFORDABLE-OWN")
        foreign = self.add(engine, self.two, seat="B", zone="graveyard", ref="FOREIGN-TWO")
        land = self.add(engine, self.basic, zone="graveyard", ref="GRAVEYARD-LAND")
        hidden = self.add(engine, self.two, seat="C", zone="hand", ref="HIDDEN-OTHER")
        self._prepare_source(game, source, 3)
        offer, = self._offers(game, source)
        self.assertEqual({two.ref: {"minimum": 2, "maximum": 2},
                          zero.ref: {"minimum": 0, "maximum": 0}},
                         offer["target_schema"]["x_bounds_by_ref"])
        self.assertEqual({two.ref, zero.ref}, set(offer["target_schema"]["legal_refs"]))
        self.assertEqual((0, 2, 0), tuple(offer["choice_schema"]["x"][key]
                                       for key in ("minimum", "maximum", "default")))
        self.assertNotIn(hidden.ref, json.dumps(offer))
        before = authoritative_state_hash(game.state)
        for actor, target, amount in (("A", two, 3), ("A", two, 1), ("A", zero, 2),
                                      ("A", expensive, 5), ("A", foreign, 2), ("A", land, 0),
                                      ("A", hidden, 2), ("B", two, 2), ("A", zero, True)):
            denied = game.act("pilot:" + actor, {"action_id": offer["id"], "targets": [target.ref],
                                                   "pay": "auto", "x": amount})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(before, authoritative_state_hash(game.state))
        self._activate(game, source, two, 2)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        current_values = game.engine._effective_card_data(current)
        _, _, traits = game.engine._type_parts(current_values["type_line"])
        self.assertIn("legendary", traits)
        self.assertEqual(self.source_name, current_values["name"])
        self.assertEqual(3, game.engine._numeric_stat(current.object_id, "power"))
        self.assertEqual(1, game.state.players["A"].mana_pool.get("C", 0))
        second, = self._offers(game, current)
        self.assertTrue(second["id"].endswith(":announced-graveyard-copy"), second)
        self._activate(game, current, zero, 0)
        self.assertIsNone(self.resolve(game))
        turn = game.state.turn_sequence
        self.until(game, lambda state: state.state.turn_sequence > turn)
        current = game.state.cards[source.object_id]
        data = game.engine._effective_card_data(current)
        self.assertEqual((self.source_name, source.logical_object_id, 1),
                         (data["name"], current.logical_object_id, current.counters["+1/+1"]))
        self.assertEqual(0, float(data["mana_value"]))
        self.assertEqual(1, game.engine._numeric_stat(current.object_id, "power"))
        self.assertEqual(("graveyard", "graveyard"),
                         tuple(game.state.cards[card.object_id].zone for card in (two, zero)))
        self.replay(game, load=True)

    def test_offer_defaults_to_the_lowest_payable_mana_value(self):
        for mana in (1, 2):
            with self.subTest(mana=mana):
                game = self.session(202_300_21 + mana)
                source = self.add(game.engine, self.source_name, ref="PAYABLE-COPY-SOURCE")
                two = self.add(game.engine, self.two, zone="graveyard", ref="COPY-TWO")
                self.add(game.engine, self.expensive, zone="graveyard", ref="COPY-EXPENSIVE")
                self._prepare_source(game, source, mana)
                offers = self._offers(game, source)
                if mana == 1:
                    self.assertEqual([], offers)
                else:
                    offer, = offers
                    self.assertEqual([two.ref], offer["target_schema"]["legal_refs"])
                    self.assertEqual((2, 2, 2), tuple(offer["choice_schema"]["x"][key]
                                                   for key in ("minimum", "maximum", "default")))

    def test_target_returning_at_the_same_reference_does_not_receive_the_copy(self):
        game = self.session(202_300_33)
        source = self.add(game.engine, self.source_name, ref="STALE-COPY-SOURCE")
        target = self.add(game.engine, self.two, zone="graveyard", ref="DEPARTED-COPY-TARGET")
        self._prepare_source(game, source, 2)
        self._activate(game, source, target, 2)
        original = target.logical_object_id
        owner = ZoneTransitionOwner(game.engine)
        owner.move_card(target.object_id, "exile", reason="Remove the chosen graveyard incarnation")
        current = owner.move_card(target.object_id, "graveyard", reason="Return the same physical card")
        self.assertEqual(target.ref, current.ref)
        self.assertNotEqual(original, current.logical_object_id)
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn("copy_overrides", game.state.cards[source.object_id].annotations)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.replay(game, load=True)

    def test_pending_activation_does_not_apply_to_the_returned_source(self):
        game = self.session(202_300_43)
        source = self.add(game.engine, self.source_name, ref="DEPARTED-COPY-SOURCE")
        target = self.add(game.engine, self.two, zone="graveyard", ref="STILL-LEGAL-MODEL")
        self._prepare_source(game, source, 2)
        self._activate(game, source, target, 2)
        original = source.logical_object_id
        owner = ZoneTransitionOwner(game.engine)
        owner.move_card(source.object_id, "hand", reason="The original activated source leaves")
        current = owner.move_card(source.object_id, "battlefield", reason="The physical source returns")
        self.assertNotEqual(original, current.logical_object_id)
        self.checkpoint(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertNotIn("copy_overrides", game.state.cards[source.object_id].annotations)
        self.assertEqual(0, game.state.players["A"].mana_pool.get("C", 0))
        self.replay(game, load=True)

    def test_announced_copy_capability_and_retained_cost_fail_closed(self):
        card = self.db.lookup(self.source_name)
        def compile_card(record, registry):
            return compile_oracle_card(record, capability_registry=registry, capability_profile="commander_review")
        baseline = compile_card(card, self.registry)
        self.assertEqual("exact", baseline.status, baseline.material_residuals)
        document = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        cap = next(row for row in document["capabilities"] if row["id"] == ANNOUNCED_GRAVEYARD_COPY_CAPABILITY)
        cap.update(status="blocked", blockers=["Announced graveyard copy authority withdrawn."])
        withdrawn = CapabilityRegistry(document)
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        index = build_index(registry_value=document, declaration_source=declarations,
                            discovered_test_ids=set(discover_tests(ROOT).values()))
        withdrawn.mark_evidence_verified(validate_capability_evidence_index(index, registry=withdrawn))
        self.assertNotEqual("exact", compile_card(card, withdrawn).status)
        with patch("quorune.compiler.temporary_self_copy_templates.announced_graveyard_self_copy_template",
                   return_value=None):
            self.assertNotEqual("exact", compile_card(card, self.registry).status)
        for text in (card.oracle_text.replace("{X}:", "{X}{1}:"),
                     card.oracle_text + " Activate only as a sorcery.",
                     card.oracle_text.replace("name is " + self.source_name, "name is Another Name"),
                     card.oracle_text.replace("with mana value X", "with mana value X or less")):
            self.assertNotEqual("exact", compile_card(replace(card, oracle_text=text), self.registry).status)
        grant = GrantedActivatedAbilitySpec("ability-copy", "compiled:copy", "{X}", "Copy the named model.",
                                            schema_version=7, announced_x_symbols=1)
        self.assertEqual(grant, GrantedActivatedAbilitySpec.from_dict(grant.to_dict()))
        for changes in ({"announced_x_symbols": True}, {"announced_x_symbols": 2},
                        {"schema_version": 1}, {"cost_text": "{X}{1}"}):
            with self.assertRaises(ValueError):
                GrantedActivatedAbilitySpec.from_dict({**grant.to_dict(), **changes})


    def test_copied_activation_retains_x_when_choosing_a_new_graveyard_card(self):
        game = self.session(202_300_51)
        source = self.add(game.engine, self.source_name, ref="ABILITY-COPY-SOURCE")
        engine = self.add(game.engine, "Lithoform Engine", ref="ABILITY-COPY-ENGINE")
        first = self.add(game.engine, self.two, zone="graveyard", ref="ORIGINAL-MODEL")
        other = self.add(game.engine, self.alternate_two, zone="graveyard", ref="COPY-MODEL")
        free = self.add(game.engine, self.zero, zone="graveyard", ref="WRONG-VALUE-MODEL")
        foreign = self.add(game.engine, self.alternate_two, seat="B", zone="graveyard", ref="WRONG-OWNER-MODEL")
        self.assert_closed(game, engine)
        self._prepare_source(game, source, 4)
        original = self._activate(game, source, first, 2)
        game = self._retarget_activation_copy(game, source, engine, original, free, foreign, other)
        self.resolve_top(game)
        self.assertEqual(self.db.lookup(self.alternate_two).oracle_id,
                         game.state.cards[source.object_id].annotations["copy_overrides"][COPIABLE_ORACLE_FIELD])
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertEqual(self.db.lookup(self.two).oracle_id, current.annotations["copy_overrides"][COPIABLE_ORACLE_FIELD])
        self.assertEqual((source.logical_object_id, 0),
                         (current.logical_object_id, game.state.players["A"].mana_pool.get("C", 0)))
        self.replay(game, load=True)

    def test_desertcopy_copied_activation(self):
        game, source = self._quarry_game(707560)
        engine = self.add(game.engine, "Lithoform Engine")
        first = self.add(game.engine, self.two, zone="graveyard")
        other = self.add(game.engine, self.alternate_two, zone="graveyard")
        free = self.add(game.engine, self.zero, zone="graveyard")
        foreign = self.add(game.engine, self.two, seat="D", zone="graveyard", ref="other-owner")
        scenario.prepare_checkpoint(self, game, engine, mana={"C": 6})
        original = self._activate(game, source, first, 2, cost_cards=[source.ref])
        game = self._retarget_activation_copy(game, source, engine, original, free, foreign, other)
        self.resolve_top(game)
        self.assertEqual("exile", game.state.cards[other.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[first.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("exile", game.state.cards[first.object_id].zone)
        self.assertCountEqual([first.oracle_id, other.oracle_id],
                              [c.oracle_id for c in game.state.cards.values() if c.is_token])
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.replay(game, load=True)

    def _retarget_activation_copy(self, game, source, engine, original, free, foreign, other):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        copy_offer, = [action for action in actions if action["id"].startswith("activate:" + engine.ref + ":")
                       and original.ref in action.get("target_schema", {}).get("legal_refs", ())]
        paid = game.act("pilot:A", {"action_id": copy_offer["id"], "targets": [original.ref], "pay": "auto"})
        self.assertTrue(paid.ok, paid.summary)
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        game = self.replay(game, load=True)
        card_before = authoritative_state_hash(game.state)
        for target in (free, foreign):
            denied = game.act("pilot:A", {"action_id": "choose", "targets": [target.ref]})
            self.assertFalse(denied.ok, denied.summary)
            self.assertEqual(card_before, authoritative_state_hash(game.state))
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": "choose", "targets": [other.ref]})
        copied = game.state.stack[-1]
        self.assertEqual((2, source.object_id), (copied.x_value, copied.source_object_id))
        self.assertEqual(2, copied.context["target_schema_override"]["mana_value"])
        self.assertEqual((other.ref,), tuple(copied.targets))
        return game
