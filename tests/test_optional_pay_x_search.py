"""Focused tests for neutral self-entry optional pay-{X} subtype library search."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.optional_pay_x_search_templates import (
    optional_pay_x_search_body_template,
    optional_pay_x_search_template,
    optional_pay_x_search_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import optional_pay_x_search as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.library_search_rules import apply_library_search_prohibition
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceError

TARGET_ORACLE_ID = "dcbf8d72-3367-43e1-9a71-e674e0ed52d9"
EXACT_ETB_LINE = (
    "When this creature enters, you may pay {X}. If you do, search your library "
    "for an Equipment card with mana value X or less, put that card onto the "
    "battlefield, then shuffle."
)
EXACT_BODY = (
    "you may pay {X}. If you do, search your library for an Equipment card "
    "with mana value X or less, put that card onto the battlefield, then shuffle."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class OptionalPayXSearchUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_generalization_and_negative_wordings_optional_pay_x_search(self) -> None:
        compiled = optional_pay_x_search_template(EXACT_ETB_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (
                owner.optional_pay_x_search_effect(
                    controller="$controller",
                    subtype="Equipment",
                    destination="battlefield",
                ),
            ),
        )
        self.assertEqual(
            owner.optional_pay_x_search_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Generalized subtypes and phrasing variants
        for line, expected_subtype, source_name in (
            (
                "When this creature enters, you may pay {X}. If you do, search your library "
                "for an Aura card with mana value X or less, put that card onto the battlefield, then shuffle.",
                "Aura",
                None,
            ),
            (
                "When it enters the battlefield, you may pay {X}. If you do, search your library "
                "for a Vehicle card with mana value X or less, put that card onto the battlefield, then shuffle",
                "Vehicle",
                None,
            ),
            (
                "When Test Smith enters, you may pay {X}. If you do, search your library "
                "for a Shrine card with mana value X or less, put that card onto the battlefield, then shuffle.",
                "Shrine",
                "Test Smith",
            ),
        ):
            with self.subTest(subtype=expected_subtype):
                alt = optional_pay_x_search_template(
                    line,
                    source_is_permanent=True,
                    source_name=source_name,
                )
                self.assertIsNotNone(alt)
                self.assertEqual(
                    alt[1],
                    (owner.optional_pay_x_search_effect(subtype=expected_subtype),),
                )

        # Trigger binding wrapper accepts exact battlefield self-entry trigger only
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            event_condition=None,
        )
        self.assertIsNotNone(optional_pay_x_search_trigger_template(good_binding, EXACT_BODY))
        for bad_binding in (
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter"),
                active_zone="battlefield",
                event_condition=None,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter.self"),
                active_zone="graveyard",
                event_condition=None,
            ),
            SimpleNamespace(
                event=SimpleNamespace(value="permanent.enter.self"),
                active_zone="battlefield",
                event_condition={"field": "x", "op": "eq", "value": 1},
            ),
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(optional_pay_x_search_trigger_template(bad_binding, EXACT_BODY))

        # Body helper rejects non-permanent sources
        self.assertIsNone(optional_pay_x_search_body_template(EXACT_BODY, source_is_permanent=False))
        self.assertIsNone(optional_pay_x_search_body_template(EXACT_BODY, source_is_permanent=None))
        self.assertIsNone(optional_pay_x_search_template(EXACT_ETB_LINE, source_is_permanent=False))

        # Fail closed on altered cost, bound, destination, subtype, or extra clause
        for bad_text in (
            "When this creature enters, pay {X}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {2}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {X}{W}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {x}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for an Equipment card with mana value less than X, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for an Equipment card with mana value equal to X, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for an Equipment card with mana value X or less, put that card into your hand, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield tapped, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield.",
            "When this creature enters, you may pay {X}. If you do, search your library for an Equipment card with mana value X or less, put that card onto the battlefield, then shuffle. Draw a card.",
            "When this creature enters, you may pay {X}. If you do, search your library for an artifact card with mana value X or less, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for a creature card with mana value X or less, put that card onto the battlefield, then shuffle.",
            "When this creature enters, you may pay {X}. If you do, search your library for an equipment card with mana value X or less, put that card onto the battlefield, then shuffle.",
        ):
            with self.subTest(bad_text=bad_text):
                self.assertIsNone(optional_pay_x_search_template(bad_text, source_is_permanent=True))

    def test_pinned_oracle_record_compiles(self) -> None:
        try:
            record = self.db.by_oracle_id(TARGET_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Card {TARGET_ORACLE_ID} not present in {self.db_path.name}")
        self.assertEqual(record.type_line, "Creature \u2014 Cat Soldier")
        self.assertEqual(record.mana_cost, "{3}{W}")
        self.assertEqual(record.power, "2")
        self.assertEqual(record.toughness, "3")
        lines = [line.strip() for line in record.oracle_text.splitlines() if line.strip()]
        self.assertEqual(lines, [EXACT_ETB_LINE])
        compiled = optional_pay_x_search_template(lines[0], source_is_permanent=True)
        self.assertIsNotNone(compiled)
        self.assertEqual(compiled[0], owner.TEMPLATE)
        self.assertEqual(
            owner.optional_pay_x_search_node_capabilities(compiled[1], compiled[2]),
            owner.DEPENDENCIES,
        )

    def test_program_and_spec_invariants_optional_pay_x_search(self) -> None:
        effect = owner.optional_pay_x_search_effect()
        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "ability_id": "test:optional-pay-x-search",
            "event_condition": None,
            "coverage": (owner.MECHANIC,),
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.optional_pay_x_search_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": {"field": "step", "op": "eq", "value": "end_step"}},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.optional_pay_x_search_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.optional_pay_x_search_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_kwargs in (
            {"controller": ""},
            {"subtype": ""},
            {"subtype": "equipment"},
            {"subtype": "Artifact"},
            {"subtype": "Creature"},
            {"subtype": "Basic"},
            {"subtype": "Equip2"},
            {"destination": "hand"},
            {"destination": "exile"},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.optional_pay_x_search_effect(**bad_kwargs)


class OptionalPayXSearchEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Optional pay X search",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _stage_lands(self, engine, seat: str, count: int, prefix: str) -> list:
        lands = []
        for idx in range(count):
            lands.append(self.add(engine, "Plains", seat=seat, zone="battlefield", ref=f"{prefix}-land-{idx}"))
        return lands

    def _stage_library_fixtures(self, engine, seat: str = "A", prefix: str = "lib-a") -> dict[str, object]:
        return {
            "eq0": self.add(engine, "Bone Saw", seat=seat, zone="library", ref=f"{prefix}-eq-mv0"),
            "eq1": self.add(engine, "Arc Spitter", seat=seat, zone="library", ref=f"{prefix}-eq-mv1"),
            "eq2": self.add(engine, "Ace's Baseball Bat", seat=seat, zone="library", ref=f"{prefix}-eq-mv2"),
            "eq3": self.add(engine, "Angelic Armaments", seat=seat, zone="library", ref=f"{prefix}-eq-mv3"),
            "art1": self.add(engine, "Aether Vial", seat=seat, zone="library", ref=f"{prefix}-art-mv1"),
        }

    def test_positive_x_zero_finds_mv_zero_and_shuffles(self) -> None:
        game = self.session(80610001)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-x0")
        lands = self._stage_lands(game.engine, "A", 2, "x0")
        cards = self._stage_library_fixtures(game.engine, seat="A", prefix="x0")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()

        eligible = owner.qualifying_library_refs(game.engine, "A", "Equipment", 0)
        self.assertEqual(eligible, (cards["eq0"].ref,))
        before_shuffles = int(game.state.players["A"].stats.get("shuffle_count", 0))

        result = owner.resolve_optional_pay_x_search(
            game.engine,
            effect,
            actor="A",
            pay=True,
            x_value=0,
            selected_ref=cards["eq0"].ref,
            source_card=source,
        )
        self.assertTrue(result.paid)
        self.assertFalse(result.declined)
        self.assertEqual(result.amount_paid, 0)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertFalse(result.fail_to_find)
        self.assertFalse(result.search_prohibited)
        self.assertEqual(result.found_ref, cards["eq0"].ref)
        self.assertEqual(game.state.cards[cards["eq0"].object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[cards["eq0"].object_id].controller, "A")
        self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), before_shuffles + 1)
        self.assertEqual(sum(1 for land in lands if game.state.cards[land.object_id].tapped), 0)

    def test_positive_x_two_pays_mana_finds_mv_two_and_shuffles(self) -> None:
        game = self.session(80610002)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-x2")
        lands = self._stage_lands(game.engine, "A", 3, "x2")
        cards = self._stage_library_fixtures(game.engine, seat="A", prefix="x2")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()

        self.assertEqual(owner.max_affordable_generic_x(game.engine, "A"), 3)
        eligible = owner.qualifying_library_refs(game.engine, "A", "Equipment", 2)
        self.assertEqual(
            set(eligible),
            {cards["eq0"].ref, cards["eq1"].ref, cards["eq2"].ref},
        )
        self.assertNotIn(cards["eq3"].ref, eligible)
        self.assertNotIn(cards["art1"].ref, eligible)
        before_shuffles = int(game.state.players["A"].stats.get("shuffle_count", 0))

        result = owner.resolve_optional_pay_x_search(
            game.engine,
            effect,
            actor="A",
            pay=True,
            x_value=2,
            selected_ref=cards["eq2"].ref,
            source_card=source,
        )
        self.assertTrue(result.paid)
        self.assertEqual(result.amount_paid, 2)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertFalse(result.fail_to_find)
        self.assertEqual(result.found_ref, cards["eq2"].ref)
        self.assertEqual(game.state.cards[cards["eq2"].object_id].zone, "battlefield")
        self.assertEqual(game.state.cards[cards["eq2"].object_id].controller, "A")
        self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), before_shuffles + 1)
        self.assertEqual(sum(1 for land in lands if game.state.cards[land.object_id].tapped), 2)

    def test_decline_leaves_mana_untouched_library_unsearched_and_unshuffled(self) -> None:
        game = self.session(80610003)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-decline")
        lands = self._stage_lands(game.engine, "A", 3, "dec")
        self._stage_library_fixtures(game.engine, seat="A", prefix="dec")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()

        before_hash = authoritative_state_hash(game.state)
        before_shuffles = int(game.state.players["A"].stats.get("shuffle_count", 0))
        before_library = list(game.state.players["A"].zones["library"])

        result = owner.resolve_optional_pay_x_search(
            game.engine,
            effect,
            actor="A",
            pay=False,
            source_card=source,
        )
        self.assertTrue(result.declined)
        self.assertFalse(result.paid)
        self.assertEqual(result.amount_paid, 0)
        self.assertFalse(result.searched)
        self.assertFalse(result.shuffled)
        self.assertIsNone(result.found_ref)
        self.assertFalse(result.fail_to_find)
        self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), before_shuffles)
        self.assertEqual(list(game.state.players["A"].zones["library"]), before_library)
        self.assertEqual(sum(1 for land in lands if game.state.cards[land.object_id].tapped), 0)
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_fail_to_find_is_legal_pays_mana_and_shuffles(self) -> None:
        game = self.session(80610004)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-ftf")
        lands = self._stage_lands(game.engine, "A", 2, "ftf")
        cards = self._stage_library_fixtures(game.engine, seat="A", prefix="ftf")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()
        before_shuffles = int(game.state.players["A"].stats.get("shuffle_count", 0))

        result = owner.resolve_optional_pay_x_search(
            game.engine,
            effect,
            actor="A",
            pay=True,
            x_value=2,
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(result.paid)
        self.assertEqual(result.amount_paid, 2)
        self.assertTrue(result.searched)
        self.assertTrue(result.shuffled)
        self.assertTrue(result.fail_to_find)
        self.assertIsNone(result.found_ref)
        self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), before_shuffles + 1)
        self.assertEqual(sum(1 for land in lands if game.state.cards[land.object_id].tapped), 2)
        for key in ("eq0", "eq1", "eq2", "eq3", "art1"):
            self.assertEqual(game.state.cards[cards[key].object_id].zone, "library")

    def test_wrong_actor_ineligible_selection_and_rollback_hash(self) -> None:
        game = self.session(80610005)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-sec")
        self._stage_lands(game.engine, "A", 2, "sec")
        cards_a = self._stage_library_fixtures(game.engine, seat="A", prefix="sec-a")
        cards_b = self._stage_library_fixtures(game.engine, seat="B", prefix="sec-b")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()
        before_hash = authoritative_state_hash(game.state)
        before_shuffles = int(game.state.players["A"].stats.get("shuffle_count", 0))

        bad_calls = (
            ("wrong_actor", dict(actor="B", pay=True, x_value=0, stack_item=SimpleNamespace(controller="A"))),
            ("non_bool_pay", dict(actor="A", pay="yes", x_value=0)),
            ("malformed_effect", dict(effect={**effect, "extra": True}, actor="A", pay=True, x_value=0)),
            ("decline_with_x", dict(actor="A", pay=False, x_value=1)),
            ("decline_with_ref", dict(actor="A", pay=False, selected_ref=cards_a["eq0"].ref)),
            ("missing_x", dict(actor="A", pay=True, x_value=None)),
            ("negative_x", dict(actor="A", pay=True, x_value=-1)),
            ("bool_x", dict(actor="A", pay=True, x_value=True)),
            ("unaffordable_x", dict(actor="A", pay=True, x_value=5)),
            ("mv_too_high", dict(actor="A", pay=True, x_value=2, selected_ref=cards_a["eq3"].ref)),
            ("wrong_subtype", dict(actor="A", pay=True, x_value=2, selected_ref=cards_a["art1"].ref)),
            ("opponent_library_card", dict(actor="A", pay=True, x_value=2, selected_ref=cards_b["eq0"].ref)),
        )
        for label, kwargs in bad_calls:
            with self.subTest(case=label):
                call_effect = kwargs.pop("effect", effect)
                with self.assertRaises(GameRuleError):
                    owner.resolve_optional_pay_x_search(
                        game.engine,
                        call_effect,
                        source_card=source,
                        **kwargs,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)
                self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), before_shuffles)

    def test_privacy_sentinel_and_multiplayer_isolation(self) -> None:
        game = self.session(80610006)
        source_a = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-mp-a")
        source_b = self.add(game.engine, "Grizzly Bears", seat="B", ref="src-mp-b")
        self._stage_lands(game.engine, "A", 2, "mp-a")
        self._stage_lands(game.engine, "B", 2, "mp-b")
        cards_a = self._stage_library_fixtures(game.engine, seat="A", prefix="priv-a")
        cards_b = self._stage_library_fixtures(game.engine, seat="B", prefix="priv-b")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()

        # Verify opponent and spectator packets never reveal A's library contents.
        sentinel_refs = [card.ref for card in cards_a.values()]
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for ref in sentinel_refs:
                self.assertNotIn(ref, packet_text)

        # Verify staged choice preparation keeps public_context free of library contents.
        query = SimpleNamespace(host=game.engine, state=game.state, active_seats=game.engine.active_seats)
        base_ctx = SimpleNamespace(
            query=query,
            actor="A",
            source=SimpleNamespace(zone_object_ref=source_a.ref),
            stack_ref="stack:1",
            stack_label="etb search",
        )
        decide_prep = owner.prepare_optional_pay_x_search(effect, base_ctx)
        self.assertEqual(decide_prep.request.choice.field_name, "accept")
        for ref in sentinel_refs:
            self.assertNotIn(ref, json.dumps(dict(decide_prep.request.public_context)))

        amount_prep = owner.prepare_optional_pay_x_search({**effect, "_stage": "amount"}, base_ctx)
        self.assertEqual(amount_prep.request.choice.minimum, 0)
        self.assertEqual(amount_prep.request.choice.maximum, 2)
        for ref in sentinel_refs:
            self.assertNotIn(ref, json.dumps(dict(amount_prep.request.public_context)))

        search_prep = owner.prepare_optional_pay_x_search({**effect, "_stage": "search", "_x_value": 1}, base_ctx)
        choice = search_prep.request.choice
        self.assertIsInstance(choice, ObjectChoice)
        self.assertEqual(choice.visibility, "actor_private")
        self.assertEqual(choice.minimum, 0)
        self.assertEqual(choice.maximum, 1)
        self.assertEqual(set(choice.legal_refs), {cards_a["eq0"].ref, cards_a["eq1"].ref})
        self.assertNotIn(cards_a["eq2"].ref, choice.legal_refs)
        self.assertNotIn(cards_a["art1"].ref, choice.legal_refs)
        for ref in sentinel_refs:
            self.assertNotIn(ref, json.dumps(dict(search_prep.request.public_context)))

        # Verify stage completion rejects out-of-range X, ineligible card, and inactive actor.
        with self.assertRaises(SemanticChoiceError):
            owner.complete_optional_pay_x_search(
                SimpleNamespace(effect={**effect, "_choice_actor": "A", "_stage": "amount", "_maximum": 2}),
                {"x": 3},
                query,
            )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_optional_pay_x_search(
                SimpleNamespace(effect={**effect, "_choice_actor": "A", "_stage": "search", "_x_value": 1}),
                {"selected_ref": cards_a["eq3"].ref},
                query,
            )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_optional_pay_x_search(
                SimpleNamespace(effect={**effect, "_choice_actor": "Z", "_stage": "decide"}),
                {"accept": True},
                query,
            )

        # Seat B resolves independently in multiplayer without disturbing A/C/D libraries.
        lib_a_before = list(game.state.players["A"].zones["library"])
        lib_c_before = list(game.state.players["C"].zones["library"])
        lib_d_before = list(game.state.players["D"].zones["library"])
        result_b = owner.resolve_optional_pay_x_search(
            game.engine,
            effect,
            actor="B",
            pay=True,
            x_value=1,
            selected_ref=cards_b["eq1"].ref,
            source_card=source_b,
        )
        self.assertTrue(result_b.paid)
        self.assertEqual(result_b.found_ref, cards_b["eq1"].ref)
        self.assertEqual(list(game.state.players["A"].zones["library"]), lib_a_before)
        self.assertEqual(list(game.state.players["C"].zones["library"]), lib_c_before)
        self.assertEqual(list(game.state.players["D"].zones["library"]), lib_d_before)

    def test_search_prohibition_pays_mana_without_searching_or_shuffling(self) -> None:
        game = self.session(80610007)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-prohib")
        lands = self._stage_lands(game.engine, "A", 2, "pr")
        cards = self._stage_library_fixtures(game.engine, seat="A", prefix="pr")
        apply_library_search_prohibition(game.engine, actor="A", source_id=source.object_id)
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()

        before_hash = authoritative_state_hash(game.state)
        before_shuffles = int(game.state.players["A"].stats.get("shuffle_count", 0))
        with self.assertRaises(GameRuleError):
            owner.resolve_optional_pay_x_search(
                game.engine,
                effect,
                actor="A",
                pay=True,
                x_value=1,
                selected_ref=cards["eq0"].ref,
                source_card=source,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        result = owner.resolve_optional_pay_x_search(
            game.engine,
            effect,
            actor="A",
            pay=True,
            x_value=1,
            selected_ref=None,
            source_card=source,
        )
        self.assertTrue(result.paid)
        self.assertEqual(result.amount_paid, 1)
        self.assertTrue(result.search_prohibited)
        self.assertFalse(result.searched)
        self.assertFalse(result.shuffled)
        self.assertIsNone(result.found_ref)
        self.assertEqual(sum(1 for land in lands if game.state.cards[land.object_id].tapped), 1)
        self.assertEqual(int(game.state.players["A"].stats.get("shuffle_count", 0)), before_shuffles)

    def test_replay_load_and_mutation_kill(self) -> None:
        game = self.session(80610008)
        source = self.add(game.engine, "Grizzly Bears", seat="A", ref="src-replay")
        self._stage_lands(game.engine, "A", 2, "rep")
        cards = self._stage_library_fixtures(game.engine, seat="A", prefix="rep")
        self.checkpoint(game)
        effect = owner.optional_pay_x_search_effect()
        before_hash = authoritative_state_hash(game.state)

        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Mutation check 1: dropping the mana value bound lets MV=3 slip through for X=2.
        def witness_mv_bound() -> None:
            eligible = owner.qualifying_library_refs(game.engine, "A", "Equipment", 2)
            self.assertNotIn(cards["eq3"].ref, eligible)

        witness_mv_bound()
        original_match = owner._card_matches_subtype_and_mv
        with (
            patch.object(
                owner,
                "_card_matches_subtype_and_mv",
                side_effect=lambda host, card, *, subtype_cf, max_mana_value: original_match(
                    host,
                    card,
                    subtype_cf=subtype_cf,
                    max_mana_value=99,
                ),
            ),
            self.assertRaises(AssertionError),
        ):
            witness_mv_bound()

        # Mutation check 2: decline must never invoke shuffle_library.
        with patch.object(game.engine, "shuffle_library", side_effect=AssertionError("decline shuffled")):
            declined = owner.resolve_optional_pay_x_search(
                game.engine,
                effect,
                actor="A",
                pay=False,
                source_card=source,
            )
            self.assertTrue(declined.declined)


if __name__ == "__main__":
    unittest.main()
