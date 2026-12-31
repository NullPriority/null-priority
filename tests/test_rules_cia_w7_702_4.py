"""Wave 7 conformance tests for CR 702.40a (Storm), 702.21a (Ward), 702.44a (Sunburst), and 702.122a (Crew)."""

from __future__ import annotations

import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest

from common import ROOT
from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.compiler.ward_cost_templates import fixed_ward_spec, quoted_other_creature_life_ward
from quorune.crew import (
    CrewAbilityError,
    OrdinaryCrewAbilitySpec,
    compile_ordinary_crew_ability,
    crew_candidates,
)
from quorune.engine import CommanderEngine, TURN_STEPS
from quorune.errors import GameRuleError, StateInvariantError
from quorune.model import CardInstance, GameConfig, GameState, PlayerState, StackItem, TurnEntry
from quorune.object_query import ObjectQueryResult
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash, checkpoint_envelope, replay_record
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.crew_capability_shapes import ordinary_crew_node_capabilities
from quorune.rules.ward_experience import ward_price_on_resolution
from quorune.rules.ward_sacrifice import ward_sacrifice_is_eligible
from quorune.semantic_runtime.sunburst import (
    SUNBURST_CREATURE_COUNTER,
    SUNBURST_NONCREATURE_COUNTER,
    SunburstEntryCounterHandler,
    SunburstError,
    SunburstSpec,
    spent_color_count,
)
from quorune.semantic_runtime.zone_replacement_model import ZoneChangeSubjectSnapshot, ZoneReplacementError
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.storm import (
    STORM_SEMANTIC_KEY,
    compiled_storm_specs,
    prior_storm_spell_count,
    storm_trigger_items,
    validated_storm_trigger,
)
from quorune.trigger_participation import (
    WARD_EXPERIENCE_VERSION,
    WardSacrificeScope,
    WardSpec,
)
from quorune.zone_trigger_events import ZoneTransitionKind
from scripts.build_test_database import build_fixture_database


def _make_state_and_session(db: CardDatabase, programs: SemanticRegistry, cards: dict[str, CardInstance], players: dict[str, PlayerState], *, game_id: str, active: str = "A"):
    state = GameState(
        game_id=game_id,
        config=GameConfig(
            auto_draw=False,
            auto_pass_empty_priority=False,
            semantic_policy="trusted_only",
            review_profile="commander_review",
        ),
        players=players,
        cards=cards,
        deck_names={},
        commander_oracle_ids={},
        turn_order=list(players.keys()),
        current_turn=TurnEntry("turn-1", active, False),
        active_player=active,
        last_normal_turn_player=active,
        turn_sequence=1,
        started=True,
        phase="precombat_main",
        step="main",
        phase_index=TURN_STEPS.index(("precombat_main", "main")),
    )
    engine = CommanderEngine(db, state, programs)
    engine._grant_priority(active)
    engine.pump()
    session = CommanderSession(
        db,
        engine,
        StateProjector(db, state),
        initial_checkpoint=checkpoint_envelope(state),
    )
    return session, engine


def _advance_to(session: CommanderSession, predicate, *, limit: int = 80) -> None:
    for _ in range(limit):
        if predicate(session.state):
            return
        actors = list(session.pending_principals())
        if not actors:
            session.engine.permissions.invalidate_current()
            session.engine.state.priority_player = None
            session.engine._prepare_stack_resolution()
            continue
        res = session.act(actors[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed: {res.summary}")
    raise AssertionError(f"Predicate not satisfied within {limit} steps; stack={session.state.stack}")


class RulesCiaW7StormTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        fixture = Path(cls.tmp.name) / "cia-w7-storm.json"
        fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "oracle_id": "c1a70240-0000-4000-8000-000000000001",
                            "name": "CIA W7 Storm Pulse",
                            "type_line": "Instant",
                            "oracle_text": "You gain 2 life.\nStorm",
                            "keywords": ["Storm"],
                            "colors": ["G"],
                            "color_identity": ["G"],
                            "mana_cost": "{1}{G}",
                            "cmc": 2.0,
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                        {
                            "oracle_id": "c1a70240-0000-4000-8000-000000000002",
                            "name": "CIA W7 Storm Bolt",
                            "type_line": "Instant",
                            "oracle_text": "Target player loses 1 life.\nStorm",
                            "keywords": ["Storm"],
                            "colors": ["R"],
                            "color_identity": ["R"],
                            "mana_cost": "{R}",
                            "cmc": 1.0,
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        db_path = Path(cls.tmp.name) / "cia-w7-storm.sqlite3"
        build_fixture_database([fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.capabilities = load_default_capability_registry()

    def _setup(self, card_name: str, *, game_id: str):
        record = self.db.lookup(card_name)
        programs = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            programs,
            (record,),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="provisional",
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
            promote_exact_effect_programs=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABCD"}
        players["A"].mana_pool.update({"C": 10, "G": 10, "R": 10})
        card = CardInstance(
            object_id="cia-w7-storm-card",
            ref="WS1",
            oracle_id=record.oracle_id,
            printed_name=record.name,
            owner="A",
            controller="A",
            zone="hand",
            known_to=["A"],
        )
        players["A"].zones["hand"].append(card.object_id)
        session, engine = _make_state_and_session(
            self.db, programs, {card.object_id: card}, players, game_id=game_id
        )
        return session, engine, card

    def _record_prior(self, engine: CommanderEngine, count: int) -> None:
        for idx in range(1, count + 1):
            engine._log("A", "stack.cast", f"Prior {idx}", {"stack": f"p-{idx}"})
            engine._record_turn_history(
                "spell_cast", actor="A", object_incarnation=f"p:{idx}", types=("instant",)
            )

    def test_cia_w7_702_40a_storm_positive_counts_prior_spells_and_replays(self) -> None:
        session, engine, card = self._setup("CIA W7 Storm Pulse", game_id="cia-w7-storm-pos")
        self._record_prior(engine, 2)
        start_life = engine.state.players["A"].life
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        self.assertEqual(2, prior_storm_spell_count(engine))
        res = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"cast:{card.ref}", "pay": "auto"})

        triggers = [it for it in engine.state.stack if it.semantic_key == STORM_SEMANTIC_KEY]
        self.assertEqual(1, len(triggers))
        self.assertEqual(2, triggers[0].context["copy_count"])

        _advance_to(session, lambda s: not s.stack)
        # 2 copies + original = 3 * 2 life = +6 life
        self.assertEqual(start_life + 6, engine.state.players["A"].life)

        out = Path(self.tmp.name) / "cia-w7-storm-replay"
        session.save(out, include_review=False)
        replayed = replay_record(out, self.db, verify=True)
        self.assertEqual(authoritative_state_hash(engine.state), replayed["final_state_hash"])

    def test_cia_w7_702_40a_storm_negative_face_down_spell_suppresses_printed_storm(self) -> None:
        # CR 708.2 + 702.40a: a face-down spell has no printed Storm ability.
        _, engine, card = self._setup("CIA W7 Storm Pulse", game_id="cia-w7-storm-fd")
        self.assertEqual(1, len(compiled_storm_specs(engine, card)))

        face_down_card = replace(card, face_down=True)
        self.assertEqual((), compiled_storm_specs(engine, face_down_card))
        dummy_spell = StackItem(
            stack_id="fd-stack-1",
            ref="SFD1",
            kind="spell",
            controller="A",
            label="Face-down spell",
            card_object_id=face_down_card.object_id,
            semantic_key="builtin:face_down",
            visibility=list(engine.seats),
        )
        self.assertEqual(
            (),
            storm_trigger_items(
                engine, spell=dummy_spell, card=face_down_card, program=None, prior_spell_count=3
            ),
        )

    def test_cia_w7_702_40a_storm_negative_malformed_trigger_fails_closed(self) -> None:
        good_base = dict(
            stack_id="st-1",
            ref="ST1",
            kind="triggered_ability",
            controller="A",
            label="Bad Storm",
            semantic_key=STORM_SEMANTIC_KEY,
            visibility=["A"],
        )
        for bad_context in (
            {"copy_count": -1, "copy_template": {}},
            {"copy_count": True, "copy_template": {}},
            {"copy_count": 1, "copy_template": "not-a-dict"},
            {"copy_count": 1, "copy_template": {}, "storm_instance": 1},
            {"copy_count": 1, "copy_template": {}, "storm_spec": {"kind": "gravestorm"}, "storm_instance": 1},
        ):
            with self.subTest(bad_context=bad_context):
                with self.assertRaises(StateInvariantError):
                    validated_storm_trigger(StackItem(**good_base, context=bad_context))

    def test_cia_w7_702_40a_storm_interaction_targeted_copy_retargets_and_revalidates(self) -> None:
        session, engine, card = self._setup("CIA W7 Storm Bolt", game_id="cia-w7-storm-target")
        self._record_prior(engine, 1)
        b_start = engine.state.players["B"].life
        c_start = engine.state.players["C"].life
        session.initial_checkpoint = checkpoint_envelope(engine.state)

        res = scenario.accepted_action(self, session.act,
            "pilot:A", {"action_id": f"cast:{card.ref}", "pay": "auto", "targets": ["B"]}
        )

        _advance_to(
            session,
            lambda s: s.pending_decision is not None and s.pending_decision.kind == "semantic.storm",
        )
        # Retarget copy to C while original stays on B.
        choose_res = session.act("pilot:A", {"action_id": "choose", "copy_targets": [["C"]]})
        self.assertTrue(choose_res.ok, choose_res.summary)

        _advance_to(session, lambda s: not s.stack)
        self.assertEqual(b_start - 1, engine.state.players["B"].life)
        self.assertEqual(c_start - 1, engine.state.players["C"].life)

        out = Path(self.tmp.name) / "cia-w7-storm-target-replay"
        session.save(out, include_review=False)
        replayed = replay_record(out, self.db, verify=True)
        self.assertEqual(authoritative_state_hash(engine.state), replayed["final_state_hash"])


class RulesCiaW7WardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        fixture = Path(cls.tmp.name) / "cia-w7-ward.json"
        fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "oracle_id": "c1a70221-0000-4000-8000-000000000001",
                            "name": "CIA W7 Ward Bear",
                            "type_line": "Creature — Bear",
                            "oracle_text": "Ward {2}",
                            "keywords": ["Ward"],
                            "colors": ["G"],
                            "color_identity": ["G"],
                            "mana_cost": "{1}{G}",
                            "cmc": 2.0,
                            "power": "2",
                            "toughness": "2",
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                        {
                            "oracle_id": "c1a70221-0000-4000-8000-000000000002",
                            "name": "CIA W7 Ward Kill",
                            "type_line": "Instant",
                            "oracle_text": "Destroy target creature.",
                            "keywords": [],
                            "colors": ["B"],
                            "color_identity": ["B"],
                            "mana_cost": "{0}",
                            "cmc": 0.0,
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        db_path = Path(cls.tmp.name) / "cia-w7-ward.sqlite3"
        build_fixture_database([fixture], db_path)
        cls.db = CardDatabase(db_path)
        cls.addClassCleanup(cls.db.close)
        cls.capabilities = load_default_capability_registry()

    def _setup(self, *, caster: str, owner: str, mana: int = 4, game_id: str):
        target_rec = self.db.lookup("CIA W7 Ward Bear")
        spell_rec = self.db.lookup("CIA W7 Ward Kill")
        programs = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            self.db,
            programs,
            (target_rec, spell_rec),
            capability_registry=self.capabilities,
            capability_profile="commander_review",
            trust_level="provisional",
            promote_exact_runtime_handlers=True,
            promote_exact_trigger_programs=True,
            promote_exact_effect_programs=True,
            promote_exact_capability_declarations=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "ABC"}
        players[caster].mana_pool["C"] = mana
        target = CardInstance("w-target", "WT1", target_rec.oracle_id, target_rec.name, owner, owner, "battlefield")
        spell = CardInstance("w-spell", "WS1", spell_rec.oracle_id, spell_rec.name, caster, caster, "hand", known_to=[caster])
        players[owner].zones["battlefield"].append("w-target")
        players[caster].zones["hand"].append("w-spell")
        return _make_state_and_session(
            self.db, programs, {"w-target": target, "w-spell": spell}, players, game_id=game_id, active=caster
        )

    def test_cia_w7_702_21a_ward_positive_counter_and_pay_with_replay(self) -> None:
        # Opponent declines -> spell countered, target stays.
        session, engine = self._setup(caster="A", owner="B", mana=4, game_id="cia-w7-ward-decline")
        res = session.act("pilot:A", {"action_id": "cast:WS1", "pay": "auto", "targets": ["WT1"]})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual("builtin:ward", engine.state.stack[-1].semantic_key)
        _advance_to(session, lambda s: s.pending_decision is not None and s.pending_decision.kind == "semantic.choice")
        decline = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": "choose", "pay": False})
        _advance_to(session, lambda s: not s.stack)
        self.assertEqual("battlefield", engine.state.cards["w-target"].zone)
        self.assertEqual("graveyard", engine.state.cards["w-spell"].zone)

        out = Path(self.tmp.name) / "cia-w7-ward-replay"
        session.save(out, include_review=False)
        replayed = replay_record(out, self.db, verify=True)
        self.assertEqual(authoritative_state_hash(engine.state), replayed["final_state_hash"])

        # Controller targeting own permanent does NOT trigger Ward.
        own_session, own_engine = self._setup(caster="B", owner="B", mana=4, game_id="cia-w7-ward-own")
        own_res = own_session.act("pilot:B", {"action_id": "cast:WS1", "pay": "auto", "targets": ["WT1"]})
        self.assertTrue(own_res.ok, own_res.summary)
        self.assertFalse(any(it.semantic_key == "builtin:ward" for it in own_engine.state.stack))

    def test_cia_w7_702_21a_ward_negative_unrepresented_wording_fails_closed(self) -> None:
        for supported in (
            "Ward—Discard a card at random.",
            "Ward—Discard an enchantment, instant, or sorcery card.",
            "Ward—Collect evidence 6.",
        ):
            with self.subTest(supported=supported):
                self.assertIsNotNone(fixed_ward_spec(supported))
        for unsupported in (
            "Ward—{W/U}",
            "Ward—Sacrifice a land.",
        ):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(fixed_ward_spec(unsupported))
        # Granted non-life Ward stays outside quoted_other_creature_life_ward.
        self.assertIsNone(
            quoted_other_creature_life_ward("other creatures you control", '"Ward—Discard a card."')
        )
        # Supported granted fixed-life Ward still lowers cleanly.
        lowered = quoted_other_creature_life_ward("other creatures you control", '"Ward—Pay 2 life."')
        self.assertIsNotNone(lowered)

    def test_cia_w7_702_21a_ward_interaction_sacrifice_eligibility_and_experience_quote(self) -> None:
        def row(*, zone="battlefield", controller="A", phased_out=False, sacrifice_prohibited=False, types=(), subtypes=(), mana_value=0.0):
            return ObjectQueryResult(
                object_id="O",
                ref="R",
                printed_name="Test",
                owner=controller,
                controller=controller,
                zone=zone,
                types=tuple(types),
                subtypes=tuple(subtypes),
                mana_value=mana_value,
                phased_out=phased_out,
                sacrifice_prohibited=sacrifice_prohibited,
                logical_object_id="O@0",
            )

        self.assertTrue(ward_sacrifice_is_eligible(WardSacrificeScope.CREATURE, row(types=("creature",)), payer="A"))
        self.assertFalse(ward_sacrifice_is_eligible(WardSacrificeScope.CREATURE, row(types=("creature",), sacrifice_prohibited=True), payer="A"))
        self.assertFalse(ward_sacrifice_is_eligible(WardSacrificeScope.CREATURE, row(types=("creature",), phased_out=True), payer="A"))
        self.assertTrue(ward_sacrifice_is_eligible(WardSacrificeScope.FOOD_ARTIFACT, row(types=("artifact",), subtypes=("food",)), payer="A"))
        self.assertFalse(ward_sacrifice_is_eligible(WardSacrificeScope.THREE_NONLAND_PERMANENTS, row(types=("land",)), payer="A"))
        self.assertTrue(ward_sacrifice_is_eligible(WardSacrificeScope.PERMANENT_WITH_POSITIVE_MANA_VALUE, row(mana_value=1.0), payer="A"))
        self.assertFalse(ward_sacrifice_is_eligible(WardSacrificeScope.PERMANENT_WITH_POSITIVE_MANA_VALUE, row(mana_value=0.0), payer="A"))

        exp_spec = WardSpec(schema_version=WARD_EXPERIENCE_VERSION, experience_cost=True).to_dict()
        item = SimpleNamespace(controller="B", context={"ward_spec": exp_spec})
        players = {"B": SimpleNamespace(counters={"experience": 4})}
        self.assertEqual({"schema_version": 1, "generic_cost": 4}, ward_price_on_resolution(players, item))
        with self.assertRaises(GameRuleError):
            ward_price_on_resolution({}, item)


class RulesCiaW7SunburstTests(unittest.TestCase):
    def _subject(
        self,
        *,
        origin="stack",
        destination="battlefield",
        transition_kind=ZoneTransitionKind.ORDINARY,
        mana_colors_spent=("W", "U"),
    ) -> ZoneChangeSubjectSnapshot:
        return ZoneChangeSubjectSnapshot(
            object_id="sb-1",
            object_ref="SB1",
            logical_object_id="sb-1@0",
            owner="A",
            controller="A",
            origin=origin,
            destination=destination,
            destination_controller="A",
            entry_face_id="front",
            object_types=("artifact", "creature"),
            is_card_object=True,
            transition_kind=transition_kind,
            mana_colors_spent=mana_colors_spent,
        )

    def test_cia_w7_702_44a_sunburst_positive_creature_vs_noncreature_specs(self) -> None:
        creature_spec = SunburstSpec.for_printed_types(("artifact", "creature"))
        artifact_spec = SunburstSpec.for_printed_types(("artifact",))
        self.assertEqual(SUNBURST_CREATURE_COUNTER, creature_spec.counter_name)
        self.assertEqual(SUNBURST_NONCREATURE_COUNTER, artifact_spec.counter_name)

        handler = SunburstEntryCounterHandler()
        effect = handler.subject_replacement_effect(
            creature_spec.handler_descriptor(),
            subject=self._subject(mana_colors_spent=("G", "W")),
            component_id="prog:0",
        )
        self.assertIsNotNone(effect)
        self.assertEqual("+1/+1", effect.operations[0].counter_name)
        self.assertEqual(2, effect.operations[0].amount)

        noncreature_effect = handler.subject_replacement_effect(
            artifact_spec.handler_descriptor(),
            subject=self._subject(mana_colors_spent=("W", "U", "B", "R", "G")),
            component_id="prog:1",
        )
        self.assertIsNotNone(noncreature_effect)
        self.assertEqual("charge", noncreature_effect.operations[0].counter_name)
        self.assertEqual(5, noncreature_effect.operations[0].amount)

    def test_cia_w7_702_44a_sunburst_negative_nonstack_colorless_and_invalid_colors(self) -> None:
        handler = SunburstEntryCounterHandler()
        desc = SunburstSpec.for_printed_types(("artifact",)).handler_descriptor()
        self.assertEqual(0, spent_color_count(self._subject(origin="graveyard")))
        self.assertEqual(0, spent_color_count(self._subject(destination="graveyard")))
        self.assertEqual(0, spent_color_count(self._subject(mana_colors_spent=())))
        self.assertIsNone(
            handler.subject_replacement_effect(
                desc, subject=self._subject(origin="hand", mana_colors_spent=("W",)), component_id="p:0"
            )
        )
        with self.assertRaises(SunburstError):
            SunburstSpec("loyalty")
        with self.assertRaises(ZoneReplacementError):
            self._subject(mana_colors_spent=("C",))
        with self.assertRaises(ZoneReplacementError):
            self._subject(mana_colors_spent=("G", "W", "G"))

    def test_cia_w7_702_44a_sunburst_interaction_printed_types_compile_exact(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "cia-w7-sb.sqlite3"
        build_fixture_database(
            [
                ROOT / "tests" / "fixtures" / "scryfall-exact-lists.json",
                ROOT / "tests" / "fixtures" / "sunburst-cards.json",
            ],
            db_path,
        )
        db = CardDatabase(db_path)
        self.addCleanup(db.close)
        caps = load_default_capability_registry()
        manta = db.lookup("Skyreach Manta")
        prism = db.lookup("Pentad Prism")
        for rec, expected_counter in ((manta, "+1/+1"), (prism, "charge")):
            ir = compile_oracle_card(rec, capability_registry=caps, capability_profile="commander_review")
            node = next(n for n in ir.faces[0].nodes if n.template_id == "sunburst-cast-entry-counter-v1")
            self.assertTrue(node.exact)
            self.assertEqual(expected_counter, node.handlers[0]["counter_name"])


class RulesCiaW7CrewTests(unittest.TestCase):
    def test_cia_w7_702_122a_crew_positive_negative_and_shape_validation(self) -> None:
        spec = compile_ordinary_crew_ability(
            material_line="Crew 3", oracle_line="Crew 3", line_index=0
        )
        self.assertIsNotNone(spec)
        assert spec is not None
        self.assertEqual(3, spec.threshold)
        self.assertFalse(spec.once_each_turn)
        self.assertEqual(spec, OrdinaryCrewAbilitySpec.from_dict(spec.to_dict()))

        limited = "Crew 1. Activate only once each turn."
        limited_spec = compile_ordinary_crew_ability(
            material_line=limited, oracle_line=limited, line_index=0
        )
        self.assertIsNotNone(limited_spec)
        assert limited_spec is not None
        self.assertEqual(1, limited_spec.threshold)
        self.assertTrue(limited_spec.once_each_turn)
        self.assertEqual(limited_spec, OrdinaryCrewAbilitySpec.from_dict(limited_spec.to_dict()))

        # Negative: unsupported wording returns None cleanly.
        for unsupported in ("Crew X", "Crew 1. Activate only twice each turn.", "Crew -1", "Crews 2"):
            with self.subTest(unsupported=unsupported):
                self.assertIsNone(
                    compile_ordinary_crew_ability(
                        material_line=unsupported, oracle_line=unsupported, line_index=0
                    )
                )

        # Negative: malformed descriptor fields fail closed.
        with self.assertRaises(CrewAbilityError):
            OrdinaryCrewAbilitySpec(ability_id="bad", line_index=0, oracle_line="Crew 1", threshold=1)
        with self.assertRaises(CrewAbilityError):
            OrdinaryCrewAbilitySpec(ability_id="ab1", line_index=0, oracle_line="Crew -1", threshold=-1)

        # Capability shape gate accepts only exact additive Artifact/Creature + zero-mana cost.
        valid_cost = {
            "text": "Crew 2",
            "mana": {k: 0 for k in ("GENERIC", "W", "U", "B", "R", "G", "C")},
            "complex_symbols": [],
            "tap_source": False,
            "untap_source": False,
            "discard_source": False,
            "sacrifice_source": False,
            "exile_source": False,
            "life_payment": 0,
            "energy_payment": 0,
            "loyalty_delta": None,
            "choices": [],
            "uncompiled_costs": [],
            "crew": 2,
        }
        valid_effect = (
            {"op": "add_types_until_end_of_turn", "card": "$source.zone_object", "types": ["Artifact", "Creature"]},
        )
        self.assertEqual(
            ("activation.crew.fixed_power",),
            ordinary_crew_node_capabilities(
                effects=valid_effect, target_schema=None, mechanic_ids=("crew",), cost_schema=valid_cost
            ),
        )
        # Mutating mana or effect fails closed to empty tuple.
        bad_cost = {**valid_cost, "mana": {**valid_cost["mana"], "GENERIC": 1}}
        self.assertEqual(
            (),
            ordinary_crew_node_capabilities(
                effects=valid_effect, target_schema=None, mechanic_ids=("crew",), cost_schema=bad_cost
            ),
        )
        bad_effect = (
            {"op": "add_types_until_end_of_turn", "card": "$source.zone_object", "types": ["Creature"]},
        )
        self.assertEqual(
            (),
            ordinary_crew_node_capabilities(
                effects=bad_effect, target_schema=None, mechanic_ids=("crew",), cost_schema=valid_cost
            ),
        )


    def test_cia_w7_702_122a_crew_live_activation_subtypes_and_replay(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        db_path = Path(tmp.name) / "cia-w7-crew.sqlite3"
        fixture = Path(tmp.name) / "cia-w7-crew.json"
        fixture.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "rulings": [],
                    "cards": [
                        {
                            "oracle_id": "c1a70222-0000-4000-8000-000000000001",
                            "name": "CIA W7 Test Vehicle",
                            "type_line": "Artifact — Vehicle",
                            "oracle_text": "Crew 2",
                            "keywords": ["Crew"],
                            "colors": [],
                            "color_identity": [],
                            "mana_cost": "{2}",
                            "cmc": 2.0,
                            "power": "4",
                            "toughness": "4",
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                        {
                            "oracle_id": "c1a70222-0000-4000-8000-000000000002",
                            "name": "CIA W7 Pilot Bear",
                            "type_line": "Creature — Bear",
                            "oracle_text": "",
                            "keywords": [],
                            "colors": ["G"],
                            "color_identity": ["G"],
                            "mana_cost": "{1}{G}",
                            "cmc": 2.0,
                            "power": "2",
                            "toughness": "2",
                            "layout": "normal",
                            "legalities": {"commander": "legal"},
                        },
                    ],
                }
            ),
            encoding="utf-8",
        )
        build_fixture_database([fixture], db_path)
        db = CardDatabase(db_path)
        self.addCleanup(db.close)
        caps = load_default_capability_registry()
        veh_rec = db.lookup("CIA W7 Test Vehicle")
        pilot_rec = db.lookup("CIA W7 Pilot Bear")
        programs = SemanticRegistry(include_builtin_packs=False)
        register_generated_programs(
            db,
            programs,
            (veh_rec, pilot_rec),
            capability_registry=caps,
            capability_profile="commander_review",
            trust_level="provisional",
            promote_exact_runtime_handlers=True,
            promote_exact_capability_declarations=True,
            promote_exact_effect_programs=True,
        )
        players = {seat: PlayerState(seat, seat) for seat in "AB"}
        vehicle = CardInstance("veh-1", "VH1", veh_rec.oracle_id, veh_rec.name, "A", "A", "battlefield")
        pilot = CardInstance("pil-1", "PL1", pilot_rec.oracle_id, pilot_rec.name, "A", "A", "battlefield")
        players["A"].zones["battlefield"].extend(["veh-1", "pil-1"])
        session, engine = _make_state_and_session(
            db, programs, {"veh-1": vehicle, "pil-1": pilot}, players, game_id="cia-w7-crew-live"
        )
        candidates = crew_candidates(engine, "A", vehicle)
        self.assertEqual([pilot.object_id], [c.object_id for c in candidates])

        hints = engine._priority_action_hints("A")
        crew_action = next(
            row["id"] for row in hints["actions"] if row["id"].startswith(f"activate:{vehicle.ref}:")
        )
        res = session.act("pilot:A", {"action_id": crew_action, "cost_cards": [pilot.ref]})
        self.assertTrue(res.ok, res.summary)
        self.assertTrue(pilot.tapped)

        _advance_to(session, lambda s: not s.stack)
        eff = engine._effective_card_data(vehicle)
        types, subtypes, _ = engine._type_parts(str(eff.get("type_line") or ""))
        self.assertTrue({"artifact", "creature"}.issubset(types))
        self.assertIn("vehicle", subtypes)

        out = Path(tmp.name) / "cia-w7-crew-replay"
        session.save(out, include_review=False)
        replayed = replay_record(out, db, verify=True)
        self.assertEqual(authoritative_state_hash(engine.state), replayed["final_state_hash"])


if __name__ == "__main__":
    unittest.main()
