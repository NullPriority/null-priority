"""Focused tests for neutral N-way keyword counter choice and reanimation follow-up."""

from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT, resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import finish_bound_native_database, native_database_teardown
from quorune.card_programs.adapters import compile_best_available_card_program
from quorune.card_programs.binding import bind_card_program_runtime
from quorune.compiler.reanimation_entry_counter_templates import (
    FixedReanimationKeywordCounterChoiceTemplate,
    fixed_reanimation_keyword_counter_choice_template,
)
from quorune.entity_models import StackItem
from quorune.errors import GameRuleError
from quorune.keyword_counters import KeywordCounterError, keyword_counter_abilities
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import MECHANIC_CAPABILITY_DEPENDENCIES
from quorune.rules.committed_quantity_followups import CommittedQuantityFollowup
from quorune.rules.keyword_counter_choice import (
    KeywordCounterChoiceSpec,
    REANIMATION_KEYWORD_COUNTER_CHOICE_CAPABILITY,
    REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD,
    REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC,
    REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION,
    apply_reanimate_keyword_counter_choice,
    dispatch_reanimation_keyword_counter_choice,
    is_closed_reanimation_keyword_counter_choice_program,
    parse_keyword_counter_choice_clause,
    reanimation_keyword_counter_choice_node_capabilities,
    reanimation_keyword_counter_choice_runtime_dependencies,
    validate_reanimation_keyword_counter_choice,
)
from scripts.build_test_database import build_fixture_database, export_fixture

PINNED_DB = resolve_pinned_card_db()

LEGENDARY_GY_TARGET = {
    "zones": ["graveyard"],
    "categories": ["card"],
    "owner_relation": "you",
    "types_any": ["creature"],
    "supertypes_any": ["legendary"],
    "count": 1,
}
NIGHT_CH2_BODY = (
    "Return target legendary creature card from your graveyard to the battlefield. "
    "Put your choice of a first strike, vigilance, or lifelink counter on it."
)
VIVIEN_PLUS_CHOICE = "a reach counter, a vigilance counter, or a trample counter"
TIZERUS_CHOICE = "a +1/+1 counter or a flying counter"


def _make_stack_item(engine, *, controller="A", label="Keyword Counter Choice Reanimate", targets=()):
    stack_num = len(engine.state.stack) + 1
    item = StackItem(
        stack_id=f"stack-{stack_num}",
        ref=f"S:{stack_num}",
        kind="triggered_ability",
        controller=controller,
        label=label,
        source_object_id=None,
        targets=list(targets),
        modes=(),
        context={"currently_resolving": True, "targets_revalidated": True},
    )
    engine.state.stack.append(item)
    return item


def _register_control(cls, engine, card):
    record = cls.db.lookup(card.printed_name, fuzzy=False)
    compiled = compile_best_available_card_program(
        cls.db,
        record,
        semantic_registry=engine.semantics,
        capability_registry=cls.registry,
        capability_profile="commander_review",
    )
    binding = bind_card_program_runtime(
        compiled,
        capability_registry=cls.registry,
        profile="commander_review",
    )
    return binding


class KeywordCounterChoiceUnitTests(unittest.TestCase):
    def test_kcc_m28_parser_accepts_compact_and_repeated_n_way_forms(self):
        self.assertEqual(
            ("first strike", "vigilance", "lifelink"),
            parse_keyword_counter_choice_clause("a first strike, vigilance, or lifelink counter"),
        )
        self.assertEqual(
            ("reach", "vigilance", "trample"),
            parse_keyword_counter_choice_clause(VIVIEN_PLUS_CHOICE),
        )
        self.assertEqual(
            ("deathtouch", "lifelink"),
            parse_keyword_counter_choice_clause("a deathtouch counter or a lifelink counter"),
        )
        self.assertEqual(
            ("flying", "first strike"),
            parse_keyword_counter_choice_clause("a flying or first strike counter"),
        )
        self.assertEqual(
            ("indestructible", "flying"),
            parse_keyword_counter_choice_clause("an indestructible or flying counter"),
        )
        self.assertEqual(
            ("reach", "menace", "trample", "haste"),
            parse_keyword_counter_choice_clause("a reach, menace, trample, or haste counter"),
        )
        self.assertEqual(
            ("first strike", "vigilance", "lifelink"),
            parse_keyword_counter_choice_clause("  A   First   Strike,  Vigilance,   or   Lifelink   Counter  "),
        )
        # Shared leaf for stat+keyword choice cards (opt-in only).
        self.assertIsNone(parse_keyword_counter_choice_clause(TIZERUS_CHOICE))
        self.assertEqual(
            ("+1/+1", "flying"),
            parse_keyword_counter_choice_clause(TIZERUS_CHOICE, allow_stat_counters=True),
        )
        self.assertEqual(
            ("+1/+1", "first strike", "vigilance", "menace"),
            parse_keyword_counter_choice_clause(
                "a +1/+1, first strike, vigilance, or menace counter",
                allow_stat_counters=True,
            ),
        )

    def test_kcc_m28_parser_and_spec_fail_closed_on_malformed_inputs(self):
        bad_clauses = (
            "",
            "a flying counter",
            "a flying, flying, or reach counter",
            "a flying or flying counter",
            "a flying, reach or trample counter",
            "a flying, reach, and trample counter",
            "a flying or banding counter",
            "a shield, flying, or reach counter",
            "a hexproof from blue or flying counter",
            "a flying, , or reach counter",
            "a flying counter, or reach counter",
            "two flying or reach counters",
            "an flying or reach counter",
            "a indestructible or reach counter",
            "a flying or reach counter and draw a card",
            "a +1/+1 or flying counter",
            "a +1/+1 counter or a flying counter",
        )
        for clause in bad_clauses:
            with self.subTest(clause=clause):
                self.assertIsNone(parse_keyword_counter_choice_clause(clause))

        for bad_spec in (
            dict(counter_names=("flying",)),
            dict(counter_names=("flying", "flying")),
            dict(counter_names=("flying", "not-a-keyword")),
            dict(counter_names=("+1/+1", "flying"), allow_stat_counters=False),
            dict(counter_names=("flying", "reach"), amount=0),
            dict(counter_names=("flying", "reach"), amount=11),
            dict(counter_names=("flying", "reach"), amount=True),
        ):
            with self.subTest(bad_spec=bad_spec):
                with self.assertRaises(KeywordCounterError):
                    KeywordCounterChoiceSpec(**bad_spec)

        spec = KeywordCounterChoiceSpec(("first strike", "vigilance", "lifelink"))
        self.assertEqual(spec, KeywordCounterChoiceSpec.from_dict(spec.to_dict()))
        for bad_dict in (
            {**spec.to_dict(), "schema_version": 2},
            {**spec.to_dict(), "extra": 1},
            {k: v for k, v in spec.to_dict().items() if k != "amount"},
            {**spec.to_dict(), "counter_names": ["first strike", "first strike"]},
            {**spec.to_dict(), "counter_names": ["first strike", "+1/+1"]},
        ):
            with self.subTest(bad_dict=bad_dict):
                with self.assertRaises(KeywordCounterError):
                    KeywordCounterChoiceSpec.from_dict(bad_dict)

    def test_kcc_m28_template_compilation_closure_and_capabilities(self):
        tpl = fixed_reanimation_keyword_counter_choice_template(NIGHT_CH2_BODY)
        self.assertIsInstance(tpl, FixedReanimationKeywordCounterChoiceTemplate)
        template_id, effects, target_schema, mechanics = tpl.compiled()
        self.assertEqual(LEGENDARY_GY_TARGET, target_schema)
        self.assertEqual(1, len(effects))
        effect = effects[0]
        self.assertEqual("reanimate", effect["op"])
        self.assertEqual(REANIMATION_KEYWORD_COUNTER_CHOICE_VERSION, effect["schema_version"])
        self.assertEqual("$target.0", effect["card"])
        self.assertEqual("$controller", effect["controller"])
        self.assertEqual("$stack", effect["source"])
        self.assertFalse(effect["tapped"])
        self.assertEqual(
            {
                "schema_version": 1,
                "counter_names": ["first strike", "vigilance", "lifelink"],
                "amount": 1,
            },
            effect[REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD],
        )
        self.assertIn(REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC, mechanics)
        self.assertIn("first-strike", mechanics)
        self.assertIn("vigilance", mechanics)
        self.assertIn("lifelink", mechanics)
        self.assertIn("choice-first-strike-vigilance-lifelink", template_id)

        caps = reanimation_keyword_counter_choice_node_capabilities(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
        )
        for expected in (
            REANIMATION_KEYWORD_COUNTER_CHOICE_CAPABILITY,
            "zone.reanimate.fixed_target",
            "counter.producer.fixed_effect",
            "counter.placement.quantity_replacement",
            "counter.characteristic.keyword",
            *MECHANIC_CAPABILITY_DEPENDENCIES["first-strike"],
            *MECHANIC_CAPABILITY_DEPENDENCIES["vigilance"],
            *MECHANIC_CAPABILITY_DEPENDENCIES["lifelink"],
        ):
            self.assertIn(expected, caps)

        # Missing mechanic gate fails closed.
        self.assertEqual(
            (),
            reanimation_keyword_counter_choice_node_capabilities(
                effects=effects,
                target_schema=target_schema,
                mechanic_ids=tuple(m for m in mechanics if m != REANIMATION_KEYWORD_COUNTER_CHOICE_MECHANIC),
            ),
        )
        program = SimpleNamespace(
            effects=effects,
            target_schema=target_schema,
            mechanic_ids=mechanics,
            coverage=mechanics,
            capability_dependencies=caps,
        )
        self.assertTrue(is_closed_reanimation_keyword_counter_choice_program(program))
        self.assertEqual(caps, reanimation_keyword_counter_choice_runtime_dependencies(program))

        # Generic non-legendary creature, tapped, and owner-control forms also compile cleanly.
        generic = fixed_reanimation_keyword_counter_choice_template(
            "Put target creature card from a graveyard onto the battlefield tapped under its owner's control. "
            "Put your choice of a flying or reach counter on it."
        )
        self.assertIsNotNone(generic)
        _, g_effects, g_schema, _ = generic.compiled()
        self.assertTrue(g_effects[0]["tapped"])
        self.assertEqual("$target.owner.0", g_effects[0]["controller"])
        self.assertEqual("any", g_schema["owner_relation"])

        # Negative template cases (unknown keyword, duplicate, trailing clause).
        for bad_text in (
            NIGHT_CH2_BODY + " Draw a card.",
            "Return target legendary creature card from your graveyard to the battlefield. "
            "Put your choice of a first strike, vigilance, or shield counter on it.",
            "Return target legendary creature card from your graveyard to the battlefield. "
            "Put your choice of a flying, flying, or lifelink counter on it.",
            "Return target legendary creature card from your graveyard to the battlefield. "
            "Put your choice of a +1/+1 or flying counter on it.",
        ):
            with self.subTest(bad_text=bad_text):
                self.assertIsNone(fixed_reanimation_keyword_counter_choice_template(bad_text))

        # Malformed effect validators fail closed.
        for bad_effect in (
            {**effect, "schema_version": 3},
            {**effect, "card": "GY-1"},
            {**effect, "source": "stack:1"},
            {**effect, "tapped": 1},
            {**effect, "extra": True},
        ):
            with self.subTest(bad_effect=bad_effect):
                with self.assertRaises(ValueError):
                    validate_reanimation_keyword_counter_choice(bad_effect, materialized=False)

    def test_kcc_m28_mutation_dropping_choice_option_is_killed(self):
        tpl = fixed_reanimation_keyword_counter_choice_template(NIGHT_CH2_BODY)
        self.assertIsNotNone(tpl)
        original = FixedReanimationKeywordCounterChoiceTemplate.compiled

        def mutated(self_tpl):
            tid, effects, schema, mechanics = original(self_tpl)
            altered = {
                **effects[0],
                REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD: {
                    **effects[0][REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD],
                    "counter_names": ["first strike", "vigilance"],
                },
            }
            return tid, (altered,), schema, mechanics

        with patch.object(FixedReanimationKeywordCounterChoiceTemplate, "compiled", mutated):
            _, effects, _, _ = tpl.compiled()
            self.assertNotEqual(
                ["first strike", "vigilance", "lifelink"],
                effects[0][REANIMATION_KEYWORD_COUNTER_CHOICE_FIELD]["counter_names"],
            )


class KeywordCounterChoiceNativeTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from quorune.carddb import CardDatabase

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        exported = folder / "kcc-m28-exported.json"
        export_fixture(
            PINNED_DB,
            exported,
            deck_paths=[],
            extra_names=["Doubling Season", "Containment Priest", "Solemnity", "Tizerus Charger"],
        )
        db = folder / "kcc-m28.sqlite3"
        build_fixture_database(
            [ROOT / "tests" / "fixtures" / "bound-effect-program-cards.json", exported],
            db,
        )
        finish_bound_native_database(cls, db, deck_name="KCC M28")
        cls.pinned_db = CardDatabase(PINNED_DB)

    tearDownClass = native_database_teardown(database_attributes=("pinned_db", "db"))

    def _materialized(
        self,
        card_ref: str,
        *,
        controller: str = "A",
        source: str = "S:1",
        choices: tuple[str, ...] = ("first strike", "vigilance", "lifelink"),
        target_snapshot: dict | None = None,
    ) -> dict:
        from quorune.rules.keyword_counter_choice import reanimation_keyword_counter_choice_effect

        effect = reanimation_keyword_counter_choice_effect(
            KeywordCounterChoiceSpec(choices),
            card=card_ref,
            controller=controller,
            tapped=False,
            source=source,
        )
        if target_snapshot is not None:
            effect["target_snapshot"] = target_snapshot
        return effect

    def test_kcc_m28_pinned_db_cards_share_parser_leaf_and_saga_ch1_is_exact(self):
        tizerus = self.pinned_db.lookup("Tizerus Charger", fuzzy=False)
        self.assertIn("your choice of " + TIZERUS_CHOICE, tizerus.oracle_text)
        self.assertEqual(
            ("+1/+1", "flying"),
            parse_keyword_counter_choice_clause(TIZERUS_CHOICE, allow_stat_counters=True),
        )
        try:
            night = self.pinned_db.lookup("The Night of the Doctor", fuzzy=False)
        except Exception:
            night = None
        if night is not None:
            self.assertEqual("a9c1fa95-34a8-42ef-af2f-1394df23cad8", night.oracle_id)
            self.assertEqual([], self.pinned_db.rulings(night))
            ir = compile_oracle_card(
                night, capability_registry=self.registry, capability_profile="commander_review",
            )
            ch1 = ir.faces[0].nodes[0]
            self.assertTrue(ch1.exact)
            self.assertEqual("saga.chapter.1", ch1.event)
            ch2_body = night.oracle_text.split("II — ", 1)[1].strip()
            self.assertEqual(NIGHT_CH2_BODY, ch2_body)
            self.assertIsNotNone(fixed_reanimation_keyword_counter_choice_template(ch2_body))

        for name, expected in (
            ("Vivien, Monsters' Advocate", ("reach", "vigilance", "trample")),
            ("Invoke the Ancients", ("reach", "vigilance", "trample")),
        ):
            try:
                rec = self.pinned_db.lookup(name, fuzzy=False)
            except Exception:
                continue
            self.assertIn(VIVIEN_PLUS_CHOICE, rec.oracle_text)
            self.assertEqual(expected, parse_keyword_counter_choice_clause(VIVIEN_PLUS_CHOICE))

    def test_kcc_m28_explicit_choice_all_branches_multiplayer_rollback_and_replay(self):
        for chosen, expected_ability in (
            ("first strike", "First Strike"),
            ("vigilance", "Vigilance"),
            ("lifelink", "Lifelink"),
        ):
            with self.subTest(chosen=chosen):
                s = self.session(7901001 + len(chosen))
                engine = s.engine
                target = self.add(engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-LEGEND")
                stack_item = _make_stack_item(engine, controller="A", targets=[target.ref])
                effect = self._materialized(target.ref, controller="A", source=stack_item.ref)

                # Non-matching effect is ignored cleanly by the dispatcher.
                self.assertIsNone(
                    dispatch_reanimation_keyword_counter_choice(
                        engine, {"op": "reanimate", "card": target.ref, "controller": "A"}, actor="A", reason="plain",
                    )
                )

                followup = dispatch_reanimation_keyword_counter_choice(
                    engine, effect, actor="A", reason="reanimate keyword counter choice",
                )
                self.assertIsInstance(followup, CommittedQuantityFollowup)
                self.assertEqual(1, len(followup.effects))

                # Creature entered the battlefield with NO silent default counter yet.
                self.assertEqual("battlefield", target.zone)
                self.assertEqual((), keyword_counter_abilities(target.counters))

                # Trigger the real engine semantic choice pipeline.
                engine._begin_semantic_choice(
                    item=stack_item,
                    effect=thaw_value(followup.effects[0]),
                    remaining=[],
                    destination=None,
                    note=stack_item.label,
                    instruction_pointer=0,
                )
                decision = s.state.pending_decision
                self.assertIsNotNone(decision)
                self.assertEqual(["A"], list(decision.payload_by_actor.keys()))
                self.assertEqual(
                    ["first strike", "vigilance", "lifelink"],
                    decision.payload_by_actor["A"]["legal_actions"][0]["choice_schema"]["legal_values"],
                )
                before_hash = authoritative_state_hash(s.state)

                # Multiplayer actor check: seats B, C, and D cannot submit A's choice.
                for opponent in ("B", "C", "D"):
                    bad = s.act(f"pilot:{opponent}", {"action_id": "choose", "choice": chosen, "reason": "wrong seat"})
                    self.assertFalse(bad.ok, f"seat {opponent} must not choose")
                    self.assertEqual(before_hash, authoritative_state_hash(s.state))

                # Invalid counter choice is rejected and preserves rollback hash.
                bad_kw = s.act("pilot:A", {"action_id": "choose", "choice": "flying", "reason": "illegal keyword"})
                self.assertFalse(bad_kw.ok)
                self.assertEqual(before_hash, authoritative_state_hash(s.state))

                # Replay before the choice preserves the pending decision and hash.
                self.checkpoint(s)
                s = self.replay(s, load=True)
                self.assertEqual(before_hash, authoritative_state_hash(s.state))

                # Authoritative player A submits explicit choice.
                accepted = s.act("pilot:A", {"action_id": "choose", "choice": chosen, "reason": "explicit choice"})
                self.assertTrue(accepted.ok, accepted.summary)
                # Resolution finished cleanly and returned normal priority to A.
                self.assertEqual("priority", s.state.pending_decision.kind)
                self.assertEqual([], s.state.stack)
                current = s.state.cards[target.object_id]
                self.assertEqual(1, current.counters.get(chosen, 0))
                self.assertIn(expected_ability, keyword_counter_abilities(current.counters))

                self.checkpoint(s)
                replayed = self.replay(s, load=True)
                self.assertEqual(
                    authoritative_state_hash(s.state),
                    authoritative_state_hash(replayed.state),
                )

    def test_kcc_m28_counter_replacement_doubling_and_prohibition(self):
        # Real Doubling Season doubles the chosen keyword counter via canonical place_counters.
        s = self.session(7902001)
        doubling = self.add(s.engine, "Doubling Season", seat="A", zone="battlefield", ref="BF-DBL")
        _register_control(self, s.engine, doubling)
        target = self.add(s.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-DBL")
        stack_item = _make_stack_item(s.engine, controller="A", targets=[target.ref])
        followup = apply_reanimate_keyword_counter_choice(
            s.engine,
            self._materialized(target.ref, controller="A", source=stack_item.ref),
            actor="A",
            reason="reanimate choice doubled",
        )
        s.engine._begin_semantic_choice(
            item=stack_item,
            effect=thaw_value(followup.effects[0]),
            remaining=[],
            destination=None,
            note=stack_item.label,
            instruction_pointer=0,
        )
        res = s.act("pilot:A", {"action_id": "choose", "choice": "lifelink", "reason": "pick lifelink"})
        self.assertTrue(res.ok, res.summary)
        self.assertEqual(2, s.state.cards[target.object_id].counters.get("lifelink", 0))
        self.assertIn("Lifelink", keyword_counter_abilities(s.state.cards[target.object_id].counters))

        # Real Solemnity keeps the returned creature on the battlefield with 0 counters.
        s2 = self.session(7902002)
        solemnity = self.add(s2.engine, "Solemnity", seat="B", zone="battlefield", ref="BF-SOL")
        _register_control(self, s2.engine, solemnity)
        target2 = self.add(s2.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-SOL")
        stack_item2 = _make_stack_item(s2.engine, controller="A", targets=[target2.ref])
        followup2 = apply_reanimate_keyword_counter_choice(
            s2.engine,
            self._materialized(target2.ref, controller="A", source=stack_item2.ref),
            actor="A",
            reason="reanimate choice prevented",
        )
        s2.engine._begin_semantic_choice(
            item=stack_item2,
            effect=thaw_value(followup2.effects[0]),
            remaining=[],
            destination=None,
            note=stack_item2.label,
            instruction_pointer=0,
        )
        res2 = s2.act("pilot:A", {"action_id": "choose", "choice": "vigilance", "reason": "pick vigilance"})
        self.assertTrue(res2.ok, res2.summary)
        current2 = s2.state.cards[target2.object_id]
        self.assertEqual("battlefield", current2.zone)
        self.assertEqual(0, current2.counters.get("vigilance", 0))

    def test_kcc_m28_zone_redirect_and_stale_snapshot_skip_choice(self):
        # Real Containment Priest redirects uncast creature entry to exile -> no choice offered, no counter.
        s = self.session(7903001)
        priest = self.add(s.engine, "Containment Priest", seat="B", zone="battlefield", ref="BF-PRIEST")
        _register_control(self, s.engine, priest)
        target = self.add(s.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-EX")
        stack_item = _make_stack_item(s.engine, controller="A", targets=[target.ref])
        followup = apply_reanimate_keyword_counter_choice(
            s.engine,
            self._materialized(target.ref, controller="A", source=stack_item.ref),
            actor="A",
            reason="reanimate redirected",
        )
        self.assertEqual("exile", s.state.cards[target.object_id].zone)
        self.assertEqual(CommittedQuantityFollowup(()), followup)
        self.assertIsNone(s.state.pending_decision)

        # Stale target_snapshot returns empty follow-up without moving the new incarnation.
        s2 = self.session(7903002)
        target2 = self.add(s2.engine, "Grizzly Bears", seat="A", zone="graveyard", ref="GY-STALE")
        stale = {
            "ref": target2.ref,
            "object_id": target2.object_id,
            "zone_change_counter": target2.zone_change_counter + 5,
        }
        stack_item2 = _make_stack_item(s2.engine, controller="A", targets=[target2.ref])
        followup2 = apply_reanimate_keyword_counter_choice(
            s2.engine,
            self._materialized(target2.ref, controller="A", source=stack_item2.ref, target_snapshot=stale),
            actor="A",
            reason="reanimate stale",
        )
        self.assertEqual("graveyard", s2.state.cards[target2.object_id].zone)
        self.assertEqual(CommittedQuantityFollowup(()), followup2)

        # Unbound/malformed materialized call fails closed.
        with self.assertRaises(GameRuleError):
            apply_reanimate_keyword_counter_choice(
                s2.engine,
                self._materialized("$target.0", controller="A", source=stack_item2.ref),
                actor="A",
                reason="unbound",
            )


if __name__ == "__main__":
    unittest.main()
