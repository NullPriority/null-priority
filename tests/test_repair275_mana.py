import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import test_bounded_hand_casts as runtime
from quorune.battlefield_mana_value_query import permanent_mana_value_matches
from quorune.carddb import _catalog_mana_value
from quorune.errors import GameRuleError
from quorune.mana_value_filter import ManaValueFilter, ManaValueComparison
from quorune.rules.face_characteristic_values import printed_face_mana_value
from quorune.rules.symbol_mana_value import mana_value_of_cost


class ManaFacts(unittest.TestCase):
    def test_catalog_and_current_cost(self):
        for cost, expected in (("{HW}", .5), ("{X}{X}{U}", 1), ("{2}{U}{R}", 4)):
            face = {"mana_cost": cost}
            self.assertEqual(expected, printed_face_mana_value(face))
            self.assertEqual(expected, _catalog_mana_value(face, has_faces=False))
        self.assertEqual(7, mana_value_of_cost("{X}{X}{U}", x_value=3))
        split = dict(layout="split", card_faces=[{"mana_cost": "{HW}"}, {"mana_cost": "{2/U}"}])
        self.assertEqual(2.5, _catalog_mana_value(split, has_faces=True))
        for metadata, expected in ((dict(cmc=0, mana_value=3), 0), (dict(mana_value=3), 3)):
            self.assertEqual(expected, _catalog_mana_value(dict(metadata, mana_cost="bad"), has_faces=False))
        with self.assertRaises(GameRuleError):
            _catalog_mana_value(dict(mana_cost="{U}junk"), has_faces=False)

    def test_bound_rejects_invalid_facts(self):
        query = SimpleNamespace(permanent_mana_value_max=1)
        bound = ManaValueFilter(ManaValueComparison.AT_MOST, 1)
        for value in (True, -1, float("nan"), float("inf")):
            self.assertFalse(permanent_mana_value_matches(SimpleNamespace(mana_value=value), query))
            with self.assertRaises(ValueError):
                bound.matches(value)
            with self.assertRaises(ValueError):
                printed_face_mana_value(dict(cmc=value))
        self.assertTrue(permanent_mana_value_matches(SimpleNamespace(mana_value=.5), query))
        self.assertTrue(bound.matches(.5))


class CastControls(unittest.TestCase):
    def test_command_tax_land_and_zero(self):
        for cost in ("", "{0}"):
            with self.subTest(cost=cost), tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                fixture = root / "commands.json"
                data = json.loads((runtime.ROOT / "tests/fixtures/bound-effect-program-cards.json").read_text(encoding="utf8"))
                commander = next(c for c in data["cards"] if c["name"] == "Generic Bound Commander")
                commander.update(mana_cost=cost, cmc=0, colors=[])
                fixture.write_text(json.dumps(data), encoding="utf8")
                db = root / "cards.sqlite3"
                runtime.build_fixture_database([fixture, runtime.FIXTURE], db)
                case = runtime.BoundedHandCastRuntimeTests()
                case.registry = runtime.load_default_capability_registry()
                case.deck = runtime.DeckDefinition("Cost controls", [
                    runtime.DeckEntry("Generic Bound Commander", 1, "commander"),
                    runtime.DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])
                case.db = runtime.CardDatabase(db)
                try:
                    game = case.start(928275)
                    source, = (c for c in game.state.cards.values() if c.owner == "A" and c.is_commander)
                    game.state.players["A"].commander_casts[source.oracle_id] = 1
                    land = case.add(game.engine, "Plains", zone="hand")
                    case.ready_with(game, dict.fromkeys("CWUBRG", 1))
                    case.priority(game, "A")
                    result = game.act("pilot:A", {"action_id": "play-land:" + land.ref})
                    self.assertTrue(result.ok, result.summary)
                    self.assertEqual("battlefield", game.state.cards[land.object_id].zone)
                    case.priority(game, "A")
                    actions = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                    action = "cast:" + source.ref
                    self.assertEqual(bool(cost), any(row["id"] == action for row in actions))
                    if cost:
                        case.cast(game, source)
                        self.assertEqual("stack", game.state.cards[source.object_id].zone)
                    else:
                        case.reject(game, {"action_id": action, "pay": "auto", "targets": []}, "A")
                    self.assertEqual(4 if cost else 6, sum(game.state.players["A"].mana_pool.values()))
                    case.replay(game, load=True)
                finally:
                    case.db.close()

    def test_waiver_and_tokens(self):
        class LocalCase(runtime.BoundedHandCastRuntimeTests):
            pass

        case = LocalCase()
        case.setUpClass()
        try:
            game = case.start(928276)
            source = case.add(game.engine, "Sram's Expertise", zone="hand")
            child = case.add(game.engine, "Ancestral Vision", zone="hand")
            case.ready_with(game, dict(C=2, W=2, U=0, B=0, R=0, G=0))
            case.reject(game, {"action_id": "cast:" + child.ref, "targets": ["A"], "pay": "auto"}, "A")
            case.cast(game, source)
            options = case.hand_offer(game)
            tokens = [c for c in game.state.cards.values() if c.zone == "battlefield" and c.object_kind == "token"]
            self.assertEqual(3, len(tokens))
            for token in tokens:
                data = game.engine._effective_card_data(token)
                self.assertFalse(data.get("mana_cost"))
                self.assertEqual(0, data["mana_value"])
                self.assertNotIn(token.ref, [o["card"] for o in options])
            case.choose_hand(game, next(o for o in options if o["card"] == child.ref), targets=["A"])
            self.assertEqual("stack", game.state.cards[child.object_id].zone)
            self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
            case.replay(game, load=True)
        finally:
            case.tearDownClass()
