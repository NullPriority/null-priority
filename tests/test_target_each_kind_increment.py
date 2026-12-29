"""Generic single-target increment of each existing counter kind."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from quorune.carddb import CardDatabase, CardRecord
from quorune.deck import DeckDefinition, DeckEntry
from quorune.model import CardInstance, GameConfig
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
from quorune.semantic_runtime.counter_placement_handlers import (
    COUNTER_PLACEMENT_HANDLERS,
    TARGET_EACH_KIND_INCREMENT_AMOUNT,
    TARGET_EACH_KIND_INCREMENT_CAPABILITY,
    TARGET_EACH_KIND_INCREMENT_MECHANIC,
    TARGET_EACH_KIND_INCREMENT_OP,
    TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID,
    TargetEachKindIncrementHandler,
    decode_target_each_kind_increment,
    target_each_kind_increment_effect,
    target_each_kind_increment_node_capabilities,
    target_each_kind_increment_target_schema,
)
from quorune.semantic_runtime.executor import execute_intent_plan
from quorune.semantic_runtime.intents import PlaceCountersIntent
from quorune.semantic_runtime.registry_entries import core_semantic_handler_entries
from quorune.session import CommanderSession
from scripts.build_test_database import build_fixture_database


PROFILE = "commander_review"
COMBAT_TRIGGER_TEXT = (
    "Whenever this creature deals combat damage to a player, "
    "for each kind of counter on target permanent or player, "
    "give that permanent or player another counter of that kind."
)


def _synthetic_record(
    name: str,
    oracle_text: str,
    *,
    type_line: str = "Creature — Test",
    keywords: tuple[str, ...] = (),
) -> CardRecord:
    return CardRecord(
        oracle_id=f"synthetic-{name.lower().replace(' ', '-')}",
        name=name,
        mana_cost="{1}{U}",
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power="2",
        toughness="1",
        loyalty=None,
        defense=None,
        colors=("U",),
        color_identity=("U",),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2020-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )


def _synthetic_fixture_card(
    name: str,
    oracle_text: str,
    *,
    oracle_id: str,
    mana_cost: str = "{1}{U}",
    type_line: str = "Creature — Test",
    power: str | None = "2",
    toughness: str | None = "1",
    colors: tuple[str, ...] = (),
    keywords: tuple[str, ...] = (),
) -> dict:
    return {
        "oracle_id": oracle_id,
        "name": name,
        "mana_cost": mana_cost,
        "type_line": type_line,
        "oracle_text": oracle_text,
        "power": power,
        "toughness": toughness,
        "loyalty": None,
        "defense": None,
        "layout": "normal",
        "released_at": "2020-01-01",
        "colors": list(colors),
        "color_identity": list(colors),
        "keywords": list(keywords),
        "produced_mana": [],
        "legalities": {"commander": "legal"},
        "faces": [],
        "cmc": 2.0,
    }


class TargetEachKindIncrementCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()

    def test_exact_combat_trigger_lowers_with_closed_effect_and_capabilities(self) -> None:
        record = _synthetic_record("Synthetic Combat Increaser", COMBAT_TRIGGER_TEXT)
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        node = ir.faces[0].nodes[0]
        self.assertEqual("fixed-typed-effect-source-combat-damage-player-trigger-v1", node.template_id)
        self.assertTrue(node.lowerable)
        self.assertEqual((target_each_kind_increment_effect(),), node.effects)
        self.assertEqual(target_each_kind_increment_target_schema(), node.target_schema)
        self.assertIn(TARGET_EACH_KIND_INCREMENT_MECHANIC, node.mechanics)
        self.assertIn(TARGET_EACH_KIND_INCREMENT_CAPABILITY, node.capability_dependencies)
        self.assertIn("counter.producer.fixed_effect", node.capability_dependencies)
        self.assertIn("counter.placement.quantity_replacement", node.capability_dependencies)
        self.assertIn("target.revalidate_resolution", node.capability_dependencies)
        self.assertIn("trigger.placement.apnap", node.capability_dependencies)
        self.assertTrue(TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID)

    def test_each_kind_increment_nearby_unsupported_wording_remains_residual(self) -> None:
        bad_clauses = (
            "Whenever this creature deals combat damage to a player, "
            "for each kind of counter on target permanent, put another counter of that kind on it or remove one from it.",
            "Whenever this creature deals combat damage to a player, "
            "for each kind of counter on target permanent, give that permanent another counter of that kind.",
            "Whenever this creature deals combat damage to a player, "
            "for each kind of counter on each permanent or player, give that permanent or player another counter of that kind.",
            "Whenever this creature deals combat damage to a player, "
            "for each kind of counter on target permanent or player, give that permanent or player two more counters of that kind.",
            "Whenever this creature deals combat damage to a player, "
            "you may, for each kind of counter on target permanent or player, give that permanent or player another counter of that kind.",
            "Whenever this creature deals combat damage to a player, "
            "choose a counter on target permanent or player. give that permanent or player another counter of that kind.",
            "Whenever this creature deals combat damage to a player, "
            "double the number of each kind of counter on target permanent or player.",
            "Whenever this creature deals damage to a player, "
            "for each kind of counter on target permanent or player, give that permanent or player another counter of that kind.",
            "Whenever this creature deals combat damage to a creature, "
            "for each kind of counter on target permanent or player, give that permanent or player another counter of that kind.",
        )
        for text in bad_clauses:
            with self.subTest(text=text):
                record = _synthetic_record("Synthetic Sibling", text)
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile=PROFILE,
                )
                node = ir.faces[0].nodes[0]
                self.assertNotEqual(
                    "fixed-typed-effect-source-combat-damage-player-trigger-v1",
                    node.template_id,
                )
                self.assertNotIn(TARGET_EACH_KIND_INCREMENT_MECHANIC, node.mechanics)
                self.assertNotEqual("exact", ir.status)

    def test_decoder_and_handler_registration_fail_closed(self) -> None:
        self.assertIn(
            TARGET_EACH_KIND_INCREMENT_OP,
            [handler.operation for handler in COUNTER_PLACEMENT_HANDLERS],
        )
        self.assertIn(
            TARGET_EACH_KIND_INCREMENT_OP,
            [handler.operation for handler in core_semantic_handler_entries()],
        )
        self.assertEqual(
            ("$target.0", "$source"),
            decode_target_each_kind_increment(target_each_kind_increment_effect()),
        )
        for bad in (
            {**target_each_kind_increment_effect(), "extra": 1},
            {**target_each_kind_increment_effect(), "schema_version": 2},
            {**target_each_kind_increment_effect(), "target": "$target.1"},
            {"op": TARGET_EACH_KIND_INCREMENT_OP, "schema_version": 1, "target": "$target.0", "source": "src-1"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    decode_target_each_kind_increment(bad, bound=True)

        handler = TargetEachKindIncrementHandler()
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="Trigger resolution",
            seats=("A", "B", "C"),
            active_seats=("A", "B", "C"),
            apnap_order=("A", "B", "C"),
        )
        plan = handler.lower(
            {
                "op": TARGET_EACH_KIND_INCREMENT_OP,
                "schema_version": 1,
                "target": "target-1",
                "source": "source-1",
            },
            context,
        )
        self.assertEqual(1, len(plan.intents))
        intent = plan.intents[0]
        self.assertIsInstance(intent, PlaceCountersIntent)
        self.assertEqual(("target-1",), intent.object_refs)
        self.assertIsNone(intent.counter_name)
        self.assertEqual(TARGET_EACH_KIND_INCREMENT_AMOUNT, intent.amount)
        self.assertEqual("source-1", intent.source_ref)

        fizzle = handler.lower(
            {
                "op": TARGET_EACH_KIND_INCREMENT_OP,
                "schema_version": 1,
                "target": None,
                "source": "source-1",
            },
            context,
        )
        self.assertEqual((), fizzle.intents)

        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "op": TARGET_EACH_KIND_INCREMENT_OP,
                    "schema_version": 1,
                    "target": None,
                    "source": "source-1",
                    "_replacement_selections": ["choice-1"],
                },
                context,
            )

        caps = target_each_kind_increment_node_capabilities(
            effects=(target_each_kind_increment_effect(),),
            target_schema=target_each_kind_increment_target_schema(),
            mechanic_ids=(
                "cr-603-handling-triggered-abilities",
                "cr-122-counters",
                "cr-115-targets",
                TARGET_EACH_KIND_INCREMENT_MECHANIC,
            ),
        )
        self.assertEqual(
            (
                "counter.placement.quantity_replacement",
                "counter.producer.fixed_effect",
                TARGET_EACH_KIND_INCREMENT_CAPABILITY,
                "target.revalidate_resolution",
                "trigger.placement.apnap",
            ),
            caps,
        )


class TargetEachKindIncrementRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmpdir = tempfile.TemporaryDirectory()
        root = Path(cls._tmpdir.name)
        source_path = root / "synthetic-cards.json"
        db_path = root / "synthetic-cards.sqlite3"
        cards = [
            _synthetic_fixture_card(
                "Synthetic Commander",
                "",
                oracle_id="00000000-0000-4000-8000-000000000001",
                mana_cost="{W}",
                type_line="Legendary Creature — Test",
                power="2",
                toughness="2",
                colors=("W",),
            ),
            _synthetic_fixture_card(
                "Synthetic Plain Land",
                "",
                oracle_id="00000000-0000-4000-8000-000000000002",
                mana_cost="",
                type_line="Basic Land — Plains",
                power=None,
                toughness=None,
            ),
            _synthetic_fixture_card(
                "Synthetic Countered Creature",
                "",
                oracle_id="00000000-0000-4000-8000-000000000003",
                mana_cost="{1}{G}",
                type_line="Creature — Test",
                power="2",
                toughness="2",
                colors=("G",),
            ),
            _synthetic_fixture_card(
                "Synthetic Combat Source",
                COMBAT_TRIGGER_TEXT,
                oracle_id="00000000-0000-4000-8000-000000000004",
                mana_cost="{1}{U}",
                type_line="Creature — Test",
                power="2",
                toughness="1",
                colors=("U",),
            ),
        ]
        source_path.write_text(json.dumps({"schema_version": 1, "cards": cards}), encoding="utf-8")
        build_fixture_database([source_path], db_path)
        cls.db = CardDatabase(db_path)
        cls.deck = DeckDefinition(
            "Synthetic Deck",
            [
                DeckEntry("Synthetic Commander", 1, "commander"),
                DeckEntry("Synthetic Plain Land", 30),
            ],
            ["Synthetic Commander"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()
        cls._tmpdir.cleanup()

    def _new_session(self, seed: int) -> CommanderSession:
        decks = {"A": self.deck, "B": self.deck, "C": self.deck}
        config = GameConfig(seed=seed, auto_pass_empty_priority=False)
        session = CommanderSession.create(
            self.db,
            decks,
            first_player="A",
            seed=seed,
            config=config,
        )
        while session.state.pending_decision and session.state.pending_decision.kind == "mulligan.declare":
            for principal in list(session.pending_principals()):
                result = session.act(principal, {"a": "keep"})
                self.assertTrue(result.ok, result.summary)
        return session

    def _add(
        self,
        session: CommanderSession,
        name: str,
        *,
        seat: str = "A",
        ref: str,
        zone: str = "battlefield",
    ) -> CardInstance:
        record = self.db.lookup(name, fuzzy=False)
        object_id = f"obj-{ref}"
        card = CardInstance(
            object_id=object_id,
            ref=ref,
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner=seat,
            controller=seat,
            zone=zone,
        )
        session.state.cards[object_id] = card
        session.state.players[seat].zones[zone].append(object_id)
        return card

    def _execute(
        self,
        session: CommanderSession,
        *,
        actor: str,
        target: str | None,
        source_ref: str,
    ):
        handler = TargetEachKindIncrementHandler()
        context = ReadOnlyHandlerContext.from_sequences(
            actor=actor,
            default_reason="Combat damage counter increment",
            seats=tuple(session.state.turn_order),
            active_seats=tuple(session.engine.active_seats),
            apnap_order=tuple(session.engine.apnap_order()),
        )
        plan = handler.lower(
            {
                "op": TARGET_EACH_KIND_INCREMENT_OP,
                "schema_version": 1,
                "target": target,
                "source": source_ref,
            },
            context,
        )
        return execute_intent_plan(session.engine, plan)

    def test_permanent_with_multiple_counter_kinds_increments_each_by_one_and_replays(self) -> None:
        session = self._new_session(810001)
        source = self._add(session, "Synthetic Combat Source", seat="A", ref="src-1")
        target = self._add(session, "Synthetic Countered Creature", seat="B", ref="tgt-1")
        target.counters.update({"+1/+1": 3, "charge": 2, "shield": 1})

        self._execute(session, actor="A", target=target.ref, source_ref=source.ref)
        self.assertEqual(
            {"+1/+1": 4, "charge": 3, "shield": 2},
            dict(session.state.cards[target.object_id].counters),
        )
        event = next(
            item for item in reversed(session.state.events)
            if item.code == "counter.target_each_kind_increment"
        )
        self.assertEqual(3, event.details["counter_placements"])
        self.assertEqual("permanent", event.details["target_kind"])
        self.assertFalse(event.details["fizzled"])
        self.assertEqual((target.object_id,), tuple(event.changed_objects))

        with tempfile.TemporaryDirectory() as save_dir:
            session.save(save_dir)
            reloaded = CommanderSession.load(self.db, save_dir)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )
            self.assertEqual(
                {"+1/+1": 4, "charge": 3, "shield": 2},
                dict(reloaded.state.cards[target.object_id].counters),
            )

    def test_player_with_multiple_counter_kinds_in_multiplayer_increments_only_target(self) -> None:
        session = self._new_session(810002)
        source = self._add(session, "Synthetic Combat Source", seat="A", ref="src-2")
        session.state.players["A"].energy = 4
        session.state.players["B"].poison = 1
        session.state.players["C"].poison = 2
        session.state.players["C"].energy = 5
        session.state.players["C"].counters["experience"] = 3

        self._execute(session, actor="A", target="C", source_ref=source.ref)
        self.assertEqual(3, session.state.players["C"].poison)
        self.assertEqual(6, session.state.players["C"].energy)
        self.assertEqual(4, session.state.players["C"].counters["experience"])
        self.assertEqual(4, session.state.players["A"].energy)
        self.assertEqual(1, session.state.players["B"].poison)

        event = next(
            item for item in reversed(session.state.events)
            if item.code == "counter.target_each_kind_increment"
        )
        self.assertEqual(("C",), tuple(event.changed_players))
        self.assertEqual("player", event.details["target_kind"])

    def test_zero_counters_is_a_clean_noop(self) -> None:
        session = self._new_session(810003)
        source = self._add(session, "Synthetic Combat Source", seat="A", ref="src-3")
        target = self._add(session, "Synthetic Countered Creature", seat="B", ref="tgt-empty")

        self._execute(session, actor="A", target=target.ref, source_ref=source.ref)
        self.assertEqual({}, dict(session.state.cards[target.object_id].counters))
        self._execute(session, actor="A", target="B", source_ref=source.ref)
        self.assertEqual(0, session.state.players["B"].poison)
        self.assertEqual(0, session.state.players["B"].energy)
        self.assertEqual({}, dict(session.state.players["B"].counters))

    def test_illegal_targets_fizzle_cleanly_without_mutation(self) -> None:
        session = self._new_session(810004)
        source = self._add(session, "Synthetic Combat Source", seat="A", ref="src-4")
        departed = self._add(session, "Synthetic Countered Creature", seat="B", ref="tgt-gy", zone="graveyard")
        departed.counters["+1/+1"] = 2
        phased = self._add(session, "Synthetic Countered Creature", seat="B", ref="tgt-phased")
        phased.counters["+1/+1"] = 2
        phased.phased_out = True
        session.state.players["C"].in_game = False
        session.state.players["C"].poison = 2

        for bad_target in (None, departed.ref, phased.ref, "C"):
            with self.subTest(bad_target=bad_target):
                self._execute(session, actor="A", target=bad_target, source_ref=source.ref)
        self.assertEqual(2, session.state.cards[departed.object_id].counters["+1/+1"])
        self.assertEqual(2, session.state.cards[phased.object_id].counters["+1/+1"])
        self.assertEqual(2, session.state.players["C"].poison)

    def test_canonical_place_counters_is_invoked_not_direct_mutation(self) -> None:
        from quorune.semantic_choices import counter_intent_host

        session = self._new_session(810005)
        source = self._add(session, "Synthetic Combat Source", seat="A", ref="src-5")
        target = self._add(session, "Synthetic Countered Creature", seat="B", ref="tgt-5")
        target.counters.update({"+1/+1": 1, "charge": 2})

        calls = []
        original = counter_intent_host.place_counters

        def spy(host, requests, *, selections=(), reason=""):
            calls.append(
                (
                    tuple(
                        (req.subject_kind, req.subject_id, req.counter_name, req.amount)
                        for req in requests
                    ),
                    reason,
                )
            )
            return original(host, requests, selections=selections, reason=reason)

        with patch.object(counter_intent_host, "place_counters", side_effect=spy):
            self._execute(session, actor="A", target=target.ref, source_ref=source.ref)
        self.assertEqual(1, len(calls))
        self.assertEqual(
            (
                ("permanent", target.object_id, "+1/+1", 1),
                ("permanent", target.object_id, "charge", 1),
            ),
            calls[0][0],
        )

    def test_rejected_handler_input_preserves_state_hash(self) -> None:
        session = self._new_session(810006)
        source = self._add(session, "Synthetic Combat Source", seat="A", ref="src-6")
        target = self._add(session, "Synthetic Countered Creature", seat="B", ref="tgt-6")
        target.counters["+1/+1"] = 1
        before = authoritative_state_hash(session.state)

        handler = TargetEachKindIncrementHandler()
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="Combat damage counter increment",
            seats=tuple(session.state.turn_order),
            active_seats=tuple(session.engine.active_seats),
            apnap_order=tuple(session.engine.apnap_order()),
        )
        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "op": TARGET_EACH_KIND_INCREMENT_OP,
                    "schema_version": 1,
                    "target": target.ref,
                    "source": source.ref,
                    "unexpected": True,
                },
                context,
            )
        self.assertEqual(before, authoritative_state_hash(session.state))


if __name__ == "__main__":
    unittest.main()
