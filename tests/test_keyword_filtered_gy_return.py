"""Focused tests for neutral keyword-filtered own-graveyard return to hand."""

from __future__ import annotations

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import ROOT, packet_without_decision_capability, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from quorune.ability_fragments import CURRENT_ABILITY_FRAGMENT_COVERAGE
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.compiler.keyword_filtered_gy_return_templates import (
    keyword_filtered_gy_return_effect_template,
    keyword_filtered_gy_return_result,
    keyword_filtered_gy_return_template,
    parse_keyword_filtered_gy_return_body,
)
from quorune.errors import GameRuleError
from quorune.model import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.return_to_hand import ReturnToHandError, return_graveyard_card_to_owner_hand
from quorune.rules import keyword_filtered_gy_return as owner
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.event_player_targets import is_source_combat_damage_player_binding
from quorune.rules.graveyard_card_targets import GraveyardReturnScope
from quorune.semantics import SemanticProgram
from quorune.trigger_processing import (
    begin_pending_trigger_target_selection,
    place_trigger_items,
)
from quorune.zone_transitions import ZoneTransitionOwner
from scripts.build_test_database import build_fixture_database

ACTIVE_DB = resolve_pinned_card_db()
TARGET_ORACLE_ID = "c5054364-2a19-4b70-869b-94d48b7b12c0"
MUTATE_CREATURE_ORACLE_ID = "3dfb0c0a-b68f-43b9-8475-28d0192fc4ed"
SECOND_MUTATE_ORACLE_ID = "4c6c8155-efa0-4c22-b255-34974a80c496"
VANILLA_CREATURE_ORACLE_ID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"

EXACT_BODY = "return target creature card with mutate from your graveyard to your hand."
EXACT_TRIGGER_LINE = (
    "Whenever this creature deals combat damage to a player, "
    "return target creature card with mutate from your graveyard to your hand."
)

MUTATE_SPEC = owner.KeywordFilteredGraveyardReturnSpec(
    keyword="mutate",
    types_any=("creature",),
)


def _make_program(
    registry=None,
    *,
    spec: owner.KeywordFilteredGraveyardReturnSpec = MUTATE_SPEC,
    event: str = owner.COMBAT_DAMAGE_EVENT,
    active_zone: str = owner.ACTIVE_ZONE,
    event_condition=None,
    **overrides,
) -> SemanticProgram:
    if registry is None:
        registry = load_default_capability_registry()
    if event_condition is None and event == owner.COMBAT_DAMAGE_EVENT:
        event_condition = dict(owner.COMBAT_DAMAGE_PLAYER_CONDITION)
    default_deps = (
        owner.COMBAT_TRIGGER_DEPENDENCIES
        if event == owner.COMBAT_DAMAGE_EVENT
        else owner.DEPENDENCIES
    )
    deps = list(overrides.pop("capability_dependencies", default_deps))
    closure = overrides.pop(
        "capability_closure",
        registry.closure(deps, profile="traditional").to_dict(),
    )
    defaults = {
        "key": "test:keyword-filtered-gy-return",
        "oracle_id": "test-neutral-oracle-id",
        "ability_id": "front:n3",
        "version": 1,
        "label": "Keyword-filtered graveyard return",
        "active_zone": active_zone,
        "event": event,
        "event_condition": event_condition,
        "effects": [owner.keyword_filtered_gy_return_effect()],
        "handlers": [],
        "target_schema": owner.keyword_filtered_gy_return_target_schema(spec),
        "cost_schema": None,
        "trigger_limit": None,
        "destination": None,
        "trust_level": "trusted",
        "requires_arbiter": False,
        "capability_dependencies": deps,
        "capability_closure": closure,
        "coverage": [CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS],
        "tests": ["tests.test_keyword_filtered_gy_return"],
        "provenance": {
            "template_id": owner.TEMPLATE,
            "source_oracle_hash": "0" * 64,
            "source_rulings_hash": "1" * 64,
            "authored_by": "test-suite",
            "review_status": "reviewed",
        },
    }
    defaults.update(overrides)
    return SemanticProgram(**defaults)


def _make_trigger_item(
    engine,
    program: SemanticProgram,
    *,
    source_card,
    ref: str = "S-kgyr-1",
    combat: bool = True,
    target_kind: str = "player",
    target_seat: str = "B",
) -> StackItem:
    event_context = {
        "event": owner.COMBAT_DAMAGE_EVENT,
        "card": source_card.ref,
        "source_logical_object_id": source_card.logical_object_id,
        "target_kind": target_kind,
        "target": target_seat,
        "combat": combat,
        "amount": 3,
        "trigger_target_selection_pending": True,
    }
    return StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="triggered_ability",
        controller=source_card.controller,
        label=program.label,
        source_object_id=source_card.object_id,
        semantic_key=program.key,
        visibility=list(engine.seats),
        context=event_context,
    )


class KeywordFilteredGraveyardReturnUnitTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.registry = load_default_capability_registry()
        cls.db = CardDatabase(ACTIVE_DB)
        cls.addClassCleanup(cls.db.close)

    def test_neutrality_and_formatting_of_production_modules(self) -> None:
        repo_root = Path(__file__).resolve().parents[1]
        for rel in (
            "quorune/compiler/keyword_filtered_gy_return_templates.py",
            "quorune/rules/keyword_filtered_gy_return.py",
        ):
            raw = (repo_root / rel).read_bytes()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {rel}")
            text = raw.decode("utf-8")
            self.assertNotIn("\r\n", text, f"CRLF found in {rel}")
            self.assertNotIn("otrimi", text.casefold())
            self.assertNotIn("corpse cur", text.casefold())
            self.assertNotIn("halimar", text.casefold())
            self.assertNotIn(TARGET_ORACLE_ID, text)
            self.assertNotIn("p2_wire_", text)

    def test_reused_capabilities_are_trusted_across_profiles(self) -> None:
        for profile in ("traditional", "commander_duel", "commander_review"):
            closure = self.registry.closure(owner.COMBAT_TRIGGER_DEPENDENCIES, profile=profile)
            self.assertTrue(closure.trusted, f"{profile}: {closure.blockers}")
            self.assertEqual(closure.blockers, ())

    def test_template_generalization_and_adapter_contract(self) -> None:
        cases = (
            (
                "return target creature card with mutate from your graveyard to your hand.",
                "mutate",
                ("creature",),
                (),
            ),
            (
                "Return target creature card with infect from your graveyard to your hand.",
                "infect",
                ("creature",),
                (),
            ),
            (
                "return target card with awaken from your graveyard to your hand",
                "awaken",
                (),
                (),
            ),
            (
                "Return target instant or sorcery card with flashback from your graveyard to your hand.",
                "flashback",
                ("instant", "sorcery"),
                (),
            ),
            (
                "return target nonland permanent card with flying from your graveyard to your hand.",
                "flying",
                ("artifact", "battle", "creature", "enchantment", "planeswalker"),
                ("land",),
            ),
            (
                "return target artifact or enchantment card with cycling from your graveyard to your hand.",
                "cycling",
                ("artifact", "enchantment"),
                (),
            ),
            (
                "return target creature or land card with reach from your graveyard to your hand.",
                "reach",
                ("creature", "land"),
                (),
            ),
            (
                "return target creature card with first strike from your graveyard to your hand.",
                "first strike",
                ("creature",),
                (),
            ),
        )
        for text, keyword, types_any, types_none in cases:
            with self.subTest(text=text):
                spec = parse_keyword_filtered_gy_return_body(text)
                self.assertIsNotNone(spec)
                self.assertEqual(spec.keyword, keyword)
                self.assertEqual(spec.types_any, types_any)
                self.assertEqual(spec.types_none, types_none)
                compiled = keyword_filtered_gy_return_effect_template(text)
                self.assertIsNotNone(compiled)
                template_id, effects, target_schema, mechanics = compiled
                self.assertEqual(template_id, owner.TEMPLATE)
                self.assertEqual(effects, (owner.keyword_filtered_gy_return_effect(),))
                self.assertEqual(target_schema, spec.to_target_schema())
                self.assertEqual(mechanics, owner.CORE_MECHANICS)
                self.assertEqual(
                    owner.keyword_filtered_gy_return_node_capabilities(
                        effects=effects,
                        target_schema=target_schema,
                        mechanic_ids=mechanics,
                    ),
                    owner.DEPENDENCIES,
                )

        # Full trigger line with whitespace and capitalization variation.
        full = keyword_filtered_gy_return_template(
            "  whenever this creature deals combat damage to a player,  "
            "Return target creature card with Mutate from your graveyard to your hand  "
        )
        self.assertIsNotNone(full)
        self.assertEqual(full[0], owner.TEMPLATE)
        self.assertEqual(full[2], MUTATE_SPEC.to_target_schema())

        # Binding adapter accepts exact combat damage player binding and rejects drift.
        valid_binding = SimpleNamespace(
            event=SimpleNamespace(value=owner.COMBAT_DAMAGE_EVENT),
            variant=owner.COMBAT_DAMAGE_VARIANT,
            active_zone=owner.ACTIVE_ZONE,
            event_condition=dict(owner.COMBAT_DAMAGE_PLAYER_CONDITION),
            body=EXACT_BODY,
        )
        self.assertEqual(
            keyword_filtered_gy_return_result(valid_binding, EXACT_BODY),
            full,
        )

        # Wrong event, variant, zone, condition, body all fail closed.
        for bad_binding in (
            SimpleNamespace(**{**valid_binding.__dict__, "event": SimpleNamespace(value="damage.dealt")}),
            SimpleNamespace(**{**valid_binding.__dict__, "variant": "source_damage_player"}),
            SimpleNamespace(**{**valid_binding.__dict__, "active_zone": "graveyard"}),
            SimpleNamespace(**{**valid_binding.__dict__, "event_condition": None}),
            SimpleNamespace(
                **{
                    **valid_binding.__dict__,
                    "event_condition": {
                        "all": [
                            {"field": "target_kind", "op": "eq", "value": "player"},
                            {"field": "combat", "op": "truthy", "value": False},
                            {
                                "field": "source_logical_object_id",
                                "op": "eq",
                                "value": "$source.logical_object_id",
                            },
                        ]
                    },
                }
            ),
            SimpleNamespace(**{**valid_binding.__dict__, "body": "different body."}),
        ):
            self.assertIsNone(keyword_filtered_gy_return_result(bad_binding, EXACT_BODY))

    def test_negative_nearby_wordings_fail_closed_keyword_filtered_gy_return(self) -> None:
        bad_bodies = (
            "",
            "You may return target creature card with mutate from your graveyard to your hand.",
            "return up to one target creature card with mutate from your graveyard to your hand.",
            "return target creature card with mutate from an opponent's graveyard to your hand.",
            "return target creature card with mutate from your graveyard to the battlefield.",
            "return target creature card with mutate or flying from your graveyard to your hand.",
            "return target creature card with mutate and flying from your graveyard to your hand.",
            "return target creature card without mutate from your graveyard to your hand.",
            "return target creature card with mana value 3 or less from your graveyard to your hand.",
            "return target instant or sorcery card with a cycling ability from your graveyard to your hand.",
            "return another target creature card with mutate from your graveyard to your hand.",
            "return target creature card with unknownkeyword from your graveyard to your hand.",
            "return target dragon card with flying from your graveyard to your hand.",
            "return target creature card with mutate from your graveyard to your hand. Draw a card.",
        )
        for body in bad_bodies:
            with self.subTest(body=body):
                self.assertIsNone(parse_keyword_filtered_gy_return_body(body))
                self.assertIsNone(keyword_filtered_gy_return_effect_template(body))

        bad_triggers = (
            "Whenever this creature deals damage to a player, " + EXACT_BODY,
            "Whenever this creature deals combat damage to an opponent, " + EXACT_BODY,
            "Whenever a creature deals combat damage to a player, " + EXACT_BODY,
            "When this creature enters, " + EXACT_BODY,
            EXACT_TRIGGER_LINE + " Draw a card.",
        )
        for text in bad_triggers:
            with self.subTest(text=text):
                self.assertIsNone(keyword_filtered_gy_return_template(text))

        self.assertIsNone(
            keyword_filtered_gy_return_template(EXACT_TRIGGER_LINE, source_is_permanent=False)
        )

    def test_schema_validation_and_program_mutation_guards(self) -> None:
        valid_schema = owner.keyword_filtered_gy_return_target_schema(MUTATE_SPEC)
        self.assertEqual(
            owner.parse_keyword_filtered_gy_return_target_schema(valid_schema),
            MUTATE_SPEC,
        )
        self.assertTrue(owner.is_keyword_filtered_gy_return_schema(valid_schema))
        self.assertFalse(owner.is_keyword_filtered_gy_return_schema({"zones": ["graveyard"]}))

        # Malformed or mutated schemas must raise ValueError.
        bad_schemas = (
            None,
            {},
            {**valid_schema, "extra": True},
            {**valid_schema, "owner_relation": "opponent"},
            {**valid_schema, "owner_relation": "any"},
            {**valid_schema, "zones": ["exile"]},
            {**valid_schema, "categories": ["permanent"]},
            {**valid_schema, "count": 0},
            {**valid_schema, "count": 2},
            {**valid_schema, "count": True},
            {**valid_schema, "keywords_all": []},
            {**valid_schema, "keywords_all": ["mutate", "flying"]},
            {**valid_schema, "keywords_all": ["not_a_keyword"]},
            {**valid_schema, "types_any": ["sorcery", "instant"]},
            {**valid_schema, "types_any": ["creature", "creature"]},
            {**valid_schema, "types_none": ["creature"]},
        )
        for schema in bad_schemas:
            with self.subTest(schema=schema):
                with self.assertRaises(ValueError):
                    owner.parse_keyword_filtered_gy_return_target_schema(schema)
                self.assertEqual(
                    owner.keyword_filtered_gy_return_node_capabilities(
                        effects=(owner.keyword_filtered_gy_return_effect(),),
                        target_schema=schema,
                        mechanic_ids=owner.CORE_MECHANICS,
                    ),
                    (),
                )

        # Node capability guards reject missing mechanics, extra effects, or altered op/card.
        self.assertEqual(
            owner.keyword_filtered_gy_return_node_capabilities(
                effects=(owner.keyword_filtered_gy_return_effect(),),
                target_schema=valid_schema,
                mechanic_ids=("return-to-owner-hand",),
            ),
            (),
        )
        self.assertEqual(
            owner.keyword_filtered_gy_return_node_capabilities(
                effects=(
                    owner.keyword_filtered_gy_return_effect(),
                    {"op": "draw", "player": "$controller", "count": 1},
                ),
                target_schema=valid_schema,
                mechanic_ids=owner.CORE_MECHANICS,
            ),
            (),
        )
        self.assertEqual(
            owner.keyword_filtered_gy_return_node_capabilities(
                effects=({"op": owner.OPERATION, "card": "$target.1"},),
                target_schema=valid_schema,
                mechanic_ids=owner.CORE_MECHANICS,
            ),
            (),
        )

        # Runtime dependency guards: unrelated program passes through cleanly.
        unrelated = _make_program(
            self.registry,
            target_schema={
                "zones": ["graveyard"],
                "categories": ["card"],
                "owner_relation": "you",
                "types_any": ["creature"],
                "count": 1,
            },
            provenance={
                "template_id": "other-template",
                "source_oracle_hash": "0" * 64,
                "source_rulings_hash": "1" * 64,
                "authored_by": "test-suite",
                "review_status": "reviewed",
            },
        )
        self.assertEqual(owner.keyword_filtered_gy_return_runtime_dependencies(unrelated), ())

        # Valid combat-damage trigger and stack resolution frames succeed.
        valid_trigger = _make_program(self.registry)
        self.assertEqual(
            owner.keyword_filtered_gy_return_runtime_dependencies(valid_trigger),
            owner.COMBAT_TRIGGER_DEPENDENCIES,
        )
        valid_spell = _make_program(
            self.registry,
            event="resolve",
            active_zone="stack",
            event_condition=None,
        )
        self.assertEqual(
            owner.keyword_filtered_gy_return_runtime_dependencies(valid_spell),
            owner.DEPENDENCIES,
        )

        # Mutated/tampered programs all fail closed with ValueError.
        non_combat_condition = {
            "all": [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": False},
                {
                    "field": "source_logical_object_id",
                    "op": "eq",
                    "value": "$source.logical_object_id",
                },
            ]
        }
        mutants = (
            _make_program(self.registry, event_condition=non_combat_condition),
            _make_program(self.registry, active_zone="graveyard"),
            _make_program(self.registry, event="damage.dealt"),
            _make_program(self.registry, cost_schema={"mana": {"G": 1}}),
            _make_program(
                self.registry,
                coverage=[
                    CURRENT_ABILITY_FRAGMENT_COVERAGE,
                    *owner.CORE_MECHANICS,
                    "intervening_condition",
                ],
            ),
            _make_program(
                self.registry,
                effects=[
                    owner.keyword_filtered_gy_return_effect(),
                    {"op": "draw", "player": "$controller", "count": 1},
                ],
            ),
            _make_program(
                self.registry,
                target_schema={**valid_schema, "owner_relation": "opponent"},
            ),
            SimpleNamespace(
                event=owner.COMBAT_DAMAGE_EVENT,
                active_zone=owner.ACTIVE_ZONE,
                event_condition=dict(owner.COMBAT_DAMAGE_PLAYER_CONDITION),
                effects=[owner.keyword_filtered_gy_return_effect()],
                handlers=[{"handler_id": "forged"}],
                target_schema=valid_schema,
                cost_schema=None,
                trigger_limit=None,
                coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS],
                provenance={"template_id": owner.TEMPLATE},
            ),
            SimpleNamespace(
                event=owner.COMBAT_DAMAGE_EVENT,
                active_zone=owner.ACTIVE_ZONE,
                event_condition=dict(owner.COMBAT_DAMAGE_PLAYER_CONDITION),
                effects=[owner.keyword_filtered_gy_return_effect()],
                handlers=[],
                target_schema=valid_schema,
                cost_schema=None,
                trigger_limit={"per_turn": 1},
                coverage=[CURRENT_ABILITY_FRAGMENT_COVERAGE, *owner.CORE_MECHANICS],
                provenance={"template_id": owner.TEMPLATE},
            ),
        )
        for mutant in mutants:
            with self.subTest(mutant=mutant):
                with self.assertRaises(ValueError):
                    owner.keyword_filtered_gy_return_runtime_dependencies(mutant)
        with self.assertRaises(ValueError):
            _make_program(self.registry, handlers=[{"handler_id": "forged"}])
        with self.assertRaises(ValueError):
            _make_program(self.registry, trigger_limit={"per_turn": 1})

    def test_pinned_oracle_trigger_node_matches_neutral_template(self) -> None:
        rec = self.db.by_oracle_id(TARGET_ORACLE_ID)
        if rec is None:
            self.skipTest("Target oracle_id not present in active card database")
        compiled = compile_oracle_card(rec, capability_registry=self.registry)
        trigger_node = next(
            n for n in compiled.faces[0].nodes if n.node_id == "front:n3"
        )
        self.assertEqual(trigger_node.event, owner.COMBAT_DAMAGE_EVENT)
        self.assertEqual(trigger_node.active_zone, owner.ACTIVE_ZONE)
        self.assertTrue(
            is_source_combat_damage_player_binding(
                trigger_node.event, trigger_node.event_condition
            )
        )
        self.assertEqual(
            trigger_node.event_condition,
            owner.COMBAT_DAMAGE_PLAYER_CONDITION,
        )
        matched = keyword_filtered_gy_return_template(trigger_node.text)
        self.assertIsNotNone(matched)
        self.assertEqual(matched[0], owner.TEMPLATE)
        self.assertEqual(matched[1], (owner.keyword_filtered_gy_return_effect(),))
        self.assertEqual(matched[2], MUTATE_SPEC.to_target_schema())
        self.assertEqual(matched[3], owner.CORE_MECHANICS)


class KeywordFilteredGraveyardReturnEngineTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temporary = tempfile.TemporaryDirectory()
        pinned_db = CardDatabase(ACTIVE_DB)
        try:
            cards_payload = []
            for oracle_id in (
                TARGET_ORACLE_ID,
                MUTATE_CREATURE_ORACLE_ID,
                SECOND_MUTATE_ORACLE_ID,
            ):
                rec = pinned_db.by_oracle_id(oracle_id)
                if rec is None:
                    continue
                cards_payload.append(
                    {
                        "oracle_id": rec.oracle_id,
                        "name": rec.name,
                        "mana_cost": rec.mana_cost,
                        "cmc": rec.mana_value,
                        "type_line": rec.type_line,
                        "oracle_text": rec.oracle_text,
                        "power": rec.power,
                        "toughness": rec.toughness,
                        "loyalty": rec.loyalty,
                        "defense": rec.defense,
                        "colors": list(rec.colors),
                        "color_identity": list(rec.color_identity),
                        "keywords": list(rec.keywords),
                        "produced_mana": list(rec.produced_mana),
                        "layout": rec.layout,
                        "released_at": rec.released_at,
                        "legalities": dict(rec.legalities),
                        "faces": list(rec.faces),
                    }
                )
        finally:
            pinned_db.close()
        extra_json = Path(cls.temporary.name) / "keyword-gy-return-cards.json"
        extra_json.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "fixture_kind": "public_exact-list_card_data",
                    "source": "pinned sqlite subset for neutral unit tests",
                    "cards": cards_payload,
                    "rulings": [],
                }
            ),
            encoding="utf-8",
        )
        db_path = Path(cls.temporary.name) / "keyword-gy-return.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests/fixtures/bound-effect-program-cards.json",
                ROOT / "tests/fixtures/inherited-rule-composition-cards.json",
                extra_json,
            ],
            db_path,
        )
        cls.db = CardDatabase(db_path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Keyword-filtered graveyard return",
            [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Generic Bound Plains", 30)],
            ["Isamaru, Hound of Konda"],
        )

    tearDownClass = native_database_teardown()

    def _register_program(self, engine) -> SemanticProgram:
        prog = _make_program(self.registry)
        engine.semantics.put(prog)
        return prog

    def _add_card_from_pinned(self, engine, oracle_id: str, *, seat: str, zone: str, ref: str):
        rec = self.db.by_oracle_id(oracle_id)
        self.assertIsNotNone(rec)
        card = self.add(engine, rec.name, seat=seat, ref=ref)
        if zone != "battlefield":
            ZoneTransitionOwner(engine).move_card(card.object_id, zone, reason="test setup")
            card = engine.state.cards[card.object_id]
        return card

    def test_positive_target_selection_and_return_to_owner_hand(self) -> None:
        game = self.session(60830101)
        prog = self._register_program(game.engine)
        source = self._add_card_from_pinned(
            game.engine, TARGET_ORACLE_ID, seat="A", zone="battlefield", ref="src-pos"
        )
        mutate_gy = self._add_card_from_pinned(
            game.engine, MUTATE_CREATURE_ORACLE_ID, seat="A", zone="graveyard", ref="mut-pos"
        )
        vanilla_gy = self._add_card_from_pinned(
            game.engine, VANILLA_CREATURE_ORACLE_ID, seat="A", zone="graveyard", ref="van-pos"
        )
        opp_mutate_gy = self._add_card_from_pinned(
            game.engine, SECOND_MUTATE_ORACLE_ID, seat="B", zone="graveyard", ref="opp-mut-pos"
        )

        self.assertTrue(
            owner.card_matches_keyword_filtered_gy_target(
                game.engine, mutate_gy, MUTATE_SPEC, actor="A"
            )
        )
        self.assertFalse(
            owner.card_matches_keyword_filtered_gy_target(
                game.engine, vanilla_gy, MUTATE_SPEC, actor="A"
            )
        )
        self.assertFalse(
            owner.card_matches_keyword_filtered_gy_target(
                game.engine, opp_mutate_gy, MUTATE_SPEC, actor="A"
            )
        )

        item = _make_trigger_item(game.engine, prog, source_card=source, ref="S-kgyr-pos")
        place_trigger_items(game.engine, [item.to_dict()])
        self.assertTrue(
            begin_pending_trigger_target_selection(
                game.engine, decision_role="pilot", log_reason_field="reason"
            )
        )
        self.checkpoint(game)

        # Non-mutate own GY card and opponent GY mutate card must both fail closed.
        for illegal_ref in (vanilla_gy.ref, opp_mutate_gy.ref):
            before = authoritative_state_hash(game.state)
            rejected = game.act("pilot:A", {"action_id": "choose", "targets": [illegal_ref]})
            self.assertFalse(rejected.ok)
            self.assertEqual(authoritative_state_hash(game.state), before)

        # Legal mutate card in A's graveyard is accepted and replays identically.
        accepted = game.act("pilot:A", {"action_id": "choose", "targets": [mutate_gy.ref]})
        self.assertTrue(accepted.ok)
        replayed = self.replay(game, load=True)
        self.assertEqual(
            authoritative_state_hash(replayed.state),
            authoritative_state_hash(game.state),
        )
        replayed_item = next(i for i in replayed.state.stack if i.ref == item.ref)
        self.assertEqual(replayed_item.targets, [mutate_gy.ref])
        self.assertFalse(replayed_item.context.get("trigger_target_selection_pending"))

        # Resolve the return through the canonical owner-hand return path.
        snap = dict(replayed_item.context["target_snapshots"][mutate_gy.ref])
        result = return_graveyard_card_to_owner_hand(
            game.engine,
            mutate_gy.ref,
            actor="A",
            reason="keyword-filtered combat return",
            target_snapshot=snap,
            scope=GraveyardReturnScope.OWN,
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.owner, "A")
        self.assertEqual(result.destination, "hand")
        self.assertEqual(game.state.cards[mutate_gy.object_id].zone, "hand")
        self.assertEqual(game.state.cards[vanilla_gy.object_id].zone, "graveyard")
        self.assertEqual(game.state.cards[opp_mutate_gy.object_id].zone, "graveyard")

    def test_opponent_graveyard_and_non_combat_damage_rejected(self) -> None:
        game = self.session(60830102)
        prog = self._register_program(game.engine)
        source = self._add_card_from_pinned(
            game.engine, TARGET_ORACLE_ID, seat="A", zone="battlefield", ref="src-neg"
        )
        opp_mutate_gy = self._add_card_from_pinned(
            game.engine, MUTATE_CREATURE_ORACLE_ID, seat="B", zone="graveyard", ref="opp-neg"
        )
        self._add_card_from_pinned(
            game.engine, VANILLA_CREATURE_ORACLE_ID, seat="A", zone="graveyard", ref="van-neg"
        )

        # Direct OWN-scope return must reject opponent's card before mutating state.
        before = authoritative_state_hash(game.state)
        with self.assertRaises((ReturnToHandError, GameRuleError)):
            return_graveyard_card_to_owner_hand(
                game.engine,
                opp_mutate_gy.ref,
                actor="A",
                reason="illegal opponent graveyard return",
                scope=GraveyardReturnScope.OWN,
            )
        self.assertEqual(authoritative_state_hash(game.state), before)

        # Non-combat damage condition fails closed.
        self.assertFalse(
            is_source_combat_damage_player_binding(
                owner.COMBAT_DAMAGE_EVENT,
                {
                    "all": [
                        {"field": "target_kind", "op": "eq", "value": "player"},
                        {"field": "combat", "op": "truthy", "value": False},
                        {
                            "field": "source_logical_object_id",
                            "op": "eq",
                            "value": "$source.logical_object_id",
                        },
                    ]
                },
            )
        )
        self.assertFalse(
            is_source_combat_damage_player_binding(
                "damage.dealt", owner.COMBAT_DAMAGE_PLAYER_CONDITION
            )
        )

        # With no mutate card in A's own GY (even though B has one), CR 603.3d removes the trigger.
        item = _make_trigger_item(game.engine, prog, source_card=source, ref="S-kgyr-none")
        place_trigger_items(game.engine, [item.to_dict()])
        self.assertFalse(
            begin_pending_trigger_target_selection(
                game.engine, decision_role="pilot", log_reason_field="reason"
            )
        )
        self.assertEqual(game.state.stack, [])

    def test_target_leaving_graveyard_fizzles_cleanly(self) -> None:
        game = self.session(60830103)
        prog = self._register_program(game.engine)
        source = self._add_card_from_pinned(
            game.engine, TARGET_ORACLE_ID, seat="A", zone="battlefield", ref="src-fiz"
        )
        mutate_gy = self._add_card_from_pinned(
            game.engine, MUTATE_CREATURE_ORACLE_ID, seat="A", zone="graveyard", ref="mut-fiz"
        )
        hand_before = list(game.state.players["A"].zones["hand"])

        item = _make_trigger_item(game.engine, prog, source_card=source, ref="S-kgyr-fiz")
        item.targets = [mutate_gy.ref]
        snap = dict(game.engine._target_snapshot(mutate_gy.ref))
        item.context["target_snapshots"] = {mutate_gy.ref: snap}
        item.context["target_groups"] = {"target_0": [mutate_gy.ref]}
        item.context["trigger_target_selection_pending"] = False
        game.state.stack.append(item)

        # Target is exiled before resolution -> both revalidation and snapshot return fizzle.
        ZoneTransitionOwner(game.engine).move_card(
            mutate_gy.object_id, "exile", reason="exiled in response"
        )
        self.assertFalse(game.engine._revalidate_resolution_targets(item))
        result = return_graveyard_card_to_owner_hand(
            game.engine,
            mutate_gy.ref,
            actor="A",
            reason="fizzled graveyard return",
            target_snapshot=snap,
            scope=GraveyardReturnScope.OWN,
        )
        self.assertIsNone(result)
        self.assertEqual(game.state.cards[mutate_gy.object_id].zone, "exile")
        self.assertEqual(list(game.state.players["A"].zones["hand"]), hand_before)

    def test_multiplayer_privacy_and_rollback(self) -> None:
        game = self.session(60830104)
        prog = self._register_program(game.engine)
        source = self._add_card_from_pinned(
            game.engine, TARGET_ORACLE_ID, seat="A", zone="battlefield", ref="src-mp"
        )
        a_mutate = self._add_card_from_pinned(
            game.engine, MUTATE_CREATURE_ORACLE_ID, seat="A", zone="graveyard", ref="a-mut-mp"
        )
        b_mutate = self._add_card_from_pinned(
            game.engine, SECOND_MUTATE_ORACLE_ID, seat="B", zone="graveyard", ref="b-mut-mp"
        )
        c_mutate = self._add_card_from_pinned(
            game.engine, MUTATE_CREATURE_ORACLE_ID, seat="C", zone="graveyard", ref="c-mut-mp"
        )
        d_mutate = self._add_card_from_pinned(
            game.engine, SECOND_MUTATE_ORACLE_ID, seat="D", zone="graveyard", ref="d-mut-mp"
        )

        item = _make_trigger_item(game.engine, prog, source_card=source, ref="S-kgyr-mp")
        place_trigger_items(game.engine, [item.to_dict()])
        self.assertTrue(
            begin_pending_trigger_target_selection(
                game.engine, decision_role="pilot", log_reason_field="reason"
            )
        )
        self.checkpoint(game)

        # Rollback: wrong seat (B) cannot choose for A's trigger.
        before = authoritative_state_hash(game.state)
        denied = game.act("pilot:B", {"action_id": "choose", "targets": [a_mutate.ref]})
        self.assertFalse(denied.ok)
        self.assertEqual(authoritative_state_hash(game.state), before)

        # Rollback: A cannot choose B's, C's, or D's mutate cards.
        for opp_ref in (b_mutate.ref, c_mutate.ref, d_mutate.ref):
            before = authoritative_state_hash(game.state)
            rejected = game.act("pilot:A", {"action_id": "choose", "targets": [opp_ref]})
            self.assertFalse(rejected.ok)
            self.assertEqual(authoritative_state_hash(game.state), before)

        # Privacy: hidden hand refs for player A are redacted from B, C, and spectator packets.
        for principal in ("pilot:B", "pilot:C", "spectator"):
            packet_text = json.dumps(
                packet_without_decision_capability(game.packet(principal, full=True))
            )
            for oid in game.state.players["A"].zones["hand"]:
                self.assertNotIn(game.state.cards[oid].ref, packet_text)

        accepted = game.act("pilot:A", {"action_id": "choose", "targets": [a_mutate.ref]})
        self.assertTrue(accepted.ok)
        replayed = self.replay(game, load=True)
        self.assertEqual(
            authoritative_state_hash(replayed.state),
            authoritative_state_hash(game.state),
        )


if __name__ == "__main__":
    unittest.main()
