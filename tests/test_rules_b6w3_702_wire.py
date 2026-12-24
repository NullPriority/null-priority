"""Rules B6-w3 live wiring and conformance tests for CR 702 slice A keywords.

Covers:
- dependency_gate.py: Fortify stays honestly fail-closed; Epic, Haunt, Aura swap,
  and Transfigure report explicit dedicated-lowering/wording blockers.
- CR 702.50a / 702.50b (Epic): DelayedTrigger-backed rest-of-game restriction,
  serialization, rollback, opponent independence, and non-cast upkeep copies.
- CR 702.55a / 702.55b / 702.55c (Haunt): event-kind dispatch, atomic exile +
  persisted HauntLink annotation, non-creature retention, and exile triggering.
- CR 702.65a (Aura swap): mana-paid stack-mediated dispatch via ZoneExchangePlan.
- CR 702.71a (Transfigure): mana-paid sorcery-speed stack-mediated sacrifice,
  same-MV creature search, shuffle, fail-to-find, and non-card object exclusion.
"""

from __future__ import annotations

import unittest
from unittest.mock import patch

import test_created_entry_aura_attachment as aura_fixture
from common import keep_all, load_assets, make_session
from quorune.compiler.dependency_gate import keyword_dependency_gate
from quorune.record import authoritative_state_hash
from quorune.rules.aura_swap import (
    AURA_SWAP_CAPABILITY,
    AURA_SWAP_HANDLER_ID,
    aura_swap_candidate_ids,
    build_aura_swap_activation_spec,
    can_pay_aura_swap_cost,
    dispatch_aura_swap,
    parse_aura_swap_line,
)
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.epic import (
    EPIC_CAPABILITY,
    EPIC_DELAYED_TRIGGER_KIND,
    EPIC_HANDLER_ID,
    EPIC_UPKEEP_EVENT_KIND,
    EpicSpellSnapshot,
    active_epic_triggers,
    can_cast_spell_under_epic_state,
    create_epic_snapshot,
    dispatch_epic_upkeep_copies,
    schedule_epic_delayed_trigger,
)
from quorune.rules.haunt import (
    HAUNT_CAPABILITY,
    HAUNT_LINK_FIELD,
    can_exiled_card_haunt_trigger,
    current_haunt_link,
    dispatch_haunt_event,
    haunt_legal_target_ids,
    haunted_object,
    resolve_haunt_trigger,
)
from quorune.rules.transfigure import (
    TRANSFIGURE_CAPABILITY,
    build_transfigure_activation_spec,
    can_pay_transfigure_cost,
    dispatch_transfigure,
    parse_transfigure_line,
    transfigure_candidate_ids,
)
from quorune.util import normalize_mana_bundle
from native_database_fixture import native_database_teardown


class B6w3DependencyGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry = load_default_capability_registry()

    def _gate(self, material_line: str, mechanics: tuple[str, ...]):
        return keyword_dependency_gate(
            material_line=material_line,
            mechanics=mechanics,
            trusted_mechanics=frozenset(),
            capability_registry=self.registry,
            capability_profile="commander_review",
        )

    def test_fortify_gate_remains_fail_closed_without_registry_capability(self):
        # attachment.fortify.fixed_mana is now registered (P2_wire_sa_77_capabilities.json);
        # confirm the closure stays fail-closed when it is absent from a registry snapshot.
        from copy import deepcopy
        from quorune.rules.capabilities import CapabilityRegistry, read_capability_registry_document
        from common import ROOT

        closure = self.registry.closure(("attachment.fortify.fixed_mana",), profile="commander_review")
        self.assertTrue(closure.trusted)
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        stripped = deepcopy(raw)
        stripped["capabilities"] = [row for row in stripped["capabilities"] if row["id"] != "attachment.fortify.fixed_mana"]
        missing_closure = CapabilityRegistry(stripped).closure(("attachment.fortify.fixed_mana",), profile="commander_review")
        self.assertIn("missing:attachment.fortify.fixed_mana", missing_closure.blockers)
        gate = self._gate("Fortify {3}", ("fortify",))
        self.assertEqual(("mechanic:fortify-dedicated-lowering-required",), gate.blockers)

    def test_epic_haunt_aura_swap_transfigure_gates_validate_wording(self):
        cases = (
            ("Epic", ("epic",), ("mechanic:epic-dedicated-lowering-required",), (EPIC_CAPABILITY,)),
            ("Epic twice", ("epic",), ("mechanic:epic-unsupported-wording",), (EPIC_CAPABILITY,)),
            ("Haunt", ("haunt",), ("mechanic:haunt-dedicated-lowering-required",), (HAUNT_CAPABILITY,)),
            ("Haunt 2", ("haunt",), ("mechanic:haunt-unsupported-wording",), (HAUNT_CAPABILITY,)),
            ("Aura swap {2}{U}", ("aura swap",), ("mechanic:aura-swap-dedicated-lowering-required",), (AURA_SWAP_CAPABILITY,)),
            ("Aura swap {X}", ("aura swap",), ("mechanic:aura-swap-unsupported-wording",), (AURA_SWAP_CAPABILITY,)),
            ("Transfigure {1}{B}{B}", ("transfigure",), ("mechanic:transfigure-dedicated-lowering-required",), (TRANSFIGURE_CAPABILITY,)),
            ("Transfigure {X}", ("transfigure",), ("mechanic:transfigure-unsupported-wording",), (TRANSFIGURE_CAPABILITY,)),
        )
        for line, mechanics, blockers, caps in cases:
            with self.subTest(line=line):
                gate = self._gate(line, mechanics)
                self.assertEqual(blockers, gate.blockers)
                self.assertEqual(caps, gate.capabilities)


class B6w3EpicLiveTests(unittest.TestCase):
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

    def test_epic_delayed_trigger_restriction_upkeep_copies_and_rollback(self):
        engine = self._make_engine(7025011)
        snap = create_epic_snapshot(
            source_object_id="obj:epic1",
            source_logical_object_id="log:epic1",
            controller="A",
            name="Eternal Dominion",
            type_line="Sorcery",
            mana_cost="{7}{U}{U}{U}",
            keywords=("Epic",),
            oracle_text="Search target opponent's library for an artifact card.\nEpic",
            targets=("B",),
        )
        self.assertEqual(snap, EpicSpellSnapshot.from_dict(snap.to_dict()))

        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "A"))
        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "B"))

        # Transaction rollback restores delayed_triggers and cast permission cleanly.
        before = authoritative_state_hash(engine.state)
        try:
            with engine.transaction():
                schedule_epic_delayed_trigger(engine, snap)
                self.assertFalse(can_cast_spell_under_epic_state(engine.state, "A"))
                raise RuntimeError("rollback")
        except RuntimeError:
            pass
        self.assertEqual(before, authoritative_state_hash(engine.state))
        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "A"))

        trigger = schedule_epic_delayed_trigger(engine, snap)
        self.assertFalse(trigger.once)
        self.assertIsNone(trigger.expires_turn_sequence)
        self.assertEqual(EPIC_UPKEEP_EVENT_KIND, trigger.event_kind)
        self.assertEqual({"step": "upkeep", "active_player": "A"}, trigger.condition)
        self.assertEqual(EPIC_DELAYED_TRIGGER_KIND, trigger.stack_template["kind"])
        self.assertEqual((trigger,), active_epic_triggers(engine.state, "A"))
        self.assertFalse(can_cast_spell_under_epic_state(engine.state, "A"))
        self.assertTrue(can_cast_spell_under_epic_state(engine.state, "B"))

        # Opponent upkeep produces no epic copy.
        self.assertEqual((), dispatch_epic_upkeep_copies(engine, active_seat="B"))
        self.assertEqual([], engine.state.stack)

        # Invalid retargeting rolls back with zero stack mutation.
        before_stack = authoritative_state_hash(engine.state)
        with self.assertRaises(ValueError):
            dispatch_epic_upkeep_copies(
                engine,
                active_seat="A",
                new_targets_by_trigger_id={trigger.trigger_id: ("A", "B")},
            )
        self.assertEqual(before_stack, authoritative_state_hash(engine.state))

        # Controller upkeep puts a non-cast copy without epic onto the stack.
        copies = dispatch_epic_upkeep_copies(
            engine,
            active_seat="A",
            new_targets_by_trigger_id={trigger.trigger_id: ("B",)},
        )
        self.assertEqual(1, len(copies))
        item = copies[0]
        self.assertEqual("spell_copy", item.kind)
        self.assertEqual(EPIC_HANDLER_ID, item.semantic_key)
        self.assertEqual(["B"], item.targets)
        self.assertFalse(item.context["is_cast"])
        self.assertFalse(item.context["has_epic"])
        self.assertIn(item, engine.state.stack)

        # Second epic spell stacks independently on controller's upkeep.
        snap2 = create_epic_snapshot(
            source_object_id="obj:epic2",
            source_logical_object_id="log:epic2",
            controller="A",
            name="Enduring Ideal",
            type_line="Sorcery",
            mana_cost="{5}{W}{W}",
            keywords=("Epic",),
            oracle_text="Search your library for an enchantment card.\nEpic",
        )
        schedule_epic_delayed_trigger(engine, snap2)
        engine.state.stack.clear()
        copies2 = dispatch_epic_upkeep_copies(engine, active_seat="A")
        self.assertEqual(2, len(copies2))
        self.assertEqual(["Eternal Dominion", "Enduring Ideal"], [c.label for c in copies2])


class B6w3HauntLiveTests(unittest.TestCase):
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

    def test_haunt_dispatch_link_persistence_non_creature_retention_and_exile_trigger(self):
        engine = self._make_engine(7025511)
        creature_haunter = next(
            c for c in engine.state.cards.values()
            if c.owner == "A" and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        )
        spell_haunter = next(
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and any(t in (engine._effective_card_data(c).get("type_line") or "") for t in ("Instant", "Sorcery"))
        )
        target = next(
            c for c in engine.state.cards.values()
            if c.owner == "B" and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        )
        non_creature = next(
            c for c in engine.state.cards.values()
            if c.owner == "B" and "Creature" not in (engine._effective_card_data(c).get("type_line") or "")
        )
        engine.move_card(creature_haunter.object_id, "graveyard", log=False, semantic_events=False)
        engine.move_card(spell_haunter.object_id, "graveyard", log=False, semantic_events=False)
        engine.move_card(target.object_id, "battlefield", log=False, semantic_events=False)
        engine.move_card(non_creature.object_id, "battlefield", log=False, semantic_events=False)

        legal_targets = haunt_legal_target_ids(engine)
        self.assertIn(target.object_id, legal_targets)
        self.assertNotIn(non_creature.object_id, legal_targets)

        # Mismatched event kinds and non-creature targets fail closed with zero mutation.
        before = authoritative_state_hash(engine.state)
        self.assertIsNone(
            dispatch_haunt_event(
                engine,
                event_kind="spell_resolution_to_graveyard",
                source_object_id=creature_haunter.object_id,
                target_object_id=target.object_id,
            )
        )
        self.assertIsNone(
            dispatch_haunt_event(
                engine,
                event_kind="permanent_dies",
                source_object_id=creature_haunter.object_id,
                target_object_id=non_creature.object_id,
            )
        )
        self.assertIsNone(
            resolve_haunt_trigger(engine, creature_haunter.object_id, target.object_id, from_zone="hand")
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Permanent dies -> exiles haunting card and persists link annotation.
        link = dispatch_haunt_event(
            engine,
            event_kind="permanent_dies",
            source_object_id=creature_haunter.object_id,
            target_object_id=target.object_id,
        )
        self.assertIsNotNone(link)
        exiled = engine.state.cards[creature_haunter.object_id]
        self.assertEqual("exile", exiled.zone)
        self.assertIn(HAUNT_LINK_FIELD, exiled.annotations)
        self.assertEqual(link, current_haunt_link(engine.state, exiled))
        self.assertTrue(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, target.object_id))
        self.assertFalse(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, non_creature.object_id))

        # CR 702.55b: haunted link still refers to the targeted object after it ceases to be a creature.
        with patch.object(engine, "_effective_card_data", return_value={"type_line": "Artifact"}):
            self.assertIs(target, haunted_object(engine.state, link))
            self.assertTrue(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, target.object_id))
            self.assertIsNone(haunted_object(engine.state, link, host=engine, require_still_creature=True))

        # Spell resolution -> exiles spell haunting target creature.
        spell_link = dispatch_haunt_event(
            engine,
            event_kind="spell_resolution_to_graveyard",
            source_object_id=spell_haunter.object_id,
            target_object_id=target.object_id,
        )
        self.assertIsNotNone(spell_link)
        self.assertEqual("exile", engine.state.cards[spell_haunter.object_id].zone)

        # Leaving exile ends the haunt link (CR 702.55b/c).
        engine.move_card(exiled.object_id, "graveyard", log=False, semantic_events=False)
        self.assertIsNone(current_haunt_link(engine.state, engine.state.cards[exiled.object_id]))
        self.assertFalse(can_exiled_card_haunt_trigger(engine.state, exiled.object_id, target.object_id))


class B6w3AuraSwapDispatchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        fixture = aura_fixture.CreatedEntryAuraAttachmentTests
        fixture.setUpClass()
        cls.addClassCleanup(fixture.tearDownClass)
        cls.runtime = fixture()

    def test_aura_swap_dispatch_mana_payment_exchange_decline_and_foreign_owner(self):
        desc = build_aura_swap_activation_spec("Aura swap {2}{U}")
        self.assertIsNotNone(desc)
        self.assertEqual(AURA_SWAP_CAPABILITY, desc["capability_id"])
        self.assertEqual(AURA_SWAP_HANDLER_ID, desc["handler_id"])
        spec = parse_aura_swap_line("Aura swap {2}{U}")

        game, old, target = self.runtime.begin(7026511)
        old = game.state.cards[old.object_id]
        target = game.state.cards[target.object_id]
        new = self.runtime.add(game.engine, "Pacifism", zone="hand", ref="b6w3-swap-in")
        old_logical = old.logical_object_id
        new_logical = new.logical_object_id

        # Insufficient mana fails closed without touching mana or zones.
        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 1, "C": 1})
        self.assertFalse(can_pay_aura_swap_cost(game.engine, "A", spec))
        before = authoritative_state_hash(game.state)
        self.assertFalse(dispatch_aura_swap(game.engine, "A", old.object_id, new.object_id, spec=spec))
        self.assertEqual(before, authoritative_state_hash(game.state))

        # Sufficient mana pays cost, resolves via stack, and commits simultaneous exchange.
        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 1, "C": 2})
        self.assertTrue(can_pay_aura_swap_cost(game.engine, "A", spec))
        self.assertEqual((new.object_id,), aura_swap_candidate_ids(game.engine, "A", old.object_id))
        self.assertTrue(dispatch_aura_swap(game.engine, "A", old.object_id, new.object_id, spec=spec))
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(i.semantic_key == AURA_SWAP_HANDLER_ID for i in game.state.stack))
        self.assertEqual("hand", game.state.cards[old.object_id].zone)
        self.assertIsNone(game.state.cards[old.object_id].attached_to)
        self.assertNotEqual(old_logical, game.state.cards[old.object_id].logical_object_id)
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual(target.object_id, game.state.cards[new.object_id].attached_to)
        self.assertNotEqual(new_logical, game.state.cards[new.object_id].logical_object_id)
        self.assertEqual([new.object_id], game.state.cards[target.object_id].attachments)

        # Optional decline pays activation cost, resolves via stack, leaves zones intact.
        game.state.players["A"].mana_pool = normalize_mana_bundle({"U": 2, "C": 1})
        self.assertFalse(
            dispatch_aura_swap(game.engine, "A", new.object_id, old.object_id, spec=spec, accept=False)
        )
        self.assertEqual(0, sum(game.state.players["A"].mana_pool.values()))
        self.assertFalse(any(i.semantic_key == AURA_SWAP_HANDLER_ID for i in game.state.stack))
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual("hand", game.state.cards[old.object_id].zone)

        # CR 702.65b: controller who does not own the Aura activates & pays cost, but exchange has no effect.
        swapped = game.state.cards[new.object_id]
        game.state.players["A"].zones["battlefield"].remove(swapped.object_id)
        game.state.players["B"].zones["battlefield"].append(swapped.object_id)
        swapped.controller = "B"
        game.state.players["B"].mana_pool = normalize_mana_bundle({"U": 1, "C": 2})
        self.assertFalse(dispatch_aura_swap(game.engine, "B", new.object_id, old.object_id, spec=spec))
        self.assertEqual(0, sum(game.state.players["B"].mana_pool.values()))
        self.assertFalse(any(i.semantic_key == AURA_SWAP_HANDLER_ID for i in game.state.stack))
        self.assertEqual("battlefield", game.state.cards[new.object_id].zone)
        self.assertEqual("hand", game.state.cards[old.object_id].zone)


class B6w3TransfigureDispatchTests(unittest.TestCase):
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
        engine = session.engine
        engine.state.active_player = "A"
        engine.state.priority_player = "A"
        engine.state.phase = "precombat_main"
        engine.state.step = "main"
        engine.state.stack.clear()
        return engine

    def test_transfigure_dispatch_cost_sorcery_speed_search_shuffle_and_fail_to_find(self):
        desc = build_transfigure_activation_spec("Transfigure {1}{B}{B}")
        self.assertIsNotNone(desc)
        self.assertEqual(TRANSFIGURE_CAPABILITY, desc["capability_id"])
        self.assertTrue(desc["sorcery_speed_only"])
        spec = parse_transfigure_line("Transfigure {1}{B}{B}")

        engine = self._make_engine(7027111)
        creatures = [
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and "Creature" in (engine._effective_card_data(c).get("type_line") or "")
        ]
        by_mv: dict[int, list] = {}
        for c in creatures:
            mv = engine._effective_card_data(c).get("mana_value")
            if isinstance(mv, (int, float)) and float(mv).is_integer():
                by_mv.setdefault(int(mv), []).append(c)
        mv, pair = next((k, v) for k, v in by_mv.items() if len(v) >= 2)
        source, match_card = pair[0], pair[1]
        wrong_mv_card = next(
            c for c in engine.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and engine._effective_card_data(c).get("mana_value") != mv
        )
        engine.move_card(source.object_id, "battlefield", log=False, semantic_events=False)

        # Insufficient mana fails closed with unchanged state.
        engine.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2})
        self.assertFalse(can_pay_transfigure_cost(engine, "A", spec))
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            (False, None),
            dispatch_transfigure(engine, "A", source.object_id, match_card.object_id, spec=spec),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Wrong MV fails closed with unchanged state.
        engine.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2, "C": 1})
        self.assertTrue(can_pay_transfigure_cost(engine, "A", spec))
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            (False, None),
            dispatch_transfigure(engine, "A", source.object_id, wrong_mv_card.object_id, spec=spec),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))

        # Non-card object (token) cannot be returned as a transfigure candidate.
        token_match = engine.state.cards[match_card.object_id]
        with patch.object(type(token_match), "is_card_object", new=False):
            self.assertNotIn(match_card.object_id, transfigure_candidate_ids(engine, "A", mv))

        # Combat phase blocks activation with unchanged state.
        engine.state.phase = "combat"
        before = authoritative_state_hash(engine.state)
        self.assertEqual(
            (False, None),
            dispatch_transfigure(engine, "A", source.object_id, match_card.object_id, spec=spec),
        )
        self.assertEqual(before, authoritative_state_hash(engine.state))
        engine.state.phase = "precombat_main"

        # Valid activation pays mana, sacrifices source, enters same-MV creature, pops stack, shuffles.
        with patch.object(engine, "shuffle_library", wraps=engine.shuffle_library) as shuffle_spy:
            committed, entered = dispatch_transfigure(
                engine,
                "A",
                source.object_id,
                match_card.object_id,
                spec=spec,
            )
        self.assertTrue(committed)
        self.assertEqual(match_card.object_id, entered)
        self.assertEqual(0, sum(engine.state.players["A"].mana_pool.values()))
        self.assertEqual([], engine.state.stack)
        self.assertEqual("graveyard", source.zone)
        self.assertEqual("battlefield", match_card.zone)
        shuffle_spy.assert_called_once_with("A", reason="transfigure")

        # Fail-to-find still pays mana, sacrifices source, and shuffles library.
        engine2 = self._make_engine(7027112)
        src2 = next(
            c for c in engine2.state.cards.values()
            if c.owner == "A"
            and c.zone == "library"
            and "Creature" in (engine2._effective_card_data(c).get("type_line") or "")
        )
        engine2.move_card(src2.object_id, "battlefield", log=False, semantic_events=False)
        engine2.state.players["A"].mana_pool = normalize_mana_bundle({"B": 2, "C": 1})
        lib_len = len(engine2.state.players["A"].zones["library"])
        with patch.object(engine2, "shuffle_library", wraps=engine2.shuffle_library) as shuffle_spy2:
            committed2, entered2 = dispatch_transfigure(engine2, "A", src2.object_id, None, spec=spec)
        self.assertTrue(committed2)
        self.assertIsNone(entered2)
        self.assertEqual(0, sum(engine2.state.players["A"].mana_pool.values()))
        self.assertEqual("graveyard", src2.zone)
        self.assertEqual(lib_len, len(engine2.state.players["A"].zones["library"]))
        shuffle_spy2.assert_called_once_with("A", reason="transfigure")


if __name__ == "__main__":
    unittest.main()
