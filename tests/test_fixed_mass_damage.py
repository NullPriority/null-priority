from __future__ import annotations

from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from common import DB_PATH, load_assets
from inherited_composition_fixture import InheritedNativeFixture
from damage_replacement_support import DamageReplacementPipelineBase
from quorune.carddb import CardDatabase
from quorune.compiler.damage_templates import (
    FixedMassDamageEffectTemplate,
    fixed_damage_effect_template,
)
from quorune.fixed_damage_set import (
    resolve_fixed_damage_set,
    snapshot_fixed_damage_set,
)
from quorune import fixed_damage_set as fixed_damage_set_module
from quorune.fixed_damage_set_model import (
    FixedDamageSetSpec,
    PermanentControllerRelation,
    PermanentDamageGroup,
    PlayerDamageGroup,
    PlayerDamageRelation,
)
from stack_item_support import stage_spell as _stage_spell
from quorune.object_predicate import ObjectQuerySpec
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import (
    authoritative_state_hash,
    checkpoint_envelope,
)
from quorune.rules.capabilities import (
    capability_dependencies_for_node,
    load_default_capability_registry,
)
from quorune.semantic_runtime import (
    DealFixedDamageSetIntent,
    ReadOnlyHandlerContext,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.fixed_damage_set_handlers import (
    FixedDamageSetHandler,
)
from native_database_fixture import native_database_teardown
from common import assert_saved_fixture_replay
from tests.engine_card_fixture_support import make_object_query_row
from stack_item_support import make_rules_fixture_session


class _SnapshotQuery:
    def __init__(self, rows):
        self.rows = tuple(rows)

    def fixed_damage_active_seats(self):
        return ("A", "B", "C", "D")

    def fixed_damage_apnap_order(self):
        return ("C", "D", "A", "B")

    def fixed_damage_object_rows(self, actor):
        if actor != "A":
            raise AssertionError("Unexpected actor")
        return self.rows


def _row(
    ref: str,
    *,
    controller: str,
    types=("creature",),
    colors=(),
    keywords=(),
    token=False,
    phased_out=False,
):
    return make_object_query_row(
        ref,
        owner=controller,
        controller=controller,
        types=types,
        colors=colors,
        keywords=keywords,
        token=token,
        phased_out=phased_out,
    )


class FixedDamageSetModelTests(unittest.TestCase):
    def spec(self):
        return FixedDamageSetSpec(
            (
                PermanentDamageGroup(
                    ObjectQuerySpec(
                        zones=("battlefield",),
                        types_all=("creature",),
                    )
                ),
                PermanentDamageGroup(
                    ObjectQuerySpec(
                        zones=("battlefield",),
                        types_all=("creature",),
                        colors_any=("R",),
                    ),
                    controller_relation=(
                        PermanentControllerRelation.OPPONENTS
                    ),
                ),
                PlayerDamageGroup(PlayerDamageRelation.OPPONENTS),
            )
        )

    def test_fixed_set_snapshot_is_immutable_canonical_and_deduplicated(self):
        spec = self.spec()
        rows = (
            _row("b-red", controller="B", colors=("R",)),
            _row("a-green", controller="A", colors=("G",)),
            _row("c-red", controller="C", colors=("R",)),
            _row("d-artifact", controller="D", types=("artifact",)),
            _row("d-phased", controller="D", phased_out=True),
        )
        first = snapshot_fixed_damage_set(
            _SnapshotQuery(rows), actor="A", spec=spec
        )
        second = snapshot_fixed_damage_set(
            _SnapshotQuery(tuple(reversed(rows))),
            actor="A",
            spec=spec,
        )
        self.assertEqual(first, second)
        self.assertEqual(first.fingerprint, second.fingerprint)
        self.assertEqual(
            ["c-red", "C", "D", "a-green", "b-red", "B"],
            [recipient.ref for recipient in first.recipients],
        )
        self.assertEqual(
            len(first.recipients),
            len({recipient.identity for recipient in first.recipients}),
        )
        serialized = spec.to_dict()
        serialized["groups"][0]["query"]["types_all"].append("artifact")
        self.assertEqual(("creature",), spec.groups[0].query.types_all)

    def test_source_exclusion_is_typed_backward_compatible_and_applied(self):
        legacy = PermanentDamageGroup(
            ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
            )
        )
        excluded = PermanentDamageGroup(
            ObjectQuerySpec(
                zones=("battlefield",),
                types_all=("creature",),
                keywords_none=("flying",),
            ),
            exclude_source=True,
        )
        legacy_payload = legacy.to_dict()
        self.assertNotIn("exclude_source", legacy_payload)
        spec = FixedDamageSetSpec((excluded,))
        self.assertEqual(spec, FixedDamageSetSpec.from_dict(spec.to_dict()))
        rows = (
            _row("source", controller="A"),
            _row("other", controller="B"),
            _row("flying", controller="C", keywords=("flying",)),
        )
        snapshot = snapshot_fixed_damage_set(
            _SnapshotQuery(rows),
            actor="A",
            spec=spec,
            source_ref="source",
        )
        self.assertEqual(["other"], [row.ref for row in snapshot.recipients])

    def test_fixed_set_handler_rejects_malformed_or_unrepresented_groups(self):
        context = ReadOnlyHandlerContext.from_sequences(
            actor="A",
            default_reason="fixture",
            seats=("A", "B", "C", "D"),
            active_seats=("A", "B", "C", "D"),
            apnap_order=("A", "B", "C", "D"),
        )
        valid = fixed_damage_effect_template(
            "Fixture deals 2 damage to each creature.",
            card_name="Fixture",
        )
        self.assertIsInstance(valid, FixedMassDamageEffectTemplate)
        plan = FixedDamageSetHandler().lower(valid.effects[0], context)
        self.assertIsInstance(plan.intents[0], DealFixedDamageSetIntent)
        malformed = (
            {**valid.effects[0], "amount": True},
            {**valid.effects[0], "unknown": 1},
            {
                **valid.effects[0],
                "groups": [
                    {
                        "kind": "permanents",
                        "controller_relation": "any",
                        "target_controller": None,
                        "query": ObjectQuerySpec(
                            zones=("battlefield",),
                            types_all=("artifact",),
                        ).canonical_dict(),
                    }
                ],
            },
        )
        for effect in malformed:
            with self.subTest(effect=effect):
                with self.assertRaises(SemanticNodeError):
                    FixedDamageSetHandler().lower(effect, context)

    def test_fixed_set_snapshot_order_and_predicate_mutants_are_killed(self):
        rows = (
            _row("b-creature", controller="B"),
            _row("c-creature", controller="C"),
            _row("d-land", controller="D", types=("land",)),
        )

        def assert_snapshot() -> None:
            snapshot = snapshot_fixed_damage_set(
                _SnapshotQuery(rows), actor="A", spec=self.spec()
            )
            self.assertEqual(
                ["c-creature", "C", "D", "b-creature", "B"],
                [recipient.ref for recipient in snapshot.recipients],
            )
            self.assertNotIn(
                "d-land", [recipient.ref for recipient in snapshot.recipients]
            )

        assert_snapshot()
        with patch.object(
            fixed_damage_set_module,
            "select_affected_permanents",
            lambda candidates, _spec, **_kwargs: tuple(candidates),
        ):
            with self.assertRaises(AssertionError):
                assert_snapshot()


class FixedMassDamageCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db = CardDatabase(DB_PATH)
        cls.base = cls.db.lookup("Lightning Bolt")
        cls.capabilities = load_default_capability_registry()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def compile(self, text, *, type_line="Sorcery"):
        return compile_oracle_card(
            replace(
                self.base,
                name="Fixture",
                oracle_text=text,
                type_line=type_line,
                keywords=(),
            ),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
        )

    def test_closed_mass_damage_grammar_lowers_typed_queries_and_spans(self):
        cases = (
            "each creature",
            "each player",
            "each creature and each player",
            "each creature and each planeswalker",
            "each opponent and each creature and planeswalker they control",
            "each creature your opponents control",
            "each creature with flying",
            "each white and/or blue creature",
            "each nonartifact creature",
            "each nontoken creature",
            "each creature with shadow",
            "each creature without flying",
            "each other creature with flying",
            "each non-Dragon creature",
            "each untapped creature",
            "each attacking creature",
            "each creature you don't control",
        )
        for phrase in cases:
            text = f"Fixture deals 2 damage to {phrase}."
            with self.subTest(phrase=phrase):
                ir = self.compile(text)
                node = ir.faces[0].nodes[0]
                self.assertEqual("exact", ir.status)
                self.assertTrue(node.exact)
                self.assertEqual(
                    "damage-fixed-simultaneous-set-v1", node.template_id
                )
                self.assertEqual("damage_fixed_set", node.effects[0]["op"])
                self.assertIn(
                    "damage.batch.fixed_set", node.capability_dependencies
                )
                if phrase in {
                    "each creature without flying",
                    "each other creature with flying",
                    "each non-Dragon creature",
                }:
                    self.assertIn(
                        "target.permanent.characteristic_predicate",
                        node.capability_dependencies,
                    )
                if phrase in {
                    "each untapped creature",
                    "each attacking creature",
                }:
                    self.assertIn(
                        "state_query.permanent.public_state_predicate",
                        node.capability_dependencies,
                    )
                self.assertEqual(
                    text,
                    ir.faces[0].oracle_text[node.span.start : node.span.end],
                )

    def test_target_opponent_controlled_set_uses_exact_target_schema(self):
        text = "Fixture deals 2 damage to each creature target opponent controls."
        ir = self.compile(text)
        node = ir.faces[0].nodes[0]
        self.assertEqual("exact", ir.status)
        self.assertEqual(
            {
                "zones": ["player"],
                "categories": ["player"],
                "player_relation": "opponent",
                "count": 1,
            },
            node.target_schema,
        )
        self.assertIn("target.revalidate_resolution", node.capability_dependencies)

        player_text = (
            "Fixture deals 2 damage to each attacking or blocking creature "
            "target player controls."
        )
        player_ir = self.compile(player_text)
        player_node = player_ir.faces[0].nodes[0]
        self.assertEqual("exact", player_ir.status, player_ir.material_residuals)
        self.assertEqual(
            {
                "zones": ["player"],
                "categories": ["player"],
                "count": 1,
            },
            player_node.target_schema,
        )
        self.assertEqual(2, len(player_node.effects[0]["groups"]))
        self.assertIn(
            "state_query.permanent.public_state_predicate",
            player_node.capability_dependencies,
        )

    def test_activated_fixed_damage_set_uses_the_shared_capability_gate(self):
        text = "{T}: Fixture deals 1 damage to each player."
        ir = self.compile(text, type_line="Creature — Test")
        node = ir.faces[0].nodes[0]

        self.assertEqual("exact", ir.status, ir.material_residuals)
        self.assertTrue(node.exact)
        self.assertEqual("activated_ability", node.kind)
        self.assertEqual(
            "damage-fixed-simultaneous-set-v1",
            node.template_id,
        )
        self.assertTrue(
            {
                "damage.source.stack_current_or_lki",
                "damage.amount.positive",
                "damage.batch.fixed_set",
                "damage.result.player_life",
            }.issubset(node.capability_dependencies)
        )

    def test_unsupported_mass_damage_wording_remains_residual(self):
        self.assertIsNone(
            fixed_damage_effect_template(
                "Fixture deals 2 damage to each creature and you gain 2 life.",
                card_name="Fixture",
            )
        )
        variants = (
            "each creature equal to the number of Mountains you control",
            "each of up to two target creatures chosen at random",
            "each creature dealt damage this turn",
        )
        for recipient in variants:
            text = f"Fixture deals 2 damage to {recipient}."
            with self.subTest(text=text):
                ir = self.compile(text)
                self.assertNotEqual("exact", ir.status)
                self.assertTrue(ir.material_residuals)

    def test_up_to_two_creatures_keep_separate_targets_and_their_per_creature_damage(self):
        ir = self.compile("Fixture deals 2 damage to each of up to two target creatures.")
        self.assertEqual("exact", ir.status, ir.material_residuals)
        node, = ir.faces[0].nodes
        group, = node.target_schema["groups"]
        self.assertEqual((0, 2, ["creature"]), (group["min"], group["max"], group["types_any"]))
        self.assertIn("damage.batch.fixed_target_roles", node.capability_dependencies)
        self.assertEqual({"schema_version": 2, "amounts": [2], "minimums": [0], "maximums": [2]},
                         node.effects[0]["fixed_target_role_damage"])

    def test_mass_damage_capability_shape_fails_closed(self):
        template = fixed_damage_effect_template(
            "Fixture deals 2 damage to each creature and each player.",
            card_name="Fixture",
        )
        self.assertIsInstance(template, FixedMassDamageEffectTemplate)
        dependencies = capability_dependencies_for_node(
            effects=template.effects,
            target_schema=template.target_schema,
            mechanic_ids=template.mechanics,
        )
        self.assertEqual(
            {
                "damage.source.stack_current_or_lki",
                "damage.amount.positive",
                "damage.batch.fixed_set",
                "damage.result.multitype_permanent",
                "damage.result.player_life",
            },
            set(dependencies),
        )
        for effect in (
            {**template.effects[0], "amount": False},
            {**template.effects[0], "unknown": 1},
            {**template.effects[0], "groups": []},
        ):
            with self.subTest(effect=effect):
                self.assertNotIn(
                    "damage.batch.fixed_set",
                    capability_dependencies_for_node(
                        effects=(effect,),
                        target_schema=None,
                        mechanic_ids=template.mechanics,
                    ),
                )


class FixedMassDamageRuntimeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def session_with_card(self, card_name, *, players, seed):
        return make_rules_fixture_session(
            self.db, self.mishra, self.zimone, players=players, seed=seed,
            reset_mode="base", card_override=card_name,
        )

    @staticmethod
    def stage_spell(session, source, program, *, targets=()):
        _stage_spell(
            session,
            source,
            program,
            targets=targets,
            checkpoint_fn=checkpoint_envelope,
        )

    @staticmethod
    def pass_stack(session):
        while session.state.stack:
            principal = session.pending_principals()[0]
            result = session.act(principal, {"action_id": "pass"})
            if not result.ok:
                raise AssertionError(result.summary)

    def fixture_creature(self, engine, seat):
        card = next(
            card
            for card in engine.state.cards.values()
            if card.owner == seat
            and (record := engine.card_record(card)) is not None
            and "creature" in record.type_line.casefold()
            and not card.is_commander
        )
        engine.move_card(card.object_id, "battlefield", controller=seat, log=False)
        card.counters["+1/+1"] = 10
        return card

    def test_compiled_mass_damage_resolves_one_canonical_batch(self):
        session = self.session_with_card("Pyroclasm", players=4, seed=12013001)
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Pyroclasm"
        )
        creatures = [self.fixture_creature(engine, seat) for seat in engine.seats]
        hidden_refs = {
            engine.state.cards[object_id].ref
            for object_id in engine.state.players["B"].zones["hand"]
        }
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(
                source.oracle_id
            )
            if candidate.event == "resolve"
        )
        self.assertEqual("trusted", program.trust_level)
        self.assertFalse(program.requires_arbiter)
        self.stage_spell(session, source, program)
        self.pass_stack(session)
        self.assertEqual([2, 2, 2, 2], [card.marked_damage for card in creatures])
        aggregate = [
            event
            for event in engine.state.events
            if event.code == "effect.damage.fixed_set"
        ]
        self.assertEqual(1, len(aggregate))
        self.assertEqual(4, aggregate[0].details["recipient_count"])
        self.assertEqual(4, len(aggregate[0].details["damage_events"]))
        self.assertEqual(40, engine.state.players["A"].life)
        projected = json.dumps(
            StateProjector(self.db, engine.state)._snapshot("pilot:A"),
            sort_keys=True,
        )
        self.assertTrue(hidden_refs)
        self.assertTrue(all(ref not in projected for ref in hidden_refs))

    def test_targeted_set_offer_and_resolution_share_controller_scope(self):
        session = self.session_with_card("Simoon", players=4, seed=12013005)
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Simoon"
        )
        target_creature = self.fixture_creature(engine, "B")
        other_creature = self.fixture_creature(engine, "C")
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(source.oracle_id)
            if candidate.event == "resolve"
        )
        public_schema = engine._public_target_schema(
            "A",
            program.target_schema,
            source_ref=source.ref,
        )
        self.assertEqual({"B", "C", "D"}, set(public_schema["legal_refs"]))
        self.stage_spell(session, source, program, targets=("B",))
        self.pass_stack(session)
        self.assertEqual(1, target_creature.marked_damage)
        self.assertEqual(0, other_creature.marked_damage)

    def test_compiled_mass_damage_replays_exactly(self):
        session = self.session_with_card("Pyroclasm", players=4, seed=12013002)
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Pyroclasm"
        )
        for seat in engine.seats:
            self.fixture_creature(engine, seat)
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(source.oracle_id)
            if candidate.event == "resolve"
        )
        self.stage_spell(session, source, program)
        self.pass_stack(session)
        expected = authoritative_state_hash(session.state)
        replay = assert_saved_fixture_replay(self, session, "fixed-mass-damage")
        self.assertEqual(expected, replay["final_state_hash"])

    def test_fixed_set_damage_projects_no_hidden_zone_cards(self):
        session = self.session_with_card("Pyroclasm", players=4, seed=12013003)
        engine = session.engine
        source = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A" and card.printed_name == "Pyroclasm"
        )
        self.fixture_creature(engine, "B")
        hidden = {
            engine.state.cards[object_id].ref
            for object_id in engine.state.players["B"].zones["hand"]
        }
        program = next(
            candidate
            for candidate in engine.semantics.programs_for_oracle(source.oracle_id)
            if candidate.event == "resolve"
        )
        self.stage_spell(session, source, program)
        self.pass_stack(session)
        packet = json.dumps(session.packet("pilot:A", full=True), sort_keys=True)
        self.assertTrue(hidden)
        self.assertTrue(all(ref not in packet for ref in hidden))


class FixedMassDamageInteractionTests(DamageReplacementPipelineBase):
    def test_public_predicate_set_excludes_source_and_negative_keyword(self):
        session = self.session(12013006, players=4)
        engine = session.engine
        source = self.add_permanent(
            engine, seat="A", name="Mishra, Eminent One", ref="a-source"
        )
        ground = self.add_permanent(
            engine, seat="B", name="Scute Swarm", ref="b-ground"
        )
        flying = self.add_permanent(
            engine, seat="C", name="Scute Swarm", ref="c-flying"
        )
        for card in (source, ground, flying):
            card.counters["+1/+1"] = 10
        spec = FixedDamageSetSpec(
            (
                PermanentDamageGroup(
                    ObjectQuerySpec(
                        zones=("battlefield",),
                        types_all=("creature",),
                        keywords_none=("flying",),
                    ),
                    exclude_source=True,
                ),
            )
        )

        original_rows = engine.fixed_damage_object_rows("A")
        with patch.object(
            engine,
            "fixed_damage_object_rows",
            return_value=tuple(
                replace(row, keywords=("flying",))
                if row.ref == flying.ref
                else row
                for row in original_rows
            ),
        ):
            result = resolve_fixed_damage_set(
                engine,
                actor="A",
                source_ref=source.ref,
                amount=2,
                spec=spec,
                reason="public predicate fixed damage",
            )

        self.assertEqual(2, result.dealt_amount)
        self.assertEqual(0, source.marked_damage)
        self.assertEqual(2, ground.marked_damage)
        self.assertEqual(0, flying.marked_damage)

    def test_fixed_set_damage_uses_effective_types_and_replacement_order(self):
        session = self.session(12013004, players=4)
        engine = session.engine
        self.add_permanent(
            engine, seat="A", name="Furnace of Rath", ref="a-furnace"
        )
        source = self.add_permanent(
            engine, seat="A", name="Mishra, Eminent One", ref="a-source"
        )
        first = self.add_permanent(
            engine, seat="B", name="Scute Swarm", ref="b-creature"
        )
        second = self.add_permanent(
            engine, seat="C", name="Scute Swarm", ref="c-creature"
        )
        first.counters["+1/+1"] = 10
        second.counters["+1/+1"] = 10
        spec = FixedDamageSetSpec(
            (
                PermanentDamageGroup(
                    ObjectQuerySpec(
                        zones=("battlefield",), types_all=("creature",)
                    )
                ),
            )
        )
        result = resolve_fixed_damage_set(
            engine,
            actor="A",
            source_ref=source.ref,
            amount=2,
            spec=spec,
            reason="fixed mass damage interaction",
        )
        self.assertEqual(12, result.dealt_amount)
        self.assertEqual(4, first.marked_damage)
        self.assertEqual(4, second.marked_damage)


class TriggeredMassDamageTests(InheritedNativeFixture, unittest.TestCase):
    """CR 120.4, 608.2h and 702.15. Select recipients now and retain the departed damage source."""

    @classmethod
    def setUpClass(cls):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from common import ROOT
        from native_database_fixture import finish_bound_native_database
        from scripts.build_test_database import build_fixture_database

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        shared = json.loads((fixtures / "shared-card-records.json").read_bytes())["cards"]
        support = ("Mountain", "Plains", "Swamp", "Island", "Darksteel Myr", "Isamaru, Hound of Konda",
                   "Ashcoat Bear", "Act of Treason", "Cremate", "Gladecover Scout", "Safe Passage")
        legalities = {
            "alchemy": "not_legal", "brawl": "not_legal", "commander": "legal", "competitivebrawl": "not_legal",
            "duel": "legal", "future": "not_legal", "gladiator": "not_legal", "historic": "not_legal",
            "legacy": "legal", "modern": "legal", "oathbreaker": "legal", "oldschool": "not_legal",
            "pauper": "not_legal", "paupercommander": "not_legal", "penny": "legal", "pioneer": "not_legal",
            "predh": "not_legal", "premodern": "not_legal", "standard": "not_legal", "standardbrawl": "not_legal",
            "timeless": "not_legal", "tlr": "not_legal", "vintage": "legal",
        }
        piru = "dcd13eab-7ed7-4e95-bdae-d140c1ff84df"
        caster = "f1352a81-6fd5-4c4d-ada4-b81d3a9f74c0"
        cards = [
            {
                "oracle_id": piru, "name": "Piru, the Volatile", "mana_cost": "{2}{R}{R}{W}{W}{B}{B}", "cmc": 8.0,
                "type_line": "Legendary Creature — Elder Dragon", "power": "7", "toughness": "7",
                "oracle_text": "Flying, lifelink\nAt the beginning of your upkeep, sacrifice Piru unless you pay "
                               "{R}{W}{B}.\nWhen Piru dies, it deals 7 damage to each nonlegendary creature.",
                "colors": ["B", "R", "W"], "color_identity": ["B", "R", "W"], "keywords": ["Flying", "Lifelink"],
                "layout": "normal", "produced_mana": [], "faces": [], "loyalty": None, "defense": None,
                "released_at": "2021-06-18", "legalities": legalities,
            },
            {
                "oracle_id": caster, "name": "Dagger Caster", "mana_cost": "{3}{R}", "cmc": 4.0,
                "type_line": "Creature — Lizard Rogue", "power": "2", "toughness": "3",
                "oracle_text": "When this creature enters, it deals 1 damage to each opponent and 1 damage to "
                               "each creature your opponents control.",
                "colors": ["R"], "color_identity": ["R"], "keywords": [], "layout": "normal",
                "produced_mana": [], "faces": [], "loyalty": None, "defense": None, "released_at": "2019-01-25",
                "legalities": {**legalities, "brawl": "legal", "competitivebrawl": "legal", "gladiator": "legal",
                               "historic": "legal", "penny": "not_legal", "pioneer": "legal", "timeless": "legal"},
            },
        ]
        rulings = [
            {
                "oracle_id": piru, "published_at": "2021-06-18", "source": "wotc",
                "comment": "Because Piru had lifelink when it was on the battlefield, you will gain life equal to "
                           "the damage it deals as its last triggered ability resolves.",
            },
            {
                "oracle_id": caster, "published_at": "2019-01-25", "source": "wotc",
                "comment": "In a Two-Headed Giant game, Dagger Caster’s ability causes the opposing team to lose 2 life.",
            },
        ]
        fixture = folder / "triggered-mass-damage.json"
        fixture.write_text(json.dumps({
            "schema_version": 1, "source": "pinned Oracle 0ec26cce4105ca96083453d98cfa50974b149de096aeb276f4844394bfd9a813",
            "cards": [*cards, *(shared[name] for name in support)], "rulings": rulings,
        }), encoding="utf-8")
        path = folder / "triggered-mass-damage.sqlite3"
        build_fixture_database([fixtures / "bound-effect-program-cards.json", fixture], path)
        finish_bound_native_database(cls, path, deck_name="Triggered mass damage")

    def _reject(self, game, seat, command):
        from runtime_assertion_support import assert_rejected_action_preserves_state_hash

        assert_rejected_action_preserves_state_hash(self, game, "pilot:" + seat, command)

    def _finish(self, game, private):
        self.assertFalse(game.state.stack)
        before = authoritative_state_hash(game.state)
        loaded = self.replay(game, load=True)
        self.assertEqual(before, authoritative_state_hash(loaded.state))
        for seat in "ABD":
            self.assertNotIn(private.ref, json.dumps(loaded.packet("pilot:" + seat, full=True)))

    def _batch(self, game, source, amount, count):
        event, = (e for e in game.state.events if e.code == "effect.damage.fixed_set")
        self.assertEqual((source.ref, amount, count),
                         (event.details["source"], event.details["assigned_amount"], event.details["recipient_count"]))

    def test_exact_self_triggers_and_independent_mass_damage_authority(self):
        from quorune.card_programs.binding import bind_semantic_program_runtime

        registry = self.registry
        game = self.session(12014900)
        for name, amount, original, unsupported in (
            ("Piru, the Volatile", 7, "each nonlegendary creature", "each nonlegendary creature target player controls"),
            ("Dagger Caster", 1, "and 1 damage", "and 2 damage"),
        ):
            with self.subTest(card=name):
                record = self.db.lookup(name, fuzzy=False)
                options = {"capability_registry": registry, "capability_profile": "commander_review"}
                ir = compile_oracle_card(record, **options)
                self.assertEqual("exact", ir.status, ir.material_residuals)
                self.assertEqual((), ir.material_residuals)
                face, = ir.faces
                node, = (n for n in face.nodes if any(e["op"] == "damage_fixed_set" for e in n.effects))
                self.assertEqual(record.oracle_text.splitlines()[-1], node.text)
                self.assertIsNone(node.target_schema)
                effect, = node.effects
                self.assertEqual(("$source", amount), (effect["source"], effect["amount"]))
                spec = FixedDamageSetSpec.from_dict({"groups": effect["groups"]})
                required = ["damage.batch.fixed_set"]
                if amount == 7:
                    self.assertEqual((PermanentDamageGroup(ObjectQuerySpec(
                        zones=("battlefield",), types_all=("creature",), excluded_supertypes=("legendary",),
                    )),), spec.groups)
                    required.append("target.permanent.characteristic_predicate")
                else:
                    self.assertEqual((PlayerDamageGroup(PlayerDamageRelation.OPPONENTS), PermanentDamageGroup(
                        ObjectQuerySpec(zones=("battlefield",), types_all=("creature",)),
                        controller_relation=PermanentControllerRelation.OPPONENTS,
                    )), spec.groups)
                changed = replace(record, oracle_text=record.oracle_text.replace(original, unsupported))
                self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)
                source = self.add(game.engine, name)
                self.assert_closed(game, source)
                programs = game.engine.semantics.programs_for_oracle(source.oracle_id)
                self.assertTrue(all(game.engine.semantic_program_is_current_trusted(p) for p in programs))
                program, = (p for p in programs if any(e["op"] == "damage_fixed_set" for e in p.effects))
                binding = {"capability_registry": registry, "profile": "commander_review"}
                bound = bind_semantic_program_runtime(program, **binding)
                self.assertTrue(bound["strict"], bound)
                if amount == 7:
                    group, = effect["groups"]
                    changed_query = {**group["query"], "excluded_supertypes": ["snow"]}
                    forged = {**effect, "groups": [{**group, "query": changed_query}]}
                    denied = bind_semantic_program_runtime(replace(program, effects=[forged]), **binding)
                    self.assertFalse(denied["strict"], denied)
                for cap in required:
                    self.assertIn(cap, node.capability_dependencies)
                    self.assertIn(cap, bound["required_registered_capabilities"])
                    deps = tuple(c for c in program.capability_dependencies if c != cap)
                    altered = replace(program, capability_dependencies=deps,
                                      capability_closure=registry.closure(deps, profile="commander_review").to_dict())
                    invalid = bind_semantic_program_runtime(altered, **binding)
                    self.assertFalse(invalid["strict"], invalid)
                    self.assertIn("capability:undeclared_runtime_dependency:" + cap, invalid["blockers"])

    def test_upkeep_payment_or_sacrifice_preserves_departing_lifelink_and_excludes_legendary_creatures(self):
        for index, outcome in enumerate(("paid", "exile", "prevent")):
            with self.subTest(outcome=outcome):
                game = self.session(12014910 + index)
                game.state.config.semantic_policy = "trusted_only"
                source = self.add(game.engine, "Piru, the Volatile")
                own = self.add(game.engine, "Grizzly Bears")
                myr = self.add(game.engine, "Darksteel Myr", seat="B")
                legend = self.add(game.engine, "Isamaru, Hound of Konda", seat="C")
                other = self.add(game.engine, "Generic Bound Body", seat="D")
                private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
                third = "Forest" if outcome == "prevent" else "Swamp"
                lands = [self.add(game.engine, land) for land in ("Mountain", "Plains", third)]
                if outcome != "paid":
                    prevent = outcome == "prevent"
                    reply = self.add(game.engine, "Safe Passage" if prevent else "Cremate", seat="B", zone="hand")
                    for i in range(3 if prevent else 1):
                        self.add(game.engine, "Plains" if prevent else "Swamp", seat="B", ref=f"response-land-{i}")
                self.assert_closed(game, source)
                self.assertTrue({"flying", "lifelink"} <= set(game.engine._combat_keywords(source)))
                self.enter_owner_upkeep(game)
                choice = self.resolve(game)
                self.assertEqual(("semantic.choice", ["A"]), (choice.kind, choice.actors))
                command = {"action_id": "choose", "pay": outcome == "paid"}
                self._reject(game, "B", command)
                self._reject(game, "A", {"action_id": "choose", "pay": "yes"})
                if third == "Forest":
                    self._reject(game, "A", {"action_id": "choose", "pay": True})
                game = self.replay(game, load=True)
                result = game.act("pilot:A", command)
                self.assertTrue(result.ok, result.summary)
                self.assertEqual([outcome == "paid"] * 3, [game.state.cards[c.object_id].tapped for c in lands])
                if outcome == "paid":
                    self.assertIsNone(self.resolve(game))
                    self.assertEqual("battlefield", game.state.cards[source.object_id].zone)
                    self.assertEqual(40, game.state.players["A"].life)
                    self.assertFalse(any(e.code == "effect.damage.fixed_set" for e in game.state.events))
                else:
                    self.assertEqual("graveyard", game.state.cards[source.object_id].zone)
                    death, = game.state.stack
                    self.assertEqual((source.object_id, "A", []), (death.source_object_id, death.controller, death.targets))
                    self.cast_for(game, "B", reply, [] if prevent else [source.ref])
                    self.resolve_top(game)
                    self.assertEqual("graveyard" if prevent else "exile", game.state.cards[source.object_id].zone)
                    game = self.replay(game, load=True)
                    self.assertIsNone(self.resolve(game))
                    self._batch(game, source, 7, 3)
                    for creature in (own, other):
                        self.assertEqual("graveyard", game.state.cards[creature.object_id].zone)
                    self.assertEqual("battlefield", game.state.cards[myr.object_id].zone)
                    self.assertEqual(0 if prevent else 7, game.state.cards[myr.object_id].marked_damage)
                    self.assertEqual("battlefield", game.state.cards[legend.object_id].zone)
                    self.assertEqual(0, game.state.cards[legend.object_id].marked_damage)
                    gain = 14 if prevent else 21
                    self.assertEqual((40 + gain, 40, 40, 40), tuple(game.state.players[s].life for s in "ABCD"))
                    self.assertEqual([("A", source.ref, gain)], [
                        (e.actor, e.details["source"], e.details["amount"])
                        for e in game.state.events if e.code == "damage.lifelink"
                    ])
                self._finish(game, private)

    def test_entry_batch_keeps_opponent_scope_after_control_change_late_entry_and_source_bounce(self):
        from scenario_protocol_fixture import prepare_checkpoint

        game = self.session(12014920)
        game.state.config.semantic_policy = "trusted_only"
        source = self.add(game.engine, "Dagger Caster", zone="hand")
        own = self.add(game.engine, "Generic Bound Body", ref="own-body")
        borrowed = self.add(game.engine, "Grizzly Bears", seat="B")
        theft = self.add(game.engine, "Act of Treason", zone="hand")
        victim = self.add(game.engine, "Gladecover Scout", seat="B")
        other = self.add(game.engine, "Generic Bound Body", seat="C", ref="other-body")
        late = self.add(game.engine, "Ashcoat Bear", seat="D", zone="hand")
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        private = self.add(game.engine, "Generic Bound Growth", seat="C", zone="hand")
        for i in range(7):
            self.add(game.engine, "Mountain", ref=f"cast-land-{i}")
        self.add(game.engine, "Island", seat="B")
        for i in range(2):
            self.add(game.engine, "Forest", seat="D", ref=f"flash-land-{i}")
        prepare_checkpoint(self, game, source)
        self.cast_for(game, "A", theft, [borrowed.ref])
        self.assertIsNone(self.resolve(game))
        self.assertEqual("A", game.state.cards[borrowed.object_id].controller)
        self._reject(game, "B", {"action_id": "cast:" + source.ref, "pay": "auto"})
        self.cast_for(game, "A", source)
        self.resolve_top(game)
        entry, = game.state.stack
        self.assertEqual((source.object_id, "A", []), (entry.source_object_id, entry.controller, entry.targets))
        self.cast_for(game, "B", bounce, [source.ref])
        self.resolve_top(game)
        self.cast_for(game, "D", late)
        self.resolve_top(game)
        game = self.replay(game, load=True)
        self.assertIsNone(self.resolve(game))
        self._batch(game, source, 1, 6)
        self.assertEqual("hand", game.state.cards[source.object_id].zone)
        self.assertEqual("graveyard", game.state.cards[victim.object_id].zone)
        self.assertEqual((40, 39, 39, 39), tuple(game.state.players[s].life for s in "ABCD"))
        for card, amount in ((own, 0), (borrowed, 0), (other, 1), (late, 1)):
            self.assertEqual(amount, game.state.cards[card.object_id].marked_damage)
        self._finish(game, private)

    def test_two_headed_giant_both_opponents_lose_one_from_the_shared_total(self):
        from scenario_protocol_fixture import prepare_checkpoint

        game = self.session(12014921)
        source = self.add(game.engine, "Dagger Caster", zone="hand")
        bodies = {s: self.add(game.engine, "Generic Bound Body", seat=s, ref=f"team-body-{s}") for s in "ABCD"}
        for i in range(4):
            self.add(game.engine, "Mountain", ref=f"team-land-{i}")
        # Exercise the paired ledger below format admission on the same four-seat board.
        game.state.config.format_name = "two_headed_giant"
        game.state.config.giant_teams = dict(zip("ABCD", "xyxy"))
        prepare_checkpoint(self, game, source)
        offer = self.action(game, "A", source)
        accepted = game.act("pilot:A", {"action_id": offer["id"], "targets": [], "pay": "auto"})
        self.assertTrue(accepted.ok, accepted.summary)
        self.assertIsNone(self.resolve(game))
        self._batch(game, source, 1, 4)
        self.assertEqual((40, 38, 40, 38), tuple(game.state.players[s].life for s in "ABCD"))
        self.assertEqual([0, 1, 0, 1], [game.state.cards[bodies[s].object_id].marked_damage for s in "ABCD"])
        self.assertEqual(0, game.state.cards[source.object_id].marked_damage)
        self.replay(game, load=True)


if __name__ == "__main__":
    unittest.main()
