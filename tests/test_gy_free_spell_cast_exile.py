"""Focused tests for neutral shared free graveyard spell cast with exile replacement.

Covers both closed ETB variants sharing ONE neutral graveyard free-cast + exile helper:
1. Untargeted controlled-subtype-count bound (MV <= controlled subtype count, any graveyard).
2. Reflexive optional {X} payment + targeted exact-MV cast (X=0 legal, decline skips reflexive).
"""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from engine_advance_support import resolve_top_stack_item
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.gy_free_spell_cast_exile_templates import (
    gy_free_spell_cast_exile_template,
    gy_free_spell_cast_exile_trigger_template,
)
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.record import authoritative_state_hash
from quorune.rules import gy_free_spell_cast_exile as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.cast_grant_riders import CAST_GRANT_RIDER_FIELD, CastGrantRiderBinding
from quorune.stack_counter import counter_stack_item
from quorune.trigger_processing import begin_pending_trigger_batch


SUBTYPE_BOUND_ORACLE_ID = "aba60536-ffbd-480c-8e8f-9639bdc53d4b"
REFLEXIVE_X_ORACLE_ID = "210d1077-6e60-4f06-a8a4-10b842979ac5"

SUBTYPE_BOUND_BODY = (
    "you may cast an instant or sorcery spell with mana value less than or equal to "
    "the number of Spirits you control from a graveyard without paying its mana cost. "
    "If that spell would be put into a graveyard, exile it instead."
)
SUBTYPE_BOUND_LINE = f"When this creature enters, {SUBTYPE_BOUND_BODY}"

REFLEXIVE_X_BODY = (
    "you may pay {X}. When you do, you may cast target instant or sorcery card with "
    "mana value X from a graveyard without paying its mana cost. "
    "If that spell would be put into a graveyard, exile it instead."
)
REFLEXIVE_X_LINE = f"When this creature enters, {REFLEXIVE_X_BODY}"


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _push_stub_trigger(engine, *, controller: str, source_card, label: str = "entry-trigger") -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=source_card.object_id,
        visibility=list(engine.seats),
        context={"event": "permanent.enter.self", "currently_resolving": True},
    )
    engine.state.stack.append(item)
    return item


def _move_to_graveyard(engine, card) -> None:
    engine.move_card(card.object_id, "graveyard", reason="test stage graveyard")


def _stage_generic_mana_sources(fixture, engine, seat: str, count: int, prefix: str) -> list:
    lands = []
    for idx in range(count):
        land = fixture.add(engine, "Island", seat=seat, ref=f"{prefix}-island-{idx}")
        lands.append(land)
    return lands


class GyFreeSpellCastExileUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_subtype_count_and_reflexive_x_template_compilation(self) -> None:
        # Variant 1: subtype-count bound (Spirits -> spirit)
        compiled_sub = gy_free_spell_cast_exile_template(SUBTYPE_BOUND_BODY, source_is_permanent=True)
        self.assertIsNotNone(compiled_sub)
        template_id, effects, target_schema, mechanics = compiled_sub
        self.assertEqual(template_id, owner.SUBTYPE_BOUND_TEMPLATE)
        self.assertIsNone(target_schema)
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertIn(owner.SUBTYPE_BOUND_MECHANIC, mechanics)
        self.assertEqual(effects, (owner.subtype_count_free_cast_effect("spirit"),))
        self.assertEqual(
            owner.gy_free_spell_cast_exile_node_capabilities(
                effects=effects, target_schema=target_schema, mechanic_ids=mechanics
            ),
            owner.SUBTYPE_BOUND_DEPENDENCIES,
        )

        # Generalizes neutrally to any CR 205.3m creature subtype
        goblins_body = SUBTYPE_BOUND_BODY.replace("Spirits", "Goblins")
        compiled_gob = gy_free_spell_cast_exile_template(goblins_body, source_is_permanent=True)
        self.assertIsNotNone(compiled_gob)
        self.assertEqual(compiled_gob[1], (owner.subtype_count_free_cast_effect("goblin"),))

        # Curly apostrophes and omitted trailing period
        no_period = SUBTYPE_BOUND_BODY.rstrip(".")
        self.assertEqual(gy_free_spell_cast_exile_template(no_period, source_is_permanent=True), compiled_sub)

        # Variant 2: reflexive {X} payment + targeted exact-MV cast
        compiled_x = gy_free_spell_cast_exile_template(REFLEXIVE_X_BODY, source_is_permanent=True)
        self.assertIsNotNone(compiled_x)
        x_tpl, x_effects, x_schema, x_mechanics = compiled_x
        self.assertEqual(x_tpl, owner.REFLEXIVE_X_TEMPLATE)
        self.assertIsNone(x_schema)
        self.assertIn(owner.MECHANIC, x_mechanics)
        self.assertIn(owner.REFLEXIVE_X_MECHANIC, x_mechanics)
        self.assertEqual(x_effects, (owner.reflexive_paid_x_payment_effect(),))
        self.assertEqual(
            owner.gy_free_spell_cast_exile_node_capabilities(
                effects=x_effects, target_schema=x_schema, mechanic_ids=x_mechanics
            ),
            owner.REFLEXIVE_X_DEPENDENCIES,
        )

        # Trigger binding wrapper accepts battlefield permanent.enter.self only
        entry_binding = SimpleNamespace(event=SimpleNamespace(value="permanent.enter.self"), active_zone="battlefield")
        self.assertEqual(gy_free_spell_cast_exile_trigger_template(entry_binding, SUBTYPE_BOUND_BODY), compiled_sub)
        self.assertEqual(gy_free_spell_cast_exile_trigger_template(entry_binding, REFLEXIVE_X_BODY), compiled_x)

        wrong_event = SimpleNamespace(event=SimpleNamespace(value="creature.attacks"), active_zone="battlefield")
        wrong_zone = SimpleNamespace(event=SimpleNamespace(value="permanent.enter.self"), active_zone="graveyard")
        self.assertIsNone(gy_free_spell_cast_exile_trigger_template(wrong_event, SUBTYPE_BOUND_BODY))
        self.assertIsNone(gy_free_spell_cast_exile_trigger_template(wrong_zone, REFLEXIVE_X_BODY))

        # Non-permanent or unknown source fails closed
        self.assertIsNone(gy_free_spell_cast_exile_template(SUBTYPE_BOUND_BODY, source_is_permanent=False))
        self.assertIsNone(gy_free_spell_cast_exile_template(SUBTYPE_BOUND_BODY, source_is_permanent=None))
        self.assertIsNone(gy_free_spell_cast_exile_template(REFLEXIVE_X_BODY, source_is_permanent=False))
        self.assertIsNone(gy_free_spell_cast_exile_template(REFLEXIVE_X_BODY, source_is_permanent=None))

        # Negative nearby wordings fail closed
        bad_clauses = (
            "",
            SUBTYPE_BOUND_BODY.replace("from a graveyard", "from your graveyard"),
            SUBTYPE_BOUND_BODY.replace("without paying its mana cost", "paying its mana cost"),
            SUBTYPE_BOUND_BODY.replace("put into a graveyard", "put into your graveyard"),
            SUBTYPE_BOUND_BODY.replace("If that spell would be put into a graveyard, exile it instead.", ""),
            SUBTYPE_BOUND_BODY.replace("Spirits", "NotASubtype"),
            SUBTYPE_BOUND_BODY.replace("an instant or sorcery spell", "target instant or sorcery card"),
            SUBTYPE_BOUND_BODY + " Draw a card.",
            REFLEXIVE_X_BODY.replace("from a graveyard", "from your graveyard"),
            REFLEXIVE_X_BODY.replace("without paying its mana cost", ""),
            REFLEXIVE_X_BODY.replace("put into a graveyard", "put into your graveyard"),
            REFLEXIVE_X_BODY.replace("If that spell would be put into a graveyard, exile it instead.", ""),
            REFLEXIVE_X_BODY.replace("When you do,", "If you do,"),
            REFLEXIVE_X_BODY + " Draw a card.",
        )
        for bad in bad_clauses:
            with self.subTest(bad=bad):
                self.assertIsNone(gy_free_spell_cast_exile_template(bad, source_is_permanent=True))

    def test_pinned_oracle_records_match_both_neutral_variants(self) -> None:
        # Variant 1 oracle record
        try:
            rec1 = self.db.by_oracle_id(SUBTYPE_BOUND_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Record {SUBTYPE_BOUND_ORACLE_ID} not present in {self.db_path.name}")
        lines1 = [line.strip() for line in rec1.oracle_text.splitlines() if line.strip()]
        self.assertIn("Flying", lines1)
        self.assertIn(SUBTYPE_BOUND_LINE, lines1)
        _, body1 = SUBTYPE_BOUND_LINE.split(", ", 1)
        compiled1 = gy_free_spell_cast_exile_template(body1, source_is_permanent=True)
        self.assertIsNotNone(compiled1)
        self.assertEqual(compiled1[0], owner.SUBTYPE_BOUND_TEMPLATE)
        self.assertEqual(
            owner.gy_free_spell_cast_exile_node_capabilities(
                effects=compiled1[1], target_schema=compiled1[2], mechanic_ids=compiled1[3]
            ),
            owner.SUBTYPE_BOUND_DEPENDENCIES,
        )

        # Variant 2 oracle record
        try:
            rec2 = self.db.by_oracle_id(REFLEXIVE_X_ORACLE_ID)
        except KeyError:
            self.skipTest(f"Record {REFLEXIVE_X_ORACLE_ID} not present in {self.db_path.name}")
        lines2 = [line.strip() for line in rec2.oracle_text.splitlines() if line.strip()]
        self.assertIn("Flying", lines2)
        self.assertIn(REFLEXIVE_X_LINE, lines2)
        _, body2 = REFLEXIVE_X_LINE.split(", ", 1)
        compiled2 = gy_free_spell_cast_exile_template(body2, source_is_permanent=True)
        self.assertIsNotNone(compiled2)
        self.assertEqual(compiled2[0], owner.REFLEXIVE_X_TEMPLATE)
        self.assertEqual(
            owner.gy_free_spell_cast_exile_node_capabilities(
                effects=compiled2[1], target_schema=compiled2[2], mechanic_ids=compiled2[3]
            ),
            owner.REFLEXIVE_X_DEPENDENCIES,
        )

    def test_program_invariants_and_spec_mutations_fail_closed(self) -> None:
        sub_effect = owner.subtype_count_free_cast_effect("spirit")
        x_effect = owner.reflexive_paid_x_payment_effect()
        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "ability_id": "trigger:entry-gy-free-cast",
            "event_condition": None,
            "cost_schema": None,
            "target_schema": None,
            "trigger_limit": None,
            "handlers": (),
            "effects": (sub_effect,),
            "capability_dependencies": owner.SUBTYPE_BOUND_DEPENDENCIES,
            "coverage": (owner.MECHANIC, owner.SUBTYPE_BOUND_MECHANIC),
        }
        self.assertEqual(
            owner.gy_free_spell_cast_exile_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.SUBTYPE_BOUND_DEPENDENCIES,
        )
        self.assertEqual(
            owner.gy_free_spell_cast_exile_runtime_dependencies(
                SimpleNamespace(
                    **{
                        **base_program,
                        "effects": (x_effect,),
                        "capability_dependencies": owner.REFLEXIVE_X_DEPENDENCIES,
                        "coverage": (owner.MECHANIC, owner.REFLEXIVE_X_MECHANIC),
                    }
                )
            ),
            owner.REFLEXIVE_X_DEPENDENCIES,
        )

        # Mutations must fail closed
        for mutation in (
            {"event": "creature.attacks"},
            {"active_zone": "graveyard"},
            {"target_schema": {"count": 1}},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"effects": ({**sub_effect, "exile_on_graveyard": False},)},
            {"effects": ({**sub_effect, owner.FIELD: 99},)},
            {"effects": ({**sub_effect, "card": "bad"},)},
            {"effects": ({**x_effect, owner.PAYMENT_FIELD: 99},)},
            {"effects": ({**x_effect, "player": "A"},)},
            {"effects": ({**x_effect, "reflexive_program": {**x_effect["reflexive_program"], "target_schema": None}},)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.gy_free_spell_cast_exile_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Bound math checks
        self.assertTrue(owner.mana_value_matches_bound(0, "subtype_count_le", 0))
        self.assertTrue(owner.mana_value_matches_bound(2, "subtype_count_le", 2))
        self.assertFalse(owner.mana_value_matches_bound(3, "subtype_count_le", 2))
        self.assertTrue(owner.mana_value_matches_bound(0, "exact_paid_x", 0))
        self.assertTrue(owner.mana_value_matches_bound(3, "exact_paid_x", 3))
        self.assertFalse(owner.mana_value_matches_bound(2, "exact_paid_x", 3))
        with self.assertRaises(ValueError):
            owner.mana_value_matches_bound(True, "exact_paid_x", 1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            owner.bind_paid_x_target_schema(owner.paid_x_target_schema(), -1)


class GyFreeSpellCastExileEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.deck = DeckDefinition(
            "Graveyard free cast exile",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Island", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _resolve_top_spell(self, game) -> None:
        engine = game.engine
        for _ in range(10):
            if not engine.state.stack or engine.state.stack[-1].kind != "spell":
                return
            resolve_top_stack_item(engine)
            if engine.state.pending_decision is not None and engine.state.pending_decision.kind != "priority":
                decision = engine.state.pending_decision
                actor = decision.actors[0]
                if decision.kind == "scry":
                    res = game.act(f"pilot:{actor}", {"action_id": "scry", "keep": list(decision.context.get("cards", ())), "bottom": []})
                    self.assertTrue(res.ok, res.summary)
                else:
                    self.fail(f"Unexpected decision during test spell resolution: {decision.kind}")

    def test_subtype_count_own_and_opponent_gy_cast_and_exile_on_resolve(self) -> None:
        game = self.session(80501001)
        engine = game.engine
        spirit_one = self.add(engine, "Rattlechains", seat="A", ref="spirit-one")
        _non_spirit = self.add(engine, "Grizzly Bears", seat="A", ref="non-spirit")
        own_sorcery = self.add(engine, "Shock", seat="A", ref="own-mv1")
        opp_sorcery = self.add(engine, "Divination", seat="B", ref="opp-mv3")
        _move_to_graveyard(engine, own_sorcery)
        _move_to_graveyard(engine, opp_sorcery)
        self.checkpoint(game)

        trigger = _push_stub_trigger(engine, controller="A", source_card=spirit_one)
        effect = {**owner.subtype_count_free_cast_effect("spirit"), "player": "A"}

        # With only 1 Spirit controlled, MV 3 spell is NOT eligible; MV 1 own spell IS eligible
        spec = owner.parse_gy_free_spell_cast_exile_effect(effect, resolved=True)
        bound_val, opts = owner.eligible_gy_free_cast_options(engine, actor="A", spec=spec)
        self.assertEqual(bound_val, 1)
        eligible_refs = {card.ref for _, _, card in opts}
        self.assertIn(own_sorcery.ref, eligible_refs)
        self.assertNotIn(opp_sorcery.ref, eligible_refs)

        # Attempting to cast MV 3 spell fails closed with state hash preserved
        before_reject = authoritative_state_hash(game.state)
        with self.assertRaises(GameRuleError):
            owner.resolve_gy_free_spell_cast_exile(
                engine,
                effect,
                actor="A",
                selected_card_ref=opp_sorcery.ref,
                stack_item=trigger,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_reject)

        # Casting own MV 1 spell for free ignores timing, attaches exile rider, resolves -> EXILE
        res_own = owner.resolve_gy_free_spell_cast_exile(
            engine,
            effect,
            actor="A",
            selected_card_ref=own_sorcery.ref,
            response={"card": own_sorcery.ref, "targets": ["B"]},
            stack_item=trigger,
        )
        self.assertTrue(res_own.cast)
        self.assertTrue(res_own.exile_rider_attached)
        self.assertEqual(res_own.bound_value, 1)
        own_live = game.state.cards[own_sorcery.object_id]
        self.assertEqual(own_live.zone, "stack")
        self.assertIn(CAST_GRANT_RIDER_FIELD, own_live.annotations)
        rider = CastGrantRiderBinding.from_dict(own_live.annotations[CAST_GRANT_RIDER_FIELD])
        self.assertEqual(rider.rider, "graveyard_exile")
        self.assertEqual(rider.owner, "A")

        self._resolve_top_spell(game)
        own_after = game.state.cards[own_sorcery.object_id]
        self.assertEqual(own_after.zone, "exile")
        self.assertIn(own_sorcery.object_id, game.state.players["A"].zones["exile"])
        self.assertNotIn(own_sorcery.object_id, game.state.players["A"].zones["graveyard"])

        # Add 2 more Spirits (total = 3) -> opponent's MV 3 sorcery is now eligible during resolution
        self.add(engine, "Supreme Phantom", seat="A", ref="spirit-two")
        self.add(engine, "Mausoleum Wanderer", seat="A", ref="spirit-three")
        trigger2 = _push_stub_trigger(engine, controller="A", source_card=spirit_one)
        res_opp = owner.resolve_gy_free_spell_cast_exile(
            engine,
            effect,
            actor="A",
            selected_card_ref=opp_sorcery.ref,
            stack_item=trigger2,
        )
        self.assertTrue(res_opp.cast)
        self.assertEqual(res_opp.card_owner, "B")
        self.assertEqual(res_opp.bound_value, 3)
        self.assertEqual(game.state.cards[opp_sorcery.object_id].zone, "stack")

        self._resolve_top_spell(game)
        # Exile replacement applies to opponent's card (owner's exile zone, NOT B's graveyard!)
        self.assertEqual(game.state.cards[opp_sorcery.object_id].zone, "exile")
        self.assertIn(opp_sorcery.object_id, game.state.players["B"].zones["exile"])
        self.assertNotIn(opp_sorcery.object_id, game.state.players["B"].zones["graveyard"])
        self.assertNotIn(opp_sorcery.object_id, game.state.players["A"].zones["graveyard"])

    def test_subtype_count_countered_spell_still_exiled_own_and_opponent(self) -> None:
        game = self.session(80501002)
        engine = game.engine
        spirit = self.add(engine, "Rattlechains", seat="A", ref="spirit-ctr")
        own_spell = self.add(engine, "Opt", seat="A", ref="own-ctr-spell")
        opp_spell = self.add(engine, "Opt", seat="B", ref="opp-ctr-spell")
        _move_to_graveyard(engine, own_spell)
        _move_to_graveyard(engine, opp_spell)
        self.checkpoint(game)

        effect = {**owner.subtype_count_free_cast_effect("spirit"), "player": "A"}
        for target_spell, expected_owner in ((own_spell, "A"), (opp_spell, "B")):
            trigger = _push_stub_trigger(engine, controller="A", source_card=spirit)
            res = owner.resolve_gy_free_spell_cast_exile(
                engine,
                effect,
                actor="A",
                selected_card_ref=target_spell.ref,
                stack_item=trigger,
            )
            self.assertTrue(res.cast)
            self.assertEqual(res.card_owner, expected_owner)
            spell_item = next(
                item for item in engine.state.stack if item.kind == "spell" and item.card_object_id == target_spell.object_id
            )
            counter_stack_item(engine, spell_item.ref, reason="test counter", countered_by="B")
            self.assertEqual(target_spell.zone, "exile")
            self.assertIn(target_spell.object_id, game.state.players[expected_owner].zones["exile"])
            self.assertNotIn(target_spell.object_id, game.state.players[expected_owner].zones["graveyard"])

    def test_free_cast_enforces_x_zero_and_decline_no_eligible_are_clean_noops(self) -> None:
        game = self.session(80501003)
        engine = game.engine
        spirit = self.add(engine, "Rattlechains", seat="A", ref="spirit-x0")
        self.checkpoint(game)

        trigger = _push_stub_trigger(engine, controller="A", source_card=spirit)
        effect = {**owner.subtype_count_free_cast_effect("spirit"), "player": "A"}

        # Empty graveyards -> clean no-op
        hash_empty = authoritative_state_hash(game.state)
        empty_res = owner.resolve_gy_free_spell_cast_exile(
            engine, effect, actor="A", stack_item=trigger
        )
        self.assertTrue(empty_res.no_eligible)
        self.assertFalse(empty_res.cast)
        self.assertEqual(authoritative_state_hash(game.state), hash_empty)

        # Stage an {X}{R} sorcery (MV 1 in graveyard, X=0 on free cast)
        x_spell = self.add(engine, "Blaze", seat="A", ref="gy-blaze")
        _move_to_graveyard(engine, x_spell)
        hash_staged = authoritative_state_hash(game.state)

        # Decline -> clean no-op
        decline_res = owner.resolve_gy_free_spell_cast_exile(
            engine, effect, actor="A", response={"choice": "decline"}, stack_item=trigger
        )
        self.assertTrue(decline_res.declined)
        self.assertFalse(decline_res.cast)
        self.assertEqual(x_spell.zone, "graveyard")
        self.assertEqual(authoritative_state_hash(game.state), hash_staged)

        # Positive X, negative X, and bool X must all fail closed on free cast
        for bad_x in (2, -1, True):
            with self.subTest(bad_x=bad_x):
                with self.assertRaises(GameRuleError):
                    owner.resolve_gy_free_spell_cast_exile(
                        engine,
                        effect,
                        actor="A",
                        selected_card_ref=x_spell.ref,
                        response={"choice": "cast", "card": x_spell.ref, "x": bad_x, "targets": ["B"]},
                        stack_item=trigger,
                    )
                self.assertEqual(authoritative_state_hash(game.state), hash_staged)

        # Explicit x=0 is accepted on free cast
        ok_res = owner.resolve_gy_free_spell_cast_exile(
            engine,
            effect,
            actor="A",
            selected_card_ref=x_spell.ref,
            response={"choice": "cast", "card": x_spell.ref, "x": 0, "targets": ["B"]},
            stack_item=trigger,
        )
        self.assertTrue(ok_res.cast)
        self.assertEqual(game.state.cards[x_spell.object_id].zone, "stack")

    def test_reflexive_x_zero_decline_mv_mismatch_and_opponent_gy_cast_exile(self) -> None:
        game = self.session(80501004)
        engine = game.engine
        _stage_generic_mana_sources(self, engine, "A", 4, "rx")
        source = self.add(engine, "Grizzly Bears", seat="A", ref="rx-src")
        zero_mv_spell = self.add(engine, "Ancestral Vision", seat="A", ref="gy-mv0")
        opp_mv1_spell = self.add(engine, "Opt", seat="B", ref="opp-gy-mv1")
        opp_mv3_spell = self.add(engine, "Divination", seat="B", ref="opp-gy-mv3")
        _move_to_graveyard(engine, zero_mv_spell)
        _move_to_graveyard(engine, opp_mv1_spell)
        _move_to_graveyard(engine, opp_mv3_spell)
        self.checkpoint(game)

        payment_effect = owner.reflexive_paid_x_payment_effect()
        parent = _push_stub_trigger(engine, controller="A", source_card=source, label="rx-entry")
        initial_stack_len = len(engine.state.stack)
        base_hash = authoritative_state_hash(game.state)

        # Decline skips reflexive trigger completely and preserves state hash
        declined = owner.resolve_optional_x_gy_free_cast_payment(
            engine, payment_effect, actor="A", parent_stack_item=parent, pay=False
        )
        self.assertFalse(declined.paid)
        self.assertFalse(declined.reflexive_queued)
        self.assertEqual(len(engine.state.stack), initial_stack_len)
        self.assertEqual(authoritative_state_hash(game.state), base_hash)

        # Decline with positive X rejected
        with self.assertRaises(GameRuleError):
            owner.resolve_optional_x_gy_free_cast_payment(
                engine, payment_effect, actor="A", parent_stack_item=parent, pay=False, x_amount=2
            )
        self.assertEqual(authoritative_state_hash(game.state), base_hash)

        # Negative, bool, and unpayable X rejected with full rollback
        for bad_x in (-1, True, 99):
            with self.subTest(bad_x=bad_x):
                with self.assertRaises(GameRuleError):
                    owner.resolve_optional_x_gy_free_cast_payment(
                        engine, payment_effect, actor="A", parent_stack_item=parent, pay=True, x_amount=bad_x
                    )
                self.assertEqual(authoritative_state_hash(game.state), base_hash)

        # MV mismatch: paying X=2 cannot target MV 1 or MV 3 card, and no mana is spent
        for mismatched in (opp_mv1_spell.ref, opp_mv3_spell.ref):
            with self.subTest(mismatched=mismatched):
                with self.assertRaises(GameRuleError):
                    owner.resolve_optional_x_gy_free_cast_payment(
                        engine,
                        payment_effect,
                        actor="A",
                        parent_stack_item=parent,
                        pay=True,
                        x_amount=2,
                        target_ref=mismatched,
                    )
                self.assertEqual(authoritative_state_hash(game.state), base_hash)

        # No legal target for X=2 -> payment completes with no_legal_targets=True and NO reflexive queued
        no_target_res = owner.resolve_optional_x_gy_free_cast_payment(
            engine, payment_effect, actor="A", parent_stack_item=parent, pay=True, x_amount=2
        )
        self.assertTrue(no_target_res.paid)
        self.assertTrue(no_target_res.no_legal_targets)
        self.assertFalse(no_target_res.reflexive_queued)
        self.assertEqual(no_target_res.mana_paid, 2)

        # X=0 IS LEGAL: spends 0 mana, queues reflexive trigger targeting MV 0 Ancestral Vision -> casts free -> EXILE
        zero_res = owner.resolve_optional_x_gy_free_cast_payment(
            engine,
            payment_effect,
            actor="A",
            parent_stack_item=parent,
            pay=True,
            x_amount=0,
            target_ref=zero_mv_spell.ref,
        )
        self.assertTrue(zero_res.paid)
        self.assertEqual(zero_res.paid_x, 0)
        self.assertEqual(zero_res.mana_paid, 0)
        self.assertTrue(zero_res.reflexive_queued)
        begin_pending_trigger_batch(engine)
        reflexive_zero = next(item for item in engine.state.stack if item.ref == zero_res.reflexive_ref)
        self.assertEqual(tuple(reflexive_zero.targets), (zero_mv_spell.ref,))
        self.assertEqual(reflexive_zero.context[owner.PAID_X_CONTEXT_FIELD], 0)
        cast_zero = owner.resolve_gy_free_spell_cast_exile(
            engine,
            reflexive_zero.context["dynamic_effects"][0],
            actor="A",
            response={"card": zero_mv_spell.ref, "targets": ["A"]},
            stack_item=reflexive_zero,
        )
        self.assertTrue(cast_zero.cast)
        self.assertTrue(cast_zero.exile_rider_attached)
        self._resolve_top_spell(game)
        self.assertEqual(game.state.cards[zero_mv_spell.object_id].zone, "exile")
        self.assertNotIn(zero_mv_spell.object_id, game.state.players["A"].zones["graveyard"])

        # X=1 from opponent's graveyard (MV 1 Opt): pays {1}, casts for free, countered -> still EXILED to B's exile!
        one_res = owner.resolve_optional_x_gy_free_cast_payment(
            engine,
            payment_effect,
            actor="A",
            parent_stack_item=parent,
            pay=True,
            x_amount=1,
            target_ref=opp_mv1_spell.ref,
        )
        self.assertTrue(one_res.paid)
        self.assertEqual(one_res.paid_x, 1)
        self.assertEqual(one_res.mana_paid, 1)
        self.assertTrue(one_res.reflexive_queued)
        begin_pending_trigger_batch(engine)
        reflexive_one = next(item for item in engine.state.stack if item.ref == one_res.reflexive_ref)
        cast_one = owner.resolve_gy_free_spell_cast_exile(
            engine,
            reflexive_one.context["dynamic_effects"][0],
            actor="A",
            stack_item=reflexive_one,
        )
        self.assertTrue(cast_one.cast)
        self.assertEqual(cast_one.card_owner, "B")
        spell_item = next(
            item for item in engine.state.stack if item.kind == "spell" and item.card_object_id == opp_mv1_spell.object_id
        )
        counter_stack_item(engine, spell_item.ref, reason="test counter opp", countered_by="B")
        self.assertEqual(game.state.cards[opp_mv1_spell.object_id].zone, "exile")
        self.assertIn(opp_mv1_spell.object_id, game.state.players["B"].zones["exile"])
        self.assertNotIn(opp_mv1_spell.object_id, game.state.players["B"].zones["graveyard"])

    def test_security_rollback_mutation_privacy_and_replay(self) -> None:
        game = self.session(80501005)
        engine = game.engine
        spirit = self.add(engine, "Rattlechains", seat="A", ref="sec-spirit")
        gy_spell = self.add(engine, "Opt", seat="A", ref="sec-opt")
        _move_to_graveyard(engine, gy_spell)
        self.checkpoint(game)

        before_hash = authoritative_state_hash(game.state)
        # Verify replay(load=True) hash matches cleanly on the checkpointed state before staging stub triggers
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        effect = {**owner.subtype_count_free_cast_effect("spirit"), "player": "A"}
        trigger = _push_stub_trigger(engine, controller="A", source_card=spirit)
        hash_with_trigger = authoritative_state_hash(game.state)

        # Wrong actor rejected with exact state hash preserved
        with self.assertRaises(GameRuleError):
            owner.resolve_gy_free_spell_cast_exile(
                engine,
                effect,
                actor="B",
                selected_card_ref=gy_spell.ref,
                stack_item=trigger,
            )
        self.assertEqual(authoritative_state_hash(game.state), hash_with_trigger)

        # Mutated fingerprint and stale logical_object_id fail closed
        spec = owner.parse_gy_free_spell_cast_exile_effect(effect, resolved=True)
        _, pairs = owner.eligible_gy_free_cast_options(engine, actor="A", spec=spec)
        good_fp = owner.gy_free_cast_options_fingerprint(tuple(pub for pub, _, _ in pairs))
        with self.assertRaises(GameRuleError):
            owner.commit_gy_free_spell_cast_exile(
                engine,
                actor="A",
                source_ref=trigger.ref,
                card=gy_spell,
                logical_object_id=gy_spell.logical_object_id,
                options_fingerprint="0" * 64,
                response={"card": gy_spell.ref},
                option_pairs=pairs,
            )
        self.assertEqual(authoritative_state_hash(game.state), hash_with_trigger)
        with self.assertRaises(GameRuleError):
            owner.commit_gy_free_spell_cast_exile(
                engine,
                actor="A",
                source_ref=trigger.ref,
                card=gy_spell,
                logical_object_id="stale-incarnation",
                options_fingerprint=good_fp,
                response={"card": gy_spell.ref},
                option_pairs=pairs,
            )
        self.assertEqual(authoritative_state_hash(game.state), hash_with_trigger)

        # Privacy: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        self.assertEqual(authoritative_state_hash(game.state), hash_with_trigger)


if __name__ == "__main__":
    unittest.main()
