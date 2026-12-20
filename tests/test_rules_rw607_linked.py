"""Focused live-engine witnesses (rw-607) for CR 607.4, CR 607.2m, and CR 406.6.

Rules promoted by these tests:
- CR 607.4: One ability may participate in multiple independent linked pairs
  (witnessed with the CR 607.4 example card, Paradise Plume).
- CR 607.2m: Abilities preceded by an anchor word are linked to the ability
  that lets a player choose that anchor word (witnessed with Outpost Siege,
  Frostcliff Siege, and Believe/Doubt anchor validation; cross-references
  CR 614.12c in the 2026-11-06 pinned CR, which is already passing).
- CR 406.6: Cards "exiled with [this object]" are linked to the exact source
  incarnation and ability pair that exiled them, excluding foreign exiles,
  other pairs, and changed incarnations, with deterministic replay.
"""

from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.entry_designations import EntryDesignationKind, validate_designation
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    card_has_current_exile_link,
    current_linked_ability_exile,
    exile_batch_for_linked_ability,
    exile_for_linked_ability,
    public_linked_exile_refs,
    record_linked_ability_exile,
    return_linked_ability_exile,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


class RW607ParadisePlumeTests(unittest.TestCase):
    """CR 607.4: Paradise Plume links one entry color choice to two abilities."""

    register_fixture_cards_on_add = True

    @classmethod
    def _bind_helpers(cls) -> None:
        from test_chosen_color_events import ChosenColorNativeTests
        from test_chosen_color_mana import ChosenColorManaRuntimeTests
        from test_crime import CrimeNativeTests

        cls.session = CrimeNativeTests.session
        cls.start = CrimeNativeTests.start
        cls.assert_closed = CrimeNativeTests.assert_closed
        cls.cast = CrimeNativeTests.cast
        cls.add = ChosenColorNativeTests.add
        cls.checkpoint = ChosenColorNativeTests.checkpoint
        cls.resolve = ChosenColorNativeTests.resolve
        cls.replay = ChosenColorNativeTests.replay
        cls.choose_color = ChosenColorManaRuntimeTests.choose_color
        cls.priority = ChosenColorNativeTests.priority
        cls.settle_options = ChosenColorNativeTests.settle_options

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "rw607-plume.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "crime-cards.json",
                fixtures / "chosen-color-event-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "RW607 Paradise Plume",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )
        cls._bind_helpers()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def _plume_mana_colors(self, engine, card) -> set[str]:
        from quorune.mana_ability_runtime import mana_modes_for_ability

        abilities = engine._activated_abilities(card)
        colors: set[str] = set()
        for ability in abilities:
            if ability.mana_ability:
                for mode in mana_modes_for_ability(engine, card.controller, card, ability):
                    colors.update(k for k, v in mode.bundle.items() if v)
        return colors

    def test_rw607_607_4_paradise_plume_links_entry_choice_to_both_trigger_and_mana(self) -> None:
        rec = self.db.lookup("Paradise Plume", fuzzy=False)
        ir = compile_oracle_card(
            rec,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(
            [
                ("replacement_effect", "zone.change"),
                ("triggered_ability", "spell.cast"),
                ("mana_ability", "activate"),
            ],
            [(node.kind, node.event) for node in ir.faces[0].nodes],
        )

        session = self.session(607401)
        plume_r = self.add(session.engine, "Paradise Plume", zone="hand", ref="RW607_PLUME_R")
        plume_g = self.add(session.engine, "Paradise Plume", zone="hand", ref="RW607_PLUME_G")
        shock = self.add(session.engine, "Shock", zone="hand", ref="RW607_SHOCK")
        colorless = self.add(session.engine, "Ornithopter", zone="hand", ref="RW607_THOPTER")
        watchwolf = self.add(session.engine, "Watchwolf", zone="hand", ref="RW607_WOLF")
        for card in (plume_r, plume_g, shock, colorless, watchwolf):
            self.assert_closed(session, card)

        self.start(session)
        # First Paradise Plume enters and chooses Red.
        self.cast(session, plume_r)
        self.choose_color(session, "R")
        r_obj = session.state.cards[plume_r.object_id]
        self.assertEqual("R", r_obj.annotations["chosen_color"])
        # Consumer 1 (mana ability) reads R only.
        self.assertEqual({"R"}, self._plume_mana_colors(session.engine, r_obj))

        # Second Paradise Plume enters and chooses Green; independent pair set.
        self.cast(session, plume_g)
        self.choose_color(session, "G")
        g_obj = session.state.cards[plume_g.object_id]
        self.assertEqual("G", g_obj.annotations["chosen_color"])
        self.assertEqual({"R"}, self._plume_mana_colors(session.engine, r_obj))
        self.assertEqual({"G"}, self._plume_mana_colors(session.engine, g_obj))

        # Consumer 2 (cast trigger): red spell triggers ONLY the Red plume (+1 life).
        life_before = session.state.players["A"].life
        self.cast(session, shock, ("B",))
        session = self.settle_options(session, accept=True)
        self.assertEqual(life_before + 1, session.state.players["A"].life)

        # Colorless spell triggers NEITHER plume.
        life_before = session.state.players["A"].life
        self.cast(session, colorless)
        self.resolve(session)
        self.assertEqual(life_before, session.state.players["A"].life)

        # Green/White spell triggers ONLY the Green plume (+1 life), not the Red plume.
        life_before = session.state.players["A"].life
        self.cast(session, watchwolf)
        session = self.settle_options(session, accept=True)
        self.assertEqual(life_before + 1, session.state.players["A"].life)

        # Negative (CR 607.5a undefined choice): clearing chosen_color disables
        # the mana consumer without touching the other Paradise Plume.
        r_obj = session.state.cards[plume_r.object_id]
        g_obj = session.state.cards[plume_g.object_id]
        r_obj.annotations.pop("chosen_color")
        self.assertEqual(set(), self._plume_mana_colors(session.engine, r_obj))
        self.assertEqual({"G"}, self._plume_mana_colors(session.engine, g_obj))
        # Restore before replay check so recorded commands stay consistent.
        r_obj.annotations["chosen_color"] = "R"
        self.replay(session, load=True)


class RW607AnchorWordTests(InheritedNativeFixture, unittest.TestCase):
    """CR 607.2m: Anchor-word abilities link only to their paired entry choice."""

    @classmethod
    def _bind_helpers(cls) -> None:
        from test_faction_entry_trigger import FactionEntryTriggerTests

        cls.commit_faction = FactionEntryTriggerTests.commit_faction
        cls.advance_through_cleanup = FactionEntryTriggerTests.advance_through_cleanup
        cls._trigger = FactionEntryTriggerTests._trigger

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "rw607-anchor.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
                fixtures / "faction-entry-trigger-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "RW607 Anchor Words",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )
        cls._bind_helpers()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_rw607_607_2m_two_outpost_sieges_isolate_khans_and_dragons_anchors(self) -> None:
        game = self.session(607201)
        khans_siege = self.add(game.engine, "Outpost Siege", zone="hand", ref="RW607_SIEGE_KHANS")
        dragons_siege = self.add(game.engine, "Outpost Siege", zone="hand", ref="RW607_SIEGE_DRAGONS")
        own_creature = self.add(game.engine, "Grizzly Bears", ref="RW607_OWN_BEAR")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand", ref="RW607_BOUNCE")
        for card in (khans_siege, dragons_siege):
            self.assert_closed(game, card)

        self.prepare(game, mana={"C": 6, "R": 2})
        game.state.players["B"].mana_pool["U"] = 1
        self.checkpoint(game)

        # Enter first Outpost Siege choosing Khans (commit_faction also asserts
        # cross-seat and forged choice rejection leave state hash untouched).
        self.cast_for(game, "A", khans_siege)
        pending = self.resolve(game)
        self.commit_faction(
            game, khans_siege, "Khans", pending, siege=False, entering_from="stack",
            expected={"Khans", "Dragons"},
        )

        # Enter second Outpost Siege choosing Dragons.
        self.cast_for(game, "A", dragons_siege)
        pending = self.resolve(game)
        self.commit_faction(
            game, dragons_siege, "Dragons", pending, siege=False, entering_from="stack",
            expected={"Khans", "Dragons"},
        )

        # When own creature leaves, ONLY the Dragons siege triggers.
        self.cast_for(game, "B", bounce, [own_creature.ref])
        self.resolve_top(game)
        self.assertIsNotNone(self._trigger(game, dragons_siege, "permanent.leave"))
        self.assertIsNone(self._trigger(game, khans_siege, "permanent.leave"))
        life_before = game.state.players["C"].life
        self.target(game, "A", ["C"])
        self.resolve_top(game)
        self.assertEqual(life_before - 1, game.state.players["C"].life)

        # On controller A's next upkeep, ONLY the Khans siege triggers.
        self.advance_through_cleanup(
            game,
            lambda current: current.state.active_player == "A" and current.state.step == "upkeep",
        )
        self.assertIsNotNone(self._trigger(game, khans_siege, "step.begin"))
        self.assertIsNone(self._trigger(game, dragons_siege, "step.begin"))

        # Replay verifies the complete multi-anchor timeline deterministically.
        self.replay(game, load=True)

    def test_rw607_607_2m_anchor_pair_rejects_foreign_values_and_compiles_frostcliff_exact(self) -> None:
        frost = self.db.lookup("Frostcliff Siege", fuzzy=False)
        ir = compile_oracle_card(
            frost,
            capability_registry=self.registry,
            capability_profile="commander_review",
        )
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertEqual(
            {"zone.change", "damage.dealt", "characteristics.evaluate"},
            {node.event for node in ir.faces[0].nodes},
        )
        # Paired anchor designations reject foreign anchor words.
        for kind, valid, invalid in (
            (EntryDesignationKind.KHANS_DRAGONS_FACTION, ("Khans", "Dragons"), ("Jeskai", "Believe")),
            (EntryDesignationKind.JESKAI_TEMUR_FACTION, ("Jeskai", "Temur"), ("Khans", "Doubt")),
            (EntryDesignationKind.BELIEVE_DOUBT_FACTION, ("Believe", "Doubt"), ("Khans", "Temur")),
        ):
            for word in valid:
                self.assertEqual(word, validate_designation(kind, word))
            for bad in invalid:
                with self.assertRaises(ValueError):
                    validate_designation(kind, bad)


class RW607ExileLinkTests(InheritedNativeFixture, unittest.TestCase):
    """CR 406.6: Linked exile sets track exact source pair and exile incarnation."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "rw607-exile.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "RW607 Exile Links",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls.temporary.cleanup()

    def test_rw607_406_6_exiled_with_identity_set_isolates_pairs_incarnations_and_replays(self) -> None:
        game = self.session(406601)
        engine = game.engine
        source_a = self.add(engine, "Generic Bound Plains", seat="A", ref="RW607_SRC_A")
        source_b = self.add(engine, "Generic Bound Plains", seat="B", ref="RW607_SRC_B")
        first = self.add(engine, "Generic Bound Plains", seat="B", zone="hand", ref="RW607_EX_1")
        second = self.add(engine, "Generic Bound Plains", seat="C", zone="hand", ref="RW607_EX_2")
        foreign = self.add(engine, "Generic Bound Plains", seat="B", zone="hand", ref="RW607_EX_FOREIGN")
        other_pair = self.add(engine, "Generic Bound Plains", seat="C", zone="hand", ref="RW607_EX_OTHER")

        src_a = ContinuousObjectIdentity(source_a.object_id, source_a.logical_object_id)
        src_b = ContinuousObjectIdentity(source_b.object_id, source_b.logical_object_id)

        # Positive: exile two cards via canonical simultaneous movement under (src_a, pair:alpha).
        refs = exile_batch_for_linked_ability(
            engine,
            cards=(first, second),
            source=src_a,
            ability_pair="pair:alpha",
            reason="rw607 406.6 test exile",
        )
        self.assertEqual((first.ref, second.ref), refs)
        id_first = ExiledObjectIdentity(first.object_id, first.ref, first.logical_object_id)
        id_second = ExiledObjectIdentity(second.object_id, second.ref, second.logical_object_id)

        # Also exile foreign (different source) and other_pair (different pair on src_a).
        exile_for_linked_ability(
            engine, card=foreign, source=src_b, ability_pair="pair:alpha", reason="rw607 foreign source",
        )
        exile_for_linked_ability(
            engine, card=other_pair, source=src_a, ability_pair="pair:beta", reason="rw607 other pair",
        )

        # Exact set membership: only first & second belong to (src_a, pair:alpha).
        self.assertEqual(
            (id_first, id_second),
            current_linked_ability_exile(engine, source=src_a, ability_pair="pair:alpha"),
        )
        self.assertTrue(
            card_has_current_exile_link(first, source_incarnation=src_a.logical_object_id, ability_pair="pair:alpha")
        )
        self.assertFalse(
            card_has_current_exile_link(foreign, source_incarnation=src_a.logical_object_id, ability_pair="pair:alpha")
        )
        self.assertFalse(
            card_has_current_exile_link(other_pair, source_incarnation=src_a.logical_object_id, ability_pair="pair:alpha")
        )
        self.assertFalse(
            card_has_current_exile_link(first, source_incarnation=src_a.logical_object_id, ability_pair="pair:beta")
        )
        self.assertFalse(
            card_has_current_exile_link(first, source_incarnation=src_a.logical_object_id, ability_pair="")
        )

        # Atomic duplicate rejection without mutation.
        before_hash = authoritative_state_hash(engine.state)
        with self.assertRaises(GameRuleError):
            record_linked_ability_exile(
                engine, source=src_a, ability_pair="pair:alpha", objects=(id_first, id_first),
            )
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))

        # Checkpoint + save + load/replay preserves exact linked exile set.
        self.checkpoint(game)
        with tempfile.TemporaryDirectory() as rec_dir:
            saved = Path(rec_dir) / "rw607-406-6-before-return"
            game.save(saved)
            report = replay_record(saved, self.db, verify=True)
            self.assertTrue(report["ok"], report)
            self.assertEqual(authoritative_state_hash(engine.state), report["final_state_hash"])
            reloaded = CommanderSession.load(self.db, saved)
            self.assertEqual(
                (id_first, id_second),
                current_linked_ability_exile(reloaded.engine, source=src_a, ability_pair="pair:alpha"),
            )
            self.assertFalse(
                card_has_current_exile_link(
                    reloaded.state.cards[foreign.object_id],
                    source_incarnation=src_a.logical_object_id,
                    ability_pair="pair:alpha",
                )
            )

        # Face-down visibility gating (CR 406.4/406.6): hiding second drops it
        # from public_linked_exile_refs while preserving its authoritative link.
        second.face_down = True
        self.assertEqual(
            {first.ref, other_pair.ref},
            set(public_linked_exile_refs(source_a, engine.state.cards, lambda _c: True)),
        )
        second.face_down = False

        # Zone-change boundary (CR 400.7/406.7): returning first to graveyard and
        # re-exiling it creates a new incarnation, severing its old pair link.
        engine.move_card(first.object_id, "graveyard", controller="B", log=False)
        engine.move_card(first.object_id, "exile", controller="B", log=False)
        self.assertFalse(
            card_has_current_exile_link(first, source_incarnation=src_a.logical_object_id, ability_pair="pair:alpha")
        )
        self.assertEqual(
            (id_second,),
            current_linked_ability_exile(engine, source=src_a, ability_pair="pair:alpha"),
        )

        # Source leaves battlefield: existing link survives for original source
        # identity, while the new source incarnation does not inherit it.
        engine.move_card(source_a.object_id, "graveyard", controller="A", log=False)
        new_src_a = ContinuousObjectIdentity(source_a.object_id, source_a.logical_object_id)
        self.assertNotEqual(src_a.logical_object_id, new_src_a.logical_object_id)
        self.assertEqual(
            (id_second,),
            current_linked_ability_exile(engine, source=src_a, ability_pair="pair:alpha"),
        )
        self.assertEqual(
            (),
            current_linked_ability_exile(engine, source=new_src_a, ability_pair="pair:alpha"),
        )

        # Returning (src_a, pair:alpha) returns ONLY second, leaving foreign,
        # other_pair, and re-exiled first in exile.
        returned = return_linked_ability_exile(
            engine,
            source=src_a,
            ability_pair="pair:alpha",
            actor="A",
            reason="rw607 406.6 return",
            owner_order=("A", "B", "C"),
        )
        self.assertEqual([second.ref], returned)
        self.assertEqual("battlefield", second.zone)
        self.assertEqual("C", second.controller)
        self.assertEqual("exile", first.zone)
        self.assertEqual("exile", foreign.zone)
        self.assertEqual("exile", other_pair.zone)

        # Verify post-return checkpoint/replay hash matches authoritative state.
        self.checkpoint(game)
        with tempfile.TemporaryDirectory() as rec_dir:
            saved = Path(rec_dir) / "rw607-406-6-after-return"
            game.save(saved)
            report = replay_record(saved, self.db, verify=True)
            self.assertTrue(report["ok"], report)
            self.assertEqual(authoritative_state_hash(engine.state), report["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
