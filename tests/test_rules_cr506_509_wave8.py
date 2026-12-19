"""Wave 8 focused CR 506/508/509 behavioral witness tests."""

from __future__ import annotations

from contextlib import nullcontext
from types import SimpleNamespace
import unittest

from quorune.attack_transition_model import (
    AttackRecipient,
    AttackRecipientKind,
    AttackTransitionAssignment,
    AttackTransitionEvent,
    AttackTransitionParticipant,
    _transition_id as _attack_transition_id,
    _transition_payload as _attack_transition_payload,
)
from quorune.block_transition_engine_adapter import (
    _dispatch_block_relationship_triggers,
    _entry_frame,
    commit_engine_put_blocking,
    prepare_blocking_entry,
)
from quorune.block_transitions import (
    BlockTransitionAssignment,
    BlockTransitionEvent,
    BlockTransitionParticipant,
    _transition_id as _block_transition_id,
    _transition_payload as _block_transition_payload,
)
from quorune.combat_relationship_state import (
    AttackDeclarationAssignment,
    BlockDeclarationAssignment,
    CombatRelationshipStateError,
    commit_blocked_status,
    is_unblocked_attacker_after_declaration,
    remove_combat_relationships,
    reselect_attack,
)
from quorune.engine import CommanderEngine
from quorune.model import CombatState
from quorune.rules.attack_batches import direct_player_attack_facts
from quorune.rules.attacking_card_entry import (
    AttackingEntryRecipient,
    commit_attacking_entry,
)


def _card(
    object_id: str,
    controller: str,
    *,
    zone: str = "battlefield",
    ref: str | None = None,
    logical_object_id: str | None = None,
    attacking: str | None = None,
    blocking: str | None = None,
    phased_out: bool = False,
):
    return SimpleNamespace(
        object_id=object_id,
        object_kind="card",
        controller=controller,
        owner=controller,
        zone=zone,
        ref=ref or f"C:{object_id}",
        logical_object_id=logical_object_id or f"{object_id}@1",
        attacking=attacking,
        blocking=blocking,
        phased_out=phased_out,
    )


def _host(cards: dict[str, object], combat: CombatState, *, phase: str = "combat", step: str = "declare_blockers",
          active_player: str = "A", seats: tuple[str, ...] = ("A", "B", "C"), types_by_id=None,
          attack_targets=None):
    types_by_id = types_by_id or {}
    attack_targets = attack_targets or {}
    events: list[tuple[str, dict]] = []

    def _type_parts(card_or_line):
        if isinstance(card_or_line, str):
            line = card_or_line.lower()
            parts = set()
            for t in ("creature", "planeswalker", "battle", "artifact", "enchantment"):
                if t in line:
                    parts.add(t)
            return parts, set(), set()
        return set(types_by_id.get(card_or_line.object_id, ("creature",))), set(), set()

    def _effective_card_data(card):
        card_types = types_by_id.get(card.object_id, ("creature",))
        return {"type_line": " ".join(t.title() for t in card_types), "ability_fragments": ()}

    def _attack_target_details(_actor, target_ref):
        return attack_targets.get(target_ref)

    def _defending_player_for_attacker(_oid, target):
        if target in seats:
            return target
        return attack_targets.get(target, {}).get("defending_player")

    def _combat_damage_target_exists(target, attacker_id=None):
        return target in seats or any(c.ref == target and c.zone == "battlefield" for c in cards.values())

    state = SimpleNamespace(
        phase=phase,
        step=step,
        active_player=active_player,
        turn_sequence=1,
        priority_epoch=1,
        turn_order=list(seats),
        players={seat: SimpleNamespace(in_game=True, team=None, zones={"battlefield": [], "command": []}) for seat in seats},
        cards=cards,
        combat=combat,
        teams=None,
    )

    host = SimpleNamespace(
        state=state,
        active_seats=seats,
        seats=seats,
        _type_parts=_type_parts,
        _effective_type_parts=_type_parts,
        _effective_card_data=_effective_card_data,
        _attack_target_details=_attack_target_details,
        _defending_player_for_attacker=_defending_player_for_attacker,
        _combat_damage_target_exists=_combat_damage_target_exists,
        _semantic_event_sources=lambda zones=None: (),
        _dispatch_semantic_event=lambda name, ctx, **kw: (events.append((name, ctx)) or []),
        _next_ref=lambda prefix: f"{prefix}:1",
        _stable_runtime_id=lambda kind, ref: f"{kind}:{ref}",
        _recorded_events=events,
        transaction=lambda: nullcontext(),
    )
    host._remove_object_from_combat = lambda card, reason: (
        (lambda removal: (
            setattr(card, "attacking", None),
            setattr(card, "blocking", None),
            removal.was_attacker or removal.removed_as_blocker,
        )[2])(remove_combat_relationships(combat, card.object_id))
    )
    return host


class Wave8Cr506To509Tests(unittest.TestCase):
    def test_cr5689w8_late_entry_attacker_is_unblocked_until_blocked_status_or_removal(self):
        combat = CombatState(blockers_declared=False)
        late = _card("late", "A")
        cards = {"late": late}
        host = _host(
            cards, combat, phase="combat", step="declare_attackers",
            attack_targets={"B": {"target": "B", "kind": "player", "defending_player": "B"}},
        )
        commit_attacking_entry(host, late, AttackingEntryRecipient("B", None))
        self.assertEqual("B", combat.attackers["late"])
        # Before blockers are declared during declare_attackers, not yet unblocked.
        self.assertFalse(is_unblocked_attacker_after_declaration(combat, late, step="declare_attackers"))

        # During declare_blockers (after declaration), combat_damage, or end_combat: enters unblocked (CR 506.3d / 508.4d).
        combat.blockers_declared = True
        self.assertTrue(is_unblocked_attacker_after_declaration(combat, late, step="declare_blockers"))
        combat.blockers_declared = False
        self.assertTrue(is_unblocked_attacker_after_declaration(combat, late, step="combat_damage"))
        self.assertTrue(is_unblocked_attacker_after_declaration(combat, late, step="end_combat"))

        # An effect making it blocked clears unblocked status.
        self.assertTrue(commit_blocked_status(combat, late, logical_object_id=late.logical_object_id, step="end_combat"))
        self.assertFalse(is_unblocked_attacker_after_declaration(combat, late, step="end_combat"))
        self.assertEqual([], combat.blockers["late"])

        # Removing from combat clears its attacking status.
        removal = remove_combat_relationships(combat, "late")
        self.assertTrue(removal.was_attacker)
        self.assertNotIn("late", combat.attackers)

    def test_cr5689w8_attacking_entry_bypasses_declaration_constraints(self):
        combat = CombatState()
        # Even a creature with defender / can't-attack restriction can enter attacking via effect (CR 508.4c).
        wall = _card("wall", "A")
        cards = {"wall": wall}
        host = _host(
            cards, combat, phase="combat", step="declare_attackers",
            attack_targets={"B": {"target": "B", "kind": "player", "defending_player": "B"}},
        )
        host._effective_card_data = lambda _c: {
            "type_line": "Creature — Wall",
            "oracle_text": "Defender\nThis creature can't attack.",
            "ability_fragments": (),
        }
        commit_attacking_entry(host, wall, AttackingEntryRecipient("B", None))
        self.assertEqual("B", combat.attackers["wall"])
        self.assertEqual("B", wall.attacking)

    def test_cr5689w8_put_blocking_validates_defended_player_and_active_attacker(self):
        combat = CombatState(
            attackers={"atk_b": "B", "atk_c": "C"},
            attack_target_context={
                "atk_b": {"target": "B", "kind": "player", "defending_player": "B"},
                "atk_c": {"target": "C", "kind": "player", "defending_player": "C"},
            },
        )
        atk_b = _card("atk_b", "A", attacking="B")
        atk_c = _card("atk_c", "A", attacking="C")
        gone = _card("gone", "A")
        blk_wrong = _card("blk_wrong", "B")
        blk_gone = _card("blk_gone", "B")
        blk_ok = _card("blk_ok", "B")
        cards = {c.object_id: c for c in (atk_b, atk_c, gone, blk_wrong, blk_gone, blk_ok)}
        host = _host(cards, combat, phase="combat", step="declare_blockers")

        # Attacker attacking C cannot be blocked by B's entering creature (CR 506.3e).
        res_wrong = commit_engine_put_blocking(
            host, controller="B", assignments=(BlockDeclarationAssignment("blk_wrong", "atk_c"),)
        )
        self.assertEqual((), res_wrong)
        self.assertEqual("battlefield", blk_wrong.zone)
        self.assertIsNone(blk_wrong.blocking)

        # Former/non-attacking creature cannot be blocked (CR 509.4a).
        res_gone = commit_engine_put_blocking(
            host, controller="B", assignments=(BlockDeclarationAssignment("blk_gone", "gone"),)
        )
        self.assertEqual((), res_gone)
        self.assertEqual("battlefield", blk_gone.zone)
        self.assertIsNone(blk_gone.blocking)

        # Valid attacker attacking B succeeds.
        res_ok = commit_engine_put_blocking(
            host, controller="B", assignments=(BlockDeclarationAssignment("blk_ok", "atk_b"),),
            trigger_batch=[],
        )
        self.assertEqual((BlockDeclarationAssignment("blk_ok", "atk_b"),), res_ok)
        self.assertEqual("atk_b", blk_ok.blocking)
        self.assertEqual(["blk_ok"], combat.blockers["atk_b"])

    def test_cr5689w8_put_blocking_bypasses_declaration_restrictions_and_prompts_unspecified(self):
        combat = CombatState(
            attackers={"atk_b": "B", "atk_b2": "B"},
            attack_target_context={
                "atk_b": {"target": "B", "kind": "player", "defending_player": "B"},
                "atk_b2": {"target": "B", "kind": "player", "defending_player": "B"},
            },
        )
        atk_b = _card("atk_b", "A", attacking="B")
        atk_b2 = _card("atk_b2", "A", attacking="B")
        restricted = _card("restricted", "B")
        hand_card = _card("hand_card", "B", zone="hand")
        cards = {c.object_id: c for c in (atk_b, atk_b2, restricted, hand_card)}
        host = _host(cards, combat, phase="combat", step="declare_blockers")
        host._effective_card_data = lambda c: {
            "type_line": "Creature",
            "oracle_text": "This creature can't block." if c.object_id == "restricted" else "Flying",
            "ability_fragments": (),
        }
        issued = {}
        host.permissions = SimpleNamespace(
            issue=lambda **kw: issued.setdefault("call", kw)
        )

        # Unspecified attacker prompts entering controller with legal attacking creatures (CR 509.4).
        prepare_blocking_entry(host, "hand_card", controller="B", reason="effect")
        self.assertEqual("combat.block_entry", issued["call"]["kind"])
        self.assertEqual(["B"], issued["call"]["actors"])
        self.assertEqual(["C:atk_b", "C:atk_b2"], sorted(issued["call"]["payload_by_actor"]["B"]["attacker_refs"]))
        # Entry frame omits the entering card from public actor choices.
        frame = _entry_frame(host, "hand_card", "B", "effect", False)
        self.assertNotIn("C:hand_card", frame["choices"])

        # Put-blocking ignores declaration restrictions like "can't block" / flying (CR 509.4b).
        committed = commit_engine_put_blocking(
            host, controller="B", assignments=(BlockDeclarationAssignment("restricted", "atk_b"),),
            trigger_batch=[],
        )
        self.assertEqual((BlockDeclarationAssignment("restricted", "atk_b"),), committed)
        self.assertEqual("atk_b", restricted.blocking)

    def test_cr5689w8_hybrid_blocking_creature_planeswalker_type_transitions(self):
        # CR 506.4d: permanent that is both a blocking creature and an attacked planeswalker.
        for remaining_types, expect_blocker, expect_attached_pw in (
            (("planeswalker",), False, True),   # loses creature -> stops blocking, still attacked PW
            (("creature",), True, False),       # loses planeswalker -> stops being attacked PW, still blocking
            ((), False, False),                 # loses both -> removed from combat entirely
        ):
            with self.subTest(remaining_types=remaining_types):
                hybrid = _card("hybrid", "B", ref="C:hybrid", blocking="atk_b")
                atk_h = _card("atk_h", "A", attacking="C:hybrid")
                atk_b = _card("atk_b", "A", attacking="B")
                combat = CombatState(
                    attackers={"atk_h": "C:hybrid", "atk_b": "B"},
                    attack_target_context={
                        "atk_h": {
                            "target": "C:hybrid",
                            "kind": "planeswalker",
                            "defending_player": "B",
                            "logical_object_id": hybrid.logical_object_id,
                        },
                        "atk_b": {"target": "B", "kind": "player", "defending_player": "B"},
                    },
                    blockers={"atk_b": ["hybrid"]},
                )
                cards = {"hybrid": hybrid, "atk_h": atk_h, "atk_b": atk_b}
                types_by_id = {"hybrid": remaining_types, "atk_h": ("creature",), "atk_b": ("creature",)}
                host = _host(cards, combat, types_by_id=types_by_id)
                CommanderEngine._remove_invalid_combat_batch(host)
                self.assertEqual(expect_blocker, "hybrid" in combat.blockers.get("atk_b", ()))
                self.assertEqual(expect_blocker, hybrid.blocking == "atk_b")
                detached = combat.attack_target_context["atk_h"].get("detached") == "yes"
                self.assertEqual(expect_attached_pw, not detached)

    def test_cr5689w8_reselection_bypasses_declaration_constraints(self):
        combat = CombatState(
            attackers={"atk": "B"},
            attack_target_context={"atk": {"target": "B", "kind": "player", "defending_player": "B"}},
        )
        atk = _card("atk", "A", attacking="B")
        cards = {"atk": atk}
        attack_targets = {
            "C": {"target": "C", "kind": "player", "defending_player": "C"},
        }
        host = _host(cards, combat, phase="combat", step="declare_attackers", attack_targets=attack_targets)
        host._effective_card_data = lambda _c: {
            "type_line": "Creature",
            "oracle_text": "This creature can't attack unless you pay {2}.",
            "ability_fragments": (),
        }
        # Reselection applies without re-evaluating declaration requirements or restrictions (CR 508.7b).
        reselect_attack(
            host,
            AttackDeclarationAssignment("atk", "C", "player", "C"),
            attacker_logical_id=atk.logical_object_id,
            actor="B",
            effect_controller="B",
        )
        self.assertEqual("C", combat.attackers["atk"])
        self.assertEqual("C", atk.attacking)

        # Still rejects stale attacker identity.
        with self.assertRaises(CombatRelationshipStateError):
            reselect_attack(
                host,
                AttackDeclarationAssignment("atk", "C", "player", "C"),
                attacker_logical_id="stale@9",
                actor="B",
                effect_controller="B",
            )

    def test_cr5689w8_blocks_and_becomes_blocked_by_pair_cardinality_and_put_blocking(self):
        a1 = _card("a1", "A", attacking="B")
        a2 = _card("a2", "A", attacking="B")
        b1 = _card("b1", "B", blocking="a1")
        b2 = _card("b2", "B", blocking="a1")
        combat = CombatState(
            attackers={"a1": "B", "a2": "B"},
            attack_target_context={
                "a1": {"target": "B", "kind": "player", "defending_player": "B"},
                "a2": {"target": "B", "kind": "player", "defending_player": "B"},
            },
            blockers={"a1": ["b1"], "a2": ["b1"]},
        )
        cards = {c.object_id: c for c in (a1, a2, b1, b2)}
        host = _host(cards, combat)
        participants = tuple(
            BlockTransitionParticipant(c.object_id, c.logical_object_id, c.ref, c.controller)
            for c in (a1, a2, b1)
        )
        decl_assignments = (BlockTransitionAssignment("a1", "b1"), BlockTransitionAssignment("a2", "b1"))
        decl_payload = _block_transition_payload(
            turn_sequence=1, priority_epoch=1, active_player="A",
            participants=participants, assignments=decl_assignments,
        )
        declared_event = BlockTransitionEvent(
            transition_id=_block_transition_id(decl_payload),
            turn_sequence=1,
            priority_epoch=1,
            active_player="A",
            participants=participants,
            assignments=decl_assignments,
        )
        _dispatch_block_relationship_triggers(host, declared_event, [], put_blocking=False, already_blocked=frozenset())
        blocks = [ctx for name, ctx in host._recorded_events if name == "creature.blocks"]
        becomes_blocked_by = [ctx for name, ctx in host._recorded_events if name == "creature.becomes_blocked_by"]
        # CR 509.3b: creature.blocks fires once per blocked attacker (2 pairs -> 2 events).
        self.assertEqual(["C:a1", "C:a2"], sorted(ctx["blocked_attacker"] for ctx in blocks))
        # CR 509.3d: creature.becomes_blocked_by fires once per blocking pair (2 pairs -> 2 events).
        self.assertEqual(2, len(becomes_blocked_by))
        self.assertEqual(["C:a1", "C:a2"], sorted(ctx["card"] for ctx in becomes_blocked_by))

        # Now put-blocking b2 onto a1: creature.blocks does NOT fire, creature.becomes_blocked_by DOES fire (CR 509.3b/d).
        host._recorded_events.clear()
        combat.blockers["a1"].append("b2")
        put_participants = (
            BlockTransitionParticipant(a1.object_id, a1.logical_object_id, a1.ref, a1.controller),
            BlockTransitionParticipant(b2.object_id, b2.logical_object_id, b2.ref, b2.controller),
        )
        put_assignments = (BlockTransitionAssignment("a1", "b2"),)
        put_payload = _block_transition_payload(
            turn_sequence=1, priority_epoch=1, active_player="A",
            participants=put_participants, assignments=put_assignments,
        )
        put_event = BlockTransitionEvent(
            transition_id=_block_transition_id(put_payload),
            turn_sequence=1,
            priority_epoch=1,
            active_player="A",
            participants=put_participants,
            assignments=put_assignments,
        )
        _dispatch_block_relationship_triggers(host, put_event, [], put_blocking=True, already_blocked=frozenset({"a1"}))
        self.assertFalse(any(name == "creature.blocks" for name, _ in host._recorded_events))
        put_bb = [ctx for name, ctx in host._recorded_events if name == "creature.becomes_blocked_by"]
        self.assertEqual(1, len(put_bb))
        self.assertEqual("C:b2", put_bb[0]["blocking_creature"])
        self.assertFalse(any(name == "creature.becomes_blocked" for name, _ in host._recorded_events))

    def test_cr5689w8_direct_player_attack_facts_group_per_player_and_ignore_permanents(self):
        # CR 508.3e: two creatures attacking player B -> 1 event with attacker_count=2;
        # one creature attacking player C's planeswalker -> 0 player-attack events for C.
        participants = (
            AttackTransitionParticipant("x1", "x1@1", "C:x1", "A", True),
            AttackTransitionParticipant("x2", "x2@1", "C:x2", "A", True),
            AttackTransitionParticipant("x3", "x3@1", "C:x3", "A", True),
        )
        atk_assignments = (
            AttackTransitionAssignment("x1", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
            AttackTransitionAssignment("x2", AttackRecipient(AttackRecipientKind.PLAYER, "B", "B")),
            AttackTransitionAssignment(
                "x3", AttackRecipient(AttackRecipientKind.PLANESWALKER, "C:pw", "C", "pw@1")
            ),
        )
        atk_payload = _attack_transition_payload(
            turn_sequence=1, priority_epoch=1, active_player="A",
            participants=participants, assignments=atk_assignments,
        )
        event = AttackTransitionEvent(
            transition_id=_attack_transition_id(atk_payload),
            turn_sequence=1,
            priority_epoch=1,
            active_player="A",
            participants=participants,
            assignments=atk_assignments,
        )
        facts = direct_player_attack_facts(event, initiative_holder="B")
        self.assertEqual(1, len(facts))
        self.assertEqual("A", facts[0]["player"])
        self.assertEqual("B", facts[0]["defender"])
        self.assertEqual(2, facts[0]["attacker_count"])
        self.assertTrue(facts[0]["defender_has_initiative"])
