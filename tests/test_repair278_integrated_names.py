import json
import unittest

from quorune.record import authoritative_state_hash


class IntegratedNames(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_entry_card_name_static_restrictions import EntryCardNameStaticRestrictionsTests

        class Catalog(EntryCardNameStaticRestrictionsTests):
            pass

        Catalog.setUpClass()
        cls.addClassCleanup(Catalog.tearDownClass)
        cls.fixture = Catalog()

    def check_transitions(self, seed, name, traits, denied):
        f = self.fixture
        game = f.session(seed)
        source = f.add(game.engine, "Meddling Mage", zone="hand")
        f.assert_closed(game, source)
        f.prepare(game, mana={"W": 1, "U": 1})
        f.checkpoint(game)
        f.cast_for(game, "A", source)
        game = f.choose_name(game, source, name, nonland=True, submitted=name.lower())
        restored = f.replay(game, load=True)
        self.assertEqual(name, restored.state.cards[source.object_id].annotations["chosen_name"])

        game = f.session(seed + 1)
        previous = f.register_fixture_cards_on_add
        try:
            f.register_fixture_cards_on_add = False
            needle = f.add(game.engine, "Pithing Needle", zone="hand")
        finally:
            f.register_fixture_cards_on_add = previous
        f.prepare(game, mana={"C": 1})
        f.checkpoint(game)
        f.cast_for(game, "A", needle)
        self.assertEqual("semantic.choice", f.resolve(game).kind)
        game = f.replay(game, load=True)
        before = authoritative_state_hash(game.state)
        private = game.state.cards[game.state.players["D"].zones["hand"][0]].ref
        # Exercise the actual query builder without replacing the reviewed Needle prompt.
        for value, required, expected in (
            (name.lower(), traits, name), (denied, traits, None), (name, ["Land"], None)
        ):
            query = game.engine._semantic_choice_query(
                "A", response={"card_name": value, "required_types": []},
                effect={"op": "choose_card_name", "required_types": required},
            )
            self.assertEqual(expected, query.canonical_card_name(value))
        command = {"action_id": "choose", "card_name": name.lower()}
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertFalse(game.act("pilot:A", dict(command, card_name=name + "s")).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        restored = f.replay(game, load=True)
        self.assertEqual(name, restored.state.cards[needle.object_id].annotations["chosen_name"])
        for seat in "ABC":
            self.assertNotIn(private, json.dumps(restored.packet("pilot:" + seat, full=True)))

    def test_repair278_integrated_names_IntegratedNames_flip(self):
        self.check_transitions(27820140, "Stabwhisker the Odious", ["Legendary", "Creature"], "Nezumi Shortfang")

    def test_meld(self):
        self.check_transitions(27820150, "Chittering Host", ["Creature"], "Island")
