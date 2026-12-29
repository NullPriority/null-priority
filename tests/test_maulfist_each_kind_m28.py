"""E2E compiler and runtime tests for Maulfist Revolutionary enters-or-dies each-kind increment."""

from __future__ import annotations

import json
import unittest
from unittest.mock import patch

from fixture_db_support import setup_inline_cards_fixture_cls
from inherited_composition_fixture import InheritedNativeFixture
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.event_subscriptions import FixedEventSubscriptionSet
from quorune.semantic_runtime.counter_placement_handlers import (
    TARGET_EACH_KIND_INCREMENT_CAPABILITY,
    TARGET_EACH_KIND_INCREMENT_MECHANIC,
    TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID,
    target_each_kind_increment_effect,
    target_each_kind_increment_target_schema,
)
from quorune.semantics import SemanticRegistry


PROFILE = "commander_review"
ORACLE_ID = "65d41af0-978e-4071-9f64-0e3b5826763a"
CARD_NAME = "Maulfist Revolutionary"
TRIGGER_LINE = (
    "When this creature enters or dies, for each kind of counter on target permanent or player, "
    "give that permanent or player another counter of that kind."
)
CARD_TEXT = f"Trample\n{TRIGGER_LINE}"

MAULFIST_FIXTURE_CARD = {
    "oracle_id": ORACLE_ID,
    "name": CARD_NAME,
    "mana_cost": "{1}{G}{G}",
    "cmc": 3.0,
    "type_line": "Creature — Human Warrior",
    "oracle_text": CARD_TEXT,
    "power": "3",
    "toughness": "3",
    "loyalty": None,
    "defense": None,
    "colors": ["G"],
    "color_identity": ["G"],
    "keywords": ["Trample"],
    "produced_mana": [],
    "layout": "normal",
    "released_at": "2020-11-12",
    "legalities": {"commander": "legal"},
    "faces": [],
}


def _inline_card(name: str, oracle_text: str, *, oracle_id: str) -> dict:
    return {
        **MAULFIST_FIXTURE_CARD,
        "oracle_id": oracle_id,
        "name": name,
        "oracle_text": oracle_text,
    }


def _card_ir_residuals(ir) -> tuple[tuple, tuple]:
    material = ir.material_residuals
    presentation = tuple(
        residual
        for face in ir.faces
        for residual in getattr(face, "residuals", ())
        if residual not in material
    )
    return material, presentation


class MaulfistRevolutionaryM28Tests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        setup_inline_cards_fixture_cls(
            cls,
            "maulfist-each-kind-m28.sqlite3",
            "maulfist-each-kind-m28.json",
            "maulfist-each-kind-m28",
            [MAULFIST_FIXTURE_CARD],
            extra_fixture_paths=("bound-effect-program-cards.json",),
            deck_name="Maulfist Revolutionary",
        )

    def _compile_and_bind(self, record):
        ir = compile_oracle_card(
            record,
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        program = compile_best_available_card_program(
            self.db,
            record,
            semantic_registry=SemanticRegistry(),
            capability_registry=self.registry,
            capability_profile=PROFILE,
        )
        bound = bind_card_program_runtime(
            program,
            capability_registry=self.registry,
            profile=PROFILE,
        )
        return ir, program, bound

    def _assert_hidden_absent(self, game, hidden_ref: str) -> None:
        for principal in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden_ref, json.dumps(game.packet(principal, full=True)))

    def test_maulfist_compiles_exact_closed_reusing_target_each_kind_increment(self) -> None:
        record = self.db.by_oracle_id(ORACLE_ID)
        self.assertEqual(CARD_NAME, record.name)
        ir, program, bound = self._compile_and_bind(record)
        material, presentation = _card_ir_residuals(ir)
        self.assertEqual("exact", ir.status, material)
        self.assertEqual((), material)
        self.assertEqual((), presentation)
        self.assertTrue(bound["strict_capability_ready"], bound["blockers"])
        self.assertEqual("capability_closed", program.trust_closure["trust_basis"])
        self.assertEqual([], program.trust_closure["blockers"])
        self.assertEqual("capability_closed", bound["trust_basis"])
        self.assertEqual([], bound["blockers"])

        trigger_nodes = [
            node for node in ir.faces[0].nodes if node.kind == "triggered_ability"
        ]
        self.assertEqual(1, len(trigger_nodes))
        node = trigger_nodes[0]
        self.assertEqual("fixed-typed-effect-public-multi-event-trigger-v1", node.template_id)
        self.assertTrue(node.lowerable)
        self.assertEqual((target_each_kind_increment_effect(),), node.effects)
        self.assertEqual(target_each_kind_increment_target_schema(), node.target_schema)
        self.assertIn(TARGET_EACH_KIND_INCREMENT_MECHANIC, node.mechanics)
        self.assertIn(TARGET_EACH_KIND_INCREMENT_CAPABILITY, node.capability_dependencies)
        self.assertIn("trigger.subscription.fixed_multi_event", node.capability_dependencies)
        self.assertIn("counter.producer.fixed_effect", node.capability_dependencies)
        self.assertIn("counter.placement.quantity_replacement", node.capability_dependencies)
        self.assertIn("target.revalidate_resolution", node.capability_dependencies)
        self.assertIn("trigger.placement.apnap", node.capability_dependencies)
        self.assertTrue(TARGET_EACH_KIND_INCREMENT_TEMPLATE_ID)

        subscriptions = FixedEventSubscriptionSet.from_condition(node.event_condition)
        self.assertEqual(
            ("permanent.enter", "creature.dies"),
            tuple(entry.event for entry in subscriptions.subscriptions),
        )
        for event_name in ("permanent.enter", "creature.dies"):
            self.assertEqual(
                {"field": "card", "op": "eq", "value": "$source.ref"},
                subscriptions.subscription_for(event_name).condition,
            )

    def test_nearby_enters_or_dies_unsupported_wording_remains_residual(self) -> None:
        from quorune.carddb import CardRecord

        bad_clauses = (
            "When this creature enters or dies, for each kind of counter on target permanent, "
            "give that permanent another counter of that kind.",
            "When this creature enters or dies, for each kind of counter on target permanent or player, "
            "give that permanent or player two more counters of that kind.",
            "When this creature enters or dies, for each kind of counter on each permanent or player, "
            "give that permanent or player another counter of that kind.",
            "When this creature enters or dies, you may, for each kind of counter on target permanent or player, "
            "give that permanent or player another counter of that kind.",
            "When this creature enters or leaves the battlefield, for each kind of counter on target permanent or player, "
            "give that permanent or player another counter of that kind.",
            "When this creature enters or attacks, for each kind of counter on target permanent or player, "
            "give that permanent or player another counter of that kind.",
            "Whenever this creature dies, for each kind of counter on target permanent or player, "
            "give that permanent or player another counter of that kind.",
            "Whenever another creature enters or dies, for each kind of counter on target permanent or player, "
            "give that permanent or player another counter of that kind.",
        )
        for idx, clause in enumerate(bad_clauses):
            with self.subTest(clause=clause):
                raw = _inline_card(
                    f"Synthetic Residual {idx}",
                    clause,
                    oracle_id=f"synthetic-maulfist-neg-{idx}",
                )
                record = CardRecord(
                    oracle_id=raw["oracle_id"],
                    name=raw["name"],
                    mana_cost=raw["mana_cost"],
                    mana_value=raw["cmc"],
                    type_line=raw["type_line"],
                    oracle_text=raw["oracle_text"],
                    power=raw["power"],
                    toughness=raw["toughness"],
                    loyalty=None,
                    defense=None,
                    colors=("G",),
                    color_identity=("G",),
                    keywords=(),
                    produced_mana=(),
                    layout="normal",
                    released_at="2020-11-12",
                    legalities={"commander": "legal"},
                    faces=(),
                    raw={},
                )
                ir = compile_oracle_card(
                    record,
                    capability_registry=self.registry,
                    capability_profile=PROFILE,
                )
                self.assertNotEqual("exact", ir.status)
                for node in ir.faces[0].nodes:
                    self.assertNotIn(TARGET_EACH_KIND_INCREMENT_MECHANIC, node.mechanics)

    def test_enters_permanent_and_dies_player_with_source_in_graveyard(self) -> None:
        game = self.session(931001)
        source = self.add(game.engine, CARD_NAME, seat="A", zone="hand", ref="maulfist-src")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="maulfist-murder")
        target_perm = self.add(
            game.engine, "Generic Bound Body", seat="C", zone="battlefield", ref="maulfist-target-c",
        )
        target_perm.counters.update({"+1/+1": 2, "charge": 1, "shield": 3})
        hidden = self.add(
            game.engine, "Grizzly Bears", seat="D", zone="hand", ref="maulfist-d-secret",
        )
        game.state.players["A"].energy = 2
        game.state.players["B"].poison = 1
        game.state.players["C"].poison = 2
        game.state.players["C"].energy = 4
        game.state.players["C"].counters["experience"] = 3
        game.state.players["D"].poison = 5

        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.prepare(game, mana={"C": 1, "G": 2})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)

        # Enters trigger -> target permanent on C
        self.cast(game, "A", source)
        self.until(
            game,
            lambda s: s.state.pending_decision is not None
            and s.state.pending_decision.kind == "semantic.target",
        )
        self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
        self._assert_hidden_absent(game, hidden.ref)
        self.target(game, "A", [target_perm.ref])
        self.assertIsNone(self.resolve(game))

        self.assertEqual(
            {"+1/+1": 3, "charge": 2, "shield": 4},
            dict(game.state.cards[target_perm.object_id].counters),
        )
        self.assertEqual(2, game.state.players["A"].energy)
        self.assertEqual(1, game.state.players["B"].poison)
        self.assertEqual(2, game.state.players["C"].poison)
        self.assertEqual(4, game.state.players["C"].energy)
        self.assertEqual(3, game.state.players["C"].counters["experience"])
        self.assertEqual(5, game.state.players["D"].poison)
        enter_event = next(
            item for item in reversed(game.state.events)
            if item.code == "counter.target_each_kind_increment"
        )
        self.assertEqual("permanent", enter_event.details["target_kind"])
        self.assertEqual(3, enter_event.details["counter_placements"])
        self.assertFalse(enter_event.details["fizzled"])
        game = self.replay(game, load=True)
        self.assertEqual(
            {"+1/+1": 3, "charge": 2, "shield": 4},
            dict(game.state.cards[target_perm.object_id].counters),
        )

        # Dies trigger -> source is already in graveyard when trigger asks for target & resolves
        self.cast(game, "B", removal, [source.ref])
        game = self.replay(game, load=True)
        self.until(
            game,
            lambda s: s.state.pending_decision is not None
            and s.state.pending_decision.kind == "semantic.target",
        )
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self._assert_hidden_absent(game, hidden.ref)
        self.target(game, "A", ["C"])
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertIsNone(self.resolve(game))

        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.assertEqual(3, game.state.players["C"].poison)
        self.assertEqual(5, game.state.players["C"].energy)
        self.assertEqual(4, game.state.players["C"].counters["experience"])
        # Multiplayer isolation: seats A, B, D and permanent counters remain unchanged
        self.assertEqual(2, game.state.players["A"].energy)
        self.assertEqual(1, game.state.players["B"].poison)
        self.assertEqual(5, game.state.players["D"].poison)
        self.assertEqual(
            {"+1/+1": 3, "charge": 2, "shield": 4},
            dict(game.state.cards[target_perm.object_id].counters),
        )
        dies_event = next(
            item for item in reversed(game.state.events)
            if item.code == "counter.target_each_kind_increment"
        )
        self.assertEqual("player", dies_event.details["target_kind"])
        self.assertEqual(3, dies_event.details["counter_placements"])
        self.assertFalse(dies_event.details["fizzled"])
        self.assertEqual(("C",), tuple(dies_event.changed_players))

        before_replay = authoritative_state_hash(game.state)
        reloaded = self.replay(game, load=True)
        self.assertEqual(before_replay, authoritative_state_hash(reloaded.state))

    def test_enters_player_and_dies_permanent_invoke_canonical_place_counters(self) -> None:
        from quorune.semantic_choices import counter_intent_host

        game = self.session(931002)
        source = self.add(game.engine, CARD_NAME, seat="A", zone="hand", ref="maulfist-src-2")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="maulfist-murder-2")
        target_perm = self.add(
            game.engine, "Generic Bound Body", seat="D", zone="battlefield", ref="maulfist-target-d",
        )
        target_perm.counters.update({"+1/+1": 1, "lore": 2})
        game.state.players["B"].poison = 1
        game.state.players["B"].energy = 2
        game.state.players["D"].energy = 7

        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.prepare(game, mana={"C": 1, "G": 2})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)

        calls = []
        original = counter_intent_host.place_counters

        def spy(host, requests, *, selections=(), reason=""):
            calls.append(
                tuple(
                    (req.subject_kind, req.subject_id, req.counter_name, req.amount)
                    for req in requests
                )
            )
            return original(host, requests, selections=selections, reason=reason)

        with patch.object(counter_intent_host, "place_counters", side_effect=spy):
            # Enters -> target player B
            self.cast(game, "A", source)
            self.target(game, "A", ["B"])
            self.assertIsNone(self.resolve(game))

            # Dies (already in graveyard) -> target permanent on D
            self.cast(game, "B", removal, [source.ref])
            self.until(
                game,
                lambda s: s.state.pending_decision is not None
                and s.state.pending_decision.kind == "semantic.target",
            )
            self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
            self.target(game, "A", [target_perm.ref])
            self.assertIsNone(self.resolve(game))

        self.assertEqual(2, game.state.players["B"].poison)
        self.assertEqual(3, game.state.players["B"].energy)
        self.assertEqual(7, game.state.players["D"].energy)
        self.assertEqual(
            {"+1/+1": 2, "lore": 3},
            dict(game.state.cards[target_perm.object_id].counters),
        )
        self.assertEqual(
            [
                (
                    ("player", "B", "energy", 1),
                    ("player", "B", "poison", 1),
                ),
                (
                    ("permanent", target_perm.object_id, "+1/+1", 1),
                    ("permanent", target_perm.object_id, "lore", 1),
                ),
            ],
            calls,
        )
        self.replay(game, load=True)

    def test_enters_and_dies_on_zero_counter_targets_are_clean_noops(self) -> None:
        game = self.session(931003)
        source = self.add(game.engine, CARD_NAME, seat="A", zone="hand", ref="maulfist-src-3")
        removal = self.add(game.engine, "Murder", seat="B", zone="hand", ref="maulfist-murder-3")
        empty_perm = self.add(
            game.engine, "Generic Bound Body", seat="C", zone="battlefield", ref="maulfist-empty-c",
        )
        self.assert_closed(game, source)
        self.assert_closed(game, removal)
        self.prepare(game, mana={"C": 1, "G": 2})
        game.state.players["B"].mana_pool.update({"C": 1, "B": 2})
        self.checkpoint(game)

        self.cast(game, "A", source)
        self.target(game, "A", [empty_perm.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual({}, dict(game.state.cards[empty_perm.object_id].counters))

        self.cast(game, "B", removal, [source.ref])
        self.until(
            game,
            lambda s: s.state.pending_decision is not None
            and s.state.pending_decision.kind == "semantic.target",
        )
        self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
        self.target(game, "A", ["D"])
        self.assertIsNone(self.resolve(game))
        self.assertEqual(0, game.state.players["D"].poison)
        self.assertEqual(0, game.state.players["D"].energy)
        self.assertEqual({}, dict(game.state.players["D"].counters))
        events = [
            item for item in game.state.events
            if item.code == "counter.target_each_kind_increment"
        ]
        self.assertEqual(2, len(events))
        for event in events:
            self.assertEqual(0, event.details["counter_placements"])
            self.assertFalse(event.details["fizzled"])
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
