"""Tests for neutral mechanic slice etb_each_kind_counter_adjust.

Covers Quarry Hauler (a55bdb73-e17a-414d-b27f-dc53af2f345c) and
Dramatist's Puppet (e3473ed5-f2b2-4a41-aed9-ee37caa9d7be).
"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import packet_without_decision_capability, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiler.etb_each_kind_counter_adjust_templates import (
    etb_each_kind_counter_adjust_clause_matches,
    etb_each_kind_counter_adjust_result,
    etb_each_kind_counter_adjust_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig
from quorune.record import authoritative_state_hash
from quorune.rules import etb_each_kind_counter_adjust as rules
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime.context import ReadOnlyHandlerContext, SemanticNodeError
from quorune.session import CommanderSession


TARGET_CARDS = (
    ("Quarry Hauler", "a55bdb73-e17a-414d-b27f-dc53af2f345c"),
    ("Dramatist's Puppet", "e3473ed5-f2b2-4a41-aed9-ee37caa9d7be"),
)
RULING_EXAMPLE_CARD = ("Gideon, Ally of Zendikar", "51eae7ff-fed9-4afe-8053-7690379449dd")
PRIVACY_SENTINEL_CARD = ("Doubling Season", "01546b7d-a233-4176-8843-d732074dc5b6")

FULL_ABILITY_TEXT = (
    "When this creature enters, for each kind of counter on target permanent, "
    "put another counter of that kind on it or remove one from it."
)
BODY_TEXT = (
    "for each kind of counter on target permanent, "
    "put another counter of that kind on it or remove one from it."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _fake_binding(
    *,
    event_value: str = rules.EVENT,
    variant: str = rules.VARIANT,
    active_zone: str = rules.ACTIVE_ZONE,
    body: str = BODY_TEXT,
):
    return SimpleNamespace(
        event=SimpleNamespace(value=event_value),
        variant=variant,
        active_zone=active_zone,
        body=body,
    )


class EtbEachKindCounterAdjustCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_positive_match_etb_each_kind_counter_adjust(self) -> None:
        compiled = etb_each_kind_counter_adjust_template(FULL_ABILITY_TEXT)
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(rules.TEMPLATE_ID, template_id)
        self.assertEqual((rules.etb_each_kind_counter_adjust_effect(),), effects)
        self.assertEqual(
            rules.etb_each_kind_counter_adjust_target_schema(),
            target_schema,
        )
        self.assertEqual(rules.CORE_MECHANICS, mechanics)

        result = etb_each_kind_counter_adjust_result(_fake_binding(), BODY_TEXT)
        self.assertEqual(
            (
                rules.TEMPLATE_ID,
                (rules.etb_each_kind_counter_adjust_effect(),),
                rules.etb_each_kind_counter_adjust_target_schema(),
                rules.CORE_MECHANICS,
            ),
            result,
        )

        caps = rules.etb_each_kind_counter_adjust_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
        )
        self.assertEqual(rules.DEPENDENCIES, caps)
        for cap_id in caps:
            self.assertIsNotNone(self.registry.capability(cap_id))

        self.assertTrue(
            etb_each_kind_counter_adjust_clause_matches(
                "  For  each kind of counter on target permanent, put another counter "
                "of that kind on it or remove one from it.  "
            )
        )

    def test_target_oracle_texts_compile_etb_each_kind_counter_adjust(self) -> None:
        for card_name, oracle_id in TARGET_CARDS:
            with self.subTest(card=card_name, oracle_id=oracle_id):
                try:
                    record = self.db.by_oracle_id(oracle_id)
                except KeyError:
                    self.skipTest(f"{card_name} is not present in compact fixture database")
                self.assertEqual(card_name, record.name)
                oracle_text = str(record.oracle_text or "").strip()
                self.assertEqual(FULL_ABILITY_TEXT, oracle_text)
                compiled = etb_each_kind_counter_adjust_template(oracle_text)
                self.assertIsNotNone(compiled)
                assert compiled is not None
                program = SimpleNamespace(
                    event=rules.EVENT,
                    active_zone=rules.ACTIVE_ZONE,
                    cost_schema=None,
                    handlers=(),
                    effects=compiled[1],
                    target_schema=compiled[2],
                    coverage=compiled[3],
                )
                self.assertEqual(
                    rules.DEPENDENCIES,
                    rules.etb_each_kind_counter_adjust_runtime_dependencies(program),
                )

    def test_template_negative_wordings_etb_each_kind_counter_adjust(self) -> None:
        bad_full_texts = (
            "Whenever this creature deals combat damage to a player, " + BODY_TEXT,
            "When this creature enters, for each kind of counter on target permanent or player, "
            "put another counter of that kind on it or remove one from it.",
            "When this creature enters, for each kind of counter on target permanent, "
            "give that permanent another counter of that kind.",
            "When this creature enters, for each kind of counter on target permanent, "
            "remove a counter of that kind from it.",
            "When this creature enters, for each kind of counter on each permanent, "
            "put another counter of that kind on it or remove one from it.",
            "When this creature enters, you may, for each kind of counter on target permanent, "
            "put another counter of that kind on it or remove one from it.",
            "When this creature enters, for each kind of counter on target permanent, "
            "put two more counters of that kind on it or remove one from it.",
            "When this creature enters, double the number of each kind of counter on target permanent.",
        )
        for text in bad_full_texts:
            with self.subTest(text=text):
                self.assertIsNone(etb_each_kind_counter_adjust_template(text))

        self.assertIsNone(
            etb_each_kind_counter_adjust_result(
                _fake_binding(event_value="damage.dealt.self"), BODY_TEXT
            )
        )
        self.assertIsNone(
            etb_each_kind_counter_adjust_result(
                _fake_binding(variant="source_combat_damage_player"), BODY_TEXT
            )
        )
        self.assertIsNone(
            etb_each_kind_counter_adjust_result(
                _fake_binding(active_zone="graveyard"), BODY_TEXT
            )
        )
        self.assertIsNone(
            etb_each_kind_counter_adjust_result(
                _fake_binding(body="different body"), BODY_TEXT
            )
        )

    def test_decoder_and_handler_fail_closed_etb_each_kind_counter_adjust(self) -> None:
        self.assertEqual(
            ("$target.0", "$source", {}),
            rules.decode_etb_each_kind_counter_adjust(
                rules.etb_each_kind_counter_adjust_effect()
            ),
        )
        bad_effects = (
            {**rules.etb_each_kind_counter_adjust_effect(), "extra": 1},
            {**rules.etb_each_kind_counter_adjust_effect(), "schema_version": 2},
            {**rules.etb_each_kind_counter_adjust_effect(), "target": "$target.1"},
            {
                "op": rules.OPERATION,
                "schema_version": 1,
                "target": "$target.0",
                "source": "src-1",
            },
            {
                "op": rules.OPERATION,
                "schema_version": 1,
                "target": "tgt-1",
                "source": "src-1",
                rules.CHOICE_FIELD: {"+1/+1": "double"},
            },
            {
                "op": rules.OPERATION,
                "schema_version": 1,
                "target": "tgt-1",
                "source": "src-1",
                rules.CHOICE_FIELD: {"Charge": "add", "charge": "remove"},
            },
        )
        for bad in bad_effects:
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    rules.decode_etb_each_kind_counter_adjust(bad, bound=True)

        bad_program = SimpleNamespace(
            event="damage.dealt.self",
            active_zone=rules.ACTIVE_ZONE,
            cost_schema=None,
            handlers=(),
            effects=(rules.etb_each_kind_counter_adjust_effect(),),
            target_schema=rules.etb_each_kind_counter_adjust_target_schema(),
            coverage=rules.CORE_MECHANICS,
        )
        with self.assertRaises(ValueError):
            rules.etb_each_kind_counter_adjust_runtime_dependencies(bad_program)

        handler = rules.EtbEachKindCounterAdjustHandler()
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="ETB counter adjustment",
            seats=("A", "B", "C"),
            active_seats=("A", "B", "C"),
            apnap_order=("A", "B", "C"),
        )
        valid_plan = handler.lower(
            {
                "op": rules.OPERATION,
                "schema_version": 1,
                "target": "tgt-1",
                "source": "src-1",
                rules.CHOICE_FIELD: {"+1/+1": "add", "charge": "remove"},
            },
            context,
        )
        self.assertEqual(rules.OPERATION, valid_plan.operation)
        self.assertEqual((), valid_plan.intents)

        fizzle_plan = handler.lower(
            {
                "op": rules.OPERATION,
                "schema_version": 1,
                "target": None,
                "source": "src-1",
            },
            context,
        )
        self.assertEqual((), fizzle_plan.intents)

        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "op": rules.OPERATION,
                    "schema_version": 1,
                    "target": None,
                    "source": "src-1",
                    rules.REPLACEMENT_SELECTIONS_FIELD: ["choice-1"],
                },
                context,
            )
        with self.assertRaises(SemanticNodeError):
            handler.lower(
                {
                    "op": rules.OPERATION,
                    "schema_version": 1,
                    "target": None,
                    "source": "src-1",
                    rules.CHOICE_FIELD: {"+1/+1": "add"},
                },
                context,
            )


class EtbEachKindCounterAdjustRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)
        cls.deck = DeckDefinition(
            "Real Printed Adjust Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Plains", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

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
        while (
            session.state.pending_decision
            and session.state.pending_decision.kind == "mulligan.declare"
        ):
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
        try:
            record = self.db.lookup(name, fuzzy=False)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")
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

    def test_runtime_quarry_hauler_ruling_choice_flow_and_replay_etb_each_kind_counter_adjust(self) -> None:
        session = self._new_session(820101)
        source = self._add(session, "Quarry Hauler", seat="A", ref="qh-src-1")
        gideon = self._add(session, RULING_EXAMPLE_CARD[0], seat="B", ref="gideon-tgt-1")
        # Official 2017-04-18 Quarry Hauler ruling scenario:
        # Gideon planeswalker with 2 loyalty and 3 -1/-1 counters.
        gideon.counters.update({"loyalty": 2, "-1/-1": 3})

        bound_effect = {
            "op": rules.OPERATION,
            "schema_version": rules.VERSION,
            "target": gideon.ref,
            "source": source.ref,
        }
        ctx = SimpleNamespace(actor="A", stack_label="Quarry Hauler ETB")
        prep = rules.prepare_etb_each_kind_counter_adjust(session.engine, bound_effect, ctx)
        self.assertIsNotNone(prep.request)
        schema = prep.request.choice.choice_schema()
        self.assertEqual(rules.CHOICE_FIELD, schema["field"])
        self.assertEqual("object_map", schema["shape"])
        self.assertEqual(["-1/-1", "loyalty"], schema["legal_refs"])
        self.assertEqual(2, schema["required"])
        self.assertEqual(["add", "remove"], schema["legal_values"])

        query = SimpleNamespace(active_seats=tuple(session.engine.active_seats))
        completion = rules.complete_etb_each_kind_counter_adjust(
            session.engine,
            SimpleNamespace(effect=prep.continuation_effect),
            {rules.CHOICE_FIELD: {"loyalty": "add", "-1/-1": "remove"}},
            query,
        )
        (intent,) = completion.intents
        self.assertEqual(rules.OPERATION, intent.operation)
        self.assertEqual(
            {"-1/-1": "remove", "loyalty": "add"},
            intent.effect[rules.CHOICE_FIELD],
        )

        outcome = rules.resolve_etb_each_kind_counter_adjust(
            session.engine,
            actor=intent.actor,
            target=intent.effect["target"],
            source_ref=intent.effect["source"],
            reason=intent.reason,
            choices=intent.effect[rules.CHOICE_FIELD],
        )
        self.assertFalse(outcome["fizzled"])
        self.assertEqual(("loyalty",), outcome["added"])
        self.assertEqual(("-1/-1",), outcome["removed"])
        self.assertEqual(
            {"loyalty": 3, "-1/-1": 2},
            dict(session.state.cards[gideon.object_id].counters),
        )

        event = next(
            item
            for item in reversed(session.state.events)
            if item.code == rules.EVENT_CODE
        )
        self.assertEqual((gideon.object_id,), tuple(event.changed_objects))
        self.assertFalse(event.details["fizzled"])

        with tempfile.TemporaryDirectory() as save_dir:
            session.save(save_dir)
            reloaded = CommanderSession.load(self.db, save_dir)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )
            self.assertEqual(
                {"loyalty": 3, "-1/-1": 2},
                dict(reloaded.state.cards[gideon.object_id].counters),
            )

    def test_runtime_dramatists_puppet_multiplayer_and_auto_paths_etb_each_kind_counter_adjust(self) -> None:
        session = self._new_session(820102)
        source = self._add(session, "Dramatist's Puppet", seat="A", ref="dp-src-2")
        own_perm = self._add(session, "Quarry Hauler", seat="A", ref="dp-own-2")
        opp_b = self._add(session, "Dramatist's Puppet", seat="B", ref="dp-oppb-2")
        opp_c = self._add(session, "Dramatist's Puppet", seat="C", ref="dp-oppc-2")
        for perm in (own_perm, opp_b, opp_c):
            perm.counters.update({"+1/+1": 2, "lore": 1, "shield": 1})

        outcome = rules.resolve_etb_each_kind_counter_adjust(
            session.engine,
            actor="A",
            target=opp_b.ref,
            source_ref=source.ref,
            reason="Dramatist's Puppet ETB",
            choices={"+1/+1": "add", "lore": "remove", "shield": "add"},
        )
        self.assertEqual(("+1/+1", "shield"), outcome["added"])
        self.assertEqual(("lore",), outcome["removed"])
        self.assertEqual({"+1/+1": 3, "shield": 2}, dict(opp_b.counters))
        self.assertEqual({"+1/+1": 2, "lore": 1, "shield": 1}, dict(own_perm.counters))
        self.assertEqual({"+1/+1": 2, "lore": 1, "shield": 1}, dict(opp_c.counters))

        departed = self._add(
            session, "Dramatist's Puppet", seat="B", ref="dp-gy-2", zone="graveyard"
        )
        departed.counters["+1/+1"] = 2
        ctx = SimpleNamespace(actor="A", stack_label="Dramatist's Puppet ETB")
        for bad_target in (None, departed.ref):
            auto_prep = rules.prepare_etb_each_kind_counter_adjust(
                session.engine,
                {
                    "op": rules.OPERATION,
                    "schema_version": rules.VERSION,
                    "target": bad_target,
                    "source": source.ref,
                },
                ctx,
            )
            self.assertIsNone(auto_prep.request)
            self.assertIsNotNone(auto_prep.auto_continue)
            res = rules.resolve_etb_each_kind_counter_adjust(
                session.engine,
                actor="A",
                target=bad_target,
                source_ref=source.ref,
                reason="Dramatist's Puppet ETB",
            )
            self.assertTrue(res["fizzled"])
        self.assertEqual(2, departed.counters["+1/+1"])

        empty = self._add(session, "Quarry Hauler", seat="C", ref="dp-empty-2")
        auto_empty = rules.prepare_etb_each_kind_counter_adjust(
            session.engine,
            {
                "op": rules.OPERATION,
                "schema_version": rules.VERSION,
                "target": empty.ref,
                "source": source.ref,
            },
            ctx,
        )
        self.assertIsNone(auto_empty.request)
        self.assertIsNotNone(auto_empty.auto_continue)
        res_empty = rules.resolve_etb_each_kind_counter_adjust(
            session.engine,
            actor="A",
            target=empty.ref,
            source_ref=source.ref,
            reason="Dramatist's Puppet ETB",
        )
        self.assertFalse(res_empty["fizzled"])
        self.assertEqual((), res_empty["added"])
        self.assertEqual((), res_empty["removed"])
        self.assertEqual({}, dict(empty.counters))

    def test_runtime_privacy_sentinel_and_rollback_hash_etb_each_kind_counter_adjust(self) -> None:
        session = self._new_session(820103)
        source = self._add(session, "Quarry Hauler", seat="A", ref="qh-src-3")
        target = self._add(session, "Dramatist's Puppet", seat="B", ref="dp-tgt-3")
        target.counters.update({"+1/+1": 2, "charge": 1})
        secret = self._add(
            session, PRIVACY_SENTINEL_CARD[0], seat="B", ref="qh-secret-b-3", zone="hand"
        )

        before = authoritative_state_hash(session.state)
        for bad_kwargs in (
            {"choices": {"+1/+1": "add"}},
            {"choices": {"+1/+1": "add", "charge": "remove", "extra": "add"}},
            {
                "choices": {"+1/+1": "remove", "charge": "remove"},
                "replacement_selections": ("sel-1",),
            },
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(GameRuleError):
                    rules.resolve_etb_each_kind_counter_adjust(
                        session.engine,
                        actor="A",
                        target=target.ref,
                        source_ref=source.ref,
                        reason="Quarry Hauler ETB",
                        **bad_kwargs,
                    )
                self.assertEqual(before, authoritative_state_hash(session.state))

        ctx = SimpleNamespace(actor="A", stack_label="Quarry Hauler ETB")
        prep = rules.prepare_etb_each_kind_counter_adjust(
            session.engine,
            {
                "op": rules.OPERATION,
                "schema_version": rules.VERSION,
                "target": target.ref,
                "source": source.ref,
            },
            ctx,
        )
        query = SimpleNamespace(active_seats=tuple(session.engine.active_seats))
        for bad_response in (
            {},
            {rules.CHOICE_FIELD: {"+1/+1": "add"}},
            {rules.CHOICE_FIELD: {"+1/+1": "add", "charge": "remove", "oil": "add"}},
            {rules.CHOICE_FIELD: {"+1/+1": "double", "charge": "remove"}},
        ):
            with self.subTest(bad_response=bad_response):
                with self.assertRaises(SemanticChoiceError):
                    rules.complete_etb_each_kind_counter_adjust(
                        session.engine,
                        SimpleNamespace(effect=prep.continuation_effect),
                        bad_response,
                        query,
                    )
        with self.assertRaises(SemanticChoiceError):
            rules.complete_etb_each_kind_counter_adjust(
                session.engine,
                SimpleNamespace(effect=prep.continuation_effect),
                {rules.CHOICE_FIELD: {"+1/+1": "add", "charge": "remove"}},
                SimpleNamespace(active_seats=("B", "C")),
            )

        rules.resolve_etb_each_kind_counter_adjust(
            session.engine,
            actor="A",
            target=target.ref,
            source_ref=source.ref,
            reason="Quarry Hauler ETB",
            choices={"+1/+1": "add", "charge": "remove"},
        )
        event = next(
            item
            for item in reversed(session.state.events)
            if item.code == rules.EVENT_CODE
        )
        serialized = json.dumps(event.details, sort_keys=True) + event.summary
        self.assertNotIn(PRIVACY_SENTINEL_CARD[0], serialized)
        self.assertNotIn(PRIVACY_SENTINEL_CARD[1], serialized)
        self.assertNotIn(secret.ref, serialized)

        for observer in ("A", "C"):
            pkt_text = json.dumps(packet_without_decision_capability(session.packet(observer, full=True)))
            self.assertNotIn(secret.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)


class EtbEachKindCounterAdjustE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from inherited_composition_fixture import InheritedNativeFixture
        from quorune.deck import DeckDefinition, DeckEntry

        cls._fixture = InheritedNativeFixture
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)
        cls.deck = DeckDefinition(
            "Wave 8A Quarry Hauler E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Forest", 20),
                DeckEntry("Plains", 10),
            ],
            ["Isamaru, Hound of Konda"],
        )

    def _add_or_skip(self, game, name: str, **kwargs) -> CardInstance:
        from inherited_composition_fixture import InheritedNativeFixture

        try:
            return InheritedNativeFixture.add(self, game.engine, name, **kwargs)
        except KeyError:
            self.skipTest(f"{name} is not present in compact fixture database")

    def test_e2e_catalog_action_quarry_hauler_choice_privacy_replay_and_rollback(self) -> None:
        from inherited_composition_fixture import InheritedNativeFixture

        self.register_fixture_cards_on_add = True
        game = InheritedNativeFixture.session(self, 820199)
        for idx in range(4):
            self._add_or_skip(game, "Forest", seat="A", ref=f"qh-e2e-f-{idx}")
        qh = self._add_or_skip(game, "Quarry Hauler", seat="A", zone="hand", ref="qh-e2e-hand-1")
        gideon = self._add_or_skip(game, RULING_EXAMPLE_CARD[0], seat="B", ref="qh-e2e-gideon-b")
        gideon.counters.update({"loyalty": 2, "-1/-1": 3})
        secret_b = self._add_or_skip(
            game, PRIVACY_SENTINEL_CARD[0], seat="B", zone="hand", ref="sentinel-qh-e2e-b-7e4a"
        )
        InheritedNativeFixture.prepare(self, game)

        # Real engine offer from packet["decision"]["ctx"]["legal"]["actions"].
        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = next(
            (a for a in legal if a.get("kind") == "cast" and a.get("card") == qh.ref),
            None,
        )
        self.assertIsNotNone(cast_offer, f"Expected cast offer for Quarry Hauler in {legal}")
        cast_res = game.act("pilot:A", {"action_id": cast_offer["id"]})
        self.assertTrue(cast_res.ok, cast_res.summary)

        # All 4 players get priority window before Quarry Hauler resolves.
        seen_priority: list[str] = []
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            principal = game.pending_principals()[0]
            seen_priority.append(principal)
            res = game.act(principal, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(["pilot:A", "pilot:B", "pilot:C", "pilot:D"], seen_priority)

        # ETB target selection: negative wrong target preserves authoritative hash.
        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.target", dec.kind)
        target_hash = authoritative_state_hash(game.state)
        bad_target = game.act("pilot:A", {"action_id": "choose", "targets": [secret_b.ref]})
        self.assertFalse(bad_target.ok)
        self.assertEqual(target_hash, authoritative_state_hash(game.state))
        bad_seat = game.act("pilot:B", {"action_id": "choose", "targets": [gideon.ref]})
        self.assertFalse(bad_seat.ok)
        self.assertEqual(target_hash, authoritative_state_hash(game.state))

        tgt_res = game.act("pilot:A", {"action_id": "choose", "targets": [gideon.ref]})
        self.assertTrue(tgt_res.ok, tgt_res.summary)

        # All 4 players get priority before the ETB trigger resolves.
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        # Real semantic.choice offered for each counter kind on Gideon.
        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        choice_ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(["-1/-1", "loyalty"], choice_ctx["counter_kinds"])
        schema = choice_ctx["legal_actions"][0]["choice_schema"]
        self.assertEqual("counter_kind_choices", schema["field"])
        self.assertEqual("object_map", schema["shape"])

        # Privacy check: B's hand sentinel never leaks to A, C, or D.
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        # Negative choice case: missing a counter kind fails closed without mutating hash.
        choice_hash = authoritative_state_hash(game.state)
        bad_choice = game.act(
            "pilot:A",
            {"action_id": "choose", "counter_kind_choices": {"loyalty": "add"}},
        )
        self.assertFalse(bad_choice.ok)
        self.assertEqual(choice_hash, authoritative_state_hash(game.state))

        # Positive choice: add loyalty, remove -1/-1.
        ok_choice = game.act(
            "pilot:A",
            {
                "action_id": "choose",
                "counter_kind_choices": {"loyalty": "add", "-1/-1": "remove"},
            },
        )
        self.assertTrue(ok_choice.ok, ok_choice.summary)
        self.assertEqual("battlefield", game.state.cards[qh.object_id].zone)
        self.assertEqual(
            {"loyalty": 3, "-1/-1": 2},
            dict(game.state.cards[gideon.object_id].counters),
        )

        # Replay(load=True) exact authoritative state hash match.
        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_e2e_catalog_action_dramatists_puppet_choice_privacy_replay_and_rollback(self) -> None:
        from inherited_composition_fixture import InheritedNativeFixture

        self.register_fixture_cards_on_add = True
        game = InheritedNativeFixture.session(self, 820200)
        for idx in range(4):
            self._add_or_skip(game, "Plains", seat="A", ref=f"dp-e2e-p-{idx}")
        puppet = self._add_or_skip(
            game, "Dramatist's Puppet", seat="A", zone="hand", ref="dp-e2e-hand-1"
        )
        target_perm = self._add_or_skip(
            game, "Grizzly Bears", seat="B", ref="dp-e2e-tgt-b"
        )
        target_perm.counters.update({"+1/+1": 2, "lore": 1})
        secret_b = self._add_or_skip(
            game, PRIVACY_SENTINEL_CARD[0], seat="B", zone="hand", ref="sentinel-dp-e2e-b-91f2"
        )
        InheritedNativeFixture.prepare(self, game)

        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = next(
            (a for a in legal if a.get("kind") == "cast" and a.get("card") == puppet.ref),
            None,
        )
        self.assertIsNotNone(cast_offer, f"Expected cast offer for Dramatist's Puppet in {legal}")
        cast_res = game.act("pilot:A", {"action_id": cast_offer["id"]})
        self.assertTrue(cast_res.ok, cast_res.summary)

        seen_priority: list[str] = []
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            principal = game.pending_principals()[0]
            seen_priority.append(principal)
            res = game.act(principal, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(["pilot:A", "pilot:B", "pilot:C", "pilot:D"], seen_priority)

        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.target", dec.kind)
        target_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "targets": [secret_b.ref]}).ok)
        self.assertEqual(target_hash, authoritative_state_hash(game.state))
        tgt_res = game.act("pilot:A", {"action_id": "choose", "targets": [target_perm.ref]})
        self.assertTrue(tgt_res.ok, tgt_res.summary)

        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            res = game.act(game.pending_principals()[0], {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)

        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        choice_ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        self.assertEqual(["+1/+1", "lore"], choice_ctx["counter_kinds"])

        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        choice_hash = authoritative_state_hash(game.state)
        self.assertFalse(
            game.act("pilot:A", {"action_id": "choose", "counter_kind_choices": {"+1/+1": "add"}}).ok
        )
        self.assertEqual(choice_hash, authoritative_state_hash(game.state))

        ok_choice = game.act(
            "pilot:A",
            {"action_id": "choose", "counter_kind_choices": {"+1/+1": "add", "lore": "remove"}},
        )
        self.assertTrue(ok_choice.ok, ok_choice.summary)
        self.assertEqual("battlefield", game.state.cards[puppet.object_id].zone)
        self.assertEqual({"+1/+1": 3}, dict(game.state.cards[target_perm.object_id].counters))

        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))


if __name__ == "__main__":
    unittest.main()
