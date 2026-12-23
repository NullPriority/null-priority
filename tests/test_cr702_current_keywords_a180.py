"""Current keyword consumers for CR 702.17–20 and 702.23."""

import scenario_protocol_fixture as scenario
from types import SimpleNamespace
import unittest

import test_declare_attackers_rules as attack_support
import test_trample_assignment_integration as damage_support
from common import load_assets
from quorune.ability_fragments import CombatKeywordTriggerKind, CombatKeywordTriggerSpec
from quorune.aerial_blocking import aerial_block_verdict
from quorune.block_transitions import (
    BlockTransitionAssignment, BlockTransitionEvent, BlockTransitionParticipant,
    derive_block_keyword_trigger_occurrences,
)
from quorune.combat_damage_assignment import CombatDamageAssignmentError
from quorune.combat_damage_engine_adapter import EngineCombatDamageQuery
from quorune.combat_damage_projection import project_combat_damage_assignment
from quorune.combat_evasion import CombatantEvasionCharacteristics, combat_evasion_verdict
from quorune.keyword_abilities import normalized_characteristic_keywords
from quorune.model import CombatState
from quorune.rampage import rampage_resolution_bonus
from quorune.record import authoritative_state_hash, checkpoint_envelope
from quorune.target_protection import (
    TargetProtectionSnapshot, TargetProtectionVerdict, target_protection_verdict,
)
from native_database_fixture import native_database_teardown


class CurrentKeywordTests(unittest.TestCase):
    def test_reach_is_redundant_and_does_not_bypass_other_evasion(self):
        # 702.17a-c. Check the narrow decision and the composed block verdict.
        def creature(*keywords):
            return CombatantEvasionCharacteristics(
                normalized_characteristic_keywords({"keywords": keywords}),
                frozenset(), frozenset({"creature"}), 2,
            )

        bird = creature("flying")
        for labels, expected in (
            ((), False), (("vigilance",), False), (("flying",), True),
            (("reach",), True), (("Reach", "REACH"), True), (("reach", "flying"), True),
        ):
            with self.subTest(blocker=labels):
                blocker = creature(*labels)
                aerial = aerial_block_verdict(bird.keywords, blocker.keywords)
                composed = combat_evasion_verdict(bird, blocker, frozenset())
                self.assertEqual(expected, aerial.allowed)
                self.assertEqual((expected, aerial.reason), (composed.allowed, composed.reason))
        spider = creature("reach", "reach")
        self.assertFalse(combat_evasion_verdict(creature("flying", "shadow"), spider, frozenset()).allowed)
        self.assertTrue(combat_evasion_verdict(spider, creature(), frozenset()).allowed)

    def test_player_and_permanent_shroud_only_use_presence(self):
        # 702.18b. Typed targeting policy, independent of printed player-grant support.
        for player in (True, False):
            for actor in ("A", "B", "C", "D"):
                with self.subTest(player=player, actor=actor):
                    def verdict(*labels):
                        return target_protection_verdict(TargetProtectionSnapshot(
                            acting_controller=actor, protected_controller="B", target_is_player=player,
                            target_keywords=normalized_characteristic_keywords({"keywords": labels}),
                        ))

                    self.assertIs(TargetProtectionVerdict.ALLOWED, verdict())
                    self.assertIs(TargetProtectionVerdict.SHROUD, verdict("Shroud"))
                    self.assertIs(TargetProtectionVerdict.SHROUD, verdict("Shroud", "SHROUD"))
                    self.assertIs(TargetProtectionVerdict.ALLOWED if actor == "B"
                                  else TargetProtectionVerdict.HEXPROOF, verdict("Hexproof"))

    def test_equal_rampage_instances_have_independent_occurrences_and_resolution_counts(self):
        # 702.23a-c. Identical amounts cannot collapse into presence-only keyword sets.
        spec = CombatKeywordTriggerSpec(CombatKeywordTriggerKind.RAMPAGE, 2)
        attacker = BlockTransitionParticipant("a", "a@1", "attack", "A", (spec, spec))
        blockers = tuple(BlockTransitionParticipant(oid, oid + "@1", "block-" + oid, "B", (spec,))
                         for oid in ("x", "y", "z"))
        event = BlockTransitionEvent.create(
            turn_sequence=1, priority_epoch=2, active_player="A", participants=(attacker, *blockers),
            assignments=tuple(BlockTransitionAssignment("a", b.object_id) for b in blockers),
        )
        occurrences = derive_block_keyword_trigger_occurrences(event)
        self.assertEqual(occurrences, derive_block_keyword_trigger_occurrences(event))
        self.assertEqual((), derive_block_keyword_trigger_occurrences(
            event, put_blocking=True, already_blocked=frozenset({"a"}),
        ))
        self.assertEqual(2, len({item.occurrence_id for item in occurrences}))
        self.assertEqual({0, 1}, {item.instance_index for item in occurrences})
        self.assertEqual(["a", "a"], [item.source.object_id for item in occurrences])
        cards = {"a": SimpleNamespace(zone="battlefield", object_id="a",
                                      logical_object_id="a@1", phased_out=False)}
        cards.update({oid: SimpleNamespace(zone="battlefield", phased_out=False, blocking="a")
                      for oid in ("x", "y", "z")})
        host = SimpleNamespace(state=SimpleNamespace(
            cards=cards, combat=SimpleNamespace(blockers={"a": ["x", "y", "z"]}),
        ))
        first, second = occurrences
        self.assertEqual(4, rampage_resolution_bonus(host, first))
        cards["y"].phased_out = True
        self.assertEqual(2, rampage_resolution_bonus(host, second))
        cards["z"].zone = "exile"
        self.assertEqual(0, rampage_resolution_bonus(host, second))
        cards["y"].phased_out = False
        cards["a"].logical_object_id = "a@2"
        self.assertEqual(0, rampage_resolution_bonus(host, second))


class AttackKeywordsTests(unittest.TestCase):
    damage = damage_support.TrampleAssignmentIntegrationTests
    session = damage.session
    creature = staticmethod(damage.creature)
    combat = staticmethod(damage.combat)
    assert_replay = damage.assert_replay

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_vigilance_changes_tapping_only_after_legal_declaration(self):
        # 702.20a-c. Multiple instances cannot legalize attacking while tapped.
        session = self.session(70220081, players=4)
        engine = session.engine
        session.state.phase_index = 5
        session.state.step = "declare_attackers"
        session.state.combat = CombatState()
        token = attack_support.DeclareAttackersRuleTests.token
        plain = token(engine, "Ordinary")
        single = token(engine, "Single", keywords=("Haste", "Vigilance"))
        double = token(engine, "Double", keywords=("Haste", "Vigilance", "Vigilance"))
        tapped = token(engine, "Unavailable", keywords=("Haste", "Vigilance"), tapped=True)
        engine._issue_attackers()
        session.initial_checkpoint = checkpoint_envelope(session.state)
        attacks = {plain.ref: "B", single.ref: "C", double.ref: "D"}
        before = authoritative_state_hash(session.state)
        for seat, choices in (("C", attacks), ("A", {**attacks, tapped.ref: "B"})):
            result = scenario.rejected_action(self, session.act, "pilot:" + seat, {"a": "attack", "atk": choices})
            self.assertEqual(before, authoritative_state_hash(session.state))
        result = scenario.accepted_action(self, session.act, "pilot:A", {"a": "attack", "atk": attacks})
        self.assertEqual([True, False, False, True],
                         [session.state.cards[c.object_id].tapped for c in (plain, single, double, tapped)])
        self.assertEqual({plain.object_id: "B", single.object_id: "C", double.object_id: "D"},
                         session.state.combat.attackers)
        self.assert_replay(session, "vigilance-seats", 1)

    def test_trample_requires_remaining_lethal_and_rejects_foreign_spill(self):
        # 702.19a,b,g. A trampling blocker gets no equivalent permission.
        session = self.session(70219091, players=4)
        engine = session.engine
        attacker = self.creature(engine, "A", "Charging", power=7, toughness=6,
                                 keywords=("Trample", "Trample"))
        blocker = self.creature(engine, "B", "Holding", power=2, toughness=4, keywords=("Trample",))
        attacker.attacking = "B"
        blocker.blocking = attacker.object_id
        blocker.marked_damage = 2
        self.combat(engine, {attacker.object_id: "B"}, {attacker.object_id: [blocker.object_id]})
        query = EngineCombatDamageQuery(engine)
        defense = project_combat_damage_assignment(query, "B")
        self.assertEqual((), defense.trample_sources)
        self.assertEqual([attacker.ref], defense.projected_options()[blocker.ref]["targets"])
        self.assertEqual(1, len(project_combat_damage_assignment(query, "A").trample_sources))
        engine._begin_combat_damage()
        session.initial_checkpoint = checkpoint_envelope(session.state)

        def assign(blocked, seat):
            return session.act("pilot:A", {"a": "dmg", "assignments": [
                {"source": attacker.ref, "target": blocker.ref, "amount": blocked},
                {"source": attacker.ref, "target": seat, "amount": 7 - blocked},
            ]})

        before = authoritative_state_hash(session.state)
        for amount, seat in ((1, "B"), (2, "C")):
            denied = scenario.rejected_action(self, assign, amount, seat)
            self.assertEqual(before, authoritative_state_hash(session.state))
        for seat in ("B", "C", "D"):
            self.assertIsNone(session.packet("pilot:" + seat, full=True)["decision"])
        accepted = scenario.accepted_action(self, assign, 2, "B")
        self.assertEqual([40, 35, 40, 40], [session.state.players[seat].life for seat in "ABCD"])
        self.assert_replay(session, "marked-trample", 1)

    def test_blocked_without_remaining_blockers_and_no_controller_substitution(self):
        # 702.19d,f. A blocked row remains present even after its last blocker left.
        for labels in ((), ("Trample",), ("Trample", "Trample")):
            with self.subTest(labels=labels):
                session = self.session(70219092, players=3)
                engine = session.engine
                source = self.creature(engine, "A", "Survivor", power=6, toughness=6, keywords=labels)
                source.attacking = "B"
                self.combat(engine, {source.object_id: "B"}, {source.object_id: []})
                query = EngineCombatDamageQuery(engine)
                proposal = project_combat_damage_assignment(query, "A")
                self.assertEqual(("B",) if labels else (), proposal.sources[0].targets)
                target = engine.create_token("B", name="Walker", characteristics={
                    "type_line": "Token Planeswalker — Test", "loyalty": "2",
                })[0]
                walker = engine._resolve_object("A", target, zones={"battlefield"})
                source.attacking = walker.ref
                self.combat(engine, {source.object_id: walker.ref}, {source.object_id: []},
                            target_context={source.object_id: {
                                "target": walker.ref, "defending_player": "B", "kind": "planeswalker",
                                "logical_object_id": walker.logical_object_id,
                            }})
                proposal = project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")
                self.assertEqual((walker.ref,) if labels else (), proposal.sources[0].targets)
                with self.assertRaises(CombatDamageAssignmentError):
                    proposal.validate([{"source": source.ref, "target": "B", "amount": 6}])
                engine.move_card(walker.object_id, "graveyard")
                stranded = project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")
                self.assertEqual((), stranded.sources[0].targets)
                self.assertEqual((), stranded.trample_sources)

    def test_lethal_is_per_blocker_and_other_attackers_can_contribute(self):
        # 702.19b. A shared blocker receives two damage from a second attacker.
        # Extra damage on it never pays the lethal requirement of another.
        game = self.session(70219093, players=3)
        engine = game.engine
        trampler = self.creature(engine, "A", "Trampler", power=6, toughness=7, keywords=("Trample",))
        ally = self.creature(engine, "A", "Ally", power=2, toughness=4)
        shared = self.creature(engine, "B", "Shared", power=1, toughness=4)
        other = self.creature(engine, "B", "Other", power=1, toughness=3, keywords=("Indestructible",))
        trampler.attacking = ally.attacking = "B"
        shared.blocking = other.blocking = trampler.object_id
        self.combat(engine, {trampler.object_id: "B", ally.object_id: "B"},
                    {trampler.object_id: [shared.object_id, other.object_id], ally.object_id: [shared.object_id]})
        before = authoritative_state_hash(game.state)
        proposal = project_combat_damage_assignment(EngineCombatDamageQuery(engine), "A")

        def rows(first, second, excess):
            return [
                {"source": src.ref, "target": target, "amount": amount}
                for src, target, amount in (
                    (trampler, shared.ref, first), (trampler, other.ref, second),
                    (trampler, "B", excess), (ally, shared.ref, 2),
                ) if amount
            ]

        for invalid in (rows(3, 2, 1), rows(1, 4, 1)):
            with self.assertRaisesRegex(CombatDamageAssignmentError, "lethal"):
                proposal.validate(invalid)
        valid = rows(2, 3, 1)
        self.assertEqual(1, sum(item.amount for item in proposal.validate(valid) if item.target == "B"))
        self.assertCountEqual(proposal.validate(valid), proposal.validate(list(reversed(valid))))
        # Assigning everything to one blocker is legal if nothing spills.
        self.assertEqual(8, sum(item.amount for item in proposal.validate(rows(6, 0, 0))))
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_ordinary_noncombat_damage_never_uses_trample(self):
        # 702.19a. An explicit damage instruction has no combat spill recipient.
        for labels in ((), ("Trample",), ("Trample", "Trample")):
            with self.subTest(labels=labels):
                game = self.session(70219094, players=3)
                engine = game.engine
                source = self.creature(engine, "A", "Dealer", power=6, toughness=6, keywords=labels)
                target = self.creature(engine, "B", "Recipient", power=1, toughness=2,
                                       keywords=("Indestructible",))
                engine.apply_effect({"op": "damage", "source": source.ref,
                                     "target": target.ref, "amount": 6}, actor="A")
                self.assertEqual(6, game.state.cards[target.object_id].marked_damage)
                self.assertEqual(40, game.state.players["B"].life)
                self.assertEqual(40, game.state.players["C"].life)

    def test_unrepresented_trample_variant_is_not_flattened_by_keyword_sharing(self):
        # Negative guard only. This does not establish 702.19c/e behavior.
        from quorune.rules.combat_keyword_share import shared_creature_keywords

        host = SimpleNamespace(_effective_card_data=lambda labels, **kwargs: {"keywords": labels})
        self.assertEqual(("Trample",), shared_creature_keywords(host, [("Trample",), ("Trample",)]))
        for labels in (("Trample over planeswalkers",), ("Trample", "Trample over planeswalkers")):
            with self.assertRaisesRegex(ValueError, "assignment owner"):
                shared_creature_keywords(host, [labels])
