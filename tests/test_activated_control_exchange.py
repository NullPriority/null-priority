"""Activated exchanges use the source incarnation and current controllers (CR 701.12)."""

from dataclasses import replace
import json
import unittest

from common import ROOT, packet_without_decision_capability
from inherited_composition_fixture import SelectedCatalogFixture
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler.fixed_control_templates import permanent_control_exchange_template
from quorune.control_exchange_model import PERMANENT_CONTROL_EXCHANGE_CAPABILITY
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.control_capability_shapes import permanent_control_exchange_node_capabilities
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario
from scripts.build_test_database import _card_payload

INFILTRATOR = "Phyrexian Infiltrator"
EYES = "Eyes Everywhere"
PROFILE = "commander_review"


class ActivatedControlExchangeTests(SelectedCatalogFixture, unittest.TestCase):
    def setUp(self):
        self.use_selected_catalog()

    def board(self, name, seed):
        game = self.session(seed)
        source = self.add(game.engine, name)
        game.state.config.semantic_policy = "trusted_only"
        self.assert_closed(game, source)
        programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
        self.assertTrue(programs)
        self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
        return game, source

    def offer(self, game, source):
        self.priority(game, "A")
        actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in actions if row["id"].startswith("activate:" + source.ref + ":")), None)

    def reject(self, game, command, actor="A"):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + actor, command)

    def activate(self, game, source, target, *, illegal=None):
        offer = self.offer(game, source)
        self.assertIsNotNone(offer)
        command = {"action_id": offer["id"], "targets": [target.ref], "pay": "auto"}
        self.reject(game, command, "D")
        if illegal:
            self.reject(game, {**command, "targets": [illegal.ref]})
        scenario.accepted_action(self, game.act, "pilot:A", command)
        self.assertEqual([target.ref], game.state.stack[-1].targets)
        return command

    def controllers(self, game, *cards):
        return tuple(game.state.cards[c.object_id].controller for c in cards)

    def test_complete_originals_require_distinct_target_scopes_and_exchange_authority(self):
        fixture = json.loads((ROOT / "tests/fixtures/permanent-control-exchange-cards.json").read_bytes())
        for name, oid, count, restriction in (
            (INFILTRATOR, "f444a0f8-32d8-4748-af58-51a1a8ed72b4", 2, {"types_any": ["creature"]}),
            (EYES, "7d0a1ae5-cd93-4789-9666-fc7bbbc6b613", 3, {"types_none": ["land"]}),
        ):
            with self.subTest(name=name):
                record = self.db.lookup(name, fuzzy=False)
                self.assertEqual(oid, record.oracle_id)
                printed, = (r for r in fixture["cards"] if r.get("name") == name)
                self.assertEqual(printed, _card_payload(record))
                rulings = [r for r in fixture["rulings"] if r["oracle_id"] == oid]
                self.assertEqual(count, len(rulings))
                self.assertCountEqual(rulings, [
                    dict(oracle_id=r.oracle_id, comment=r.comment, source=r.source, published_at=r.published_at)
                    for r in self.db.rulings(record)
                ])
                ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile=PROFILE)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertFalse(ir.material_residuals)
                self.assertEqual(record.oracle_text.splitlines(), [node.text for node in ir.faces[0].nodes])
                node, = (n for n in ir.faces[0].nodes if n.event == "activate")
                effect, = node.effects
                self.assertEqual(("$source.zone_object", "$target.0"), (effect["left"], effect["right"]))
                self.assertEqual({"zones": ["battlefield"], "categories": ["permanent"],
                                  "count": 1, **restriction}, node.target_schema)
                self.assertFalse(permanent_control_exchange_node_capabilities(
                    effects=({**effect, "left": "$target.1"},), target_schema=node.target_schema,
                    mechanic_ids=node.mechanics,
                ))
                game, _ = self.board(name, 70112100)
                program, = (p for p in game.engine.semantics.programs_for_oracle(oid) if p.event == "activate")
                self.assertIn(PERMANENT_CONTROL_EXCHANGE_CAPABILITY, program.capability_dependencies)
                deps = tuple(d for d in program.capability_dependencies if d != PERMANENT_CONTROL_EXCHANGE_CAPABILITY)
                altered = replace(program, coverage=(), capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
                report = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=PROFILE)
                self.assertFalse(report["strict"], report)

    def test_wrong_source_and_extra_exchange_conditions_stay_outside_the_template(self):
        for body, source_type in (
            ("Exchange control of this creature and target creature.", "artifact"),
            ("Exchange control of this enchantment and target nonland permanent.", "creature"),
            ("Exchange control of this creature and target creature an opponent controls.", "creature"),
            ("Exchange control of this enchantment and target permanent.", "enchantment"),
        ):
            with self.subTest(body=body):
                self.assertIsNone(permanent_control_exchange_template(
                    body, source_is_permanent=True, source_card_types=(source_type,),
                ))

    def test_stacked_infiltrator_exchanges_use_current_controllers_not_original_activator(self):
        game, source = self.board(INFILTRATOR, 70112101)
        own = self.add(game.engine, "Grizzly Bears")
        foreign = self.add(game.engine, "Runeclaw Bear", seat="B")
        artifact = self.add(game.engine, "Sol Ring", seat="C")
        private = self.add(game.engine, "Forest", seat="D", zone="hand", ref="private-exchange-land")
        scenario.prepare_checkpoint(self, game, mana={"C": 4, "U": 4})
        self.activate(game, source, own, illegal=artifact)
        self.activate(game, source, foreign)
        self.assertFalse(any(game.state.players["A"].mana_pool.values()))
        self.assertEqual(("A", "A", "B"), self.controllers(game, source, own, foreign))
        self.resolve_top(game)
        self.assertEqual(("B", "A", "A"), self.controllers(game, source, own, foreign))
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("A", "B", "A"), self.controllers(game, source, own, foreign))
        self.assertEqual(("A", "A", "B"), tuple(game.state.cards[c.object_id].owner for c in (source, own, foreign)))
        for seat in "ABCD":
            packet = packet_without_decision_capability(game.packet("pilot:" + seat, full=True))
            self.assertEqual(seat == "D", private.ref in json.dumps(packet))
        self.replay(game, load=True)

    def test_nonland_exchange_is_sorcery_speed_and_upkeep_scry_follows_the_new_controller(self):
        game, source = self.board(EYES, 70112102)
        target = self.add(game.engine, "Sol Ring", seat="B")
        land = self.add(game.engine, "Island", seat="B")
        scenario.prepare_checkpoint(self, game, mana={"C": 10, "U": 2})
        command = self.activate(game, source, target, illegal=land)
        self.assertEqual(6, sum(game.state.players["A"].mana_pool.values()))
        self.assertIsNone(self.offer(game, source))
        self.reject(game, command)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A"), self.controllers(game, source, target))
        self.until(game, lambda s: s.state.active_player == "B" and s.state.step == "upkeep")
        self.assertEqual(("B", "A"), self.controllers(game, source, target))
        self.scry(game, "B", bottom=True)
        self.replay(game, load=True)

    def scry(self, game, seat, *, bottom):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", [seat]), (pending.kind, pending.actors))
        schema = pending.payload_by_actor[seat]["legal_actions"][0]["choice_schema"]
        self.assertEqual("ordered_partition", schema["shape"])
        ref, = schema["legal_refs"]
        for viewer in "ABCD":
            packet = packet_without_decision_capability(game.packet("pilot:" + viewer, full=True))
            self.assertEqual(viewer == seat, ref in json.dumps(packet))
        choice = {"top": [] if bottom else [ref], "bottom": [ref] if bottom else []}
        command = {"action_id": "choose", "cards": choice}
        self.reject(game, command, "C")
        scenario.accepted_action(self, game.act, "pilot:" + seat, command)
        library = game.state.players[seat].zones["library"]
        self.assertEqual(ref, game.state.cards[library[0 if bottom else -1]].ref)

    def test_upkeep_owner_may_keep_the_card_and_cannot_activate_in_upkeep(self):
        game, source = self.board(EYES, 70112103)
        self.add(game.engine, "Grizzly Bears", seat="B")
        for index in range(6):
            self.add(game.engine, "Island", ref=f"upkeep-island-{index}")
        self.enter_owner_upkeep(game)
        self.scry(game, "A", bottom=False)
        self.assertIsNone(self.offer(game, source))
        self.replay(game, load=True)

    def test_same_controller_and_departing_source_or_target_leave_the_other_permanent_untouched(self):
        for name, mana in ((INFILTRATOR, {"C": 2, "U": 2}), (EYES, {"C": 5, "U": 1})):
            for case in ("same", "source", "target"):
                with self.subTest(name=name, case=case):
                    game, source = self.board(name, 70112104)
                    target = self.add(game.engine, "Grizzly Bears", seat="A" if case == "same" else "B")
                    bounce = self.add(game.engine, "Boomerang", seat="C", zone="hand")
                    for index in range(2):
                        self.add(game.engine, "Island", seat="C", ref=f"response-island-{index}")
                    scenario.prepare_checkpoint(self, game, bounce, mana=mana)
                    self.activate(game, source, target)
                    self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                    if case != "same":
                        leaving = source if case == "source" else target
                        self.cast(game, "C", bounce, [leaving.ref])
                        self.resolve_top(game)
                        self.assertEqual("hand", game.state.cards[leaving.object_id].zone)
                    game = self.replay(game, load=True)
                    before = tuple(game.state.continuous_effects)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(before, tuple(game.state.continuous_effects))
                    for card in (source, target):
                        current = game.state.cards[card.object_id]
                        if current.zone == "battlefield":
                            self.assertEqual(current.owner, current.controller)
                    self.replay(game, load=True)

    def test_leaving_after_resolution_does_not_return_the_other_permanent(self):
        game, source = self.board(EYES, 70112105)
        target = self.add(game.engine, "Grizzly Bears", seat="B")
        bounce = self.add(game.engine, "Boomerang", seat="C", zone="hand")
        for index in range(2):
            self.add(game.engine, "Island", seat="C", ref=f"post-exchange-island-{index}")
        scenario.prepare_checkpoint(self, game, bounce, mana={"C": 5, "U": 1})
        self.activate(game, source, target)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("B", "A"), self.controllers(game, source, target))
        self.cast(game, "C", bounce, [source.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertIn(source.object_id, game.state.players["A"].zones["hand"])
        self.assertEqual(("A",), self.controllers(game, target))
        self.replay(game, load=True)
