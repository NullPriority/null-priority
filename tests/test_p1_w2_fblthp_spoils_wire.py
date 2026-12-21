from __future__ import annotations

"""Live E2E hook tests for Fblthp, Lost on the Range (#108) and Share the Spoils (#73)."""

import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.cast_lifecycles import (
    FixedCastLifecycleKind,
    current_fixed_zone_cast_designation,
)
from quorune.compiled_cast_lifecycles import compiled_fixed_cast_lifecycle_specs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.mana_restrictions import spell_mana_spend_context
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.casting.spell_mana_payments import cast_mana_spend_context
from quorune.rules.fblthp_lost_on_the_range import (
    FBLTHP_NAME,
    FBLTHP_ORACLE_ID,
    FBLTHP_PLOT_AUTHORITY_PREFIX,
)
from quorune.rules.share_the_spoils import (
    SHARE_THE_SPOILS_NAME,
    SHARE_THE_SPOILS_ORACLE_ID,
    exile_top_of_each_players_library,
    find_active_share_the_spoils_sources,
)
from quorune.rules.staged_cast_lifecycles import (
    build_staged_cast_offer,
    commit_staged_cast_lifecycle,
    staged_candidates,
)
from quorune.semantic_runtime.action_permissions import (
    LibraryTopVisibility,
    library_top_visibility,
)
from quorune.semantic_runtime.mana_spending import current_mana_spending_policy
from scripts.build_test_database import build_fixture_database


PINNED_DB = resolve_pinned_card_db()


class FblthpSpoilsWireTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "p1-w2-wire.sqlite3"
        build_fixture_database([ROOT / "tests/fixtures/bound-effect-program-cards.json"], path)
        cls.db = CardDatabase(path)
        cls.pinned_db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Bound",
            [
                DeckEntry("Generic Bound Commander", 1),
                DeckEntry("Generic Bound Body", 29),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.pinned_db.close()
        cls.db.close()
        cls.temporary.cleanup()

    def _combined_db(self, orig_db):
        pinned = self.pinned_db

        class _CombinedDb:
            def __getattr__(self, name):
                return getattr(pinned, name)

            def lookup(self, name, *args, **kwargs):
                try:
                    return pinned.lookup(name, *args, **kwargs)
                except KeyError:
                    return orig_db.lookup(name, *args, **kwargs)

            def by_oracle_id(self, oracle_id):
                try:
                    return pinned.by_oracle_id(oracle_id)
                except KeyError:
                    return orig_db.by_oracle_id(oracle_id)

        return _CombinedDb()

    def _with_combined_db(self, engine):
        from contextlib import contextmanager

        @contextmanager
        def _ctx():
            from quorune.oracle_ir import register_generated_programs

            register_generated_programs(
                self.pinned_db, engine.semantics, (self.pinned_db.by_oracle_id(FBLTHP_ORACLE_ID),),
                capability_registry=self.registry, capability_profile="commander_review",
                promote_exact_runtime_handlers=True, promote_exact_trigger_programs=True,
                promote_exact_effect_programs=True, promote_exact_capability_declarations=True,
            )
            combined = self._combined_db(engine.card_db)
            with patch.object(self, "db", combined), patch.object(engine, "card_db", combined):
                yield

        return _ctx()

    def _put_on_library_top(self, engine, seat: str, card_name: str, *, ref: str):
        card = self.add(engine, card_name, seat=seat, zone="library", ref=ref)
        lib = engine.state.players[seat].zones["library"]
        if card.object_id in lib:
            lib.remove(card.object_id)
        lib.append(card.object_id)
        card.zone = "library"
        return card

    def test_p1_w2_fblthp_spoils_wire_library_top_visibility_controller_only(self) -> None:
        game = self.session(108001)
        engine = game.engine
        with self._with_combined_db(engine):
            seat = engine.state.active_player
            other = next(s for s in engine.seats if s != seat)

            self.assertIsNone(library_top_visibility(engine, seat, seat))
            self.assertIsNone(library_top_visibility(engine, seat, other))

            fblthp = self.add(engine, FBLTHP_NAME, seat=seat, zone="battlefield", ref="FBLTHP-1")
            self.assertEqual(FBLTHP_ORACLE_ID, fblthp.oracle_id)
            self.assertEqual(
                LibraryTopVisibility.CONTROLLER,
                library_top_visibility(engine, seat, seat),
            )
            self.assertIsNone(library_top_visibility(engine, seat, other))
            self.assertIsNone(library_top_visibility(engine, other, other))

            fblthp.phased_out = True
            self.assertIsNone(library_top_visibility(engine, seat, seat))

            fblthp.phased_out = False
            engine.move_card(fblthp.object_id, "graveyard", reason="test cleanup")
            self.assertIsNone(library_top_visibility(engine, seat, seat))

    def test_p1_w2_fblthp_spoils_wire_staged_candidates_and_compiled_specs(self) -> None:
        game = self.session(108002)
        engine = game.engine
        with self._with_combined_db(engine):
            seat = engine.state.active_player
            bolt = self._put_on_library_top(engine, seat, "Lightning Bolt", ref="BOLT-TOP")

            self.assertEqual((), compiled_fixed_cast_lifecycle_specs(engine, bolt))
            self.assertNotIn(bolt.object_id, {c.object_id for c in staged_candidates(engine, seat)})

            self.add(engine, FBLTHP_NAME, seat=seat, zone="battlefield", ref="FBLTHP-2")
            specs = compiled_fixed_cast_lifecycle_specs(engine, bolt)
            plot_specs = [s for s in specs if s.kind is FixedCastLifecycleKind.PLOT]
            self.assertEqual(1, len(plot_specs))
            self.assertEqual("{R}", plot_specs[0].cost_text)
            self.assertIn(bolt.object_id, {c.object_id for c in staged_candidates(engine, seat)})

            mountain = self._put_on_library_top(engine, seat, "Mountain", ref="MTN-TOP")
            self.assertEqual((), compiled_fixed_cast_lifecycle_specs(engine, mountain))
            self.assertEqual((), compiled_fixed_cast_lifecycle_specs(engine, bolt))
            candidate_ids = {c.object_id for c in staged_candidates(engine, seat)}
            self.assertNotIn(mountain.object_id, candidate_ids)
            self.assertNotIn(bolt.object_id, candidate_ids)

    def test_p1_w2_fblthp_spoils_wire_build_and_commit_plot_from_library_top(self) -> None:
        game = self.session(108003)
        engine = game.engine
        with self._with_combined_db(engine):
            seat = engine.state.active_player
            engine.state.phase = "precombat_main"
            engine.state.step = "main"
            engine.state.stack.clear()
            engine.state.priority_player = seat

            fblthp = self.add(engine, FBLTHP_NAME, seat=seat, zone="battlefield", ref="FBLTHP-3")
            bolt = self._put_on_library_top(engine, seat, "Lightning Bolt", ref="BOLT-PLOT")
            engine.state.players[seat].mana_pool["R"] = 1

            offer = build_staged_cast_offer(engine, seat, bolt)
            self.assertIsNotNone(offer)
            assert offer is not None
            from quorune.rules.action_proposals import thaw_json
            payload = thaw_json(offer.payload)
            self.assertEqual("library", payload["plot_origin"]["zone"])
            self.assertEqual(
                f"{FBLTHP_PLOT_AUTHORITY_PREFIX}{fblthp.logical_object_id}",
                payload["plot_origin"]["authority"],
            )

            thawed = payload
            response = {
                "card": thawed["card"],
                "ability": thawed["ability"],
                "lifecycle": thawed["lifecycle"],
                "plot_origin": thawed["plot_origin"],
                "requirements": thawed["requirements"],
                "proposal_fingerprint": offer.fingerprint,
                "expiry_revision": offer.expiry_revision,
                "auto_pay": True,
            }
            commit_staged_cast_lifecycle(engine, seat=seat, response=response)
            self.assertEqual("exile", bolt.zone)
            designation = current_fixed_zone_cast_designation(bolt)
            self.assertIsNotNone(designation)
            assert designation is not None
            self.assertEqual(FixedCastLifecycleKind.PLOT, designation.kind)
            self.assertEqual(0, engine.state.players[seat].mana_pool.get("R", 0))

    def test_p1_w2_fblthp_spoils_wire_share_the_spoils_cast_mana_spend_context(self) -> None:
        game = self.session(108004)
        engine = game.engine
        with self._with_combined_db(engine):
            seat = engine.state.active_player
            other = next(s for s in engine.seats if s != seat)

            spoils = self.add(
                engine, SHARE_THE_SPOILS_NAME, seat=seat, zone="battlefield", ref="SPOILS-1"
            )
            self.assertEqual(SHARE_THE_SPOILS_ORACLE_ID, spoils.oracle_id)
            sources = find_active_share_the_spoils_sources(engine)
            self.assertEqual(1, len(sources))

            self._put_on_library_top(engine, seat, "Mountain", ref="MTN-SPOILS")
            bolt = self._put_on_library_top(engine, other, "Lightning Bolt", ref="BOLT-SPOILS")
            moved = exile_top_of_each_players_library(engine, source=sources[0])
            self.assertEqual(len(engine.seats), len(moved))
            self.assertEqual("exile", bolt.zone)

            ordinary = spell_mana_spend_context("Instant")
            bound = cast_mana_spend_context(engine, seat, bolt, "Instant")
            self.assertNotEqual(ordinary, bound)
            policy = current_mana_spending_policy(engine, seat, bound)
            self.assertIsNotNone(policy)
            assert policy is not None
            self.assertTrue(policy.permits("G", "R"))
            self.assertTrue(policy.permits("G", "U"))

            other_ctx = cast_mana_spend_context(engine, other, bolt, "Instant")
            self.assertEqual(ordinary, other_ctx)

            unlinked = self.add(engine, "Lightning Bolt", seat=seat, zone="exile", ref="UNLINKED-1")
            self.assertEqual(ordinary, cast_mana_spend_context(engine, seat, unlinked, "Instant"))


class LibraryPlotSessionTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(PINNED_DB)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Library Plot", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    @classmethod
    def tearDownClass(cls):
        cls.db.close()

    def test_current_plot_declarations_and_production_preflight(self):
        from quorune.preflight import semantic_preflight
        from quorune.semantics import SemanticRegistry
        from quorune.rules.fblthp_lost_on_the_range import FBLTHP_CAPABILITY

        registry = SemanticRegistry()
        result = semantic_preflight(self.db, DeckDefinition("Plot", [DeckEntry(FBLTHP_NAME)], []),
                                    registry=registry, collect_source_diagnostics=True)
        row, = result["cards"]
        self.assertEqual(("fully_playable", []), (row["status"], row["unresolved"]))
        programs = registry.programs_for_oracle(FBLTHP_ORACLE_ID)
        grants = [p for p in programs if FBLTHP_CAPABILITY in p.capability_dependencies]
        self.assertEqual(2, len(grants))
        self.assertTrue(all(p.event == "action.permission" and p.handlers for p in grants))

    def stage_actions(self, game, card):
        return [row for row in game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
                if row.get("action") == "stage_cast_lifecycle" and row.get("card") == card.ref]

    def test_private_top_staging_and_later_cast_survive_provider_departure(self):
        import json
        from common import advance_fixture_turn
        from quorune.record import authoritative_state_hash

        game = self.session(108021)
        source = self.add(game.engine, FBLTHP_NAME)
        lower = self.add(game.engine, "Island", zone="library", ref="secret-next-top")
        top = self.add(game.engine, "Grizzly Bears", zone="library", ref="secret-first-top")
        for card in (lower, top):
            card.known_to = []
            card.revealed_to = []
        self.assert_closed(game, source)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, mana={"G": 1, "C": 1})
        self.checkpoint(game)
        self.assertIn(top.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(lower.ref, json.dumps(game.packet("pilot:A", full=True)))
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            self.assertNotIn(top.ref, json.dumps(game.packet(principal, full=True)))
        offer, = self.stage_actions(game, top)
        command = {"action_id": offer["id"], "pay": "auto"}
        before = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", command).ok)
        self.assertEqual(before, authoritative_state_hash(game.state))
        result = game.act("pilot:A", command)
        self.assertTrue(result.ok, result.summary)
        self.assertFalse(game.state.stack)
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertEqual("exile", game.state.cards[top.object_id].zone)
        self.assertIn(lower.ref, json.dumps(game.packet("pilot:A", full=True)))
        self.assertNotIn(lower.ref, json.dumps(game.packet("pilot:B", full=True)))
        self.assertFalse(self.stage_actions(game, lower))
        self.assertFalse(any(row.get("card") == top.ref for row in game.engine._priority_action_hints("A")["actions"]))
        game = self.replay(game, load=True)
        game.engine.move_card(source.object_id, "graveyard", reason="Provider left before next turn")
        self.assertIsNone(library_top_visibility(game.engine, "A", "A"))
        advance_fixture_turn(game.engine)
        self.prepare(game)
        self.checkpoint(game)
        result = game.act("pilot:A", {"action_id": "cast:" + top.ref, "cost_option": "plot", "pay": "auto"})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[top.object_id].zone)
        self.replay(game)

    def test_printed_and_granted_plot_costs_are_independent_and_require_live_permission(self):
        for amount in (3, 4):
            with self.subTest(amount=amount):
                game = self.session(108022)
                source = self.add(game.engine, FBLTHP_NAME)
                top = self.add(game.engine, "Djinn of Fool's Fall", zone="library")
                self.assert_closed(game, source)
                self.assert_closed(game, top)
                self.prepare(game, mana={"C": 4, "U": 1})
                self.checkpoint(game)
                offers = self.stage_actions(game, top)
                self.assertEqual([3, 4], sorted(row["requirements"]["GENERIC"] for row in offers))
                selected, = [row for row in offers if row["requirements"]["GENERIC"] == amount]
                result = game.act("pilot:A", {"action_id": selected["id"], "pay": "auto"})
                self.assertTrue(result.ok, result.summary)
                self.assertEqual(4 - amount, sum(game.state.players["A"].mana_pool.values()))
                self.replay(game)

    def test_removed_permission_denies_library_plot(self):
        game = self.session(108023)
        source = self.add(game.engine, FBLTHP_NAME)
        top = self.add(game.engine, "Divination", zone="library")
        self.prepare(game, mana={"C": 2, "U": 1})
        self.assertIsNotNone(build_staged_cast_offer(game.engine, "A", top))
        game.engine.move_card(source.object_id, "graveyard", reason="Grant expired")
        self.assertIsNone(build_staged_cast_offer(game.engine, "A", top))


if __name__ == "__main__":
    unittest.main()
