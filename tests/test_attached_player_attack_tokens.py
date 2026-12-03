"""CR 508.3b: one direct declaration, two ordered token instructions."""

from collections import Counter
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attack_batch_model import ATTACHED_PLAYER_ATTACK_VARIANT, DIRECT_PLAYER_ATTACK_EVENT, direct_player_attack_condition
from quorune.carddb import CardDatabase
from quorune.compiler.fixed_public_action_event_bindings import direct_player_attack_binding_spec
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attack_batches import (
    ATTACKING_OPPONENT_TOKEN_CAPABILITY, ATTACKING_OPPONENT_TOKEN_FIELD,
    attacking_opponent_token_effects, qualified_attack_batch_runtime_dependencies,
)
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class AttachedPlayerAttackTokenShapeTests(unittest.TestCase):
    def test_two_token_instructions_require_the_exact_attached_player_declaration(self):
        text = "Whenever enchanted player is attacked, create a Gold token. Each opponent attacking that player does the same."
        binding = direct_player_attack_binding_spec(text)
        self.assertEqual(ATTACHED_PLAYER_ATTACK_VARIANT, binding.variant)
        self.assertIn(ATTACKING_OPPONENT_TOKEN_CAPABILITY, binding.capabilities)
        for other in (text.replace("Gold", "Treasure"), text.replace("opponent", "player"),
                      text.replace("that player", "you"), text + " Draw a card."):
            self.assertIsNone(direct_player_attack_binding_spec(other))

        first, second = attacking_opponent_token_effects()
        exact = {
            "event": DIRECT_PLAYER_ATTACK_EVENT, "active_zone": "battlefield", "effects": (first, second),
            "event_condition": direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT),
            "target_schema": None, "cost_schema": None, "handlers": (), "coverage": (),
            "capability_dependencies": (),
        }
        self.assertIn(ATTACKING_OPPONENT_TOKEN_CAPABILITY,
                      qualified_attack_batch_runtime_dependencies(SimpleNamespace(**exact)))
        for changes in ({"event": "creature.attacks"}, {"active_zone": "hand"},
                        {"event_condition": direct_player_attack_condition("opponent_attacks_controller")},
                        {"target_schema": {"count": 1}}, {"effects": (first,)}, {"effects": (second, first)},
                        {"effects": (first, {**second, ATTACKING_OPPONENT_TOKEN_FIELD: True})},
                        {"effects": (first, {**second, "quantity": 2})}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                qualified_attack_batch_runtime_dependencies(SimpleNamespace(**{**exact, **changes}))


class AttachedPlayerAttackTokenNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "attached-player-attack-tokens.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/per-opponent-attacking-token-cards.json",
            ROOT / "tests/fixtures/additional-draw-step-cards.json",
            ROOT / "tests/fixtures/curse-of-opulence-cards.json",
            ROOT / "tests/fixtures/event-creature-controller-result-cards.json",
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Attached player attacks", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def place_curse(self, session, curse, defender):
        self.assert_closed(session, curse)
        self.prepare(session, mana={"R": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", curse, [defender])
        self.assertIsNone(self.resolve(session))
        self.assertEqual(f"player:{defender}", session.state.cards[curse.object_id].attached_to)
        self.assertIn(curse.object_id, session.state.players[defender].attachments)

    def declare(self, session, seat, assignments):
        self.until(session, lambda game: game.state.pending_decision.kind == "combat.attackers"
                   and game.state.pending_decision.actors == [seat])
        command = {"action_id": "attack", "attackers": {card.ref: target for card, target in assignments}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:D", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act(f"pilot:{seat}", command)
        self.assertTrue(result.ok, result.summary)

    def ready_attackers(self, session, seat, count):
        attackers = [self.add(session.engine, "Grizzly Bears", seat=seat, ref=f"bear-{seat}-{i}")
                     for i in range(count)]
        for card in attackers:
            card.acquired_control_turn_count = -1
        return attackers

    def activation(self, session, seat, card):
        self.priority(session, seat)
        rows = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next(row["id"] for row in rows if row["id"].startswith(f"activate:{card.ref}:"))

    def gold(self, session):
        tokens = [card for card in session.state.cards.values()
                  if card.is_token and card.zone == "battlefield" and card.printed_name == "Gold Token"]
        for card in tokens:
            values = session.engine._effective_card_data(card)
            self.assertEqual("Artifact — Gold", values["type_line"])
            self.assertFalse(values.get("colors"))
            self.assertEqual(card.owner, card.controller)
            ability, = values["activated_abilities"]
            self.assertTrue(ability["sacrifice_source"])
            self.assertFalse(ability.get("tap_source"))
        return tokens

    def test_withdrawing_attacking_opponent_authority_blocks_whole_card(self):
        source = ROOT / "quorune/rules/capability-registry.json"
        raw = json.loads(source.read_text(encoding="utf-8"))
        row = next(row for row in raw["capabilities"] if row["id"] == ATTACKING_OPPONENT_TOKEN_CAPABILITY)
        row.update(status="blocked", blockers=["Attacking-opponent creation authority withheld"])
        registry = CapabilityRegistry(raw)
        registry.mark_evidence_verified(self.registry.evidence_fingerprint)
        result = compile_oracle_card(self.db.lookup("Curse of Opulence"), capability_registry=registry,
                                     capability_profile="commander_review")
        self.assertNotEqual("exact", result.status)
        self.assertIn(ATTACKING_OPPONENT_TOKEN_CAPABILITY, str(result.material_residuals))

    def test_actual_separate_players_get_one_gold_each_after_curse_departure_and_replay(self):
        session = self.session(50830117)
        curse = self.add(session.engine, "Curse of Opulence", zone="hand")
        direct, second, other = self.ready_attackers(session, "B", 3)
        destroy = self.add(session.engine, "Disenchant", seat="D", zone="hand")
        for index in range(2):
            self.add(session.engine, "Plains", seat="D", ref=f"destroy-land-{index}")
        self.place_curse(session, curse, "C")
        self.declare(session, "B", [(direct, "C"), (second, "C"), (other, "D")])
        self.assertEqual(1, self.trigger_count(session, curse))
        self.assertFalse(self.gold(session))
        self.cast(session, "D", destroy, [curse.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[curse.object_id].zone)
        self.assertEqual(1, self.trigger_count(session, curse))
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"A": 1, "B": 1}, Counter(card.controller for card in self.gold(session)))
        self.replay(session, load=True)

    def test_actual_curse_uses_each_original_creature_entry_after_departure_and_replays(self):
        session = self.session(6030201)
        curse = self.add(session.engine, "Trespasser's Curse", zone="hand")
        cursed_maker = self.add(session.engine, "Raise the Alarm", seat="B", zone="hand", ref="curse-entry-maker-b")
        other_maker = self.add(session.engine, "Raise the Alarm", seat="C", zone="hand", ref="curse-entry-maker-c")
        destroy = self.add(session.engine, "Disenchant", seat="D", zone="hand")
        for seat in ("B", "C", "D"):
            for number in range(2):
                self.add(session.engine, "Plains", seat=seat, ref=f"curse-entry-{seat}-{number}")
        self.assert_closed(session, curse)
        self.prepare(session, mana={"B": 1, "C": 1})
        self.checkpoint(session)
        self.cast_for(session, "A", curse, ["B"])
        self.resolve_top(session)
        self.assertEqual("player:B", session.state.cards[curse.object_id].attached_to)
        life = {seat: player.life for seat, player in session.state.players.items()}

        self.cast(session, "C", other_maker, [])
        self.resolve_top(session)
        self.assertEqual(0, self.trigger_count(session, curse))
        self.cast(session, "B", cursed_maker, [])
        self.resolve_top(session)
        order = session.packet("pilot:A", full=True)["decision"]
        self.assertEqual("trigger.order", order["kind"])
        triggers = [row["id"] for row in order["ctx"]["triggers"]]
        self.assertEqual(2, len(triggers))
        command = {"action_id": "order", "triggers": triggers}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        accepted = session.act("pilot:A", command)
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertEqual(2, self.trigger_count(session, curse))
        self.cast(session, "D", destroy, [curse.ref])
        self.resolve_top(session)
        self.assertEqual("graveyard", session.state.cards[curse.object_id].zone)
        self.assertEqual(2, self.trigger_count(session, curse))
        session = self.replay(session, load=True)

        self.resolve_top(session)
        self.resolve_top(session)
        self.assertEqual(life["A"] + 2, session.state.players["A"].life)
        self.assertEqual(life["B"] - 2, session.state.players["B"].life)
        self.assertEqual(life["C"], session.state.players["C"].life)
        self.assertEqual(life["D"], session.state.players["D"].life)
        self.replay(session, load=True)

    def test_actual_controller_attack_creates_once_and_tapped_gold_pays_native_mana(self):
        session = self.session(50830118)
        curse = self.add(session.engine, "Curse of Opulence", zone="hand")
        direct, second = self.ready_attackers(session, "A", 2)
        manipulator = self.add(session.engine, "Icy Manipulator", seat="B")
        self.add(session.engine, "Plains", seat="B", ref="gold-tap-land")
        self.place_curse(session, curse, "C")
        self.declare(session, "A", [(direct, "C"), (second, "C")])
        self.assertEqual(1, self.trigger_count(session, curse))
        self.assertIsNone(self.resolve(session))
        gold, = self.gold(session)
        self.assertEqual("A", gold.controller)
        tap = self.activation(session, "B", manipulator)
        result = session.act("pilot:B", {"action_id": tap, "targets": [gold.ref], "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertTrue(session.state.cards[gold.object_id].tapped)
        command = {"action_id": self.activation(session, "A", gold), "mana_output": {"U": 1}}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertEqual(1, session.state.players["A"].mana_pool["U"])
        self.assertFalse(session.state.stack)
        self.assertEqual("outside", session.state.cards[gold.object_id].zone)
        self.replay(session, load=True)

    def test_actual_departure_rechecks_the_original_attacked_player_at_resolution(self):
        session = self.session(50830119)
        curse = self.add(session.engine, "Curse of Opulence", zone="hand")
        direct, other = self.ready_attackers(session, "B", 2)
        bounce = self.add(session.engine, "Unsummon", seat="C", zone="hand")
        self.add(session.engine, "Island", seat="C", ref="attack-response-island")
        self.place_curse(session, curse, "C")
        self.declare(session, "B", [(direct, "C"), (other, "D")])
        self.assertEqual(1, self.trigger_count(session, curse))
        self.cast(session, "C", bounce, [direct.ref])
        self.resolve_top(session)
        self.assertEqual("hand", session.state.cards[direct.object_id].zone)
        self.assertEqual({other.object_id: "D"}, session.state.combat.attackers)
        session = self.replay(session, load=True)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(["A"], [card.controller for card in self.gold(session)])
        self.replay(session, load=True)

    def test_actual_permanent_defenders_and_undeclared_attacking_entry_do_not_trigger(self):
        session = self.session(50830120)
        curse = self.add(session.engine, "Curse of Opulence", zone="hand")
        adeline = self.add(session.engine, "Adeline, Resplendent Cathar")
        walker = self.add(session.engine, "Jace Beleren", seat="C")
        walker.counters["loyalty"] = 3
        battle, = session.engine.create_token(
            "D", name="Generic Defended Siege", battle_protector="C",
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )
        attackers = self.ready_attackers(session, "A", 2)
        self.place_curse(session, curse, "C")
        self.declare(session, "A", [(attackers[0], walker.ref), (attackers[1], battle)])
        self.assertEqual(1, self.trigger_count(session, adeline))
        self.assertEqual(0, self.trigger_count(session, curse))
        while self.resolve(session) is not None:
            decision = session.packet("pilot:A", full=True)["decision"]
            schema = decision["legal_actions"][0]["choice_schema"]
            target = "C" if "C" in schema["legal_values"] else schema["legal_values"][0]
            result = session.act("pilot:A", {"action_id": "choose", "attacking": {key: target for key in schema["legal_refs"]}})
            self.assertTrue(result.ok, result.summary)
        self.assertIn("C", session.state.combat.attackers.values())
        self.assertEqual(0, self.trigger_count(session, curse))
        self.assertFalse(self.gold(session))
        self.replay(session, load=True)

    def test_qualifying_creature_that_enters_attacking_can_keep_an_existing_result(self):
        from quorune.rules.casting import public_conditions

        session = self.session(50830121)
        curse = self.add(session.engine, "Curse of Opulence", zone="hand")
        direct, = self.ready_attackers(session, "B", 1)
        bounce = self.add(session.engine, "Unsummon", seat="C", zone="hand")
        self.add(session.engine, "Island", seat="C", ref="entry-response-island")
        self.place_curse(session, curse, "C")
        self.declare(session, "B", [(direct, "C")])
        self.cast(session, "C", bounce, [direct.ref])
        self.resolve_top(session)
        self.assertFalse(session.state.combat.attackers)
        # Canonical attacking-entry owner witness. The unrecorded setup mutation is checkpointed.
        session.engine.create_token("B", name="Late attacker", attacking="C", characteristics={
            "type_line": "Token Creature — Bear", "power": "2", "toughness": "2",
        })
        self.assertEqual(1, self.trigger_count(session, curse))
        self.checkpoint(session)
        with patch.object(public_conditions, "current_creature_attacking_controller", return_value=False):
            mutant = self.replay(session, load=True)
            self.assertIsNone(self.resolve(mutant))
            self.assertEqual(["A"], [card.controller for card in self.gold(mutant)])
        self.assertIsNone(self.resolve(session))
        self.assertEqual({"A": 1, "B": 1}, Counter(card.controller for card in self.gold(session)))
        self.replay(session, load=True)

class FixedCreatureAttackedPlayerTokenNativeTests(InheritedNativeFixture, unittest.TestCase):
    capability = "token.creation.attacked_player_attacking_opponent_vanilla_creature"
    aura_name = "Bramble Beacon"
    attacker_name = "Mosspath Scout"
    hidden_name = "Unopened Charter"
    declare = AttachedPlayerAttackTokenNativeTests.declare

    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        directory = Path(cls.temporary.name)
        fixture = directory / "bramble-attack-cards.json"
        cards = (
            ("Bramble Chancellor", "Legendary Creature — Elf", "", "", {"power": "1", "toughness": "4"}),
            ("Bramble Plains", "Basic Land — Plains", "", "", {"produced_mana": ["W"]}),
            ("Bramble Island", "Basic Land — Island", "", "", {"produced_mana": ["U"]}),
            (cls.aura_name, "Enchantment — Aura", "{R}",
             "Enchant player\nWhenever enchanted player is attacked, create a 3/2 green Badger creature token. "
             "Each opponent attacking that player does the same.", {"keywords": ["Enchant"]}),
            (cls.attacker_name, "Creature — Scout", "{1}", "", {"power": "1", "toughness": "3"}),
            ("Sever the Banner", "Instant", "{W}", "Destroy target enchantment.", {}),
            ("Sound Retreat", "Instant", "{U}", "Return target creature to its owner's hand.", {}),
            ("Ivory Observer", "Legendary Planeswalker — Ivory", "{1}", "", {"loyalty": "3"}),
            (cls.hidden_name, "Artifact", "{1}", "", {}),
        )
        fixture.write_text(json.dumps({"schema_version": 1, "cards": [
            {
                "oracle_id": f"482d6fe7-00b4-4e61-902f-936b43da{number:04d}",
                "name": name, "type_line": type_line, "mana_cost": cost, "oracle_text": text,
                "cmc": int(bool(cost)), "layout": "normal", "colors": [cost[1]] if cost in {"{R}", "{U}", "{W}"} else [],
                "color_identity": ["W"], "legalities": {"commander": "legal"}, **fields,
            } for number, (name, type_line, cost, text, fields) in enumerate(cards, start=1)
        ]}), encoding="utf-8")
        database = directory / "bramble-attack.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.default_registry = load_default_capability_registry()
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        if not any(row["id"] == cls.capability for row in raw["capabilities"]):
            donor = next(row for row in raw["capabilities"] if row["id"] == ATTACKING_OPPONENT_TOKEN_CAPABILITY)
            raw["capabilities"].append({**donor, "id": cls.capability, "supported_profiles": ["commander_review"]})
        cls.registry = CapabilityRegistry(raw)
        cls.registry.mark_evidence_verified("0" * 64)
        cls.deck = DeckDefinition("Bramble realm", [
            DeckEntry("Bramble Chancellor", 1, "commander"),
            DeckEntry("Bramble Plains", 30),
        ], ["Bramble Chancellor"])

    def ready_attackers(self, game, seat, count):
        attackers = [
            self.add(game.engine, self.attacker_name, seat=seat, ref=f"bramble-{seat}-{index}")
            for index in range(count)
        ]
        for card in attackers:
            card.acquired_control_turn_count = -1
        return attackers

    def place_beacon(self, game, aura):
        self.assert_closed(game, aura)
        self.prepare(game, mana={"R": 1})
        self.checkpoint(game)
        self.cast_for(game, "A", aura, ["B"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("player:B", game.state.cards[aura.object_id].attached_to)
        self.assertIn(aura.object_id, game.state.players["B"].attachments)

    def ready_c_attack(self, game):
        from dataclasses import replace

        game.state.current_turn = replace(game.state.current_turn, player="C")
        game.state.last_normal_turn_player = "C"
        self.prepare(game, actor="C", active="C")
        self.checkpoint(game)

    def assert_result_order(self, game, order):
        tokens = [
            card for card in game.state.cards.values()
            if card.is_token and card.zone == "battlefield" and card.printed_name == "Badger Token"
        ]
        refs = {card.ref for card in tokens}
        creations = [entry for entry in game.state.events if entry.code == "token.create"
                     and refs.intersection(entry.details["objects"])]
        self.assertEqual(order, [entry.actor for entry in creations])
        self.assertEqual(Counter(order), Counter(card.controller for card in tokens))
        for card in tokens:
            data = game.engine._effective_card_data(card)
            self.assertEqual(("Creature — Badger", ["G"]), (data["type_line"], data["colors"]))
            self.assertEqual((3, 2), tuple(game.engine._numeric_stat(card.object_id, k) for k in ("power", "toughness")))
            self.assertEqual(card.owner, card.controller)
            self.assertNotIn(card.object_id, game.state.combat.attackers)

    def test_other_attacker_receives_second_token_after_aura_departure_and_replay(self):
        from quorune.rules.casting import public_conditions

        game = self.session(34245081)
        aura = self.add(game.engine, self.aura_name, zone="hand")
        both = self.ready_attackers(game, "C", 3)
        removal = self.add(game.engine, "Sever the Banner", seat="D", zone="hand")
        hidden = self.add(game.engine, self.hidden_name, seat="D", zone="hand", ref="bramble-private-charter")
        self.add(game.engine, "Bramble Plains", seat="D", ref="bramble-response-land")
        self.assert_closed(game, removal)
        self.place_beacon(game, aura)
        self.ready_c_attack(game)
        self.declare(game, "C", [(both[0], "B"), (both[1], "B"), (both[2], "D")])
        item, = [row for row in game.state.stack if row.source_object_id == aura.object_id]
        self.assertEqual(("A", "C", "B"), (item.controller, item.context["player"], item.context["defender"]))
        self.assertFalse(item.targets)
        self.assert_result_order(game, [])
        self.cast(game, "D", removal, [aura.ref])
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
        self.assertEqual(1, self.trigger_count(game, aura))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            packet = json.dumps(game.packet(viewer, full=True))
            self.assertNotIn(hidden.ref, packet)
            self.assertNotIn(hidden.printed_name, packet)

        mutant = self.replay(game, load=True)
        with patch.object(public_conditions, "current_creature_attacking_controller", return_value=False):
            self.assertIsNone(self.resolve(mutant))
        self.assert_result_order(mutant, ["A"])

        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assert_result_order(game, ["A", "C"])
        self.replay(game, load=True)

    def test_original_direct_attacker_departure_withholds_only_opponent_result(self):
        from quorune.attachments import attach_to_player

        game = self.session(34245082)
        aura = self.add(game.engine, self.aura_name)
        direct, other = self.ready_attackers(game, "C", 2)
        retreat = self.add(game.engine, "Sound Retreat", seat="B", zone="hand")
        self.assert_closed(game, retreat)
        attach_to_player(game.state.cards, game.state.players, aura, "B",
                         source_timestamp=game.engine._next_zone_timestamp())
        self.add(game.engine, "Bramble Island", seat="B", ref="bramble-retreat-land")
        self.ready_c_attack(game)
        self.declare(game, "C", [(direct, "B"), (other, "D")])
        self.assertEqual(1, self.trigger_count(game, aura))
        self.cast(game, "B", retreat, [direct.ref])
        self.resolve_top(game)
        self.assertEqual({other.object_id: "D"}, game.state.combat.attackers)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assert_result_order(game, ["A"])
        self.replay(game, load=True)

    def test_own_qualifying_attack_creates_only_one_token(self):
        game = self.session(34245083)
        aura = self.add(game.engine, self.aura_name, zone="hand")
        first, second = self.ready_attackers(game, "A", 2)
        self.place_beacon(game, aura)
        self.declare(game, "A", [(first, "B"), (second, "B")])
        self.assertEqual(1, self.trigger_count(game, aura))
        self.assertIsNone(self.resolve(game))
        self.assert_result_order(game, ["A"])
        self.replay(game, load=True)

    def test_nonmatching_defenders_and_attacking_entry_do_not_trigger(self):
        game = self.session(34245084)
        aura = self.add(game.engine, self.aura_name, zone="hand")
        first, second = self.ready_attackers(game, "A", 2)
        planeswalker = self.add(game.engine, "Ivory Observer", seat="B")
        planeswalker.counters["loyalty"] = 3
        self.place_beacon(game, aura)
        self.declare(game, "A", [(first, planeswalker.ref), (second, "C")])
        self.assertEqual(0, self.trigger_count(game, aura))
        game.engine.create_token("A", name="Late arriving Dog", attacking="B", characteristics={
            "type_line": "Token Creature — Dog", "power": "1", "toughness": "2",
        })
        self.assertIn("B", game.state.combat.attackers.values())
        self.assertEqual(0, self.trigger_count(game, aura))
        self.assert_result_order(game, [])
        self.checkpoint(game)
        self.replay(game, load=True)

    def test_default_authority_withholds_both_token_results(self):
        from dataclasses import replace

        from quorune.attachments import attach_to_player
        from quorune.card_programs.binding import bind_semantic_program_runtime

        registered_game = self.session(34245085)
        registered_aura = self.add(registered_game.engine, self.aura_name)
        trigger, = [program for program in registered_game.engine.semantics.programs_for_oracle(registered_aura.oracle_id)
                    if program.event == DIRECT_PLAYER_ATTACK_EVENT]
        self.assertTrue(bind_semantic_program_runtime(
            trigger, capability_registry=self.registry, profile="commander_review",
        )["strict"])
        first_effect, second_effect = trigger.effects
        self.assertIs(type(second_effect[ATTACKING_OPPONENT_TOKEN_FIELD]), int)
        self.assertEqual(2, second_effect[ATTACKING_OPPONENT_TOKEN_FIELD])
        invalid = (
            (first_effect, {**second_effect, ATTACKING_OPPONENT_TOKEN_FIELD: True}),
            (second_effect, first_effect),
        )
        for effects in invalid:
            candidate = bind_semantic_program_runtime(
                replace(trigger, effects=list(effects)), capability_registry=self.registry, profile="commander_review",
            )
            self.assertFalse(candidate["strict"], candidate)

        authority = self.default_registry
        raw = json.loads((ROOT / "quorune/rules/capability-registry.json").read_text(encoding="utf-8"))
        kept = [row for row in raw["capabilities"] if row["id"] != self.capability]
        if len(kept) != len(raw["capabilities"]):
            authority = CapabilityRegistry({**raw, "capabilities": kept})
            authority.mark_evidence_verified(self.default_registry.evidence_fingerprint)
        bound = bind_semantic_program_runtime(trigger, capability_registry=authority, profile="commander_review")
        self.assertFalse(bound["strict"], bound)
        self.assertIsNone(authority.capability(self.capability))
        self.assertIn("capability:closure_untrusted", bound["blockers"])

        self.registry = authority
        game = self.session(34245086)
        aura = self.add(game.engine, self.aura_name)
        first, second = self.ready_attackers(game, "C", 2)
        attach_to_player(game.state.cards, game.state.players, aura, "B",
                         source_timestamp=game.engine._next_zone_timestamp())
        self.ready_c_attack(game)
        self.declare(game, "C", [(first, "B"), (second, "B")])
        self.assertTrue(all(target == "B" for target in game.state.combat.attackers.values()))
        self.assertEqual(0, self.trigger_count(game, aura))
        self.assertIsNone(self.resolve(game))
        self.assert_result_order(game, [])
        self.replay(game, load=True)
