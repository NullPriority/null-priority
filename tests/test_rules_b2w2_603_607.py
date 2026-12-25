"""Focused behavioral witnesses (Worker B2-w2) for CR 603/607 rules.

Covers:
- CR 603.2f: universal all-players-visibility predicate in trigger discovery
  (hand, library, face-down exile/command/battlefield, cycling, revealed sources,
  and hidden-information projection isolation).
- CR 603.6b: continuous effects (P/T anthems, layer 6 ability removal via
  Humility, layer 7b/7c interaction, and granted ETB triggers) apply the moment
  a permanent enters the battlefield before trigger discovery runs.
- CR 607.2h (runtime guard only): fail-closed validation of
  `linked_static_paragraph` / `authorizing_paragraph` provenance matching.
  Compiler emission of paragraph provenance remains outside B2-w2's ownership.
"""

from __future__ import annotations

from dataclasses import replace
import json
from pathlib import Path
import unittest
from unittest.mock import patch

from common import ROOT, find_fixture_card, keep_all, load_assets, make_session, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.ability_fragments import GrantedTriggeredAbilitySpec
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantics import SemanticProgram
from native_database_fixture import native_database_teardown
from card_setup_support import make_default_test_session


class B2w2VisibilityTriggerTests(unittest.TestCase):
    """CR 603.2f: an object must be visible to all players in order to trigger."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int):
        session = make_default_test_session(
            self,
            make_session_fn=make_session,
            players=2,
            seed=seed,
            keep_all_fn=keep_all,
        )
        engine = session.engine
        engine.state.priority_player = "A"
        engine.state.stack.clear()
        return session, engine

    def _register_trigger(self, engine, card: CardInstance, *, key_suffix: str, active_zone: str, event: str, label: str):
        program = SemanticProgram(
            key=f"{card.oracle_id}:b2w2:{key_suffix}",
            label=label,
            oracle_id=card.oracle_id,
            ability_id=f"b2w2:{key_suffix}",
            active_zone=active_zone,
            event=event,
            effects=[],
        )
        engine.semantics.put(program)
        return program

    def test_b2w2_603_2f_unrevealed_hand_and_library_sources_do_not_trigger(self) -> None:
        session, engine = self.make_engine(6032601)
        hand_card = find_fixture_card(engine, "A", "Sensei's Divining Top")
        lib_card = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(hand_card.object_id, "hand", controller="A", log=False)
        engine.move_card(lib_card.object_id, "library", controller="A", log=False)

        self._register_trigger(
            engine, hand_card, key_suffix="hand", active_zone="hand",
            event="test.b2w2-hidden", label="B2w2 hidden hand trigger",
        )
        self._register_trigger(
            engine, lib_card, key_suffix="lib", active_zone="library",
            event="test.b2w2-hidden", label="B2w2 hidden library trigger",
        )

        # Negative: unrevealed objects in hand or library never trigger.
        self.assertEqual(
            [],
            engine._dispatch_semantic_event("test.b2w2-hidden", {}, sources=[hand_card, lib_card]),
        )
        self.assertFalse(engine.state.pending_trigger_batches)
        self.assertFalse(engine.state.stack)

        # Hidden-information check: opponent B's packet leaks neither hidden card ref.
        opponent_packet = json.dumps(session.packet("pilot:B", full=True))
        self.assertNotIn(hand_card.ref, opponent_packet)
        self.assertNotIn(lib_card.ref, opponent_packet)

        # Positive: when the object IS revealed to all players, the trigger fires.
        refs = engine._dispatch_semantic_event(
            "test.b2w2-hidden", {"source_revealed": True}, sources=[hand_card, lib_card],
        )
        self.assertEqual(2, len(refs))

    def test_b2w2_603_2f_cycling_event_only_exposes_the_cycled_hand_card(self) -> None:
        _session, engine = self.make_engine(6032602)
        cycled = find_fixture_card(engine, "A", "Sensei's Divining Top")
        bystander = find_fixture_card(engine, "A", "Sol Ring")
        engine.move_card(cycled.object_id, "hand", controller="A", log=False)
        engine.move_card(bystander.object_id, "hand", controller="A", log=False)

        self._register_trigger(
            engine, cycled, key_suffix="cycle-self", active_zone="hand",
            event="card.cycled", label="B2w2 cycled card trigger",
        )
        self._register_trigger(
            engine, bystander, key_suffix="cycle-bystander", active_zone="hand",
            event="card.cycled", label="B2w2 unrevealed bystander trigger",
        )

        refs = engine._dispatch_semantic_event(
            "card.cycled",
            {"card": cycled.ref, "player": "A"},
            sources=[cycled, bystander],
        )
        self.assertEqual(1, len(refs))
        engine._grant_priority("A")
        self.assertEqual("B2w2 cycled card trigger", engine.state.stack[-1].label)

    def test_b2w2_603_2f_face_down_exile_and_command_vs_battlefield_granted_trigger(self) -> None:
        session, engine = self.make_engine(6032603)
        source = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "exile", controller="A", log=False)
        self._register_trigger(
            engine, source, key_suffix="exile-face", active_zone="exile",
            event="test.b2w2-exile", label="B2w2 exile trigger",
        )
        granted_exile = SemanticProgram(
            key=f"{source.oracle_id}:b2w2:granted-exile",
            label="B2w2 granted exile trigger",
            oracle_id=source.oracle_id,
            ability_id="b2w2:granted-exile",
            active_zone="exile",
            event="test.b2w2-exile",
            effects=[],
            provenance={"granted_only": True},
        )
        engine.semantics.put(granted_exile)
        grant_exile_spec = GrantedTriggeredAbilitySpec(
            ability_id=granted_exile.ability_id,
            semantic_key=granted_exile.key,
            event=granted_exile.event,
            label=granted_exile.label,
        )

        # Face-down card in exile is NOT visible to all players: neither printed
        # nor granted triggers fire, and opponent packet does not leak its ref.
        source.face_down = True
        exile_chars = {
            **dict(engine._effective_card_data(source)),
            "ability_fragments": (grant_exile_spec,),
        }
        self.assertEqual(
            [],
            engine._dispatch_semantic_event(
                "test.b2w2-exile",
                {},
                sources=[source],
                source_characteristics={source.object_id: exile_chars},
            ),
        )
        # Note: exile projection secrecy (face-down `n`/`cid` leakage in
        # quorune/projection.py) is outside B2-w2's exclusive file ownership
        # and is reported separately rather than mutated here.

        # Face-up card in exile IS visible to all players.
        source.face_down = False
        self.assertEqual(
            1,
            len(engine._dispatch_semantic_event("test.b2w2-exile", {}, sources=[source])),
        )
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()

        # Face-down Conspiracy in command zone is suppressed via may_observe.
        engine.move_card(source.object_id, "command", controller="A", log=False)
        self._register_trigger(
            engine, source, key_suffix="cmd-face", active_zone="command",
            event="test.b2w2-cmd", label="B2w2 command trigger",
        )
        conspiracy_record = replace(engine.card_record(source), type_line="Conspiracy")
        source.face_down = True
        with patch.object(engine, "card_record", return_value=conspiracy_record):
            self.assertEqual(
                [],
                engine._dispatch_semantic_event("test.b2w2-cmd", {}, sources=[source]),
            )
            source.face_down = False
            self.assertEqual(
                1,
                len(engine._dispatch_semantic_event("test.b2w2-cmd", {}, sources=[source])),
            )
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()

        # Face-down permanent on the battlefield IS visible to all players
        # (CR 603.2f + 708.2): printed trigger is hidden/suppressed, while a
        # granted triggered ability still fires.
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        self._register_trigger(
            engine, source, key_suffix="bf-printed", active_zone="battlefield",
            event="test.b2w2-bf", label="B2w2 printed battlefield trigger",
        )
        granted_bf = SemanticProgram(
            key=f"{source.oracle_id}:b2w2:granted-bf",
            label="B2w2 granted battlefield trigger",
            oracle_id=source.oracle_id,
            ability_id="b2w2:granted-bf",
            active_zone="battlefield",
            event="test.b2w2-bf",
            effects=[],
            provenance={"granted_only": True},
        )
        engine.semantics.put(granted_bf)
        grant_bf_spec = GrantedTriggeredAbilitySpec(
            ability_id=granted_bf.ability_id,
            semantic_key=granted_bf.key,
            event=granted_bf.event,
            label=granted_bf.label,
        )
        source.face_down = True
        bf_chars = {
            **dict(engine._effective_card_data(source)),
            "ability_fragments": (grant_bf_spec,),
        }
        refs = engine._dispatch_semantic_event(
            "test.b2w2-bf",
            {},
            sources=[source],
            source_characteristics={source.object_id: bf_chars},
        )
        self.assertEqual(1, len(refs))
        engine._grant_priority("A")
        self.assertEqual("B2w2 granted battlefield trigger", engine.state.stack[-1].label)


class B2w2CR6036bEntryCharacteristicsTests(InheritedNativeFixture, unittest.TestCase):
    """CR 603.6b: continuous effects apply the moment a permanent enters."""

    @classmethod
    def setUpClass(cls) -> None:
        ci_db = resolve_pinned_card_db()
        cls.db = CardDatabase(ci_db)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "B2w2 603.6b",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _start(self, game, *cards, mana=None):
        for card in cards:
            self.assert_closed(game, card)
        game.state.config.semantic_policy = "trusted_only"
        self.prepare(game, actor="A", active="A", mana=mana or {})
        self.checkpoint(game)

    def test_b2w2_603_6b_anthem_modifies_entering_creature_power_before_trigger(self) -> None:
        # Negative baseline: Grizzly Bears (2/2) enters WITHOUT Glorious Anthem.
        # Tribute to the World Tree sees power 2 -> puts two +1/+1 counters (4/4), no draw.
        base_game = self.session(6036201)
        base_tribute = self.add(base_game.engine, "Tribute to the World Tree")
        base_bear = self.add(base_game.engine, "Grizzly Bears", zone="hand", ref="base-bear")
        self._start(base_game, base_tribute, base_bear, mana={"C": 1, "G": 1})
        base_draws = len(base_game.state.players["A"].draw_history)
        self.cast(base_game, "A", base_bear)
        self.assertIsNone(self.resolve(base_game))
        self.assertEqual(base_draws, len(base_game.state.players["A"].draw_history))
        self.assertEqual({"+1/+1": 2}, base_game.state.cards[base_bear.object_id].counters)
        self.assertEqual(4, base_game.engine._numeric_stat(base_bear.object_id, "power"))

        # Positive: Grizzly Bears (2/2) enters WITH Glorious Anthem (+1/+1).
        # Tribute to the World Tree immediately sees power 3 -> draws 1 card, zero counters.
        anthem_game = self.session(6036202)
        anthem = self.add(anthem_game.engine, "Glorious Anthem")
        tribute = self.add(anthem_game.engine, "Tribute to the World Tree")
        bear = self.add(anthem_game.engine, "Grizzly Bears", zone="hand", ref="anthem-bear")
        self._start(anthem_game, anthem, tribute, bear, mana={"C": 1, "G": 1})
        draws_before = len(anthem_game.state.players["A"].draw_history)
        self.cast(anthem_game, "A", bear)
        self.assertIsNone(self.resolve(anthem_game))
        self.assertEqual(draws_before + 1, len(anthem_game.state.players["A"].draw_history))
        self.assertFalse(anthem_game.state.cards[bear.object_id].counters)
        self.assertEqual(3, anthem_game.engine._numeric_stat(bear.object_id, "power"))

    def test_b2w2_603_6b_humility_removes_entering_creature_etb_and_sets_base_pt(self) -> None:
        # Interaction: Humility (layer 6 + 7b) is on the battlefield when
        # Elvish Visionary (1/1, ETB draw) enters -> no ETB trigger fires.
        game = self.session(6036203)
        humility = self.add(game.engine, "Humility")
        visionary = self.add(game.engine, "Elvish Visionary", zone="hand", ref="humbled-visionary")
        self._start(game, humility, visionary, mana={"C": 1, "G": 1})
        draws_before = len(game.state.players["A"].draw_history)
        self.cast(game, "A", visionary)
        self.assertIsNone(self.resolve(game))
        self.assertEqual(draws_before, len(game.state.players["A"].draw_history))
        self.assertEqual(1, game.engine._numeric_stat(visionary.object_id, "power"))
        self.assertEqual(1, game.engine._numeric_stat(visionary.object_id, "toughness"))

        # Interaction: older Humility (1/1) + newer Glorious Anthem (+1/+1) ->
        # entering Grizzly Bears has power 2 (1 + 1), NOT 3, so Tribute places
        # two +1/+1 counters (final 4/4) and does NOT draw.
        combo = self.session(6036204)
        c_humility = self.add(combo.engine, "Humility")
        c_anthem = self.add(combo.engine, "Glorious Anthem")
        c_tribute = self.add(combo.engine, "Tribute to the World Tree")
        c_bear = self.add(combo.engine, "Grizzly Bears", zone="hand", ref="combo-bear")
        self._start(combo, c_humility, c_anthem, c_tribute, c_bear, mana={"C": 1, "G": 1})
        draws_before = len(combo.state.players["A"].draw_history)
        self.cast(combo, "A", c_bear)
        self.assertIsNone(self.resolve(combo))
        self.assertEqual(draws_before, len(combo.state.players["A"].draw_history))
        self.assertEqual({"+1/+1": 2}, combo.state.cards[c_bear.object_id].counters)
        self.assertEqual(4, combo.engine._numeric_stat(c_bear.object_id, "power"))

    def test_b2w2_603_6b_granted_etb_trigger_fires_on_entry(self) -> None:
        # Interaction: an entering permanent that has a granted ETB trigger in
        # its effective characteristics immediately triggers upon entry.
        game = self.session(6036205)
        engine = game.engine
        entrant = self.add(engine, "Grizzly Bears", zone="hand", ref="granted-entrant")
        granted = SemanticProgram(
            key=f"{entrant.oracle_id}:b2w2:granted-etb",
            label="B2w2 granted ETB trigger",
            oracle_id=entrant.oracle_id,
            ability_id="b2w2:granted-etb",
            active_zone="battlefield",
            event="permanent.enter.self",
            effects=[],
            provenance={"granted_only": True},
        )
        engine.semantics.put(granted)
        spec = GrantedTriggeredAbilitySpec(
            ability_id=granted.ability_id,
            semantic_key=granted.key,
            event=granted.event,
            label=granted.label,
        )
        original_effective = engine._effective_card_data

        def with_granted_etb(card):
            data = dict(original_effective(card))
            obj = card if isinstance(card, CardInstance) else engine.state.cards[card]
            if obj.object_id == entrant.object_id and obj.zone == "battlefield":
                fragments = list(data.get("ability_fragments", ()))
                fragments.append(spec)
                data["ability_fragments"] = tuple(fragments)
            return data

        engine.move_card(entrant.object_id, "battlefield", controller="A", log=False)
        with patch.object(engine, "_effective_card_data", side_effect=with_granted_etb):
            refs = engine._dispatch_semantic_event(
                "permanent.enter",
                {"card": entrant.ref, "controller": "A"},
                sources=[entrant],
            )
        self.assertEqual(1, len(refs))
        engine._grant_priority("A")
        self.assertEqual("B2w2 granted ETB trigger", engine.state.stack[-1].label)


class B2w2CR6072hGuardTests(unittest.TestCase):
    """Runtime guard hardening for CR 607.2h linked_static_paragraph matching."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_b2w2_607_2h_paragraph_guard_fails_closed_on_whitespace_and_non_str(self) -> None:
        session = make_session(self.db, self.mishra, self.zimone, players=2, seed=6072801)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"
        engine.state.stack.clear()

        source = find_fixture_card(engine, "A", "Sensei's Divining Top")
        engine.move_card(source.object_id, "battlefield", controller="A", log=False)
        for suffix, paragraph in (("valid", "p1"), ("blank", "   "), ("empty", "")):
            engine.semantics.put(
                SemanticProgram(
                    key=f"{source.oracle_id}:b2w2:607.2h:{suffix}",
                    label=f"B2w2 607.2h {suffix}",
                    oracle_id=source.oracle_id,
                    ability_id=f"b2w2:607.2h:{suffix}",
                    active_zone="battlefield",
                    event="test.b2w2-para",
                    effects=[],
                    provenance={"linked_static_paragraph": paragraph},
                )
            )

        # Whitespace/non-string/missing/mismatched authorizing_paragraph never match.
        for bad_ctx in ({}, {"authorizing_paragraph": "   "}, {"authorizing_paragraph": 1}, {"authorizing_paragraph": "p2"}):
            self.assertEqual([], engine._dispatch_semantic_event("test.b2w2-para", bad_ctx, sources=[source]))

        # Exact match fires ONLY the valid paragraph trigger.
        refs = engine._dispatch_semantic_event(
            "test.b2w2-para", {"authorizing_paragraph": "p1"}, sources=[source],
        )
        self.assertEqual(1, len(refs))
        engine._grant_priority("A")
        self.assertEqual("B2w2 607.2h valid", engine.state.stack[-1].label)


if __name__ == "__main__":
    unittest.main()
