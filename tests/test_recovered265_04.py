"""CR 210, 300, 302, 304 and 310 boundaries through the live engine."""

from __future__ import annotations

import json
from pathlib import Path
from dataclasses import replace
import unittest
from unittest.mock import patch

from quorune.damage import apply_damage_results_to_permanent
from quorune.characteristic_evaluation import type_parts
from quorune.cast_timing import CastTimingPermission, cast_timing_is_legal, type_line_has_card_type
from quorune.entry_counter_model import EntryCounterError
from quorune.entry_counters import (
    battle_protector_plan,
    prospective_battle_entry_protector,
    validate_battle_entry_protector,
)
from quorune.errors import GameRuleError
from quorune.model import DecisionGroup, StackItem
from quorune.projection import StateProjector
from quorune.state_based_execution import permanent_sba_snapshots, prepare_state_based_pass
from quorune.counter_placement import place_counters_on_refs
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.abilities import parse_activated_abilities
from common import (
    assert_fixture_replays, change_permanent_counter, find_fixture_card,
    keep_all, load_assets, make_session,
)
from quorune.object_query import exact_numeric_characteristic
from priority_counter_fixture import isolated_counter
import test_state_based_actions as sba


class BattleTypeBoundaries(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()
        cls.prepared_rules_by_players = {}
        cls.addClassCleanup(cls.db.close)

    make_engine = sba.StateBasedActionEngineTests.make_engine
    card = staticmethod(sba.StateBasedActionEngineTests.card)

    def siege(self, engine, protector="B"):
        ref = engine.create_token(
            "A", name="Border Siege", battle_protector=protector,
            characteristics={"type_line": "Token Battle — Siege", "defense": "3"},
        )[0]
        return self.card(engine, ref)

    def soldier(self, engine, seat, *, haste=False):
        ref = engine.create_token(
            seat, name=f"Guard {seat}",
            characteristics={
                "type_line": "Token Creature — Human Soldier",
                "power": "2", "toughness": "3", "keywords": ["Haste"] if haste else [],
            },
        )[0]
        return self.card(engine, ref)

    def test_protector_candidates_agree_across_entry_paths(self):
        seats = ("C", "A", "D", "B")
        for line, expected in (
            ("Battle", ("A",)),
            ("Battle Creature — Human Soldier", ("A",)),
            ("Battle Creature — Siege Soldier", ("C", "D", "B")),
            ("Battle — Siege", ("C", "D", "B")),
            ("Creature — Soldier", None),
        ):
            with self.subTest(line=line):
                types, subtypes, _ = type_parts(line)
                plan = battle_protector_plan(
                    card_types=types, subtypes=subtypes, controller="A",
                    protector=None, active_seats=seats, entry=True,
                )
                action = "skip" if expected is None else "automatic" if expected == ("A",) else "choose"
                self.assertEqual((action, expected or ()), (plan.action, plan.candidates))
                for seat in (*seats, "absent", None):
                    args = dict(controller="A", supplied_protector=seat, active_seats=seats)
                    direct = dict(card_types=tuple(types), subtypes=tuple(subtypes), **args)
                    prospective = dict(
                        entry_characteristics={"type_line": line}, error_type=GameRuleError, **args,
                    )
                    self.assertIsNone(prospective_battle_entry_protector(
                        destination="exile", **prospective,
                    ))
                    if expected == ("C", "D", "B") and seat not in expected:
                        with self.assertRaises(EntryCounterError):
                            validate_battle_entry_protector(**direct)
                        with self.assertRaises(GameRuleError):
                            prospective_battle_entry_protector(destination="battlefield", **prospective)
                        continue
                    answer = None if expected is None else "A" if expected == ("A",) else seat
                    self.assertEqual(answer, validate_battle_entry_protector(**direct))
                    self.assertEqual(answer, prospective_battle_entry_protector(
                        destination="battlefield", **prospective,
                    ))
        for line in ("Battle — Human", "Battle — Siege Uncompiled", "Battle Creature — Uncompiled"):
            with self.subTest(line=line), self.assertRaisesRegex(GameRuleError, "not compiled"):
                prospective_battle_entry_protector(
                    destination="battlefield", entry_characteristics={"type_line": line},
                    controller="A", supplied_protector="B", active_seats=seats, error_type=GameRuleError,
                )

    def test_stale_protector_repair_cannot_overwrite_changed_battle(self):
        engine = self.make_engine(310091)
        battle = self.siege(engine)
        engine.state.players["B"].in_game = False
        self.assertEqual("waiting", engine._repair_battle_protectors())
        decision = engine.state.pending_decision
        self.assertEqual(["C", "D"], decision.payload_by_actor["A"]["protectors"])
        decision.responses["A"] = {"protector": "C"}
        battle.phased_out = True
        with self.assertRaisesRegex(GameRuleError, "candidates changed"):
            engine._complete_battle_protector_choice(decision)
        self.assertEqual("B", battle.battle_protector)
        battle.phased_out = False
        for line in ("Creature — Soldier", "Battle", "Battle Creature — Human"):
            battle.annotations["copy_overrides"] = {
                "name": "New form", "type_line": line, "power": "2", "toughness": "2", "defense": "3",
            }
            with self.subTest(line=line), self.assertRaisesRegex(GameRuleError, "candidates changed"):
                engine._complete_battle_protector_choice(decision)
            self.assertEqual("B", battle.battle_protector)
        battle.annotations.pop("copy_overrides")
        battle.battle_protector = "D"
        with self.assertRaisesRegex(GameRuleError, "candidates changed"):
            engine._complete_battle_protector_choice(decision)
        self.assertEqual("D", battle.battle_protector)
        battle.battle_protector = "B"
        engine.state.pending_decision = None
        engine._complete_battle_protector_choice(decision)
        self.assertEqual("C", battle.battle_protector)
        for principal in ("pilot:A", "pilot:C", "pilot:D"):
            view = StateProjector(self.db, engine.state)._obj(battle, principal)
            self.assertEqual("C", view["protect"])
            self.assertNotIn("object_id", view)
            self.assertNotIn("logical_object_id", view)
        self.assertIsNone(engine._repair_battle_protectors())

    def test_copy_reclassifies_zero_defense_while_trigger_stays_on_stack(self):
        engine = self.make_engine(310078)
        battle = self.siege(engine)
        item = StackItem(
            stack_id="source-trigger", ref="S-pending", kind="triggered_ability",
            controller="A", label="Pending", source_object_id=battle.object_id,
            visibility=list(engine.active_seats),
            context={"source_logical_object_id": battle.logical_object_id},
        )
        engine.state.stack.append(item)
        battle.counters.pop("defense")
        for line, dies in (
            ("Battle — Siege", False), ("Battle", True), ("Battle — Siege", False),
        ):
            battle.annotations["copy_overrides"] = {
                "name": "Copied permanent", "type_line": line, "defense": "5",
            }
            with self.subTest(line=line):
                batch, _ = prepare_state_based_pass(engine)
                self.assertEqual(dies, battle.object_id in batch.put_in_graveyard)
                self.assertEqual("B", battle.battle_protector)
                self.assertEqual([item], engine.state.stack)
        engine.state.stack.clear()
        batch, _ = prepare_state_based_pass(engine)
        self.assertIn(battle.object_id, batch.put_in_graveyard)

    @staticmethod
    def declaration(seat, kind, action, payload):
        return DecisionGroup(
            decision_id=f"{kind}-{seat}", kind=f"combat.{kind}", role="pilot",
            actors=[seat], allowed_actions=[action], responses={seat: payload},
        )

    def test_other_player_attacks_but_only_protector_blocks(self):
        engine = self.make_engine(310095)
        battle = self.siege(engine)
        guard = self.soldier(engine, "B")
        outsider = self.soldier(engine, "D")
        attacker = self.soldier(engine, "C", haste=True)
        sick = self.soldier(engine, "C")
        for seat in engine.active_seats:
            visible = {row["id"] for row in engine._attackable_battles(seat)}
            self.assertEqual(seat != "B", battle.ref in visible)
        engine.state.active_player = "C"
        engine.state.phase, engine.state.step = "combat", "declare_attackers"
        with self.assertRaises(GameRuleError):
            engine._complete_attackers(self.declaration(
                "C", "attackers", "attack", {"attackers": {sick.ref: battle.ref}},
            ))
        self.assertFalse(engine.state.combat.attackers)
        self.assertFalse(sick.tapped)
        engine._complete_attackers(self.declaration(
            "C", "attackers", "attack", {"attackers": {attacker.ref: battle.ref}},
        ))
        self.assertEqual(battle.ref, attacker.attacking)
        self.assertEqual("B", engine._defending_player_for_attack_target(battle.ref))
        self.assertEqual("B", engine._defending_player_for_attacker(attacker.object_id, battle.ref))
        self.assertEqual("A", engine._defending_player_for_attack_target("A"))
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._issue_next_blocker()
        self.assertEqual(["B"], engine.state.pending_decision.actors)
        legal = engine.state.pending_decision.payload_by_actor["B"]["legal_blocks"]
        self.assertEqual([attacker.ref], legal[guard.ref])
        self.assertNotIn(outsider.ref, legal)
        with self.assertRaises(GameRuleError):
            engine._complete_blockers(self.declaration(
                "B", "blockers", "block", {"blocks": {outsider.ref: attacker.ref}},
            ))
        self.assertFalse(engine.state.combat.blockers)
        with self.assertRaisesRegex(GameRuleError, "is not attacking D"):
            engine._complete_blockers(self.declaration(
                "D", "blockers", "block", {"blocks": {outsider.ref: attacker.ref}},
            ))
        self.assertFalse(engine.state.combat.blockers)
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine._complete_blockers(self.declaration(
            "B", "blockers", "block", {"blocks": {guard.ref: attacker.ref}},
        ))
        self.assertEqual([guard.object_id], engine.state.combat.blockers[attacker.object_id])

    def test_card_type_heading_and_parent_boundaries(self):
        root = Path(__file__).resolve().parents[1]
        rows = json.loads((root / "rules/rule-index.json").read_text(encoding="utf-8"))["rules"]
        for section, title, digest, descendants in (
            ("300", "General", "c910d474dcd724bff83ddedeb06bf1eceaf9fb3af7c76bb282be057f36e6dffa",
             {"300.1", "300.2", "300.2a", "300.2b"}),
            ("302", "Creatures", "9915bdfb4d7cc4fc2e2c3ebabf96bafb813e086785aa9245f694527cfabd3bc1",
             {"302.1", "302.2", "302.3", "302.4", "302.4a", "302.4b", "302.4c", "302.5", "302.6", "302.7"}),
            ("304", "Instants", "04ea9fee25ac1478818f65e435623c457555b3eaac5b774228530738ff152cbb",
             {"304.1", "304.2", "304.3", "304.4", "304.5"}),
        ):
            with self.subTest(section=section):
                heading, = (row for row in rows if row["rule_id"] == section)
                self.assertEqual(title, heading["heading"])
                self.assertEqual(digest, heading["text_sha256"])
                self.assertEqual(
                    "524f5195a1e5f54bb13c735edf399ac717a4458e2713f398d1a3e6877186b829",
                    heading["source_sha256"],
                )
                self.assertIsNone(heading["parent_rule_id"])
                nested = [row for row in rows if row["rule_id"].startswith(section + ".")]
                self.assertCountEqual(descendants, [row["rule_id"] for row in nested])
                for row in nested:
                    identifier = row["rule_id"]
                    parent = identifier[:-1] if identifier[-1].isalpha() else section
                    self.assertEqual(parent, row["parent_rule_id"])
                    self.assertEqual(heading["source_sha256"], row["source_sha256"])

    def test_all_card_types_are_distinct_from_supertypes_and_subtypes(self):
        names = (
            "artifact battle conspiracy creature dungeon enchantment instant kindred land "
            "phenomenon plane planeswalker scheme sorcery vanguard"
        ).split()
        for name in names:
            with self.subTest(name=name):
                types, _, _ = type_parts(name.title())
                self.assertEqual({name}, types)
        self.assertEqual(
            ({"artifact", "creature"}, {"human", "soldier"}, {"legendary"}),
            type_parts("Legendary Artifact Creature — Human Soldier"),
        )
        self.assertEqual(
            ({"creature"}, {"time lord", "doctor"}, set()),
            type_parts("Creature — Time Lord Doctor"),
        )
        for spell in ("Instant", "Sorcery"):
            types, subtypes, supertypes = type_parts(f"{spell} — Arcane Trap")
            self.assertEqual({spell.casefold()}, types)
            self.assertEqual({"arcane", "trap"}, subtypes)
            self.assertFalse(supertypes)
        self.assertEqual((set(), {"instant"}, set()), type_parts("Unknown — Instant"))

    def test_artifact_land_is_played_without_cast_or_stack(self):
        engine = self.make_engine(300021)
        state = engine.state
        land = find_fixture_card(engine, "A", "Great Furnace")
        engine.move_card(land.object_id, "hand", log=False)
        state.active_player = state.priority_player = "A"
        state.phase, state.step, state.phase_index = "precombat_main", "main", 3
        self.assertEqual({"artifact", "land"}, engine._effective_type_parts(land)[0])
        action = {"card": land.ref, "from": "hand"}
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "land card cannot be cast"):
            engine._cast("A", action)
        self.assertEqual(before, authoritative_state_hash(state))
        engine._play_land("A", action)
        self.assertEqual("battlefield", land.zone)
        self.assertFalse(state.stack)
        self.assertEqual({"artifact", "land"}, engine._effective_type_parts(land)[0])

    def test_creature_cast_requires_active_main_empty_stack_and_priority(self):
        engine = self.make_engine(302012)
        state = engine.state
        creature = find_fixture_card(engine, "B", "Birds of Paradise")
        engine.move_card(creature.object_id, "hand", log=False)
        state.players["B"].mana_pool["G"] = 1
        action = {"card": creature.ref, "from": "hand", "pay": "manual", "payment": {"G": 1}}
        lower = StackItem(
            stack_id="lower", ref="S-lower", kind="triggered_ability", controller="A",
            label="Earlier ability", visibility=list(engine.active_seats),
        )
        for active, priority, phase, step, occupied in (
            ("B", "A", "precombat_main", "main", False),
            ("A", "B", "precombat_main", "main", False),
            ("B", "B", "beginning", "upkeep", False),
            ("B", "B", "precombat_main", "main", True),
        ):
            with self.subTest(active=active, priority=priority, phase=phase, occupied=occupied):
                state.active_player, state.priority_player = active, priority
                state.phase, state.step = phase, step
                if occupied:
                    state.stack.append(lower)
                before = authoritative_state_hash(state)
                with self.assertRaises(GameRuleError):
                    engine._cast("B", action)
                self.assertEqual(before, authoritative_state_hash(state))
                if occupied:
                    self.assertIs(lower, state.stack.pop())
        state.phase_index = 3
        engine._cast("B", action)
        self.assertEqual("stack", creature.zone)
        spell, = state.stack
        self.assertEqual(("B", creature.object_id), (spell.controller, spell.card_object_id))
        engine._prepare_stack_resolution()
        self.assertEqual(("battlefield", "B"), (creature.zone, creature.controller))
        self.assertIn(creature.object_id, state.players["B"].zones["battlefield"])
        self.assertNotIn(creature.object_id, state.players["A"].zones["battlefield"])

    def test_power_and_lethal_damage_follow_current_characteristics(self):
        engine = self.make_engine(302047)
        creature = self.soldier(engine, "A", haste=True)
        state = engine.state
        state.active_player = "A"
        state.combat.attackers[creature.object_id] = "B"
        creature.attacking = "B"
        def stats():
            return tuple(engine._numeric_stat(creature.object_id, field) for field in ("power", "toughness"))

        self.assertEqual((2, 3), stats())
        place_counters_on_refs(
            engine, actor="A", object_refs=[creature.ref], counter_name="+1/+1", amount=1,
            reason="CR 302.4c current characteristics",
        )
        self.assertEqual((3, 4), stats())
        life = state.players["B"].life
        engine._begin_combat_damage()
        self.assertEqual(life - 3, state.players["B"].life)
        apply_damage_results_to_permanent(engine, creature, 3)
        self.assertEqual(3, creature.marked_damage)
        engine._stabilize()
        self.assertEqual("battlefield", creature.zone)
        apply_damage_results_to_permanent(engine, creature, 1)
        self.assertEqual(4, creature.marked_damage)
        self.assertEqual("battlefield", creature.zone)
        engine._stabilize()
        self.assertEqual("outside", creature.zone)

    def test_instant_cannot_move_to_battlefield_but_creature_can(self):
        fixture = isolated_counter(self)
        engine = fixture.session(304044, players=2).engine
        instant = fixture.card(engine, "A", "Counterspell")
        creature = fixture.card(engine, "B", "Birds of Paradise")
        for zone in ("hand", "graveyard", "exile"):
            with self.subTest(zone=zone):
                engine.move_card(instant.object_id, zone, log=False)
                identity = instant.logical_object_id
                zone_order = list(engine.state.players["A"].zones[zone])
                engine.move_card(instant.object_id, "battlefield", controller="B", log=False)
                self.assertEqual((zone, identity), (instant.zone, instant.logical_object_id))
                self.assertEqual(zone_order, engine.state.players["A"].zones[zone])
                self.assertNotIn(instant.object_id, engine.state.players["B"].zones["battlefield"])
        engine.move_card(creature.object_id, "exile", log=False)
        identity = creature.logical_object_id
        engine.move_card(creature.object_id, "battlefield", controller="A", log=False)
        self.assertEqual(("battlefield", "A"), (creature.zone, creature.controller))
        self.assertNotEqual(identity, creature.logical_object_id)

    def test_instant_timing_activation_needs_priority_but_no_instant(self):
        engine = self.make_engine(304055)
        state = engine.state
        source = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        for object_id in list(state.players["A"].zones["hand"]):
            engine.move_card(object_id, "library", log=False)
        self.assertFalse(state.players["A"].zones["hand"])
        ability = parse_activated_abilities(
            card_name="Timing", oracle_text="{0}: Draw a card. Activate only as an instant.",
        )[0]
        state.active_player = "B"
        state.phase, state.step = "combat", "beginning_combat"
        action = {"source": source.ref, "ability": ability.ability_id}
        with patch.object(engine, "_activated_abilities", return_value=(ability,)):
            state.priority_player = "B"
            before = authoritative_state_hash(state)
            with self.assertRaisesRegex(GameRuleError, "does not have priority"):
                engine._activate("A", action)
            self.assertEqual(before, authoritative_state_hash(state))
            state.priority_player = "A"
            engine._activate("A", action)
        item, = state.stack
        self.assertEqual(("A", source.object_id), (item.controller, item.source_object_id))
        self.assertFalse(state.players["A"].zones["hand"])

    def test_siege_stack_defense_and_entry_candidates_are_rechecked(self):
        engine = self.make_engine(310041)
        state = engine.state
        card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(card.object_id, "hand", log=False)
        original = engine.card_record
        front = {
            "name": "Border Watch", "type_line": "Battle — Siege", "defense": "4",
            "mana_cost": "{1}", "oracle_text": "", "power": None, "toughness": None,
            "loyalty": None, "colors": [],
        }
        back = dict(front, name="Watch Captain", type_line="Creature — Soldier",
                    mana_cost="", power="4", toughness="2", defense=None)
        staged = replace(
            original(card), name="Border Watch // Watch Captain", layout="transform",
            type_line="Battle — Siege // Creature — Soldier", defense="4",
            oracle_text="", faces=(front, back), produced_mana=(), keywords=(), raw={},
        )

        def record(value):
            candidate = value if hasattr(value, "object_id") else state.cards.get(str(value))
            # Prospective entry evaluates a detached CardInstance. Bind the
            # staged printing to the physical card across those previews.
            if candidate is not None and candidate.object_id == card.object_id:
                return staged
            return original(value)

        state.active_player = state.priority_player = "A"
        state.phase, state.step, state.phase_index = "precombat_main", "main", 3
        state.players["A"].mana_pool["C"] = 1
        action = {"card": card.ref, "from": "hand", "auto_pay": True}
        with patch.object(engine, "card_record", side_effect=record):
            self.assertIs(staged, engine.card_record(replace(card)))
            self.assertIsNot(staged, engine.card_record(replace(card, object_id="another-copy")))
            self.assertEqual("4", engine._effective_card_data(card)["defense"])
            for active, priority in (("B", "A"), ("A", "B")):
                state.active_player, state.priority_player = active, priority
                before = authoritative_state_hash(state)
                with self.assertRaises(GameRuleError):
                    engine._cast("A", action)
                self.assertEqual(before, authoritative_state_hash(state))
            state.active_player = state.priority_player = "A"
            state.stack.append(StackItem(
                stack_id="earlier", ref="S-earlier", kind="triggered_ability",
                controller="C", label="Earlier", visibility=list(engine.active_seats),
            ))
            before = authoritative_state_hash(state)
            with self.assertRaises(GameRuleError):
                engine._cast("A", action)
            self.assertEqual(before, authoritative_state_hash(state))
            state.stack.pop()
            before = authoritative_state_hash(state)
            with self.assertRaisesRegex(GameRuleError, "protector is chosen"):
                engine._cast("A", dict(action, protector="B"))
            self.assertEqual(before, authoritative_state_hash(state))
            engine._cast("A", action)
            spell, = state.stack
            self.assertEqual(("stack", card.object_id), (card.zone, spell.card_object_id))
            self.assertIsNone(card.battle_protector)
            self.assertEqual("4", engine._effective_card_data(card)["defense"])
            self.assertNotIn("defense", card.counters)
            spell.controller = "B"
            before = authoritative_state_hash(state)
            with self.assertRaisesRegex(GameRuleError, "no longer matches that spell"):
                engine._begin_battle_entry_protector_choice(spell)
            self.assertEqual(before, authoritative_state_hash(state))
            spell.controller = "A"
            stack_timestamp = card.zone_timestamp
            self.assertTrue(engine._begin_battle_entry_protector_choice(spell))
            choice = state.pending_decision
            self.assertEqual(["A"], choice.actors)
            public = choice.payload_by_actor["A"]
            self.assertEqual(spell.ref, public["stack"])
            self.assertEqual(card.ref, public["battle"])
            self.assertNotIn(card.logical_object_id, json.dumps(public))
            self.assertNotIn(card.object_id, json.dumps(public))
            replayed = DecisionGroup.from_dict(json.loads(json.dumps(choice.to_dict())))
            self.assertEqual(choice.to_dict(), replayed.to_dict())
            replayed.responses["A"] = {"protector": "D"}
            self.assertEqual(["B", "C", "D"], choice.payload_by_actor["A"]["protectors"])
            def reject_stale(reason, decision=replayed):
                before = authoritative_state_hash(state)
                response = json.dumps(decision.to_dict(), sort_keys=True)
                protector = card.battle_protector
                with self.assertRaisesRegex(GameRuleError, reason):
                    engine._complete_battle_entry_protector_choice(decision)
                self.assertIs(engine.state, state)
                self.assertEqual(before, authoritative_state_hash(state))
                self.assertEqual(response, json.dumps(decision.to_dict(), sort_keys=True))
                self.assertEqual(protector, card.battle_protector)
                self.assertEqual("stack", card.zone)
                self.assertNotIn("defense", card.counters)

            choice.responses["A"] = {"protector": "A"}
            reject_stale("legal Battle protectors", choice)
            choice.responses["A"] = {"protector": "D"}
            baseline = authoritative_state_hash(state)
            self.assertIsNotNone(spell.mana_spent_counts)
            # Invalid payment provenance fails before a choice can be evaluated.
            detached = ({"kind": "triggered_ability"}, {"card_object_id": None},
                        {"kind": "spell_copy"})
            for changes in detached:
                with self.subTest(invalid_payment=changes):
                    with self.assertRaisesRegex(ValueError, "Only the original cast spell"):
                        StackItem.from_dict(dict(spell.to_dict(), **changes))

            # Keep the cast intact. Build independent, restorable witnesses
            # without transferring its payment to a copy or unrelated object.
            unpaid = replace(spell, mana_spent_counts=None, mana_colors_spent=())
            witnesses = [
                [replace(spell, controller="B")],
                [replace(spell, default_destination="graveyard")],
                [replace(spell, ref="different-spell")],
                *[[replace(unpaid, **changes)] for changes in detached],
                [spell, replace(unpaid, stack_id="above", ref="S-above")],
                [replace(unpaid, stack_id="below", card_object_id=None), spell],
                [replace(unpaid, stack_id="below", ref="S-below"), spell],
                [],
            ]
            for items in witnesses:
                with self.subTest(stack=[(i.kind, i.ref, i.controller, i.card_object_id,
                                          i.default_destination) for i in items]):
                    restored = [StackItem.from_dict(i.to_dict()) for i in items]
                    with patch.object(state, "stack", restored):
                        reject_stale("no longer matches that spell")
                    self.assertIs(state.stack[-1], spell)
                    self.assertEqual(baseline, authoritative_state_hash(state))

            with patch.object(card, "zone_change_counter", card.zone_change_counter + 1):
                reject_stale("no longer matches that object")
            with patch.object(replayed, "actors", ["B"]):
                reject_stale("Public choice actor changed")
            # A matching new controller on both objects cannot authorize A.
            with patch.object(card, "controller", "B"), patch.object(spell, "controller", "B"):
                reject_stale("no longer matches that object")
            with patch.object(state.players["A"], "in_game", False):
                reject_stale("no longer matches that spell")
            with patch.object(state.players["D"], "in_game", False):
                reject_stale("candidates changed", choice)
            with patch.object(card, "battle_protector", "C"):
                reject_stale("candidates changed", choice)
                self.assertEqual("C", card.battle_protector)
            self.assertEqual(baseline, authoritative_state_hash(state))
            choice.responses.clear()
            capability, = [
                cap for cap in state.capabilities.values()
                if cap.decision_id == choice.decision_id and cap.principal == "pilot:A" and not cap.consumed
            ]
            accepted = engine.try_submit(
                token=capability.token, principal="pilot:A", action="choose", payload={"protector": "D"},
            )
            self.assertTrue(accepted.ok, accepted.summary)
            card = engine.state.cards[spell.card_object_id]
            self.assertEqual(("battlefield", "D", 4), (card.zone, card.battle_protector, card.counters["defense"]))
            self.assertGreater(card.zone_timestamp, stack_timestamp)
            self.assertFalse(engine.state.stack)
            self.assertIn(card.object_id, engine.state.players["A"].zones["battlefield"])
            # An old continuation must not alter the permanent even when
            # spell effects are carried through by the transition owner.
            replayed.responses["A"] = {"protector": "B"}
            before = authoritative_state_hash(engine.state)
            with self.assertRaisesRegex(GameRuleError, "no longer matches that object"):
                engine._complete_battle_entry_protector_choice(replayed)
            self.assertEqual(before, authoritative_state_hash(engine.state))
            change_permanent_counter(engine, card, "defense", -2)
            self.assertEqual("2", engine._effective_card_data(card)["defense"])
            permanent_identity = card.logical_object_id
            engine.move_card(card.object_id, "exile", semantic_events=False)
            self.assertNotEqual(permanent_identity, card.logical_object_id)
            self.assertNotIn("defense", card.counters)
            self.assertEqual("4", engine._effective_card_data(card)["defense"])
            self.assertIsNone(card.battle_protector)

    def test_repaired_protector_alone_inherits_defending_player_role(self):
        engine = self.make_engine(310096)
        battle = self.siege(engine)
        self.assertEqual("B", engine._defending_player_for_attack_target(battle.ref))
        engine.state.players["B"].in_game = False
        self.assertEqual("waiting", engine._repair_battle_protectors())
        choice = engine.state.pending_decision
        self.assertEqual(["C", "D"], choice.payload_by_actor["A"]["protectors"])
        capability, = [
            cap for cap in engine.state.capabilities.values()
            if cap.decision_id == choice.decision_id and cap.principal == "pilot:A" and not cap.consumed
        ]
        result = engine.try_submit(
            token=capability.token, principal="pilot:A", action="choose", payload={"protector": "C"},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("C", engine._defending_player_for_attack_target(battle.ref))
        self.assertNotIn(battle.ref, [row["id"] for row in engine._attackable_battles("C")])
        battle.annotations["copy_overrides"] = {
            "name": "Temporary Soldier", "type_line": "Creature — Soldier", "power": "1", "toughness": "1",
        }
        self.assertIsNone(engine._defending_player_for_attack_target(battle.ref))
        self.assertIsNone(engine._repair_battle_protectors())
        self.assertEqual("C", battle.battle_protector)
        battle.annotations["copy_overrides"] = {
            "name": "New Siege", "type_line": "Battle — Siege", "defense": "2",
        }
        self.assertIsNone(engine._repair_battle_protectors())
        self.assertEqual("C", engine._defending_player_for_attack_target(battle.ref))

    def test_instant_resolution_moves_target_before_source_to_different_owners(self):
        fixture = isolated_counter(self)
        game = fixture.session(304021, players=2)
        engine, state = game.engine, game.state
        source = fixture.card(engine, "A", "Counterspell")
        target = fixture.put_spell_on_stack(engine, "B", "Birds of Paradise", ref="S-bird")
        engine.move_card(source.object_id, "hand", log=False)
        state.players["A"].mana_pool["U"] = 2
        state.active_player = state.priority_player = "B"
        action = {"card": source.ref, "targets": [target.ref], "pay": "manual", "payment": {"U": 2}}
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "does not have priority"):
            engine._cast("A", action)
        self.assertEqual(before, authoritative_state_hash(state))
        state.priority_player = "A"
        engine._cast("A", action)
        self.assertEqual([target.card_object_id, source.object_id], [s.card_object_id for s in state.stack])
        self.assertEqual("stack", source.zone)
        observed = []
        dispatch = engine._dispatch_semantic_event

        def track(kind, *args, **kwargs):
            if kind == "spell.countered":
                observed.append(source.zone)
            return dispatch(kind, *args, **kwargs)

        with patch.object(engine, "_dispatch_semantic_event", side_effect=track):
            engine._prepare_stack_resolution()
        self.assertEqual(["stack"], observed)
        self.assertFalse(state.stack)
        self.assertEqual("graveyard", source.zone)
        self.assertIn(source.object_id, state.players["A"].zones["graveyard"])
        self.assertIn(target.card_object_id, state.players["B"].zones["graveyard"])
        self.assertNotIn(target.card_object_id, state.players["A"].zones["graveyard"])

    @staticmethod
    def pending_defeats(state):
        return [
            item for batch in state.pending_trigger_batches
            for group in batch.groups for item in group.items
            if item.source_ability_id == "builtin:siege-defeated"
        ]

    def test_each_last_defense_transition_is_a_distinct_occurrence(self):
        engine = self.make_engine(310121)
        state = engine.state
        siege = self.siege(engine)
        other = self.siege(engine, protector="C")
        apply_damage_results_to_permanent(engine, siege, 2)
        self.assertEqual(1, siege.counters["defense"])
        self.assertFalse(self.pending_defeats(state))
        apply_damage_results_to_permanent(engine, siege, 1)
        first, = self.pending_defeats(state)
        self.assertEqual(siege.object_id, first.source_object_id)
        apply_damage_results_to_permanent(engine, siege, 3)
        self.assertEqual([first.ref], [item.ref for item in self.pending_defeats(state)])
        place_counters_on_refs(
            engine, actor="A", object_refs=[siege.ref], counter_name="defense", amount=2,
            reason="Restore before trigger placement",
        )
        change_permanent_counter(engine, siege, "defense", -2)
        apply_damage_results_to_permanent(engine, other, 4)
        pending = self.pending_defeats(state)
        self.assertEqual(3, len({item.ref for item in pending}))
        self.assertCountEqual(
            [siege.object_id, siege.object_id, other.object_id],
            [item.source_object_id for item in pending],
        )
        self.assertIn(first.ref, [item.ref for item in pending])
        self.assertFalse(state.stack)
        batch, _ = prepare_state_based_pass(engine)
        self.assertNotIn(siege.object_id, batch.put_in_graveyard)
        self.assertNotIn(other.object_id, batch.put_in_graveyard)

    def test_second_siege_trigger_resolves_once_for_the_same_incarnation(self):
        engine = self.make_engine(310122)
        state = engine.state
        siege = sba.StateBasedActionEngineTests.transforming_siege(self, engine)
        before_identity = siege.logical_object_id
        change_permanent_counter(engine, siege, "defense", -1)
        self.assertFalse(engine._stabilize())
        first, = state.stack
        place_counters_on_refs(
            engine, actor="A", object_refs=[siege.ref], counter_name="defense", amount=1,
            reason="Restore with the original trigger still on the stack",
        )
        apply_damage_results_to_permanent(engine, siege, 1)
        self.assertFalse(engine._stabilize())
        self.assertEqual(2, len(state.stack))
        self.assertEqual(2, len({item.ref for item in state.stack}))
        for trigger in state.stack:
            self.assertEqual("builtin:siege-defeated", trigger.semantic_key)
            self.assertEqual(before_identity, trigger.context["source_logical_object_id"])
        engine._prepare_stack_resolution()
        self.assertEqual("exile", siege.zone)
        self.assertNotEqual(before_identity, siege.logical_object_id)
        exile_identity = siege.logical_object_id
        choice = state.pending_decision
        self.assertEqual("battle.siege_defeated", choice.kind)
        self.assertEqual(["A"], choice.actors)
        grant, = [
            cap for cap in state.capabilities.values()
            if cap.decision_id == choice.decision_id and cap.principal == "pilot:A" and not cap.consumed
        ]
        result = engine.try_submit(
            token=grant.token, principal="pilot:A", action="choose", payload={"choice": "decline"},
        )
        self.assertTrue(result.ok, result.summary)
        self.assertEqual([first.ref], [item.ref for item in state.stack])
        engine.permissions.invalidate_current()
        state.pending_decision = None
        state.priority_player = None
        engine._prepare_stack_resolution()
        self.assertEqual(("exile", exile_identity), (siege.zone, siege.logical_object_id))
        self.assertFalse(state.stack)
        self.assertNotEqual("battle.siege_defeated", getattr(state.pending_decision, "kind", None))
        self.assertEqual(
            ["declined", "source_unavailable"],
            [event.details["outcome"] for event in state.events if event.code == "battle.siege_defeated.resolve"],
        )

    def test_only_creatures_use_toughness_to_check_marked_damage(self):
        engine = self.make_engine(302040)
        soldier = self.soldier(engine, "A")
        siege = self.siege(engine)
        soldier.marked_damage = siege.marked_damage = 3
        for field, value in (("power", 2), ("toughness", 3)):
            data = engine._effective_card_data(soldier)
            self.assertEqual(value, exact_numeric_characteristic(soldier, data, field))
            self.assertIsNone(exact_numeric_characteristic(soldier, dict(data, type_line="Artifact"), field))
        rows = {row.object_id: row for row in permanent_sba_snapshots(engine)}
        self.assertEqual(3, rows[soldier.object_id].toughness)
        self.assertIsNone(rows[siege.object_id].toughness)
        self.assertIsNone(rows[soldier.object_id].defense)
        self.assertEqual(3, rows[siege.object_id].defense)
        engine._stabilize()
        self.assertEqual("outside", soldier.zone)
        self.assertEqual("battlefield", siege.zone)
        self.assertEqual(3, siege.counters["defense"])

    def test_creature_subtypes_do_not_require_a_siege_protector(self):
        engine = self.make_engine(310092)
        ref = engine.create_token(
            "A", name="Border Guard",
            characteristics={
                "type_line": "Token Battle Creature — Human Soldier",
                "defense": "4", "power": "2", "toughness": "3",
            },
        )[0]
        guard = self.card(engine, ref)
        self.assertEqual("A", guard.battle_protector)
        self.assertIsNone(engine._repair_battle_protectors())
        result = apply_damage_results_to_permanent(engine, guard, 1)
        self.assertEqual(["battle", "creature"], result["types"])
        self.assertEqual(1, guard.marked_damage)
        self.assertEqual(3, guard.counters["defense"])
        self.assertFalse(self.pending_defeats(engine.state))
        guard.battle_protector = None
        attacker = self.soldier(engine, "C", haste=True)
        engine.state.combat.attackers[attacker.object_id] = guard.ref
        self.assertIsNone(engine._repair_battle_protectors())
        self.assertIsNone(guard.battle_protector)
        engine.state.combat.attackers.clear()
        self.assertEqual("changed", engine._repair_battle_protectors())
        self.assertEqual("A", guard.battle_protector)
        change_permanent_counter(engine, guard, "defense", -3)
        self.assertFalse(self.pending_defeats(engine.state))
        batch, _ = prepare_state_based_pass(engine)
        self.assertIn(guard.object_id, batch.put_in_graveyard)

    def test_instant_timed_action_survives_active_cast_prohibition(self):
        import test_static_player_restrictions as restrictions

        class LocalFixture(restrictions.StaticPlayerRestrictionRuntimeTests):
            pass

        LocalFixture.setUpClass()
        self.addCleanup(LocalFixture.tearDownClass)
        fixture = LocalFixture()
        game = fixture.session(304056)
        engine, state = game.engine, game.state
        fixture.add(engine, "Dosan the Falling Leaf")
        shock = fixture.add(engine, "Shock", seat="B", zone="hand")
        source = fixture.add(engine, "Sol Ring", seat="B")
        fixture.prepare(game, actor="B", active="A", mana={"R": 1})
        state.players["B"].mana_pool["R"] = 1
        self.assertEqual("B", state.priority_player)
        self.assertFalse(any(row["id"] == "cast:" + shock.ref for row in fixture.actions(game, "B")))
        before = authoritative_state_hash(state)
        with self.assertRaisesRegex(GameRuleError, "static rule prohibits casting"):
            engine._cast("B", {"card": shock.ref, "targets": ["A"], "pay": "auto"})
        self.assertEqual(before, authoritative_state_hash(state))
        ability = parse_activated_abilities(
            card_name="Timing", oracle_text="{0}: Draw a card. Activate only as an instant.",
        )[0]
        with patch.object(engine, "_activated_abilities", return_value=(ability,)):
            engine.permissions.invalidate_current()
            engine.state.pending_decision = None
            engine._activate("B", {"source": source.ref, "ability": ability.ability_id})
        item, = state.stack
        self.assertEqual(("B", source.object_id), (item.controller, item.source_object_id))
        self.assertEqual("hand", shock.zone)

    def test_double_defeat_choice_preserves_lower_trigger_through_replay(self):
        game = make_session(
            self.db, self.mishra, self.zimone, seed=310123,
            prepared_rules_by_players=self.prepared_rules_by_players,
        )
        keep_all(game)
        engine, state = game.engine, game.state
        engine.permissions.invalidate_current()
        state.pending_decision = None
        battle = sba.StateBasedActionEngineTests.transforming_siege(self, engine)
        for remaining in (1, 0):
            change_permanent_counter(engine, battle, "defense", -1)
            self.assertFalse(engine._stabilize())
            if remaining:
                place_counters_on_refs(
                    engine, actor="A", object_refs=[battle.ref], counter_name="defense", amount=1,
                    reason="Restore a pending Siege",
                )
        lower, upper = state.stack
        self.assertNotEqual(lower.ref, upper.ref)
        engine._prepare_stack_resolution()
        self.assertEqual("battle.siege_defeated", state.pending_decision.kind)
        self.assertEqual("exile", battle.zone)
        self.assertIsNone(game.packet("pilot:B", full=True)["decision"])
        self.assertIsNone(game.packet("spectator", full=True)["decision"])
        game.initial_checkpoint = checkpoint_envelope(state)
        game.commands.clear()
        game.decisions.clear()
        mana = dict(state.players["A"].mana_pool)
        accepted = game.act("pilot:A", {
            "action_id": "cast", "reason": "Cast the transformed face.", "plan": "RULES_CHOICE",
        })
        self.assertTrue(accepted.ok, accepted.summary)
        original, spell = state.stack
        self.assertEqual(lower.ref, original.ref)
        self.assertEqual(("spell", battle.object_id), (spell.kind, spell.card_object_id))
        self.assertEqual("without_mana_cost", spell.context["cost_option"])
        self.assertEqual(mana, dict(state.players["A"].mana_pool))
        self.assertEqual("Consuming Sepulcher", battle.active_face)
        assert_fixture_replays(self, game, self.db, "replenished-siege")

    def test_cast_type_parity_for_kindred_lands_and_dashed_subtypes(self):
        state = self.make_engine(300023).state
        state.active_player, state.priority_player = "A", "A"
        state.phase, state.step = "postcombat_main", "main"
        self.assertTrue(state.config.strict_timing)
        for line, expected, off_turn, main in (
            ("Legendary Artifact Creature — Golem", {"artifact", "creature"}, False, True),
            ("Artifact Land", {"artifact", "land"}, False, False),
            ("Land Creature — Forest Dryad", {"land", "creature"}, False, False),
            ("Kindred Instant — Faerie", {"kindred", "instant"}, True, True),
            ("Kindred Enchantment — Faerie", {"kindred", "enchantment"}, False, True),
            ("Battle — Siege", {"battle"}, False, True),
            ("Legendary Creature - Instant", {"creature"}, False, True),
            ("Artifact - Land", {"artifact"}, False, True),
            ("Kindred Sorcery — Goblin", {"kindred", "sorcery"}, False, True),
            ("Artifact – Land", {"artifact"}, False, True),
        ):
            with self.subTest(line=line):
                self.assertEqual(expected, type_parts(line)[0])
                for word in ("legendary", "instant", "land", "creature", "kindred",
                             "faerie", "artifact", "battle", "siege", "enchantment", "sorcery"):
                    self.assertEqual(word in expected, type_line_has_card_type(line, word))
                self.assertEqual(main, cast_timing_is_legal(state, "A", line))
                self.assertEqual(off_turn, cast_timing_is_legal(state, "B", line))
                self.assertEqual(
                    main,
                    cast_timing_is_legal(state, "B", line, (CastTimingPermission(),)),
                )

    def test_resolving_foreign_spells_split_controller_and_owner_destinations(self):
        from quorune.stack_resolution import complete_stack_resolution

        fixture = isolated_counter(self)
        game = fixture.session(302024, players=4)
        engine, state = game.engine, game.state
        for owner, name, ref, destination, recipient in (
            ("B", "Birds of Paradise", "S-foreign-creature", "battlefield", "C"),
            ("A", "Counterspell", "S-foreign-instant", "graveyard", "A"),
        ):
            with self.subTest(name=name):
                item = fixture.put_spell_on_stack(engine, owner, name, ref=ref)
                card = state.cards[item.card_object_id]
                self.assertEqual(destination, item.default_destination)
                self.assertEqual(owner, card.owner)
                item.controller = card.controller = "C"
                old = card.logical_object_id
                previous_counter = card.zone_change_counter
                previous_timestamp = card.zone_timestamp
                # Exercise only the final transition, after effects resolve.
                complete_stack_resolution(
                    engine, item=item, destination=item.default_destination, prepared_replacement=None,
                )
                self.assertFalse(state.stack)
                card = state.cards[item.card_object_id]
                self.assertEqual(item.card_object_id, card.object_id)
                self.assertEqual(destination, card.zone)
                self.assertGreater(card.zone_timestamp, previous_timestamp)
                self.assertEqual(owner, card.owner)
                if destination == "battlefield":
                    self.assertEqual("C", card.controller)
                for seat in engine.active_seats:
                    self.assertEqual(
                        int(seat == recipient), state.players[seat].zones[destination].count(card.object_id),
                    )
                    other = "graveyard" if destination == "battlefield" else "battlefield"
                    self.assertNotIn(card.object_id, state.players[seat].zones[other])
                arrival_identity = card.logical_object_id
                arrival_counter = card.zone_change_counter
                if destination == "battlefield":
                    # The spell controller receives the permanent. A later
                    # departure still routes to the original owner's yard.
                    engine.move_card(card.object_id, "graveyard", semantic_events=False, log=False)
                    departed = state.cards[item.card_object_id]
                    self.assertNotEqual(arrival_identity, departed.logical_object_id)
                    self.assertEqual(owner, departed.owner)
                    for seat in engine.active_seats:
                        self.assertNotIn(card.object_id, state.players[seat].zones["battlefield"])
                        self.assertEqual(int(seat == owner),
                                         state.players[seat].zones["graveyard"].count(card.object_id))
                # CR 400.7a carries particular effects over, not the old
                # object. Check both destinations after recipient checks.
                self.assertNotEqual(old, arrival_identity)
                self.assertEqual(previous_counter + 1, arrival_counter)

    def test_control_duration_changes_mana_eligibility_without_moving_source(self):
        engine = self.make_engine(302061)
        creature = find_fixture_card(engine, "B", "Elves of Deep Shadow")
        engine.move_card(creature.object_id, "battlefield", controller="B", tapped=False, log=False)
        incarnation = creature.logical_object_id

        def sources(seat):
            return {source.object_id for source in engine.available_mana_sources(seat)}

        current = creature.acquired_control_turn_count
        self.assertNotIn(creature.object_id, sources("B"))
        creature.acquired_control_turn_count = -1
        self.assertIn(creature.object_id, sources("B"))
        self.assertNotIn(creature.object_id, sources("A"))
        creature.acquired_control_turn_count = current
        self.assertNotIn(creature.object_id, sources("B"))
        creature.temporary_keywords.append("haste")
        self.assertIn(creature.object_id, sources("B"))
        creature.tapped = True
        self.assertNotIn(creature.object_id, sources("B"))
        self.assertEqual(incarnation, creature.logical_object_id)

    def test_off_battlefield_printed_numbers_survive_vehicle_exception(self):
        # CR 208.3 restricts the creature-only test to permanents. Check
        # the same printed numbers on either side of the zone boundary.
        from types import SimpleNamespace

        printed = {"type_line": "Artifact — Vehicle", "power": "4", "toughness": "5"}
        for zone, expected in (
            ("hand", (4, 5)), ("stack", (4, 5)), ("battlefield", (None, None)),
            ("graveyard", (4, 5)), ("exile", (4, 5)),
        ):
            with self.subTest(zone=zone):
                card = SimpleNamespace(zone=zone, annotations={}, counters={})
                self.assertEqual(
                    expected,
                    tuple(exact_numeric_characteristic(card, printed, field) for field in ("power", "toughness")),
                )
