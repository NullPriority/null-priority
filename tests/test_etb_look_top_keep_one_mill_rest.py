"""Focused tests for neutral ETB look-top-N, optional keep 1 on top, rest to graveyard."""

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
from quorune.compiler.etb_look_top_keep_one_mill_rest_templates import (
    etb_look_top_keep_one_mill_rest_body_template,
    etb_look_top_keep_one_mill_rest_template,
    etb_look_top_keep_one_mill_rest_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash
from quorune.rules import etb_look_top_keep_one_mill_rest as owner
from quorune.rules.capabilities import load_default_capability_registry

EXACT_ETB_LINE = (
    "When this creature enters, look at the top three cards of your library. "
    "You may put one of those cards back on top of your library. "
    "Put the rest into your graveyard."
)
EXACT_BODY = (
    "Look at the top three cards of your library. "
    "You may put one of those cards back on top of your library. "
    "Put the rest into your graveyard."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


class EtbLookTopKeepOneMillRestUnitTests(unittest.TestCase):
    def test_template_positive_and_generalization_etb_look_top_keep_one_mill_rest(self) -> None:
        compiled = etb_look_top_keep_one_mill_rest_template(EXACT_ETB_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn("fixed-library-selection", mechanics)
        expected_effect = owner.etb_look_top_keep_one_mill_rest_effect(
            look_count=3,
            controller="$controller",
        )
        self.assertEqual(effects, (expected_effect,))
        self.assertEqual(
            owner.etb_look_top_keep_one_mill_rest_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )
        # Reuses existing trusted capabilities only.
        self.assertEqual(
            owner.DEPENDENCIES,
            ("library.select.fixed_controller", "zone.change.destination_replacement"),
        )

        # Body helper matches with alternate wording / without trailing period.
        self.assertEqual(etb_look_top_keep_one_mill_rest_body_template(EXACT_BODY), compiled)
        self.assertEqual(
            etb_look_top_keep_one_mill_rest_body_template(
                "Look at the top three cards of your library. "
                "You may put one of them back on top of your library. "
                "Put the rest of the cards into your graveyard"
            ),
            compiled,
        )

        # Legacy "enters the battlefield" wording on self permanent.
        legacy_etb = EXACT_ETB_LINE.replace("enters,", "enters the battlefield,")
        self.assertEqual(etb_look_top_keep_one_mill_rest_template(legacy_etb, source_is_permanent=True), compiled)

        # Generalized top-N.
        top4 = etb_look_top_keep_one_mill_rest_body_template(
            "Look at the top four cards of your library. "
            "You may put one of those cards back on top of your library. "
            "Put the rest into your graveyard."
        )
        self.assertIsNotNone(top4)
        self.assertEqual(top4[1], (owner.etb_look_top_keep_one_mill_rest_effect(look_count=4),))

        # Trigger binding wrapper accepts battlefield permanent.enter(.self) self trigger only.
        for good_event in ("permanent.enter", "permanent.enter.self"):
            for good_variant in (None, "self", "source_enters"):
                good_binding = SimpleNamespace(
                    event=SimpleNamespace(value=good_event),
                    active_zone="battlefield",
                    variant=good_variant,
                )
                self.assertEqual(
                    etb_look_top_keep_one_mill_rest_trigger_template(good_binding, EXACT_BODY),
                    compiled,
                )

    def test_pinned_oracle_records_match_template_etb_look_top_keep_one_mill_rest(self) -> None:
        db = CardDatabase(_active_card_db_path())
        try:
            expected_cards = (
                ("656fc672-efa5-484a-b5e8-eac262331439", "Sage of Days", "{2}{U}", 3.0, "Creature \u2014 Human Wizard"),
                ("fde50a0d-9bc6-45f4-873e-3de81a513fac", "Gurmag Nightwatch", "{2/B}{2/G}{2/U}", 6.0, "Creature \u2014 Human Ranger"),
            )
            for oracle_id, name, mana_cost, mana_value, type_line in expected_cards:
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
                    self.assertEqual(record.oracle_text, EXACT_ETB_LINE)
                    compiled = etb_look_top_keep_one_mill_rest_template(
                        record.oracle_text,
                        source_is_permanent=True,
                    )
                    self.assertIsNotNone(compiled)
                    self.assertEqual(compiled[0], owner.TEMPLATE)
                    self.assertEqual(
                        compiled[1],
                        (owner.etb_look_top_keep_one_mill_rest_effect(look_count=3),),
                    )
        finally:
            db.close()

    def test_template_negative_wordings_etb_look_top_keep_one_mill_rest(self) -> None:
        # Non-permanent or unknown source_is_permanent fails closed.
        self.assertIsNone(etb_look_top_keep_one_mill_rest_template(EXACT_ETB_LINE, source_is_permanent=False))
        self.assertIsNone(etb_look_top_keep_one_mill_rest_template(EXACT_ETB_LINE, source_is_permanent=None))

        for bad_binding in (
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="graveyard", variant="self"),
            SimpleNamespace(event=SimpleNamespace(value="step.begin"), active_zone="battlefield", variant="self"),
            SimpleNamespace(event=SimpleNamespace(value="permanent.enter"), active_zone="battlefield", variant="other"),
            None,
        ):
            with self.subTest(bad_binding=bad_binding):
                self.assertIsNone(etb_look_top_keep_one_mill_rest_trigger_template(bad_binding, EXACT_BODY))

        bad_clauses = (
            "",
            "When another creature enters, look at the top three cards of your library. You may put one of those cards back on top of your library. Put the rest into your graveyard.",
            "When this creature enters, reveal the top three cards of your library. You may put one of those cards back on top of your library. Put the rest into your graveyard.",
            "When this creature enters, look at the top one card of your library. You may put one of those cards back on top of your library. Put the rest into your graveyard.",
            "When this creature enters, look at the top X cards of your library. You may put one of those cards back on top of your library. Put the rest into your graveyard.",
            "When this creature enters, look at the top three cards of your library. Put one of those cards back on top of your library. Put the rest into your graveyard.",
            "When this creature enters, look at the top three cards of your library. You may put two of those cards back on top of your library. Put the rest into your graveyard.",
            "When this creature enters, look at the top three cards of your library. You may put one of those cards back on top of your library. Exile the rest.",
            "When this creature enters, look at the top three cards of your library. You may put one of those cards back on top of your library. Put the rest on the bottom of your library.",
            "When this creature enters, look at the top three cards of your library. You may put one of those cards into your hand. Put the rest into your graveyard.",
            "When this creature enters, look at the top three cards of your library. You may put one of those cards back on top of your library. Put the rest into your graveyard, then draw a card.",
            "When this creature dies, look at the top three cards of your library. You may put one of those cards back on top of your library. Put the rest into your graveyard.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(etb_look_top_keep_one_mill_rest_template(bad, source_is_permanent=True))

    def test_program_and_spec_invariants_etb_look_top_keep_one_mill_rest(self) -> None:
        effect = owner.etb_look_top_keep_one_mill_rest_effect(look_count=3)
        base_program = {
            "event": "permanent.enter",
            "active_zone": "battlefield",
            "variant": "self",
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.etb_look_top_keep_one_mill_rest_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        self.assertTrue(owner.is_closed_etb_look_top_keep_one_mill_rest_program(SimpleNamespace(**base_program)))
        self.assertTrue(
            owner.is_closed_etb_look_top_keep_one_mill_rest_program(
                SimpleNamespace(**{**base_program, "event": "permanent.enter.self", "variant": None})
            )
        )

        for mutation in (
            {"event": "resolve", "active_zone": "stack", "variant": None},
            {"event": "step.begin"},
            {"active_zone": "graveyard"},
            {"variant": "other"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.etb_look_top_keep_one_mill_rest_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                self.assertFalse(
                    owner.is_closed_etb_look_top_keep_one_mill_rest_program(
                        SimpleNamespace(**{**base_program, **mutation})
                    )
                )
                with self.assertRaises(ValueError):
                    owner.etb_look_top_keep_one_mill_rest_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        for bad_spec in (
            {"controller": ""},
            {"look_count": 1},
            {"look_count": True},
            {"keep_count": 2},
            {"public_reveal": True},
            {"selected_destination": "hand"},
            {"remainder_destination": "exile"},
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(ValueError):
                    owner.EtbLookTopKeepOneMillRestSpec(**bad_spec)


class EtbLookTopKeepOneMillRestEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "ETB look top keep one mill rest",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _clear_library(self, game, seat: str) -> None:
        for oid in tuple(game.state.players[seat].zones["library"]):
            game.engine.move_card(oid, "exile", log=False, semantic_events=False)

    def _push_private_top(self, game, seat: str, name: str, ref: str):
        card = self.add(game.engine, name, seat=seat, zone="library", ref=ref)
        card.known_to = []
        card.revealed_to = []
        return card

    def test_keep_one_private_on_top_and_mill_rest_etb_look_top_keep_one_mill_rest(self) -> None:
        game = self.session(80506001)
        below = self._push_private_top(game, "A", "Plains", "sentinel-sage-below-8b2a")
        c3 = self._push_private_top(game, "A", "Island", "sentinel-sage-top3-8b2b")
        c2 = self._push_private_top(game, "A", "Grizzly Bears", "sentinel-sage-kept-8b2c")
        c1 = self._push_private_top(game, "A", "Forest", "sentinel-sage-top1-8b2d")

        self.checkpoint(game)
        cursor = len(game.state.events)
        effect = owner.etb_look_top_keep_one_mill_rest_effect(look_count=3)
        result = owner.resolve_etb_look_top_keep_one_mill_rest(
            game.engine,
            effect,
            actor="A",
            kept_ref=c2.ref,
        )

        self.assertEqual(result.looked_refs, (c1.ref, c2.ref, c3.ref))
        self.assertEqual(result.kept_ref, c2.ref)
        self.assertTrue(result.kept_on_top)
        self.assertEqual(result.graveyard_refs, (c1.ref, c3.ref))
        self.assertEqual(result.graveyard_destinations, ("graveyard", "graveyard"))
        self.assertFalse(result.short_library)

        lib_a = game.state.players["A"].zones["library"]
        self.assertEqual(lib_a[-1], c2.object_id)
        self.assertEqual(lib_a[-2], below.object_id)
        self.assertEqual(c2.zone, "library")
        self.assertEqual(c2.known_to, ["A"])
        self.assertEqual(c2.revealed_to, [])
        self.assertEqual(c1.zone, "graveyard")
        self.assertEqual(c3.zone, "graveyard")

        # Privacy: opponents must never see the kept top card or private look event.
        new_events = game.state.events[cursor:]
        selection_events = [ev for ev in new_events if ev.code == "library.selection"]
        self.assertEqual(len(selection_events), 1)
        self.assertEqual(set(selection_events[0].visibility), {"A", "analyst"})
        self.assertNotIn(c2.ref, json.dumps(selection_events[0].details))

        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            self.assertNotIn(c2.ref, pkt_text)
            self.assertNotIn(below.ref, pkt_text)

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_decline_keep_mills_all_three_etb_look_top_keep_one_mill_rest(self) -> None:
        game = self.session(80506002)
        below = self._push_private_top(game, "A", "Plains", "lib-below-decline")
        c3 = self._push_private_top(game, "A", "Island", "lib-decline-3")
        c2 = self._push_private_top(game, "A", "Grizzly Bears", "lib-decline-2")
        c1 = self._push_private_top(game, "A", "Forest", "lib-decline-1")

        self.checkpoint(game)
        effect = owner.etb_look_top_keep_one_mill_rest_effect(look_count=3)
        result = owner.resolve_etb_look_top_keep_one_mill_rest(
            game.engine,
            effect,
            actor="A",
            kept_ref=None,
        )

        self.assertEqual(result.looked_refs, (c1.ref, c2.ref, c3.ref))
        self.assertIsNone(result.kept_ref)
        self.assertFalse(result.kept_on_top)
        self.assertEqual(result.graveyard_refs, (c1.ref, c2.ref, c3.ref))
        self.assertEqual(result.graveyard_destinations, ("graveyard", "graveyard", "graveyard"))
        self.assertFalse(result.short_library)
        self.assertEqual(game.state.players["A"].zones["library"][-1], below.object_id)
        for card in (c1, c2, c3):
            self.assertEqual(card.zone, "graveyard")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_short_library_and_empty_library_etb_look_top_keep_one_mill_rest(self) -> None:
        game = self.session(80506003)
        self._clear_library(game, "A")
        effect = owner.etb_look_top_keep_one_mill_rest_effect(look_count=3)

        # Empty library is a clean no-op.
        self.checkpoint(game)
        empty = owner.resolve_etb_look_top_keep_one_mill_rest(
            game.engine,
            effect,
            actor="A",
            kept_ref=None,
        )
        self.assertTrue(empty.short_library)
        self.assertEqual(empty.looked_refs, ())
        self.assertIsNone(empty.kept_ref)
        self.assertEqual(empty.graveyard_refs, ())

        # Two-card short library keeps 1 on top and mills 1.
        s2 = self._push_private_top(game, "A", "Island", "short-2")
        s1 = self._push_private_top(game, "A", "Forest", "short-1")
        self.checkpoint(game)
        short = owner.resolve_etb_look_top_keep_one_mill_rest(
            game.engine,
            effect,
            actor="A",
            kept_ref=s1.ref,
        )
        self.assertTrue(short.short_library)
        self.assertEqual(short.looked_refs, (s1.ref, s2.ref))
        self.assertEqual(short.kept_ref, s1.ref)
        self.assertTrue(short.kept_on_top)
        self.assertEqual(short.graveyard_refs, (s2.ref,))
        self.assertEqual(s1.zone, "library")
        self.assertEqual(s2.zone, "graveyard")

    def test_replacement_redirects_milled_rest_etb_look_top_keep_one_mill_rest(self) -> None:
        game = self.session(80506004)
        try:
            self.add(game.engine, "Rest in Peace", seat="B", ref="rip-replacement")
        except KeyError:
            self.skipTest(f"Rest in Peace not present in {self.db_path.name}")
        c3 = self._push_private_top(game, "A", "Island", "rep-top-3")
        c2 = self._push_private_top(game, "A", "Grizzly Bears", "rep-top-2")
        c1 = self._push_private_top(game, "A", "Forest", "rep-top-1")

        self.checkpoint(game)
        effect = owner.etb_look_top_keep_one_mill_rest_effect(look_count=3)
        result = owner.resolve_etb_look_top_keep_one_mill_rest(
            game.engine,
            effect,
            actor="A",
            kept_ref=c1.ref,
        )

        self.assertTrue(result.kept_on_top)
        self.assertEqual(c1.zone, "library")
        self.assertEqual(result.graveyard_refs, (c2.ref, c3.ref))
        self.assertEqual(result.graveyard_destinations, ("exile", "exile"))
        self.assertEqual(c2.zone, "exile")
        self.assertEqual(c3.zone, "exile")

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_multiplayer_and_rollback_etb_look_top_keep_one_mill_rest(self) -> None:
        game = self.session(80506005)
        a_top = self._push_private_top(game, "A", "Plains", "mp-a-top")
        b3 = self._push_private_top(game, "B", "Island", "mp-b-3")
        b2 = self._push_private_top(game, "B", "Grizzly Bears", "mp-b-2")
        b1 = self._push_private_top(game, "B", "Forest", "mp-b-1")

        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.etb_look_top_keep_one_mill_rest_effect(look_count=3)

        # Invalid selection / wrong controller / inactive seat fail closed with preserved state hash.
        for actor, kept_ref, stack_item in (
            ("B", a_top.ref, None),
            ("B", b1.ref, SimpleNamespace(controller="A")),
            ("Z", b1.ref, None),
        ):
            with self.subTest(actor=actor, kept_ref=kept_ref):
                with self.assertRaises(GameRuleError):
                    owner.resolve_etb_look_top_keep_one_mill_rest(
                        game.engine,
                        effect,
                        actor=actor,
                        kept_ref=kept_ref,
                        stack_item=stack_item,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Seat B resolves its own top 3 without touching Seat A's library.
        result = owner.resolve_etb_look_top_keep_one_mill_rest(
            game.engine,
            effect,
            actor="B",
            kept_ref=b3.ref,
        )
        self.assertEqual(result.kept_ref, b3.ref)
        self.assertEqual(b3.zone, "library")
        self.assertEqual(b3.known_to, ["B"])
        self.assertEqual(b3.revealed_to, [])
        self.assertEqual(b1.zone, "graveyard")
        self.assertEqual(b2.zone, "graveyard")
        self.assertEqual(a_top.zone, "library")
        self.assertNotIn(b3.ref, json.dumps(packet_without_decision_capability(game.packet("pilot:A", full=True))))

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

    def _assert_refs_hidden_from_non_actors(self, game, secret_refs: tuple[str, ...]) -> None:
        for principal in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
            pkt_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for ref in secret_refs:
                self.assertNotIn(ref, pkt_text, f"Leaked {ref!r} to {principal}")

    def test_e2e_catalog_action_keep_one_privacy_and_rollback_etb_look_top_keep_one_mill_rest(self) -> None:
        cases = (
            ("Sage of Days", ("Island", "Plains", "Plains"), 80506101, False, "sage"),
            ("Gurmag Nightwatch", ("Swamp", "Forest", "Island", "Plains", "Plains", "Plains"), 80506102, True, "gurmag"),
        )
        for card_name, lands, seed, pick_hybrid_option, tag in cases:
            with self.subTest(card=card_name):
                game = self.session(seed)
                for idx, land in enumerate(lands):
                    self.add(game.engine, land, seat="A", ref=f"e2e-land-{tag}-{idx}")
                below = self._push_private_top(game, "A", "Plains", f"sentinel-below-{tag}-8b2a")
                c3 = self._push_private_top(game, "A", "Island", f"sentinel-top3-{tag}-8b2b")
                c2 = self._push_private_top(game, "A", "Grizzly Bears", f"sentinel-kept-{tag}-8b2c")
                c1 = self._push_private_top(game, "A", "Forest", f"sentinel-top1-{tag}-8b2d")
                creature = self._add_or_skip(game, card_name, seat="A", zone="hand", ref=f"e2e-cast-{tag}")
                self.prepare(game)

                cast_action = self._find_cast_action(game, "A", creature.ref)
                cast_payload = {
                    "a": cast_action["action"],
                    "card": cast_action["card"],
                    "auto_pay": True,
                }
                if pick_hybrid_option:
                    cost_opts = cast_action.get("cost_options") or []
                    chosen_opt = next(
                        (opt["id"] for opt in cost_opts if (opt.get("requirements") or {}).get("GENERIC", 0) == 0),
                        None,
                    )
                    self.assertIsNotNone(chosen_opt, f"Expected zero-generic hybrid cost option in {cost_opts!r}")
                    cast_payload["cost_option"] = chosen_opt

                cast_res = game.act("pilot:A", cast_payload)
                self.assertTrue(cast_res.ok, cast_res.summary)

                principal, decision = self._pass_priority_until_non_priority(game)
                self.assertEqual(principal, "pilot:A")
                self.assertEqual(decision["kind"], "semantic.choice")
                self.assertEqual(decision["ctx"]["operation"], "etb_look_top_keep_one_mill_rest")
                choice_schema = decision["legal_actions"][0]["choice_schema"]
                self.assertEqual(choice_schema["field"], "kept_ref")
                self.assertEqual(choice_schema["legal_values"], [c1.ref, c2.ref, c3.ref])
                self.assertTrue(choice_schema["optional"])

                # Privacy: while ScalarChoice is pending, non-actor packets must NEVER leak top_refs or below.ref.
                self._assert_refs_hidden_from_non_actors(game, (c1.ref, c2.ref, c3.ref, below.ref))

                # Negative rollback: wrong actor and out-of-range kept_ref fail closed with hash preserved.
                before_choice_hash = authoritative_state_hash(game.state)
                for bad_principal, bad_payload in (
                    ("pilot:B", {"a": "choose", "kept_ref": c2.ref}),
                    ("pilot:A", {"a": "choose", "kept_ref": below.ref}),
                ):
                    with self.subTest(bad_principal=bad_principal, bad_payload=bad_payload):
                        bad_res = game.act(bad_principal, bad_payload)
                        self.assertFalse(bad_res.ok)
                        self.assertEqual(authoritative_state_hash(game.state), before_choice_hash)

                choose_res = game.act("pilot:A", {"a": "choose", "kept_ref": c2.ref})
                self.assertTrue(choose_res.ok, choose_res.summary)

                # Re-read from game.state.cards after negative rollback restored a snapshot.
                kept_card = game.state.cards[c2.object_id]
                below_card = game.state.cards[below.object_id]
                top1_card = game.state.cards[c1.object_id]
                top3_card = game.state.cards[c3.object_id]
                lib_a = game.state.players["A"].zones["library"]
                self.assertEqual(lib_a[-1], c2.object_id)
                self.assertEqual(lib_a[-2], below.object_id)
                self.assertEqual(kept_card.zone, "library")
                self.assertEqual(below_card.zone, "library")
                self.assertEqual(kept_card.known_to, ["A"])
                self.assertEqual(kept_card.revealed_to, [])
                self.assertEqual(top1_card.zone, "graveyard")
                self.assertEqual(top3_card.zone, "graveyard")
                self.assertEqual(game.state.cards[creature.object_id].zone, "battlefield")

                # Privacy: kept top card and card below remain hidden after resolution.
                self._assert_refs_hidden_from_non_actors(game, (c2.ref, below.ref))

                self.checkpoint(game)
                expected_hash = authoritative_state_hash(game.state)
                replayed = self.replay(game, load=True)
                self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)

    def test_e2e_catalog_action_decline_mills_all_three_etb_look_top_keep_one_mill_rest(self) -> None:
        game = self.session(80506103)
        for idx, land in enumerate(("Island", "Plains", "Plains")):
            self.add(game.engine, land, seat="A", ref=f"e2e-dec-land-{idx}")
        below = self._push_private_top(game, "A", "Plains", "sentinel-dec-below-8b2a")
        c3 = self._push_private_top(game, "A", "Island", "sentinel-dec-top3-8b2b")
        c2 = self._push_private_top(game, "A", "Grizzly Bears", "sentinel-dec-top2-8b2c")
        c1 = self._push_private_top(game, "A", "Forest", "sentinel-dec-top1-8b2d")
        creature = self._add_or_skip(game, "Sage of Days", seat="A", zone="hand", ref="e2e-dec-sage")
        self.prepare(game)

        cast_action = self._find_cast_action(game, "A", creature.ref)
        cast_res = game.act(
            "pilot:A",
            {"a": cast_action["action"], "card": cast_action["card"], "auto_pay": True},
        )
        self.assertTrue(cast_res.ok, cast_res.summary)

        principal, decision = self._pass_priority_until_non_priority(game)
        self.assertEqual(principal, "pilot:A")
        self.assertEqual(decision["kind"], "semantic.choice")
        self._assert_refs_hidden_from_non_actors(game, (c1.ref, c2.ref, c3.ref, below.ref))

        decline_res = game.act("pilot:A", {"a": "choose", "kept_ref": None})
        self.assertTrue(decline_res.ok, decline_res.summary)
        self.assertEqual(game.state.players["A"].zones["library"][-1], below.object_id)
        for card in (c1, c2, c3):
            self.assertEqual(game.state.cards[card.object_id].zone, "graveyard")
        self._assert_refs_hidden_from_non_actors(game, (below.ref,))

        self.checkpoint(game)
        expected_hash = authoritative_state_hash(game.state)
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), expected_hash)


if __name__ == "__main__":
    unittest.main()
