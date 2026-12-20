"""CR 508.3b: one direct declaration, two ordered token instructions."""
from quorune.rules.capabilities import read_capability_registry_document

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
            ROOT / "tests/fixtures/precons-wave1-cards.json",
            ROOT / "tests/fixtures/precons-finish-cards.json",
            ROOT / "tests/fixtures/precons-wave3-cards.json",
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

    def test_shallow_graves_mutation_and_withdrawal(self):
        from quorune.rules.attack_batches import attacker_offer_effects
        from quorune.rules.token_creation_capability_shapes import fixed_token_creation_node_capabilities

        def dependencies(*mechanics):
            return fixed_token_creation_node_capabilities(
                effects=attacker_offer_effects(), target_schema=None, mechanic_ids=set(mechanics))

        self.assertEqual({"token.creation.fixed_definition", "effect.choice.optional_fixed"},
                         set(dependencies("cr-111-tokens", "fixed-optional-effect-choice")))
        self.assertFalse(dependencies("cr-111-tokens"))
        self.assertFalse(dependencies("fixed-optional-effect-choice"))
        wrapper, = attacker_offer_effects()
        token, = wrapper["effects"]
        for change in ({"tapped": False}, {"controller": "$controller"}, {"quantity": True}):
            program = SimpleNamespace(
                event=DIRECT_PLAYER_ATTACK_EVENT, active_zone="battlefield",
                event_condition=direct_player_attack_condition(ATTACHED_PLAYER_ATTACK_VARIANT),
                effects=({**wrapper, "effects": [{**token, **change}]},),
                target_schema=None, cost_schema=None, handlers=(), coverage=(), capability_dependencies=(),
            )
            with self.assertRaises(ValueError):
                qualified_attack_batch_runtime_dependencies(program)
        cap = "effect.choice.optional_fixed"
        record = self.db.lookup("Curse of Shallow Graves")
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == cap)
        row.update(status="blocked", blockers=["Withhold optional choice"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status)
        self.assertTrue(any("status:" + cap + ":blocked" in b for r in denied.material_residuals for b in r.blockers))

    def test_shallow_graves_attack_choice(self):
        for index, choice in enumerate(("apply", "decline", None)):
            session = self.session(5083410 + index)
            curse = self.add(session.engine, "Curse of Shallow Graves", zone="hand")
            first, second = self.ready_attackers(session, "B", 2)
            walker = self.add(session.engine, "Jace Beleren", seat="C")
            walker.counters["loyalty"] = 3
            self.assert_closed(session, curse)
            self.prepare(session, mana={"B": 1, "C": 2})
            self.checkpoint(session)
            self.cast_for(session, "A", curse, ["C"])
            self.assertIsNone(self.resolve(session))
            self.declare(session, "B", [(first, "C" if choice else walker.ref), (second, "C" if choice else "D")])
            self.assertEqual(int(bool(choice)), self.trigger_count(session, curse))
            if choice:
                self.assertEqual(["B"], self.resolve(session).actors)
                command = {"action_id": "choose", "choice": choice}
                before = authoritative_state_hash(session.state)
                self.assertFalse(session.act("pilot:A", command).ok)
                self.assertEqual(before, authoritative_state_hash(session.state))
                self.assertTrue(session.act("pilot:B", command).ok)
            tokens = [c for c in session.state.cards.values() if c.is_token and c.zone == "battlefield"]
            self.assertEqual(int(choice == "apply"), len(tokens))
            for token in tokens:
                self.assertEqual(("B", "B", True), (token.owner, token.controller, token.tapped))
                data = session.engine._effective_card_data(token)
                self.assertIn("Zombie", data["type_line"])
                self.assertEqual(["B"], list(data["colors"]))
                self.assertEqual([2, 2], [session.engine._numeric_stat(token.object_id, k)
                                          for k in ("power", "toughness")])
                self.assertNotIn(token.object_id, session.state.combat.attackers)
            self.replay(session, load=True)

    def bounty(self, seed):
        session = self.session(seed)
        curse = self.add(session.engine, "Curse of Bounty", zone="hand")
        direct, other = self.ready_attackers(session, "B", 2)
        bounce = self.add(session.engine, "Unsummon", seat="C", zone="hand")
        self.add(session.engine, "Island", seat="C", ref="response-island")
        walker = self.add(session.engine, "Jace Beleren", seat="C")
        walker.counters["loyalty"] = 3
        artifact = self.add(session.engine, "Icy Manipulator", seat="A")
        land = self.add(session.engine, "Plains", seat="A", ref="excluded-land")
        self.assert_closed(session, curse)
        self.prepare(session, mana={"G": 1, "C": 1})
        artifact.tapped = land.tapped = True
        self.checkpoint(session)
        self.cast_for(session, "A", curse, ["C"])
        self.assertIsNone(self.resolve(session))
        return session, curse, direct, other, artifact, land, bounce, walker

    def test_mandatory_other_attackers_shape(self):
        from quorune.rules.fixed_resolution_characteristic_shapes import fixed_resolution_characteristic_set_node_capabilities
        from quorune.rules.other_attacker_power import DIRECT, DIRECT_DEPS, direct

        def required(effect, mechanics=("cr-611-continuous-effects",)):
            return fixed_resolution_characteristic_set_node_capabilities(
                effects=(effect,), target_schema=None, mechanic_ids=mechanics)

        self.assertEqual(DIRECT_DEPS, required(direct()))
        self.assertEqual((), required({**direct(), DIRECT: True}))
        self.assertEqual((), required(direct(), ()))

    def test_attached_other_attackers_opponent_bonus(self):
        cap = "continuous.resolution.fixed_characteristics_until_end_of_turn"
        record = self.db.by_oracle_id("c8decfdf-1421-4649-acde-5215e7f08bb9")
        exact = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
        self.assertEqual("exact", exact.status, exact.material_residuals)
        self.assertIn(cap, {key for face in exact.faces for node in face.nodes for key in node.capability_closure})
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == cap)
        row.update(status="blocked", blockers=["Withhold the temporary modification"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(record, capability_registry=withheld, capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status)
        self.assertTrue(any("status:" + cap + ":blocked" in b for r in denied.material_residuals for b in r.blockers))
        session = self.session(50831201)
        aura = self.add(session.engine, "Martial Impetus", zone="hand")
        source, ally, wrong, indirect, bench = self.ready_attackers(session, "B", 5)
        walker = self.add(session.engine, "Jace Beleren", seat="C")
        walker.counters["loyalty"] = 3
        self.assert_closed(session, aura)
        self.prepare(session, mana={"W": 1, "C": 2})
        self.checkpoint(session)
        self.cast_for(session, "A", aura, [source.ref])
        self.assertIsNone(self.resolve(session))
        self.declare(session, "B", [(source, "C"), (ally, "D"), (wrong, "A"), (indirect, walker.ref)])
        self.assertEqual(1, self.trigger_count(session, aura))
        with patch("_quorune_rules_native.native_contract_attacks_opponent", return_value=True):
            mutant = self.replay(session, load=True)
            self.assertIsNone(self.resolve(mutant))
            self.assertEqual(3, mutant.engine._numeric_stat(wrong.object_id, "power"))
        self.assertIsNone(self.resolve(session))
        for stat in ("power", "toughness"):
            self.assertEqual([3, 3, 2, 2, 2], [session.engine._numeric_stat(card.object_id, stat)
                                               for card in (source, ally, wrong, indirect, bench)])
        self.replay(session, load=True)

    def test_curse_untap_nonlands_and_original_opponents(self):
        session, curse, direct, other, artifact, land, _, _ = self.bounty(50830201)
        self.declare(session, "B", [(direct, "C"), (other, "C")])
        self.assertEqual(1, self.trigger_count(session, curse))
        for card in (direct, other, artifact, land):
            self.assertTrue(session.state.cards[card.object_id].tapped)
        from quorune.rules.casting import public_conditions

        with patch.object(public_conditions, "current_creature_attacking_controller", return_value=False):
            mutant = self.replay(session, load=True)
            self.assertIsNone(self.resolve(mutant))
            self.assertTrue(mutant.state.cards[direct.object_id].tapped)
        self.assertIsNone(self.resolve(session))
        for card in (direct, other, artifact):
            self.assertFalse(session.state.cards[card.object_id].tapped)
        self.assertTrue(session.state.cards[land.object_id].tapped)
        self.assertEqual({direct.object_id: "C", other.object_id: "C"}, session.state.combat.attackers)
        self.replay(session, load=True)

    def test_curse_untap_reject_wrong_attack(self):
        session, curse, direct, other, artifact, _, _, walker = self.bounty(50830202)
        self.declare(session, "B", [(direct, walker.ref), (other, "D")])
        self.assertEqual(0, self.trigger_count(session, curse))
        self.assertTrue(session.state.cards[artifact.object_id].tapped)
        self.replay(session, load=True)

    def test_curse_untap_replay(self):
        session, curse, direct, other, artifact, land, bounce, _ = self.bounty(50830203)
        self.declare(session, "B", [(direct, "C"), (other, "D")])
        self.assertEqual(1, self.trigger_count(session, curse))
        self.cast(session, "C", bounce, [direct.ref])
        self.resolve_top(session)
        session = self.replay(session, load=True)
        self.assertEqual({other.object_id: "D"}, session.state.combat.attackers)
        self.assertIsNone(self.resolve(session))
        self.assertFalse(session.state.cards[artifact.object_id].tapped)
        self.assertTrue(session.state.cards[other.object_id].tapped)
        self.assertTrue(session.state.cards[land.object_id].tapped)
        self.replay(session, load=True)

    def test_curse_untap_parity(self):
        from quorune.rules.attacking_opponent_untap import CAPABILITY, DEPENDENCIES

        text = self.db.lookup("Curse of Bounty").oracle_text.splitlines()[-1]
        self.assertIn(CAPABILITY, direct_player_attack_binding_spec(text).capabilities)
        for changed in (text.replace("nonland ", ""), text.replace("opponent", "player"),
                        text.replace("that player", "you"), text + " Draw a card."):
            self.assertIsNone(direct_player_attack_binding_spec(changed))
        for capability in (CAPABILITY, "permanent.tap_state.fixed_set"):
            self.assertIn(capability, DEPENDENCIES)
            raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
            row = next(row for row in raw["capabilities"] if row["id"] == capability)
            row.update(status="blocked", blockers=["Untap authority withheld"])
            registry = CapabilityRegistry(raw)
            registry.mark_evidence_verified(self.registry.evidence_fingerprint)
            result = compile_oracle_card(self.db.lookup("Curse of Bounty"), capability_registry=registry,
                                         capability_profile="commander_review")
            self.assertNotEqual("exact", result.status)
            self.assertIn(capability, str(result.material_residuals))

    def test_withdrawing_attacking_opponent_authority_blocks_whole_card(self):
        source = ROOT / "quorune/rules/capability-registry.json"
        raw = read_capability_registry_document(source)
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
