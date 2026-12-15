"""One optional private draw for the original creature that dealt combat damage."""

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
from quorune.rules.event_optional_draw_shapes import DAMAGE_DEALER_DRAW_CAPABILITY as CAPABILITY
from scripts.build_test_database import build_fixture_database
from test_controller_creature_keyword_absence import register_card


NAME = "Edric, Spymaster of Trest"
PROFILE = "commander_review"
FIXTURES = ROOT / "tests/fixtures"


class CommittedDamageDealerOptionalDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((FIXTURES / "bound-effect-program-cards.json").read_bytes())
        base["cards"] = [row for row in base["cards"] if row["name"] == "Generic Bound Plains"]
        base["rulings"] = []
        basic = folder / "base.json"
        basic.write_text(json.dumps(base), encoding="utf-8")
        path = folder / "edric.sqlite3"
        build_fixture_database([basic, FIXTURES / "committed-damage-dealer-optional-draw-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Damage dealer draws", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    def program(self):
        record = self.db.lookup(NAME, fuzzy=False)
        result, semantics = register_card(self.db, self.registry, NAME)
        self.assertTrue(result["strict_capability_ready"], result["blockers"])
        program, = semantics.programs_for_oracle(record.oracle_id)
        return record, program

    def test_complete_original_owns_only_committed_creature_combat_damage_and_one_optional_draw(self):
        record, program = self.program()
        self.assertIn(CAPABILITY, program.capability_dependencies)
        self.assertEqual("damage.dealt", program.event)
        effect, = program.effects
        self.assertEqual(3, effect["event_optional_draw_version"])
        self.assertEqual(effect["player"], effect["drawer"])
        self.assertEqual({"kind": "damage_dealer_controller_information", "schema_version": 1}, effect["player"])
        self.assertEqual(1, effect["count"])
        self.assertIs(effect["private"], True)
        for text in (
            record.oracle_text.replace("combat damage", "damage"),
            record.oracle_text.replace("one of your opponents", "a planeswalker"),
            record.oracle_text.replace("may draw a card", "may pay 2 life. If they do, they draw a card"),
            record.oracle_text + " Invent an unsupported instruction.",
        ):
            with self.subTest(text=text):
                ir = compile_oracle_card(replace(record, oracle_text=text), capability_registry=self.registry,
                                        capability_profile=PROFILE)
                self.assertNotEqual("exact", ir.status)

    def test_raw_beneficiary_and_subscription_require_the_same_original_dealer(self):
        _, program = self.program()
        effect, = program.effects
        for changed in (
            replace(program, event="damage.dealt.self"),
            replace(program, event_condition={"field": "combat", "op": "truthy", "value": True}),
            replace(program, effects=({**effect, "player": "$controller", "drawer": "$controller"},)),
            replace(program, effects=({**effect, "count": 2},)),
        ):
            result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
            self.assertFalse(result["strict"], result)
        deps = [cap for cap in program.capability_dependencies if cap != CAPABILITY]
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile=PROFILE).to_dict())
        result = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile=PROFILE)
        self.assertFalse(result["strict"], result)
        self.assertIn("capability:undeclared_runtime_dependency:" + CAPABILITY, result["blockers"])

    def combat_scene(self, seed, victim, *, fog=False):
        game = self.session(seed)
        edric = self.add(game.engine, NAME)
        attacker = self.add(game.engine, "Grizzly Bears", seat="B")
        attacker.acquired_control_turn_count = -1
        self.add(game.engine, "Grizzly Bears", seat=victim, ref="edric-available-blocker")
        private = self.add(game.engine, "Counterspell", seat="D", zone="hand", ref="edric-unrevealed")
        control = self.add(game.engine, "Word of Seizing", seat="C", zone="hand")
        bounce = self.add(game.engine, "Boomerang", seat="D", zone="hand")
        for index in range(5):
            self.add(game.engine, "Mountain", seat="C", ref=f"edric-mountain-{index}")
        for index in range(2):
            self.add(game.engine, "Island", seat="D", ref=f"edric-island-{index}")
        if fog:
            shield = self.add(game.engine, "Fog", seat="C", zone="hand")
            self.add(game.engine, "Forest", seat="C", ref="edric-fog-forest")
            self.assert_closed(game, shield)
        self.assert_closed(game, edric)
        self.prepare(game, actor="B", active="B")
        self.checkpoint(game)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
        attack = game.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: victim}})
        self.assertTrue(attack.ok, attack.summary)
        self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
        block = game.act("pilot:" + victim, {"action_id": "block", "blocks": {}})
        self.assertTrue(block.ok, block.summary)
        if fog:
            self.cast_for(game, "C", shield)
            self.resolve_top(game)
        self.until(game, lambda s: s.state.step == "combat_damage" and
                   s.state.pending_decision.kind == "priority")
        return game, attacker, control, bounce, private

    def test_qualified_combat_damage_preserves_the_dealer_and_result_controller(self):
        for i, (name, dealer) in enumerate((
            ("Synapse Sliver", "Metallic Sliver"), ("Lyna, Veil of Vengeance", "Dauthi Horror"),
            ("Aya of Alexandria", "Memnite"), ("White Widow, Yelena Belova", "Sedge Scorpion"),
        )):
            with self.subTest(source=name):
                game = self.session(120460400+i)
                source = self.add(game.engine, name, seat="A" if not i else "B")
                self.assert_closed(game, source)
                attacker = self.add(game.engine, dealer, seat="B")
                other = self.add(game.engine, "Grizzly Bears", seat="B", ref="ordinary-dealer")
                self.add(game.engine, "Grizzly Bears", seat="A", ref="available-blocker")
                for body in (attacker, other):
                    body.acquired_control_turn_count = -1
                self.prepare(game, actor="B", active="B")
                self.checkpoint(game)
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.attackers")
                hand = {seat: len(game.state.players[seat].zones["hand"]) for seat in "ABCD"}
                attack = game.act("pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "A", other.ref: "A"}})
                self.assertTrue(attack.ok, attack.summary)
                self.until(game, lambda s: s.state.pending_decision.kind == "combat.blockers")
                block = game.act("pilot:A", {"action_id": "block", "blocks": {}})
                self.assertTrue(block.ok, block.summary)
                self.until(game, lambda s: s.state.step == "combat_damage" and s.state.pending_decision.kind == "priority")
                self.assertEqual(1, self.trigger_count(game, source))
                game = self.replay(game, load=True)
                pending = self.resolve(game)
                if not i:
                    self.assertEqual(("semantic.choice", ["B"]), (pending.kind, list(pending.actors)))
                    command = {"action_id": "choose", "choice": "draw"}
                    self.assertFalse(game.act("pilot:A", command).ok)
                    accepted = game.act("pilot:B", command)
                    self.assertTrue(accepted.ok, accepted.summary)
                    pending = self.resolve(game)
                self.assertIsNone(pending)
                for seat in hand:
                    self.assertEqual(hand[seat]+int(i in (0, 1) and seat == "B"),
                                     len(game.state.players[seat].zones["hand"]))
                if i == 2:
                    token, = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token]
                    self.assertEqual("B", token.controller)
                    self.assertIn("menace", game.engine._combat_keywords(token))
                if i == 3:
                    self.assertEqual(1, game.state.cards[attacker.object_id].counters.get("+1/+1", 0))
                    self.assertFalse(game.state.cards[other.object_id].counters)
                    self.assertFalse(game.state.cards[source.object_id].counters)
                self.replay(game, load=True)

    def test_a_counter_and_above_base_power_use_distinct_damage_facts_and_limits(self):
        for i, name in enumerate(("Phlox, Unorthodox Doctor", "Ray Fillet, Wave Warrior", "Ms. Marvel, Elastic Ally")):
            for stats in (True, False):
                with self.subTest(name=name, power_change=stats):
                    game = self.session(120460440+i*2+stats)
                    source = self.add(game.engine, name)
                    self.assert_closed(game, source)
                    attackers = [self.add(game.engine, "Grizzly Bears", ref=f"damage-body-{j}") for j in range(3)]
                    for j, body in enumerate(attackers):
                        body.acquired_control_turn_count = -1
                        if j < 2:
                            body.counters["+1/+1" if stats else "charge"] = 1
                    self.add(game.engine, "Grizzly Bears", seat="B", ref="available-blocker")
                    self.prepare(game)
                    self.checkpoint(game)
                    hand = len(game.state.players["A"].zones["hand"])
                    self.attack(game, [(a, "B") for a in attackers])
                    self.until(game, lambda s: s.state.step == "combat_damage" and
                               s.state.pending_decision.kind in ("trigger.order", "priority"))
                    expected = 2 if i < 2 else int(stats)
                    if game.state.pending_decision.kind == "trigger.order":
                        rows = game.packet("pilot:A", full=True)["decision"]["ctx"]["triggers"]
                        self.assertEqual(expected, len(rows))
                        ordered = game.act("pilot:A", {"action_id": "order", "triggers": [r["id"] for r in rows]})
                        self.assertTrue(ordered.ok, ordered.summary)
                    self.assertEqual(expected, self.trigger_count(game, source))
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual(hand + expected, len(game.state.players["A"].zones["hand"]))
                    self.replay(game, load=True)

    def test_actual_third_party_damage_uses_current_and_departure_controller(self):
        for leaves in (False, True):
            with self.subTest(leaves=leaves):
                game, attacker, control, bounce, private = self.combat_scene(120460301 + leaves, "C")
                self.assertEqual(38, game.state.players["C"].life)
                trigger, = game.state.stack
                self.assertEqual("A", trigger.controller)
                self.assertIn(CAPABILITY, game.engine.semantics.get(trigger.semantic_key).capability_dependencies)
                self.cast_for(game, "C", control, [attacker.ref])
                self.resolve_top(game)
                self.assertEqual("C", game.state.cards[attacker.object_id].controller)
                if leaves:
                    self.cast_for(game, "D", bounce, [attacker.ref])
                    self.resolve_top(game)
                    self.assertEqual("hand", game.state.cards[attacker.object_id].zone)
                pending = self.resolve(game)
                self.assertEqual(("semantic.choice", ["C"]), (pending.kind, list(pending.actors)))
                before = authoritative_state_hash(game.state)
                command = {"action_id": "choose", "choice": "draw"}
                for principal in ("pilot:A", "pilot:B", "pilot:D"):
                    self.assertFalse(game.act(principal, command).ok)
                self.assertFalse(game.act("pilot:C", {**command, "drawer": "A"}).ok)
                self.assertEqual(before, authoritative_state_hash(game.state))
                game = self.replay(game, load=True)
                hand = set(game.state.players["C"].zones["hand"])
                result = game.act("pilot:C", command)
                self.assertTrue(result.ok, result.summary)
                drawn, = set(game.state.players["C"].zones["hand"]) - hand
                ref = game.state.cards[drawn].ref
                self.assertIn(json.dumps(ref), json.dumps(game.packet("pilot:C", full=True)))
                for viewer in ("pilot:A", "pilot:B", "pilot:D", "spectator"):
                    self.assertNotIn(json.dumps(ref), json.dumps(game.packet(viewer, full=True)))
                self.assertNotIn(private.ref, json.dumps(game.packet("pilot:C", full=True)))
                self.replay(game, load=True)

    def test_actual_decline_and_damage_to_source_controller_or_prevented_damage(self):
        for victim, fog in (("A", False), ("C", True)):
            game, _, _, _, _ = self.combat_scene(120460305 + fog, victim, fog=fog)
            self.assertEqual(40 if fog else 38, game.state.players[victim].life)
            self.assertFalse(game.state.stack)
            self.replay(game, load=True)
        game, _, _, _, _ = self.combat_scene(120460307, "C")
        pending = self.resolve(game)
        self.assertEqual(("semantic.choice", ["B"]), (pending.kind, list(pending.actors)))
        hands = {seat: tuple(player.zones["hand"]) for seat, player in game.state.players.items()}
        result = game.act("pilot:B", {"action_id": "choose", "choice": "decline"})
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(hands, {seat: tuple(player.zones["hand"]) for seat, player in game.state.players.items()})
        self.replay(game, load=True)

    def test_native_dealer_draw_witness_kills_original_event_controller_mutation(self):
        from quorune import target_controller_information

        original = target_controller_information.resolve_occurrence_controller_information

        def event_controller(host, value, item, **kwargs):
            if target_controller_information.is_damage_dealer_controller_reference(value):
                return item.context["source_controller"]
            return original(host, value, item, **kwargs)

        with patch.object(target_controller_information, "resolve_occurrence_controller_information",
                          side_effect=event_controller):
            witness = self.defaultTestResult()
            case = type(self)("test_actual_third_party_damage_uses_current_and_departure_controller")
            case.run(witness)
        self.assertFalse(witness.errors, witness.errors)
        self.assertEqual(2, len(witness.failures))
        for _, explanation in witness.failures:
            self.assertIn("('semantic.choice', ['B'])", explanation)


class CommittedNoncombatOpponentPrivateDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from scripts.compact_ci_dependencies import read_card_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        original = FIXTURES / "bound-effect-program-cards.json"
        base = read_card_fixture(original)
        body = next(row for row in base["cards"] if row["name"] == "Generic Bound Body")
        spell = {**body, "type_line": "Instant", "mana_cost": "{0}", "cmc": 0, "power": None, "toughness": None}
        cards = [
            {**body, "oracle_id": "00000000-0000-4000-8000-000000012370", "name": "Quillside Broker",
             "oracle_text": "Whenever a source you control deals noncombat damage to an opponent, draw that many cards."},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012371", "name": "Lowbank Spark",
             "oracle_text": "Lowbank Spark deals 3 damage to any target."},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012372", "name": "Screen the Lantern",
             "oracle_text": "Prevent the next 1 damage that would be dealt to you this turn."},
            {**spell, "oracle_id": "00000000-0000-4000-8000-000000012373", "name": "Unpaid Passage",
             "oracle_text": "Target player loses 2 life."},
        ]
        fixture = folder / "noncombat-opponent-draw-original.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        path = folder / "noncombat-opponent-draw.sqlite3"
        build_fixture_database([original, fixture], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Committed noncombat draw", [DeckEntry("Generic Bound Commander", 1, "commander"),
                                  DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _partial_prevention(self):
        game = self.session(123701)
        game.state.config.semantic_policy = "trusted_only"
        observer = self.add(game.engine, "Quillside Broker")
        own_hit = self.add(game.engine, "Lowbank Spark", zone="hand", ref="own-noncombat-hit")
        foreign_hit = self.add(game.engine, "Lowbank Spark", seat="C", zone="hand", ref="other-noncombat-hit")
        veil = self.add(game.engine, "Screen the Lantern", seat="B", zone="hand")
        loss = self.add(game.engine, "Unpaid Passage", zone="hand")
        for card in (observer, own_hit, veil, loss):
            self.assert_closed(game, card)
        self.prepare(game)
        self.checkpoint(game)
        self.cast_for(game, "C", foreign_hit, ["B"])
        self.resolve(game)
        self.assertEqual(0, self.trigger_count(game, observer))
        self.cast_for(game, "A", loss, ["B"])
        self.resolve(game)
        self.assertEqual(0, self.trigger_count(game, observer))
        self.cast_for(game, "B", veil)
        self.resolve_top(game)
        before_life = game.state.players["B"].life
        self.cast_for(game, "A", own_hit, ["B"])
        self.resolve_top(game)
        self.assertEqual(before_life - 2, game.state.players["B"].life)
        trigger, = [item for item in game.state.stack if item.source_object_id == observer.object_id]
        self.assertEqual(("B", 2, False), (trigger.context["target"], trigger.context["amount"], trigger.context["combat"]))
        game = self.replay(game, load=True)
        before = set(game.state.players["A"].zones["hand"])
        self.resolve_top(game)
        drawn = set(game.state.players["A"].zones["hand"]) - before
        self.assertEqual(2, len(drawn), "Draw the actual post-prevention damage amount")
        view = json.dumps(game.packet("pilot:D", full=True))
        self.assertTrue(all(game.state.cards[card].ref not in view for card in drawn))
        self.replay(game, load=True)

    def test_noncombat_draw_is_bound_to_actual_amount_and_original_source(self):
        self._partial_prevention()

    def test_combat_damage_does_not_create_the_noncombat_observer(self):
        game = self.session(123702)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Quillside Broker")
        attacker = self.add(game.engine, "Generic Bound Body", ref="combat-counterexample")
        attacker.acquired_control_turn_count = -1
        self.assert_closed(game, source)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, [(attacker, "B")])
        self.until(game, lambda current: current.state.step == "end_combat")
        self.assertEqual(38, game.state.players["B"].life)
        self.assertEqual(0, self.trigger_count(game, source))
        self.replay(game, load=True)

    def test_adding_prevented_damage_back_mutation_is_killed(self):
        from quorune.native_rules import native

        self._partial_prevention()
        original = native.committed_noncombat_opponent_damage_amount
        with patch.object(native, "committed_noncombat_opponent_damage_amount", side_effect=lambda item: original(item) + 1):
            with self.assertRaisesRegex(AssertionError, "Draw the actual post-prevention damage amount"):
                self._partial_prevention()
