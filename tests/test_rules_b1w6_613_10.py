"""CR 613.10 post-object timestamp-ordered player continuous effect tests (Rules B1-w6)."""
from __future__ import annotations

import scenario_protocol_fixture as scenario
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import (
    GRANTED_STATIC_CHARACTERISTIC_EVENT,
    ProtectionQualityKind,
    ProtectionSpec,
    StaticComponentSpec,
    ability_fragment_to_dict,
)
from quorune.all_player_turn_rule_model import AllPlayerTurnRule, ResolvedAllPlayerTurnRule
from quorune.carddb import CardDatabase
from quorune.continuous_effects import CharacteristicState, evaluate_continuous_effects
from quorune.deck import DeckDefinition, DeckEntry
from quorune.linked_card_type import ANNOTATION, PROTECTION_HANDLER, LinkedCardTypeChoice
from quorune.rules.linked_entry_opponent import entry_opponent_copy_form
from quorune.model import CardInstance
from quorune.qualified_hexproof import TURN_PLAYER_COLOR_HEXPROOF
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_player_protection import (
    CAPABILITY as OPP_CAPABILITY,
    DEPENDENCIES as OPP_DEPENDENCIES,
    HANDLER as OPP_HANDLER,
    descriptor as opp_descriptor,
    opponent_protection_entries,
    opponent_protection_fragments,
)
from quorune.semantic_runtime.player_target_protection import (
    CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION,
    CONTROLLER_TURN_PLAYER_HEXPROOF_HANDLER_ID,
    PLAYER_TARGET_PROTECTION_HANDLER_ID,
    PlayerContinuousEffectEntry,
    PlayerContinuousEffectKind,
    PlayerContinuousEffectsSnapshot,
    current_player_protection_characteristics,
    current_player_target_keywords,
    evaluate_player_continuous_effects,
)
from quorune.turn_match_outcome_model import ResolvedTurnMatchOutcomeProtection
from scripts.build_test_database import build_fixture_database


ABS_VIRTUE_TEXT = (
    "This spell can't be countered.\nFlying\nYou have protection from each of your opponents. "
    "(You can't be dealt damage, enchanted, or targeted by anything controlled by your opponents.)"
)


def _program(key, handlers, *, dependencies=(), active_zone="battlefield", event="characteristics.evaluate"):
    return SimpleNamespace(
        key=key,
        event=event,
        active_zone=active_zone,
        handlers=tuple(handlers),
        effects=(),
        target_schema=None,
        cost_schema=None,
        capability_dependencies=tuple(dependencies),
    )


def _card(object_id, ref, controller, *, zone_timestamp=0, phased_out=False, annotations=None):
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"oracle:{object_id}",
        printed_name=f"Fixture {object_id}",
        owner=controller,
        controller=controller,
        zone="battlefield",
        zone_timestamp=zone_timestamp,
        phased_out=phased_out,
        annotations=dict(annotations or {}),
    )


def _host(cards, players, *, semantics=None, fragments_by_id=None, continuous_effects=(), active_player="A",
          active_seats=("A", "B", "C", "D"), trusted=True):
    semantics = dict(semantics or {})
    fragments_by_id = dict(fragments_by_id or {})
    return SimpleNamespace(
        state=SimpleNamespace(
            players=players,
            cards={card.object_id: card for card in cards},
            continuous_effects=list(continuous_effects),
            active_player=active_player,
        ),
        active_seats=tuple(active_seats),
        semantics=semantics,
        _effective_ability_fragments=lambda card: tuple(fragments_by_id.get(card.object_id, ())),
        semantic_program_is_current_trusted=lambda _program: trusted,
    )


class Cr613_10EvaluatorUnitTests(unittest.TestCase):
    def test_positive_unifies_all_player_sources_in_timestamp_order(self):
        c_hex = _card("perm:hex", "P1", "A", zone_timestamp=5)
        c_turn = _card("perm:turn", "P2", "A", zone_timestamp=15)
        c_link = _card("perm:link", "P3", "A", zone_timestamp=25)
        c_link.annotations[ANNOTATION] = {
            "choice": LinkedCardTypeChoice(
                card_type="creature",
                component_id="oracle:perm:link:0",
                origin_logical_id=c_link.logical_object_id,
                all_types=True,
            ).to_dict(),
            "logical_object_id": c_link.logical_object_id,
            "face": c_link.active_face,
            "copy_form": entry_opponent_copy_form(c_link),
            "consumer": "sem:link",
        }
        c_opp = _card("perm:opp", "P4", "A", zone_timestamp=35)

        semantics = {
            "sem:hex": _program("sem:hex", [{
                "handler_id": PLAYER_TARGET_PROTECTION_HANDLER_ID,
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "keyword": "shroud",
            }]),
            "sem:turn": _program("sem:turn", [{
                "handler_id": CONTROLLER_TURN_PLAYER_HEXPROOF_HANDLER_ID,
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "keyword": "hexproof",
                "source_condition": CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION.to_dict(),
            }]),
            "sem:link": _program("sem:link", [{
                "handler_id": PROTECTION_HANDLER,
                "schema_version": 1,
                "event": "characteristics.evaluate",
            }]),
            "sem:opp": _program("sem:opp", [opp_descriptor()], dependencies=OPP_DEPENDENCIES),
        }
        fragments_by_id = {
            c_hex.object_id: (StaticComponentSpec("sem:hex"),),
            c_turn.object_id: (StaticComponentSpec("sem:turn"),),
            c_link.object_id: (StaticComponentSpec("sem:link"),),
            c_opp.object_id: (StaticComponentSpec("sem:opp"),),
        }
        turn_rule = ResolvedAllPlayerTurnRule("PR1", "S1", 10, AllPlayerTurnRule.HEXPROOF, player="A")
        global_rule = ResolvedAllPlayerTurnRule("PR2", "S2", 20, AllPlayerTurnRule.NO_LIFE_LOSS, player=None)
        outcome_rule = ResolvedTurnMatchOutcomeProtection("OP1", "S3", 30, "A")

        player_a = SimpleNamespace(
            zones={"battlefield": [c_opp.object_id, c_link.object_id, c_turn.object_id, c_hex.object_id]},
            stats={
                TURN_PLAYER_COLOR_HEXPROOF: ["R"],
                "protection_from_everything_until_next_turn": True,
            },
        )
        host = _host(
            [c_hex, c_turn, c_link, c_opp],
            {"A": player_a},
            semantics=semantics,
            fragments_by_id=fragments_by_id,
            continuous_effects=[outcome_rule, global_rule, turn_rule],
            active_player="A",
        )

        # Object-layer evaluator remains separate from player-layer CR 613.10.
        obj = evaluate_continuous_effects(
            CharacteristicState(name="Grizzly Bears", card_types={"Creature"}, power=2, toughness=2),
            (),
        )
        self.assertEqual("Grizzly Bears", obj.characteristics["name"])

        snapshot = evaluate_player_continuous_effects(host, "A")
        self.assertIsInstance(snapshot, PlayerContinuousEffectsSnapshot)
        timestamps = [entry.timestamp for entry in snapshot.entries]
        self.assertEqual(sorted(timestamps), timestamps)
        self.assertEqual([0, 0, 5, 10, 15, 20, 25, 30, 35, 35, 35], timestamps)

        self.assertEqual(
            frozenset({"hexproof from red", "shroud", "hexproof"}),
            snapshot.target_keywords,
        )
        self.assertEqual(snapshot.target_keywords, current_player_target_keywords(host, "A"))
        self.assertEqual((AllPlayerTurnRule.HEXPROOF, AllPlayerTurnRule.NO_LIFE_LOSS), snapshot.turn_rules)
        self.assertTrue(snapshot.has_match_outcome_protection)

        protection = current_player_protection_characteristics(host, "A")
        self.assertEqual(list(snapshot.protection_fragments), protection["ability_fragments"])
        qualities = [frag["value"]["quality_kind"] for frag in protection["ability_fragments"]]
        self.assertEqual(["everything", "card_type", "player", "player", "player"], qualities)
        opponents = [frag["value"]["quality"] for frag in protection["ability_fragments"][2:]]
        self.assertEqual(["B", "C", "D"], opponents)

        # Exact same output under permuted battlefield and journal orders.
        player_a_perm = SimpleNamespace(
            zones={"battlefield": [c_hex.object_id, c_opp.object_id, c_turn.object_id, c_link.object_id]},
            stats=dict(player_a.stats),
        )
        host_perm = _host(
            [c_opp, c_link, c_hex, c_turn],
            {"A": player_a_perm},
            semantics=semantics,
            fragments_by_id=fragments_by_id,
            continuous_effects=[turn_rule, outcome_rule, global_rule],
            active_player="A",
        )
        self.assertEqual(snapshot, evaluate_player_continuous_effects(host_perm, "A"))

    def test_timestamp_grant_overrides_zone_timestamp_and_tie_breakers_are_deterministic(self):
        c_early_zone_late_grant = _card("perm:a", "PA", "A", zone_timestamp=2)
        c_mid_zone = _card("perm:b", "PB", "A", zone_timestamp=10)
        c_tie_1 = _card("perm:z", "PZ", "A", zone_timestamp=20)
        c_tie_2 = _card("perm:m", "PM", "A", zone_timestamp=20)

        semantics = {
            "sem:k": _program("sem:k", [{
                "handler_id": PLAYER_TARGET_PROTECTION_HANDLER_ID,
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "keyword": "hexproof",
            }]),
            "sem:opp": _program("sem:opp", [opp_descriptor()], dependencies=OPP_DEPENDENCIES),
        }
        fragments_by_id = {
            c_early_zone_late_grant.object_id: (
                StaticComponentSpec("sem:k", schema_version=3, event=GRANTED_STATIC_CHARACTERISTIC_EVENT, grant_timestamp=50),
            ),
            c_mid_zone.object_id: (StaticComponentSpec("sem:k"),),
            c_tie_1.object_id: (StaticComponentSpec("sem:opp"),),
            c_tie_2.object_id: (StaticComponentSpec("sem:opp"),),
        }
        player_a = SimpleNamespace(
            zones={"battlefield": [c_tie_1.object_id, c_early_zone_late_grant.object_id, c_tie_2.object_id, c_mid_zone.object_id]},
            stats={},
        )
        host = _host(
            [c_early_zone_late_grant, c_mid_zone, c_tie_1, c_tie_2],
            {"A": player_a},
            semantics=semantics,
            fragments_by_id=fragments_by_id,
            active_seats=("A", "B", "C"),
        )

        # Grant timestamp (50) sorts after zone timestamp (10) and tie (20).
        snapshot = evaluate_player_continuous_effects(host, "A")
        order = [(e.timestamp, e.source_id) for e in snapshot.entries]
        self.assertEqual(
            [
                (10, "perm:b"),
                (20, "perm:m"),
                (20, "perm:m"),
                (20, "perm:z"),
                (20, "perm:z"),
                (50, "perm:a"),
            ],
            order,
        )

        # Duplicate opponent-protection sources preserve both entries but deduplicate fragments.
        opp_entries = opponent_protection_entries(host, "A")
        self.assertEqual(["perm:m", "perm:z"], [e.object_id for e in opp_entries])
        self.assertEqual([20, 20], [e.timestamp for e in opp_entries])
        self.assertEqual(2, len(opponent_protection_fragments(host, "A")))
        self.assertEqual(2, len(snapshot.protection_fragments))

    def test_negative_scoping_phased_untrusted_and_malformed_entry_fail_closed(self):
        c_phased = _card("perm:phased", "P1", "A", zone_timestamp=1, phased_out=True)
        c_stolen = _card("perm:stolen", "P2", "B", zone_timestamp=2)
        c_turn = _card("perm:turn", "P3", "A", zone_timestamp=3)
        c_bad_opp = _card("perm:bad_opp", "P4", "A", zone_timestamp=4)
        c_missing_dep = _card("perm:no_dep", "P5", "A", zone_timestamp=5)

        semantics = {
            "sem:k": _program("sem:k", [{
                "handler_id": PLAYER_TARGET_PROTECTION_HANDLER_ID,
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "keyword": "shroud",
            }]),
            "sem:turn": _program("sem:turn", [{
                "handler_id": CONTROLLER_TURN_PLAYER_HEXPROOF_HANDLER_ID,
                "schema_version": 1,
                "event": "characteristics.evaluate",
                "keyword": "hexproof",
                "source_condition": CONTROLLER_TURN_PLAYER_HEXPROOF_CONDITION.to_dict(),
            }]),
            "sem:bad_opp": _program("sem:bad_opp", [opp_descriptor()], dependencies=OPP_DEPENDENCIES, active_zone="graveyard"),
            "sem:no_dep": _program("sem:no_dep", [opp_descriptor()], dependencies=(OPP_CAPABILITY,)),
        }
        fragments_by_id = {
            c_phased.object_id: (StaticComponentSpec("sem:k"),),
            c_stolen.object_id: (StaticComponentSpec("sem:k"),),
            c_turn.object_id: (StaticComponentSpec("sem:turn"),),
            c_bad_opp.object_id: (StaticComponentSpec("sem:bad_opp"),),
            c_missing_dep.object_id: (StaticComponentSpec("sem:no_dep"),),
        }
        player_a = SimpleNamespace(
            zones={"battlefield": [c_phased.object_id, c_stolen.object_id, c_turn.object_id, c_bad_opp.object_id, c_missing_dep.object_id]},
            stats={},
        )
        other_turn_rule = ResolvedAllPlayerTurnRule("PRB", "SB", 1, AllPlayerTurnRule.HEXPROOF, player="B")
        other_outcome = ResolvedTurnMatchOutcomeProtection("OPB", "SB", 2, "B")
        host = _host(
            [c_phased, c_stolen, c_turn, c_bad_opp, c_missing_dep],
            {"A": player_a},
            semantics=semantics,
            fragments_by_id=fragments_by_id,
            continuous_effects=[other_turn_rule, other_outcome],
            active_player="B",  # Not A's turn!
        )

        snapshot = evaluate_player_continuous_effects(host, "A")
        self.assertEqual((), snapshot.entries)
        self.assertEqual(frozenset(), snapshot.target_keywords)
        self.assertEqual((), snapshot.protection_fragments)
        self.assertEqual((), snapshot.turn_rules)
        self.assertFalse(snapshot.has_match_outcome_protection)
        self.assertEqual((), opponent_protection_fragments(host, "A"))

        # Missing seat fails closed.
        missing = evaluate_player_continuous_effects(host, "Z")
        self.assertEqual((), missing.entries)
        self.assertEqual(frozenset(), current_player_target_keywords(host, "Z"))
        self.assertEqual({"ability_fragments": []}, current_player_protection_characteristics(host, "Z"))

        # Untrusted program grants nothing.
        host_untrusted = _host(
            [c_turn],
            {"A": SimpleNamespace(zones={"battlefield": [c_turn.object_id]}, stats={})},
            semantics=semantics,
            fragments_by_id=fragments_by_id,
            active_player="A",
            trusted=False,
        )
        self.assertEqual((), evaluate_player_continuous_effects(host_untrusted, "A").entries)

        # Seat not in active_seats grants no opponent protection.
        c_valid_opp = _card("perm:ok", "POK", "A", zone_timestamp=1)
        host_inactive = _host(
            [c_valid_opp],
            {"A": SimpleNamespace(zones={"battlefield": [c_valid_opp.object_id]}, stats={})},
            semantics={"sem:opp": _program("sem:opp", [opp_descriptor()], dependencies=OPP_DEPENDENCIES)},
            fragments_by_id={c_valid_opp.object_id: (StaticComponentSpec("sem:opp"),)},
            active_seats=("B", "C"),
        )
        self.assertEqual((), opponent_protection_fragments(host_inactive, "A"))

        # Entry validation rejects malformed timestamps/ids/kinds.
        for kwargs in (
            dict(timestamp=-1, source_order=0, effect_id="e", source_id="s", player="A",
                 kind=PlayerContinuousEffectKind.TARGET_KEYWORD, payload="hexproof"),
            dict(timestamp=True, source_order=0, effect_id="e", source_id="s", player="A",
                 kind=PlayerContinuousEffectKind.TARGET_KEYWORD, payload="hexproof"),
            dict(timestamp=0, source_order=-1, effect_id="e", source_id="s", player="A",
                 kind=PlayerContinuousEffectKind.TARGET_KEYWORD, payload="hexproof"),
            dict(timestamp=0, source_order=0, effect_id="", source_id="s", player="A",
                 kind=PlayerContinuousEffectKind.TARGET_KEYWORD, payload="hexproof"),
            dict(timestamp=0, source_order=0, effect_id="e", source_id="", player="A",
                 kind=PlayerContinuousEffectKind.TARGET_KEYWORD, payload="hexproof"),
            dict(timestamp=0, source_order=0, effect_id="e", source_id="s", player="",
                 kind=PlayerContinuousEffectKind.TARGET_KEYWORD, payload="hexproof"),
            dict(timestamp=0, source_order=0, effect_id="e", source_id="s", player="A",
                 kind="hexproof", payload="hexproof"),
        ):
            with self.assertRaises(ValueError):
                PlayerContinuousEffectEntry(**kwargs)


class Cr613_10MultiplayerReplayTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory()
        folder = Path(cls.temporary.name)
        base = json.loads((ROOT / "tests/fixtures/bound-effect-program-cards.json").read_bytes())
        cards = [row for row in base["cards"] if row["name"] in {"Generic Bound Commander", "Generic Bound Plains"}]

        def row(i, name, kind, cost, cmc, text="", power=None, toughness=None):
            return {
                **base["cards"][0],
                "oracle_id": f"00000000-0000-4000-8000-{961310 + i:012d}",
                "name": name,
                "type_line": kind,
                "mana_cost": cost,
                "cmc": cmc,
                "oracle_text": text,
                "power": power,
                "toughness": toughness,
                "colors": [],
                "color_identity": [],
                "keywords": [],
            }

        virtue = row(0, "Absolute Virtue", "Legendary Creature — Avatar Warrior", "{6}{W}{U}", 8, ABS_VIRTUE_TEXT, "8", "8")
        virtue.update(
            oracle_id="d4fddf20-6b3a-42c3-a245-002dacbb4725",
            colors=["U", "W"],
            color_identity=["U", "W"],
            keywords=["Flying"],
        )
        aegis = row(1, "Aegis of the Gods", "Enchantment Creature — Human Soldier", "{1}{W}", 2, "You have hexproof.", "2", "1")
        aegis.update(colors=["W"], color_identity=["W"])
        bolt = row(2, "Probe Bolt", "Instant", "{R}", 1, "Probe Bolt deals 2 damage to any target.")
        bolt.update(colors=["R"], color_identity=["R"])
        cards.extend((virtue, aegis, bolt))

        fixture = folder / "cr613_10.json"
        fixture.write_text(json.dumps({**base, "cards": cards, "rulings": []}), encoding="utf-8")
        database = folder / "cr613_10.sqlite3"
        build_fixture_database([fixture], database)
        cls.db = CardDatabase(database)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "CR 613.10 fixture",
            [DeckEntry("Generic Bound Commander", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def test_multiplayer_timestamp_order_targeting_and_replay_identical(self):
        game = self.session(613101)
        aegis = self.add(game.engine, "Aegis of the Gods", seat="A")
        virtue = self.add(game.engine, "Absolute Virtue", seat="A")
        bolt_b = self.add(game.engine, "Probe Bolt", seat="B", zone="hand")
        for card in (aegis, virtue, bolt_b):
            self.assert_closed(game, card)

        # Journaled turn rule & match outcome protection interleaved with battlefield timestamps.
        t_aegis = game.state.cards[aegis.object_id].zone_timestamp
        t_virtue = game.state.cards[virtue.object_id].zone_timestamp
        rule_early = ResolvedAllPlayerTurnRule("PR-early", "S-early", max(0, t_aegis), AllPlayerTurnRule.NO_LIFE_LOSS, player=None)
        outcome_late = ResolvedTurnMatchOutcomeProtection("OP-late", "S-late", t_virtue + 5, "A")
        game.state.continuous_effects.extend([outcome_late, rule_early])

        scenario.prepare_checkpoint(self, game, actor="B", active="B", mana={"R": 1})

        before_hash = authoritative_state_hash(game.state)
        before_a = evaluate_player_continuous_effects(game.engine, "A")
        before_b = evaluate_player_continuous_effects(game.engine, "B")

        # Seat A receives strictly timestamp-ordered entries across all sources.
        self.assertEqual([e.timestamp for e in before_a.entries], sorted(e.timestamp for e in before_a.entries))
        self.assertIn("hexproof", before_a.target_keywords)
        self.assertEqual(3, len(before_a.protection_fragments))
        self.assertEqual(["B", "C", "D"], [f["value"]["quality"] for f in before_a.protection_fragments])
        self.assertEqual((AllPlayerTurnRule.NO_LIFE_LOSS,), before_a.turn_rules)
        self.assertTrue(before_a.has_match_outcome_protection)

        # Seat B receives only the global rule, not A's static grants or outcome protection.
        self.assertEqual(frozenset(), before_b.target_keywords)
        self.assertEqual((), before_b.protection_fragments)
        self.assertEqual((AllPlayerTurnRule.NO_LIFE_LOSS,), before_b.turn_rules)
        self.assertFalse(before_b.has_match_outcome_protection)

        # Opponent cannot legally target A, can target C.
        offer = self.action(game, "B", bolt_b)
        self.assertNotIn("A", offer["target_schema"]["legal_refs"])
        self.assertIn("C", offer["target_schema"]["legal_refs"])
        self.assertFalse(game.act("pilot:B", {"action_id": offer["id"], "targets": ["A"], "pay": "auto"}).ok)
        self.assertEqual(before_hash, authoritative_state_hash(game.state))

        # Round-trip through full save/load replay produces identical hash and CR 613.10 snapshot.
        replayed = self.replay(game, load=True)
        self.assertEqual(before_hash, authoritative_state_hash(replayed.state))
        self.assertEqual(before_a, evaluate_player_continuous_effects(replayed.engine, "A"))
        self.assertEqual(before_b, evaluate_player_continuous_effects(replayed.engine, "B"))

        # Codec round-trip preserves exact timestamps on journaled records.
        self.assertEqual(rule_early, ResolvedAllPlayerTurnRule.from_dict(rule_early.to_dict()))
        self.assertEqual(outcome_late, ResolvedTurnMatchOutcomeProtection.from_dict(outcome_late.to_dict()))


if __name__ == "__main__":
    unittest.main()
