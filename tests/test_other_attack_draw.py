"""Committed attack counts and the resolving controller's direct-player exclusion."""

import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from dataclasses import replace
import unittest
from unittest.mock import patch

from inherited_composition_fixture import InheritedNativeFixture
from common import ROOT
from native_database_fixture import finish_native_database
from runtime_assertion_support import assert_rejected_action_preserves_state_hash
from scripts.build_test_database import build_fixture_database, export_fixture
from scripts.compact_ci_dependencies import read_card_fixture
from test_controller_creature_keyword_absence import register_card
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.attack_batches import OTHER_ATTACK_DRAW_CAPABILITY, OTHER_ATTACK_DRAW_FIELD


COMMANDO = "Firemane Commando"
AURA = "Archnemesis"


class OtherAttackDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests" / "fixtures"
        aura = folder / "attack-aura.json"
        pinned = os.environ.get("QUORUNE_PINNED_CARD_DB")
        if pinned:
            export_fixture(Path(pinned), aura, deck_paths=[], extra_names=[AURA, "Disenchant"])
        else:
            records = {"schema_version": 1, "cards": [], "rulings": []}
            for filename, name in (("pinned-ci-backfill-part-01-cards.json", AURA),
                                   ("additional-beginning-originals-cards.json", "Disenchant")):
                data = read_card_fixture(fixtures / filename)
                row, = (card for card in data["cards"] if card["name"] == name)
                records["cards"].append(row)
                records["rulings"].extend(r for r in data["rulings"] if r["oracle_id"] == row["oracle_id"])
            aura.write_text(json.dumps(records), encoding="utf-8")
        path = folder / "other-attack-draws.sqlite3"
        build_fixture_database([fixtures / "declared-attacker-controller-life-cards.json",
                                fixtures / "additional-end-step-cards.json",
                                fixtures / "other-attack-draw-cards.json", aura], path)
        finish_native_database(cls, path, deck_name="Committed attack observers", land_count=35)

    def hand(self, game, seat):
        return {game.state.cards[identifier].ref for identifier in game.state.players[seat].zones["hand"]}

    def attackers(self, game, count):
        result = [self.add(game.engine, "Grizzly Bears", ref=f"declared-bear-{i}") for i in range(count)]
        for creature in result:
            creature.acquired_control_turn_count = -1
        return result

    def start(self, game, *, mana=None):
        self.prepare(game, mana=mana or {})
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)

    def private_draw(self, game, before):
        drawn_ref, = self.hand(game, "A") - before["A"]
        for seat in "ABCD":
            self.assertEqual(seat == "A", drawn_ref in json.dumps(game.packet("pilot:" + seat, full=True)))
            if seat != "A":
                self.assertEqual(before[seat], self.hand(game, seat))

    def watch(self, game, *, seat="B", zone="battlefield"):
        observer = self.add(game.engine, COMMANDO, seat=seat, zone=zone, ref=f"observer-{seat}")
        self.assert_closed(game, observer)
        return observer

    def test_reattach_current_choice_owner(self):
        from runtime_assertion_support import assert_trigger_choice_owner

        assert_trigger_choice_owner(
            self, 'Archnemesis', 'trigger:front:n3',
            'offer_optional_effect', 'choice.effect.optional-fixed.v1',
            (
                'effect.choice.optional_fixed',
            ),
        )

    def test_attack_aura_requires_both_closed_declarations_and_exact_effect_order(self):
        card = self.db.lookup(AURA, fuzzy=False)
        self.assertEqual("c408717c-e07b-484f-9c81-5666595adf81", card.oracle_id)
        self.assertEqual([], self.db.rulings(card))
        bound, semantics = register_card(self.db, self.registry, AURA)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        triggers = [p for p in semantics.programs_for_oracle(card.oracle_id) if p.event == "combat.player_attacked"]
        self.assertEqual(2, len(triggers))
        drain, = (p for p in triggers if len(p.effects) == 3)
        move, = (p for p in triggers if len(p.effects) == 1)
        self.assertEqual(["lose_life", "draw", "life"], [e["op"] for e in drain.effects])
        self.assertIsNone(move.target_schema)
        self.assertEqual("$context.player", move.effects[0]["effects"][0]["target"])
        for mutant in (
            replace(drain, event_condition=drain.event_condition["all"][1]),
            replace(drain, effects=tuple(reversed(drain.effects))),
            replace(move, event="creature.attacks"),
            replace(move, effects=tuple(move.effects[0]["effects"])),
        ):
            result = bind_semantic_program_runtime(mutant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        for original, replacement in (("you attack enchanted player", "you attack each opponent"),
                                      ("you may attach", "you may instead attach"),
                                      ("draw a card", "draw two cards")):
            changed = replace(card, oracle_text=card.oracle_text.replace(original, replacement))
            self.assertTrue(compile_oracle_card(changed, capability_registry=self.registry,
                                              capability_profile="commander_review").material_residuals)

    def cast_attack_aura(self, game, aura, defender):
        self.assert_closed(game, aura)
        self.start(game, mana={"U": 1, "B": 1, "C": 1})
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "cast:" + aura.ref, "targets": ["A"], "pay": "auto",
        })
        self.cast_for(game, "A", aura, [defender])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("player:" + defender, game.state.cards[aura.object_id].attached_to)
        self.assertIn(aura.object_id, game.state.players[defender].attachments)

    def test_attack_enchanted_player_drains_draws_and_gains_once_for_direct_attacks(self):
        # CR 508.3, 603.2c. Two attackers and a second defender do not multiply
        # the attack on one player. Attacking that player's planeswalker is distinct.
        for i, (direct, removed) in enumerate(((True, False), (False, False), (True, True))):
            with self.subTest(direct=direct, removed=removed):
                game = self.session(508603081 + i)
                aura = self.add(game.engine, AURA, zone="hand")
                attackers = self.attackers(game, 3)
                walker = self.add(game.engine, "Jace Beleren", seat="B")
                walker.counters["loyalty"] = 3
                if removed:
                    removal = self.attack_aura_removal(game)
                self.cast_attack_aura(game, aura, "B")
                target = "B" if direct else walker.ref
                self.attack(game, list(zip(attackers, (target, target, "D"), strict=True)))
                self.assertEqual(int(direct), self.trigger_count(game, aura))
                if removed:
                    self.cast_for(game, "D", removal, [aura.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                before = {seat: self.hand(game, seat) for seat in "ABCD"}
                self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
                if direct:
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self.private_draw(game, before)
                    self.assertEqual([42, 38, 40, 40], [game.state.players[seat].life for seat in "ABCD"])
                self.replay(game, load=True)

    def test_departed_enchanted_defender_does_not_cancel_controller_draw_and_gain(self):
        game = self.session(508603086)
        aura = self.add(game.engine, AURA, zone="hand")
        attacker, = self.attackers(game, 1)
        self.cast_attack_aura(game, aura, "C")
        self.attack(game, [(attacker, "C")])
        self.assertEqual(1, self.trigger_count(game, aura))
        self.priority(game, "C")
        result = game.act("pilot:C", {"action_id": "concede", "choices": {"confirm_concede": True}})
        self.assertTrue(result.ok, result.summary)
        self.assertNotIn("C", game.engine.active_seats)
        before = self.hand(game, "A")
        self.assertIsNone(self.resolve(game))
        self.assertEqual(1, len(self.hand(game, "A") - before))
        self.assertEqual([42, 40, 40], [game.state.players[seat].life for seat in "ABD"])
        self.replay(game, load=True)

    def attack_aura_removal(self, game):
        removal = self.add(game.engine, "Disenchant", seat="D", zone="hand")
        for n in range(2):
            self.add(game.engine, "Plains", seat="D", ref=f"removal-{n}")
        self.assert_closed(game, removal)
        return removal

    def test_player_attacking_aura_controller_only_offers_original_aura_to_that_attacker(self):
        # CR 303.4 and 701.3. The attacking player isn't targeted. An absent
        # Aura cannot be moved and the decision belongs to its controller.
        for i, choice in enumerate(("apply", "decline", "removed", "planeswalker", "other")):
            with self.subTest(choice=choice):
                game = self.session(508603090 + i)
                aura = self.add(game.engine, AURA, zone="hand")
                walker = self.add(game.engine, "Jace Beleren")
                walker.counters["loyalty"] = 3
                attackers = [self.add(game.engine, "Grizzly Bears", seat="B", ref=f"foe-{j}") for j in range(2)]
                for creature in attackers:
                    creature.acquired_control_turn_count = -1
                if choice == "removed":
                    removal = self.attack_aura_removal(game)
                self.cast_attack_aura(game, aura, "C")
                self.until(game, lambda g: g.state.pending_decision.kind == "combat.attackers"
                           and g.state.pending_decision.actors == ["B"])
                target = {"planeswalker": walker.ref, "other": "C"}.get(choice, "A")
                result = game.act("pilot:B", {"action_id": "attack", "attackers": {c.ref: target for c in attackers}})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(int(target == "A"), self.trigger_count(game, aura))
                if choice == "removed":
                    self.cast_for(game, "D", removal, [aura.ref])
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("graveyard", game.state.cards[aura.object_id].zone)
                    self.assertNotIn(aura.object_id, game.state.players["C"].attachments)
                elif target == "A":
                    pending = self.resolve(game)
                    self.assertEqual(("semantic.choice", ["A"]), (pending.kind, pending.actors))
                    command = {"action_id": "choose", "choice": choice}
                    assert_rejected_action_preserves_state_hash(self, game, "pilot:B", command)
                    game = self.replay(game, load=True)
                    result = game.act("pilot:A", command)
                    self.assertTrue(result.ok, result.summary)
                if choice != "removed":
                    expected = "B" if choice == "apply" else "C"
                    self.assertEqual("player:" + expected, game.state.cards[aura.object_id].attached_to)
                    self.assertEqual([expected], [
                        seat for seat in "ABCD" if aura.object_id in game.state.players[seat].attachments
                    ])
                self.assertEqual([40] * 4, [game.state.players[seat].life for seat in "ABCD"])
                self.replay(game, load=True)

    def test_actual_own_attack_draws_once_without_the_source_attacking(self):
        game = self.session(508_603_001)
        source = self.watch(game, seat="A", zone="hand")
        attackers = self.attackers(game, 2)
        removal = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self.add(game.engine, "Island", seat="C")
        self.start(game, mana={"C": 3, "W": 1})
        self.cast(game, "A", source)
        self.assertIsNone(self.resolve(game))
        self.assertIn("flying", game.engine._combat_keywords(game.state.cards[source.object_id]))
        self.attack(game, list(zip(attackers, ("B", "D"), strict=True)))
        trigger, = game.state.stack
        self.assertEqual(("A", source.object_id), (trigger.controller, trigger.source_object_id))
        self.cast_for(game, "C", removal, [attackers[0].ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[attackers[0].object_id].zone)
        before = {seat: self.hand(game, seat) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.private_draw(game, before)
        self.replay(game, load=True)

    def test_actual_other_attack_draws_across_planeswalker_battle_and_other_player(self):
        game = self.session(508_603_011)
        observer = self.watch(game)
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        battle = self.add(game.engine, "Invasion of Zendikar", seat="C")
        battle.counters["defense"], battle.battle_protector = 3, "B"
        attackers = self.attackers(game, 3)
        self.start(game)
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        before = authoritative_state_hash(game.state)
        invalid = {"action_id": "attack", "attackers": {attackers[0].ref: "A"}}
        self.assertFalse(game.act("pilot:A", invalid).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.attack(game, list(zip(attackers, (walker.ref, battle.ref, "D"), strict=True)))
        trigger, = game.state.stack
        self.assertEqual(("B", observer.object_id), (trigger.controller, trigger.source_object_id))
        before = {seat: self.hand(game, seat) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.private_draw(game, before)
        self.replay(game, load=True)

    def direct_attack_witness(self):
        game = self.session(508_603_021)
        observer = self.watch(game)
        attackers = self.attackers(game, 3)
        removal = self.add(game.engine, "Unsummon", seat="C", zone="hand")
        self.add(game.engine, "Island", seat="C")
        self.start(game)
        self.attack(game, list(zip(attackers, ("C", "D", "B"), strict=True)))
        trigger, = game.state.stack
        self.assertEqual(("B", observer.object_id), (trigger.controller, trigger.source_object_id))
        self.cast_for(game, "C", removal, [attackers[2].ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[attackers[2].object_id].zone)
        before = self.hand(game, "A")
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, len(self.hand(game, "A") - before), "a committed direct attack vetoes the draw")
        self.replay(game, load=True)

    def test_actual_other_attack_stacks_without_drawing_when_any_attacker_attacked_observer(self):
        self.direct_attack_witness()

    def test_zero_and_single_declarations_produce_neither_draw_trigger(self):
        for count in (0, 1):
            with self.subTest(count=count):
                game = self.session(508_603_031 + count)
                own, other = self.watch(game, seat="A"), self.watch(game, seat="B")
                attackers = self.attackers(game, count)
                self.start(game)
                self.attack(game, [(attacker, "C") for attacker in attackers])
                self.assertEqual((0, 0), (self.trigger_count(game, own), self.trigger_count(game, other)))
                self.replay(game, load=True)

    def test_actual_copied_attack_trigger_uses_new_observer_and_original_attacker(self):
        game = self.session(508_603_041)
        observer = self.watch(game)
        attackers = self.attackers(game, 2)
        favor = self.add(game.engine, "Return the Favor", seat="C", zone="hand")
        removal = self.add(game.engine, "Unsummon", seat="D", zone="hand")
        self.add(game.engine, "Island", seat="D")
        for number in range(3):
            self.add(game.engine, "Mountain", seat="C", ref=f"copy-mana-{number}")
        self.assert_closed(game, favor)
        self.start(game)
        self.attack(game, list(zip(attackers, ("B", "D"), strict=True)))
        original, = game.state.stack
        self.priority(game, "C")
        result = game.act("pilot:C", {
            "action_id": "cast:" + favor.ref, "modes": ["mode_1"], "targets": [original.ref], "pay": "auto",
        })
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(game)
        copied = game.state.stack[-1]
        self.assertEqual(("C", original.ref), (copied.controller, copied.context["copied_from_stack"]))
        self.cast_for(game, "D", removal, [observer.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[observer.object_id].zone)
        before = {seat: self.hand(game, seat) for seat in "ABCD"}
        game = self.replay(game, load=True)
        self.resolve_top(game)
        self.private_draw(game, before)
        self.assertIsNone(self.resolve(game))
        self.private_draw(game, before)
        self.replay(game, load=True)

    def test_compiler_and_binder_keep_the_exact_result_and_original_occurrence(self):
        game = self.session(508_603_051)
        source = self.watch(game)
        program, = [entry for entry in game.engine.semantics.programs_for_oracle(source.oracle_id)
                    if any(OTHER_ATTACK_DRAW_FIELD in effect for effect in entry.effects)]
        self.assertIn(OTHER_ATTACK_DRAW_CAPABILITY, program.capability_dependencies)
        ir = self.db.lookup(COMMANDO)
        for oracle in (
            ir.oracle_text.replace("none of those creatures attacked you", "none of those creatures attacked a battle"),
            ir.oracle_text.replace("they draw a card if", "if"),
        ):
            self.assertTrue(compile_oracle_card(replace(ir, oracle_text=oracle),
                capability_registry=self.registry).material_residuals)
        for modified in (
            replace(program, event="creature.unblocked"),
            replace(program, coverage=(*program.coverage, "intervening_condition")),
            replace(program, effects=({"op":"draw", OTHER_ATTACK_DRAW_FIELD: True},)),
        ):
            result = bind_semantic_program_runtime(modified, capability_registry=self.registry,
                                                   profile="commander_review")
            self.assertFalse(result["strict"], result)

    def test_result_mutation_that_ignores_direct_recipient_is_killed(self):
        def always_draw(host, item, effect):
            return {"op": "draw", "player": item.context["controller"], "count": 1, "private": True}

        with patch("quorune.rules.attack_batches.bind_other_attack_draw", side_effect=always_draw):
            with self.assertRaisesRegex(AssertionError, "a committed direct attack vetoes the draw"):
                self.direct_attack_witness()
