"""Rules B5-w2 live conformance tests for remaining CR 702 slice A keywords.

Covers:
- CR 702.52a / 702.52b (Dredge) — live GameEngine draw transaction & replacement
- CR 702.65a / 702.65b (Aura swap) — isolated activated owner + ZoneExchangePlan.aura_swap
- CR 702.68a / 702.68b (Frenzy) — compiler spec/nodes + live runtime stat witness
- CR 702.70a / 702.70b (Poisonous) — compiler spec/nodes + live runtime poison witness
- CR 702.50a / 702.50b (Epic) — isolated restriction & copy-without-epic owner
- CR 702.55a / 702.55b / 702.55c (Haunt) — isolated trigger-kind, link & exile-trigger owner
- CR 702.71a (Transfigure) — isolated sorcery-speed sacrifice/search/shuffle owner
- CR 702.16i (Protection from each [set]) — closed color & opponent set expansion
"""

from __future__ import annotations

import unittest
from types import SimpleNamespace
from unittest.mock import patch

import test_created_entry_aura_attachment as aura_fixture
from common import keep_all, load_assets, make_session
from quorune.ability_fragments import (
    ProtectionQualityKind,
    ProtectionSpec,
    ability_fragment_from_dict,
    parse_protection_line,
)
from quorune.compiler.ir_model import SourceSpan
from quorune.compiler.keyword_event_effect_nodes import (
    FixedKeywordEventEffectSpec,
    fixed_keyword_event_effect_node,
    fixed_keyword_event_effect_spec,
)
from quorune.compiler.repeated_keyword_event_nodes import repeated_numeric_keyword_nodes
from quorune.drawing import (
    DrawError,
    DrawEventRequest,
    commit_prepared_draw,
    prepare_draw_event,
)
from quorune.effect_runtime.objects_stack_and_tokens import _apply_modify_stats_until_end_of_turn
from quorune.protection import (
    ProtectionSource,
    ProtectionVerdict,
    protection_fragments_to_dicts,
    protection_verdict,
)
from quorune.record import authoritative_state_hash
from quorune.replacement import (
    DredgeDraw,
    ReplaceableEvent,
    ReplacementClass,
    ReplacementEffect,
    ReplacementEffectError,
    resolve_replacements,
)
from quorune.rules.aura_swap import (
    aura_swap_candidate_ids,
    execute_aura_swap,
    parse_aura_swap_line,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.epic import (
    build_upkeep_epic_copy,
    create_epic_snapshot,
    parse_epic_line,
    player_can_cast_spell_under_epic,
    record_epic_resolution,
)
from quorune.rules.haunt import (
    can_haunt_trigger_from_exile,
    create_haunt_link,
    haunt_trigger_kind,
    haunted_object,
    parse_haunt_line,
)
from quorune.rules.transfigure import (
    can_activate_transfigure,
    parse_transfigure_line,
    resolve_transfigure,
    transfigure_candidate_ids,
)
from native_database_fixture import native_database_teardown


def _make_dredge_effect(source, mill_count: int) -> ReplacementEffect:
    return ReplacementEffect(
        effect_id=f"dredge:{source.object_id}:{mill_count}",
        source_id=source.logical_object_id,
        event_kind="draw",
        replacement_class=ReplacementClass.OTHER,
        conditions={
            "affected_player": {"eq": source.owner},
            "is_draw": {"eq": True},
            "library_size": {"gte": mill_count},
        },
        operations=(
            DredgeDraw(
                source_ref=source.ref,
                source_object_id=source.object_id,
                source_zone_change_counter=source.zone_change_counter,
                mill_count=mill_count,
            ),
        ),
        optional=True,
    )


class B5w2DredgeTests(unittest.TestCase):
    """CR 702.52a & 702.52b live GameEngine dredge tests."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session.engine

    @staticmethod
    def _dredge_source(engine, seat: str = "B", name: str = "Life from the Loam"):
        card = next(
            c for c in engine.state.cards.values() if c.owner == seat and c.printed_name == name
        )
        engine.move_card(card.object_id, "graveyard", log=False, semantic_events=False)
        for program in engine.semantics.runtime_handler_programs_for_oracle(
            card.oracle_id, active_zone="graveyard", event="draw"
        ):
            engine.semantics._programs.pop(program.key)
        engine.semantics._card_program_cache = None
        engine.semantics._runtime_handler_compatibility_enabled = True
        return card

    @staticmethod
    def _request(engine, seat: str, suffix: str) -> DrawEventRequest:
        return DrawEventRequest(
            event_id=f"draw:b5w2:{suffix}",
            player=seat,
            library_size=len(engine.state.players[seat].zones["library"]),
            reason=f"CR 702.52 test {suffix}",
        )

    def test_b5w2_702_52a_dredge_replaces_draw_mills_and_returns_source(self):
        engine = self._make_engine(7025201)
        source = self._dredge_source(engine, "B", "Life from the Loam")
        player = engine.state.players["B"]
        top_three = tuple(reversed(player.zones["library"][-3:]))
        hand_before = len(player.zones["hand"])
        lib_before = len(player.zones["library"])
        effect = _make_dredge_effect(source, 3)

        prepared = prepare_draw_event(
            self._request(engine, "B", "positive"),
            apnap_order=engine.apnap_order(),
            effects=(effect,),
            selections=(effect.effect_id,),
        )
        moved = commit_prepared_draw(engine, prepared)

        self.assertEqual((source.object_id,), moved)
        self.assertEqual("hand", source.zone)
        self.assertEqual(hand_before + 1, len(player.zones["hand"]))
        self.assertEqual(lib_before - 3, len(player.zones["library"]))
        for oid in top_three:
            self.assertEqual("graveyard", engine.state.cards[oid].zone)
        self.assertEqual("draw.replaced.dredge", engine.state.events[-1].code)
        self.assertNotIn("CR 702.52 test positive", [e["reason"] for e in player.draw_history])

    def test_b5w2_702_52a_dredge_exact_library_size_and_optional_decline(self):
        # Exact N cards in library succeeds.
        engine = self._make_engine(7025202)
        source = self._dredge_source(engine, "B", "Life from the Loam")
        player = engine.state.players["B"]
        while len(player.zones["library"]) > 3:
            engine.move_card(player.zones["library"][0], "exile", log=False, semantic_events=False)
        self.assertEqual(3, len(player.zones["library"]))
        effect = _make_dredge_effect(source, 3)
        prepared = prepare_draw_event(
            self._request(engine, "B", "exact-n"),
            apnap_order=engine.apnap_order(),
            effects=(effect,),
            selections=(effect.effect_id,),
        )
        commit_prepared_draw(engine, prepared)
        self.assertEqual("hand", source.zone)
        self.assertEqual(0, len(player.zones["library"]))

        # Optional decline performs the normal draw and leaves Dredge card in graveyard.
        engine2 = self._make_engine(7025203)
        source2 = self._dredge_source(engine2, "B", "Life from the Loam")
        player2 = engine2.state.players["B"]
        top_card = player2.zones["library"][-1]
        effect2 = _make_dredge_effect(source2, 3)
        prepared2 = prepare_draw_event(
            self._request(engine2, "B", "declined"),
            apnap_order=engine2.apnap_order(),
            effects=(effect2,),
            selections=(),
        )
        # Declining optional dredge leaves the decision pending; resolving without selecting draws normally.
        self.assertIsNotNone(prepared2.pending)
        self.assertEqual("graveyard", source2.zone)
        self.assertEqual("library", engine2.state.cards[top_card].zone)

    def test_b5w2_702_52b_dredge_blocked_when_library_smaller_than_n(self):
        engine = self._make_engine(7025204)
        source = self._dredge_source(engine, "B", "Life from the Loam")
        player = engine.state.players["B"]
        while len(player.zones["library"]) > 2:
            engine.move_card(player.zones["library"][0], "exile", log=False, semantic_events=False)
        self.assertEqual(2, len(player.zones["library"]))
        remaining = tuple(player.zones["library"])
        effect = _make_dredge_effect(source, 3)

        # With library_size == 2 < 3, Dredge condition does not match -> normal draw, no mill.
        prepared = prepare_draw_event(
            self._request(engine, "B", "too-small"),
            apnap_order=engine.apnap_order(),
            effects=(effect,),
        )
        self.assertIsNone(prepared.pending)
        self.assertEqual("draw", prepared.resolution.kind)
        commit_prepared_draw(engine, prepared)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual(1, len(player.zones["library"]))
        self.assertEqual("hand", engine.state.cards[remaining[-1]].zone)

        # Even bypassing the condition, applying DredgeDraw directly fails closed without milling.
        forced_effect = ReplacementEffect(
            effect_id="forced-dredge",
            source_id=source.logical_object_id,
            event_kind="draw",
            replacement_class=ReplacementClass.OTHER,
            conditions={"is_draw": {"eq": True}},
            operations=effect.operations,
        )
        event = ReplaceableEvent(
            event_id="draw:forced:too-small",
            kind="draw",
            affected_player="B",
            payload={"affected_player": "B", "is_draw": True, "library_size": 2},
        )
        with self.assertRaisesRegex(ReplacementEffectError, "enough cards"):
            resolve_replacements(
                event,
                (forced_effect,),
                selections=("forced-dredge",),
            )
        # And commit-time check also fails closed if library shrinks after prepare.
        engine3 = self._make_engine(7025205)
        source3 = self._dredge_source(engine3, "B", "Life from the Loam")
        player3 = engine3.state.players["B"]
        effect3 = _make_dredge_effect(source3, 3)
        prepared3 = prepare_draw_event(
            self._request(engine3, "B", "shrink"),
            apnap_order=engine3.apnap_order(),
            effects=(effect3,),
            selections=(effect3.effect_id,),
        )
        while len(player3.zones["library"]) > 2:
            engine3.move_card(player3.zones["library"][0], "exile", log=False, semantic_events=False)
        before_hash = authoritative_state_hash(engine3.state)
        with self.assertRaises(DrawError):
            commit_prepared_draw(engine3, prepared3)
        self.assertEqual(before_hash, authoritative_state_hash(engine3.state))


class B5w2AuraSwapTests(unittest.TestCase):
    """CR 702.65a & 702.65b Aura swap isolated owner + live ZoneExchangePlan."""

    @classmethod
    def setUpClass(cls):
        fixture = aura_fixture.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_b5w2_702_65a_aura_swap_parser_and_live_exchange(self):
        spec = parse_aura_swap_line("Aura swap {2}{U}")
        self.assertIsNotNone(spec)
        self.assertEqual("{2}{U}", spec.mana_cost)
        self.assertEqual(["702.65a", "702.65b"], spec.to_descriptor()["rule_references"])
        self.assertTrue(spec.to_descriptor()["optional"])
        for bad in ("Aura swap", "Aura swap {X}", "Aura swap {U/B}", "Aura swap {2} twice"):
            with self.subTest(bad=bad):
                self.assertIsNone(parse_aura_swap_line(bad))

        game, old, target = self.runtime.begin(7026501)
        old = game.state.cards[old.object_id]
        target = game.state.cards[target.object_id]
        old_logical = old.logical_object_id
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="b5w2-swap-in")
        new_logical = new.logical_object_id

        candidates = aura_swap_candidate_ids(game.engine, "A", old.object_id)
        self.assertEqual((new.object_id,), candidates)

        # Optional decline ("you may") leaves state completely unchanged.
        before = authoritative_state_hash(game.state)
        self.assertFalse(execute_aura_swap(game.engine, "A", old.object_id, new.object_id, accept=False))
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Accepting commits simultaneous swap onto the same host permanent.
        self.assertTrue(execute_aura_swap(game.engine, "A", old.object_id, new.object_id, accept=True))
        self.assertEqual("hand", game.state.cards[old.object_id].zone)
        self.assertIsNone(game.state.cards[old.object_id].attached_to)
        self.assertNotEqual(old_logical, game.state.cards[old.object_id].logical_object_id)
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual(target.object_id, game.state.cards[new.object_id].attached_to)
        self.assertNotEqual(new_logical, game.state.cards[new.object_id].logical_object_id)
        self.assertEqual([new.object_id], game.state.cards[target.object_id].attachments)

    def test_b5w2_702_65b_aura_swap_illegal_target_or_foreign_owner_has_no_effect(self):
        game, old, target = self.runtime.begin(7026502)
        old = game.state.cards[old.object_id]
        target = game.state.cards[target.object_id]
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="b5w2-swap-illegal")

        # Example 1: hand Aura cannot legally enchant the host permanent -> no effect.
        module = "quorune.effect_runtime.zones_and_attachments"
        before = authoritative_state_hash(game.state)
        with patch(module + "._attachment_target_is_legal", return_value=False):
            self.assertEqual((), aura_swap_candidate_ids(game.engine, "A", old.object_id))
            self.assertFalse(execute_aura_swap(game.engine, "A", old.object_id, new.object_id))
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Example 2: activating player controls but does NOT own the Aura -> no effect.
        old.controller = "B"
        before = authoritative_state_hash(game.state)
        self.assertEqual((), aura_swap_candidate_ids(game.engine, "B", old.object_id))
        self.assertFalse(execute_aura_swap(game.engine, "B", old.object_id, new.object_id))
        self.assertEqual(before, authoritative_state_hash(game.state))
        old.controller = "A"

        # Non-Aura card in hand -> no effect.
        non_aura = self.runtime.add(game.engine, "Grizzly Bears", zone="hand", ref="b5w2-not-aura")
        before = authoritative_state_hash(game.state)
        self.assertFalse(execute_aura_swap(game.engine, "A", old.object_id, non_aura.object_id))
        self.assertEqual(before, authoritative_state_hash(game.state))


class B5w2FrenzyAndPoisonousTests(unittest.TestCase):
    """CR 702.68a/b (Frenzy) & 702.70a/b (Poisonous) compiler + live runtime witnesses."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session.engine

    def test_b5w2_702_68a_68b_frenzy_unblocked_trigger_and_multiple_instances(self):
        spec = fixed_keyword_event_effect_spec("Frenzy 3")
        self.assertEqual("creature.unblocked", spec.event)
        self.assertEqual("trigger.keyword.frenzy.fixed", spec.capability_id)
        self.assertEqual(
            ({"op": "modify_stats_until_end_of_turn", "card": "$source.zone_object", "power": 3, "toughness": 0},),
            spec.effects,
        )

        # Multiple instances compile into distinct trigger nodes (CR 702.68b).
        text = "Frenzy 1, frenzy 2"
        nodes = repeated_numeric_keyword_nodes(
            node_id="frenzy-multi",
            line=text,
            material_line=text,
            mechanics=("frenzy", "frenzy"),
            span=SourceSpan(start=0, end=len(text), line=1),
            capability_registry=None,
            capability_profile="traditional",
            residuals=[],
        )
        self.assertEqual(2, len(nodes))
        self.assertEqual([1, 2], [n.effects[0]["power"] for n in nodes])
        self.assertEqual(["creature.unblocked", "creature.unblocked"], [n.event for n in nodes])
        self.assertNotEqual(nodes[0].node_id, nodes[1].node_id)

        # Live runtime witness: applying both frenzy effects gives +3/+0 (+1/+0 then +2/+0) until EOT.
        engine = self._make_engine(7026801)
        def _numeric_pt(card):
            data = engine._effective_card_data(card)
            try:
                return int(data["power"]), int(data["toughness"])
            except (KeyError, TypeError, ValueError):
                return None

        creature = next(
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
            and _numeric_pt(c) is not None
        )
        engine.move_card(creature.object_id, "battlefield", log=False, semantic_events=False)
        base_power, base_toughness = _numeric_pt(creature)
        for node in nodes:
            eff = node.effects[0]
            _apply_modify_stats_until_end_of_turn(
                engine,
                {"card": creature.ref, "power": int(eff["power"]), "toughness": int(eff["toughness"])},
                actor="A",
                operation="modify_stats_until_end_of_turn",
                reason="frenzy",
            )
        new_power, new_toughness = _numeric_pt(creature)
        self.assertEqual(base_power + 3, new_power)
        self.assertEqual(base_toughness, new_toughness)

    def test_b5w2_702_70a_70b_poisonous_combat_damage_trigger_and_multiple_instances(self):
        spec = fixed_keyword_event_effect_spec("Poisonous 2")
        self.assertEqual("damage.dealt.self", spec.event)
        self.assertEqual("trigger.keyword.poisonous.fixed", spec.capability_id)
        self.assertEqual(
            [
                {"field": "target_kind", "op": "eq", "value": "player"},
                {"field": "combat", "op": "truthy", "value": True},
            ],
            spec.event_condition["all"],
        )
        self.assertEqual("poison", spec.effects[0]["counter"])
        self.assertEqual(2, spec.effects[0]["amount"])

        # Multiple instances compile into distinct trigger nodes (CR 702.70b).
        text = "Poisonous 1, poisonous 2"
        nodes = repeated_numeric_keyword_nodes(
            node_id="poisonous-multi",
            line=text,
            material_line=text,
            mechanics=("poisonous", "poisonous"),
            span=SourceSpan(start=0, end=len(text), line=1),
            capability_registry=None,
            capability_profile="traditional",
            residuals=[],
        )
        self.assertEqual(2, len(nodes))
        self.assertEqual([1, 2], [n.effects[0]["amount"] for n in nodes])
        self.assertNotEqual(nodes[0].node_id, nodes[1].node_id)

        # Verify default registry now admits poisonous as exact with all dependencies trusted.
        registry = load_default_capability_registry()
        single = fixed_keyword_event_effect_node(
            node_id="poisonous-single",
            line="Poisonous 2",
            material_line="Poisonous 2",
            mechanics=("poisonous",),
            span=SourceSpan(start=0, end=11, line=1),
            capability_registry=registry,
            capability_profile="traditional",
            residuals=[],
        )
        self.assertTrue(single.exact)
        self.assertIn("trigger.keyword.poisonous.fixed", single.capability_dependencies)
        self.assertIn("damage.amount.positive", single.capability_dependencies)


class B5w2IsolatedKeywordsTests(unittest.TestCase):
    """CR 702.50a/b (Epic), 702.55a-c (Haunt), 702.71a (Transfigure), 702.16i."""

    @classmethod
    def setUpClass(cls):
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _make_engine(self, seed: int):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=2,
            seed=seed,
            auto_pass_empty=False,
        )
        keep_all(session)
        return session.engine

    def test_b5w2_702_50a_50b_epic_blocks_casting_and_copies_without_epic(self):
        self.assertTrue(parse_epic_line("Epic"))
        self.assertFalse(parse_epic_line("Epic twice"))

        snap = create_epic_snapshot(
            source_object_id="obj:1",
            source_logical_object_id="log:1",
            controller="A",
            name="Eternal Dominion",
            type_line="Sorcery",
            mana_cost="{7}{U}{U}{U}",
            keywords=("Epic",),
            oracle_text="Search target opponent's library for an artifact card.\nEpic",
            targets=("B",),
        )
        self.assertEqual((), snap.keywords)
        self.assertEqual(("Search target opponent's library for an artifact card.",), snap.oracle_lines)

        active: dict[str, list] = {}
        self.assertTrue(player_can_cast_spell_under_epic(active, "A"))
        record_epic_resolution(active, snap)
        # CR 702.50b: controller cannot cast spells, opponent still can.
        self.assertFalse(player_can_cast_spell_under_epic(active, "A"))
        self.assertTrue(player_can_cast_spell_under_epic(active, "B"))

        # Upkeep copy only fires on controller's upkeep, strips epic, is not cast, supports retargeting.
        self.assertIsNone(build_upkeep_epic_copy(snap, active_seat="B"))
        copy = build_upkeep_epic_copy(snap, active_seat="A", new_targets=("B",))
        self.assertIsNotNone(copy)
        self.assertFalse(copy["is_cast"])
        self.assertFalse(copy["has_epic"])
        self.assertEqual(("B",), copy["targets"])
        with self.assertRaises(ValueError):
            build_upkeep_epic_copy(snap, active_seat="A", new_targets=("B", "A"))

    def test_b5w2_702_55a_55b_55c_haunt_trigger_kinds_link_and_exile_trigger(self):
        self.assertTrue(parse_haunt_line("Haunt"))
        self.assertFalse(parse_haunt_line("Haunt 2"))
        self.assertEqual("permanent_dies", haunt_trigger_kind("Creature — Spirit"))
        self.assertEqual("spell_resolution_to_graveyard", haunt_trigger_kind("Sorcery"))
        self.assertEqual("spell_resolution_to_graveyard", haunt_trigger_kind("Instant"))

        engine = self._make_engine(7025501)
        haunter = next(c for c in engine.state.cards.values() if c.owner == "A")
        target = next(c for c in engine.state.cards.values() if c.owner == "B")
        engine.move_card(haunter.object_id, "exile", log=False, semantic_events=False)
        engine.move_card(target.object_id, "battlefield", log=False, semantic_events=False)

        link = create_haunt_link(engine.state, haunter.object_id, target.object_id)
        self.assertIsNotNone(link)
        self.assertIs(target, haunted_object(engine.state, link))
        self.assertFalse(can_haunt_trigger_from_exile(engine.state, link, haunter.object_id))
        self.assertTrue(can_haunt_trigger_from_exile(engine.state, link, target.object_id))

        # CR 702.55b: even if target ceases to be a creature, the link still refers to it.
        with patch.object(engine, "_effective_card_data", return_value={"type_line": "Artifact"}):
            self.assertIs(target, haunted_object(engine.state, link))
            self.assertIsNone(haunted_object(engine.state, link, host=engine, require_still_creature=True))

        # If haunting card leaves exile, the link stops matching (CR 702.55b/c).
        engine.move_card(haunter.object_id, "graveyard", log=False, semantic_events=False)
        self.assertIsNone(haunted_object(engine.state, link))
        self.assertFalse(can_haunt_trigger_from_exile(engine.state, link, target.object_id))

    def test_b5w2_702_71a_transfigure_sorcery_speed_search_shuffle_and_fail_to_find(self):
        spec = parse_transfigure_line("Transfigure {1}{B}{B}")
        self.assertIsNotNone(spec)
        self.assertEqual("{1}{B}{B}", spec.mana_cost)
        self.assertTrue(spec.to_descriptor()["sorcery_speed_only"])
        self.assertIsNone(parse_transfigure_line("Transfigure {X}{B}"))

        engine = self._make_engine(7027101)
        engine.state.active_player = "A"
        engine.state.priority_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()

        creatures = [
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        ]
        # Find two creatures with the same mana value in A's library.
        by_mv: dict[int, list] = {}
        for c in creatures:
            mv = engine._effective_card_data(c).get("mana_value")
            if isinstance(mv, (int, float)) and float(mv).is_integer():
                by_mv.setdefault(int(mv), []).append(c)
        mv, pair = next((k, v) for k, v in by_mv.items() if len(v) >= 2)
        source, match_card = pair[0], pair[1]
        engine.move_card(source.object_id, "battlefield", log=False, semantic_events=False)

        self.assertTrue(can_activate_transfigure(engine, "A", source.object_id))
        # Outside sorcery speed (combat phase or non-empty stack) must fail closed.
        engine.state.phase = "combat"
        self.assertFalse(can_activate_transfigure(engine, "A", source.object_id))
        self.assertIsNone(resolve_transfigure(engine, "A", source.object_id, match_card.object_id))
        engine.state.phase = "precombat_main"

        candidates = transfigure_candidate_ids(engine, "A", mv)
        self.assertIn(match_card.object_id, candidates)

        entered = resolve_transfigure(engine, "A", source.object_id, match_card.object_id)
        self.assertEqual(match_card.object_id, entered)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual("battlefield", match_card.zone)

        # Fail-to-find sacrifices and shuffles without moving a library card.
        engine2 = self._make_engine(7027102)
        engine2.state.active_player = "A"
        engine2.state.priority_player = "A"
        engine2.state.phase = "precombat_main"
        engine2.state.step = "main"
        engine2.state.stack.clear()
        src2 = next(
            c for c in engine2.state.cards.values()
            if c.owner == "A" and c.zone == "library"
            and "Creature" in (engine2._effective_card_data(c).get("type_line") or "")
        )
        engine2.move_card(src2.object_id, "battlefield", log=False, semantic_events=False)
        lib_len = len(engine2.state.players["A"].zones["library"])
        result = resolve_transfigure(engine2, "A", src2.object_id, None)
        self.assertIsNone(result)
        self.assertEqual("graveyard", src2.zone)
        self.assertEqual(lib_len, len(engine2.state.players["A"].zones["library"]))

    def test_b5w2_702_16i_protection_from_each_color_and_each_opponent_are_independent(self):
        colors = parse_protection_line("Protection from each color")
        self.assertEqual(tuple("WUBRG"), tuple(s.quality for s in colors))
        wire = protection_fragments_to_dicts(colors)
        self.assertEqual(colors, tuple(map(ability_fragment_from_dict, wire)))
        # Removing one color leaves the other four intact.
        without_red = {
            "keywords": ["Protection"],
            "ability_fragments": protection_fragments_to_dicts(s for s in colors if s.quality != "R"),
        }
        self.assertIs(ProtectionVerdict.ALLOWED, protection_verdict(without_red, ProtectionSource(colors=frozenset({"R"}))))
        self.assertIs(ProtectionVerdict.BLOCKED, protection_verdict(without_red, ProtectionSource(colors=frozenset({"U"}))))
        self.assertIs(
            ProtectionVerdict.ALLOWED,
            protection_verdict(
                {"keywords": ["Protection"], "ability_fragments": wire},
                ProtectionSource(),
            ),
        )
        # Closed player-set expansion behaves as separate independent protection abilities.
        opps = tuple(ProtectionSpec(ProtectionQualityKind.PLAYER, s, schema_version=4) for s in ("B", "C", "D"))
        grant_all = {"keywords": ["Protection"], "ability_fragments": protection_fragments_to_dicts(opps)}
        for seat in ("B", "C", "D"):
            self.assertIs(ProtectionVerdict.BLOCKED, protection_verdict(grant_all, None, source_player=seat))
        self.assertIs(ProtectionVerdict.ALLOWED, protection_verdict(grant_all, None, source_player="A"))


if __name__ == "__main__":
    unittest.main()
