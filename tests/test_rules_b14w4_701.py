from __future__ import annotations

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from common import ROOT
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.compiler.amass_templates import (
    AMASSED_ARMY_RESULT_REF,
    AmassedArmyResultBinding,
    bind_amassed_army_reference,
)
from quorune.compiler.self_counter_keyword_actions import (
    fixed_self_counter_keyword_action_template,
    zero_monstrosity_effect_template,
)
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.deck import DeckDefinition, DeckEntry
from quorune.destruction import (
    DestructionCause,
    DestructionDisposition,
    commit_destruction_plan,
    destroy_permanent_refs,
    prepare_destructions,
    request_for_card,
)
from quorune.object_query import ObjectQueryResult
from quorune.permanent_designations import (
    BecomeMonstrousRequest,
    become_monstrous,
    current_monstrosity_x,
    monstrosity_x,
    permanent_numeric_designations,
)
from quorune.record import authoritative_state_hash
from quorune.regeneration import (
    PERMANENT_PROHIBITS_REGENERATION,
    RegenerationSource,
    create_regeneration_shield,
    current_regeneration_sources,
)
from quorune.replacement.immutable import FrozenMap
from quorune.replacement.ordering import ReplacementChoiceRequired
from quorune.rules.capabilities import load_default_capability_registry
from quorune.semantic_choices.context import (
    SemanticChoiceContext,
    SnapshotSemanticChoiceQuery,
)
from quorune.semantic_choices.self_counter_keyword_actions import (
    FixedSelfCounterKeywordActionHandler,
)
from quorune.semantic_runtime import BecomeMonstrousIntent
from scripts.build_test_database import build_fixture_database


class RulesB14W4KeywordActionsTests(InheritedNativeFixture, unittest.TestCase):
    register_fixture_cards_on_add = False

    @classmethod
    def setUpClass(cls):
        cls.temporary = TemporaryDirectory()
        path = Path(cls.temporary.name) / "b14w4_rules.sqlite3"
        fixtures = ROOT / "tests/fixtures"
        build_fixture_database(
            [
                fixtures / "bound-effect-program-cards.json",
            ],
            path,
        )
        cls.db = CardDatabase(path)
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition(
            "Rules B14-w4",
            [
                DeckEntry("Generic Bound Commander", 1, "commander"),
                DeckEntry("Generic Bound Plains", 30),
            ],
            ["Generic Bound Commander"],
        )

    @classmethod
    def tearDownClass(cls):
        cls.db.close()
        cls.temporary.cleanup()

    def _effective_with_keyword(self, engine, target, keyword, *, static_source=None):
        original = engine._effective_card_data

        def patched(card, *args, **kwargs):
            data = dict(original(card, *args, **kwargs))
            if card.object_id == target.object_id:
                keywords = list(data.get("keywords") or ())
                keywords.append(keyword)
                data["keywords"] = keywords
                if static_source is not None:
                    data["regeneration_sources"] = (
                        *tuple(data.get("regeneration_sources", ())),
                        static_source,
                    )
            return data

        return patch.object(engine, "_effective_card_data", side_effect=patched)

    def test_b14w4_701_19a_generic_prohibition_blocks_finite_and_static_regeneration(self):
        game = self.session(7011904)
        engine = game.engine
        source = self.add(engine, "Generic Bound Body", seat="B", ref="b14w4-grant-source")
        target = self.add(engine, "Generic Bound Body", seat="A", ref="b14w4-target")
        target.counters["shield"] = 1
        static_grant = RegenerationSource(
            source=ContinuousObjectIdentity(source.object_id, source.logical_object_id),
            recipient=ContinuousObjectIdentity(target.object_id, target.logical_object_id),
            prohibits=False,
        )

        # Generic effective keyword prohibition keeps shield creation separate (CR 701.19c)
        # while suppressing both finite regeneration shields and static grants.
        with self._effective_with_keyword(
            engine, target, PERMANENT_PROHIBITS_REGENERATION, static_source=static_grant
        ):
            create_regeneration_shield(
                engine,
                target.ref,
                actor="A",
                reason="b14w4_shield_creation_allowed",
                logical_object_id=target.logical_object_id,
            )
            sources = current_regeneration_sources(
                engine,
                target,
                engine._effective_card_data(target, ignore_face_down=False),
            )
            self.assertTrue(any(item.prohibits for item in sources))
            self.assertTrue(any(not item.prohibits for item in sources))

            # Effect destruction consumes the shield counter rather than regenerating.
            effect_result = destroy_permanent_refs(
                engine, (target.ref,), actor="B", reason="b14w4_prohibited_destroy"
            )
            self.assertEqual((target.object_id,), effect_result.shielded_object_ids)
            self.assertEqual((), effect_result.regenerated_object_ids)
            self.assertEqual(0, target.counters.get("shield", 0))
            self.assertEqual(1, target.regeneration_shields)
            self.assertFalse(target.tapped)

            # Lethal damage SBA cannot regenerate while prohibited.
            target.marked_damage = 5
            plan = prepare_destructions(
                engine,
                (request_for_card(target),),
                cause=DestructionCause.STATE_BASED_ACTION,
                actor=None,
                reason="b14w4_prohibited_lethal",
            )
            self.assertEqual(DestructionDisposition.DESTROY, plan.entries[0].disposition)
            sba_result = commit_destruction_plan(engine, plan)
            self.assertEqual((target.object_id,), sba_result.destroyed_object_ids)
            self.assertEqual("graveyard", target.zone)

    def test_b14w4_701_19a_prohibition_removal_restores_competing_choice_and_replays(self):
        game = self.session(7011905)
        engine = game.engine
        target = self.add(engine, "Generic Bound Body", seat="A", ref="b14w4-replay-target")
        create_regeneration_shield(
            engine,
            target.ref,
            actor="A",
            reason="b14w4_regen_setup",
            logical_object_id=target.logical_object_id,
        )
        target.counters["shield"] = 1

        # With prohibition active, destruction chooses shield counter deterministically.
        with self._effective_with_keyword(engine, target, PERMANENT_PROHIBITS_REGENERATION):
            plan = prepare_destructions(
                engine,
                (request_for_card(target),),
                cause=DestructionCause.EFFECT,
                actor="B",
                reason="b14w4_prohibited_deterministic",
            )
            self.assertEqual(DestructionDisposition.SHIELD_COUNTER, plan.entries[0].disposition)

        # Once prohibition ends, affected player gets the competing replacement choice.
        with self.assertRaises(ReplacementChoiceRequired) as raised:
            prepare_destructions(
                engine,
                (request_for_card(target),),
                cause=DestructionCause.EFFECT,
                actor="B",
                reason="b14w4_unprohibited_competing",
            )
        option_ids = tuple(raised.exception.pending.tree_choice.choice.options)
        regen_id = next(oid for oid in option_ids if oid.endswith(":regeneration"))
        before_hash = authoritative_state_hash(engine.state)
        chosen = prepare_destructions(
            engine,
            (request_for_card(target),),
            cause=DestructionCause.EFFECT,
            actor="B",
            reason="b14w4_choose_regen",
            replacement_selections=(regen_id,),
        )
        self.assertEqual(DestructionDisposition.REGENERATION, chosen.entries[0].disposition)
        self.assertEqual(before_hash, authoritative_state_hash(engine.state))
        result = commit_destruction_plan(engine, chosen)
        self.assertEqual((target.object_id,), result.regenerated_object_ids)
        self.assertEqual(0, target.regeneration_shields)
        self.assertEqual(1, target.counters.get("shield", 0))
        self.assertTrue(target.tapped)

    def test_b14w4_701_37a_zero_monstrosity_template_and_handler(self):
        # Fixed positive template remains closed on zero/variable forms.
        self.assertIsNone(fixed_self_counter_keyword_action_template("Monstrosity 0."))
        self.assertIsNone(fixed_self_counter_keyword_action_template("Monstrosity X."))

        compiled = zero_monstrosity_effect_template("Monstrosity 0.")
        self.assertIsNotNone(compiled)
        template_id, effects, target_schema, mechanics = compiled
        self.assertEqual("keyword-action-monstrosity-zero-v1", template_id)
        self.assertIsNone(target_schema)
        self.assertEqual(("monstrosity", "cr-122-counters"), mechanics)
        self.assertEqual(0, effects[0]["amount"])
        self.assertEqual(compiled, zero_monstrosity_effect_template("Monstrosity zero"))
        self.assertIsNone(zero_monstrosity_effect_template("Monstrosity 1."))
        self.assertIsNone(zero_monstrosity_effect_template("Adapt 0."))

        row = ObjectQueryResult(
            object_id="fixture:m0",
            logical_object_id="logical:m0",
            ref="A-m0",
            printed_name="Zero Monster",
            owner="A",
            controller="A",
            zone="battlefield",
            types=("creature",),
            counters=FrozenMap({}),
            phased_out=False,
            monstrous_value=None,
        )
        ctx = SemanticChoiceContext(
            actor="A",
            stack_ref="S1",
            stack_controller="A",
            stack_label="Monstrosity 0",
            source_ref=row.ref,
            card_ref=None,
            semantic_program_id="fixture:monstrosity-zero",
            semantic_program_version=1,
            query=SnapshotSemanticChoiceQuery(
                seat_order=("A", "B"),
                active_order=("A", "B"),
                object_rows=(row,),
                libraries_by_seat=FrozenMap({"A": (), "B": ()}),
            ),
            source_logical_object_id=row.logical_object_id,
        )
        handler = FixedSelfCounterKeywordActionHandler()
        prep = handler.prepare({**effects[0], "source": row.ref}, ctx)
        self.assertIsNone(prep.request)
        self.assertTrue(
            any(
                isinstance(intent, BecomeMonstrousIntent) and intent.value == 0
                for intent in prep.preparation_intents
            )
        )

    def test_b14w4_701_37c_monstrosity_value_binding_tracks_first_designation(self):
        game = self.session(7013704)
        engine = game.engine
        zero_card = self.add(engine, "Generic Bound Body", seat="A", ref="b14w4-m-zero")
        three_card = self.add(engine, "Generic Bound Body", seat="A", ref="b14w4-m-three")

        res_zero = become_monstrous(
            engine,
            BecomeMonstrousRequest(
                object_id=zero_card.object_id,
                object_ref=zero_card.ref,
                logical_object_id=zero_card.logical_object_id,
                value=0,
                actor="A",
                reason="b14w4_monstrosity_zero",
            ),
        )
        self.assertTrue(res_zero.changed)
        self.assertEqual(0, monstrosity_x(zero_card))
        self.assertEqual(0, current_monstrosity_x(zero_card, zero_card.logical_object_id))
        self.assertEqual(0, permanent_numeric_designations(zero_card)["monstrosity_x"])
        self.assertIsNone(current_monstrosity_x(zero_card, "stale-logical-id"))

        # Subsequent counter additions do not change the recorded monstrosity value.
        zero_card.counters["+1/+1"] = 5
        self.assertEqual(0, current_monstrosity_x(zero_card, zero_card.logical_object_id))

        become_monstrous(
            engine,
            BecomeMonstrousRequest(
                object_id=three_card.object_id,
                object_ref=three_card.ref,
                logical_object_id=three_card.logical_object_id,
                value=3,
                actor="A",
                reason="b14w4_monstrosity_three",
            ),
        )
        self.assertEqual(3, current_monstrosity_x(three_card, three_card.logical_object_id))
        second = become_monstrous(
            engine,
            BecomeMonstrousRequest(
                object_id=three_card.object_id,
                object_ref=three_card.ref,
                logical_object_id=three_card.logical_object_id,
                value=9,
                actor="A",
                reason="b14w4_monstrosity_ignored",
            ),
        )
        self.assertFalse(second.changed)
        self.assertEqual(3, current_monstrosity_x(three_card, three_card.logical_object_id))

        # Phased out or departed incarnations yield None.
        three_card.phased_out = True
        self.assertIsNone(current_monstrosity_x(three_card, three_card.logical_object_id))

    def test_b14w4_701_47c_amassed_army_result_binding(self):
        binding = AmassedArmyResultBinding(
            object_id="obj-army-1",
            object_ref="A-army-1",
            logical_object_id="log-army-1",
            subtype="Orc",
        )
        self.assertEqual(
            {
                "object_id": "obj-army-1",
                "object_ref": "A-army-1",
                "logical_object_id": "log-army-1",
                "subtype": "Orc",
            },
            binding.to_dict(),
        )
        bound = bind_amassed_army_reference(
            binding,
            {"op": "add_keyword", "target": AMASSED_ARMY_RESULT_REF, "keyword": "hexproof"},
        )
        self.assertEqual(
            {"op": "add_keyword", "target": "A-army-1", "keyword": "hexproof"},
            bound,
        )
        with self.assertRaises(ValueError):
            AmassedArmyResultBinding(
                object_id="",
                object_ref="A-army-1",
                logical_object_id="log-army-1",
                subtype="Orc",
            )
        with self.assertRaises(ValueError):
            AmassedArmyResultBinding(
                object_id="obj-army-1",
                object_ref="A-army-1",
                logical_object_id="log-army-1",
                subtype="Modified",
            )


if __name__ == "__main__":
    unittest.main()
