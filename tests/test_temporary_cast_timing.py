"""Turn-bound flash timing uses the native cast and Suspend boundaries."""

import native_database_fixture as native_fixture
import scenario_protocol_fixture as scenario
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

import test_event_spell_copy as native
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.land_play_permissions import (
    TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, TURN_LAND_PLAY_ALLOWANCE_FIELD, TURN_LAND_PLAY_ALLOWANCE_STAT,
    additional_land_plays_this_turn, turn_land_plays_effect_amount,
)
from quorune.semantic_runtime.action_permissions import land_play_accounting, land_play_permission_options
from quorune.rules.temporary_cast_timing import (
    TEMPORARY_CAST_TIMING_CAPABILITY, TEMPORARY_CAST_TIMING_FIELD, TemporaryCastTimingScope,
    temporary_cast_timing_effect_scope,
)
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash


class TemporaryCastTimingTests(unittest.TestCase):
    register_fixture_cards_on_add = True
    session = native.EventSpellCopyNativeTests.session
    add = native.EventSpellCopyNativeTests.add
    prepare = native.EventSpellCopyNativeTests.prepare
    cast_for = native.EventSpellCopyNativeTests.cast_for
    priority = native.EventSpellCopyNativeTests.priority
    checkpoint = native.EventSpellCopyNativeTests.checkpoint
    resolve = native.EventSpellCopyNativeTests.resolve
    replay = native.EventSpellCopyNativeTests.replay
    assert_closed = native.EventSpellCopyNativeTests.assert_closed
    until = native.EventSpellCopyNativeTests.until
    action = native.EventSpellCopyNativeTests.action
    finish = native.EventSpellCopyNativeTests.finish

    @classmethod
    def setUpClass(cls):
        import os
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from common import ROOT
        from fixture_db_support import write_fixture_card_subset
        from scripts.build_test_database import build_fixture_database, export_fixture

        cls.temporary = TemporaryDirectory()
        folder = Path(cls.temporary.name)
        fixtures = ROOT / "tests/fixtures"
        sources = [fixtures / name for name in (
            "bound-effect-program-cards.json", "event-spell-copy-cards.json", "temporary-cast-timing-cards.json",
        )]
        for filename, name in (
            ("characteristic-query-union-cards.json", "Universal Automaton"),
            ("shared-type-library-cards.json", "Maskwood Nexus"),
            ("qualified-return-cost-cards.json", "Ghostly Flicker"),
            ("fixed-triggered-mana-cards.json", "Mishra's Workshop"),
        ):
            sources.append(write_fixture_card_subset(fixtures, folder, filename, {name}))
        # Use the selected printing and its rulings in each lane.
        catalog = os.environ.get("QUORUNE_PINNED_CARD_DB") or os.environ.get("MTG_CARD_DB")
        if catalog:
            kindred = folder / "kindred.json"
            export_fixture(Path(catalog), kindred, deck_paths=[], extra_names=["Boggart Shenanigans"])
        else:
            kindred = write_fixture_card_subset(
                fixtures, folder, "creature-subtype-addition-cards.json", {"Boggart Shenanigans"},
            )
        sources.append(kindred)
        path = folder / "temporary-cast-timing.sqlite3"
        build_fixture_database(sources, path)
        native_fixture.finish_native_database(cls, path, deck_name="Temporary cast timing", land="Generic Bound Plains")

    tearDownClass = native_database_teardown()

    def offer(self, session, seat, card, action):
        self.priority(session, seat)
        rows = session.packet(f"pilot:{seat}", full=True)["decision"]["ctx"]["legal"]["actions"]
        return next((row for row in rows if row.get("card") == card.ref and row.get("action") == action), None)

    def test_temporary_timing_shape_and_runtime_dependency_are_closed(self):
        session = self.session(70208001)
        source = self.add(session.engine, "Quicken", zone="hand")
        self.assert_closed(session, source)
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if TEMPORARY_CAST_TIMING_CAPABILITY in p.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != TEMPORARY_CAST_TIMING_CAPABILITY)
        changed = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        bound = bind_semantic_program_runtime(changed, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(bound["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + TEMPORARY_CAST_TIMING_CAPABILITY, bound["blockers"])
        effect = {"op": "grant_cast_permission", "schema_version": 1, "player": "$controller",
                  TEMPORARY_CAST_TIMING_FIELD: "next_sorcery"}
        self.assertIs(TemporaryCastTimingScope.NEXT_SORCERY, temporary_cast_timing_effect_scope(effect))
        for fields in ({"schema_version": True}, {"player": "B"}, {"card": "another-zone-card"},
                       {TEMPORARY_CAST_TIMING_FIELD: "arbitrary"}):
            with self.assertRaises(ValueError):
                temporary_cast_timing_effect_scope({**effect, **fields})
        self.assertTrue(TemporaryCastTimingScope.CREATURE_SPELLS.matches("Creature — Bear"))
        self.assertFalse(TemporaryCastTimingScope.CREATURE_SPELLS.matches("Land Creature — Forest Dryad"))

    def test_removing_timing_producer_leaves_an_unfinished_card(self):
        record = self.db.lookup("Quicken")
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(record, **options).status)
        with patch("quorune.compiler.temporary_player_rule_templates._temporary_cast_timing_template", return_value=None):
            changed = replace(record, oracle_id="temporary-cast-timing-mutation-probe")
            self.assertNotEqual("exact", compile_oracle_card(changed, **options).status)

    def _tap_modes(self, session, source):
        self.priority(session, "A")
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        modes = [row for row in rows if row.get("source") == source.ref and row.get("action") == "activate"]
        mana, = [row for row in modes if row.get("mana_ability")]
        timing, = [row for row in modes if not row.get("mana_ability")]
        self.assertNotEqual(mana["id"], timing["id"])
        return mana["id"], timing["id"]

    def test_chosen_type_activation_uses_retained_entry_choice_after_source_removal(self):
        session = self.session(70208101)
        engine = session.engine
        source = self.add(engine, "Progenitor's Icon", zone="hand")
        bear = self.add(engine, "Grizzly Bears", zone="hand", ref="chosen-bear")
        later = self.add(engine, "Grizzly Bears", zone="hand", ref="private-later-bear")
        baloth = self.add(engine, "Durkwood Baloth", zone="hand")
        destroy = self.add(engine, "Disenchant", seat="B", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        session.state.players["B"].mana_pool.update({"C": 1, "W": 1, "R": 1})
        scenario.prepare_checkpoint(self, session, source, mana={"C": 12, "G": 4})
        self.cast_for(session, "A", source, reserve={"G": 4})
        self.assertEqual("replacement.order", self.resolve(session).kind)
        session = self.replay(session, load=True)
        options = session.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        selected, = [option["id"] for option in options if option["id"].endswith(":bear")]
        response = {"action_id": "choose", "choices": {"replacement": selected}}
        assert_rejected_action_preserves_state_hash(self, session, "pilot:B", response)
        scenario.accepted_action(self, session.act, "pilot:A", response)
        self.assertEqual("bear", session.state.cards[source.object_id].annotations["chosen_creature_type"])
        _, timing = self._tap_modes(session, source)
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": timing, "pay": "auto"})
        self.assertTrue(session.state.cards[source.object_id].tapped)
        self.assertEqual("activated_ability", session.state.stack[-1].kind)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.cast_for(session, "B", destroy, [source.ref], reserve={"R": 1})
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[source.object_id].zone)
        self.cast_for(session, "B", bolt, ["D"])
        self.assertIsNone(self.offer(session, "A", baloth, "cast"))
        self.assertIsNotNone(self.offer(session, "A", bear, "cast"))
        self.assertNotIn(later.ref, json.dumps(session.packet("pilot:B", full=True)))
        assert_rejected_action_preserves_state_hash(
            self, session, "pilot:A", {"action_id": "cast:" + bear.ref, "pay": "manual", "payment": {}},
        )
        self.assertIsNotNone(self.offer(session, "A", bear, "cast"))
        self.cast_for(session, "A", bear, reserve={"G": 1})
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.offer(session, "A", later, "cast"))
        self.assertIsNone(self.resolve(session))
        self.replay(session, load=True)

    def test_chosen_type_timing_regular_cast_consumes_matching_grants_only(self):
        session = self.session(70208102)
        engine = session.engine
        sources = []
        for index, subtype in enumerate(("bear", "bear", "beast")):
            source = self.add(engine, "Progenitor's Icon", ref=f"timing-provider-{index}")
            source.annotations["chosen_creature_type"] = subtype
            sources.append(source)
        first = self.add(engine, "Grizzly Bears", zone="hand", ref="ordinary-bear")
        second = self.add(engine, "Grizzly Bears", zone="hand", ref="second-bear")
        other = self.add(engine, "Durkwood Baloth", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        unrelated = self.add(engine, "Lightning Bolt", zone="hand", ref="unrelated-bolt")
        session.state.players["B"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, session, *sources, mana={"C": 8, "G": 4, "R": 1})
        for source in sources:
            _, timing = self._tap_modes(session, source)
            scenario.accepted_action(self, session.act, "pilot:A", {"action_id": timing})
            self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", unrelated, ["D"])
        self.assertIsNotNone(self.offer(session, "A", first, "cast"))
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", first, reserve={"G": 3})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", bolt, ["C"])
        self.assertIsNone(self.offer(session, "A", second, "cast"))
        self.assertIsNotNone(self.offer(session, "A", other, "cast"))
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence > turn and game.state.pending_decision is not None)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.until(session, lambda game: game.state.active_player == "A" and game.state.phase == "precombat_main"
                   and game.state.pending_decision is not None and game.state.pending_decision.kind == "priority")
        self.assertFalse(session.state.cards[sources[0].object_id].tapped)
        _, timing = self._tap_modes(session, sources[0])
        scenario.accepted_action(self, session.act, "pilot:A", {"action_id": timing})
        self.assertIsNone(self.resolve(session))
        self.assertEqual(["next_chosen_type:bear"], session.state.players["A"].stats[TEMPORARY_CAST_TIMING_FIELD]["scopes"])
        self.replay(session, load=True)

    def test_chosen_type_unset_timing_does_nothing_but_mana_still_works(self):
        for index, color in enumerate("WUBRG"):
            with self.subTest(color=color):
                session = self.session(70208110 + index)
                engine = session.engine
                mana_source = self.add(engine, "Progenitor's Icon", ref="mana-source")
                absent = self.add(engine, "Progenitor's Icon", ref="unset-source")
                bear = self.add(engine, "Grizzly Bears", zone="hand")
                scenario.prepare_checkpoint(self, session, mana_source, absent, active="B", mana={"G": 1, "C": 1})
                _, timing = self._tap_modes(session, absent)
                scenario.accepted_action(self, session.act, "pilot:A", {"action_id": timing})
                self.assertIsNone(self.resolve(session))
                self.assertTrue(session.state.cards[absent.object_id].tapped)
                self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
                self.assertIsNone(self.offer(session, "A", bear, "cast"))
                mana, other = self._tap_modes(session, mana_source)
                before = session.state.players["A"].mana_pool.get(color, 0)
                scenario.accepted_action(self, session.act, "pilot:A", {"action_id": mana, "mana_choice": color})
                self.assertFalse(session.state.stack)
                self.assertEqual(before + 1, session.state.players["A"].mana_pool[color])
                self.assertTrue(session.state.cards[mana_source.object_id].tapped)
                assert_rejected_action_preserves_state_hash(self, session, "pilot:A", {"action_id": other})
                self.replay(session, load=True)

    def test_chosen_type_kindred_cast_requires_full_price_and_consumes_off_turn(self):
        from fixture_db_support import assert_selected_card_matches_fixture
        from optional_result_followup_fixture import OptionalResultFollowupFixture
        from quorune.creature_subtypes import CREATURE_SUBTYPES

        # CR 205.3m, 308.3 and 702.8a. The chosen spell type need not be on a creature.
        name = "Boggart Shenanigans"
        assert_selected_card_matches_fixture(self, "Progenitor's Icon")
        assert_selected_card_matches_fixture(self, name)
        record = self.db.lookup(name, fuzzy=False)
        self.assertEqual(("997d2f38-5a50-451e-bd48-e36dcb24d967", "{2}{R}", "Kindred Enchantment \u2014 Goblin"),
                         (record.oracle_id, record.mana_cost, record.type_line))
        self.assertEqual(3, len(self.db.rulings(record)))
        game = self.session(70208206)
        game.state.config.semantic_policy = "trusted_only"
        icon = self.add(game.engine, "Progenitor's Icon", zone="hand")
        kindred = self.add(game.engine, name, zone="hand", ref="first-kindred")
        later = self.add(game.engine, name, zone="hand", ref="second-kindred")
        opposing = self.add(game.engine, name, seat="C", zone="hand", ref="opposing-kindred")
        lands = [self.add(game.engine, "Mountain", ref=f"red-source-{i}") for i in range(6)]
        for i in range(3):
            self.add(game.engine, "Mountain", seat="C", ref=f"opposing-red-{i}")
        scenario.prepare_checkpoint(self, game, icon, mana={"C": 3})
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": self.action(game, "A", icon)["id"], "pay": "manual", "payment": {"C": 3},
        })
        self.assertEqual("replacement.order", self.resolve(game).kind)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        self.assertCountEqual(CREATURE_SUBTYPES, [row["id"].rsplit(":", 1)[1] for row in options])
        goblin, = (row["id"] for row in options if row["id"].endswith(":goblin"))
        choose = {"action_id": "choose", "choices": {"replacement": goblin}}
        assert_rejected_action_preserves_state_hash(self, game, "pilot:C", choose)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "choose", "choices": {"replacement": goblin.removesuffix("goblin") + "vehicle"},
        })
        scenario.accepted_action(self, game.act, "pilot:A", choose)
        self.assertEqual("goblin", game.state.cards[icon.object_id].annotations["chosen_creature_type"])

        OptionalResultFollowupFixture.finish_turn(self, game)
        self.assertEqual("B", game.state.active_player)
        self.assertEqual("hand", game.state.cards[kindred.object_id].zone)
        self.assertEqual("hand", game.state.cards[later.object_id].zone)
        self.assertIsNone(self.offer(game, "A", kindred, "cast"))
        _, timing = self._tap_modes(game, icon)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": timing})
        self.assertTrue(game.state.cards[icon.object_id].tapped)
        self.assertEqual("activated_ability", game.state.stack[-1].kind)
        self.assertIsNone(self.offer(game, "A", kindred, "cast"))
        self.assertIsNone(self.resolve(game))
        self.assertIsNone(self.offer(game, "C", opposing, "cast"))
        self.assertNotIn(later.ref, json.dumps(game.packet("pilot:C", full=True)))
        offer = self.offer(game, "A", kindred, "cast")
        self.assertIsNotNone(offer)
        self.assertIsNotNone(self.offer(game, "A", later, "cast"))
        self.assertEqual(["next_chosen_type:goblin"],
                         game.state.players["A"].stats[TEMPORARY_CAST_TIMING_FIELD]["scopes"])

        def pay(count):
            return {"action_id": offer["id"], "pay": "manual", "payment": {"R": count},
                    "mana": [{"source": land.ref, "bundle": {"R": 1}} for land in lands[:count]]}

        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", pay(2))
        self.assertFalse(any(game.state.cards[land.object_id].tapped for land in lands))
        self.assertEqual(offer["id"], self.offer(game, "A", kindred, "cast")["id"])
        scenario.accepted_action(self, game.act, "pilot:A", pay(3))
        self.assertEqual([True] * 3 + [False] * 3, [game.state.cards[land.object_id].tapped for land in lands])
        spell, = game.state.stack
        self.assertEqual(kindred.object_id, spell.card_object_id)
        self.assertEqual("stack", game.state.cards[kindred.object_id].zone)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        game = self.replay(game, load=True)
        self.assertEqual("B", game.state.active_player)
        # A second identical card still has three untapped Mountains available.
        self.assertIsNone(self.offer(game, "A", later, "cast"))
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": "cast:" + later.ref, "pay": "auto",
        })
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[kindred.object_id].zone)
        self.assertEqual("hand", game.state.cards[later.object_id].zone)
        self.replay(game, load=True)

    def test_chosen_type_changeling_consumes_each_matching_grant(self):
        game = self.session(70208201)
        sources = []
        for index, choice in enumerate(("bear", "elf")):
            source = self.add(game.engine, "Progenitor's Icon", ref=f"provider-{index}")
            source.annotations["chosen_creature_type"] = choice
            sources.append(source)
        changeling = self.add(game.engine, "Universal Automaton", zone="hand")
        other = self.add(game.engine, "Grizzly Bears", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, *sources, changeling, active="B", mana={"C": 3, "G": 1})
        self.assertIsNone(self.offer(game, "A", changeling, "cast"))
        for source in sources:
            _, timing = self._tap_modes(game, source)
            scenario.accepted_action(self, game.act, "pilot:A", {"action_id": timing})
            self.assertIsNone(self.resolve(game))
        self.assertEqual(["next_chosen_type:bear", "next_chosen_type:elf"],
                         game.state.players["A"].stats[TEMPORARY_CAST_TIMING_FIELD]["scopes"])
        self.assertIsNotNone(self.offer(game, "A", changeling, "cast"))
        self.cast_for(game, "A", changeling, reserve={"G": 1})
        spell, = game.state.stack
        self.assertEqual(changeling.object_id, spell.card_object_id)
        self.assertTrue({"bear", "elf"} <= game.engine._effective_type_parts(game.state.cards[changeling.object_id])[1])
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        game = self.replay(game, load=True)
        self.assertIsNone(self.offer(game, "A", other, "cast"))
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[changeling.object_id].zone)
        self.replay(game, load=True)

    def test_chosen_type_cast_consumes_the_effective_stack_type_before_a_response(self):
        from inherited_composition_fixture import InheritedNativeFixture

        game = self.session(70208202)
        source = self.add(game.engine, "Progenitor's Icon")
        source.annotations["chosen_creature_type"] = "elf"
        nexus = self.add(game.engine, "Maskwood Nexus")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        remove = self.add(game.engine, "Disenchant", seat="B", zone="hand")
        game.state.players["B"].mana_pool.update({"C": 1, "W": 1})
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, nexus, bear, remove, active="B", mana={"C": 1, "G": 1})
        self.assertIsNone(self.offer(game, "A", bear, "cast"))
        _, timing = self._tap_modes(game, source)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": timing})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", bear)
        spell, = game.state.stack
        self.assertEqual(bear.object_id, spell.card_object_id)
        self.assertIn("elf", game.engine._effective_type_parts(game.state.cards[bear.object_id])[1])
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        self.cast_for(game, "B", remove, [nexus.ref])
        game = self.replay(game, load=True)
        InheritedNativeFixture.resolve_top(self, game)
        self.assertEqual("graveyard", game.state.cards[nexus.object_id].zone)
        self.assertEqual(spell.ref, game.state.stack[-1].ref)
        current = game.state.cards[bear.object_id]
        self.assertEqual("stack", current.zone)
        self.assertEqual({"bear"}, game.engine._effective_type_parts(current)[1])
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_chosen_type_timing_cannot_spend_artifact_mana_on_a_bear(self):
        game = self.session(70208203)
        source = self.add(game.engine, "Progenitor's Icon")
        source.annotations["chosen_creature_type"] = "bear"
        workshop = self.add(game.engine, "Mishra's Workshop")
        plains = self.add(game.engine, "Generic Bound Plains")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, workshop, bear, active="B", mana={"G": 1})
        _, timing = self._tap_modes(game, source)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": timing})
        self.assertIsNone(self.resolve(game))
        action = self.offer(game, "A", bear, "cast")
        self.assertIsNotNone(action)
        assert_rejected_action_preserves_state_hash(self, game, "pilot:A", {
            "action_id": action["id"], "pay": "manual", "payment": {"C": 1, "G": 1},
            "mana": [{"source": workshop.ref, "bundle": {"C": 3}}],
        })
        self.assertFalse(game.state.cards[workshop.object_id].tapped)
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        game = self.replay(game, load=True)
        self.cast_for(game, "A", bear)
        self.assertTrue(game.state.cards[plains.object_id].tapped)
        self.assertFalse(game.state.cards[workshop.object_id].tapped)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        self.assertIsNone(self.resolve(game))
        self.assertEqual("battlefield", game.state.cards[bear.object_id].zone)
        self.replay(game, load=True)

    def test_chosen_type_old_activation_keeps_its_choice_after_flicker(self):
        game = self.session(70208204)
        source = self.add(game.engine, "Progenitor's Icon")
        source.annotations["chosen_creature_type"] = "bear"
        plains = self.add(game.engine, "Generic Bound Plains")
        flicker = self.add(game.engine, "Ghostly Flicker", zone="hand")
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        beast = self.add(game.engine, "Durkwood Baloth", zone="hand")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, flicker, active="B", mana={"C": 10, "U": 1, "G": 3})
        original = source.logical_object_id
        _, timing = self._tap_modes(game, source)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": timing})
        activation, = game.state.stack
        self.assertEqual(original, activation.context["source_logical_object_id"])
        self.cast_for(game, "A", flicker, [source.ref, plains.ref], reserve={"G": 3})
        self.assertEqual("replacement.order", self.resolve(game).kind)
        game = self.replay(game, load=True)
        options = game.packet("pilot:A", full=True)["decision"]["ctx"]["options"]
        choice, = [row["id"] for row in options if row["id"].endswith(":beast")]
        scenario.accepted_action(self, game.act, "pilot:A", {
            "action_id": "choose", "choices": {"replacement": choice},
        })
        self.assertIsNone(self.resolve(game))
        current = game.state.cards[source.object_id]
        self.assertNotEqual(original, current.logical_object_id)
        self.assertEqual("beast", current.annotations["chosen_creature_type"])
        self.assertEqual(["next_chosen_type:bear"],
                         game.state.players["A"].stats[TEMPORARY_CAST_TIMING_FIELD]["scopes"])
        self.assertIsNone(self.offer(game, "A", beast, "cast"))
        self.assertIsNotNone(self.offer(game, "A", bear, "cast"))
        _, new_timing = self._tap_modes(game, current)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": new_timing})
        self.assertIsNone(self.resolve(game))
        self.cast_for(game, "A", bear, reserve={"G": 2})
        self.assertIsNone(self.resolve(game))
        self.assertEqual(["next_chosen_type:beast"],
                         game.state.players["A"].stats[TEMPORARY_CAST_TIMING_FIELD]["scopes"])
        self.assertIsNotNone(self.offer(game, "A", beast, "cast"))
        self.replay(game, load=True)

    def test_chosen_type_unused_permission_expires_before_the_next_turn(self):
        from common import pass_current

        game = self.session(70208205)
        source = self.add(game.engine, "Progenitor's Icon")
        source.annotations["chosen_creature_type"] = "bear"
        bear = self.add(game.engine, "Grizzly Bears", zone="hand")
        self.add(game.engine, "Generic Bound Plains")
        self.add(game.engine, "Forest")
        game.state.config.semantic_policy = "trusted_only"
        scenario.prepare_checkpoint(self, game, source, bear, active="B")
        turn = game.state.turn_sequence
        _, timing = self._tap_modes(game, source)
        scenario.accepted_action(self, game.act, "pilot:A", {"action_id": timing})
        self.assertIsNone(self.resolve(game))
        self.assertIsNotNone(self.offer(game, "A", bear, "cast"))
        game = self.replay(game, load=True)
        for _ in range(100):
            game.engine.pump()
            if game.state.turn_sequence != turn:
                break
            if game.state.pending_decision.kind == "combat.attackers":
                scenario.accepted_action(self, game.act, game.pending_principals()[0],
                                         {"action_id": "attack", "attackers": {}})
            else:
                self.assertEqual("priority", game.state.pending_decision.kind)
                pass_current(game)
        self.assertGreater(game.state.turn_sequence, turn)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, game.state.players["A"].stats)
        self.assertIsNone(self.offer(game, "A", bear, "cast"))
        self.replay(game, load=True)

    def test_chosen_type_profile_guard_preserves_ordinary_timing(self):
        from fixture_db_support import assert_effect_profile_boundary

        assert_effect_profile_boundary(
            self, name="Progenitor's Icon", owner=TEMPORARY_CAST_TIMING_CAPABILITY, marker="chosen_type_timing",
            prior_name="Quicken", prior_owner=TEMPORARY_CAST_TIMING_CAPABILITY,
        )

    def test_chosen_type_runtime_requires_both_entry_and_timing_authority(self):
        session = self.session(70208103)
        source = self.add(session.engine, "Progenitor's Icon")
        self.assert_closed(session, source)
        program, = [p for p in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if TEMPORARY_CAST_TIMING_CAPABILITY in p.capability_dependencies]
        from quorune.card_programs.adapters import card_program_from_semantic_programs
        from quorune.card_programs.binding import bind_card_program_runtime
        from quorune.rules.temporary_cast_timing import chosen_type_pair_blockers

        siblings = tuple(session.engine.semantics.programs_for_oracle(source.oracle_id))
        self.assertFalse(chosen_type_pair_blockers(siblings))
        self.assertIn("runtime_chosen_type_timing:incomplete_pair",
                      chosen_type_pair_blockers((*siblings, program)))
        partial = card_program_from_semantic_programs((program,))
        result = bind_card_program_runtime(partial, capability_registry=self.registry, profile="commander_review")
        self.assertIn("runtime_chosen_type_timing:incomplete_pair", result["blockers"])
        with self.assertRaisesRegex(ValueError, "Runtime handler event must match its semantic program"):
            replace(program, event="spell.cast")
        for malformed in (replace(program, cost_schema={**program.cost_schema, "tap_source": False}),
                          replace(program, handlers=())):
            denied = bind_semantic_program_runtime(malformed, capability_registry=self.registry, profile="commander_review")
            self.assertFalse(denied["strict"], denied)
            self.assertTrue(any(b.startswith("runtime_chosen_type_timing:invalid:") for b in denied["blockers"]))
        for capability in (TEMPORARY_CAST_TIMING_CAPABILITY, "zone.entry.public_designation"):
            with self.subTest(capability=capability):
                deps = tuple(cap for cap in program.capability_dependencies if cap != capability)
                changed = replace(program, capability_dependencies=deps,
                                  capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
                bound = bind_semantic_program_runtime(changed, capability_registry=self.registry,
                                                      profile="commander_review")
                self.assertFalse(bound["strict"])
                self.assertIn("capability:undeclared_runtime_dependency:" + capability, bound["blockers"])

    def test_chosen_type_spell_scope_preserves_kindred_and_rejects_unlinked_or_forged_choices(self):
        from fixture_db_support import assert_selected_card_matches_fixture

        assert_selected_card_matches_fixture(self, "Progenitor's Icon")
        from quorune.rules.temporary_cast_timing import ChosenTypeTiming, chosen_type_timing_instruction

        record = self.db.lookup("Progenitor's Icon")
        self.assertEqual("747f6d0f-3c10-4fef-b7ae-f578c8964ab5", record.oracle_id)
        self.assertEqual(["If Progenitor's Icon is somehow on the battlefield without a chosen type, "
                          "its last ability won't do anything."], [row.comment for row in self.db.rulings(record)])
        options = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        ir = compile_oracle_card(record, **options)
        self.assertEqual("exact", ir.status, ir.material_residuals)
        entry, mana, activation = ir.faces[0].nodes
        self.assertEqual(("intrinsic-entry-designation-v1", "activated-mana-fixed-output-v1"),
                         (entry.template_id, mana.template_id))
        self.assertEqual(record.oracle_text.splitlines(), [node.text for node in (entry, mana, activation)])
        self.assertEqual("activate", activation.event)
        self.assertIn("zone.entry.public_designation", activation.capability_dependencies)
        self.assertIn(TEMPORARY_CAST_TIMING_CAPABILITY, activation.capability_dependencies)
        for text in (record.oracle_text.splitlines()[-1], record.oracle_text.replace("creature type", "color"),
                     record.oracle_text.replace("this turn", "next turn"),
                     record.oracle_text.replace("{T}: The next", "{1}, {T}: The next"),
                     record.oracle_text + "\n" + record.oracle_text.splitlines()[-1]):
            altered = replace(record, oracle_id="unlinked-timing-probe", oracle_text=text)
            self.assertNotEqual("exact", compile_oracle_card(altered, **options).status)
        effect = chosen_type_timing_instruction()
        self.assertIs(TemporaryCastTimingScope.NEXT_CHOSEN_TYPE, temporary_cast_timing_effect_scope(effect))
        for forged in ({"schema_version": 1}, {"predicate": "bear"}, {"player": "A"}, {"subtype": "elf"}):
            with self.assertRaises(ValueError):
                temporary_cast_timing_effect_scope({**effect, **forged})
        self.assertTrue(ChosenTypeTiming("elf").matches("Kindred Enchantment — Elf"))
        self.assertTrue(ChosenTypeTiming("elf").matches("Artifact Creature — Elf Warrior"))
        self.assertFalse(ChosenTypeTiming("dryad").matches("Land Creature — Forest Dryad"))
        with self.assertRaises(ValueError):
            ChosenTypeTiming("vehicle")

        from quorune.rules.casting import commit
        from quorune.rules import temporary_cast_timing
        from quorune.rules.scope_store_common import resolving_stack_item

        consume = commit.consume_temporary_play_timing

        def use_printed(stats, sequence, *, type_line, object_kind):
            return consume(stats, sequence, type_line="Creature — Bear", object_kind=object_kind)

        def reread_after_blink(host, instruction, actor):
            source, _ = resolving_stack_item(host, instruction)
            return ChosenTypeTiming(host.state.cards[source.object_id].annotations["chosen_creature_type"])

        for module, symbol, replacement, witness in (
                (commit, "consume_temporary_play_timing", use_printed,
                 "test_chosen_type_cast_consumes_the_effective_stack_type_before_a_response"),
                (temporary_cast_timing, "_resolved_type_timing", reread_after_blink,
                 "test_chosen_type_old_activation_keeps_its_choice_after_flicker")):
            with patch.object(module, symbol, side_effect=replacement) as changed:
                result = type(self)(witness).run()
                self.assertFalse(result.errors, result.errors)
                self.assertEqual(1, len(result.failures), result.failures)
                self.assertTrue(changed.called)

    def test_quicken_suspends_without_consumption_and_normal_cast_exhausts_both_grants(self):
        session = self.session(70208002)
        engine = session.engine
        first = self.add(engine, "Quicken", zone="hand", ref="first-quicken")
        second = self.add(engine, "Quicken", zone="hand", ref="second-quicken")
        suspend = self.add(engine, "Rift Bolt", zone="hand")
        sorcery = self.add(engine, "Divination", zone="hand", ref="first-divination")
        later = self.add(engine, "Divination", zone="hand", ref="later-divination")
        blaze = self.add(engine, "Blaze", zone="hand")
        creature = self.add(engine, "Grizzly Bears", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="first-bolt")
        follow = self.add(engine, "Lightning Bolt", seat="B", zone="hand", ref="later-bolt")
        self.assert_closed(session, first)
        self.assert_closed(session, suspend)
        session.state.players["B"].mana_pool["R"] = 2
        scenario.prepare_checkpoint(self, session, mana={"U": 5, "C": 10, "R": 3, "G": 1})
        self.cast_for(session, "A", first)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", second)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", bolt, ["D"])
        self.assertIsNone(self.offer(session, "A", creature, "cast"))
        action = self.offer(session, "A", suspend, "suspend")
        self.assertIsNotNone(action)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": action["id"], "pay": "auto"})
        self.assertEqual("exile", session.state.cards[suspend.object_id].zone)
        action = self.offer(session, "A", blaze, "cast")
        self.assertIsNotNone(action)
        before = authoritative_state_hash(session.state)
        result = session.act("pilot:A", {"action_id": action["id"], "targets": ["missing"], "x": 1})
        self.assertFalse(result.ok)
        self.assertEqual(before, authoritative_state_hash(session.state))
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", sorcery, reserve={"R": 1})
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", follow, ["C"])
        self.assertIsNone(self.offer(session, "A", later, "cast"))
        self.assertIsNone(self.resolve(session))
        self.replay(session, load=True)

    def test_complete_the_circuit_copies_once_and_keeps_repeat_sorcery_timing(self):
        session = self.session(70208003)
        engine = session.engine
        circuit = self.add(engine, "Complete the Circuit", zone="hand")
        first = self.add(engine, "Divination", zone="hand", ref="circuit-first")
        later = self.add(engine, "Divination", zone="hand", ref="circuit-second")
        creature = self.add(engine, "Grizzly Bears", zone="hand")
        opposing = self.add(engine, "Divination", seat="C", zone="hand", ref="opposing-divination")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        self.assert_closed(session, circuit)
        session.state.players["B"].mana_pool["R"] = 1
        session.state.players["C"].mana_pool.update({"U": 1, "C": 4})
        scenario.prepare_checkpoint(self, session, active="B", mana={"U": 5, "C": 14, "G": 1})
        self.assertIsNone(self.offer(session, "A", first, "cast"))
        self.cast_for(session, "B", bolt, ["D"])
        self.cast_for(session, "A", circuit, reserve={"U": 2, "G": 1})
        self.until(session, lambda game: game.state.cards[circuit.object_id].zone == "graveyard")
        self.assertIsNone(self.offer(session, "C", opposing, "cast"))
        self.assertNotIn(first.ref, str(session.packet("pilot:C", full=True)))
        self.assertIsNone(self.offer(session, "A", creature, "cast"))
        self.assertTrue(any(item.card_object_id == bolt.object_id for item in session.state.stack))
        hand = len(session.state.players["A"].zones["hand"])
        self.cast_for(session, "A", first, reserve={"U": 1, "G": 1})
        self.finish(session)
        self.assertEqual(hand + 5, len(session.state.players["A"].zones["hand"]))
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertNotIn(later.ref, str(session.packet("pilot:C", full=True)))
        self.cast_for(session, "A", later)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand + 6, len(session.state.players["A"].zones["hand"]))
        self.replay(session)

    def test_emergence_zone_grant_survives_sacrifice_and_expires_at_cleanup(self):
        session = self.session(70208004)
        engine = session.engine
        zone = self.add(engine, "Emergence Zone")
        first = self.add(engine, "Grizzly Bears", zone="hand", ref="first-bear")
        second = self.add(engine, "Grizzly Bears", zone="hand", ref="second-bear")
        scenario.prepare_checkpoint(self, session, zone, active="B", mana={"G": 2, "C": 5})
        self.assertIsNone(self.offer(session, "A", first, "cast"))
        rows = session.packet("pilot:A", full=True)["decision"]["ctx"]["legal"]["actions"]
        activation = next(row for row in rows if row.get("source") == zone.ref and not row.get("mana_ability"))
        result = session.act("pilot:A", {"action_id": activation["id"], "pay": "auto", "reserve": {"G": 2}})
        self.assertTrue(result.ok, result.summary)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("graveyard", session.state.cards[zone.object_id].zone)
        self.cast_for(session, "A", first, reserve={"G": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", second)
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.until(session, lambda game: game.state.turn_sequence > turn and game.state.pending_decision is not None)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.replay(session, load=True)

    def test_split_second_blocks_cast_and_suspend_through_the_grant(self):
        session = self.session(70208005)
        engine = session.engine
        source = self.add(engine, "Quicken", zone="hand")
        suspended = self.add(engine, "Rift Bolt", zone="hand")
        sorcery = self.add(engine, "Divination", zone="hand")
        shock = self.add(engine, "Sudden Shock", seat="B", zone="hand")
        session.state.players["B"].mana_pool.update({"R": 2, "C": 2})
        scenario.prepare_checkpoint(self, session, active="B", mana={"U": 4, "R": 2, "C": 6})
        self.cast_for(session, "A", source, reserve={"R": 1, "U": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", shock, ["D"])
        self.assertIsNone(self.offer(session, "A", suspended, "suspend"))
        self.assertIsNone(self.offer(session, "A", sorcery, "cast"))
        self.assertIsNone(self.resolve(session))
        self.assertIsNotNone(self.offer(session, "A", suspended, "suspend"))
        self.cast_for(session, "A", sorcery)
        self.assertIsNone(self.resolve(session))
        self.replay(session)

    def test_scouts_warning_requires_land_play_timing(self):
        from quorune.rules.temporary_cast_timing import NEXT_CREATURE_CARD_TIMING_CAPABILITY

        session = self.session(70208006)
        source = self.add(session.engine, "Scout's Warning", zone="hand")
        self.assert_closed(session, source)
        scope = TemporaryCastTimingScope.NEXT_CREATURE_CARD
        self.assertTrue(scope.matches("Land Creature — Forest Dryad"))
        self.assertFalse(scope.matches("Land — Mountain"))
        self.assertFalse(scope.matches("Creature — Bear", physical_card=False))
        program, = [row for row in session.engine.semantics.programs_for_oracle(source.oracle_id)
                    if NEXT_CREATURE_CARD_TIMING_CAPABILITY in row.capability_dependencies]
        deps = tuple(cap for cap in program.capability_dependencies if cap != NEXT_CREATURE_CARD_TIMING_CAPABILITY)
        altered = replace(program, capability_dependencies=deps,
                          capability_closure=self.registry.closure(deps, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(altered, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + NEXT_CREATURE_CARD_TIMING_CAPABILITY, binding["blockers"])
        from quorune.compiler.temporary_player_rule_templates import _temporary_cast_timing_template
        self.assertIsNone(_temporary_cast_timing_template(
            "The next artifact card you play this turn can be played as though it had flash."
        ))
        record = replace(self.db.lookup("Scout's Warning"), oracle_id="scouts-warning-timing-mutation-probe")
        with patch("quorune.compiler.temporary_player_rule_templates._temporary_cast_timing_template", return_value=None):
            ir = compile_oracle_card(record, capability_registry=self.registry, capability_profile="commander_review")
            self.assertNotEqual("exact", ir.status)

    def test_scouts_warning_plays_dryad_through_split_second_and_uses_both_grants(self):
        session = self.session(70208008)
        engine = session.engine
        first = self.add(engine, "Scout's Warning", zone="hand", ref="dryad-warning-first")
        second = self.add(engine, "Scout's Warning", zone="hand", ref="dryad-warning-second")
        dryad = self.add(engine, "Dryad Arbor", zone="hand")
        ordinary = self.add(engine, "Mountain", zone="hand")
        creature = self.add(engine, "Grizzly Bears", zone="hand")
        shock = self.add(engine, "Sudden Shock", seat="B", zone="hand")
        self.assert_closed(session, first)
        self.assert_closed(session, dryad)
        session.state.players["B"].mana_pool.update({"R": 1, "C": 2})
        scenario.prepare_checkpoint(self, session, mana={"W": 2, "G": 1, "C": 4})
        self.cast_for(session, "A", first, reserve={"W": 1, "G": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "A", second, reserve={"G": 1})
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", shock, ["D"])
        self.assertIsNone(self.offer(session, "A", ordinary, "play_land"))
        self.assertIsNone(self.offer(session, "A", creature, "cast"))
        offered = self.offer(session, "A", dryad, "play_land")
        self.assertIsNotNone(offered)
        assert_rejected_action_preserves_state_hash(self, session, "pilot:A", {"action_id": f"play-land:{ordinary.ref}"})
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offered["id"]})
        self.assertEqual("battlefield", engine.state.cards[dryad.object_id].zone)
        self.assertEqual([shock.object_id], [item.card_object_id for item in session.state.stack])
        self.assertEqual(0, session.state.players["A"].land_plays_remaining)
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.resolve(session))
        self.replay(session, load=True)

    def test_scouts_warning_allows_creature_suspend_and_cast_but_no_land_on_opponent_turn(self):
        session = self.session(70208009)
        engine = session.engine
        warning = self.add(engine, "Scout's Warning", zone="hand")
        dryad = self.add(engine, "Dryad Arbor", zone="hand")
        baloth = self.add(engine, "Durkwood Baloth", zone="hand")
        first = self.add(engine, "Grizzly Bears", zone="hand", ref="warning-first-creature")
        later = self.add(engine, "Grizzly Bears", zone="hand", ref="warning-later-creature")
        scenario.prepare_checkpoint(self, session, baloth, active="B", mana={"W": 1, "G": 3, "C": 6})
        self.cast_for(session, "A", warning, reserve={"G": 3})
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(self.offer(session, "A", dryad, "play_land"))
        assert_rejected_action_preserves_state_hash(self, session, "pilot:A", {"action_id": f"play-land:{dryad.ref}"})
        offered = self.offer(session, "A", baloth, "suspend")
        self.assertIsNotNone(offered)
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": offered["id"], "pay": "auto"})
        self.assertEqual("exile", engine.state.cards[baloth.object_id].zone)
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.cast_for(session, "A", first, reserve={"G": 1})
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(self.offer(session, "A", later, "cast"))
        self.assertNotIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.replay(session, load=True)

    def test_scouts_warning_respects_a_used_land_play(self):
        session = self.session(70208010)
        engine = session.engine
        warning = self.add(engine, "Scout's Warning", zone="hand")
        dryad = self.add(engine, "Dryad Arbor", zone="hand")
        mountain = self.add(engine, "Mountain", zone="hand")
        bolt = self.add(engine, "Lightning Bolt", seat="B", zone="hand")
        session.state.players["B"].mana_pool["R"] = 1
        scenario.prepare_checkpoint(self, session, mana={"W": 1})
        result = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{mountain.ref}"})
        self.cast_for(session, "A", warning)
        self.assertIsNone(self.resolve(session))
        self.cast_for(session, "B", bolt, ["D"])
        self.assertIn(TEMPORARY_CAST_TIMING_FIELD, session.state.players["A"].stats)
        self.assertIsNone(self.offer(session, "A", dryad, "play_land"))
        self.assertIsNone(self.resolve(session))
        self.replay(session)

    def test_resolved_land_allowances_stack_over_completed_plays_and_replay(self):
        session = self.session(70208013)
        engine = session.engine
        survey = self.add(engine, "Generic Turn Land Survey", zone="hand")
        burst = self.add(engine, "Generic Turn Land Burst", zone="hand")
        lands = [
            self.add(engine, "Mountain", ref=f"turn-land-allowance-{slot}", zone="hand")
            for slot in range(6)
        ]
        self.assert_closed(session, survey)
        self.assert_closed(session, burst)
        program, = [
            program for program in engine.semantics.programs_for_oracle(survey.oracle_id)
            if TURN_LAND_PLAY_ALLOWANCE_CAPABILITY in program.capability_dependencies
        ]
        self.assertEqual(["grant_cast_permission", "draw"], [effect["op"] for effect in program.effects])
        self.assertEqual(1, program.effects[0][TURN_LAND_PLAY_ALLOWANCE_FIELD])
        scenario.prepare_checkpoint(self, session, mana={"G": 2, "C": 2})

        first = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{lands[0].ref}"})
        self.assertEqual((1, 1), land_play_accounting(engine, "A"))
        self.assertEqual((), land_play_permission_options(engine, "A"))

        hand_before = len(session.state.players["A"].zones["hand"])
        self.cast_for(session, "A", survey)
        self.assertIsNone(self.resolve(session))
        self.assertEqual(hand_before, len(session.state.players["A"].zones["hand"]))
        self.assertEqual(1, len(land_play_permission_options(engine, "A")))
        self.cast_for(session, "A", burst)
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.assertEqual(4, additional_land_plays_this_turn(session.state.players["A"].stats, turn))
        self.assertEqual(0, additional_land_plays_this_turn(session.state.players["D"].stats, turn))
        self.assertEqual(4, len(land_play_permission_options(engine, "A")))

        command = {"action_id": f"play-land:{lands[1].ref}"}
        assert_rejected_action_preserves_state_hash(self, session, "pilot:D", command)
        for land in lands[1:5]:
            accepted = scenario.accepted_action(self, session.act, "pilot:A", {"action_id": f"play-land:{land.ref}"})
        self.assertEqual((1, 5), land_play_accounting(engine, "A"))
        self.assertIsNone(self.offer(session, "A", lands[-1], "play_land"))
        self.replay(session)

    def test_resolved_land_allowance_expires_at_cleanup(self):
        session = self.session(70208014)
        burst = self.add(session.engine, "Generic Turn Land Burst", zone="hand")
        scenario.prepare_checkpoint(self, session, burst, mana={"G": 1, "C": 1})
        self.cast_for(session, "A", burst)
        self.assertIsNone(self.resolve(session))
        turn = session.state.turn_sequence
        self.assertEqual(4, len(land_play_permission_options(session.engine, "A")))

        self.until(session, lambda game: game.state.turn_sequence > turn and game.state.pending_decision is not None)
        self.assertNotIn(TURN_LAND_PLAY_ALLOWANCE_STAT, session.state.players["A"].stats)
        self.assertEqual(1, len(land_play_permission_options(session.engine, session.state.active_player)))
        self.replay(session, load=True)

    def test_turn_land_allowance_rejects_malformed_and_unowned_grants(self):
        session = self.session(70208015)
        source = self.add(session.engine, "Generic Turn Land Survey", zone="hand")
        self.assert_closed(session, source)
        program, = [
            program for program in session.engine.semantics.programs_for_oracle(source.oracle_id)
            if TURN_LAND_PLAY_ALLOWANCE_CAPABILITY in program.capability_dependencies
        ]
        grant = program.effects[0]
        self.assertEqual(1, turn_land_plays_effect_amount(grant))
        for change in ({TURN_LAND_PLAY_ALLOWANCE_FIELD: True}, {TURN_LAND_PLAY_ALLOWANCE_FIELD: 4},
                       {TURN_LAND_PLAY_ALLOWANCE_FIELD: 0}, {"player": "B"}, {"schema_version": 2},
                       {"op": "draw"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                turn_land_plays_effect_amount({**grant, **change})
        remaining = tuple(value for value in program.capability_dependencies if value != TURN_LAND_PLAY_ALLOWANCE_CAPABILITY)
        omitted = replace(program, capability_dependencies=remaining,
                          capability_closure=self.registry.closure(remaining, profile="commander_review").to_dict())
        binding = bind_semantic_program_runtime(omitted, capability_registry=self.registry, profile="commander_review")
        self.assertFalse(binding["strict"])
        self.assertIn("capability:undeclared_runtime_dependency:" + TURN_LAND_PLAY_ALLOWANCE_CAPABILITY, binding["blockers"])

    def test_omitting_turn_land_allowance_leaves_a_material_residual(self):
        card = self.db.lookup("Generic Turn Land Survey")
        settings = {"capability_registry": self.registry, "capability_profile": "commander_review"}
        self.assertEqual("exact", compile_oracle_card(card, **settings).status)
        with patch("quorune.compiler.temporary_player_rule_templates._temporary_land_play_allowance_template", return_value=None):
            changed = replace(card, oracle_id="turn-land-play-allowance-omission")
            self.assertTrue(compile_oracle_card(changed, **settings).material_residuals)

    def test_borne_upon_a_wind_reuses_flashback_without_granting_zone_access(self):
        session = self.session(70208007)
        engine = session.engine
        source = self.add(engine, "Borne Upon a Wind", zone="hand")
        flashback = self.add(engine, "Call of the Herd", zone="graveyard")
        ordinary = self.add(engine, "Divination", zone="graveyard")
        scenario.prepare_checkpoint(self, session, source, flashback, active="B", mana={"U": 2, "G": 1, "C": 8})
        self.assertIsNone(self.offer(session, "A", flashback, "cast"))
        self.cast_for(session, "A", source, reserve={"G": 1, "U": 1})
        self.assertIsNone(self.resolve(session))
        self.assertIsNone(self.offer(session, "A", ordinary, "cast"))
        self.cast_for(session, "A", flashback)
        self.assertIsNone(self.resolve(session))
        self.assertEqual("exile", session.state.cards[flashback.object_id].zone)
        token, = [card for card in session.state.cards.values()
                  if card.zone == "battlefield" and card.controller == "A" and card.object_kind == "token"]
        self.assertIn("elephant", engine._type_parts(engine._effective_card_data(token)["type_line"])[1])
        self.assertEqual((3, 3), tuple(engine._numeric_stat(token.object_id, stat) for stat in ("power", "toughness")))
        self.replay(session)
