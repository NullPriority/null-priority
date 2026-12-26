"""Original spell casts, committed convoke and private ordered resolution."""

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import resolve_pinned_card_db
from fixture_db_support import attach_fixture_db_deck
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
import scenario_protocol_fixture as scenario

from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.compiler import convoke_cast_triggers as compiler
from quorune.oracle_ir import compile_oracle_card
from quorune.rules import convoke_cast_triggers as owner


class ConvokeCastTriggerTests(InheritedNativeFixture, unittest.TestCase):
    name = "Kasla, the Broken Halo"
    oid = "b2d4ce3c-00b1-4a72-b652-4c129475080f"

    @classmethod
    def setUpClass(cls):
        attach_fixture_db_deck(
            cls, resolve_pinned_card_db(), "Convoke cast observers",
            commander="Isamaru, Hound of Konda", land="Plains", land_count=30,
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _start(self, seed, *, hand=False):
        game = self.session(seed)
        source = self.add(game.engine, self.name, zone="hand" if hand else "battlefield", ref="kasla")
        self.assertEqual(self.oid, source.oracle_id)
        self.assert_closed(game, source)
        return game, source

    def _send(self, game, command, seat="A"):
        return scenario.accepted_action(self, game.act, "pilot:" + seat, command)

    def _reject(self, game, command, seat="A"):
        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _cast_command(self, game, spell, payers=(), targets=(), seat="A"):
        self.priority(game, seat)
        offer = self.action(game, seat, spell)
        self.assertEqual("cast:" + spell.ref, offer["id"])
        return {"action_id": offer["id"], "pay": "auto", "targets": list(targets),
                "convoke_cards": [c.ref for c in payers]}

    def _trigger(self, game, source, spell):
        root, trigger = game.state.stack
        self.assertEqual(spell.object_id, root.card_object_id)
        self.assertEqual(("triggered_ability", "A", source.object_id, root.ref),
                         (trigger.kind, trigger.controller, trigger.source_object_id, trigger.context["stack"]))
        self.assertEqual(1, self.trigger_count(game, source))
        self.assertFalse(trigger.targets)
        return root

    def _scry(self, game, size=2):
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
        refs = pending.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_refs"]
        self.assertEqual(size, len(refs))
        for viewer in ("pilot:B", "pilot:C", "spectator"):
            packet = game.packet(viewer, full=True)
            self.assertIsNone(packet["decision"])
            for ref in refs:
                self.assertNotIn(ref, json.dumps(packet))
        return list(refs)

    def _finish(self, game, size=2):
        refs = self._scry(game, size)
        self._send(game, {"action_id": "choose", "cards": {"top": refs, "bottom": []}})
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_kasla_cast_payments(self):
        for reduced in (False, True):
            with self.subTest(reduced=reduced):
                game, source = self._start(3015100 + reduced, hand=True)
                mana = {"C": 3, "R": 1, "W": 1, "U": 1}
                payers = []
                if reduced:
                    self.add(game.engine, "Pearl Medallion")
                    helper = self.add(game.engine, "Baleful Strix")
                    helper.acquired_control_turn_count = game.state.players["A"].turns_begun
                    payers.append(helper)
                    mana = {"C": 2, "R": 1, "W": 1}
                scenario.prepare_checkpoint(self, game, mana=mana)
                command = self._cast_command(game, source, payers)
                self._reject(game, command, "B")
                if reduced:
                    self._reject(game, {**command, "convoke_cards": [helper.ref, helper.ref]})
                self._send(game, command)
                self.assertEqual(0, self.trigger_count(game, source))
                self.assertEqual(1, len(game.state.stack))
                self.assertFalse(any(game.state.players["A"].mana_pool.values()))
                if reduced:
                    self.assertTrue(game.state.cards[helper.object_id].tapped)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                self.replay(game, load=True)

    def test_kasla_combat_keywords(self):
        game, source = self._start(3015110, hand=True)
        ground = self.add(game.engine, "Grizzly Bears", seat="B")
        reach = self.add(game.engine, "Giant Spider", seat="B")
        target = self.add(game.engine, "Ornithopter")
        instant = self.add(game.engine, "Clever Concealment", zone="hand")
        for index in range(3):
            self.add(game.engine, "Plains", ref=f"combat-land-{index}")
        scenario.prepare_checkpoint(self, game, instant, mana={"C": 3, "R": 1, "U": 1, "W": 1})
        self._send(game, {**self._cast_command(game, source), "pay": "manual",
                          "payment": {"C": 3, "R": 1, "U": 1, "W": 1}})
        self.assertIsNone(self.resolve(game))
        self.attack(game, [(source, "B")])
        self.assertFalse(game.state.cards[source.object_id].tapped)
        self._send(game, self._cast_command(game, instant, [source], [target.ref]))
        self._trigger(game, source, instant)
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.assertIn(source.object_id, game.state.combat.attackers)
        self._finish(game)
        self.assertTrue(game.state.cards[target.object_id].phased_out)
        self.until(game, lambda g: g.state.pending_decision.kind == "combat.blockers")
        # With only a ground creature, no legal block exists and the step auto-passes.
        legal = game.packet("pilot:B", full=True)["decision"]["ctx"]["legal_blocks"]
        self.assertIn(source.ref, legal[reach.ref])
        self.assertNotIn(source.ref, legal.get(ground.ref, ()))
        self._reject(game, {"action_id": "block", "blocks": {ground.ref: source.ref}}, "B")
        before = game.state.players["B"].life
        self._send(game, {"action_id": "block", "blocks": {}}, "B")
        self.until(game, lambda g: g.state.players["B"].life != before)
        self.assertEqual(before - 5, game.state.players["B"].life)
        self.replay(game, load=True)

    def test_kasla_zero_and_paid_convokers(self):
        # Mana alone and real convoke produce the same one cast occurrence.
        for index, payment in enumerate(("mana", "tap", "alternative", "grant-mana", "grant-tap")):
            with self.subTest(payment=payment):
                game, source = self._start(3015120 + index)
                helper = self.add(game.engine, "Ornithopter")
                if payment.startswith("grant"):
                    self.assert_closed(game, self.add(game.engine, "Chief Engineer"))
                    spell = self.add(game.engine, "Sol Ring", zone="hand")
                    mana = {} if payment == "grant-tap" else {"C": 1}
                    targets = []
                else:
                    spell = self.add(game.engine, "Clever Concealment", zone="hand")
                    targets = [helper.ref]
                    mana = {"C": 1 if payment == "tap" else 2, "W": 2}
                    if payment == "alternative":
                        self.assert_closed(game, self.add(game.engine, "Omniscience"))
                        mana = {}
                scenario.prepare_checkpoint(self, game, spell, mana=mana)
                tapped = payment in {"tap", "grant-tap"}
                command = self._cast_command(game, spell, [helper] if tapped else [], targets)
                if payment == "alternative":
                    offer = self.action(game, "A", spell)
                    option, = [o for o in offer["cost_options"] if o["id"].startswith("battlefield-alternative:")]
                    command.update({"cost_option": option["id"], "from": "hand"})
                self._send(game, command)
                self.assertEqual(tapped, game.state.cards[helper.object_id].tapped)
                self._trigger(game, source, spell)
                self._finish(game)

    def test_kasla_other_identity_and_copies(self):
        game, source = self._start(3015130)
        other = self.add(game.engine, self.name, zone="hand", ref="second-kasla")
        counter = self.add(game.engine, "Counterspell", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update(U=2)
        scenario.prepare_checkpoint(self, game, other, counter, mana={"C": 3, "R": 1, "U": 1, "W": 1})
        self._send(game, self._cast_command(game, other))
        original = self._trigger(game, source, other)
        self.cast_for(game, "B", counter, [original.ref])
        self._finish(game)
        self.assertEqual("graveyard", game.state.cards[other.object_id].zone)
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)

        from quorune.rules.variant_spec import Variant, VariantSpec

        game, source = self._start(3015132)
        order = tuple(game.state.turn_order)
        variant = VariantSpec.resolve(Variant.ALTERNATING_TEAMS, order,
                                      teams=("blue", "red", "blue", "red"), radius=None)
        roster = variant.turn_start(order)
        self.assertEqual({"B", "D"}, set(roster.opponents("A")))
        game.state.config.multiplayer = variant
        game.state.influence_snapshot = roster.influence
        allied = self.add(game.engine, "Clever Concealment", zone="hand", seat="C")
        ally = self.add(game.engine, "Ornithopter", seat="C")
        scenario.prepare_checkpoint(self, game, allied, actor="C", active="C", mana={"C": 2, "W": 2})
        self.cast_for(game, "C", allied, [ally.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(game.state.cards[ally.object_id].phased_out)
        self.replay(game, load=True)

        # A real copy controlled by the observer's controller was never cast.
        game, source = self._start(3015131)
        original = self.add(game.engine, "Clever Concealment", zone="hand", seat="B")
        their_target = self.add(game.engine, "Ornithopter", seat="B", ref="opposing-thopter")
        our_target = self.add(game.engine, "Ornithopter")
        twin = self.add(game.engine, "Twincast", zone="hand")
        game.state.players["A"].mana_pool.update(U=2)
        scenario.prepare_checkpoint(self, game, original, twin, actor="B", active="B", mana={"W": 2, "C": 2})
        self.cast_for(game, "B", original, [their_target.ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.cast_for(game, "A", twin, [game.state.stack[0].ref])
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertEqual("semantic.choice", self.resolve(game).kind)
        self._send(game, {"action_id": "choose", "targets": [our_target.ref]})
        copied, = [item for item in game.state.stack if item.kind == "spell_copy"]
        self.assertEqual("A", copied.controller)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        for target in (their_target, our_target):
            self.assertTrue(game.state.cards[target.object_id].phased_out)
        self.replay(game, load=True)

    def test_kasla_private_scry_then_draw(self):
        for size in (1, 2):
            with self.subTest(size=size):
                game, source = self._start(3015140 + size)
                spell = self.add(game.engine, "Clever Concealment", zone="hand")
                target = self.add(game.engine, "Ornithopter")
                bounce = self.add(game.engine, "Unsummon", zone="hand", seat="B")
                game.state.players["B"].mana_pool.update(U=1)
                if size == 1:
                    for oid in tuple(game.state.players["A"].zones["library"]):
                        game.engine.move_card(oid, "exile", log=False)
                chosen = self.add(game.engine, "Mountain", zone="library", ref="second-look")
                if size == 2:
                    bottom = self.add(game.engine, "Forest", zone="library", ref="first-look")
                scenario.prepare_checkpoint(self, game, spell, bounce, mana={"C": 2, "W": 2})
                self._send(game, self._cast_command(game, spell, targets=[target.ref]))
                self._trigger(game, source, spell)
                self.cast_for(game, "B", bounce, [source.ref])
                start = game.state.event_sequence
                refs = self._scry(game, size)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertEqual("library", game.state.cards[chosen.object_id].zone)
                self.assertEqual(([bottom.ref] if size == 2 else []) + [chosen.ref], refs)
                game = self.replay(game, load=True)
                command = {"action_id": "choose", "cards": {"top": [chosen.ref], "bottom": refs[:-1]}}
                self._reject(game, command, "B")
                for bad in ([], [chosen.ref, chosen.ref], [source.ref]):
                    self._reject(game, {**command, "cards": {"top": bad, "bottom": []}})
                self._reject(game, {"action_id": "pass"})
                self._send(game, command)
                self._reject(game, command)
                self.assertIsNone(self.resolve(game))
                self.assertEqual("hand", game.state.cards[chosen.object_id].zone)
                if size == 2:
                    self.assertEqual(bottom.object_id, game.state.players["A"].zones["library"][0])
                self.assertEqual(["library.scry", "card.draw.private"], [
                    row.code for row in game.state.events if row.event_id > start
                    and row.code in {"library.scry", "card.draw.private"}
                ])
                self.assertTrue(game.state.cards[target.object_id].phased_out)
                self.replay(game, load=True)

    def test_kasla_rollback_and_neighbors(self):
        game, source = self._start(3015150, hand=True)
        bird = self.add(game.engine, "Birds of Paradise")
        bird.acquired_control_turn_count = -1
        wrong = self.add(game.engine, "Grizzly Bears")
        blue = self.add(game.engine, "Air Elemental")
        foreign = self.add(game.engine, "Air Elemental", seat="B", ref="foreign-elemental")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update(U=1)
        scenario.prepare_checkpoint(self, game, bounce, mana={"C": 1, "U": 1, "W": 1, "R": 1})
        stale = self._cast_command(game, source, [blue, wrong])
        # Four mana and one Bird cannot pay six. A mana ability and convoke
        # must not both spend that creature. The foreign creature cannot pay.
        for refs in ([bird.ref], [foreign.ref, wrong.ref], [blue.ref, blue.ref]):
            self._reject(game, {**stale, "convoke_cards": refs})
        self.cast_for(game, "B", bounce, [blue.ref])
        self.assertIsNone(self.resolve(game))
        self.priority(game, "A")
        self._reject(game, stale)
        self.assertFalse(game.state.cards[bird.object_id].tapped)
        self._send(game, self._cast_command(game, source, [bird, wrong]))
        self.assertIsNone(self.resolve(game))
        self.assertTrue(all(game.state.cards[c.object_id].tapped for c in (bird, wrong)))
        self.replay(game, load=True)

        game, source = self._start(3015151, hand=True)
        green = self.add(game.engine, "Grizzly Bears")
        scenario.prepare_checkpoint(self, game, mana={"C": 3, "R": 1, "W": 1})
        wrong_payment = {
            "action_id": "cast:" + source.ref, "pay": "auto", "convoke_cards": [green.ref],
        }
        self._reject(game, wrong_payment)
        self.assertFalse(game.state.cards[green.object_id].tapped)

        game, source = self._start(3015152)
        ring = self.add(game.engine, "Sol Ring", zone="hand")
        scenario.prepare_checkpoint(self, game, ring, mana={"C": 1})
        self.cast_for(game, "A", ring)
        self.assertEqual(0, self.trigger_count(game, source))
        self.assertIsNone(self.resolve(game))
        self.replay(game, load=True)

    def test_kasla_omit_restore(self):
        record = self.db.lookup(self.name, fuzzy=False)
        self.assertEqual(self.oid, record.oracle_id)
        self.assertEqual(7, len(self.db.rulings(record)))
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        with patch.object(compiler, "trigger_node", return_value=None) as removed:
            denied = compile_oracle_card(record, **options)
            removed.assert_called()
            self.assertNotEqual("exact", denied.status)
            self.assertEqual({3}, {r.span.line for r in denied.material_residuals})
            self.assertEqual({1, 2}, {node.span.line for node in denied.faces[0].nodes if node.exact})
        self.assertEqual("exact", compile_oracle_card(record, **options).status)

        game, source = self._start(3015160)
        program, = [p for p in game.engine.semantics.programs_for_oracle(self.oid)
                    if p.event == "spell.cast"]
        self.assertEqual(set(owner.DEPENDENCIES), set(program.capability_dependencies))
        self.assertEqual(owner.DEPENDENCIES, owner.runtime_dependencies(program))

        def bind(value):
            return bind_semantic_program_runtime(
                value, capability_registry=self.registry, profile="commander_review",
            )

        self.assertTrue(bind(program)["strict"])
        for key in owner.DEPENDENCIES:
            with self.subTest(dependency=key):
                self.assert_shared_capability_required(self.oid, key)
                remaining = [dep for dep in program.capability_dependencies if dep != key]
                changed = replace(program, capability_dependencies=remaining,
                    capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
                result = bind(changed)
                self.assertFalse(result["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + key, result["blockers"])

        caster, other, keyword = program.event_condition["all"]
        scry, draw = program.effects
        changes = [
            {"active_zone": "command"}, {"event": "spell.copy"},
            {"event_condition": {"all": [other, keyword]}},
            {"event_condition": {"all": [caster, keyword]}},
            {"event_condition": {"all": [caster, other, dict(keyword, value=["flying"])]}},
            {"event_condition": {"all": [caster, other, dict(keyword, field="convoke_cards")]}},
            {"effects": [draw, scry]}, {"effects": [scry]}, {"effects": [draw]},
            {"effects": [dict(scry, count=2.0), draw]}, {"effects": [scry, dict(draw, count=True)]},
            {"effects": [dict(scry, player="$opponent"), draw]},
            {"effects": [scry, dict(draw, private=False)]},
            {"provenance": dict(program.provenance, template_id="other-cast")},
        ]
        for change in changes:
            with self.subTest(change=change):
                self.assertFalse(bind(replace(program, **change))["strict"])
        self.assertTrue(bind(program)["strict"])
        chief = self.add(game.engine, "Chief Engineer")
        spell = self.add(game.engine, "Sol Ring", zone="hand")
        scenario.prepare_checkpoint(self, game, chief, spell, mana={"C": 1})
        restored = self.replay(game, load=True)
        with patch("quorune.semantic_runtime.spell_payment_grants.active_spell_payment_grants",
                   return_value=()) as absent:
            # The old offer included the grant. It must fail after withdrawal.
            self._reject(game, {"action_id": "cast:" + spell.ref, "targets": [], "pay": "auto", "reserve": {}})
            # Issue a fresh offer under the omitted provider with the same mana.
            # The restored branch retains the original replay checkpoint.
            scenario.prepare_checkpoint(self, game, chief, spell)
            self.assertEqual(1, game.state.players["A"].mana_pool["C"])
            self.cast_for(game, "A", spell)
            absent.assert_called()
            self.assertEqual(0, self.trigger_count(game, source))
            self.assertIsNone(self.resolve(game))
        self.cast_for(restored, "A", spell)
        self._trigger(restored, source, spell)
        self._finish(restored)
