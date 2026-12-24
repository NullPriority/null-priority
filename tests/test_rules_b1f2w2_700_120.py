from __future__ import annotations

import copy
import unittest

from common import keep_all, load_assets, make_session
from quorune.damage import damage_proposal, resolve_damage_batch
from quorune.damage_source import DamageError
from quorune.model import DelayedTrigger, GameState, StackItem
from quorune.record import authoritative_state_hash
from quorune.rules.damage_snapshots import recipient_snapshot, source_snapshot
from quorune.rules.stack_damage_sources import (
    SOURCE_DAMAGE_CONTEXT,
    pin_stack_damage_departures,
)
from quorune.trigger_batches import (
    PendingTriggerBatch,
    TriggerControllerGroup,
    TriggerOccurrence,
)
from quorune.zone_transitions import ZoneTransitionOwner
from native_database_fixture import native_database_teardown


class B1f2w2Rules120Tests(unittest.TestCase):
    """Live conformance tests for CR 120.1, 120.2, and 120.2b."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.db, cls.mishra, cls.zimone = load_assets()

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def make_engine(self, seed: int, *, players: int = 2):
        session = make_session(
            self.db,
            self.mishra,
            self.zimone,
            players=players,
            seed=seed,
        )
        keep_all(session)
        engine = session.engine
        engine.permissions.invalidate_current()
        engine.state.pending_decision = None
        engine.state.priority_player = None
        return session, engine

    def card_by_ref(self, engine, ref: str):
        return next(card for card in engine.state.cards.values() if card.ref == ref)

    def put_battlefield_creature(self, engine, owner: str, *, ref: str):
        for card in engine.state.cards.values():
            if (
                card.owner == owner
                and not card.is_commander
                and card.zone != "battlefield"
                and "creature" in str(engine._effective_card_data(card).get("type_line") or "").casefold()
            ):
                engine._remove_from_zone(card)
                engine._reset_zone_change(card, "battlefield")
                card.zone = "battlefield"
                card.controller = owner
                card.ref = ref
                card.known_to = list(engine.seats)
                card.revealed_to = list(engine.seats)
                engine.state.players[owner].zones["battlefield"].append(card.object_id)
                return card
        raise AssertionError(f"No creature found for seat {owner}")

    def test_b1f2w2_120_1_all_recipient_kinds_and_replay(self) -> None:
        session, engine = self.make_engine(1202001, players=2)
        src_ref = engine.create_token(
            "A",
            name="B1f2w2 Source Relic",
            characteristics={"type_line": "Token Artifact", "colors": ["R"]},
        )[0]
        creature_ref = engine.create_token(
            "B",
            name="B1f2w2 Target Creature",
            characteristics={"type_line": "Token Creature — Bear", "power": "2", "toughness": "5"},
        )[0]
        pw_ref = engine.create_token(
            "B",
            name="B1f2w2 Target Planeswalker",
            characteristics={"type_line": "Token Planeswalker — Tester", "loyalty": "5"},
        )[0]
        battle_ref = engine.create_token(
            "B",
            name="B1f2w2 Target Battle",
            battle_protector="A",
            characteristics={"type_line": "Token Battle — Siege", "defense": "6"},
        )[0]

        before_life = engine.state.players["B"].life
        proposals = [
            damage_proposal(
                engine, proposal_id="p-creature", actor="A", source_ref=src_ref,
                target=creature_ref, amount=2, combat=False, reason="CR 120.1 creature",
            ),
            damage_proposal(
                engine, proposal_id="p-pw", actor="A", source_ref=src_ref,
                target=pw_ref, amount=2, combat=False, reason="CR 120.1 planeswalker",
            ),
            damage_proposal(
                engine, proposal_id="p-battle", actor="A", source_ref=src_ref,
                target=battle_ref, amount=3, combat=False, reason="CR 120.1 battle",
            ),
            damage_proposal(
                engine, proposal_id="p-player", actor="A", source_ref=src_ref,
                target="B", amount=4, combat=False, reason="CR 120.1 player",
            ),
        ]
        batch = resolve_damage_batch(engine, proposals)
        self.assertEqual(4, len(batch.events))
        self.assertTrue(all(ev.source == src_ref for ev in batch.events))
        self.assertEqual(2, self.card_by_ref(engine, creature_ref).marked_damage)
        self.assertEqual(3, self.card_by_ref(engine, pw_ref).counters["loyalty"])
        self.assertEqual(3, self.card_by_ref(engine, battle_ref).counters["defense"])
        self.assertEqual(before_life - 4, engine.state.players["B"].life)

        expected_hash = authoritative_state_hash(session.state)
        reloaded = GameState.from_dict(copy.deepcopy(session.state.to_dict()))
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded))

    def test_b1f2w2_120_1_rejects_nondamageable_and_departed_players(self) -> None:
        session, engine = self.make_engine(1202002, players=3)
        src_ref = engine.create_token(
            "A",
            name="B1f2w2 Ping Source",
            characteristics={"type_line": "Token Artifact"},
        )[0]
        bad_refs = [
            engine.create_token("B", name="B1f2w2 Artifact", characteristics={"type_line": "Token Artifact"})[0],
            engine.create_token("B", name="B1f2w2 Enchantment", characteristics={"type_line": "Token Enchantment"})[0],
            engine.create_token("B", name="B1f2w2 Land", characteristics={"type_line": "Token Land"})[0],
        ]
        before_hash = authoritative_state_hash(session.state)
        for ref in bad_refs:
            with self.subTest(target=ref), self.assertRaisesRegex(
                DamageError, "not a Battle, creature, or planeswalker"
            ):
                resolve_damage_batch(
                    engine,
                    [
                        damage_proposal(
                            engine, proposal_id=f"bad-{ref}", actor="A", source_ref=src_ref,
                            target=ref, amount=1, combat=False, reason="CR 120.1 negative",
                        )
                    ],
                )
        # Departed player cannot be damaged.
        engine.state.players["C"].in_game = False
        with self.assertRaisesRegex(DamageError, "player who left"):
            recipient_snapshot(engine, "C", actor="A")
        engine.state.players["C"].in_game = True
        self.assertEqual(before_hash, authoritative_state_hash(session.state))

    def test_b1f2w2_120_2_any_object_kind_deals_damage_with_source_facts(self) -> None:
        session, engine = self.make_engine(1202003, players=2)
        sources = [
            ("Token Creature — Bear", {"power": "2", "toughness": "2"}, "creature"),
            ("Token Artifact", {}, "artifact"),
            ("Token Enchantment", {}, "enchantment"),
            ("Token Land", {}, "land"),
            ("Token Planeswalker — Spark", {"loyalty": "3"}, "planeswalker"),
            ("Token Battle — Siege", {"defense": "4"}, "battle"),
        ]
        before_life = engine.state.players["B"].life
        expected_total = 0
        for idx, (type_line, extra, expected_type) in enumerate(sources, 1):
            kwargs = {"battle_protector": "B"} if expected_type == "battle" else {}
            ref = engine.create_token(
                "A",
                name=f"B1f2w2 {expected_type}",
                characteristics={"type_line": type_line, **extra},
                **kwargs,
            )[0]
            card = self.card_by_ref(engine, ref)
            snap = source_snapshot(engine, ref, controller="A")
            self.assertTrue(snap.characteristics_known)
            self.assertEqual(card.object_id, snap.object_id)
            self.assertEqual(card.logical_object_id, snap.logical_object_id)
            self.assertIn(expected_type, snap.types)
            batch = resolve_damage_batch(
                engine,
                [
                    damage_proposal(
                        engine, proposal_id=f"src-{idx}", actor="A", source_ref=ref,
                        target="B", amount=1, combat=False, reason=f"CR 120.2 {expected_type}",
                    )
                ],
            )
            self.assertEqual(ref, batch.events[0].source)
            expected_total += 1

        # Instant on stack can also deal damage with known characteristics.
        spell_card = next(
            card
            for card in engine.state.cards.values()
            if card.owner == "A"
            and not card.is_commander
            and "instant" in str(engine._effective_card_data(card).get("type_line") or "").casefold()
        )
        engine._remove_from_zone(spell_card)
        engine._reset_zone_change(spell_card, "stack")
        spell_card.zone = "stack"
        spell_card.controller = "A"
        spell_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S-b1f2w2-inst"),
            ref="S-b1f2w2-inst",
            kind="spell",
            controller="A",
            label="B1f2w2 Instant",
            card_object_id=spell_card.object_id,
            context={"source_logical_object_id": spell_card.logical_object_id},
        )
        engine.state.stack.append(spell_item)
        spell_snap = source_snapshot(engine, spell_item.ref, controller="A")
        self.assertTrue(spell_snap.characteristics_known)
        self.assertIn("instant", spell_snap.types)
        batch = resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine, proposal_id="src-instant", actor="A", source_ref=spell_item.ref,
                    target="B", amount=1, combat=False, reason="CR 120.2 instant",
                )
            ],
        )
        self.assertEqual(spell_card.ref, batch.events[0].source)
        expected_total += 1

        self.assertEqual(before_life - expected_total, engine.state.players["B"].life)
        expected_hash = authoritative_state_hash(session.state)
        reloaded = GameState.from_dict(copy.deepcopy(session.state.to_dict()))
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded))

    def test_b1f2w2_120_2_stack_pending_delayed_lki_and_hidden_info(self) -> None:
        _, engine = self.make_engine(1202004, players=2)
        src = self.put_battlefield_creature(engine, "A", ref="b1f2w2-fd-src")
        src.face_down = True
        orig_logical = src.logical_object_id

        # Pending trigger occurrence resolves live source and hides face-down oracle_id.
        occ = TriggerOccurrence.from_dict(
            {
                "stack_id": engine._stable_runtime_id("stack", "T-b1f2w2-pend"),
                "ref": "T-b1f2w2-pend",
                "kind": "triggered_ability",
                "controller": "A",
                "label": "B1f2w2 Pending Damage",
                "source_object_id": src.object_id,
                "context": {"source_logical_object_id": orig_logical},
            }
        )
        engine.state.pending_trigger_batches.append(
            PendingTriggerBatch(
                batch_id="batch-b1f2w2-1",
                ref="batch:b1f2w2-1",
                apnap_order=("A", "B"),
                groups=(TriggerControllerGroup(controller="A", items=(occ,)),),
                turn_sequence=engine.state.turn_sequence,
                priority_epoch=0,
            )
        )
        snap = source_snapshot(engine, occ.ref, controller="A")
        self.assertTrue(snap.characteristics_known)
        self.assertEqual(orig_logical, snap.logical_object_id)
        self.assertIsNone(snap.oracle_id)

        # Completely missing raw ref retains fail-closed unrepresented: fallback.
        missing = source_snapshot(engine, "b1f2w2-unrepresented-ref", controller="A")
        self.assertFalse(missing.characteristics_known)
        self.assertEqual("unrepresented:b1f2w2-unrepresented-ref", missing.object_id)

    def test_b1f2w2_120_2b_delayed_trigger_departure_pins_lki_automatically(self) -> None:
        session, engine = self.make_engine(1202005, players=2)
        src = self.put_battlefield_creature(engine, "A", ref="b1f2w2-dt-src")
        orig_logical = src.logical_object_id
        orig_types = tuple(sorted(engine._type_parts(str(engine._effective_card_data(src).get("type_line") or ""))[0]))

        delayed = DelayedTrigger(
            trigger_id="dt-b1f2w2-auto",
            ref="DT-b1f2w2-auto",
            controller="A",
            label="Delayed Damage",
            source_object_id=src.object_id,
            source_logical_object_id=orig_logical,
            event_kind="step.begin",
            condition={"step": "end"},
            stack_template={
                "label": "Delayed Damage",
                "context": {
                    "source_logical_object_id": orig_logical,
                    "dynamic_effects": [
                        {"op": "damage", "source": "$source", "target": "B", "amount": 2}
                    ],
                },
            },
            active=True,
        )
        engine.state.delayed_triggers.append(delayed)
        self.assertNotIn(SOURCE_DAMAGE_CONTEXT, delayed.stack_template["context"])

        # Moving source away triggers departure pinning which must capture LKI even
        # when the delayed trigger did not carry SOURCE_DAMAGE_CONTEXT initially.
        moves = ZoneTransitionOwner(engine)
        moves.move_card(src.object_id, "exile")
        moves.move_card(src.object_id, "battlefield", controller="A")
        self.assertNotEqual(orig_logical, engine.state.cards[src.object_id].logical_object_id)

        updated = engine.state.delayed_triggers[0]
        self.assertIn(SOURCE_DAMAGE_CONTEXT, updated.stack_template["context"])

        resolved_snap = source_snapshot(engine, updated.ref, controller="A")
        self.assertTrue(resolved_snap.characteristics_known)
        self.assertEqual(src.object_id, resolved_snap.object_id)
        self.assertEqual(orig_logical, resolved_snap.logical_object_id)
        self.assertEqual(orig_types, resolved_snap.types)

        before_life = engine.state.players["B"].life
        batch = resolve_damage_batch(
            engine,
            [
                damage_proposal(
                    engine, proposal_id="dt-dmg", actor="A", source_ref=updated.ref,
                    target="B", amount=2, combat=False, reason="CR 120.2b delayed LKI",
                )
            ],
        )
        self.assertEqual(before_life - 2, engine.state.players["B"].life)
        self.assertEqual(orig_logical, batch.events[0].source_logical_object_id)

        expected_hash = authoritative_state_hash(session.state)
        reloaded = GameState.from_dict(copy.deepcopy(session.state.to_dict()))
        self.assertEqual(expected_hash, authoritative_state_hash(reloaded))

    def test_b1f2w2_120_2b_delayed_trigger_pin_negative_and_phase_out(self) -> None:
        session, engine = self.make_engine(1202006, players=2)
        src = self.put_battlefield_creature(engine, "A", ref="b1f2w2-dt-neg")
        orig_logical = src.logical_object_id

        inactive = DelayedTrigger(
            trigger_id="dt-b1f2w2-inactive",
            ref="DT-b1f2w2-inactive",
            controller="A",
            label="Inactive Delayed Damage",
            source_object_id=src.object_id,
            source_logical_object_id=orig_logical,
            event_kind="step.begin",
            condition={"step": "end"},
            stack_template={
                "context": {
                    "dynamic_effects": [{"op": "damage", "source": "$source", "target": "B", "amount": 1}]
                }
            },
            active=False,
        )
        engine.state.delayed_triggers.append(inactive)

        # Phasing out must NOT pin a departure snapshot (CR 702.26).
        pin_stack_damage_departures(engine, (src,), phase_out=True)
        self.assertNotIn(SOURCE_DAMAGE_CONTEXT, engine.state.delayed_triggers[0].stack_template["context"])

        # Inactive delayed triggers are skipped during real departures too.
        pin_stack_damage_departures(engine, (src,), phase_out=False)
        self.assertNotIn(SOURCE_DAMAGE_CONTEXT, engine.state.delayed_triggers[0].stack_template["context"])

        # Malformed prior SOURCE_DAMAGE_CONTEXT fails closed with DamageError.
        malformed = DelayedTrigger(
            trigger_id="dt-b1f2w2-bad",
            ref="DT-b1f2w2-bad",
            controller="A",
            label="Bad Delayed Damage",
            source_object_id=src.object_id,
            source_logical_object_id=orig_logical,
            event_kind="step.begin",
            condition={"step": "end"},
            stack_template={"context": {SOURCE_DAMAGE_CONTEXT: "not-a-mapping"}},
            active=True,
        )
        engine.state.delayed_triggers.append(malformed)
        before_hash = authoritative_state_hash(session.state)
        with self.assertRaisesRegex(DamageError, "malformed"):
            pin_stack_damage_departures(engine, (src,), phase_out=False)
        self.assertEqual(before_hash, authoritative_state_hash(session.state))

    def test_b1f2w2_120_2b_delayed_trigger_face_down_redacts_oracle_id(self) -> None:
        _, engine = self.make_engine(1202007, players=2)
        src = self.put_battlefield_creature(engine, "A", ref="b1f2w2-dt-fd")
        src.face_down = True
        orig_logical = src.logical_object_id

        delayed = DelayedTrigger(
            trigger_id="dt-b1f2w2-fd",
            ref="DT-b1f2w2-fd",
            controller="A",
            label="Face-down Delayed Damage",
            source_object_id=src.object_id,
            source_logical_object_id=orig_logical,
            event_kind="step.begin",
            condition={"step": "end"},
            stack_template={
                "context": {
                    "source_logical_object_id": orig_logical,
                    "dynamic_effects": [{"op": "damage", "source": "$source", "target": "B", "amount": 1}],
                }
            },
            active=True,
        )
        engine.state.delayed_triggers.append(delayed)
        pin_stack_damage_departures(engine, (src,), phase_out=False)

        updated = engine.state.delayed_triggers[0]
        self.assertIn(SOURCE_DAMAGE_CONTEXT, updated.stack_template["context"])
        self.assertIsNone(updated.stack_template["context"][SOURCE_DAMAGE_CONTEXT]["oracle_id"])

        moves = ZoneTransitionOwner(engine)
        moves.move_card(src.object_id, "exile")
        snap = source_snapshot(engine, updated.ref, controller="A")
        self.assertTrue(snap.characteristics_known)
        self.assertEqual(orig_logical, snap.logical_object_id)
        self.assertIsNone(snap.oracle_id)


if __name__ == "__main__":
    unittest.main()
