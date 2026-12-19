from __future__ import annotations

from pathlib import Path
import tempfile
import unittest

from common import ROOT, keep_all, load_fixture_decks, make_session
from quorune.ability_fragments import (
    SpellCastKeywordTriggerKind,
    SpellCastKeywordTriggerSpec,
    ability_fragment_to_dict,
)
from quorune.carddb import CardDatabase
from quorune.continuous_effect_state import commit_continuous_effect
from quorune.continuous_effects import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.haste import has_effective_haste
from quorune.model import CardInstance
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import generated_programs
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.player_target_protection import (
    current_player_target_keywords,
)
from quorune.target_protection import TargetProtectionVerdict
from quorune.target_protection_engine_adapter import (
    target_protection_verdict_for_row,
)
from scripts.build_test_database import build_fixture_database


class B9W9PlayerShroudTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "b9w9-shroud.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/player-target-protection-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B9W9 player shroud",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int):
        session = make_session(
            self.db,
            self.deck,
            self.deck,
            players=4,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _add(self, engine, name: str, *, seat: str, ref: str, zone: str = "battlefield"):
        from common import register_current_fixture_programs

        record = self.db.lookup(name)
        register_current_fixture_programs(
            self.db,
            engine.semantics,
            (record,),
            capability_registry=self.registry,
            profile=engine.state.config.review_profile,
        )
        public = zone in {"battlefield", "graveyard", "exile", "command"}
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if public else [seat],
            revealed_to=list(engine.seats) if public else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def test_b9w9_player_shroud_redundancy_and_source_removal(self):
        session = self._session(70218901)
        engine = session.engine
        first = self._add(engine, "True Believer", seat="B", ref="shroud-src-1")
        second = self._add(engine, "True Believer", seat="B", ref="shroud-src-2")
        player_row = {"category": "player", "ref": "B", "zone": "player"}

        # Multiple instances of shroud on the same player are redundant (702.18b).
        self.assertEqual(
            frozenset({"shroud"}),
            current_player_target_keywords(engine, "B"),
        )
        for acting in ("A", "B", "C", "D"):
            self.assertEqual(
                TargetProtectionVerdict.SHROUD,
                target_protection_verdict_for_row(
                    engine,
                    acting_controller=acting,
                    row=player_row,
                    source_ref=None,
                ),
            )

        # Removing one source leaves the player shrouded from the remaining source.
        engine.move_card(first.object_id, "graveyard", log=False)
        self.assertEqual(
            frozenset({"shroud"}),
            current_player_target_keywords(engine, "B"),
        )
        self.assertEqual(
            TargetProtectionVerdict.SHROUD,
            target_protection_verdict_for_row(
                engine,
                acting_controller="B",
                row=player_row,
                source_ref=None,
            ),
        )

        # Removing the last source restores targetability for all controllers.
        engine.move_card(second.object_id, "graveyard", log=False)
        self.assertEqual(frozenset(), current_player_target_keywords(engine, "B"))
        for acting in ("A", "B"):
            self.assertEqual(
                TargetProtectionVerdict.ALLOWED,
                target_protection_verdict_for_row(
                    engine,
                    acting_controller=acting,
                    row=player_row,
                    source_ref=None,
                ),
            )


class B9W9GrantedProwessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        path = Path(cls.temporary.name) / "b9w9-prowess.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/scryfall-exact-lists.json",
                ROOT / "tests/fixtures/prowess-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.mishra, cls.zimone = load_fixture_decks(cls.db)
        cls.capabilities = load_default_capability_registry()

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _session(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine.state.priority_passes = []
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        session.commands.clear()
        session.decisions.clear()
        return session

    def _add_card(self, engine, name: str, *, seat: str, ref: str, zone: str = "battlefield"):
        record = self.db.lookup(name)
        card = CardInstance(
            object_id=f"fixture:{ref}",
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
            zone_timestamp=engine._next_zone_timestamp(),
            known_to=list(engine.seats) if zone == "battlefield" else [seat],
            revealed_to=list(engine.seats) if zone == "battlefield" else [],
        )
        engine.state.cards[card.object_id] = card
        engine.state.players[seat].zones[zone].append(card.object_id)
        return card

    def _grant_prowess(self, engine, target: CardInstance, *, effect_id: str):
        fragment = ability_fragment_to_dict(
            SpellCastKeywordTriggerSpec(kind=SpellCastKeywordTriggerKind.PROWESS)
        )
        commit_continuous_effect(
            engine.state,
            ContinuousEffect(
                effect_id=effect_id,
                source_id=f"fixture:source:{effect_id}",
                layer=Layer.ABILITY,
                sublayer="6",
                timestamp=engine._next_zone_timestamp(),
                operations=(
                    ContinuousOperation(
                        "add_ability_fragment",
                        value=fragment,
                    ),
                ),
                origin=ContinuousEffectOrigin.RESOLUTION,
                duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
                applies=ObjectQuerySpec(zones=("battlefield",)),
                locked_objects=(
                    ContinuousObjectIdentity(
                        object_id=target.object_id,
                        logical_object_id=target.logical_object_id,
                    ),
                ),
            ),
        )

    @staticmethod
    def _cast_sol_ring(engine, seat: str = "A"):
        engine.state.active_player = seat
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = seat
        engine.state.priority_passes = []
        sol_ring = next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat and card.printed_name == "Sol Ring"
        )
        if sol_ring.zone != "hand":
            engine.move_card(sol_ring.object_id, "hand", log=False)
        engine.state.players[seat].mana_pool["C"] += 1
        engine._cast(seat, {"card": sol_ring.ref, "pay": "auto"})
        return sol_ring

    @staticmethod
    def _resolve_top(engine):
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        engine._prepare_stack_resolution()

    def test_b9w9_multiple_granted_prowess_instances_trigger_separately(self):
        session = self._session(702108901)
        engine = session.engine
        source = self._add_card(
            engine,
            "Monastery Swiftspear",
            seat="A",
            ref="b9w9-mixed-prowess",
        )
        # Register printed Prowess (1 instance) and grant 2 more instances (total = 3).
        record = self.db.by_oracle_id(source.oracle_id)
        programs = [
            program
            for program in generated_programs(
                self.db,
                record,
                trust_level="trusted",
                capability_registry=self.capabilities,
                capability_profile="commander_review",
            )
            if program.provenance.get("template_id")
            == "prowess-noncreature-spell-trigger-v1"
        ]
        self.assertEqual(1, len(programs))
        engine.semantics.put(programs[0])
        self._grant_prowess(engine, source, effect_id="b9w9:grant-prowess-1")
        self._grant_prowess(engine, source, effect_id="b9w9:grant-prowess-2")

        self._cast_sol_ring(engine, "A")
        self.assertEqual("trigger.order", engine.state.pending_decision.kind)
        refs = [item.ref for item in engine.state.pending_trigger_batches[0].items]
        self.assertEqual(3, len(refs))
        ordered = session.act("pilot:A", {"action_id": "order", "triggers": refs})
        self.assertTrue(ordered.ok, ordered.summary)

        for _ in range(3):
            self._resolve_top(engine)
        # Monastery Swiftspear is 1/2 base; 3 separate Prowess triggers give +3/+3 -> 4/5.
        self.assertEqual(4, engine._numeric_stat(source.object_id, "power"))
        self.assertEqual(5, engine._numeric_stat(source.object_id, "toughness"))


if __name__ == "__main__":
    unittest.main()
