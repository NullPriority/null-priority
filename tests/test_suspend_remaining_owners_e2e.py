"""Contract and E2E catalog-action tests for the two remaining Suspend owners.

Covers two Commander-legal cards with zero new capabilities (reusing strictly
existing trusted capabilities across ``traditional``, ``commander_duel``, and
``commander_review``):
1. ``Gandalf of the Secret Fire`` (``cbad35cd-9026-43ea-8333-94f3b34459e3``)
   via ``quorune.rules.opponent_turn_spell_suspend``:
   - Whenever you cast an instant or sorcery spell from your hand during an
     opponent's turn, exile that card with three time counters on it instead of
     putting it into your graveyard as it resolves. Then if the exiled card
     doesn't have suspend, it gains suspend.
2. ``The Face of Boe`` (``acef7666-53b1-43c5-8107-236bea22a8b3``)
   via ``quorune.rules.suspend_cost_hand_cast``:
   - {T}: You may cast a spell with suspend from your hand. If you do, pay its
     suspend cost rather than its mana cost. Activate only as a sorcery.

Hub isolation notes:
- Shared hub files (``p2_wire_specs/kw.json``, ``stack_resolution.py``,
  ``rules/casting/commit.py``) are not edited here; coordinator retires the
  matching ``kw2-suspend-*`` entries and wires the two 1-line hooks together.
- Runtime E2E tests execute against real ``InheritedNativeFixture`` sessions
  with ``CardDatabase`` lookup, unique privacy sentinels, atomic rollback
  ``authoritative_state_hash`` checks, ``game.act(...)`` offers, and
  ``replay(load=True)`` hash verification.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from mechanic_suite_support import (
    active_card_db_path,
    assert_replay_hash_match,
    assert_rollback_unchanged,
    assert_sentinel_hidden,
    find_legal_action,
    make_unique_sentinel,
    require_catalog_card,
)
import scenario_protocol_fixture as scenario

from quorune.carddb import CardDatabase
from quorune.compiler.opponent_turn_spell_suspend_templates import (
    opponent_turn_spell_suspend_template,
    opponent_turn_spell_suspend_trigger_template,
)
from quorune.compiler.suspend_cost_hand_cast_templates import (
    suspend_cost_hand_cast_activated_template,
    suspend_cost_hand_cast_body_template,
    suspend_cost_hand_cast_template,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.opponent_turn_spell_suspend import (
    CORE_MECHANICS as OPP_MECHANICS,
    DEPENDENCIES as OPP_DEPS,
    OPERATION as OPP_OP,
    RESOLVING_SPELL_MARKER,
    TEMPLATE as OPP_TEMPLATE,
    decode_opponent_turn_spell_suspend,
    is_opponent_turn_spell_suspend_program,
    mark_resolving_spell_for_suspend,
    opponent_turn_spell_matches,
    opponent_turn_spell_suspend_condition,
    opponent_turn_spell_suspend_effect,
    opponent_turn_spell_suspend_node_capabilities,
    opponent_turn_spell_suspend_runtime_dependencies,
    try_exile_resolving_spell_with_suspend,
)
from quorune.rules.suspend_cost_hand_cast import (
    ALTERNATIVE_COST_MARKER,
    CHOICE_HANDLERS as HAND_CAST_CHOICE_HANDLERS,
    CORE_MECHANICS as HAND_CAST_MECHANICS,
    DEPENDENCIES as HAND_CAST_DEPS,
    HANDLER_ID as HAND_CAST_HANDLER_ID,
    INTENT_TYPES as HAND_CAST_INTENT_TYPES,
    OPERATION as HAND_CAST_OP,
    OPS as HAND_CAST_OPS,
    TEMPLATE as HAND_CAST_TEMPLATE,
    SuspendCostHandCastChoiceHandler,
    SuspendCostHandCastIntent,
    bind_suspend_cost_hand_cast_effect,
    can_cast_hand_card_for_suspend_cost,
    decode_suspend_cost_hand_cast,
    eligible_hand_suspend_cast_cards,
    execute_suspend_cost_hand_cast_intent,
    is_suspend_cost_hand_cast_program,
    resolve_suspend_cost_hand_cast,
    sorcery_tap_cost_schema,
    suspend_cost_hand_cast_effect,
    suspend_cost_hand_cast_node_capabilities,
    suspend_cost_hand_cast_runtime_dependencies,
)
from quorune.rules.suspend_external import face_of_boe_suspend_cast_eligible, is_suspended_card
from quorune.suspend import suspend_last_counter_trigger_items


_GANDALF_NAME = "Gandalf of the Secret Fire"
_GANDALF_OID = "cbad35cd-9026-43ea-8333-94f3b34459e3"
_GANDALF_LINE = (
    "Whenever you cast an instant or sorcery spell from your hand during an "
    "opponent's turn, exile that card with three time counters on it instead "
    "of putting it into your graveyard as it resolves. Then if the exiled card "
    "doesn't have suspend, it gains suspend. "
    "(At the beginning of your upkeep, remove a time counter. When the last "
    "is removed, you may play it without paying its mana cost.)"
)

_BOE_NAME = "The Face of Boe"
_BOE_OID = "acef7666-53b1-43c5-8107-236bea22a8b3"
_BOE_LINE = (
    "{T}: You may cast a spell with suspend from your hand. If you do, pay its "
    "suspend cost rather than its mana cost. Activate only as a sorcery."
)

_RIFT_BOLT = "Rift Bolt"
_ANCESTRAL_VISION = "Ancestral Vision"
_LIGHTNING_BOLT = "Lightning Bolt"
_BEARS = "Grizzly Bears"
_BENALISH = "Benalish Commander"

_NEW_QUORUNE_FILES = (
    "quorune/rules/opponent_turn_spell_suspend.py",
    "quorune/compiler/opponent_turn_spell_suspend_templates.py",
    "quorune/rules/suspend_cost_hand_cast.py",
    "quorune/compiler/suspend_cost_hand_cast_templates.py",
)
_FORBIDDEN_LITERALS = (
    _GANDALF_NAME,
    _GANDALF_OID,
    _BOE_NAME,
    _BOE_OID,
    "Jhoira of the Ghitu",
    "ad3f4ec9-9905-421b-98ed-78bb6fc9b450",
    "Alaundo the Seer",
    "1e048c15-50d6-4313-880a-e04348952a51",
    "oracle_text",
)


class SuspendRemainingOwnersContractTests(unittest.TestCase):
    def test_neutral_modules_free_of_card_names_oracle_ids_and_oracle_text(self) -> None:
        root = Path(__file__).resolve().parent.parent
        for rel in _NEW_QUORUNE_FILES:
            text = (root / rel).read_text(encoding="utf-8")
            for forbidden in _FORBIDDEN_LITERALS:
                self.assertNotIn(forbidden, text, f"{rel} leaked forbidden literal {forbidden!r}")

    def test_templates_match_printed_text_and_reject_nonmatches(self) -> None:
        opp = opponent_turn_spell_suspend_template(_GANDALF_LINE)
        self.assertIsNotNone(opp)
        self.assertEqual(opp[0], OPP_TEMPLATE)
        self.assertEqual(opp[1][0]["time_counters"], 3)
        self.assertIsNone(opp[2])
        self.assertIsNone(opponent_turn_spell_suspend_template("Draw a card."))

        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="spell.cast"),
            active_zone="battlefield",
            raw_text=_GANDALF_LINE,
        )
        self.assertIsNotNone(opponent_turn_spell_suspend_trigger_template(good_binding, _GANDALF_LINE))
        bad_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            raw_text=_GANDALF_LINE,
        )
        self.assertIsNone(opponent_turn_spell_suspend_trigger_template(bad_binding, _GANDALF_LINE))

        hand_cast = suspend_cost_hand_cast_template(_BOE_LINE)
        self.assertIsNotNone(hand_cast)
        self.assertEqual(hand_cast[0], HAND_CAST_TEMPLATE)
        self.assertEqual(hand_cast[1][0]["alternative_cost"], "suspend")
        self.assertIsNone(hand_cast[2])
        self.assertIsNone(
            suspend_cost_hand_cast_activated_template(
                "{2}",
                "You may cast a spell with suspend from your hand. "
                "If you do, pay its suspend cost rather than its mana cost. Activate only as a sorcery.",
            )
        )
        self.assertIsNone(suspend_cost_hand_cast_template("{T}: Draw a card."))

    def test_decoders_and_capabilities_trusted_all_profiles(self) -> None:
        registry = load_default_capability_registry()
        for deps in (OPP_DEPS, HAND_CAST_DEPS):
            for profile in ("traditional", "commander_duel", "commander_review"):
                closure = registry.closure(deps, profile=profile)
                self.assertTrue(closure.trusted, f"Closure untrusted on {profile}: {closure}")

        opp_eff = opponent_turn_spell_suspend_effect(time_counters=3)
        self.assertEqual(decode_opponent_turn_spell_suspend(opp_eff)["time_counters"], 3)
        opp_prog = SimpleNamespace(
            event="spell.cast",
            active_zone="battlefield",
            event_condition=opponent_turn_spell_suspend_condition(),
            target_schema=None,
            effects=(opp_eff,),
            coverage=OPP_MECHANICS,
            handlers=(),
            cost_schema=None,
        )
        self.assertTrue(is_opponent_turn_spell_suspend_program(opp_prog))
        self.assertEqual(opponent_turn_spell_suspend_runtime_dependencies(opp_prog), OPP_DEPS)
        self.assertEqual(
            opponent_turn_spell_suspend_node_capabilities(
                effects=(opp_eff,),
                target_schema={"count": 1},
                mechanic_ids=OPP_MECHANICS,
            ),
            (),
        )
        with self.assertRaises(ValueError):
            decode_opponent_turn_spell_suspend({"op": OPP_OP, "schema_version": 1})

        hc_eff = suspend_cost_hand_cast_effect()
        self.assertEqual(decode_suspend_cost_hand_cast(hc_eff)["origin_zone"], "hand")
        hc_prog = SimpleNamespace(
            event="activate",
            active_zone="battlefield",
            target_schema=None,
            effects=(hc_eff,),
            coverage=HAND_CAST_MECHANICS,
            handlers=(),
            cost_schema=sorcery_tap_cost_schema(),
        )
        self.assertTrue(is_suspend_cost_hand_cast_program(hc_prog))
        self.assertEqual(suspend_cost_hand_cast_runtime_dependencies(hc_prog), HAND_CAST_DEPS)
        self.assertEqual(
            suspend_cost_hand_cast_node_capabilities(
                effects=(hc_eff,),
                target_schema=None,
                mechanic_ids=HAND_CAST_MECHANICS,
                cost_schema={"tap_source": True},
            ),
            (),
        )
        canonical_tap_cost = {
            "text": "{T}",
            "mana": {"B": 0, "C": 0, "G": 0, "GENERIC": 0, "R": 0, "U": 0, "W": 0},
            "complex_symbols": [],
            "tap_source": True,
            "untap_source": False,
            "discard_source": False,
            "sacrifice_source": False,
            "exile_source": False,
            "life_payment": 0,
            "energy_payment": 0,
            "loyalty_delta": None,
            "source_counter_removal_cost": None,
            "choices": [],
            "uncompiled_costs": [],
        }
        hc_pinned = SimpleNamespace(
            event="activate",
            active_zone="battlefield",
            target_schema=None,
            effects=(hc_eff,),
            coverage=HAND_CAST_MECHANICS,
            handlers=({"handler_id": "activation.catalog.pinned.v1"},),
            cost_schema=canonical_tap_cost,
        )
        self.assertTrue(is_suspend_cost_hand_cast_program(hc_pinned))
        self.assertEqual(suspend_cost_hand_cast_runtime_dependencies(hc_pinned), HAND_CAST_DEPS)
        self.assertEqual(HAND_CAST_OPS, frozenset({HAND_CAST_OP}))
        self.assertEqual(HAND_CAST_INTENT_TYPES, (SuspendCostHandCastIntent,))
        self.assertEqual(len(HAND_CAST_CHOICE_HANDLERS), 1)
        self.assertIsInstance(HAND_CAST_CHOICE_HANDLERS[0], SuspendCostHandCastChoiceHandler)
        self.assertEqual(HAND_CAST_CHOICE_HANDLERS[0].handler_id, HAND_CAST_HANDLER_ID)
        self.assertEqual(HAND_CAST_CHOICE_HANDLERS[0].capability_dependencies, HAND_CAST_DEPS)
        self.assertIsNone(bind_suspend_cost_hand_cast_effect(None, None, hc_eff))
        self.assertIsNotNone(
            suspend_cost_hand_cast_body_template(
                "You may cast a spell with suspend from your hand. "
                "If you do, pay its suspend cost rather than its mana cost. Activate only as a sorcery."
            )
        )
        with self.assertRaises(ValueError):
            decode_suspend_cost_hand_cast({"op": HAND_CAST_OP, "schema_version": 1})


class SuspendRemainingOwnersE2ETests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = True

    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Suspend Remaining Owners E2E",
            [
                DeckEntry("Isamaru, Hound of Konda", 1, "commander"),
                DeckEntry("Mountain", 30),
            ],
            ["Isamaru, Hound of Konda"],
        )

    @classmethod
    def tearDownClass(cls) -> None:
        cls.db.close()

    def _make_spell_item(self, game, *, seat: str, card, ref: str, kind: str = "spell") -> StackItem:
        return StackItem(
            stack_id=game.engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind=kind,
            controller=seat,
            label=card.printed_name,
            card_object_id=card.object_id,
            visibility=list(game.engine.seats),
        )

    def _move_to_stack(self, game, card):
        game.engine._remove_from_zone(card)
        game.engine._reset_zone_change(card, "stack")
        card.zone = "stack"
        card.controller = card.owner
        return card

    def test_opponent_turn_spell_matches_predicate_and_rollback(self) -> None:
        gandalf_rec = require_catalog_card(self, self.db, _GANDALF_NAME)
        self.assertEqual(gandalf_rec.oracle_id, _GANDALF_OID)
        bolt_rec = require_catalog_card(self, self.db, _LIGHTNING_BOLT)

        game = self.session(70262301)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("otss-pred", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        gandalf = self.add(game.engine, gandalf_rec.name, seat=p1, zone="battlefield", ref="otss-src-1")
        bolt = self._move_to_stack(
            game, self.add(game.engine, bolt_rec.name, seat=p1, zone="hand", ref="otss-bolt-1")
        )
        bolt_item = self._make_spell_item(game, seat=p1, card=bolt, ref="S-otss-bolt-1")
        game.state.stack.append(bolt_item)
        self.prepare(game, actor=p2, active=p2, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Trigger predicate: rejects own turn, non-hand origin, creature spell, and copies.
        self.assertFalse(
            opponent_turn_spell_matches(
                game.engine, actor=p1, active_player=p1, origin_zone="hand", type_line="Instant"
            )
        )
        self.assertFalse(
            opponent_turn_spell_matches(
                game.engine, actor=p1, active_player=p2, origin_zone="exile", type_line="Instant"
            )
        )
        self.assertFalse(
            opponent_turn_spell_matches(
                game.engine, actor=p1, active_player=p2, origin_zone="hand", type_line="Creature — Bear"
            )
        )
        self.assertFalse(
            opponent_turn_spell_matches(
                game.engine,
                actor=p1,
                active_player=p2,
                origin_zone="hand",
                type_line="Instant",
                item_kind="spell_copy",
            )
        )
        self.assertTrue(
            opponent_turn_spell_matches(
                game.engine, actor=p1, active_player=p2, origin_zone="hand", type_line="Instant"
            )
        )

        assert_rollback_unchanged(
            self,
            game,
            lambda: mark_resolving_spell_for_suspend(
                game.engine,
                item=bolt_item,
                time_counters=3,
                controller="Z",
                source_ref=gandalf.ref,
            ),
            expected_exception=GameRuleError,
        )
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_opponent_turn_spell_suspend_replaces_graveyard_and_no_duplicate(self) -> None:
        gandalf_rec = require_catalog_card(self, self.db, _GANDALF_NAME)
        self.assertEqual(gandalf_rec.oracle_id, _GANDALF_OID)
        bolt_rec = require_catalog_card(self, self.db, _LIGHTNING_BOLT)
        rift_rec = require_catalog_card(self, self.db, _RIFT_BOLT)

        game = self.session(70262303)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("otss", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        gandalf = self.add(game.engine, gandalf_rec.name, seat=p1, zone="battlefield", ref="otss-source")
        bolt = self._move_to_stack(
            game, self.add(game.engine, bolt_rec.name, seat=p1, zone="hand", ref="otss-bolt")
        )
        rift = self._move_to_stack(
            game, self.add(game.engine, rift_rec.name, seat=p1, zone="hand", ref="otss-rift")
        )
        bolt_id, rift_id = bolt.object_id, rift.object_id
        self.prepare(game, actor=p2, active=p2, mana={})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        bolt_item = self._make_spell_item(game, seat=p1, card=bolt, ref="S-otss-bolt")
        rift_item = self._make_spell_item(game, seat=p1, card=rift, ref="S-otss-rift")

        # Mark and resolve Lightning Bolt -> exiled with 3 time counters + granted suspend.
        mark_resolving_spell_for_suspend(
            game.engine,
            item=bolt_item,
            time_counters=3,
            controller=p1,
            source_ref=gandalf.ref,
            expected_logical_object_id=bolt.logical_object_id,
        )
        self.assertIn(RESOLVING_SPELL_MARKER, bolt_item.context)
        self.assertTrue(try_exile_resolving_spell_with_suspend(game.engine, item=bolt_item, card=bolt))
        self.assertNotIn(RESOLVING_SPELL_MARKER, bolt_item.context)
        exiled_bolt = game.state.cards[bolt_id]
        self.assertEqual(exiled_bolt.zone, "exile")
        self.assertEqual(exiled_bolt.counters.get("time", 0), 3)
        self.assertTrue(is_suspended_card(game.engine, exiled_bolt))

        # Last-counter trigger fires cleanly for the granted suspend.
        transition = SimpleNamespace(
            subject_kind="permanent",
            subject_id=bolt_id,
            counter_name="time",
            before=1,
            after=0,
            expected_zone="exile",
            expected_logical_object_id=exiled_bolt.logical_object_id,
        )
        self.assertEqual(len(suspend_last_counter_trigger_items(game.engine, (transition,))), 1)

        # Card with printed suspend (Rift Bolt) gets 3 counters, no duplicate suspend marker.
        mark_resolving_spell_for_suspend(
            game.engine,
            item=rift_item,
            time_counters=3,
            controller=p1,
            source_ref=gandalf.ref,
        )
        self.assertTrue(try_exile_resolving_spell_with_suspend(game.engine, item=rift_item, card=rift))
        exiled_rift = game.state.cards[rift_id]
        self.assertEqual(exiled_rift.zone, "exile")
        self.assertEqual(exiled_rift.counters.get("time", 0), 3)
        self.assertTrue(is_suspended_card(game.engine, exiled_rift))
        self.assertNotIn("cast_suspended_exile", exiled_rift.annotations)

        # Calling again when already exiled is a clean no-op.
        self.assertFalse(try_exile_resolving_spell_with_suspend(game.engine, item=rift_item, card=exiled_rift))

        packet = game.packet(f"pilot:{p2}", full=True)
        if find_legal_action(packet, action_id="pass") is not None:
            scenario.accepted_action(self, game.act, f"pilot:{p2}", {"a": "pass"})

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_suspend_cost_hand_cast_fixed_and_variable_with_sorcery_timing(self) -> None:
        boe_rec = require_catalog_card(self, self.db, _BOE_NAME)
        self.assertEqual(boe_rec.oracle_id, _BOE_OID)
        rift_rec = require_catalog_card(self, self.db, _RIFT_BOLT)
        vision_rec = require_catalog_card(self, self.db, _ANCESTRAL_VISION)
        bears_rec = require_catalog_card(self, self.db, _BEARS)
        ben_rec = require_catalog_card(self, self.db, _BENALISH)

        game = self.session(70262302)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("schc", "p2-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        boe = self.add(game.engine, boe_rec.name, seat=p1, zone="battlefield", ref="schc-boe")
        boe_id = boe.object_id
        rift = self.add(game.engine, rift_rec.name, seat=p1, zone="hand", ref="schc-rift")
        rift_id = rift.object_id
        vision = self.add(game.engine, vision_rec.name, seat=p1, zone="hand", ref="schc-vision")
        bears = self.add(game.engine, bears_rec.name, seat=p1, zone="hand", ref="schc-bears")
        ben = self.add(game.engine, ben_rec.name, seat=p1, zone="hand", ref="schc-ben")
        self.prepare(game, actor=p1, active=p1, mana={"R": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Fixed-suspend cards (including no-mana-cost Ancestral Vision) are eligible;
        # Benalish Commander stays fail-closed while casting.suspend.variable_x is unregistered.
        eligible_refs = {c.ref for c in eligible_hand_suspend_cast_cards(game.engine, p1)}
        self.assertEqual(eligible_refs, {rift.ref, vision.ref})
        self.assertFalse(can_cast_hand_card_for_suspend_cost(game.engine, bears, actor=p1))
        self.assertFalse(can_cast_hand_card_for_suspend_cost(game.engine, hidden, actor=p1))
        self.assertFalse(can_cast_hand_card_for_suspend_cost(game.engine, ben, actor=p1))

        # Illegal submissions roll back cleanly with source left untapped.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_suspend_cost_hand_cast(
                game.engine, actor=p2, source_card_ref=boe.ref, chosen_hand_ref=rift.ref
            ),
            expected_exception=GameRuleError,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_suspend_cost_hand_cast(
                game.engine, actor=p1, source_card_ref=boe.ref, chosen_hand_ref=bears.ref
            ),
            expected_exception=GameRuleError,
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_suspend_cost_hand_cast(
                game.engine, actor=p1, source_card_ref=boe.ref, chosen_hand_ref=hidden.ref
            ),
            expected_exception=GameRuleError,
        )
        # Insufficient mana for Ancestral Vision (needs {U}) rejected atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_suspend_cost_hand_cast(
                game.engine, actor=p1, source_card_ref=boe.ref, chosen_hand_ref=vision.ref
            ),
            expected_exception=GameRuleError,
        )
        self.assertFalse(boe.tapped)

        # Cast Rift Bolt ({2}{R}, Suspend 1—{R}) paying only its {R} suspend cost.
        result = resolve_suspend_cost_hand_cast(
            game.engine, actor=p1, source_card_ref=boe.ref, chosen_hand_ref=rift.ref, targets=[p2]
        )
        self.assertFalse(result["declined"])
        self.assertEqual(result["requirements"], {"R": 1})
        self.assertTrue(game.state.cards[boe_id].tapped)
        self.assertEqual(game.state.cards[rift_id].zone, "stack")
        self.assertEqual(game.state.players[p1].mana_pool.get("R", 0), 0)
        self.assertEqual(game.state.stack[-1].context["alternative_cost_marker"], ALTERNATIVE_COST_MARKER)
        self.assertEqual(game.state.stack[-1].context["alternative_cost"], "suspend")

        # Tapped source rejected atomically.
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_suspend_cost_hand_cast(
                game.engine, actor=p1, source_card_ref=boe.ref, chosen_hand_ref=vision.ref
            ),
            expected_exception=GameRuleError,
        )

        # Non-empty stack blocks sorcery-speed activation even when untapped.
        boe.tapped = False
        assert_rollback_unchanged(
            self,
            game,
            lambda: resolve_suspend_cost_hand_cast(
                game.engine, actor=p1, source_card_ref=boe.ref, chosen_hand_ref=vision.ref
            ),
            expected_exception=GameRuleError,
        )

        packet = game.packet(f"pilot:{p1}", full=True)
        if find_legal_action(packet, action_id="pass") is not None:
            scenario.accepted_action(self, game.act, f"pilot:{p1}", {"a": "pass"})

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_otss_e2e_catalog_action_gandalf_of_the_secret_fire(self) -> None:
        from quorune.oracle_ir import compile_oracle_card

        gandalf_rec = require_catalog_card(self, self.db, _GANDALF_NAME)
        self.assertEqual(gandalf_rec.oracle_id, _GANDALF_OID)
        for profile in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(
                gandalf_rec, capability_registry=self.registry, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"Gandalf on {profile}: {ir.material_residuals}")

        bolt_rec = require_catalog_card(self, self.db, _LIGHTNING_BOLT)
        game = self.session(70262399)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("otss-live", "p2-hand")
        hidden = self.add(game.engine, "Island", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        self.add(game.engine, gandalf_rec.name, seat=p1, zone="battlefield", ref="otss-live-gandalf")
        bolt = self.add(game.engine, bolt_rec.name, seat=p1, zone="hand", ref="otss-live-bolt")
        bolt_id = bolt.object_id
        self.prepare(game, actor=p1, active=p2, mana={"R": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # Cast Lightning Bolt from hand during opponent B's turn via live offer.
        pkt = game.packet(f"pilot:{p1}", full=True)
        cast_act = next(
            (
                a for a in pkt["decision"]["ctx"]["legal"]["actions"]
                if (a.get("card") == bolt.ref or a.get("source") == bolt.ref)
                and str(a.get("id", "")).startswith("cast:")
            ),
            None,
        )
        self.assertIsNotNone(cast_act, "Expected live cast offer for Lightning Bolt on opponent's turn")

        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"action_id": cast_act["id"], "targets": [p2], "pay": "auto"}),
        )
        res = game.act(
            f"pilot:{p1}",
            {"action_id": cast_act["id"], "targets": [p2], "pay": "auto"},
        )
        self.assertTrue(res.ok, res.summary)

        # Resolve Gandalf's trigger and Lightning Bolt through live priority/APNAP decisions.
        for _ in range(30):
            ps = list(game.pending_principals())
            if not ps or not game.state.stack:
                break
            pkt_step = game.packet(ps[0], full=True)
            dec = pkt_step.get("decision") or {}
            kind = dec.get("kind")
            if kind == "priority":
                r = game.act(ps[0], {"a": "pass"})
            elif kind == "order":
                order_ids = [item["id"] for item in (dec.get("items") or ())]
                r = game.act(ps[0], {"action_id": "order", "order": order_ids})
            else:
                self.fail(f"Unexpected decision kind {kind!r}: {dec!r}")
            self.assertTrue(r.ok, r.summary)

        exiled = game.state.cards[bolt_id]
        self.assertEqual(exiled.zone, "exile")
        self.assertEqual(exiled.counters.get("time", 0), 3)
        self.assertTrue(is_suspended_card(game.engine, exiled))
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_schc_choice_handler_flow_decline_and_ancestral_vision(self) -> None:
        from quorune.semantic_choices.model import AutoContinue, SemanticChoiceError

        boe_rec = require_catalog_card(self, self.db, _BOE_NAME)
        self.assertEqual(boe_rec.oracle_id, _BOE_OID)
        rift_rec = require_catalog_card(self, self.db, _RIFT_BOLT)
        vision_rec = require_catalog_card(self, self.db, _ANCESTRAL_VISION)
        bears_rec = require_catalog_card(self, self.db, _BEARS)
        ben_rec = require_catalog_card(self, self.db, _BENALISH)

        game = self.session(70262304)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("schc-handler", "p2-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel

        boe = self.add(game.engine, boe_rec.name, seat=p1, zone="battlefield", ref="schc-h-boe")
        rift = self.add(game.engine, rift_rec.name, seat=p1, zone="hand", ref="schc-h-rift")
        vision = self.add(game.engine, vision_rec.name, seat=p1, zone="hand", ref="schc-h-vision")
        bears = self.add(game.engine, bears_rec.name, seat=p1, zone="hand", ref="schc-h-bears")
        ben = self.add(game.engine, ben_rec.name, seat=p1, zone="hand", ref="schc-h-ben")
        self.prepare(game, actor=p1, active=p1, mana={"R": 1})
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))

        # face_of_boe_suspend_cast_eligible delegates strictly to compiled specs (no oracle_text).
        self.assertTrue(face_of_boe_suspend_cast_eligible(game.engine, rift, actor=p1))
        self.assertTrue(face_of_boe_suspend_cast_eligible(game.engine, vision, actor=p1))
        self.assertFalse(face_of_boe_suspend_cast_eligible(game.engine, bears, actor=p1))
        self.assertFalse(face_of_boe_suspend_cast_eligible(game.engine, ben, actor=p1))
        self.assertFalse(face_of_boe_suspend_cast_eligible(game.engine, hidden, actor=p1))

        handler = SuspendCostHandCastChoiceHandler()
        eff = suspend_cost_hand_cast_effect()
        ctx = SimpleNamespace(actor=p1, source_ref=boe.ref, stack_ref="S-schc-h-1")
        query = SimpleNamespace(active_seats=(p1, p2), host=game.engine)

        # Only affordable Rift Bolt is offered when p1 has {R} (Ancestral Vision needs {U}).
        prep = handler.prepare_with_host(game.engine, eff, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_refs, (rift.ref,))
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.minimum, 0)
        # Public context must not leak hand card refs or opponent sentinel.
        pub_text = repr(dict(prep.request.public_context))
        self.assertNotIn(rift.ref, pub_text)
        self.assertNotIn(vision.ref, pub_text)
        self.assertNotIn(sentinel, pub_text)

        cont = SimpleNamespace(effect=prep.continuation_effect)
        # Negative validations reject non-suspend, opponent hand, unaffordable, and unknown keys.
        for bad in (
            {"chosen_ref": bears.ref},
            {"chosen_ref": hidden.ref},
            {"chosen_ref": vision.ref},
            {"chosen_ref": rift.ref, "extra": 1},
        ):
            with self.assertRaises(SemanticChoiceError):
                handler.complete_with_host(game.engine, cont, bad, query)

        # Declining ("may") emits a decline intent and leaves hand cards untouched.
        decline_comp = handler.complete_with_host(game.engine, cont, {"chosen_ref": None}, query)
        decline_intent = decline_comp.intents[0]
        self.assertIsNone(decline_intent.chosen_hand_ref)
        _, decline_payload = execute_suspend_cost_hand_cast_intent(game.engine, decline_intent)
        self.assertTrue(decline_payload["declined"])
        self.assertEqual(rift.zone, "hand")

        # Choosing Rift Bolt casts it paying {R} instead of {2}{R} via canonical _cast.
        cast_comp = handler.complete_with_host(
            game.engine, cont, {"chosen_ref": rift.ref, "targets": [p2], "pay": "auto"}, query
        )
        _, cast_payload = execute_suspend_cost_hand_cast_intent(game.engine, cast_comp.intents[0])
        self.assertFalse(cast_payload["declined"])
        self.assertEqual(cast_payload["requirements"], {"R": 1})
        self.assertEqual(game.state.cards[rift.object_id].zone, "stack")
        self.assertEqual(game.state.players[p1].mana_pool.get("R", 0), 0)
        self.assertEqual(game.state.stack[-1].context["alternative_cost_marker"], ALTERNATIVE_COST_MARKER)

        # With {U} available, Ancestral Vision (no mana cost, Suspend 4—{U}) is castable!
        game.state.players[p1].mana_pool["U"] = 1
        prep_u = handler.prepare_with_host(game.engine, eff, ctx)
        self.assertEqual(prep_u.request.choice.legal_refs, (vision.ref,))
        cont_u = SimpleNamespace(effect=prep_u.continuation_effect)
        vis_comp = handler.complete_with_host(
            game.engine, cont_u, {"chosen_ref": vision.ref, "targets": [p1], "pay": "auto"}, query
        )
        _, vis_payload = execute_suspend_cost_hand_cast_intent(game.engine, vis_comp.intents[0])
        self.assertFalse(vis_payload["declined"])
        self.assertEqual(vis_payload["requirements"], {"U": 1})
        self.assertEqual(game.state.cards[vision.object_id].zone, "stack")
        self.assertEqual(game.state.players[p1].mana_pool.get("U", 0), 0)

        # No remaining eligible suspend cards in hand -> clean AutoContinue.
        auto_prep = handler.prepare_with_host(game.engine, eff, ctx)
        self.assertIsInstance(auto_prep, AutoContinue)

        assert_sentinel_hidden(self, game, sentinel, (f"pilot:{p1}",))
        assert_replay_hash_match(self, self, game)

    def test_schc_e2e_catalog_action_the_face_of_boe(self) -> None:
        from quorune.oracle_ir import compile_oracle_card

        boe_rec = require_catalog_card(self, self.db, _BOE_NAME)
        self.assertEqual(boe_rec.oracle_id, _BOE_OID)
        for profile in ("traditional", "commander_duel", "commander_review"):
            ir = compile_oracle_card(
                boe_rec, capability_registry=self.registry, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"The Face of Boe on {profile}: {ir.material_residuals}")

        rift_rec = require_catalog_card(self, self.db, _RIFT_BOLT)
        bears_rec = require_catalog_card(self, self.db, _BEARS)
        game = self.session(70262398)
        p1, p2 = "A", "B"
        sentinel = make_unique_sentinel("schc-live", "p2-hand")
        hidden = self.add(game.engine, "Plains", seat=p2, zone="hand", ref=sentinel)
        hidden.annotations["privacy_sentinel"] = sentinel
        other_pilots = tuple(f"pilot:{seat}" for seat in game.engine.seats if seat != p2)

        boe = self.add(game.engine, boe_rec.name, seat=p1, zone="battlefield", ref="schc-live-boe")
        boe_id = boe.object_id
        rift = self.add(game.engine, rift_rec.name, seat=p1, zone="hand", ref="schc-live-rift")
        rift_id = rift.object_id
        bears = self.add(game.engine, bears_rec.name, seat=p1, zone="hand", ref="schc-live-bears")
        self.prepare(game, actor=p1, active=p1, mana={"R": 1})
        start_life_p2 = game.state.players[p2].life
        self.checkpoint(game)
        assert_sentinel_hidden(self, game, sentinel, other_pilots)

        # Sorcery-speed activation offer must appear on p1's own main phase with empty stack.
        pkt = game.packet(f"pilot:{p1}", full=True)
        act = find_legal_action(
            pkt,
            predicate=lambda a: str(a.get("id", "")).startswith(f"activate:{boe.ref}:ab1"),
        )
        self.assertIsNotNone(act, "Expected live activate:<boe.ref>:ab1 offer for The Face of Boe")

        # Opponent cannot activate Boe's ability; rollback preserves exact hash.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p2}", {"action_id": act["id"]}),
        )

        # Activate Boe's {T} ability and pass priority so it resolves into semantic.choice.
        scenario.accepted_action(self, game.act, f"pilot:{p1}", {"action_id": act["id"]})
        self.assertTrue(game.state.cards[boe_id].tapped)
        for _ in range(10):
            ps = list(game.pending_principals())
            if not ps:
                break
            pkt_step = game.packet(ps[0], full=True)
            dec = pkt_step.get("decision") or {}
            if dec.get("kind") == "semantic.choice":
                break
            if dec.get("kind") == "priority":
                scenario.accepted_action(self, game.act, ps[0], {"a": "pass"})
            else:
                self.fail(f"Unexpected decision kind {dec.get('kind')!r}: {dec!r}")

        decision = game.state.pending_decision
        self.assertIsNotNone(decision)
        self.assertEqual(decision.kind, "semantic.choice")
        choice_pkt = game.packet(f"pilot:{p1}", full=True)
        legal_actions = (choice_pkt.get("decision") or {}).get("legal_actions") or ()
        choice_action_id = str(legal_actions[0].get("id") or "choose") if legal_actions else "choose"

        # Non-suspend card and opponent's sentinel card must fail closed and roll back cleanly.
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": choice_action_id, "chosen_ref": bears.ref}),
        )
        assert_rollback_unchanged(
            self,
            game,
            lambda: game.act(f"pilot:{p1}", {"action_id": choice_action_id, "chosen_ref": hidden.ref}),
        )

        # Choose Rift Bolt paying its {R} suspend cost instead of {2}{R}; follow target choice if prompted.
        scenario.accepted_action(
            self,
            game.act,
            f"pilot:{p1}",
            {"action_id": choice_action_id, "chosen_ref": rift.ref, "pay": "auto"},
        )
        if (
            game.state.pending_decision is not None
            and game.state.pending_decision.kind == "semantic.choice"
        ):
            tgt_pkt = game.packet(f"pilot:{p1}", full=True)
            tgt_actions = (tgt_pkt.get("decision") or {}).get("legal_actions") or ()
            tgt_action_id = str(tgt_actions[0].get("id") or "choose") if tgt_actions else "choose"
            scenario.accepted_action(
                self,
                game.act,
                f"pilot:{p1}",
                {"action_id": tgt_action_id, "targets": [p2]},
            )
        self.assertEqual(game.state.cards[rift_id].zone, "stack")
        self.assertEqual(game.state.players[p1].mana_pool.get("R", 0), 0)
        self.assertEqual(game.state.stack[-1].context["alternative_cost"], "suspend")
        self.assertEqual(game.state.stack[-1].context["alternative_cost_marker"], ALTERNATIVE_COST_MARKER)
        self.assertEqual(tuple(game.state.stack[-1].targets), (p2,))

        # Resolve Rift Bolt through live priority passes and verify 3 damage lands + graveyard.
        for _ in range(20):
            ps = list(game.pending_principals())
            if not ps or not game.state.stack:
                break
            pkt_step = game.packet(ps[0], full=True)
            dec = pkt_step.get("decision") or {}
            if dec.get("kind") == "priority":
                scenario.accepted_action(self, game.act, ps[0], {"a": "pass"})
            else:
                self.fail(f"Unexpected decision kind during Rift Bolt resolution: {dec.get('kind')!r}")

        self.assertEqual(game.state.cards[rift_id].zone, "graveyard")
        self.assertEqual(game.state.players[p2].life, start_life_p2 - 3)
        assert_sentinel_hidden(self, game, sentinel, other_pilots)
        assert_replay_hash_match(self, self, game)


if __name__ == "__main__":
    unittest.main()
