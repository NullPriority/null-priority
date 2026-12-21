"""Focused tests for Possibility Storm (#149) and Memory Vampire (#41).

Uses real engine sessions via InheritedNativeFixture, real ZoneTransitionOwner moves,
real linked exile annotations, and real CR 701.59 collect evidence 9 payments.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
import unittest

from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.errors import GameRuleError
from quorune.model import CardInstance, StackItem
from quorune.rules.memory_vampire import (
    MEMORY_VAMPIRE_EVIDENCE_AMOUNT,
    MEMORY_VAMPIRE_MARKER_FIELD,
    MEMORY_VAMPIRE_OPERATION,
    MEMORY_VAMPIRE_OPTION_FIELD,
    MEMORY_VAMPIRE_ORACLE_ID,
    MemoryVampireTriggerBinding,
    build_memory_vampire_reflexive_offer,
    collect_memory_vampire_combat_triggers,
    is_memory_vampire_nonland_card,
    mark_memory_vampire_free_cast,
    offer_memory_vampire_evidence,
    resolve_memory_vampire_evidence_step,
    resolve_memory_vampire_mill,
    resolve_memory_vampire_reflexive_cast,
)
from quorune.rules.possibility_storm import (
    POSSIBILITY_STORM_ABILITY_PAIR,
    POSSIBILITY_STORM_OPERATION,
    POSSIBILITY_STORM_ORACLE_ID,
    PossibilityStormTriggerBinding,
    build_possibility_storm_free_cast_offer,
    collect_possibility_storm_triggers,
    extract_possibility_storm_card_types,
    resolve_possibility_storm_choice_response,
    resolve_possibility_storm_trigger,
    shares_possibility_storm_card_type,
)
from common import resolve_pinned_card_db

PINNED_DB = resolve_pinned_card_db()


def _install_pinned_db_lookup(engine, db: CardDatabase) -> None:
    orig_db = engine.card_db
    orig_record = engine.card_record

    def _by_oracle_id(oracle_id: str):
        try:
            return orig_db.by_oracle_id(oracle_id)
        except KeyError:
            return db.by_oracle_id(oracle_id)

    def _require_oracle_id(oracle_id: str):
        try:
            return orig_db.require_oracle_id(oracle_id)
        except KeyError:
            return db.require_oracle_id(oracle_id)

    def _record(card):
        try:
            return orig_record(card)
        except KeyError:
            return db.by_oracle_id(card.oracle_id)

    class _CompositeCardDb:
        def __getattr__(self, name: str):
            return getattr(orig_db, name)

        by_oracle_id = staticmethod(_by_oracle_id)
        require_oracle_id = staticmethod(_require_oracle_id)

    engine.card_db = _CompositeCardDb()
    engine.card_record = _record


def _add_from_pinned_db(engine, db: CardDatabase, name: str, *, zone: str = "battlefield", seat: str = "A") -> CardInstance:
    row = db.lookup(name)
    oid = f"obj-{len(engine.state.cards) + 1}-{seat}"
    ref = f"ref-{oid}"
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=row.oracle_id,
        printed_name=row.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        known_to=list(engine.seats) if zone == "battlefield" else [seat],
        revealed_to=list(engine.seats) if zone == "battlefield" else [seat],
    )
    engine.state.cards[oid] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(oid)
    return card


def _push_stack_spell(engine, card, *, seat: str = "A", origin: str = "hand") -> StackItem:
    item = StackItem(
        stack_id=f"stk-{card.object_id}",
        ref=f"sref-{card.object_id}",
        kind="spell",
        controller=seat,
        label=engine.card_record(card).name,
        card_object_id=card.object_id,
        context={"cast_origin": origin},
    )
    engine.state.stack.append(item)
    return item


class PossibilityStormSliceTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        self.pinned_db = CardDatabase(PINNED_DB)
        self.game = self.session(149001)
        self.engine = self.game.engine
        _install_pinned_db_lookup(self.engine, self.pinned_db)
        self.storm = _add_from_pinned_db(self.engine, self.pinned_db, "Possibility Storm", zone="battlefield", seat="A")
        self.assertEqual(self.storm.oracle_id, POSSIBILITY_STORM_ORACLE_ID)

    def _add(self, name: str, *, zone: str = "battlefield", seat: str = "A") -> CardInstance:
        return _add_from_pinned_db(self.engine, self.pinned_db, name, zone=zone, seat=seat)

    def _hand_cast_event(self, card, item, *, seat: str = "A", origin: str = "hand"):
        record = self.engine.card_record(card)
        return SimpleNamespace(
            origin=origin,
            actor=seat,
            stack_id=item.stack_id,
            card_object_id=card.object_id,
            card_ref=card.ref,
            object_incarnation=card.logical_object_id,
            types=tuple(extract_possibility_storm_card_types(record.type_line)),
        )

    def test_p1_21_possibility_storm_triggers_only_from_hand(self):
        bolt_hand = self._add("Lightning Bolt", zone="stack", seat="A")
        item_hand = _push_stack_spell(self.engine, bolt_hand, seat="A", origin="hand")
        hand_triggers = collect_possibility_storm_triggers(
            self.engine,
            self._hand_cast_event(bolt_hand, item_hand, seat="A", origin="hand"),
        )
        self.assertEqual(len(hand_triggers), 1)
        self.assertEqual(hand_triggers[0]["kind"], "possibility_storm")
        self.assertEqual(hand_triggers[0]["controller"], "A")

        for non_hand in ("exile", "graveyard", "library", "command"):
            self.assertEqual(
                collect_possibility_storm_triggers(
                    self.engine,
                    self._hand_cast_event(bolt_hand, item_hand, seat="A", origin=non_hand),
                ),
                [],
            )

    def test_p1_21_possibility_storm_exiles_until_shared_type_and_bottoms_rest(self):
        # Put spell on stack.
        cast_card = self._add("Grizzly Bears", zone="stack", seat="A")
        item = _push_stack_spell(self.engine, cast_card, seat="A", origin="hand")
        # Library top is last element: Mountain (miss), Lightning Bolt (miss), Hill Giant (hit), Forest (stays).
        stay_bottom = self._add("Forest", zone="library", seat="A")
        hit_creature = self._add("Hill Giant", zone="library", seat="A")
        miss_instant = self._add("Lightning Bolt", zone="library", seat="A")
        miss_land = self._add("Mountain", zone="library", seat="A")
        lib = self.engine.state.players["A"].zones["library"]
        lib[:] = [stay_bottom.object_id, hit_creature.object_id, miss_instant.object_id, miss_land.object_id]

        triggers = collect_possibility_storm_triggers(
            self.engine,
            self._hand_cast_event(cast_card, item, seat="A", origin="hand"),
        )
        binding = PossibilityStormTriggerBinding.from_dict(triggers[0]["binding"])
        result = resolve_possibility_storm_trigger(
            self.engine,
            binding,
            choose_cast=True,
            rng_seed=42,
        )

        self.assertTrue(result.spell_exiled)
        self.assertIsNotNone(result.cast_descriptor)
        self.assertEqual(result.cast_descriptor.origin, "exile")
        self.assertTrue(result.cast_descriptor.without_paying_mana_cost)
        self.assertFalse(result.cast_descriptor.triggers_possibility_storm)
        # Matched creature stayed in exile ready to cast; original spell + 2 misses went to bottom (3 cards).
        self.assertEqual(hit_creature.zone, "exile")
        self.assertEqual(len(result.returned_to_bottom_refs), 3)
        self.assertEqual(set(result.returned_to_bottom_refs), {cast_card.ref, miss_land.ref, miss_instant.ref})
        # Untouched Forest remained on top of library (last index).
        self.assertEqual(lib[-1], stay_bottom.object_id)

    def test_p1_21_possibility_storm_decline_bottoms_all_including_match(self):
        cast_card = self._add("Grizzly Bears", zone="stack", seat="A")
        item = _push_stack_spell(self.engine, cast_card, seat="A", origin="hand")
        hit_creature = self._add("Hill Giant", zone="library", seat="A")
        miss_land = self._add("Mountain", zone="library", seat="A")
        lib = self.engine.state.players["A"].zones["library"]
        lib[:] = [hit_creature.object_id, miss_land.object_id]

        triggers = collect_possibility_storm_triggers(
            self.engine,
            self._hand_cast_event(cast_card, item, seat="A", origin="hand"),
        )
        binding = PossibilityStormTriggerBinding.from_dict(triggers[0]["binding"])
        result = resolve_possibility_storm_trigger(
            self.engine,
            binding,
            choose_cast=False,
            rng_seed="deterministic-seed",
        )
        self.assertIsNone(result.cast_descriptor)
        self.assertEqual(len(result.returned_to_bottom_refs), 3)
        self.assertEqual(
            set(result.returned_to_bottom_refs),
            {cast_card.ref, hit_creature.ref, miss_land.ref},
        )
        self.assertEqual(len(lib), 3)

    def test_p1_21_possibility_storm_deterministic_shuffle_seed(self):
        def _run(seed):
            game = self.session(149010)
            engine = game.engine
            _install_pinned_db_lookup(engine, self.pinned_db)
            _add_from_pinned_db(engine, self.pinned_db, "Possibility Storm", zone="battlefield", seat="A")
            cast_card = _add_from_pinned_db(engine, self.pinned_db, "Grizzly Bears", zone="stack", seat="A")
            item = _push_stack_spell(engine, cast_card, seat="A", origin="hand")
            c1 = _add_from_pinned_db(engine, self.pinned_db, "Mountain", zone="library", seat="A")
            c2 = _add_from_pinned_db(engine, self.pinned_db, "Forest", zone="library", seat="A")
            c3 = _add_from_pinned_db(engine, self.pinned_db, "Lightning Bolt", zone="library", seat="A")
            c4 = _add_from_pinned_db(engine, self.pinned_db, "Hill Giant", zone="library", seat="A")
            engine.state.players["A"].zones["library"][:] = [
                c4.object_id,
                c3.object_id,
                c2.object_id,
                c1.object_id,
            ]
            ev = SimpleNamespace(
                origin="hand",
                actor="A",
                stack_id=item.stack_id,
                card_object_id=cast_card.object_id,
                card_ref=cast_card.ref,
                object_incarnation=cast_card.logical_object_id,
                types=("creature",),
            )
            binding = PossibilityStormTriggerBinding.from_dict(
                collect_possibility_storm_triggers(engine, ev)[0]["binding"]
            )
            res = resolve_possibility_storm_trigger(engine, binding, choose_cast=False, rng_seed=seed)
            return res.returned_to_bottom_refs

        self.assertEqual(_run(999), _run(999))

    def test_p1_21_possibility_storm_spell_left_stack_does_nothing(self):
        cast_card = self._add("Grizzly Bears", zone="stack", seat="A")
        item = _push_stack_spell(self.engine, cast_card, seat="A", origin="hand")
        top_card = self._add("Hill Giant", zone="library", seat="A")
        self.engine.state.players["A"].zones["library"][:] = [top_card.object_id]

        binding = PossibilityStormTriggerBinding.from_dict(
            collect_possibility_storm_triggers(
                self.engine,
                self._hand_cast_event(cast_card, item, seat="A", origin="hand"),
            )[0]["binding"]
        )
        # Simulate spell countered / exiled by another Possibility Storm before resolving.
        self.engine.state.stack.remove(item)
        result = resolve_possibility_storm_trigger(self.engine, binding, choose_cast=True, rng_seed=1)
        self.assertFalse(result.spell_exiled)
        # The first instruction does nothing to an absent spell. The remaining
        # instructions still use its recorded types (the second Storm ruling).
        self.assertEqual("stack", cast_card.zone)
        self.assertEqual(result.matched_card_ref, top_card.ref)
        self.assertIsNotNone(result.cast_descriptor)
        self.assertEqual(result.returned_to_bottom_refs, ())
        self.assertEqual(top_card.zone, "exile")

    def test_p1_21_possibility_storm_privacy_and_actor_validation(self):
        cast_card = self._add("Grizzly Bears", zone="stack", seat="A")
        item = _push_stack_spell(self.engine, cast_card, seat="A", origin="hand")
        matched = self._add("Hill Giant", zone="exile", seat="A")
        binding = PossibilityStormTriggerBinding.from_dict(
            collect_possibility_storm_triggers(
                self.engine,
                self._hand_cast_event(cast_card, item, seat="A", origin="hand"),
            )[0]["binding"]
        )
        from quorune.linked_ability_exile_state import record_linked_ability_exile
        from quorune.linked_exile_return_model import ExiledObjectIdentity

        record_linked_ability_exile(
            self.engine,
            source=binding.source.identity(),
            ability_pair=POSSIBILITY_STORM_ABILITY_PAIR,
            objects=(ExiledObjectIdentity(matched.object_id, matched.ref, matched.logical_object_id),),
        )
        offer = build_possibility_storm_free_cast_offer(self.engine, binding, matched, (matched.ref,))
        self.assertIsNotNone(offer)
        self.assertEqual(offer.choice_view("A")["candidate_ref"], matched.ref)
        self.assertEqual(offer.choice_view("B"), {})
        with self.assertRaises(GameRuleError):
            resolve_possibility_storm_choice_response(offer, actor="B", action="cast")
        with self.assertRaises(GameRuleError):
            resolve_possibility_storm_choice_response(offer, actor="A", action="explode")
        self.assertIsNone(resolve_possibility_storm_choice_response(offer, actor="A", action="decline"))
        desc = resolve_possibility_storm_choice_response(offer, actor="A", action="cast")
        self.assertEqual(desc.to_option_payload()["operation"], POSSIBILITY_STORM_OPERATION)
        self.assertTrue(shares_possibility_storm_card_type("Legendary Artifact Creature — Golem", "Enchantment Artifact"))
        self.assertFalse(shares_possibility_storm_card_type("Instant", "Sorcery"))


class MemoryVampireSliceTests(InheritedNativeFixture, unittest.TestCase):
    def setUp(self):
        self.pinned_db = CardDatabase(PINNED_DB)
        self.game = self.session(41001)
        self.engine = self.game.engine
        _install_pinned_db_lookup(self.engine, self.pinned_db)
        self.vampire = _add_from_pinned_db(self.engine, self.pinned_db, "Memory Vampire", zone="battlefield", seat="A")
        self.assertEqual(self.vampire.oracle_id, MEMORY_VAMPIRE_ORACLE_ID)

    def _add(self, name: str, *, zone: str = "battlefield", seat: str = "A") -> CardInstance:
        return _add_from_pinned_db(self.engine, self.pinned_db, name, zone=zone, seat=seat)

    def _combat_event(self, *, amount: int = 4, target_player: str = "B", is_combat: bool = True):
        return SimpleNamespace(
            is_combat_damage=is_combat,
            amount=amount,
            target_player=target_player,
            source_object_id=self.vampire.object_id,
        )

    def test_p1_21_memory_vampire_triggers_only_on_positive_combat_damage(self):
        triggers = collect_memory_vampire_combat_triggers(
            self.engine,
            self._combat_event(amount=4, target_player="B", is_combat=True),
        )
        self.assertEqual(len(triggers), 1)
        self.assertEqual(triggers[0]["kind"], "memory_vampire")
        binding = MemoryVampireTriggerBinding.from_dict(triggers[0]["binding"])
        self.assertEqual(binding.damage_amount, 4)
        self.assertEqual(binding.defending_player, "B")

        self.assertEqual(
            collect_memory_vampire_combat_triggers(
                self.engine,
                self._combat_event(amount=4, target_player="B", is_combat=False),
            ),
            [],
        )
        self.assertEqual(
            collect_memory_vampire_combat_triggers(
                self.engine,
                self._combat_event(amount=0, target_player="B", is_combat=True),
            ),
            [],
        )

    def test_p1_21_memory_vampire_mill_any_number_and_short_library(self):
        b1 = self._add("Mountain", zone="library", seat="B")
        b2 = self._add("Forest", zone="library", seat="B")
        self.engine.state.players["B"].zones["library"][:] = [b1.object_id, b2.object_id]
        binding = MemoryVampireTriggerBinding.from_dict(
            collect_memory_vampire_combat_triggers(self.engine, self._combat_event(amount=4, target_player="B"))[0]["binding"]
        )
        # Zero targets is legal ("any number of target players").
        zero_res = resolve_memory_vampire_mill(self.engine, binding, ())
        self.assertEqual(zero_res.milled_by_player, {})
        self.assertEqual(b1.zone, "library")

        # Duplicate target player rejected.
        with self.assertRaises(GameRuleError):
            resolve_memory_vampire_mill(self.engine, binding, ("B", "B"))

        # Milling 4 from a 2-card library mills 2 cleanly.
        mill_res = resolve_memory_vampire_mill(self.engine, binding, ("B",))
        self.assertEqual(len(mill_res.milled_by_player["B"]), 2)
        self.assertEqual(b1.zone, "graveyard")
        self.assertEqual(b2.zone, "graveyard")

    def test_p1_21_memory_vampire_collect_evidence_9_and_reflexive_free_cast(self):
        # Put 9 MV worth of cards in controller A's graveyard: Shivan Dragon (6) + Hill Giant (4) = 10 >= 9.
        ev_a1 = self._add("Shivan Dragon", zone="graveyard", seat="A")
        ev_a2 = self._add("Hill Giant", zone="graveyard", seat="A")
        # Defending player B graveyard has a land (illegal) and a nonland spell (legal).
        def_land = self._add("Mountain", zone="graveyard", seat="B")
        def_spell = self._add("Lightning Bolt", zone="graveyard", seat="B")

        binding = MemoryVampireTriggerBinding.from_dict(
            collect_memory_vampire_combat_triggers(self.engine, self._combat_event(amount=4, target_player="B"))[0]["binding"]
        )
        ev_offer = offer_memory_vampire_evidence(self.engine, binding)
        self.assertIsNotNone(ev_offer)
        self.assertEqual(ev_offer.cost.minimum, MEMORY_VAMPIRE_EVIDENCE_AMOUNT)
        self.assertEqual(MEMORY_VAMPIRE_EVIDENCE_AMOUNT, 9)
        self.assertEqual(ev_offer.choice_view("B") if hasattr(ev_offer, "choice_view") else ev_offer.choice_schema("B"), {})

        # Declining evidence produces no reflexive trigger and exiles nothing.
        declined = resolve_memory_vampire_evidence_step(self.engine, binding, selected_evidence_refs=None)
        self.assertFalse(declined.evidence_collected)
        self.assertIsNone(declined.reflexive_offer)
        self.assertEqual(ev_a1.zone, "graveyard")

        # Collecting evidence 9 (10 MV) exiles both cards and yields reflexive offer with only nonland target.
        paid = resolve_memory_vampire_evidence_step(
            self.engine,
            binding,
            selected_evidence_refs=(ev_a1.ref, ev_a2.ref),
        )
        self.assertTrue(paid.evidence_collected)
        self.assertEqual(ev_a1.zone, "exile")
        self.assertEqual(ev_a2.zone, "exile")
        self.assertIsNotNone(paid.reflexive_offer)
        self.assertEqual(paid.reflexive_offer.legal_refs, (def_spell.ref,))
        self.assertNotIn(def_land.ref, paid.reflexive_offer.legal_refs)
        # Privacy: opponent sees empty view.
        self.assertEqual(paid.reflexive_offer.choice_view("B"), {})
        self.assertEqual(paid.reflexive_offer.choice_view("A")["legal_refs"], [def_spell.ref])

        # Land target and wrong actor fail closed.
        with self.assertRaises(GameRuleError):
            resolve_memory_vampire_reflexive_cast(
                self.engine,
                paid.reflexive_offer,
                actor="B",
                action="cast",
                target_ref=def_spell.ref,
            )
        with self.assertRaises(GameRuleError):
            resolve_memory_vampire_reflexive_cast(
                self.engine,
                paid.reflexive_offer,
                actor="A",
                action="cast",
                target_ref=def_land.ref,
            )

        descriptor = resolve_memory_vampire_reflexive_cast(
            self.engine,
            paid.reflexive_offer,
            actor="A",
            action="cast",
            target_ref=def_spell.ref,
        )
        self.assertIsNotNone(descriptor)
        self.assertEqual(descriptor.origin, "graveyard")
        self.assertTrue(descriptor.without_paying_mana_cost)
        self.assertEqual(descriptor.evidence_paid, 9)

        # Hook target validates and marks card annotation cleanly.
        proposal = SimpleNamespace(origin="graveyard")
        marked = mark_memory_vampire_free_cast(
            def_spell,
            proposal,
            {MEMORY_VAMPIRE_OPTION_FIELD: descriptor.to_option_payload()},
        )
        self.assertTrue(marked)
        self.assertEqual(def_spell.annotations[MEMORY_VAMPIRE_MARKER_FIELD]["evidence_paid"], 9)

    def test_p1_21_memory_vampire_insufficient_evidence_blocks_offer(self):
        # Only 2 MV in graveyard (< 9).
        self._add("Grizzly Bears", zone="graveyard", seat="A")
        def_spell = self._add("Lightning Bolt", zone="graveyard", seat="B")
        binding = MemoryVampireTriggerBinding.from_dict(
            collect_memory_vampire_combat_triggers(self.engine, self._combat_event(amount=4, target_player="B"))[0]["binding"]
        )
        self.assertIsNone(offer_memory_vampire_evidence(self.engine, binding))
        self.assertTrue(is_memory_vampire_nonland_card(self.engine, def_spell))
        self.assertEqual(
            build_memory_vampire_reflexive_offer(self.engine, binding).legal_refs,
            (def_spell.ref,),
        )
        with self.assertRaises(GameRuleError):
            resolve_memory_vampire_evidence_step(
                self.engine,
                binding,
                selected_evidence_refs=(),
            )
