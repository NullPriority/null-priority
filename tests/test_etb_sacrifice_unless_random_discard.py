"""Focused tests for neutral ETB sacrifice-unless-random-discard triggers.

Covers Minotaur Explorer (22374ec2-61b3-46eb-82ed-93bbb42403c4),
Pillaging Horde (ad07cb55-cc4f-40be-b16a-bd3d3ca94249), and
Balduvian Horde (fd2a94d3-901d-4b46-aa9b-a30ed6dea6bd).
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
from quorune.compiler.etb_sacrifice_unless_random_discard_templates import (
    etb_sacrifice_unless_random_discard_body_template,
    etb_sacrifice_unless_random_discard_template,
    etb_sacrifice_unless_random_discard_trigger_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import CardInstance, GameConfig
from quorune.random_discard import RANDOM_DISCARD_CAPABILITY, RANDOM_DISCARD_MECHANIC
from quorune.record import authoritative_state_hash
from quorune.rules import etb_sacrifice_unless_random_discard as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.session import CommanderSession


TARGET_ORACLE_IDS = (
    ("Minotaur Explorer", "22374ec2-61b3-46eb-82ed-93bbb42403c4"),
    ("Pillaging Horde", "ad07cb55-cc4f-40be-b16a-bd3d3ca94249"),
    ("Balduvian Horde", "fd2a94d3-901d-4b46-aa9b-a30ed6dea6bd"),
)
PRIVACY_SENTINEL_CARD = ("Doubling Season", "01546b7d-a233-4176-8843-d732074dc5b6")
EXACT_ENTRY_LINE = "When this creature enters, sacrifice it unless you discard a card at random."
EXACT_BODY = "sacrifice it unless you discard a card at random."


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class EtbSacrificeUnlessRandomDiscardUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_reused_capabilities_etb_sacrifice_unless_random_discard(self) -> None:
        compiled = etb_sacrifice_unless_random_discard_template(EXACT_ENTRY_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        assert compiled is not None
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn(RANDOM_DISCARD_MECHANIC, mechanics)
        self.assertEqual(
            effects,
            (owner.etb_sacrifice_unless_random_discard_effect(controller="$controller", discard_count=1),),
        )
        deps = owner.etb_sacrifice_unless_random_discard_node_capabilities(effects, target_schema)
        self.assertEqual(deps, owner.DEPENDENCIES)
        self.assertIn(RANDOM_DISCARD_CAPABILITY, deps)
        self.assertIn("permanent.sacrifice.fixed_source", deps)
        self.assertIn("choice.affected_player.fixed_sacrifice", deps)
        for cap_id in deps:
            self.assertIsNotNone(self.registry.capability(cap_id))

        for count_word, noun, expected in (
            ("a", "card", 1),
            ("one", "card", 1),
            ("1", "card", 1),
            ("two", "cards", 2),
            ("three", "cards", 3),
            ("four", "cards", 4),
            ("4", "cards", 4),
        ):
            with self.subTest(count_word=count_word, noun=noun):
                body = f"sacrifice it unless you discard {count_word} {noun} at random."
                res = etb_sacrifice_unless_random_discard_body_template(body, source_is_permanent=True)
                self.assertIsNotNone(res)
                assert res is not None
                self.assertEqual(
                    res[1],
                    (owner.etb_sacrifice_unless_random_discard_effect(controller="$controller", discard_count=expected),),
                )

        valid_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            event_condition=None,
        )
        self.assertIsNotNone(etb_sacrifice_unless_random_discard_trigger_template(valid_binding, EXACT_BODY))

    def test_target_oracle_texts_compile_etb_sacrifice_unless_random_discard(self) -> None:
        for card_name, oracle_id in TARGET_ORACLE_IDS:
            with self.subTest(card=card_name, oracle_id=oracle_id):
                try:
                    record = self.db.by_oracle_id(oracle_id)
                except KeyError:
                    self.skipTest(f"{card_name} is not present in compact fixture database")
                self.assertEqual(card_name, record.name)
                oracle_text = str(record.oracle_text or "")
                self.assertEqual(EXACT_ENTRY_LINE, oracle_text.strip())
                compiled = etb_sacrifice_unless_random_discard_template(
                    oracle_text.strip(),
                    source_is_permanent=True,
                )
                self.assertIsNotNone(compiled)
                assert compiled is not None
                program = SimpleNamespace(
                    event="permanent.enter.self",
                    active_zone="battlefield",
                    target_schema=compiled[2],
                    cost_schema=None,
                    trigger_limit=None,
                    event_condition=None,
                    handlers=(),
                    effects=compiled[1],
                    coverage=compiled[3],
                )
                self.assertEqual(
                    owner.DEPENDENCIES,
                    owner.etb_sacrifice_unless_random_discard_runtime_dependencies(program),
                )

    def test_negative_wordings_and_fail_closed_shapes_etb_sacrifice_unless_random_discard(self) -> None:
        self.assertIsNone(etb_sacrifice_unless_random_discard_template(EXACT_ENTRY_LINE, source_is_permanent=False))
        self.assertIsNone(etb_sacrifice_unless_random_discard_template(EXACT_ENTRY_LINE, source_is_permanent=None))
        self.assertIsNone(etb_sacrifice_unless_random_discard_body_template(EXACT_BODY, source_is_permanent=False))

        nearby_invalid = (
            "sacrifice it unless you discard a card.",
            "sacrifice it unless you discard two card at random.",
            "sacrifice it unless you discard a cards at random.",
            "sacrifice it unless you discard five cards at random.",
            "sacrifice it unless you discard 0 cards at random.",
            "sacrifice it unless you discard X cards at random.",
            "sacrifice it unless each player discards a card at random.",
            "exile it unless you discard a card at random.",
            "destroy it unless you discard a card at random.",
            "you may sacrifice it unless you discard a card at random.",
            "sacrifice it unless you discard a card at random, then draw a card.",
            "sacrifice it unless you pay {2}.",
            "When this creature attacks, sacrifice it unless you discard a card at random.",
        )
        for text in nearby_invalid:
            with self.subTest(text=text):
                self.assertIsNone(etb_sacrifice_unless_random_discard_body_template(text, source_is_permanent=True))
                self.assertIsNone(etb_sacrifice_unless_random_discard_template(text, source_is_permanent=True))

        wrong_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.other"),
            active_zone="battlefield",
            event_condition=None,
        )
        self.assertIsNone(etb_sacrifice_unless_random_discard_trigger_template(wrong_binding, EXACT_BODY))

        cond_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            event_condition="always",
        )
        self.assertIsNone(etb_sacrifice_unless_random_discard_trigger_template(cond_binding, EXACT_BODY))

        for bad_effect in (
            {"op": owner.OPERATION, owner.FIELD: 2, owner.SPEC_FIELD: {"controller": "$controller", "discard_count": 1}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "discard_count": 0}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "discard_count": 5}},
            {"op": owner.OPERATION, owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "discard_count": 1, "extra": True}},
            {"op": "other_op", owner.FIELD: 1, owner.SPEC_FIELD: {"controller": "$controller", "discard_count": 1}},
        ):
            with self.subTest(bad_effect=bad_effect):
                self.assertEqual(owner.etb_sacrifice_unless_random_discard_node_capabilities((bad_effect,), None), ())

        valid_effect = owner.etb_sacrifice_unless_random_discard_effect(controller="$controller", discard_count=1)
        self.assertEqual(owner.etb_sacrifice_unless_random_discard_node_capabilities((valid_effect,), {"count": 1}), ())


class EtbSacrificeUnlessRandomDiscardRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)
        cls.deck = DeckDefinition(
            "Real Printed Red Horde Deck",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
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

    def _clear_hand(self, session: CommanderSession, seat: str) -> None:
        player = session.state.players[seat]
        hand_ids = list(player.zones["hand"])
        player.zones["hand"].clear()
        for oid in hand_ids:
            session.state.cards[oid].zone = "library"
            player.zones["library"].append(oid)

    def test_choose_random_discard_keeps_permanent_and_privacy_etb_sacrifice_unless_random_discard(self) -> None:
        session = self._new_session(81201001)
        self._clear_hand(session, "A")
        entering = self._add(session, "Minotaur Explorer", seat="A", ref="minotaur-a")
        hand_a1 = self._add(session, "Mountain", seat="A", ref="hand-a-1", zone="hand")
        hand_a2 = self._add(session, "Forest", seat="A", ref="hand-a-2", zone="hand")
        secret_b = self._add(session, PRIVACY_SENTINEL_CARD[0], seat="B", ref="secret-sentinel-b", zone="hand")
        opp_perm = self._add(session, "Pillaging Horde", seat="C", ref="opp-horde-c", zone="battlefield")

        effect = owner.etb_sacrifice_unless_random_discard_effect(controller="$controller", discard_count=1)
        fake_query = SimpleNamespace(
            objects=lambda *, zones=(), owner=None: (hand_a1, hand_a2) if zones == ("hand",) and owner == "A" else (),
            active_seats=tuple(session.engine.active_seats),
        )
        fake_context = SimpleNamespace(
            actor="A",
            query=fake_query,
            stack_ref="S-1",
            stack_label="Minotaur Explorer ETB",
            source=SimpleNamespace(object_id=entering.object_id, logical_object_id=entering.logical_object_id),
        )
        prep = owner.prepare_etb_sacrifice_unless_random_discard(effect, fake_context)
        self.assertIsNotNone(prep.request)
        self.assertIsNone(prep.auto_continue)
        prep_text = json.dumps({
            "prompt": prep.request.prompt,
            "public_context": dict(prep.request.public_context),
        })
        self.assertNotIn(hand_a1.ref, prep_text)
        self.assertNotIn(hand_a2.ref, prep_text)
        self.assertNotIn(secret_b.ref, prep_text)
        self.assertNotIn(PRIVACY_SENTINEL_CARD[0], prep_text)
        self.assertNotIn(PRIVACY_SENTINEL_CARD[1], prep_text)

        for opp in ("B", "C"):
            pkt_text = json.dumps(packet_without_decision_capability(session.packet(opp, full=True)))
            self.assertNotIn(hand_a1.ref, pkt_text)
            self.assertNotIn(hand_a2.ref, pkt_text)
        for observer in ("A", "C"):
            pkt_text = json.dumps(packet_without_decision_capability(session.packet(observer, full=True)))
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        completion = owner.complete_etb_sacrifice_unless_random_discard(
            SimpleNamespace(effect=prep.continuation_effect),
            {"choose_discard": True},
            fake_query,
        )
        (intent,) = completion.intents
        self.assertEqual(intent.operation, owner.OPERATION)

        result = owner.resolve_etb_sacrifice_unless_random_discard(
            session.engine,
            effect,
            actor=intent.actor,
            choose_discard=intent.effect["choose_discard"],
            source_object_id=intent.effect["source_object_id"],
            source_logical_object_id=intent.effect["source_logical_object_id"],
            randomization_key="test:etb-rand-discard:1",
            reason=intent.reason,
        )
        self.assertTrue(result.chose_discard)
        self.assertEqual(result.discarded_count, 1)
        self.assertFalse(result.sacrificed)
        self.assertIsNone(result.sacrificed_ref)
        self.assertFalse(result.source_already_left)
        self.assertFalse(result.empty_hand)

        self.assertEqual(session.state.cards[entering.object_id].zone, "battlefield")
        remaining_hand = [c.ref for c in session.state.cards.values() if c.zone == "hand" and c.owner == "A"]
        graveyard_a = [c.ref for c in session.state.cards.values() if c.zone == "graveyard" and c.owner == "A"]
        self.assertEqual(len(remaining_hand), 1)
        self.assertEqual(graveyard_a, list(result.discarded_refs))
        self.assertEqual(session.state.cards[secret_b.object_id].zone, "hand")
        self.assertEqual(session.state.cards[opp_perm.object_id].zone, "battlefield")

        with tempfile.TemporaryDirectory() as save_dir:
            session.save(save_dir)
            reloaded = CommanderSession.load(self.db, save_dir)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )

    def test_decline_or_empty_hand_sacrifices_source_etb_sacrifice_unless_random_discard(self) -> None:
        session = self._new_session(81201002)
        entering = self._add(session, "Pillaging Horde", seat="A", ref="pillaging-decline")
        hand_a = self._add(session, "Mountain", seat="A", ref="hand-decline", zone="hand")
        effect = owner.etb_sacrifice_unless_random_discard_effect(controller="$controller", discard_count=1)

        result = owner.resolve_etb_sacrifice_unless_random_discard(
            session.engine,
            effect,
            actor="A",
            choose_discard=False,
            source_card=entering,
            reason="Pillaging Horde ETB decline",
        )
        self.assertFalse(result.chose_discard)
        self.assertEqual(result.discarded_count, 0)
        self.assertTrue(result.sacrificed)
        self.assertEqual(result.sacrificed_ref, entering.ref)
        self.assertEqual(session.state.cards[entering.object_id].zone, "graveyard")
        self.assertEqual(session.state.cards[hand_a.object_id].zone, "hand")

        session_empty = self._new_session(81201003)
        self._clear_hand(session_empty, "A")
        entering_empty = self._add(session_empty, "Balduvian Horde", seat="A", ref="balduvian-empty")
        before_hash = authoritative_state_hash(session_empty.state)
        with self.assertRaises(GameRuleError):
            owner.resolve_etb_sacrifice_unless_random_discard(
                session_empty.engine,
                effect,
                actor="A",
                choose_discard=True,
                source_card=entering_empty,
                reason="Balduvian Horde empty illegal",
            )
        self.assertEqual(authoritative_state_hash(session_empty.state), before_hash)

        empty_query = SimpleNamespace(objects=lambda *, zones=(), owner=None: (), active_seats=tuple(session_empty.engine.active_seats))
        empty_context = SimpleNamespace(
            actor="A",
            query=empty_query,
            stack_ref="S-2",
            stack_label="Balduvian Horde ETB",
            source=SimpleNamespace(object_id=entering_empty.object_id, logical_object_id=entering_empty.logical_object_id),
        )
        auto_prep = owner.prepare_etb_sacrifice_unless_random_discard(effect, empty_context)
        self.assertIsNone(auto_prep.request)
        self.assertIsNotNone(auto_prep.auto_continue)
        (auto_intent,) = auto_prep.preparation_intents
        self.assertFalse(auto_intent.effect["choose_discard"])
        self.assertEqual(auto_intent.operation, owner.OPERATION)

        empty_res = owner.resolve_etb_sacrifice_unless_random_discard(
            session_empty.engine,
            effect,
            actor="A",
            choose_discard=auto_intent.effect["choose_discard"],
            source_object_id=auto_intent.effect["source_object_id"],
            source_logical_object_id=auto_intent.effect["source_logical_object_id"],
            reason=auto_intent.reason,
        )
        self.assertTrue(empty_res.empty_hand)
        self.assertTrue(empty_res.sacrificed)
        self.assertEqual(session_empty.state.cards[entering_empty.object_id].zone, "graveyard")

    def test_balduvian_horde_lost_control_ruling_and_invalid_responses_etb_sacrifice_unless_random_discard(self) -> None:
        session = self._new_session(81201004)
        entering = self._add(session, "Balduvian Horde", seat="A", ref="balduvian-stolen")
        hand_a = self._add(session, "Mountain", seat="A", ref="hand-stolen-a", zone="hand")
        effect = owner.etb_sacrifice_unless_random_discard_effect(controller="$controller", discard_count=1)
        # Official 2004-10-04 Balduvian Horde ruling:
        # player may choose not to discard even if they no longer control it on resolution.
        session.state.players["A"].zones["battlefield"].remove(entering.object_id)
        session.state.players["B"].zones["battlefield"].append(entering.object_id)
        entering.controller = "B"
        stack_item = SimpleNamespace(controller="A", ref="S-balduvian")

        res_decline = owner.resolve_etb_sacrifice_unless_random_discard(
            session.engine,
            effect,
            actor="A",
            choose_discard=False,
            source_card=entering,
            stack_item=stack_item,
            reason="Balduvian Horde ETB lost control",
        )
        self.assertTrue(res_decline.source_already_left)
        self.assertFalse(res_decline.sacrificed)
        self.assertEqual(session.state.cards[entering.object_id].zone, "battlefield")
        self.assertEqual(session.state.cards[entering.object_id].controller, "B")
        self.assertEqual(session.state.cards[hand_a.object_id].zone, "hand")

        prior_oid = entering.object_id
        prior_lid = entering.logical_object_id
        before_hash = authoritative_state_hash(session.state)
        with self.assertRaises(GameRuleError):
            owner.resolve_etb_sacrifice_unless_random_discard(
                session.engine,
                effect,
                actor="Z",
                choose_discard=False,
                source_object_id=prior_oid,
                source_logical_object_id=prior_lid,
            )
        self.assertEqual(authoritative_state_hash(session.state), before_hash)

        with self.assertRaises(GameRuleError):
            owner.resolve_etb_sacrifice_unless_random_discard(
                session.engine,
                effect,
                actor="B",
                choose_discard=False,
                source_card=entering,
                stack_item=stack_item,
            )
        self.assertEqual(authoritative_state_hash(session.state), before_hash)

        fake_query = SimpleNamespace(
            objects=lambda *, zones=(), owner=None: (hand_a,),
            active_seats=tuple(session.engine.active_seats),
        )
        bad_cont = SimpleNamespace(
            effect={
                **effect,
                "_choice_actor": "A",
                "_stack_label": "Balduvian Horde ETB",
                "_source_object_id": prior_oid,
                "_source_logical_object_id": prior_lid,
            }
        )
        with self.assertRaises(SemanticChoiceError):
            owner.complete_etb_sacrifice_unless_random_discard(bad_cont, {"choose_discard": "yes"}, fake_query)

        with tempfile.TemporaryDirectory() as save_dir:
            session.save(save_dir)
            reloaded = CommanderSession.load(self.db, save_dir)
            self.assertEqual(
                authoritative_state_hash(session.state),
                authoritative_state_hash(reloaded.state),
            )


class EtbSacrificeUnlessRandomDiscardE2ETests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)
        cls.deck = DeckDefinition(
            "Wave 8A Random Discard Horde E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 20),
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

    def _cast_to_etb_choice(self, seed: int, card_name: str, mana_count: int):
        from inherited_composition_fixture import InheritedNativeFixture

        self.register_fixture_cards_on_add = True
        game = InheritedNativeFixture.session(self, seed)
        for idx in range(mana_count):
            self._add_or_skip(game, "Mountain", seat="A", ref=f"rd-e2e-m-{seed}-{idx}")
        horde = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"rd-e2e-horde-{seed}")
        secret_b = self._add_or_skip(
            game, PRIVACY_SENTINEL_CARD[0], seat="B", zone="hand", ref=f"sentinel-rd-e2e-b-{seed}"
        )
        InheritedNativeFixture.prepare(self, game)

        legal = game.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        cast_offer = next(
            (a for a in legal if a.get("kind") == "cast" and a.get("card") == horde.ref),
            None,
        )
        self.assertIsNotNone(cast_offer, f"Expected cast offer for {card_name} in {legal}")
        cast_res = game.act("pilot:A", {"action_id": cast_offer["id"]})
        self.assertTrue(cast_res.ok, cast_res.summary)

        # Spell priority window across all 4 players, then ETB trigger priority window.
        spell_priority: list[str] = []
        for _ in range(8):
            dec = game.state.pending_decision
            if dec is None or dec.kind != "priority":
                break
            principal = game.pending_principals()[0]
            if not spell_priority or len(spell_priority) < 4:
                spell_priority.append(principal)
            res = game.act(principal, {"action_id": "pass"})
            self.assertTrue(res.ok, res.summary)
        self.assertEqual(["pilot:A", "pilot:B", "pilot:C", "pilot:D"], spell_priority)

        dec = game.state.pending_decision
        self.assertIsNotNone(dec)
        self.assertEqual("semantic.choice", dec.kind)
        return game, horde, secret_b

    def test_e2e_catalog_action_minotaur_explorer_discard_keeps_permanent_and_privacy(self) -> None:
        from inherited_composition_fixture import InheritedNativeFixture

        game, horde, secret_b = self._cast_to_etb_choice(81209001, "Minotaur Explorer", 2)
        hand_before_refs = {
            game.state.cards[oid].ref for oid in game.state.players["A"].zones["hand"]
        }
        gy_before_count = len(game.state.players["A"].zones["graveyard"])
        self.assertGreaterEqual(len(hand_before_refs), 1)

        # Privacy check: neither A's hand refs nor B's sentinel leak in opponent packets or prompt.
        choice_ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        ctx_text = json.dumps(choice_ctx, sort_keys=True)
        for href in hand_before_refs:
            self.assertNotIn(href, ctx_text)
        for opp in ("pilot:B", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(opp, full=True))
            )
            for href in hand_before_refs:
                self.assertNotIn(href, pkt_text)
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        # Negative cases: wrong seat and malformed choice fail closed with unchanged hash.
        choice_hash = authoritative_state_hash(game.state)
        for principal, bad_payload in (
            ("pilot:B", {"action_id": "choose", "choose_discard": False}),
            ("pilot:A", {"action_id": "choose", "choose_discard": "yes"}),
        ):
            bad_res = game.act(principal, bad_payload)
            self.assertFalse(bad_res.ok, f"Expected rejection for {(principal, bad_payload)}")
            self.assertEqual(choice_hash, authoritative_state_hash(game.state))

        # Positive choice: discard 1 card at random -> keep Minotaur Explorer.
        ok_res = game.act("pilot:A", {"action_id": "choose", "choose_discard": True})
        self.assertTrue(ok_res.ok, ok_res.summary)
        self.assertEqual("battlefield", game.state.cards[horde.object_id].zone)
        self.assertEqual(len(hand_before_refs) - 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(gy_before_count + 1, len(game.state.players["A"].zones["graveyard"]))

        # Replay(load=True) exact authoritative state hash match.
        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_e2e_catalog_action_pillaging_horde_decline_sacrifices_source(self) -> None:
        from inherited_composition_fixture import InheritedNativeFixture

        game, horde, secret_b = self._cast_to_etb_choice(81209002, "Pillaging Horde", 4)
        hand_before = len(game.state.players["A"].zones["hand"])

        ok_res = game.act("pilot:A", {"action_id": "choose", "choose_discard": False})
        self.assertTrue(ok_res.ok, ok_res.summary)
        self.assertEqual("graveyard", game.state.cards[horde.object_id].zone)
        self.assertEqual(hand_before, len(game.state.players["A"].zones["hand"]))
        self.assertEqual("hand", game.state.cards[secret_b.object_id].zone)

        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))

    def test_e2e_catalog_action_balduvian_horde_discard_keeps_permanent_and_privacy(self) -> None:
        from inherited_composition_fixture import InheritedNativeFixture

        game, horde, secret_b = self._cast_to_etb_choice(81209003, "Balduvian Horde", 4)
        hand_before_refs = {
            game.state.cards[oid].ref for oid in game.state.players["A"].zones["hand"]
        }
        gy_before_count = len(game.state.players["A"].zones["graveyard"])
        self.assertGreaterEqual(len(hand_before_refs), 1)

        choice_ctx = game.packet("pilot:A", full=True)["decision"]["ctx"]
        ctx_text = json.dumps(choice_ctx, sort_keys=True)
        for href in hand_before_refs:
            self.assertNotIn(href, ctx_text)
        for observer in ("pilot:A", "pilot:C", "pilot:D"):
            pkt_text = json.dumps(
                packet_without_decision_capability(game.packet(observer, full=True))
            )
            self.assertNotIn(secret_b.ref, pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[0], pkt_text)
            self.assertNotIn(PRIVACY_SENTINEL_CARD[1], pkt_text)

        choice_hash = authoritative_state_hash(game.state)
        self.assertFalse(game.act("pilot:B", {"action_id": "choose", "choose_discard": False}).ok)
        self.assertEqual(choice_hash, authoritative_state_hash(game.state))
        self.assertFalse(game.act("pilot:A", {"action_id": "choose", "choose_discard": "no"}).ok)
        self.assertEqual(choice_hash, authoritative_state_hash(game.state))

        ok_res = game.act("pilot:A", {"action_id": "choose", "choose_discard": True})
        self.assertTrue(ok_res.ok, ok_res.summary)
        self.assertEqual("battlefield", game.state.cards[horde.object_id].zone)
        self.assertEqual(len(hand_before_refs) - 1, len(game.state.players["A"].zones["hand"]))
        self.assertEqual(gy_before_count + 1, len(game.state.players["A"].zones["graveyard"]))

        InheritedNativeFixture.checkpoint(self, game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = InheritedNativeFixture.replay(self, game, load=True)
        self.assertEqual(expected_hash, authoritative_state_hash(replayed.state))


if __name__ == "__main__":
    unittest.main()
