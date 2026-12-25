"""Focused behavioral witnesses (Worker B2) for CR 603 and CR 607 promotions.

Each test exercises production engine/runtime code with positive and contrary
assertions so promoted rules are backed by live-executed evidence.
"""

from __future__ import annotations

from types import SimpleNamespace
import unittest

from common import find_fixture_card, keep_all, load_assets, make_session
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.errors import GameRuleError
from quorune.linked_ability_exile_state import (
    current_linked_ability_exile,
    record_linked_ability_exile,
    return_linked_ability_exile,
)
from quorune.linked_exile_return_model import ExiledObjectIdentity
from quorune.model import CardInstance
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import load_default_capability_registry
from quorune.replacement.ordering import ReplacementChoiceRequired, replacement_choice_payload
from quorune.rules.enchanted_departure_events import (
    ENCHANTED_DEPARTURE_EVENT,
    enchanted_departure_context,
    enchanted_departure_observer_context,
)
from quorune.rules.enchanted_departure_return import (
    ENCHANTED_DEPARTURE_ARRIVALS,
    ENCHANTED_DEPARTURE_OBSERVER,
    ENCHANTED_DEPARTURE_RETURN_CAPABILITY,
    ENCHANTED_DEPARTURE_SCOPE,
)
from quorune.semantics import SemanticProgram
from quorune.zone_trigger_events import ZoneChangeOccurrence
from native_database_fixture import native_database_teardown
from card_setup_support import make_default_test_session


def _move_with_chosen_name(test: unittest.TestCase, engine, card, name: str):
    with test.assertRaises(ReplacementChoiceRequired) as suspended:
        engine.move_card(card.object_id, "battlefield", controller=card.controller, log=False)
    choice = suspended.exception
    effect_id, = replacement_choice_payload(choice.pending, choice.effects)["card_name_choices"]
    return engine.move_card(
        card.object_id,
        "battlefield",
        controller=card.controller,
        log=False,
        replacement_selections=({"effect_id": effect_id, "card_name": name},),
    )


class B2CR603TriggerRuleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int):
        session = make_default_test_session(
            self,
            make_session_fn=make_session,
            players=2,
            seed=seed,
            keep_all_fn=keep_all,
        )
        engine = session.engine
        engine.state.priority_player = "A"
        engine.state.stack.clear()
        return engine

    def test_b2_603_2a_activation_prohibition_blocks_activated_but_not_triggered_ability(self) -> None:
        engine = self.make_engine(603201)
        needle = find_fixture_card(engine, "A", "Pithing Needle")
        top = find_fixture_card(engine, "A", "Sensei's Divining Top")
        _move_with_chosen_name(self, engine, needle, top.printed_name)
        engine.move_card(top.object_id, "battlefield", controller="A", log=False)

        # Contrary check: Pithing Needle suppresses Top's activated abilities.
        hints = engine._priority_action_hints("A")
        self.assertFalse(any(ability.get("s") == top.ref for ability in hints["abilities"]))

        # Positive check: even while controller B holds priority (not A) and Top's
        # activated abilities are prohibited, Top's triggered ability still triggers.
        engine.state.priority_player = "B"
        engine.semantics.put(
            SemanticProgram(
                key=f"{top.oracle_id}:b2:603.2a",
                label="B2 603.2a test trigger",
                oracle_id=top.oracle_id,
                ability_id="b2:603.2a",
                active_zone="battlefield",
                event="test.b2-603-2a",
                effects=[],
            )
        )
        refs = engine._dispatch_semantic_event("test.b2-603-2a", {}, sources=[top])
        self.assertEqual(1, len(refs))
        self.assertFalse(engine._stabilize())
        self.assertEqual("B2 603.2a test trigger", engine.state.stack[-1].label)
        self.assertEqual("A", engine.state.stack[-1].controller)

    def test_b2_603_6a_etb_checks_both_newcomer_and_existing_permanents_not_off_battlefield(self) -> None:
        engine = self.make_engine(603601)
        existing = find_fixture_card(engine, "A", "Sensei's Divining Top")
        newcomer = find_fixture_card(engine, "A", "Sol Ring")
        off_board = find_fixture_card(engine, "A", "Pithing Needle")
        engine.move_card(existing.object_id, "battlefield", controller="A", log=False)
        engine.move_card(off_board.object_id, "graveyard", controller="A", log=False)

        for card, label, is_self in (
            (existing, "B2 existing observer", False),
            (newcomer, "B2 newcomer self", True),
            (off_board, "B2 off-board must not fire", False),
        ):
            engine.semantics.put(
                SemanticProgram(
                    key=f"{card.oracle_id}:b2:603.6a:{label}",
                    label=label,
                    oracle_id=card.oracle_id,
                    ability_id=f"b2:603.6a:{label}",
                    active_zone="battlefield",
                    event="permanent.enter.self" if is_self else "permanent.enter",
                    effects=[],
                )
            )

        engine.move_card(newcomer.object_id, "battlefield", controller="A", semantic_events=True)
        # Both triggers belong to A, so _stabilize() pauses to ask A for trigger ordering.
        self.assertTrue(engine._stabilize())
        batch, = engine.state.pending_trigger_batches
        labels = {item.label for group in batch.groups for item in group.items}
        self.assertIn("B2 existing observer", labels)
        self.assertIn("B2 newcomer self", labels)
        self.assertNotIn("B2 off-board must not fire", labels)

    def test_b2_603_6d_enters_tapped_is_static_entry_not_triggered_ability(self) -> None:
        engine = self.make_engine(603604)
        ring = find_fixture_card(engine, "A", "Sol Ring")
        rec = self.db.lookup("Sky Diamond")
        ir = compile_oracle_card(rec, capability_registry=load_default_capability_registry())
        entry_node = next(n for n in ir.faces[0].nodes if n.template_id == "zone-entry-state-self-tapped-v1")
        self.assertTrue(entry_node.lowerable)
        self.assertNotIn("trigger", entry_node.kind.lower())
        # Confirm no triggered-ability node is emitted for the enters-tapped text.
        self.assertFalse(any(n.kind == "triggered_ability" for n in ir.faces[0].nodes))

        # Contrary: Sol Ring has no enters-tapped static ability and enters untapped with zero triggers.
        engine.state.pending_trigger_batches.clear()
        engine.state.stack.clear()
        engine.move_card(ring.object_id, "battlefield", controller="A", tapped=False, semantic_events=True)
        self.assertFalse(ring.tapped)
        self.assertEqual([], list(engine.state.pending_trigger_batches))
        self.assertEqual([], list(engine.state.stack))

    def test_b2_603_6e_enchanted_departure_captures_new_object_and_aura_observer(self) -> None:
        aura = CardInstance("aura-1", "AU1", "o-aura", "Test Aura", "A", "A", "battlefield", attached_to="perm-1")
        perm = CardInstance("perm-1", "PM1", "o-perm", "Test Creature", "A", "A", "graveyard", zone_change_counter=2)
        occurrence = ZoneChangeOccurrence(
            object_id=perm.object_id,
            card_ref=perm.ref,
            owner="A",
            origin="battlefield",
            destination="graveyard",
            previous_controller="A",
            current_controller="A",
            previous_logical_object_id="perm-1@1",
            current_logical_object_id=perm.logical_object_id,
            zone_change_counter=perm.zone_change_counter,
            token=False,
            card_object=True,
            previous_characteristics={"types": ["creature"]},
            current_characteristics={"types": ["creature"]},
            previous_attachments=(aura.ref,),
            previous_attached_to=None,
            tapped=False,
            cause="destroy",
        )
        program = SimpleNamespace(capability_dependencies=(ENCHANTED_DEPARTURE_RETURN_CAPABILITY,))
        host = SimpleNamespace(semantics=SimpleNamespace(
            programs_for_event=lambda _event: (program,),
        ))
        base_context = {
            "card": perm.ref,
            "card_object_identity": "perm-1@1",
            "attachments": [aura.ref],
            "types": ["creature"],
            "to": "graveyard",
        }
        enriched = enchanted_departure_context(host, base_context, occurrence, (occurrence,))
        self.assertEqual(
            [{"object_id": "perm-1", "reference": "PM1", "zone_change_counter": 2, "owner": "A", "zone": "graveyard"}],
            enriched[ENCHANTED_DEPARTURE_ARRIVALS],
        )
        self.assertEqual("perm-1@1", enriched[ENCHANTED_DEPARTURE_SCOPE]["previous_logical_object_id"])

        observer_ctx = enchanted_departure_observer_context(aura, program, ENCHANTED_DEPARTURE_EVENT, enriched)
        self.assertEqual(
            {"object_id": "aura-1", "logical_object_id": aura.logical_object_id, "reference": "AU1", "controller": "A"},
            observer_ctx[ENCHANTED_DEPARTURE_OBSERVER],
        )

        # Contrary: an unrelated Aura that was NOT attached to the departing permanent fails closed.
        other_aura = CardInstance("aura-2", "AU2", "o-aura", "Other Aura", "A", "A", "battlefield", attached_to="other")
        with self.assertRaises(ValueError):
            enchanted_departure_observer_context(other_aura, program, ENCHANTED_DEPARTURE_EVENT, enriched)


class B2CR607LinkedAbilityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def test_b2_607_2d_independent_chosen_name_sources_stay_isolated(self) -> None:
        session = make_session(self.db, self.mishra, self.zimone, players=2, seed=607204)
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = "A"

        needle_a = find_fixture_card(engine, "A", "Pithing Needle")
        needle_b = CardInstance(
            object_id="b2-needle-b",
            ref="B2NB",
            oracle_id=needle_a.oracle_id,
            printed_name=needle_a.printed_name,
            owner="B",
            controller="B",
            zone="hand",
        )
        engine.state.cards[needle_b.object_id] = needle_b
        engine.state.players["B"].zones["hand"].append(needle_b.object_id)
        top = find_fixture_card(engine, "A", "Sensei's Divining Top")
        _move_with_chosen_name(self, engine, needle_a, top.printed_name)
        _move_with_chosen_name(self, engine, needle_b, "Sol Ring")
        engine.move_card(top.object_id, "battlefield", controller="A", log=False)

        # needle_a suppresses Top; clearing needle_b's choice does not affect needle_a.
        self.assertEqual("Sol Ring", needle_b.annotations.pop("chosen_name"))
        hints_suppressed = engine._priority_action_hints("A")
        self.assertFalse(any(ability.get("s") == top.ref for ability in hints_suppressed["abilities"]))

        # Clearing needle_a's choice leaves its linked consumer undefined (no effect),
        # even though needle_b previously existed.
        needle_a.annotations.pop("chosen_name")
        hints_restored = engine._priority_action_hints("A")
        self.assertTrue(any(ability.get("s") == top.ref for ability in hints_restored["abilities"]))

    def test_b2_607_3_multi_exile_linked_set_tracks_every_current_member_and_ignores_stale_or_foreign(self) -> None:
        from unittest.mock import patch

        source = CardInstance("src", "S1", "o-src", "Source", "A", "A", "battlefield")
        c1 = CardInstance("e1", "E1", "o-e1", "Exiled One", "B", "B", "exile")
        c2 = CardInstance("e2", "E2", "o-e2", "Exiled Two", "C", "C", "exile")
        c3 = CardInstance("e3", "E3", "o-e3", "Foreign Exile", "B", "B", "exile")
        cards = {c.object_id: c for c in (source, c1, c2, c3)}
        host = SimpleNamespace(state=SimpleNamespace(cards=cards))
        origin = ContinuousObjectIdentity(source.object_id, source.logical_object_id)

        id1 = ExiledObjectIdentity(c1.object_id, c1.ref, c1.logical_object_id)
        id2 = ExiledObjectIdentity(c2.object_id, c2.ref, c2.logical_object_id)
        id3 = ExiledObjectIdentity(c3.object_id, c3.ref, c3.logical_object_id)

        record_linked_ability_exile(host, source=origin, ability_pair="pair_main", objects=(id1,))
        record_linked_ability_exile(host, source=origin, ability_pair="pair_main", objects=(id2,))
        record_linked_ability_exile(host, source=origin, ability_pair="pair_other", objects=(id3,))

        # Positive: singular/linked pair refers to both current members in stable order,
        # never to c3 from pair_other.
        self.assertEqual((id1, id2), current_linked_ability_exile(host, source=origin, ability_pair="pair_main"))
        self.assertEqual((id3,), current_linked_ability_exile(host, source=origin, ability_pair="pair_other"))

        # Return respects owner APNAP ordering across multiple exiled cards.
        with patch("quorune.linked_ability_exile_state.return_linked_exiled_objects") as returned:
            return_linked_ability_exile(
                host, source=origin, ability_pair="pair_main", actor="A",
                reason="return all linked", owner_order=("A", "C", "B"),
            )
            payload_objs = returned.call_args.args[1]["objects"]
            self.assertEqual([id2.to_dict(), id1.to_dict()], payload_objs)

        # Contrary: if c1 leaves and re-enters exile (new zone_change_counter), only c2 remains linked.
        c1.zone_change_counter += 2
        self.assertEqual((id2,), current_linked_ability_exile(host, source=origin, ability_pair="pair_main"))

        # Rejects recording a malformed/non-exiled card.
        c_hand = CardInstance("h1", "H1", "o-h1", "Hand Card", "B", "B", "hand")
        cards[c_hand.object_id] = c_hand
        with self.assertRaises(GameRuleError):
            record_linked_ability_exile(
                host, source=origin, ability_pair="pair_main",
                objects=(ExiledObjectIdentity(c_hand.object_id, c_hand.ref, c_hand.logical_object_id),),
            )


if __name__ == "__main__":
    unittest.main()
