# Direct CR 702 witnesses for the private readiness review.

from dataclasses import replace
import unittest

from quorune.card_programs.runtime import _FixedPublicStateSnapshotResolver
from quorune.continuous_conditions import (
    FixedPublicStateConditionKind,
    FixedPublicStateConditionSpec,
)
from quorune.rules.player_speed_model import SpeedIncrease, player_speed
from quorune.rules.player_speed_state import commit_speed_increase
from quorune.soulbond_model import SoulbondError
from tests import test_fixed_combat_entry_keyword_lifecycles as combat
from tests import test_soulbond as bonds


class ResolutionEligibilityTests(unittest.TestCase):
    def test_each_soulbond_endpoint_must_still_qualify(self):
        fixture = bonds.SoulbondPairModelTests()
        objects = fixture.objects()
        pair = fixture.pair(objects)
        self.assertEqual(objects[1].identity, pair.partner_of(objects[0].identity))
        for index in (0, 1):
            for change in (dict(controller="B"), dict(is_creature=False),
                           dict(on_battlefield=False)):
                with self.subTest(endpoint=index, change=change):
                    changed = list(objects)
                    changed[index] = replace(objects[index], **change)
                    with self.assertRaisesRegex(SoulbondError, "currently be eligible"):
                        fixture.pair(changed)


class CurrentStateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        runtime = combat.FixedCombatEntryKeywordLifecycleRuntimeTests
        runtime.setUpClass()
        cls.addClassCleanup(runtime.tearDownClass)
        cls.fixture = runtime()

    def test_absent_speed_reads_zero_without_starting_and_increases_by_amount(self):
        engine = self.fixture.session(2150901).engine
        body = self.fixture.add_card(
            engine, name="Generic Returning Attacker", ref="body", zone="battlefield"
        )
        player = engine.state.players["A"]
        condition = FixedPublicStateConditionSpec(
            FixedPublicStateConditionKind.CONTROLLER_MAX_SPEED
        )
        resolver = _FixedPublicStateSnapshotResolver(engine.state, None, None)
        self.assertIsNone(player_speed(player))
        before = resolver.snapshot(body, condition)
        self.assertEqual(0, before.controller_speed)
        self.assertFalse(condition.matches(before))
        self.assertIsNone(player_speed(player))
        for increase, expected in ((3, 3), (1, 4)):
            commit_speed_increase(engine, SpeedIncrease("A", increase))
            current = resolver.snapshot(body, condition)
            self.assertEqual(expected, player_speed(player))
            self.assertEqual(expected, current.controller_speed)
            self.assertEqual(expected == 4, condition.matches(current))
        self.assertIsNone(player_speed(engine.state.players["B"]))

    def test_web_slinging_rejects_untapped_or_foreign_returns_before_payment(self):
        game = self.fixture.session(2150902)
        engine = game.engine
        spell = self.fixture.add_card(
            engine, name="Generic Web-Slinging Adept", ref="web"
        )
        for ref, seat, tapped in (("legal", "A", True), ("ready", "A", False),
                                  ("foreign", "B", True)):
            body = self.fixture.add_card(
                engine, name="Generic Returning Attacker",
                ref=ref, zone="battlefield", seat=seat,
            )
            body.tapped = tapped
        engine.state.players["A"].mana_pool.update({"C": 1, "G": 1})
        self.fixture.prepare_main(game)
        action = self.fixture.cast_action(engine, spell)
        command = dict(action_id=action["id"], cost_option="web-slinging", pay="auto")
        before = combat.authoritative_state_hash(game.state)
        for ref in ("ready", "foreign"):
            result = game.act("pilot:A", dict(command, return_cards=[ref]))
            self.assertFalse(result.ok)
            self.assertEqual(before, combat.authoritative_state_hash(game.state))
        result = game.act("pilot:A", dict(command, return_cards=["legal"]))
        self.assertTrue(result.ok, result.summary)
        self.assertEqual("hand", game.state.cards["fixture:legal"].zone)
        self.assertEqual("stack", game.state.cards[spell.object_id].zone)

    def test_sneak_requires_own_blockers_window_and_unblocked_attacker(self):
        for step, active, blocked in (
            ("declare_attackers", "A", False),
            ("declare_blockers", "B", False),
            ("declare_blockers", "A", True),
            ("declare_blockers", "A", False),
        ):
            with self.subTest(step=step, active=active, blocked=blocked):
                game = self.fixture.session(2150903)
                engine = game.engine
                spell = self.fixture.add_card(engine, name="Generic Sneak Adept", ref="spy")
                defender = "B" if active == "A" else "A"
                attacker = self.fixture.add_card(
                    engine, name="Generic Returning Attacker", ref="runner",
                    seat=active, zone="battlefield",
                )
                attacker.attacking = defender
                oid = attacker.object_id
                state = engine.state
                state.active_player = active
                state.started = True
                state.phase = "combat"
                state.step = step
                state.combat = combat.CombatState(
                    attackers_declared=True, blockers_declared=step == "declare_blockers",
                    had_attacking_creature=True, attackers={oid: defender},
                    attack_target_context={oid: dict(target=defender, kind="player",
                                                     defending_player=defender)},
                    defending_players=[defender],
                )
                if blocked:
                    blocker = self.fixture.add_card(
                        engine, name="Generic Returning Attacker", ref="blocker",
                        seat=defender, zone="battlefield",
                    )
                    state.combat.blockers[oid] = [blocker.object_id]
                state.players["A"].mana_pool.update({"C": 1, "B": 1})
                engine.permissions.invalidate_current()
                engine._grant_priority("A")
                engine.pump()
                before = combat.authoritative_state_hash(state)
                result = game.act("pilot:A", dict(
                    action_id="cast:" + spell.ref, cost_option="sneak",
                    return_cards=[attacker.ref], pay="auto",
                ))
                if active == "A" and step == "declare_blockers" and not blocked:
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("hand", game.state.cards[oid].zone)
                else:
                    self.assertFalse(result.ok)
                    self.assertEqual(before, combat.authoritative_state_hash(game.state))


class ClassCounterTests(unittest.TestCase):
    def test_level_counters_do_not_pay_for_or_advance_class_designations(self):
        from tests import test_class_lifecycle as classes

        runtime = classes.ClassLifecycleRuntimeTests
        runtime.setUpClass()
        self.addCleanup(runtime.tearDownClass)
        fixture = runtime()
        game = fixture.session(2150904)
        source = fixture.add_class(game)
        source.counters["level"] = 3
        fixture.prepare_priority(game)
        self.assertIsNone(source.class_level)
        self.assertEqual(["Hexproof"], game.engine._effective_card_data(source)["keywords"])
        fixture.activate(game, source, 2)
        fixture.resolve_top(game.engine)
        self.assertEqual(2, source.class_level)
        self.assertEqual(3, source.counters["level"])
        del source.counters["level"]
        self.assertEqual(2, source.class_level)
        self.assertEqual(["Hexproof", "Lifelink"],
                         game.engine._effective_card_data(source)["keywords"])
