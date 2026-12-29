"""Focused unit and real-engine tests for neutral opponent_exile_greatest_mv.

Uses InheritedNativeFixture against the pinned card database (zero fake hosts,
zero monkeypatches, zero NP016 test-local compiler/rules hooks).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.opponent_exile_greatest_mv_templates import (
    opponent_exile_greatest_mv_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import opponent_exile_greatest_mv as owner
from quorune.rules.capabilities import load_default_capability_registry


EXACT_ORACLE_TEXT = (
    "Target opponent exiles a creature or planeswalker they control with the "
    "greatest mana value among creatures and planeswalkers they control."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class OpponentExileGreatestMvUnitTests(unittest.TestCase):
    def test_template_positive_and_zero_new_caps_opponent_exile_greatest_mv(self) -> None:
        compiled = opponent_exile_greatest_mv_template(
            EXACT_ORACLE_TEXT,
            source_is_permanent=False,
        )
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(effects, (owner.opponent_exile_greatest_mv_effect(),))
        self.assertEqual(target_schema, owner.opponent_exile_greatest_mv_target_schema())
        self.assertIn(owner.MECHANIC, mechanics)

        deps = owner.node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
        )
        self.assertEqual(deps, owner.DEPENDENCIES)

        registry = load_default_capability_registry()
        for cap_id in owner.DEPENDENCIES:
            entry = registry.capability(cap_id)
            self.assertIsNotNone(entry, f"Expected reused capability {cap_id!r} in registry")
            self.assertEqual(entry["status"], "trusted")

        program = SimpleNamespace(
            event="resolve",
            active_zone="stack",
            effects=effects,
            target_schema=target_schema,
            cost_schema=None,
            handlers=(),
            event_condition=None,
            capability_dependencies=owner.DEPENDENCIES,
            provenance={"template_id": owner.TEMPLATE},
            trusted=True,
        )
        self.assertTrue(owner.is_opponent_exile_greatest_mv_program(program))
        self.assertTrue(owner.is_closed_opponent_exile_greatest_mv_program(program))

    def test_pinned_oracle_records_and_rulings_opponent_exile_greatest_mv(self) -> None:
        db = CardDatabase(_active_card_db_path())
        try:
            expected_cards = (
                ("74b8182e-54be-444a-97b1-84fc5fd3c290", "End of the Hunt", "{1}{B}", 2.0, "Sorcery", 1),
                ("9609cd5c-b537-4cb2-9dde-4b12795531f7", "Blot Out", "{2}{B}", 3.0, "Instant", 3),
            )
            for oracle_id, name, mana_cost, mana_value, type_line, min_rulings in expected_cards:
                with self.subTest(card=name):
                    try:
                        record = db.lookup(name, fuzzy=False)
                    except KeyError:
                        self.skipTest(f"{name} is not present in compact fixture database")
                    self.assertIsNotNone(record)
                    self.assertEqual(record.oracle_id, oracle_id)
                    self.assertEqual(record.mana_cost, mana_cost)
                    self.assertEqual(record.mana_value, mana_value)
                    self.assertEqual(record.type_line, type_line)
                    self.assertEqual(record.oracle_text, EXACT_ORACLE_TEXT)
                    compiled = opponent_exile_greatest_mv_template(
                        record.oracle_text,
                        source_is_permanent=False,
                    )
                    self.assertIsNotNone(compiled)
                    self.assertEqual(compiled[0], owner.TEMPLATE)
                    self.assertEqual(compiled[1], (owner.opponent_exile_greatest_mv_effect(),))
                    self.assertEqual(compiled[2], owner.opponent_exile_greatest_mv_target_schema())
                    rulings = db.rulings_for(oracle_id) if hasattr(db, "rulings_for") else ()
                    if rulings:
                        self.assertGreaterEqual(len(rulings), min_rulings)
        finally:
            db.close()

    def test_template_negative_nearby_wordings_opponent_exile_greatest_mv(self) -> None:
        self.assertIsNone(
            opponent_exile_greatest_mv_template(EXACT_ORACLE_TEXT, source_is_permanent=True)
        )
        nearby = (
            "Each opponent exiles a creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.",
            "Target player exiles a creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.",
            "Target opponent sacrifices a creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.",
            "Target opponent destroys a creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.",
            "Target opponent exiles a creature they control with the greatest mana value among creatures they control.",
            "Target opponent exiles a creature or planeswalker they control with the least mana value among creatures and planeswalkers they control.",
            "Target opponent exiles a creature or planeswalker they control with the greatest power among creatures and planeswalkers they control.",
            "Target opponent exiles up to one creature or planeswalker they control with the greatest mana value among creatures and planeswalkers they control.",
            f"{EXACT_ORACLE_TEXT} Draw a card.",
            f"({EXACT_ORACLE_TEXT})",
            "",
        )
        for text in nearby:
            with self.subTest(text=text):
                self.assertIsNone(opponent_exile_greatest_mv_template(text))


class OpponentExileGreatestMvEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Opponent exile greatest MV",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_battlefield(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["battlefield"]):
            game.engine.move_card(oid, "graveyard", log=False, semantic_events=False)

    def test_positive_greatest_mv_ignores_indestructible_and_hexproof_opponent_exile_greatest_mv(self) -> None:
        game = self.session(80507001)
        self._clear_battlefield(game, "B")
        def _add_or_skip(name, **kw):
            try:
                return self.add(game.engine, name, **kw)
            except KeyError:
                self.skipTest(f"{name} is not present in compact fixture database")

        low = self.add(game.engine, "Grizzly Bears", seat="B", ref="sentinel-low-bear-8b2")
        art = self.add(game.engine, "Gilded Lotus", seat="B", ref="sentinel-art-lotus-8b2")
        sigarda = _add_or_skip("Sigarda, Host of Herons", seat="B", ref="sentinel-sigarda-8b2")

        self.checkpoint(game)
        result = owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
        )
        self.assertEqual(result.exiled_ref, sigarda.ref)
        self.assertEqual(result.mana_value, 5)
        self.assertEqual(result.destination, "exile")
        self.assertFalse(result.replaced)
        self.assertEqual(sigarda.zone, "exile")
        self.assertEqual(low.zone, "battlefield")
        self.assertEqual(art.zone, "battlefield")

        # Indestructible permanent is also exiled when it has the greatest MV.
        avacyn = _add_or_skip("Avacyn, Angel of Hope", seat="B", ref="sentinel-avacyn-8b2")
        self.checkpoint(game)
        result2 = owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
        )
        self.assertEqual(result2.exiled_ref, avacyn.ref)
        self.assertEqual(result2.mana_value, 8)
        self.assertEqual(avacyn.zone, "exile")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_positive_ties_opponent_chooses_opponent_exile_greatest_mv(self) -> None:
        game = self.session(80507002)
        self._clear_battlefield(game, "B")
        small = self.add(game.engine, "Grizzly Bears", seat="B", ref="tie-small-8b2")
        cre = self.add(game.engine, "Hill Giant", seat="B", ref="tie-cre-8b2")
        pw = self.add(game.engine, "Jace, the Mind Sculptor", seat="B", ref="tie-pw-8b2")

        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        # Tied without explicit opponent choice must fail closed with rollback hash preserved.
        with self.assertRaises(GameRuleError):
            owner.apply_opponent_exile_greatest_mv(
                game.engine,
                controller="A",
                target_opponent="B",
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        result = owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
            chosen_ref=pw.ref,
        )
        self.assertEqual(set(result.candidates), {cre.ref, pw.ref})
        self.assertEqual(result.exiled_ref, pw.ref)
        self.assertEqual(result.mana_value, 4)
        self.assertEqual(pw.zone, "exile")
        self.assertEqual(cre.zone, "battlefield")
        self.assertEqual(small.zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_negative_zero_eligible_opponent_exile_greatest_mv(self) -> None:
        game = self.session(80507003)
        self._clear_battlefield(game, "B")
        land = self.add(game.engine, "Plains", seat="B", ref="zero-land-8b2")
        art = self.add(game.engine, "Gilded Lotus", seat="B", ref="zero-art-8b2")

        self.checkpoint(game)
        result = owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
        )
        self.assertIsNone(result.exiled_ref)
        self.assertIsNone(result.mana_value)
        self.assertEqual(result.candidates, ())
        self.assertEqual(land.zone, "battlefield")
        self.assertEqual(art.zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_multiplayer_opponent_scoping_opponent_exile_greatest_mv(self) -> None:
        game = self.session(80507004)
        self._clear_battlefield(game, "B")
        self._clear_battlefield(game, "C")
        b_cre = self.add(game.engine, "Hill Giant", seat="B", ref="mp-b-giant-8b2")
        try:
            c_cre = self.add(game.engine, "Avacyn, Angel of Hope", seat="C", ref="mp-c-avacyn-8b2")
        except KeyError:
            self.skipTest("Avacyn, Angel of Hope is not present in compact fixture database")

        self.checkpoint(game)
        result = owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
        )
        self.assertEqual(result.exiled_ref, b_cre.ref)
        self.assertEqual(result.mana_value, 4)
        self.assertEqual(b_cre.zone, "exile")
        self.assertEqual(c_cre.zone, "battlefield")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_privacy_hand_not_exposed_opponent_exile_greatest_mv(self) -> None:
        game = self.session(80507005)
        self._clear_battlefield(game, "B")
        try:
            secret_hand = self.add(
                game.engine,
                "Avacyn, Angel of Hope",
                seat="B",
                zone="hand",
                ref="sentinel-hand-blot-7c3e9a",
            )
        except KeyError:
            self.skipTest("Avacyn, Angel of Hope is not present in compact fixture database")
        bf_cre = self.add(game.engine, "Grizzly Bears", seat="B", ref="priv-bf-bear-8b2")

        self.checkpoint(game)
        result = owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
        )
        self.assertEqual(result.exiled_ref, bf_cre.ref)
        self.assertEqual(secret_hand.zone, "hand")

        for principal in ("pilot:A", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn("sentinel-hand-blot-7c3e9a", pkt_text)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_rollback_and_invalid_inputs_opponent_exile_greatest_mv(self) -> None:
        game = self.session(80507006)
        self._clear_battlefield(game, "B")
        cre1 = self.add(game.engine, "Hill Giant", seat="B", ref="rb-giant-8b2")
        self.add(game.engine, "Jace, the Mind Sculptor", seat="B", ref="rb-jace-8b2")

        self.checkpoint(game)
        hash_before = authoritative_state_hash(game.state)

        for controller, target_opponent, chosen_ref in (
            ("A", "B", "sentinel-missing-ref-8b2"),
            ("A", "A", cre1.ref),
            ("Z", "B", cre1.ref),
            ("A", "Z", cre1.ref),
        ):
            with self.subTest(controller=controller, target_opponent=target_opponent, chosen_ref=chosen_ref):
                with self.assertRaises(GameRuleError):
                    owner.apply_opponent_exile_greatest_mv(
                        game.engine,
                        controller=controller,
                        target_opponent=target_opponent,
                        chosen_ref=chosen_ref,
                    )
                self.assertEqual(authoritative_state_hash(game.state), hash_before)

        owner.apply_opponent_exile_greatest_mv(
            game.engine,
            controller="A",
            target_opponent="B",
            chosen_ref=cre1.ref,
        )
        self.assertNotEqual(authoritative_state_hash(game.state), hash_before)
        self.assertEqual(cre1.zone, "exile")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def _add_or_skip(self, game, name: str, **kwargs):
        try:
            return self.add(game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def _find_cast_action(self, game, seat: str, card_ref: str) -> dict:
        packet = game.packet(f"pilot:{seat}", full=True)
        decision = packet.get("decision") or {}
        actions = (decision.get("ctx") or {}).get("legal", {}).get("actions") or []
        match = next(
            (action for action in actions if action.get("action") == "cast" and action.get("card") == card_ref),
            None,
        )
        self.assertIsNotNone(match, f"Expected legal cast action for {card_ref!r} in {actions!r}")
        return match

    def _pass_priority_until_non_priority(self, game, *, max_steps: int = 20):
        for _ in range(max_steps):
            principals = list(game.pending_principals())
            if not principals:
                return None, None
            principal = principals[0]
            packet = game.packet(principal, full=True)
            decision = packet.get("decision")
            if not decision:
                return None, None
            if decision.get("kind") != "priority":
                return principal, decision
            if not game.state.stack:
                return principal, decision
            result = game.act(principal, {"a": "pass"})
            self.assertTrue(result.ok, result.summary)
        self.fail("Stack did not settle within max_steps")

    def _assert_hand_sentinel_hidden(self, game, sentinel_ref: str, owner_seat: str = "B") -> None:
        for seat in ("A", "B", "C", "D"):
            if seat == owner_seat:
                continue
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(f"pilot:{seat}", full=True)))
            self.assertNotIn(sentinel_ref, pkt_text)
        spec_text = json.dumps(packet_without_decision_capability(game.packet("spectator", full=True)))
        self.assertNotIn(sentinel_ref, spec_text)

    def test_e2e_catalog_action_tie_choice_privacy_and_rollback_opponent_exile_greatest_mv(self) -> None:
        cases = (
            ("End of the Hunt", ("Swamp", "Plains"), 80507101, "sentinel-hand-eoth-9b4a1c"),
            ("Blot Out", ("Swamp", "Plains", "Plains"), 80507102, "sentinel-hand-blot-e2e-7d2e8f"),
        )
        for card_name, lands, seed, sentinel_ref in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                self._clear_battlefield(game, "B")
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-land-{seed}-{idx}")
                low = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-low-{seed}")
                cre = self.add(game.engine, "Hill Giant", seat="B", ref=f"e2e-cre-{seed}")
                pw = self._add_or_skip(game, "Jace, the Mind Sculptor", seat="B", ref=f"e2e-pw-{seed}")
                pw.counters["loyalty"] = 3
                secret_hand = self.add(
                    game.engine,
                    "Hill Giant",
                    seat="B",
                    zone="hand",
                    ref=sentinel_ref,
                )
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-spell-{seed}")
                self.prepare(game)

                programs = game.engine.semantics.programs_for_oracle(spell.oracle_id)
                self.assertEqual(len(programs), 1)
                self.assertEqual(programs[0].trust_level, "trusted")
                self.assertFalse(programs[0].requires_arbiter)
                self.assertTrue(game.engine.semantic_program_is_current_trusted(programs[0]))

                cast_action = self._find_cast_action(game, "A", spell.ref)
                cast_res = game.act(
                    "pilot:A",
                    {
                        "a": cast_action["action"],
                        "card": cast_action["card"],
                        "targets": ["B"],
                        "auto_pay": True,
                    },
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                self.assertEqual(principal, "pilot:B")
                self.assertEqual(decision["kind"], "choice.apnap")
                self.assertNotEqual(decision["kind"], "arbiter.resolve")
                self.assertEqual(set(decision["ctx"]["options"]), {cre.ref, pw.ref})
                self.assertNotIn(low.ref, decision["ctx"]["options"])
                self.assertNotIn(sentinel_ref, decision["ctx"]["options"])

                # Privacy sentinel stays hidden both during choice.apnap and after resolution.
                self._assert_hand_sentinel_hidden(game, sentinel_ref, owner_seat="B")

                # Negative rollback checks: wrong actor, non-greatest MV, and hidden hand ref.
                before_choice_hash = authoritative_state_hash(game.state)
                for bad_principal, bad_payload in (
                    ("pilot:A", {"a": "choose", "cards": [pw.ref]}),
                    ("pilot:B", {"a": "choose", "cards": [low.ref]}),
                    ("pilot:B", {"a": "choose", "cards": [sentinel_ref]}),
                ):
                    with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                        bad_res = game.act(bad_principal, bad_payload)
                        self.assertFalse(bad_res.ok)
                        self.assertEqual(authoritative_state_hash(game.state), before_choice_hash)

                # Opponent B chooses the planeswalker on the MV-4 tie.
                choose_res = game.act("pilot:B", {"a": "choose", "cards": [pw.ref]})
                self.assertTrue(choose_res.ok, choose_res.summary)
                # Re-read from game.state.cards after negative rollback restored a state snapshot.
                self.assertEqual(game.state.cards[pw.object_id].zone, "exile")
                self.assertEqual(game.state.cards[cre.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[low.object_id].zone, "battlefield")
                self.assertEqual(game.state.cards[secret_hand.object_id].zone, "hand")
                self._assert_hand_sentinel_hidden(game, sentinel_ref, owner_seat="B")

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_ignores_indestructible_and_hexproof_opponent_exile_greatest_mv(self) -> None:
        cases = (
            ("End of the Hunt", ("Swamp", "Plains"), "Sigarda, Host of Herons", 80507103, 5),
            ("Blot Out", ("Swamp", "Plains", "Plains"), "Avacyn, Angel of Hope", 80507104, 8),
        )
        for card_name, lands, threat_name, seed, _expected_mv in cases:
            with self.subTest(card=card_name, threat=threat_name):
                game = self.session(seed)
                self._clear_battlefield(game, "B")
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-ih-land-{seed}-{idx}")
                low = self.add(game.engine, "Grizzly Bears", seat="B", ref=f"e2e-ih-low-{seed}")
                threat = self._add_or_skip(game, threat_name, seat="B", ref=f"e2e-ih-threat-{seed}")
                spell = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-ih-spell-{seed}")
                self.prepare(game)

                cast_action = self._find_cast_action(game, "A", spell.ref)
                cast_res = game.act(
                    "pilot:A",
                    {
                        "a": cast_action["action"],
                        "card": cast_action["card"],
                        "targets": ["B"],
                        "auto_pay": True,
                    },
                )
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                self.assertEqual(principal, "pilot:B")
                self.assertEqual(decision["kind"], "choice.apnap")
                self.assertEqual(decision["ctx"]["options"], [threat.ref])

                choose_res = game.act("pilot:B", {"a": "choose", "cards": [threat.ref]})
                self.assertTrue(choose_res.ok, choose_res.summary)
                self.assertEqual(threat.zone, "exile")
                self.assertEqual(low.zone, "battlefield")

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
