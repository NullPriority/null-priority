"""Focused tests for neutral cast-entry cycling graveyard batch return."""

from __future__ import annotations

import json
import os
from pathlib import Path
import sqlite3
from types import SimpleNamespace
import unittest

from common import packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.carddb import CardDatabase
from quorune.compiler.cycling_gy_batch_return_templates import (
    cycling_gy_batch_return_body_template,
    cycling_gy_batch_return_template,
    cycling_gy_batch_return_trigger_template,
    oracle_text_has_cycling_ability,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.record import authoritative_state_hash, replay_record
from quorune.rules import cycling_gy_batch_return as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.source_entry_cast_information import (
    CastSpellReceipt,
    EntryCastInformation,
    SOURCE_ENTRY_CAST_COVERAGE,
    source_entry_cast_condition,
)

EXACT_TRIGGER_LINE = (
    "When this creature enters, if you cast it, return any number of target permanent cards "
    "with cycling abilities from your graveyard to the battlefield."
)
EXACT_GUARDED_BODY = (
    "if you cast it, return any number of target permanent cards "
    "with cycling abilities from your graveyard to the battlefield."
)
EXACT_BODY = (
    "return any number of target permanent cards "
    "with cycling abilities from your graveyard to the battlefield."
)


def _active_card_db_path() -> Path:
    env = os.environ.get("MTG_CARD_DB")
    if env:
        return Path(env)
    return resolve_pinned_card_db()


def _cast_info(card, *, caster: str | None, origin: str = "hand", origin_owner: str = "A") -> dict:
    src = ContinuousObjectIdentity(card.object_id, card.logical_object_id)
    if caster is None:
        return EntryCastInformation(src, None).to_dict()
    receipt = CastSpellReceipt(
        caster=caster,
        origin=origin,
        origin_owner=origin_owner,
        stack_ref=f"stack:{card.object_id}",
        stack_logical_object_id=f"{card.object_id}@0",
    )
    return EntryCastInformation(src, receipt).to_dict()


def _pick_fixture_cards(db_path: Path) -> dict[str, str]:
    queries = {
        "creature_cycling": (
            "SELECT name FROM cards WHERE type_line LIKE 'Creature%' "
            "AND lower(keywords_json) LIKE '%\"cycling\"%' "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
        "land_basic_landcycling": (
            "SELECT name FROM cards WHERE type_line LIKE 'Land%' "
            "AND lower(keywords_json) LIKE '%basic landcycling%' "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
        "creature_typecycling": (
            "SELECT name FROM cards WHERE type_line LIKE '%Creature%' "
            "AND (lower(keywords_json) LIKE '%plainscycling%' "
            "OR lower(keywords_json) LIKE '%forestcycling%' "
            "OR lower(keywords_json) LIKE '%swampcycling%' "
            "OR lower(keywords_json) LIKE '%mountaincycling%' "
            "OR lower(keywords_json) LIKE '%islandcycling%' "
            "OR lower(keywords_json) LIKE '%basic landcycling%') "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
        "enchantment_cycling": (
            "SELECT name FROM cards WHERE type_line LIKE 'Enchantment%' "
            "AND lower(keywords_json) LIKE '%\"cycling\"%' "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
        "instant_cycling": (
            "SELECT name FROM cards WHERE type_line = 'Instant' "
            "AND lower(keywords_json) LIKE '%\"cycling\"%' "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
        "plain_creature": (
            "SELECT name FROM cards WHERE type_line LIKE 'Creature%' "
            "AND lower(keywords_json) NOT LIKE '%cycling%' "
            "AND lower(oracle_text) NOT LIKE '%cycling%' "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
        "mentions_cycling_no_ability": (
            "SELECT name FROM cards WHERE type_line LIKE '%Creature%' "
            "AND lower(keywords_json) NOT LIKE '%cycling%' "
            "AND lower(oracle_text) LIKE '%with cycling abilities%' "
            "AND layout = 'normal' ORDER BY name LIMIT 1"
        ),
    }
    found: dict[str, str] = {}
    conn = sqlite3.connect(f"{db_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        for key, sql in queries.items():
            row = conn.execute(sql).fetchone()
            if row is not None:
                found[key] = str(row[0])
    finally:
        conn.close()
    return found


class CyclingGyBatchReturnUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.addClassCleanup(cls.db.close)

    def test_template_compilation_and_negative_wordings_cycling_gy_batch_return(self) -> None:
        compiled = cycling_gy_batch_return_template(EXACT_TRIGGER_LINE, source_is_permanent=True)
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual(template_id, owner.TEMPLATE)
        self.assertEqual(
            effects,
            (owner.cycling_gy_batch_return_effect(controller="$controller", require_cast=True),),
        )
        self.assertEqual(target_schema, owner.cycling_gy_batch_return_target_schema())
        self.assertIn(owner.MECHANIC, mechanics)
        self.assertEqual(
            owner.cycling_gy_batch_return_node_capabilities(effects, target_schema),
            owner.DEPENDENCIES,
        )

        # Guarded body without pre-parsed condition
        self.assertEqual(
            cycling_gy_batch_return_body_template(EXACT_GUARDED_BODY, source_is_permanent=True),
            compiled,
        )
        # Unguarded body paired with exact plain intervening-if condition
        self.assertEqual(
            cycling_gy_batch_return_body_template(
                EXACT_BODY,
                condition=source_entry_cast_condition(),
                source_is_permanent=True,
            ),
            compiled,
        )
        # Trigger binding wrapper
        good_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="battlefield",
            event_condition=source_entry_cast_condition(),
        )
        self.assertEqual(cycling_gy_batch_return_trigger_template(good_binding, EXACT_BODY), compiled)
        bad_event_binding = SimpleNamespace(
            event=SimpleNamespace(value="step.begin"),
            active_zone="battlefield",
            event_condition=source_entry_cast_condition(),
        )
        self.assertIsNone(cycling_gy_batch_return_trigger_template(bad_event_binding, EXACT_BODY))
        bad_zone_binding = SimpleNamespace(
            event=SimpleNamespace(value="permanent.enter.self"),
            active_zone="graveyard",
            event_condition=source_entry_cast_condition(),
        )
        self.assertIsNone(cycling_gy_batch_return_trigger_template(bad_zone_binding, EXACT_BODY))

        # Restricted cast conditions fail closed
        for bad_condition in (
            None,
            source_entry_cast_condition(origin="hand"),
            source_entry_cast_condition(any_caster=True, spent_color="W"),
            source_entry_cast_condition(any_caster=True, paid_treasure=True),
        ):
            with self.subTest(bad_condition=bad_condition):
                self.assertIsNone(
                    cycling_gy_batch_return_body_template(
                        EXACT_BODY,
                        condition=bad_condition,
                        source_is_permanent=True,
                    )
                )

        # Non-permanent / unknown source fails closed
        self.assertIsNone(cycling_gy_batch_return_template(EXACT_TRIGGER_LINE, source_is_permanent=False))
        self.assertIsNone(cycling_gy_batch_return_template(EXACT_TRIGGER_LINE, source_is_permanent=None))

        # Negative nearby wordings fail closed
        bad_lines = (
            "",
            "When this creature enters, return any number of target permanent cards with cycling abilities from your graveyard to the battlefield.",
            "When this creature enters, if you cast it from your hand, return any number of target permanent cards with cycling abilities from your graveyard to the battlefield.",
            "When this creature enters, if you cast it, return up to two target permanent cards with cycling abilities from your graveyard to the battlefield.",
            "When this creature enters, if you cast it, return target permanent card with a cycling ability from your graveyard to the battlefield.",
            "When this creature enters, if you cast it, return any number of target cards with cycling abilities from your graveyard to the battlefield.",
            "When this creature enters, if you cast it, return any number of target nonland permanent cards with cycling abilities from your graveyard to the battlefield.",
            "When this creature enters, if you cast it, return any number of target creature cards with cycling abilities from your graveyard to the battlefield.",
            "When this creature enters, if you cast it, return any number of target permanent cards with cycling abilities from your graveyard to your hand.",
            "When this creature enters, if you cast it, return any number of target permanent cards with cycling abilities from an opponent's graveyard to the battlefield.",
            "When this creature enters, if you cast it, return any number of target permanent cards with cycling abilities from your graveyard to the battlefield tapped.",
            "When this creature enters, if you cast it, return any number of target permanent cards with cycling abilities from your graveyard to the battlefield, then draw a card.",
        )
        for bad in bad_lines:
            with self.subTest(bad=bad):
                self.assertIsNone(cycling_gy_batch_return_template(bad, source_is_permanent=True))

    def test_program_spec_and_mutation_invariants(self) -> None:
        effect = owner.cycling_gy_batch_return_effect()
        schema = owner.cycling_gy_batch_return_target_schema()
        base_program = {
            "event": "permanent.enter.self",
            "active_zone": "battlefield",
            "ability_id": "test:cast-entry-cycling-return",
            "event_condition": source_entry_cast_condition(),
            "cost_schema": None,
            "target_schema": schema,
            "trigger_limit": None,
            "handlers": (),
            "effects": (effect,),
            "coverage": ("intervening_condition", SOURCE_ENTRY_CAST_COVERAGE),
            "capability_dependencies": owner.DEPENDENCIES,
        }
        self.assertEqual(
            owner.cycling_gy_batch_return_runtime_dependencies(SimpleNamespace(**base_program)),
            owner.DEPENDENCIES,
        )
        # Every structural mutation must fail closed with ValueError
        for mutation in (
            {"event": "permanent.enter"},
            {"active_zone": "graveyard"},
            {"event_condition": None},
            {"event_condition": source_entry_cast_condition(origin="hand")},
            {"coverage": ("intervening_condition",)},
            {"coverage": (SOURCE_ENTRY_CAST_COVERAGE,)},
            {"cost_schema": {"tap": True}},
            {"trigger_limit": 1},
            {"handlers": ("extra",)},
            {"target_schema": {**schema, "owner_relation": "opponent"}},
            {"target_schema": {**schema, "min_count": 1}},
            {"target_schema": {**schema, "max_count": 2}},
            {"target_schema": {**schema, "has_cycling_ability": False}},
            {"effects": ({**effect, "extra": True},)},
            {"effects": ({**effect, owner.FIELD: 99},)},
            {"effects": (owner.cycling_gy_batch_return_effect(controller="A"),)},
        ):
            with self.subTest(mutation=mutation):
                with self.assertRaises(ValueError):
                    owner.cycling_gy_batch_return_runtime_dependencies(
                        SimpleNamespace(**{**base_program, **mutation})
                    )

        # Spec constructor rejects unsupported fields
        for bad_kwargs in (
            {"destination": "hand"},
            {"owner_relation": "opponent"},
            {"min_targets": 1},
            {"controller": ""},
            {"require_cast": 1},
        ):
            with self.subTest(bad_kwargs=bad_kwargs):
                with self.assertRaises(ValueError):
                    owner.CyclingGyBatchReturnSpec(**bad_kwargs)

    def test_cycling_ability_text_precision(self) -> None:
        self.assertTrue(oracle_text_has_cycling_ability("Cycling {2} ({2}, Discard this card: Draw a card.)"))
        self.assertTrue(oracle_text_has_cycling_ability("Flying\nBasic landcycling {1}{W}"))
        self.assertTrue(oracle_text_has_cycling_ability("Plainscycling {2}"))
        self.assertTrue(oracle_text_has_cycling_ability("Cycling—Sacrifice a land"))
        self.assertTrue(oracle_text_has_cycling_ability("Madness {R}, cycling {1}{R}, kicker {2}{R}"))
        # Rules text mentioning cycling without granting a cycling ability must be rejected
        self.assertFalse(
            oracle_text_has_cycling_ability(
                "Cycling abilities you activate cost {2} less to activate."
            )
        )
        self.assertFalse(oracle_text_has_cycling_ability(EXACT_TRIGGER_LINE))
        self.assertFalse(
            oracle_text_has_cycling_ability(
                "You may cast spells that have a cycling ability from your graveyard."
            )
        )
        self.assertFalse(
            oracle_text_has_cycling_ability(
                "Each creature card in your hand has cycling {1}{U}."
            )
        )


class CyclingGyBatchReturnEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from quorune.deck import DeckDefinition, DeckEntry

        cls.db_path = _active_card_db_path()
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(cls.db_path)
        cls.fixtures = _pick_fixture_cards(cls.db_path)
        cls.deck = DeckDefinition(
            "Cycling graveyard batch return",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _put_in_gy(self, engine, card_name: str, *, seat: str, ref: str):
        card = self.add(engine, card_name, seat=seat, ref=ref)
        engine.move_card(card.object_id, "graveyard", reason="fixture setup")
        return card

    def _require_fixtures(self, *keys: str) -> dict[str, str]:
        missing = [k for k in keys if k not in self.fixtures]
        if missing:
            self.skipTest(f"Missing fixture card categories in {self.db_path.name}: {missing}")
        return self.fixtures

    def test_positive_zero_and_multi_targets_including_landcycling(self) -> None:
        fx = self._require_fixtures(
            "creature_cycling",
            "land_basic_landcycling",
            "enchantment_cycling",
            "plain_creature",
        )
        game = self.session(80402001)
        source = self.add(game.engine, fx["plain_creature"], seat="A", ref="src-cast")
        cyc_creature = self._put_in_gy(game.engine, fx["creature_cycling"], seat="A", ref="gy-cyc-creature")
        cyc_land = self._put_in_gy(game.engine, fx["land_basic_landcycling"], seat="A", ref="gy-cyc-land")
        cyc_ench = self._put_in_gy(game.engine, fx["enchantment_cycling"], seat="A", ref="gy-cyc-ench")
        self.checkpoint(game)
        effect = owner.cycling_gy_batch_return_effect()
        cast_info = _cast_info(source, caster="A")

        # 0 targets is legal and produces a clean no-op
        before_hash = authoritative_state_hash(game.state)
        zero_res = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(),
            source_card=source,
            entry_cast_information=cast_info,
        )
        self.assertFalse(zero_res.skipped_not_cast)
        self.assertFalse(zero_res.all_targets_fizzled)
        self.assertEqual(zero_res.returned_refs, ())
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Multi-target return (creature cycling + basic landcycling land + enchantment cycling)
        res = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(cyc_creature.ref, cyc_land.ref, cyc_ench.ref),
            source_card=source,
            entry_cast_information=cast_info,
        )
        self.assertFalse(res.skipped_not_cast)
        self.assertFalse(res.all_targets_fizzled)
        self.assertEqual(set(res.returned_refs), {cyc_creature.ref, cyc_land.ref, cyc_ench.ref})
        self.assertEqual(res.fizzled_refs, ())
        for card in (cyc_creature, cyc_land, cyc_ench):
            self.assertEqual(card.zone, "battlefield")
            self.assertEqual(card.controller, "A")
            self.assertEqual(res.destination_by_ref[card.ref], "battlefield")
            self.assertNotIn(card.object_id, game.state.players["A"].zones["graveyard"])

    def test_negative_not_cast_and_cast_by_other_player_are_noops(self) -> None:
        fx = self._require_fixtures("creature_cycling", "plain_creature")
        game = self.session(80402002)
        source = self.add(game.engine, fx["plain_creature"], seat="A", ref="src-not-cast")
        cyc_creature = self._put_in_gy(game.engine, fx["creature_cycling"], seat="A", ref="gy-stays")
        self.checkpoint(game)
        effect = owner.cycling_gy_batch_return_effect()
        before_hash = authoritative_state_hash(game.state)

        # Not cast (e.g., blinked/reanimated/put onto battlefield directly)
        not_cast_res = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(cyc_creature.ref,),
            source_card=source,
            entry_cast_information=_cast_info(source, caster=None),
        )
        self.assertTrue(not_cast_res.skipped_not_cast)
        self.assertEqual(not_cast_res.returned_refs, ())
        self.assertEqual(cyc_creature.zone, "graveyard")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Cast by another player fails intervening-if for controller A
        other_cast_res = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(cyc_creature.ref,),
            source_card=source,
            entry_cast_information=_cast_info(source, caster="B", origin_owner="A"),
        )
        self.assertTrue(other_cast_res.skipped_not_cast)
        self.assertEqual(other_cast_res.returned_refs, ())
        self.assertEqual(cyc_creature.zone, "graveyard")
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Missing cast info fails closed with GameRuleError
        with self.assertRaises(GameRuleError):
            owner.resolve_cycling_gy_batch_return(
                game.engine,
                effect,
                actor="A",
                target_refs=(cyc_creature.ref,),
                source_card=source,
                entry_cast_information=None,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_negative_illegal_targets_rejected_with_full_rollback(self) -> None:
        fx = self._require_fixtures(
            "creature_cycling",
            "instant_cycling",
            "plain_creature",
        )
        game = self.session(80402003)
        source = self.add(game.engine, fx["plain_creature"], seat="A", ref="src-illegal")
        legal = self._put_in_gy(game.engine, fx["creature_cycling"], seat="A", ref="gy-legal")
        instant_cyc = self._put_in_gy(game.engine, fx["instant_cycling"], seat="A", ref="gy-instant-cyc")
        no_cyc = self._put_in_gy(game.engine, fx["plain_creature"], seat="A", ref="gy-no-cyc")
        opp_gy = self._put_in_gy(game.engine, fx["creature_cycling"], seat="B", ref="gy-opp-cyc")
        if "mentions_cycling_no_ability" in fx:
            mention_only = self._put_in_gy(
                game.engine,
                fx["mentions_cycling_no_ability"],
                seat="A",
                ref="gy-mention-only",
            )
        else:
            mention_only = None
        self.checkpoint(game)
        effect = owner.cycling_gy_batch_return_effect()
        cast_info = _cast_info(source, caster="A")
        before_hash = authoritative_state_hash(game.state)

        bad_batches = [
            (instant_cyc.ref,),
            (no_cyc.ref,),
            (opp_gy.ref,),
            (legal.ref, instant_cyc.ref),  # mixed legal + illegal must reject atomically
            (legal.ref, legal.ref),        # duplicate target ref rejected
            ("nonexistent-ref",),
        ]
        if mention_only is not None:
            bad_batches.append((mention_only.ref,))

        for batch in bad_batches:
            with self.subTest(batch=batch):
                with self.assertRaises(GameRuleError):
                    owner.resolve_cycling_gy_batch_return(
                        game.engine,
                        effect,
                        actor="A",
                        target_refs=batch,
                        source_card=source,
                        entry_cast_information=cast_info,
                    )
                self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Wrong actor rejected with full rollback
        with self.assertRaises(GameRuleError):
            owner.resolve_cycling_gy_batch_return(
                game.engine,
                effect,
                actor="B",
                target_refs=(legal.ref,),
                source_card=source,
                entry_cast_information=cast_info,
                stack_item=SimpleNamespace(controller="A"),
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

    def test_partial_fizzle_and_full_fizzle_on_revalidation(self) -> None:
        fx = self._require_fixtures("creature_cycling", "land_basic_landcycling", "plain_creature")
        game = self.session(80402004)
        source = self.add(game.engine, fx["plain_creature"], seat="A", ref="src-fizzle")
        stays = self._put_in_gy(game.engine, fx["creature_cycling"], seat="A", ref="gy-stays-legal")
        leaves = self._put_in_gy(game.engine, fx["land_basic_landcycling"], seat="A", ref="gy-leaves")
        snapshot = {
            stays.ref: stays.logical_object_id,
            leaves.ref: leaves.logical_object_id,
        }
        # Simulate graveyard hate exiling one target before resolution
        game.engine.move_card(leaves.object_id, "exile", reason="graveyard hate before resolution")
        self.checkpoint(game)
        effect = owner.cycling_gy_batch_return_effect()
        cast_info = _cast_info(source, caster="A")

        partial = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(stays.ref, leaves.ref),
            source_card=source,
            entry_cast_information=cast_info,
            announcement_snapshot=snapshot,
        )
        self.assertFalse(partial.all_targets_fizzled)
        self.assertEqual(partial.returned_refs, (stays.ref,))
        self.assertEqual(partial.fizzled_refs, (leaves.ref,))
        self.assertEqual(stays.zone, "battlefield")
        self.assertEqual(leaves.zone, "exile")

        # Full fizzle when the only remaining target is gone / changed incarnation
        stale_snapshot = {stays.ref: f"{stays.object_id}@999"}
        full = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(stays.ref,),
            source_card=source,
            entry_cast_information=cast_info,
            announcement_snapshot=stale_snapshot,
        )
        self.assertTrue(full.all_targets_fizzled)
        self.assertEqual(full.returned_refs, ())
        self.assertEqual(full.fizzled_refs, (stays.ref,))

    def test_multiplayer_privacy_and_replay(self) -> None:
        fx = self._require_fixtures("creature_cycling", "plain_creature")
        game = self.session(80402005)
        source = self.add(game.engine, fx["plain_creature"], seat="A", ref="src-mp")
        own_cyc = self._put_in_gy(game.engine, fx["creature_cycling"], seat="A", ref="gy-a-cyc")
        opp_cyc = self._put_in_gy(game.engine, fx["creature_cycling"], seat="B", ref="gy-b-cyc")
        self.checkpoint(game)
        before_hash = authoritative_state_hash(game.state)
        effect = owner.cycling_gy_batch_return_effect()
        cast_info = _cast_info(source, caster="A")

        # Seat A cannot pull seat B's graveyard card
        with self.assertRaises(GameRuleError):
            owner.resolve_cycling_gy_batch_return(
                game.engine,
                effect,
                actor="A",
                target_refs=(opp_cyc.ref,),
                source_card=source,
                entry_cast_information=cast_info,
            )
        self.assertEqual(authoritative_state_hash(game.state), before_hash)

        # Privacy: unrelated hand cards remain redacted from opponents and spectators
        for principal in ("pilot:B", "spectator"):
            packet_text = json.dumps(packet_without_decision_capability(game.packet(principal, full=True)))
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        # Record replay(load=True) preserves exact authoritative_state_hash
        replayed = self.replay(game, load=True)
        self.assertEqual(authoritative_state_hash(replayed.state), before_hash)

        # Positive resolution leaves B's graveyard untouched
        res = owner.resolve_cycling_gy_batch_return(
            game.engine,
            effect,
            actor="A",
            target_refs=(own_cyc.ref,),
            source_card=source,
            entry_cast_information=cast_info,
        )
        self.assertEqual(res.returned_refs, (own_cyc.ref,))
        self.assertEqual(own_cyc.zone, "battlefield")
        self.assertEqual(own_cyc.controller, "A")
        self.assertEqual(opp_cyc.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
