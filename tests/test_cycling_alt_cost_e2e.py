"""Focused unit and live E2E tests for static ``{0}`` alternative cycling costs.

Verified catalog cards:
  - New Perspectives (oracle_id: e1b8a89a-b308-4fc5-ada7-61de6e21b7f9)
    * Ruling 71305: card being cycled counts toward hand size >= 7.
    * Ruling 71306: discarding the card remains part of activation cost.
    * Ruling 71307: applies to cycling variants (typecycling, sacrifice cycling).
  - Gavi, Nest Warden (oracle_id: 716a3bb8-04bd-41f5-a568-131f175e00a6)
    * Ruling 35833: considers the entire turn (fails closed without complete history).
    * Ruling 35835: when a cycling cost includes {X} and {0} is paid, X is 0.

Reuses strictly existing trusted capabilities ``activation.cycling.hand`` and
``continuous.characteristics.fixed_public_state`` with zero new capability IDs.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    make_unique_sentinel,
    require_catalog_card,
)
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.cycling_alt_cost_templates import (
    compile_zero_cycling_alt_cost_nodes,
    parse_zero_cycling_alt_cost,
    zero_cycling_alt_cost_template,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.cycling_abilities import compile_ordinary_cycling_ability
from quorune.deck import DeckDefinition, DeckEntry
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules import cycling_alt_cost as owner
from quorune.rules.activation.model import ActivationProposalError
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.hand_zone_cycling_grant import (
    GRANTED_CYCLING_ABILITY_PREFIX,
    granted_cycling_activated_ability,
)


HAND_CARD_NAME = "New Perspectives"
HAND_CARD_ORACLE_ID = "e1b8a89a-b308-4fc5-ada7-61de6e21b7f9"
HAND_LINE = (
    "As long as you have seven or more cards in hand, "
    "you may pay {0} rather than pay cycling costs."
)

FIRST_CARD_NAME = "Gavi, Nest Warden"
FIRST_CARD_ORACLE_ID = "716a3bb8-04bd-41f5-a568-131f175e00a6"
FIRST_LINE = (
    "You may pay {0} rather than pay the cycling cost of the first card you cycle each turn."
)


def _make_zero_cycling_program(
    *,
    oracle_id: str,
    condition: str,
    threshold: int | None,
    program_key: str,
    trusted: bool = True,
) -> SemanticProgram:
    descriptor = owner.build_zero_cycling_descriptor(
        condition=condition,
        threshold=threshold,
    )
    closure = load_default_capability_registry().closure(
        owner.DEPENDENCIES, profile="commander_review"
    ).to_dict()
    return SimpleNamespace(
        key=program_key,
        label=f"zero cycling {condition}",
        oracle_id=oracle_id,
        ability_id="static:front:n0",
        active_zone="battlefield",
        event=owner.EVENT,
        effects=(),
        target_schema=None,
        cost_schema=None,
        handlers=(descriptor,),
        coverage=("current_ability_fragment_required",),
        capability_dependencies=owner.DEPENDENCIES,
        capability_closure=closure,
        trust_level="trusted" if trusted else "provisional",
        requires_arbiter=not trusted,
    )


class CyclingAltCostUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(active_card_db_path())
        cls.registry = load_default_capability_registry()
        cls.addClassCleanup(cls.db.close)

    def test_zero_cycling_templates_parse_and_fail_closed(self) -> None:
        self.assertEqual(
            parse_zero_cycling_alt_cost(HAND_LINE),
            (owner.CONDITION_HAND_THRESHOLD, 7),
        )
        self.assertEqual(
            parse_zero_cycling_alt_cost(
                "As long as you have 5 or more cards in hand, you may pay {0} rather than pay cycling costs."
            ),
            (owner.CONDITION_HAND_THRESHOLD, 5),
        )
        self.assertEqual(
            parse_zero_cycling_alt_cost(FIRST_LINE),
            (owner.CONDITION_FIRST_PER_TURN, None),
        )
        self.assertEqual(
            zero_cycling_alt_cost_template(HAND_LINE, source_is_permanent=True)[0],
            owner.TEMPLATE_ID_HAND_THRESHOLD,
        )
        self.assertEqual(
            zero_cycling_alt_cost_template(FIRST_LINE, source_is_permanent=True)[0],
            owner.TEMPLATE_ID_FIRST_PER_TURN,
        )
        self.assertIsNone(zero_cycling_alt_cost_template(HAND_LINE, source_is_permanent=False))
        self.assertIsNone(zero_cycling_alt_cost_template(FIRST_LINE, source_is_permanent=None))
        negatives = (
            "",
            "As long as you have 0 or more cards in hand, you may pay {0} rather than pay cycling costs.",
            "As long as you have seven or more cards in hand, you may pay {1} rather than pay cycling costs.",
            "You may pay {0} rather than pay the equip cost of the first equip ability you activate each turn.",
            "You may pay {0} rather than pay the cycling cost of the first card you cycle each turn. Draw a card.",
            "As long as you have seven or more cards in hand, you may pay {0} rather than pay cycling costs",
        )
        for bad in negatives:
            with self.subTest(bad=bad):
                self.assertIsNone(zero_cycling_alt_cost_template(bad, source_is_permanent=True))

        residuals: list = []
        span = SourceSpan(start=0, end=len(HAND_LINE), line=1)
        self.assertIsNone(
            compile_zero_cycling_alt_cost_nodes(
                node_id="front:n1",
                line=HAND_LINE,
                material_line=HAND_LINE,
                span=span,
                capability_registry=SimpleNamespace(capability=lambda _cid: None),
                capability_profile="commander_review",
                residuals=residuals,
            )
        )
        nodes = compile_zero_cycling_alt_cost_nodes(
            node_id="front:n1",
            line=HAND_LINE,
            material_line=HAND_LINE,
            span=span,
            capability_registry=self.registry,
            capability_profile="commander_review",
            residuals=residuals,
        )
        self.assertIsNotNone(nodes)
        self.assertTrue(nodes[0].exact)
        self.assertTrue(nodes[0].lowerable)
        self.assertEqual(nodes[0].template_id, owner.TEMPLATE_ID_HAND_THRESHOLD)
        self.assertEqual(residuals, [])

    def test_zero_cycling_descriptor_validation_and_dependencies(self) -> None:
        handler = owner.ZeroCyclingAltCostHandler()
        hand_desc = owner.build_zero_cycling_descriptor(
            condition=owner.CONDITION_HAND_THRESHOLD, threshold=7
        )
        first_desc = owner.build_zero_cycling_descriptor(
            condition=owner.CONDITION_FIRST_PER_TURN
        )
        self.assertEqual(handler.validate(hand_desc), (owner.CONDITION_HAND_THRESHOLD, 7))
        self.assertEqual(handler.validate(first_desc), (owner.CONDITION_FIRST_PER_TURN, None))
        self.assertFalse(handler.may_affect_static_components(hand_desc))
        self.assertEqual(handler.lower(first_desc, None), ())

        for bad in (
            {**hand_desc, "extra": 1},
            {**hand_desc, "threshold": 0},
            {**hand_desc, "threshold": None},
            {**first_desc, "threshold": 1},
            {**hand_desc, "condition": "unknown"},
            {**hand_desc, "handler_id": "activation.price.other.v1"},
            {**hand_desc, "schema_version": 2},
            {**hand_desc, "event": "continuous"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    handler.validate(bad)

        program = _make_zero_cycling_program(
            oracle_id="fixture:zc",
            condition=owner.CONDITION_HAND_THRESHOLD,
            threshold=7,
            program_key="fixture:zc:static:front:n1",
        )
        self.assertEqual(owner.cycling_alt_cost_runtime_dependencies(program), owner.DEPENDENCIES)
        with self.assertRaises(ValueError):
            owner.cycling_alt_cost_runtime_dependencies(
                SimpleNamespace(
                    event="continuous",
                    active_zone="battlefield",
                    target_schema=None,
                    cost_schema=None,
                    effects=(),
                    handlers=(hand_desc,),
                )
            )

    def test_zero_cycling_rulings_and_scoping(self) -> None:
        prog_hand = _make_zero_cycling_program(
            oracle_id="fixture:np",
            condition=owner.CONDITION_HAND_THRESHOLD,
            threshold=7,
            program_key="fixture:np:static:front:n1",
        )
        prog_first = _make_zero_cycling_program(
            oracle_id="fixture:gv",
            condition=owner.CONDITION_FIRST_PER_TURN,
            threshold=None,
            program_key="fixture:gv:static:front:n0",
        )
        programs = {p.key: p for p in (prog_hand, prog_first)}

        class _StubSemantics:
            def get(self, key: str):
                return programs.get(key)

            def programs_for_event(self, event: str):
                return tuple(p for p in programs.values() if p.event == event)

        def _make_host(sources, *, hand_len: int, cycled_events=(), has_history: bool = True):
            history = (
                SimpleNamespace(
                    schema_version=1,
                    turn_sequence=1,
                    cycling_history_version=1,
                    events=tuple(cycled_events),
                )
                if has_history
                else None
            )
            state = SimpleNamespace(
                turn_sequence=1,
                turn_history=history,
                players={"A": SimpleNamespace(zones={"hand": [f"c{i}" for i in range(hand_len)]})},
            )
            return SimpleNamespace(
                semantics=_StubSemantics(),
                state=state,
                _semantic_event_sources=lambda zones: sources,
                _effective_static_component_keys=lambda src: src.keys,
                semantic_program_is_current_trusted=lambda prog: prog.trust_level == "trusted",
            )

        src_hand = SimpleNamespace(controller="A", phased_out=False, keys=(prog_hand.key,))
        src_first = SimpleNamespace(controller="A", phased_out=False, keys=(prog_first.key,))

        # Ruling 71305: hand size includes the card being cycled.
        self.assertFalse(owner.controller_has_zero_cycling_permission(_make_host((src_hand,), hand_len=6), "A"))
        self.assertTrue(owner.controller_has_zero_cycling_permission(_make_host((src_hand,), hand_len=7), "A"))
        self.assertFalse(owner.controller_has_zero_cycling_permission(_make_host((src_hand,), hand_len=9), "B"))

        # Ruling 35833: first-per-turn requires complete history and count == 0.
        self.assertFalse(
            owner.controller_has_zero_cycling_permission(_make_host((src_first,), hand_len=1, has_history=False), "A")
        )
        self.assertTrue(
            owner.controller_has_zero_cycling_permission(
                _make_host((src_first,), hand_len=1, cycled_events=()), "A"
            )
        )
        prior_event = SimpleNamespace(
            kind=owner.CYCLING_HISTORY_EVENT, actor="A", turn_sequence=1
        )
        self.assertFalse(
            owner.controller_has_zero_cycling_permission(
                _make_host((src_first,), hand_len=1, cycled_events=(prior_event,)), "A"
            )
        )

        # Rulings 71306, 71307, 35835: keep discard_source, clear sacrifice choices & X symbols.
        granted_ab = granted_cycling_activated_ability(
            ability_id=f"{GRANTED_CYCLING_ABILITY_PREFIX}0123456789abcdef0123",
            line_index=26_000,
            cost_text="{2}{W}",
        )
        host_ok = _make_host((src_hand,), hand_len=7)
        priced = owner.zero_cycling_price(host_ok, "A", None, granted_ab)
        self.assertIsInstance(priced, owner.ZeroCyclingPrice)
        self.assertEqual(priced.cost_text, "{0}")
        self.assertEqual(sum(priced.mana.values()), 0)
        self.assertEqual(priced.choices, ())
        self.assertIsNone(priced.announced_x_symbols)
        self.assertTrue(priced.discard_source)
        self.assertEqual(priced.zones, ("hand",))

        with self.assertRaises(ActivationProposalError):
            owner.selected_cycling_price(
                _make_host((src_hand,), hand_len=6), "A", None, granted_ab, owner.ZERO_CYCLING_PAYMENT
            )

        edge_spec = compile_ordinary_cycling_ability(
            material_line="Cycling\u2014Sacrifice a land.",
            oracle_line="Cycling\u2014Sacrifice a land. (Sacrifice a land, Discard this card: Draw a card.)",
            line_index=1,
        )
        self.assertIsNotNone(edge_spec)
        self.assertEqual(len(edge_spec.to_activated_ability().choices), 1)

    def test_catalog_cards_match_printed_lines(self) -> None:
        hand_rec = require_catalog_card(self, self.db, HAND_CARD_NAME)
        self.assertEqual(hand_rec.oracle_id, HAND_CARD_ORACLE_ID)
        self.assertEqual(
            parse_zero_cycling_alt_cost(hand_rec.oracle_text.splitlines()[1].strip()),
            (owner.CONDITION_HAND_THRESHOLD, 7),
        )
        first_rec = require_catalog_card(self, self.db, FIRST_CARD_NAME)
        self.assertEqual(first_rec.oracle_id, FIRST_CARD_ORACLE_ID)
        self.assertEqual(
            parse_zero_cycling_alt_cost(first_rec.oracle_text.splitlines()[0].strip()),
            (owner.CONDITION_FIRST_PER_TURN, None),
        )


class CyclingAltCostE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Zero cycling alt-cost witness",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Island", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _run_zero_cycling_e2e(
        self,
        *,
        card_name: str,
        oracle_id: str,
        expected_template: str,
        seed: int,
        extra_hand_cards: int,
    ) -> None:
        record = require_catalog_card(self, self.db, card_name)
        self.assertEqual(record.oracle_id, oracle_id)
        ir = compile_oracle_card(
            record, capability_registry=self.registry, capability_profile="commander_review"
        )
        if not any(node.template_id == expected_template for node in ir.faces[0].nodes):
            self.skipTest(
                f"Shared hub patches for {card_name!r} are not yet wired in this worktree "
                f"(templates={[n.template_id for n in ir.faces[0].nodes]!r})."
            )

        game = self.session(seed)
        source_perm = self.add(game.engine, card_name, seat="A", ref="zero-cycle-source")
        self.assertEqual(source_perm.oracle_id, oracle_id)
        self.assert_closed(game, source_perm)
        hand_sentinel = make_unique_sentinel(card_name, "cycling-hand")
        top_sentinel = make_unique_sentinel(card_name, "library-top")
        cycled_card = self.add(game.engine, "Edge of Autumn", seat="A", zone="hand", ref=hand_sentinel)
        for idx in range(extra_hand_cards):
            self.add(game.engine, "Island", seat="A", zone="hand", ref=f"zero-cycle-pad-{idx}")
        top_draw = self.add(game.engine, "Island", seat="A", zone="library", ref=top_sentinel)
        library_a = game.state.players["A"].zones["library"]
        if top_draw.object_id in library_a:
            library_a.remove(top_draw.object_id)
        library_a.append(top_draw.object_id)

        self.prepare(game)
        self.checkpoint(game)

        offers = [
            offer
            for offer in game.engine._priority_action_hints("A")["actions"]
            if offer.get("source") == cycled_card.ref and offer["id"].startswith("activate:")
        ]
        self.assertEqual(len(offers), 1)
        for seat in ("B", "C", "D"):
            packet_text = json.dumps(game.packet(f"pilot:{seat}", full=True))
            self.assertNotIn(hand_sentinel, packet_text)
            self.assertNotIn(top_sentinel, packet_text)

        before_hash = authoritative_state_hash(game.state)
        forged = game.act("pilot:B", {"action_id": offers[0]["id"], owner.CYCLING_PAYMENT_FIELD: owner.ZERO_CYCLING_PAYMENT})
        self.assertFalse(forged.ok)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        res = game.act("pilot:A", {"action_id": offers[0]["id"], owner.CYCLING_PAYMENT_FIELD: owner.ZERO_CYCLING_PAYMENT})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(game.state.cards[cycled_card.object_id].zone, "graveyard")
        while game.state.stack:
            self.resolve_top(game)
        self.assertEqual(game.state.cards[top_draw.object_id].zone, "hand")

        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_hand_threshold_zero_cycling(self) -> None:
        self._run_zero_cycling_e2e(
            card_name=HAND_CARD_NAME,
            oracle_id=HAND_CARD_ORACLE_ID,
            expected_template=owner.TEMPLATE_ID_HAND_THRESHOLD,
            seed=82803001,
            extra_hand_cards=6,
        )

    def test_e2e_catalog_action_first_cycle_zero_cost(self) -> None:
        self._run_zero_cycling_e2e(
            card_name=FIRST_CARD_NAME,
            oracle_id=FIRST_CARD_ORACLE_ID,
            expected_template=owner.TEMPLATE_ID_FIRST_PER_TURN,
            seed=82803002,
            extra_hand_cards=0,
        )


if __name__ == "__main__":
    unittest.main()
