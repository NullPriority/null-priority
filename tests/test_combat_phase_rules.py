from __future__ import annotations

import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from common import ROOT, keep_all, load_assets, make_session
from declaration_support import compiled_declaration_fragments
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import ability_fragment_to_dict
from quorune.aura import SimpleEnchantSpec
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import GameRuleError, TURN_STEPS
from quorune.model import CombatState, DecisionGroup
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class CombatPhaseRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def make_session(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        session.commands.clear()
        session.decisions.clear()
        return session

    @staticmethod
    def enter_step(session, step: str) -> None:
        engine = session.engine
        engine.state.phase_index = TURN_STEPS.index(("combat", step))
        engine._enter_step()

    @staticmethod
    def token(
        engine,
        controller: str,
        name: str,
        *,
        haste: bool = False,
    ):
        ref = engine.create_token(
            controller,
            name=name,
            characteristics={
                "type_line": "Token Creature — Soldier",
                "power": "2",
                "toughness": "2",
            },
            temporary_keywords=(["Haste"] if haste else []),
        )[0]
        return next(
            card
            for card in engine.state.cards.values()
            if card.ref == ref
        )

    def test_contract_traces_every_cr_506_rule(self):
        root = Path(__file__).resolve().parents[1]
        contract = json.loads(
            (
                root
                / "mechanics"
                / "contracts"
                / "combat-phase.json"
            ).read_text(encoding="utf-8")
        )
        expected = {
            "506",
            "506.1",
            "506.2",
            "506.2a",
            "506.2b",
            "506.3",
            "506.3a",
            "506.3b",
            "506.3c",
            "506.3d",
            "506.3e",
            "506.3f",
            "506.3g",
            "506.4",
            "506.4a",
            "506.4b",
            "506.4c",
            "506.4d",
            "506.4e",
            "506.5",
            "506.6",
            "506.7",
            "506.8",
            "506.8a",
            "506.8b",
            "506.8c",
            "506.8d",
            "506.8e",
            "506.8f",
            "506.8g",
        }
        self.assertEqual(expected, set(contract["rule_references"]))

    def test_empty_combat_step_sequence_and_replay_are_exact(self):
        session = self.make_session(50601)
        engine = session.engine

        self.enter_step(session, "beginning_combat")
        engine.pump()
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        for _ in range(3):
            for seat in ("A", "B"):
                result = session.act(
                    f"pilot:{seat}",
                    {
                        "a": "pass",
                        "reason": "Pass the represented combat boundary.",
                    },
                )
                self.assertTrue(result.ok, result.summary)

        self.assertEqual(
            ("postcombat_main", "main"),
            (engine.state.phase, engine.state.step),
        )
        combat_steps = [
            event.summary.split("combat/", 1)[1].rstrip(".")
            for event in engine.state.events
            if event.code == "step.begin"
            and "combat/" in event.summary
        ]
        self.assertEqual(
            ["beginning_combat", "declare_attackers", "end_combat"],
            combat_steps[-3:],
        )
        self.assertNotIn("declare_blockers", combat_steps[-3:])
        self.assertNotIn("combat_damage", combat_steps[-3:])

        with tempfile.TemporaryDirectory() as temporary:
            record_dir = Path(temporary) / "combat-phase"
            session.save(record_dir)
            replay = replay_record(record_dir, self.db, verify=True)
            self.assertTrue(replay["ok"], replay)
            self.assertEqual(6, replay["commands"])

    def test_supported_attacking_and_defending_roles_are_authoritative(
        self,
    ):
        session = self.make_session(50602, players=4)
        engine = session.engine
        active = self.token(
            engine,
            "A",
            "Active Attacker",
            haste=True,
        )
        nonactive = self.token(
            engine,
            "B",
            "Nonactive Creature",
            haste=True,
        )

        self.enter_step(session, "beginning_combat")
        self.assertEqual(["B", "C", "D"], engine.state.combat.defending_players)

        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        self.enter_step(session, "declare_attackers")
        payload = engine.state.pending_decision.payload_by_actor["A"]

        self.assertEqual(
            {active.ref},
            {candidate["id"] for candidate in payload["candidates"]},
        )
        self.assertEqual(
            {"B", "C", "D"},
            set(payload["defenders"]),
        )
        with self.assertRaisesRegex(GameRuleError, "Could not find"):
            engine._complete_attackers(
                DecisionGroup(
                    decision_id="cr506-wrong-attacker",
                    kind="combat.attackers",
                    role="pilot",
                    actors=["A"],
                    allowed_actions=["attack"],
                    responses={
                        "A": {
                            "attackers": {
                                nonactive.ref: "C",
                            }
                        }
                    },
                )
            )

    def test_zone_and_control_changes_remove_objects_from_combat(
        self,
    ):
        session = self.make_session(50603, players=4)
        engine = session.engine
        attacker_one = self.token(engine, "A", "Attacker One")
        attacker_two = self.token(engine, "A", "Attacker Two")
        blocker_one = self.token(engine, "B", "Blocker One")
        blocker_two = self.token(engine, "B", "Blocker Two")
        attacker_one.attacking = "B"
        attacker_two.attacking = "B"
        blocker_one.blocking = attacker_one.object_id
        blocker_two.blocking = attacker_two.object_id
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={
                attacker_one.object_id: "B",
                attacker_two.object_id: "B",
            },
            defending_players=["B", "C", "D"],
            blockers={
                attacker_one.object_id: [blocker_one.object_id],
                attacker_two.object_id: [blocker_two.object_id],
            },
        )

        engine.move_card(
            attacker_one.object_id,
            "graveyard",
            reason="CR 506 zone-change witness",
        )
        self.assertNotIn(
            attacker_one.object_id,
            engine.state.combat.attackers,
        )
        self.assertIsNone(attacker_one.attacking)
        self.assertEqual(
            attacker_one.object_id,
            blocker_one.blocking,
        )

        engine.change_control(
            attacker_two.object_id,
            "C",
            reason="CR 506 control-change witness",
        )
        self.assertNotIn(
            attacker_two.object_id,
            engine.state.combat.attackers,
        )
        self.assertIsNone(attacker_two.attacking)
        self.assertEqual(
            attacker_two.object_id,
            blocker_two.blocking,
        )

        engine.change_control(
            blocker_two.object_id,
            "C",
            reason="CR 506 blocker control-change witness",
        )
        self.assertIsNone(blocker_two.blocking)
        self.assertNotIn(
            blocker_two.object_id,
            engine.state.combat.blockers[attacker_two.object_id],
        )

    def test_postdeclaration_restriction_does_not_remove_attacker(self):
        session = self.make_session(50607)
        engine = session.engine
        attacker = self.token(engine, "A", "Already Attacking", haste=True)
        attacker.attacking = "B"
        engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            attack_target_context={
                attacker.object_id: {
                    "target": "B",
                    "kind": "player",
                    "defending_player": "B",
                }
            },
            defending_players=["B"],
        )
        aura_ref = engine.create_token(
            "B",
            name="Late Restraint",
            characteristics={
                "type_line": "Token Enchantment — Aura",
                "oracle_text": (
                    "Enchant creature\n"
                    "Enchanted creature can't attack."
                ),
                "ability_fragments": [
                    ability_fragment_to_dict(SimpleEnchantSpec("creature")),
                    *compiled_declaration_fragments(
                        "Late Restraint",
                        "Enchanted creature can't attack.",
                    ),
                ],
            },
            aura_target_ref=attacker.ref,
        )[0]
        aura = engine._resolve_object(
            "A", aura_ref, zones={"battlefield"}
        )
        self.assertFalse(engine._stabilize())

        self.assertEqual("B", attacker.attacking)
        self.assertEqual(
            "B", engine.state.combat.attackers[attacker.object_id]
        )

    def test_phasing_and_type_loss_remove_combatants_during_stabilization(
        self,
    ):
        session = self.make_session(50604)
        engine = session.engine
        attacker = self.token(engine, "A", "Phasing Attacker")
        blocker = self.token(engine, "B", "Dormant Blocker")
        attacker.attacking = "B"
        blocker.blocking = attacker.object_id
        engine.state.combat = CombatState(
            attackers_declared=True,
            blockers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            defending_players=["B"],
            blockers={attacker.object_id: [blocker.object_id]},
        )
        attacker.phased_out = True
        blocker.annotations["copy_overrides"] = {
            "name": "Dormant Blocker",
            "type_line": "Artifact",
        }

        self.assertFalse(engine._stabilize())

        self.assertIsNone(attacker.attacking)
        self.assertIsNone(blocker.blocking)
        self.assertFalse(engine.state.combat.attackers)
        self.assertEqual(
            [],
            engine.state.combat.blockers[attacker.object_id],
        )

    def test_tapping_and_untapping_do_not_remove_a_creature_from_combat(
        self,
    ):
        session = self.make_session(50605)
        engine = session.engine
        attacker = self.token(engine, "A", "Tapped Attacker")
        attacker.attacking = "B"
        engine.state.combat = CombatState(
            attackers_declared=True,
            had_attacking_creature=True,
            attackers={attacker.object_id: "B"},
            defending_players=["B"],
        )

        attacker.tapped = True
        self.assertFalse(engine._remove_invalid_combat_objects())
        self.assertEqual("B", attacker.attacking)
        self.assertIn(attacker.object_id, engine.state.combat.attackers)

        attacker.tapped = False
        self.assertFalse(engine._remove_invalid_combat_objects())
        self.assertEqual("B", attacker.attacking)
        self.assertIn(attacker.object_id, engine.state.combat.attackers)


class PrintedCombatRemovalTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / 'printed-combat-removal.sqlite3'
        build_fixture_database([ROOT / 'tests/fixtures/bound-effect-program-cards.json',
                                ROOT / 'tests/fixtures/combat-removal-cards.json'], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition('Printed combat removal', [DeckEntry('Isamaru, Hound of Konda', 1, 'commander'),
            DeckEntry('Generic Bound Plains', 30)], ['Isamaru, Hound of Konda'])

    def declare_blocks(self, session, assignments):
        self.until(session, lambda s: s.state.pending_decision.kind == 'combat.blockers')
        command = {'action_id': 'block', 'blocks': {blocker.ref: attacker.ref for blocker, attacker in assignments}}
        result = session.act('pilot:B', command)
        self.assertTrue(result.ok, result.summary)

    def activation(self, session, seat, source):
        self.priority(session, seat)
        legal = session.packet('pilot:' + seat, full=True)['decision']['legal_actions']
        return next(action for action in legal if action['id'].startswith(f'activate:{source.ref}:')
                    and 'target_schema' in action)

    def test_actual_gustcloak_runner_decline_and_stun_replacement_preserve_combat_rules(self):
        session = self.session(50677501)
        runner = self.add(session.engine, 'Gustcloak Runner')
        blockers = [self.add(session.engine, 'Grizzly Bears', seat='B', ref=f'runner-blocker-{i}') for i in range(2)]
        runner.acquired_control_turn_count = -1
        runner.counters['stun'] = 1
        self.assert_closed(session, runner)
        self.prepare(session)
        self.checkpoint(session)
        self.attack(session, [(runner, 'B')])
        self.declare_blocks(session, [(blocker, runner) for blocker in blockers])
        self.assertEqual(1, self.trigger_count(session, runner))
        self.assertEqual('semantic.choice', self.resolve(session).kind)
        self.assertEqual(['pilot:A'], session.pending_principals())
        self.assertIsNone(session.packet('pilot:B', full=True)['decision'])
        for choice in ('decline', 'apply'):
            with self.subTest(choice=choice):
                branch = self.replay(session, load=True)
                command = {'action_id': 'choose', 'choice': choice}
                before = authoritative_state_hash(branch.state)
                self.assertFalse(branch.act('pilot:B', command).ok)
                self.assertEqual(before, authoritative_state_hash(branch.state))
                applied = branch.act('pilot:A', command)
                self.assertTrue(applied.ok, applied.summary)
                current = branch.state.cards[runner.object_id]
                self.assertTrue(current.tapped)
                self.assertEqual(int(choice == 'decline'), current.counters.get('stun', 0))
                self.assertEqual(choice == 'decline', runner.object_id in branch.state.combat.attackers)
                for blocker in blockers:
                    self.assertEqual(runner.object_id, branch.state.cards[blocker.object_id].blocking)
                self.replay(branch, load=True)

    def test_actual_gustcloak_savior_does_not_untap_the_returned_attacker(self):
        session = self.session(50677502)
        savior = self.add(session.engine, 'Gustcloak Savior')
        attacker = self.add(session.engine, 'Grizzly Bears', ref='savior-attacker')
        blocker = self.add(session.engine, 'Grizzly Bears', seat='B', ref='savior-blocker')
        self.add(session.engine, 'Imposing Sovereign', seat='B')
        blink = self.add(session.engine, 'Planar Incision', seat='C', zone='hand')
        for i in range(2):
            self.add(session.engine, 'Island', seat='C', ref=f'savior-island-{i}')
        attacker.acquired_control_turn_count = -1
        self.assert_closed(session, savior)
        self.prepare(session)
        self.checkpoint(session)
        self.attack(session, [(attacker, 'B')])
        self.declare_blocks(session, [(blocker, attacker)])
        trigger, = session.state.stack
        self.assertEqual(savior.object_id, trigger.source_object_id)
        self.assertEqual(attacker.logical_object_id, trigger.context['event_counter_recipient']['logical_object_id'])
        identity = attacker.logical_object_id
        self.cast_for(session, 'C', blink, [attacker.ref])
        self.resolve_top(session)
        returned = session.state.cards[attacker.object_id]
        self.assertNotEqual(identity, returned.logical_object_id)
        self.assertTrue(returned.tapped)
        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertTrue(session.state.cards[attacker.object_id].tapped)
        self.assertFalse(session.state.stack)
        self.replay(session, load=True)

    def test_actual_labyrinth_keeps_the_attacker_blocked_and_hollowhenge_removes_the_other_attacker(self):
        session = self.session(50677503)
        attackers = [self.add(session.engine, 'Grizzly Bears', ref=f'combat-attacker-{i}') for i in range(2)]
        blocker = self.add(session.engine, 'Grizzly Bears', seat='B')
        idle = self.add(session.engine, 'Imposing Sovereign', seat='B')
        labyrinth = self.add(session.engine, 'Labyrinth of Skophos', seat='B')
        spirit = self.add(session.engine, 'Hollowhenge Spirit', seat='C', zone='hand')
        for seat in 'BC':
            for i in range(4):
                self.add(session.engine, 'Generic Bound Plains', seat=seat, ref=f'combat-payment-{seat}-{i}')
        for attacker in attackers:
            attacker.acquired_control_turn_count = -1
        for source in (labyrinth, spirit):
            self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        first, second = attackers
        self.attack(session, [(attacker, 'B') for attacker in attackers])
        self.declare_blocks(session, [(blocker, first)])
        action = self.activation(session, 'B', labyrinth)
        self.assertEqual({first.ref, second.ref, blocker.ref}, set(action['target_schema']['legal_refs']))
        command = {'action_id': action['id'], 'targets': [blocker.ref], 'pay': 'auto'}
        before = authoritative_state_hash(session.state)
        self.assertFalse(session.act('pilot:B', {**command, 'targets': [idle.ref]}).ok)
        self.assertFalse(session.act('pilot:D', command).ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        result = session.act('pilot:B', command)
        self.assertTrue(result.ok, result.summary)
        self.resolve_top(session)
        self.assertIn(first.object_id, session.state.combat.attackers)
        self.assertEqual([], session.state.combat.blockers[first.object_id])
        self.assertIsNone(session.state.cards[blocker.object_id].blocking)

        self.cast_for(session, 'C', spirit)
        self.resolve_top(session)
        self.target(session, 'C', [second.ref])
        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertTrue(session.state.cards[second.object_id].tapped)
        self.assertNotIn(second.object_id, session.state.combat.attackers)
        life = session.state.players['B'].life
        self.until(session, lambda s: s.state.step == 'end_combat')
        self.assertEqual(life, session.state.players['B'].life)
        self.replay(session, load=True)

    def test_actual_reconnaissance_removes_then_untaps_after_damage_in_end_of_combat(self):
        session = self.session(50677504)
        source = self.add(session.engine, 'Reconnaissance')
        attacker = self.add(session.engine, 'Grizzly Bears', ref='reconnaissance-attacker')
        self.add(session.engine, 'Grizzly Bears', seat='B', ref='reconnaissance-blocker')
        attacker.acquired_control_turn_count = -1
        self.assert_closed(session, source)
        self.prepare(session)
        self.checkpoint(session)
        life = session.state.players['B'].life
        self.attack(session, [(attacker, 'B')])
        self.declare_blocks(session, [])
        self.until(session, lambda s: s.state.step == 'end_combat')
        self.assertEqual(life - 2, session.state.players['B'].life)
        self.assertTrue(session.state.cards[attacker.object_id].tapped)
        action = self.activation(session, 'A', source)
        self.assertEqual([attacker.ref], action['target_schema']['legal_refs'])
        accepted = session.act('pilot:A', {'action_id': action['id'], 'targets': [attacker.ref], 'pay': 'auto'})
        self.assertTrue(accepted.ok, accepted.summary)
        after = session.state.event_sequence
        session = self.replay(session, load=True)
        self.resolve_top(session)
        self.assertNotIn(attacker.object_id, session.state.combat.attackers)
        self.assertFalse(session.state.cards[attacker.object_id].tapped)
        self.assertEqual(life - 2, session.state.players['B'].life)
        events = [event.code for event in session.state.events if event.event_id > after
                  and event.details.get('object') == attacker.ref]
        self.assertEqual(['combat.remove', 'permanent.untap'], [code for code in events
                         if code in {'combat.remove', 'permanent.untap'}])
        self.replay(session, load=True)

    def test_combat_removal_requires_the_exact_announcement_and_runtime_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.combat_removal import COMBAT_REMOVAL_CAPABILITY
        from quorune.oracle_ir import compile_oracle_card, register_generated_programs
        from quorune.semantics import SemanticRegistry

        source = self.db.lookup('Reconnaissance', fuzzy=False)
        profile = 'commander_review'
        self.assertEqual('exact', compile_oracle_card(source, capability_registry=self.registry,
                                                     capability_profile=profile).status)
        with patch('quorune.compiler.combat_removal_templates.combat_removal_effect_template', return_value=None):
            self.assertNotEqual('exact', compile_oracle_card(source, capability_registry=self.registry,
                                                            capability_profile=profile).status)
        semantics = SemanticRegistry()
        register_generated_programs(self.db, semantics, (source,), capability_registry=self.registry,
            capability_profile=profile, promote_exact_effect_programs=True)
        program = next(program for program in semantics.programs_for_oracle(source.oracle_id) if program.event == 'activate')
        self.assertEqual('trusted', program.trust_level)
        dependencies = tuple(cap for cap in program.capability_dependencies if cap != COMBAT_REMOVAL_CAPABILITY)
        altered = replace(program, capability_dependencies=dependencies, coverage=(),
            capability_closure=self.registry.closure(dependencies, profile=profile).to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile=profile)
        self.assertIn('capability:undeclared_runtime_dependency:' + COMBAT_REMOVAL_CAPABILITY, binding['blockers'])
        malformed = replace(program, target_schema={**program.target_schema, 'combat_state': 'blocking'})
        self.assertFalse(bind_semantic_program_runtime(malformed, capability_registry=self.registry, profile=profile)['strict'])


class DefendedAttackDrawTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "defended-attack-draw.sqlite3"
        fixtures = ("bound-effect-program-cards", "combat-removal-cards", "qualified-spell-ordinal-cards",
                    "combat-surveil-land-return-cards", "counter-qualified-zone-cards", "ability-source-counter-cards")
        build_fixture_database([ROOT / f"tests/fixtures/{name}.json" for name in fixtures], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Defended attack draw", [
            DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], ["Generic Bound Commander"])

    def scene(self, seed, *, count=2):
        game = self.session(seed)
        mangara = self.add(game.engine, "Mangara, the Diplomat", seat="B")
        walker = self.add(game.engine, "Jace Beleren", seat="B")
        walker.counters["loyalty"] = 3
        attackers = [self.add(game.engine, "Grizzly Bears", ref=f"defended-attacker-{index}") for index in range(count)]
        for card in attackers:
            card.acquired_control_turn_count = -1
        for card in (mangara, walker, *attackers):
            self.assert_closed(game, card)
        return game, mangara, walker, attackers

    @staticmethod
    def watch(game, mangara):
        from quorune.rules.attack_recipient_continuity import ATTACK_RECIPIENT_DEPARTURES

        item, = (item for item in game.state.stack if item.source_object_id == mangara.object_id)
        return item.context[ATTACK_RECIPIENT_DEPARTURES]["departures"]

    def test_grouped_mixed_recipients_draw_once_and_keep_the_card_private(self):
        game, mangara, walker, attackers = self.scene(508603401, count=4)
        drawn = self.add(game.engine, "Unsummon", seat="B", zone="library", ref="defended-private-draw")
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, list(zip(attackers, ("B", walker.ref, walker.ref, "C"), strict=True)))
        self.assertEqual(1, self.trigger_count(game, mangara))
        self.assertEqual({}, self.watch(game, mangara))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("hand", game.state.cards[drawn.object_id].zone)
        self.assertIn(drawn.ref, json.dumps(game.packet("pilot:B", full=True)))
        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(drawn.ref, json.dumps(game.packet(principal, full=True)))
        self.replay(game, load=True)

    def test_simultaneous_departure_keeps_exact_defenders_after_mangara_leaves(self):
        game, mangara, walker, attackers = self.scene(508603402)
        wrath = self.add(game.engine, "Day of Judgment", seat="B", zone="hand")
        self.add(game.engine, "Vedalken Orrery", seat="B")
        for index in range(4):
            self.add(game.engine, "Generic Bound Plains", seat="B", ref=f"defended-wrath-payment-{index}")
        self.assert_closed(game, wrath)
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, list(zip(attackers, ("B", walker.ref), strict=True)))
        identities = [attacker.logical_object_id for attacker in attackers]
        self.cast_for(game, "B", wrath)
        self.resolve_top(game)
        self.assertEqual("graveyard", game.state.cards[mangara.object_id].zone)
        self.assertEqual({"player", "planeswalker"},
                         {entry["kind"] for entry in self.watch(game, mangara).values()})
        self.assertEqual(set(identities), set(self.watch(game, mangara)))
        self.assertEqual(walker.logical_object_id, self.watch(game, mangara)[identities[1]]["logical_object_id"])
        game = self.replay(game, load=True)
        before = len(game.state.players["B"].zones["hand"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(before + 1, len(game.state.players["B"].zones["hand"]))
        self.replay(game, load=True)

    def test_prior_combat_removal_does_not_restore_a_defender_on_later_departure(self):
        for bounce_after_removal in (False, True):
            with self.subTest(bounce_after_removal=bounce_after_removal):
                game, mangara, walker, (first, other) = self.scene(508603403 + bounce_after_removal)
                labyrinth = self.add(game.engine, "Labyrinth of Skophos", seat="B")
                bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
                for index in range(5):
                    self.add(game.engine, "Island", seat="B", ref=f"defended-labyrinth-payment-{index}")
                self.assert_closed(game, labyrinth)
                self.prepare(game)
                self.checkpoint(game)
                self.attack(game, [(first, "B"), (other, walker.ref)])
                self.assertEqual(1, self.trigger_count(game, mangara))
                self.priority(game, "B")
                offered = next(action for action in game.packet("pilot:B", full=True)["decision"]["legal_actions"]
                               if action["id"].startswith(f"activate:{labyrinth.ref}:") and action.get("target_schema"))
                result = game.act("pilot:B", {"action_id": offered["id"], "targets": [first.ref], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.resolve_top(game)
                self.assertNotIn(first.object_id, game.state.combat.attackers)
                self.assertEqual({}, self.watch(game, mangara))
                original = first.logical_object_id
                if bounce_after_removal:
                    self.cast_for(game, "B", bounce, [first.ref])
                    self.resolve_top(game)
                    self.assertEqual({original: None}, self.watch(game, mangara))
                game = self.replay(game, load=True)
                before = len(game.state.players["B"].zones["hand"])
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before, len(game.state.players["B"].zones["hand"]))
                self.replay(game, load=True)

    def test_protected_battle_and_other_seat_are_outside_the_declared_group(self):
        game, mangara, _walker, attackers = self.scene(508603405, count=3)
        battle = self.add(game.engine, "Invasion of Zendikar")
        battle.battle_protector = "B"
        battle.counters["defense"] = 3
        self.prepare(game)
        self.checkpoint(game)
        self.attack(game, list(zip(attackers, ("B", battle.ref, "C"), strict=True)))
        self.assertEqual(0, self.trigger_count(game, mangara))
        self.replay(game, load=True)

    def test_original_grammar_and_authority_withdrawal_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.defended_attack_draw import DEFENDED_ATTACK_DRAW_CAPABILITY

        game, mangara, _walker, _attackers = self.scene(508603406)
        card = self.db.lookup("Mangara, the Diplomat", fuzzy=False)
        profile = "commander_review"
        self.assertEqual("exact", compile_oracle_card(
            card, capability_registry=self.registry, capability_profile=profile).status)
        with patch("quorune.compiler.public_trigger_conditions._defended_attack_draw_binding", return_value=None):
            self.assertNotEqual("exact", compile_oracle_card(
                card, capability_registry=self.registry, capability_profile=profile).status)
        program, = (program for program in game.engine.semantics.programs_for_oracle(mangara.oracle_id)
                    if DEFENDED_ATTACK_DRAW_CAPABILITY in program.capability_dependencies)
        retained = tuple(cap for cap in program.capability_dependencies if cap != DEFENDED_ATTACK_DRAW_CAPABILITY)
        withdrawn = replace(program, capability_dependencies=retained,
                            capability_closure=self.registry.closure(retained, profile=profile).to_dict())
        result = bind_semantic_program_runtime(withdrawn, capability_registry=self.registry, profile=profile)
        self.assertIn("capability:undeclared_runtime_dependency:" + DEFENDED_ATTACK_DRAW_CAPABILITY, result["blockers"])


BREENA = "Breena, the Demagogue"


class GroupedOpponentAttackLifeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "breena-demagogue.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/breena-demagogue-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Sliver Hivelord"
        cls.deck = DeckDefinition("Grouped opponent attacks", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Plains", 30),
        ], [commander])

    def send(self, game, seat, command, *, valid=True):
        before = authoritative_state_hash(game.state)
        result = game.act(f"pilot:{seat}", command)
        self.assertEqual(valid, result.ok, result.summary)
        if not valid:
            self.assertEqual(before, authoritative_state_hash(game.state))

    def start(self, game, source, *, attacker="B", life=(5, 25, 40, 40)):
        self.assert_closed(game, source)
        for seat, value in zip("ABCD", life, strict=True):
            game.state.players[seat].life = value
        self.prepare(game, active=attacker, actor=attacker)
        game.state.current_turn = replace(game.state.current_turn, player=attacker)
        game.state.last_normal_turn_player = attacker
        game.state.config.semantic_policy = "trusted_only"
        self.checkpoint(game)

    def declared(self, game, seat, assignments):
        self.until(game, lambda current: current.state.pending_decision.kind == "combat.attackers")
        self.send(game, seat, {"action_id": "attack", "attackers": {
            card.ref: recipient for card, recipient in assignments
        }})

    def bodies(self, game, count, *, seat="B"):
        rows = tuple(self.add(game.engine, "Grizzly Bears", seat=seat, ref=f"breena-attacker-{index}")
                     for index in range(count))
        for card in rows:
            card.acquired_control_turn_count = -1
        return rows

    def draws(self, game, seat):
        return len(game.state.players[seat].draw_history)

    def test_actual_two_qualifying_opponents_use_grouped_declared_player_and_untargeted_counters(self):
        game = self.session(1575001)
        source = self.add(game.engine, BREENA)
        wall = self.add(game.engine, "Wall of Denial")
        walker = self.add(game.engine, "Chandra Nalaar", seat="C")
        walker.counters["loyalty"] = 6
        attacks = self.bodies(game, 5)
        drawn = [game.state.cards[key].ref for key in game.state.players["B"].zones["library"][-2:]]
        self.assert_closed(game, wall)
        self.start(game, source, life=(60, 25, 40, 40))
        self.assertIn("flying", game.engine._combat_keywords(source))
        self.assertIn("shroud", game.engine._combat_keywords(wall))
        self.declared(game, "B", zip(attacks, ("C", "C", "D", "A", walker.ref), strict=True))
        decision = game.state.pending_decision
        self.assertEqual(("trigger.order", ["A"]), (decision.kind, decision.actors))
        game = self.replay(game, load=True)
        group = game.state.pending_trigger_batches[0].groups[0]
        targets = {item["context"]["defender"]: item for item in group.items}
        self.assertEqual({"C", "D"}, set(targets))
        self.assertEqual(["B", "B"], [item["context"]["player"] for item in targets.values()])
        order = [targets["D"].ref, targets["C"].ref]
        self.send(game, "B", {"action_id": "order", "triggers": order}, valid=False)
        self.send(game, "A", {"action_id": "order", "triggers": order})
        self.assertTrue(all(not item.targets and item.controller == "A" for item in game.state.stack))
        before = self.draws(game, "B")
        for index in range(2):
            choice = self.resolve(game)
            self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
            self.assertEqual(before + index + 1, self.draws(game, "B"))
            view = game.packet("pilot:A", full=True)["decision"]["ctx"]
            self.assertEqual({source.ref, wall.ref}, {row["id"] for row in view["objects"]})
            for seat in "BCD":
                self.assertIsNone(game.packet(f"pilot:{seat}", full=True)["decision"])
            if not index:
                game = self.replay(game, load=True)
                for seat, refs in (("B", [wall.ref]), ("A", []), ("A", [attacks[0].ref]), ("A", [source.ref, wall.ref])):
                    self.send(game, seat, {"action_id": "choose", "objects": refs}, valid=False)
            self.send(game, "A", {"action_id": "choose", "objects": [wall.ref]})
            self.assertEqual((index + 1) * 2, game.state.cards[wall.object_id].counters["+1/+1"])
        self.assertIsNone(self.resolve(game))
        for viewer in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            visible = json.dumps(game.packet(viewer, full=True))
            self.assertTrue(all(ref not in visible for ref in drawn))
        self.assertTrue(all(ref in json.dumps(game.packet("pilot:B", full=True)) for ref in drawn))
        self.replay(game, load=True)

    def test_actual_intervening_life_recheck_tied_declaration_and_walker_only_controls(self):
        for index, case in enumerate(("intervening_failure", "initial_tie", "walker")):
            with self.subTest(case=case):
                game = self.session(1575010 + index)
                source = self.add(game.engine, BREENA)
                body, = self.bodies(game, 1)
                if case == "intervening_failure":
                    change = self.add(game.engine, "Revitalize", seat="B", zone="hand")
                    for payment in range(2):
                        self.add(game.engine, "Plains", seat="B", ref=f"breena-life-change-payment-{payment}")
                    self.assert_closed(game, change)
                elif case == "initial_tie":
                    change = self.add(game.engine, "Lightning Bolt", zone="hand")
                    self.add(game.engine, "Mountain")
                    self.assert_closed(game, change)
                else:
                    walker = self.add(game.engine, "Chandra Nalaar", seat="C")
                    walker.counters["loyalty"] = 6
                life = {"intervening_failure": (5, 36, 38, 42), "initial_tie": (5, 40, 40, 40),
                        "walker": (5, 25, 40, 40)}[case]
                self.start(game, source, life=life)
                self.declared(game, "B", ((body, walker.ref if case == "walker" else "C"),))
                self.assertEqual(int(case == "intervening_failure"), len(game.state.stack))
                if case == "intervening_failure":
                    game = self.replay(game, load=True)
                    self.cast_for(game, "B", change)
                    self.resolve_top(game)
                    self.assertEqual(39, game.state.players["B"].life)
                elif case == "initial_tie":
                    self.cast_for(game, "A", change, ["B"])
                    self.resolve_top(game)
                    self.assertEqual(37, game.state.players["B"].life)
                before = self.draws(game, "B")
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before, self.draws(game, "B"))
                self.assertEqual({}, game.state.cards[source.object_id].counters)
                self.replay(game, load=True)

    def test_actual_attacking_controller_and_opponent_draw_with_no_creature_to_choose(self):
        for index, attacker in enumerate("AB"):
            with self.subTest(attacker=attacker):
                game = self.session(1575020 + index)
                source = self.add(game.engine, BREENA)
                source.acquired_control_turn_count = -1
                body = source if attacker == "A" else self.bodies(game, 1)[0]
                removal = self.add(game.engine, "Unsummon", seat="C", zone="hand")
                self.add(game.engine, "Island", seat="C")
                self.assert_closed(game, removal)
                self.start(game, source, attacker=attacker)
                self.declared(game, attacker, ((body, "C"),))
                trigger, = game.state.stack
                self.assertEqual(("A", attacker, "C", []),
                                 (trigger.controller, trigger.context["player"], trigger.context["defender"], list(trigger.targets)))
                self.cast_for(game, "C", removal, [source.ref])
                self.resolve_top(game)
                self.assertEqual("hand", game.state.cards[source.object_id].zone)
                self.assertEqual([], game.state.players["A"].zones["battlefield"])
                game = self.replay(game, load=True)
                before = self.draws(game, attacker)
                self.assertIsNone(self.resolve(game))
                self.assertEqual(before + 1, self.draws(game, attacker))
                self.replay(game, load=True)

    def test_actual_attacker_or_defender_leaving_keeps_the_correct_independent_result(self):
        for index, departing in enumerate("BC"):
            with self.subTest(departing=departing):
                game = self.session(1575030 + index)
                source = self.add(game.engine, BREENA)
                body, = self.bodies(game, 1)
                self.start(game, source, life=(5, 25, 40, 30))
                self.declared(game, "B", ((body, "C"),))
                self.assertEqual(1, len(game.state.stack))
                self.priority(game, departing)
                self.send(game, departing, {"action_id": "concede", "choices": {"confirm_concede": True}})
                self.assertFalse(game.state.players[departing].in_game)
                game = self.replay(game, load=True)
                before = self.draws(game, "B")
                choice = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
                self.assertEqual(before + int(departing == "C"), self.draws(game, "B"))
                game = self.replay(game, load=True)
                self.send(game, "A", {"action_id": "choose", "objects": [source.ref]})
                self.assertEqual(2, game.state.cards[source.object_id].counters["+1/+1"])
                self.replay(game, load=True)


    def test_original_complete_body_and_live_condition_authority_fail_closed(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime
        from quorune.oracle_ir import compile_oracle_card
        from quorune.rules.attacked_player_life import (
            GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY, grouped_opponent_attack_life_condition,
            grouped_opponent_attack_life_effects,
        )
        from test_controller_creature_keyword_absence import register_card

        card = self.db.lookup(BREENA, fuzzy=False)
        profile = "commander_review"
        opts = {"capability_registry": self.registry, "capability_profile": profile}
        compiled = compile_oracle_card(card, **opts)
        self.assertEqual("exact", compiled.status, compiled.material_residuals)
        keyword, trigger = compiled.faces[0].nodes
        self.assertEqual("Flying", keyword.text)
        self.assertEqual(grouped_opponent_attack_life_condition(), trigger.event_condition)
        self.assertEqual(grouped_opponent_attack_life_effects(), trigger.effects)
        self.assertIsNone(trigger.target_schema)
        report, semantics = register_card(self.db, self.registry, BREENA)
        self.assertTrue(report["strict_capability_ready"], report["blockers"])
        program, = [value for value in semantics.programs_for_oracle(card.oracle_id)
                    if GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY in value.capability_dependencies]
        kept = tuple(cap for cap in program.capability_dependencies if cap != GROUPED_OPPONENT_ATTACK_LIFE_CAPABILITY)
        dropped = replace(program, capability_dependencies=kept, capability_closure=self.registry.closure(kept, profile=profile).to_dict())
        for suspect in (dropped, replace(program, event_condition=None),
                        replace(program, effects=({**program.effects[0], "player": "$controller"}, program.effects[1]))):
            self.assertFalse(bind_semantic_program_runtime(suspect, capability_registry=self.registry, profile=profile)["strict"])
        for old, new in (("one of your opponents", "you"), ("more life", "less life"),
                         ("a creature you control", "target creature you control")):
            altered = replace(card, oracle_text=card.oracle_text.replace(old, new))
            self.assertNotEqual("exact", compile_oracle_card(altered, **opts).status)
        with patch("quorune.compiler.public_trigger_conditions._grouped_opponent_attack_life_binding", return_value=None):
            self.assertEqual(1, len(compile_oracle_card(card, **opts).material_residuals))



if __name__ == "__main__":
    unittest.main()
