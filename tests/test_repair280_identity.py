import json
import sqlite3
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from quorune.ability_fragment_host import AbilityFragmentHostMixin
from quorune.carddb import CardDatabase, build_card_database, file_sha256
from quorune.carddb_characteristics import custom_copyable_characteristics, same_rules_name
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.recipient_modifier_model import same_name_objects


class IdentityTests(unittest.TestCase):
    def test_catalog_projection(self):
        with TemporaryDirectory() as folder:
            source, rulings, db = (Path(folder) / name for name in ("cards", "rulings", "db"))
            source.write_text(json.dumps(dict(name="Bird", oracle_id="bird", type_line="Creature",
                                              oracle_text="Flying", printed_text="Haste")) + "\n")
            rulings.write_bytes(b"")
            pin = file_sha256(source)
            build_card_database(source, rulings, db, expected_oracle_sha256=pin)
            with CardDatabase(db, expected_oracle_sha256=pin) as reader:
                self.assertEqual("Flying", reader.by_oracle_id("bird").oracle_text)
                local = reader.connection
                local.execute("UPDATE cards SET faces_json='[{}]'")
                with self.assertRaises(ValueError):
                    reader.by_oracle_id("bird")
                local.rollback()
                self.assertEqual("Flying", reader.by_oracle_id("bird").oracle_text)
                writer = sqlite3.connect(db)
                try:
                    writer.execute("UPDATE cards SET oracle_text='Haste'")
                    writer.commit()
                finally:
                    writer.close()
                with self.assertRaises(ValueError):
                    reader.by_oracle_id("bird")

    def test_token_and_spell(self):
        class Host(AbilityFragmentHostMixin):
            def _copyable_characteristics(self, card):
                return card.annotations["token_characteristics"]

        physical = dict(artist_credit="Ink", printed_power="3", printed_oracle_text="Haste",
                        set_symbol="Star", printed_name="Another", illustration_credit="Ink")
        values = dict(physical, name="Bird", power="2", keywords=["Flying"])
        source = SimpleNamespace(printed_name="Label", annotations={"token_characteristics": values})
        for projection in (custom_copyable_characteristics(source), Host()._spell_copy_characteristics(source)):
            self.assertTrue(set(physical).isdisjoint(projection))
            self.assertEqual(("Bird", "2", ["Flying"]),
                             (projection["name"], projection["power"], projection["keywords"]))
            projection["keywords"].clear()
        self.assertEqual(["Flying"], values["keywords"])

    def test_common_name(self):
        a, b, c, d = (ContinuousObjectIdentity(x, "live-" + x) for x in "abcd")
        names = (("Blue", "Red"), ("Green", "blue"), ("BLUE", "Green"), ())
        members = same_name_objects([{"identity": identity.to_dict(), "names": list(group)}
                                     for identity, group in zip((a, b, c, d), names)])
        self.assertTrue(same_rules_name(*names[:3]))
        self.assertTrue(members[a] & members[b] & members[c])
        self.assertFalse(same_rules_name(names[0], names[1], ("Green", "Red")))
        self.assertFalse(same_rules_name((), ()))
        self.assertFalse(members[d])

    def scene_fixture(self, case):
        class Scene(case):
            pass

        Scene.setUpClass()
        self.addCleanup(Scene.tearDownClass)
        return Scene()

    def test_acquired_source(self):
        from tests.test_battlefield_activation_grants import BattlefieldActivationGrantTests, SOURCE

        fixture = self.scene_fixture(BattlefieldActivationGrantTests)
        game = fixture.session(2802015)
        recipient = fixture.add(game.engine, SOURCE)
        frog = fixture.add(game.engine, "Spore Frog")
        other = fixture.add(game.engine, "Spore Frog", ref="same-name-copy")
        other.annotations["copy_overrides"] = dict(game.engine._copyable_characteristics(other),
                                                    name=SOURCE.upper())
        fixture.prepare(game)
        fixture.checkpoint(game)
        sacrifice, = [ability for ability in fixture.grants(game, recipient) if ability.sacrifice_source]
        fixture.accept(game, "A", f"activate:{recipient.ref}:{sacrifice.ability_id}")
        self.assertEqual("graveyard", game.state.cards[recipient.object_id].zone)
        for donor in (frog, other):
            self.assertEqual("battlefield", game.state.cards[donor.object_id].zone)
        fixture.replay(game, load=True)

    def test_quality(self):
        from tests.test_attack_counter_unblockable import AttackCounterUnblockableTests

        fixture = self.scene_fixture(AttackCounterUnblockableTests)
        game, source, target, idle, _, _ = fixture.scene(28011312)
        self.assertTrue(fixture.choose(game, [target.ref]).ok)
        self.assertIsNone(fixture.resolve(game))
        self.assertEqual({target.ref}, fixture.restriction_refs(game))
        for creature in (target, idle):
            current = game.state.cards[creature.object_id]
            self.assertFalse(game.engine._effective_ability_fragments(current))
            self.assertFalse(game.engine._activated_abilities(current))
        fixture.replay(game, load=True)
