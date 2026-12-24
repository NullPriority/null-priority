from unittest import TestCase
from unittest.mock import patch

import test_closure273_join_target as fixtures
import test_impl247_11 as prior
from quorune import trigger_processing
from quorune.errors import GameRuleError
from quorune.selection.copy_targets import TargetChange, prepare_copy_targets
from quorune.abilities import parse_activated_abilities
from quorune.rules.activation.graveyard_copy import activation_public_targets
from types import SimpleNamespace


class TargetTests(TestCase):
    fixture = fixtures.TargetTests.fixture
    setUpClass = classmethod(fixture.setUpClass.__func__)
    tearDownClass = classmethod(fixture.tearDownClass.__func__)
    make_session = fixture.make_session
    card = staticmethod(fixture.card)

    def test_assignment(self):
        engine = self.make_session().engine
        cards = [self.card(engine, "A", name) for name in ("Birds of Paradise", "Bloom Tender")]
        for card in cards:
            engine.move_card(card.object_id, "battlefield", controller="A")
        a, b = (card.ref for card in cards)
        schema = {"groups": [{"id": key, "count": 1, "creature": True} for key in "xy"]}
        snapshots = {r: engine._target_snapshot(r) for r in (a, b)}

        def assign(policy, values):
            return prepare_copy_targets(
                engine, actor="A", schema=schema, modes=(), source_ref=None,
                original_targets=[a, b], original_groups={"x": [a], "y": [b]},
                original_snapshots=snapshots, submitted=values, change=policy,
            ).targets

        self.assertEqual(assign(TargetChange.ALL, [b, a]), (b, a))
        self.assertEqual(assign(TargetChange.ONE, [b, b]), (b, b))
        self.assertEqual(assign(TargetChange.ANY, [b, a]), (b, a))
        self.assertEqual(assign(TargetChange.RESELECT, [{"ref": a}, b]), (a, b))
        for policy, values in ((TargetChange.ONE, [b, a]), (TargetChange.ALL, [b, b]),
                               (TargetChange.ANY, [{"ref": a}, b]), (TargetChange.ALL, [b, "A"])):
            with self.assertRaises(GameRuleError):
                assign(policy, values)
        snapshots[a] = {**snapshots[a], "ref": b}
        for policy in TargetChange:
            with self.assertRaisesRegex(GameRuleError, "contradicts"):
                assign(policy, [{"ref": a}, b])

    def test_equip(self):
        engine = self.make_session().engine
        source = self.card(engine, "A", "Force of Vigor")
        own = self.card(engine, "A", "Birds of Paradise")
        other = self.card(engine, "A", "Bloom Tender")
        for card, actor in ((own, "A"), (other, "B")):
            engine.move_card(card.object_id, "battlefield", controller=actor)
        ability = parse_activated_abilities(card_name="Review Equipment", oracle_text="Equip {2}",
                                            keywords=("Equip",))[0]
        schema = dict(ability.target_schema)
        program = SimpleNamespace(target_schema=schema, effects=[])
        public = activation_public_targets(engine, "A", source, ability, program, schema)
        self.assertIn(own.ref, public["legal_refs"])
        self.assertNotIn(other.ref, public["legal_refs"])
        self.assertEqual([own.ref], engine._validate_semantic_targets("A", program, [own.ref])[0])
        with self.assertRaises(GameRuleError):
            engine._validate_semantic_targets("A", program, [other.ref])


class AuraTests(TestCase):
    support = fixtures.AuraTests.support
    setUpClass = classmethod(support.setUpClass.__func__)
    tearDownClass = classmethod(support.tearDownClass.__func__)
    make_session = support.make_session
    card = staticmethod(support.card)
    fixture = support.fixture

    def test_cast_only(self):
        session, spell, target, records = self.fixture()
        engine = session.engine
        engine.state.players["A"].mana_pool["U"] = 1
        with patch.object(trigger_processing, "collect_ward_occurrences",
                          wraps=trigger_processing.collect_ward_occurrences) as ward:
            with records:
                engine._cast("A", {"card": spell.ref, "targets": [target.ref],
                                   "pay": "manual", "payment": {"U": 1}})
                self.assertEqual([[target.ref]], [list(c.args[1].targets) for c in ward.call_args_list])
            ward.reset_mock()
            fixtures.AuraTests.test_shroud_blocks_cast_but_not_attachment(self)
            self.assertFalse(any(c.args[1].targets for c in ward.call_args_list))


class WordingTests(TestCase):
    def test_player(self):
        case = prior.PlayerWordingTests("test_you_draw_under_shroud_but_target_player_cannot_be_you")
        self.addCleanup(case.doCleanups)
        seen = []
        collect = trigger_processing.collect_ward_occurrences

        def observe(host, item, **options):
            result = collect(host, item, **options)
            seen.append((tuple(item.targets), tuple(result)))
            return result

        with patch.object(trigger_processing, "collect_ward_occurrences", observe):
            case.test_you_draw_under_shroud_but_target_player_cannot_be_you()
        self.assertIn((("C",), ()), seen)
        self.assertTrue(all(refs in ((), ("C",)) and not wards for refs, wards in seen))
