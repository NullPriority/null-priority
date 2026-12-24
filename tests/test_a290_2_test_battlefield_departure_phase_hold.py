from __future__ import annotations

import scenario_protocol_fixture as scenario
import unittest
from tests.test_battlefield_departure_phase_hold import (
    CARD,
    CardDatabase,
    ContinuousObjectIdentity,
    DeckDefinition,
    DeckEntry,
    InheritedNativeFixture,
    KING,
    Path,
    ROOT,
    TemporaryDirectory,
    attach_objects,
    build_fixture_database,
    json,
    load_default_capability_registry,
    patch,
)


class BattlefieldDeparturePhaseHoldTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        support = {
            "battlefield-departure-phase-hold-cards.json": {CARD},
            "spell-target-and-phase-in-cards.json": {KING},
            "ability-kind-cost-modifier-cards.json": {"Bonesplitter"},
            "bound-effect-program-cards.json": {"Generic Bound Plains"},
            "source-attack-alone-cards.json": {"Isamaru, Hound of Konda", "Disenchant"},
            "controlled-attacker-delayed-phase-out-cards.json": {"Time Warp"},
        }
        pieces = []
        for filename, names in support.items():
            document = json.loads((fixtures / filename).read_bytes())
            document["cards"] = [r for r in document["cards"] if r["name"] in names]
            assert {r["name"] for r in document["cards"]} == names, filename
            oracle_ids = {r["oracle_id"] for r in document["cards"]}
            document["rulings"] = [r for r in document.get("rulings", ()) if r["oracle_id"] in oracle_ids]
            piece = folder / filename
            piece.write_text(json.dumps(document), encoding="utf-8")
            pieces.append(piece)
        path = folder / "battlefield-departure-phase-hold.sqlite3"
        build_fixture_database(pieces, path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        commander = "Isamaru, Hound of Konda"
        cls.deck = DeckDefinition("Battlefield departure phase hold", [
            DeckEntry(commander, 1, "commander"), DeckEntry("Generic Bound Plains", 30),
        ], [commander])

    def world(self, seed, *, time_warp=False):
        game = self.session(seed)
        king = self.add(game.engine, KING)
        source = self.add(game.engine, CARD, zone="hand")
        response = self.add(game.engine, "Disenchant", zone="hand", seat="B")
        equipment = self.add(game.engine, "Bonesplitter")
        attach_objects(game.state.cards, equipment, king, source_timestamp=equipment.zone_timestamp, players=game.state.players)
        king.counters["+1/+1"] = 1
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="response-plains-one")
        self.add(game.engine, "Generic Bound Plains", seat="B", ref="response-plains-two")
        warp = self.add(game.engine, "Time Warp", zone="hand") if time_warp else None
        for card in (king, source, response, *([warp] if warp is not None else [])):
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, mana={"C": 6, "U": 4, "B": 3})
        self.cast(game, "A", source)
        self.resolve_top(game)
        self.target(game, "A", [king.ref])
        self.assertEqual(1, len(game.state.stack))
        self.assertEqual(source.object_id, game.state.stack[-1].source_object_id)
        return game, source, king, equipment, response, warp

    def test_early_phase_in_and_rephase_retire_the_original_link(self):
        from quorune.phasing import PhaseTransition, _commit_phasing, phase_out_permanent
        from quorune.zone_transitions import ZoneTransitionOwner

        game, source, king, equipment, _, _ = self.world(610403)
        self.assertIsNone(self.resolve(game))
        live, attached = (game.state.cards[c.object_id] for c in (king, equipment))
        identity = ContinuousObjectIdentity(live.object_id, live.logical_object_id)
        self.assertIsNotNone(live.phasing_record.battlefield_departure_hold)
        # Inject another phase-in at the canonical status boundary.
        _commit_phasing(game.engine, tuple(
            PhaseTransition(ContinuousObjectIdentity(c.object_id, c.logical_object_id), c.phasing_record, False)
            for c in (live, attached)))
        self.assertFalse(live.phased_out)
        self.assertIsNone(live.phasing_record)
        phase_out_permanent(game.engine, identity, actor="A", reason="independent phase out")
        self.assertIsNone(live.phasing_record.battlefield_departure_hold)
        ZoneTransitionOwner(game.engine).move_card(source.object_id, "graveyard", reason="old hold expires")
        self.assertTrue(live.phased_out)
        self.assertTrue(attached.phased_out)
        self.assertFalse(live.tapped)
        self.assertEqual(identity.logical_object_id, live.logical_object_id)

    def test_simultaneous_hold_departures_release_one_batch_with_indirect_attachment(self):
        from quorune import phasing
        from quorune.zone_transitions import ZoneTransitionOwner

        game, first, king, equipment, _, _ = self.world(610404)
        self.assertIsNone(self.resolve(game))
        second = self.add(game.engine, "Generic Bound Plains", seat="B", ref="second-hold")
        other = self.add(game.engine, "Isamaru, Hound of Konda", seat="B", ref="other-return")
        phasing.phase_out_permanents(
            game.engine, (ContinuousObjectIdentity(other.object_id, other.logical_object_id),),
            actor="B", reason="second hold", linked_phase_in_tapped=False,
            departure_hold=ContinuousObjectIdentity(second.object_id, second.logical_object_id))
        expected = {king.object_id, equipment.object_id, other.object_id}
        self.assertTrue(all(game.state.cards[oid].phased_out for oid in expected))
        with patch.object(phasing, "_commit_phasing", wraps=phasing._commit_phasing) as commit:
            ZoneTransitionOwner(game.engine).move_cards_simultaneously(
                ((second.object_id, "graveyard"), (first.object_id, "graveyard")), reason="both holds end")
        batches = [call.args[1] for call in commit.call_args_list if call.args[1]]
        self.assertEqual(1, len(batches))
        self.assertEqual(expected, {t.object.object_id for t in batches[0] if not t.out})
        self.assertTrue(all(game.state.cards[oid].phasing_record is None for oid in expected))
        self.assertTrue(game.state.cards[king.object_id].tapped)
        self.assertFalse(other.tapped)
