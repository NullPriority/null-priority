"""Focused CR 301-307 card-type casting, resolution, and Equipment attachment tests (B15)."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from common import ROOT
import test_event_spell_copy as native
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from scripts.build_test_database import build_fixture_database


class B15CardTypeRulesTests(unittest.TestCase):
    """CR 301.1, 301.2, 301.5, 303.1, 303.2 behavioral witnesses."""

    register_fixture_cards_on_add = True
    session = native.EventSpellCopyNativeTests.session
    add = native.EventSpellCopyNativeTests.add
    prepare = native.EventSpellCopyNativeTests.prepare
    cast_for = native.EventSpellCopyNativeTests.cast_for
    action = native.EventSpellCopyNativeTests.action
    until = native.EventSpellCopyNativeTests.until
    finish = native.EventSpellCopyNativeTests.finish
    priority = native.EventSpellCopyNativeTests.priority
    checkpoint = native.EventSpellCopyNativeTests.checkpoint
    resolve = native.EventSpellCopyNativeTests.resolve
    replay = native.EventSpellCopyNativeTests.replay

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        fixtures = ROOT / "tests/fixtures"
        path = Path(cls.temporary.name) / "b15-card-types.sqlite3"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "all-kind-counter-cards.json",
                fixtures / "ability-kind-cost-modifier-cards.json",
                fixtures / "event-spell-copy-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B15 card types",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _offer(self, session, seat, card, action):
        self.priority(session, seat)
        rows = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in rows if row.get("card") == card.ref and row.get("action") == action), None)

    def _refused_cast(self, game, seat, card, targets=()):
        before = authoritative_state_hash(game.state)
        result = game.act(
            f"pilot:{seat}",
            {"action_id": f"cast:{card.ref}", "pay": "auto", "targets": list(targets)},
        )
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(game.state))

    def test_b15_artifact_cast_timing_stack_resolution_and_replay(self):
        """CR 301.1 & 301.2: artifact casts at sorcery speed using stack, resolves to battlefield under controller."""
        game = self.session(15030101)
        artifact = self.add(game.engine, "Sol Ring", zone="hand")
        second = self.add(game.engine, "Sol Ring", zone="hand", ref="second-artifact")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        game.state.players["B"].mana_pool["R"] = 1
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)

        # Contrary: non-active player without priority cannot cast artifact.
        self.priority(game, "A")
        self._refused_cast(game, "B", bolt, ["D"])

        # Positive: active player casts artifact during main phase with empty stack & priority.
        self.cast_for(game, "A", artifact)
        self.assertEqual("stack", game.state.cards[artifact.object_id].zone)
        self.assertEqual([(artifact.object_id, "A")], [(x.card_object_id, x.controller) for x in game.state.stack])

        # Contrary: cannot cast another artifact while stack is non-empty.
        self.assertIsNone(self._offer(game, "A", second, "cast"))
        self._refused_cast(game, "A", second)

        # Interaction: opponent responds with instant; stack resolves LIFO, then artifact enters under A.
        self.priority(game, "B")
        life_d = game.state.players["D"].life
        self.cast_for(game, "B", bolt, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life_d - 3, game.state.players["D"].life)
        current = game.state.cards[artifact.object_id]
        self.assertEqual(("battlefield", "A"), (current.zone, current.controller))
        self.replay(game, load=True)

    def test_b15_enchantment_cast_timing_stack_resolution_and_replay(self):
        """CR 303.1 & 303.2: enchantment casts at sorcery speed using stack, resolves to battlefield under controller."""
        game = self.session(15030301)
        enchantment = self.add(game.engine, "Glorious Anthem", zone="hand")
        second = self.add(game.engine, "Glorious Anthem", zone="hand", ref="second-enchantment")
        bolt = self.add(game.engine, "Lightning Bolt", seat="B", zone="hand")
        game.state.players["B"].mana_pool["R"] = 1
        self.prepare(game, mana={"W": 4, "C": 4})
        self.checkpoint(game)

        # Positive: active player casts enchantment during main phase with empty stack & priority.
        self.priority(game, "A")
        self.cast_for(game, "A", enchantment)
        self.assertEqual("stack", game.state.cards[enchantment.object_id].zone)
        self.assertEqual([(enchantment.object_id, "A")], [(x.card_object_id, x.controller) for x in game.state.stack])

        # Contrary: cannot cast another enchantment while stack is non-empty.
        self.assertIsNone(self._offer(game, "A", second, "cast"))
        self._refused_cast(game, "A", second)

        # Interaction: opponent responds with instant, then enchantment resolves onto battlefield under A.
        self.priority(game, "B")
        life_d = game.state.players["D"].life
        self.cast_for(game, "B", bolt, ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(life_d - 3, game.state.players["D"].life)
        current = game.state.cards[enchantment.object_id]
        self.assertEqual(("battlefield", "A"), (current.zone, current.controller))
        self.replay(game, load=True)

    def test_b15_equipment_cannot_attach_to_noncreature(self):
        """CR 301.5: Equipment can attach to a creature and cannot legally attach to a non-creature."""
        from quorune.abilities import parse_activated_abilities
        from quorune.attachments import attach_objects
        from quorune.errors import GameRuleError

        game = self.session(15030105)
        engine = game.engine
        equip = self.add(engine, "Bonesplitter")
        creature = self.add(engine, "Isamaru, Hound of Konda")
        noncreature = self.add(engine, "Sol Ring")
        self.prepare(game, mana={"C": 2})
        self.checkpoint(game)
        self.priority(game, "A")
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None

        card = self.db.lookup("Bonesplitter")
        ability_id = parse_activated_abilities(
            card_name=card.name,
            oracle_text=card.oracle_text,
            keywords=card.keywords,
        )[0].ability_id

        # Contrary: equip ability rejects non-creature target without attaching or stacking.
        with self.assertRaises(GameRuleError):
            engine._activate(
                "A",
                {"source": equip.ref, "ability": ability_id, "targets": [noncreature.ref]},
            )
        self.assertFalse(game.state.stack)
        self.assertIsNone(equip.attached_to)

        # Positive: equipping creature succeeds and attaches on resolution.
        engine._activate(
            "A",
            {"source": equip.ref, "ability": ability_id, "targets": [creature.ref]},
        )
        while game.state.stack:
            engine._pass_priority(engine.state.priority_player)
        self.assertEqual(creature.object_id, equip.attached_to)

        # Contrary: if attached to a non-creature, state-based actions unattach it.
        attach_objects(game.state.cards, equip, noncreature, source_timestamp=engine._next_zone_timestamp())
        self.assertEqual(noncreature.object_id, equip.attached_to)
        engine._stabilize()
        self.assertIsNone(equip.attached_to)
