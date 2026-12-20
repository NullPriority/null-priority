"""Original announced anchor, current rules names, replacement and replay witnesses."""
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.attachments import attach_objects
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.qualified_destruction import SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY
from scripts.build_test_database import build_fixture_database


class SameNameDestructionWitnesses(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixture = folder / "riven-tiles.json"
        common = {"layout": "normal", "released_at": "2026-01-01", "legalities": {"commander": "legal"},
                  "colors": [], "color_identity": [], "mana_cost": "{1}", "cmc": 1, "oracle_text": ""}
        cards = [
            {"oracle_id": "00000000-0000-4000-8000-000000901176", "name": "Raze the Pattern",
             "type_line": "Sorcery", "oracle_text": "Destroy target nonland permanent along with every other permanent that shares a name with it."},
            {"oracle_id": "00000000-0000-4000-8000-000000902176", "name": "Coastline Tiles", "type_line": "Artifact"},
            {"oracle_id": "00000000-0000-4000-8000-000000903176", "name": "Far Shore Tiles", "type_line": "Artifact"},
            {"oracle_id": "00000000-0000-4000-8000-000000905176", "name": "Lift the Mosaic", "type_line": "Instant",
             "oracle_text": "Return target nonland permanent to its owner's hand."},
        ]
        fixture.write_text(json.dumps({"schema_version": 1, "rulings": [],
                                       "cards": [{**common, **row} for row in cards]}), encoding="utf-8")
        path = folder / "riven-tiles.sqlite3"
        build_fixture_database([
            ROOT / "tests/fixtures/bound-effect-program-cards.json",
            ROOT / "tests/fixtures/fixed-basic-type-setting-cards.json",
            fixture,
        ], path)
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Raze the Pattern", [DeckEntry("Generic Bound Commander", 1, "commander"),
            DeckEntry("Generic Bound Plains", 30)], ["Generic Bound Commander"])

    def _scene(self, seed, *, shore=False, shield=False, escape=False):
        game = self.session(seed)
        spell = self.add(game.engine, "Raze the Pattern", zone="hand")
        anchor = self.add(game.engine, "Coastline Tiles", seat="B", ref="TILES-ANCHOR")
        match = self.add(game.engine, "Coastline Tiles", seat="C", ref="TILES-PEER")
        unrelated = self.add(game.engine, "Far Shore Tiles", seat="D", ref="TILES-OTHER")
        hidden = self.add(game.engine, "Coastline Tiles", seat="D", zone="hand", ref="TILES-PRIVATE")
        if shore:
            landscape = self.add(game.engine, "Song of the Dryads", seat="C", ref="TILES-SURVEY")
            self.assert_closed(game, landscape)
            attach_objects(game.state.cards, landscape, match, source_timestamp=game.engine._next_zone_timestamp())
            self.assertIn("land", game.engine._public_object_query_result(match).types)
        if shield:
            anchor.counters["shield"] = 1
            anchor.regeneration_shields = 1
        trick = self.add(game.engine, "Lift the Mosaic", seat="B", zone="hand", ref="TILES-ESCAPE") if escape else None
        self.assert_closed(game, spell)
        if trick is not None:
            self.assert_closed(game, trick)
        self.prepare(game, mana={"C": 1})
        if trick is not None:
            game.state.players["B"].mana_pool["C"] = 1
        self.checkpoint(game)
        self.cast(game, "A", spell, [anchor.ref])
        return game, spell, anchor, match, unrelated, hidden, trick

    def test_one_nonland_target_and_same_name_land_are_destroyed_together(self):
        game, spell, anchor, peer, other, hidden, _ = self._scene(901176, shore=True)
        self.assertNotIn(hidden.ref, json.dumps(game.packet("pilot:A", full=True)))
        game = self.replay(game, load=True)
        start = len(game.state.events)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(("graveyard", "graveyard", "battlefield", "hand"),
            tuple(game.state.cards[card.object_id].zone for card in (anchor, peer, other, hidden)))
        event, = [entry for entry in game.state.events[start:] if entry.code == "effect.permanent.destroy_set"]
        self.assertEqual((2, 2), (event.details["affected_count"], event.details["destroyed_count"]))
        self.replay(game, load=True)

    def test_replacement_choice_keeps_anchor_and_peer_uncommitted_through_reload(self):
        game, _, anchor, peer, other, _, _ = self._scene(901177, shield=True)
        decision = self.resolve(game)
        self.assertEqual(("replacement.order", ["B"]), (decision.kind, decision.actors))
        self.assertEqual(("battlefield", "battlefield"), (game.state.cards[anchor.object_id].zone, game.state.cards[peer.object_id].zone))
        game = self.replay(game, load=True)
        menu = game.packet("pilot:B", full=True)["decision"]["ctx"]["options"]
        regeneration = next(row["id"] for row in menu if "regenerat" in (row["id"] + row["label"]).casefold())
        command = {"action_id": "choose", "replacement": regeneration}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:C", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:B", command)
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[anchor.object_id]
        self.assertEqual(("battlefield", 0, 1), (current.zone, current.regeneration_shields, current.counters["shield"]))
        self.assertEqual(("graveyard", "battlefield"), (game.state.cards[peer.object_id].zone, game.state.cards[other.object_id].zone))
        self.replay(game, load=True)

    def test_lost_anchor_keeps_its_peer_and_invalid_wire_is_blocked(self):
        game, spell, anchor, peer, _, _, trick = self._scene(901180, escape=True)
        program, = game.engine.semantics.programs_for_oracle(spell.oracle_id)
        ir = compile_oracle_card(self.db.lookup("Raze the Pattern"), capability_registry=self.registry,
                                 capability_profile="commander_review")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertIn(SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY, program.capability_dependencies)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        row = next(row for row in raw["capabilities"] if row["id"] == SAME_NAME_ANCHORED_DESTRUCTION_CAPABILITY)
        row.update(status="blocked", blockers=["Withdraw the named-set authority for this witness"])
        withheld = CapabilityRegistry(raw)
        withheld.mark_evidence_verified(self.registry.evidence_fingerprint)
        denied = compile_oracle_card(self.db.lookup("Raze the Pattern"), capability_registry=withheld,
                                     capability_profile="commander_review")
        self.assertNotEqual("exact", denied.status)
        one, = program.effects
        for fields in ({"stack_ref": "$target.0"}, {"target_ref": "$target.1"}, {"schema_version": True}):
            program_variant = replace(program, effects=({**one, "set": {**one["set"], **fields}},))
            result = bind_semantic_program_runtime(program_variant, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(result["strict"], result)
        self.cast(game, "B", trick, [anchor.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[anchor.object_id].zone)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[peer.object_id].zone)
        self.replay(game, load=True)

    def test_dropping_name_membership_changes_the_observed_peer(self):
        game, _, anchor, peer, _, _, _ = self._scene(901181)

        def anchor_only(host, spec, rows):
            return tuple(row for row in rows if row.ref == spec.same_name_target)

        with patch("quorune.rules.same_name_zone_moves.select_same_name_zone_rows", side_effect=anchor_only) as changed:
            self.assertIsNone(self.resolve(game))
        changed.assert_called_once()
        self.assertEqual(("graveyard", "battlefield"), (game.state.cards[anchor.object_id].zone, game.state.cards[peer.object_id].zone))
