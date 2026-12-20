"""Stage B tests for P2 Batch 5 ``p2-sb-201`` (``p2-b5-21``).

Covers:
1. HULK SMASH! (``5f97d49c-d0fa-4776-9455-93c1a172cd83``)
2. Jessica Jones, Private Eye (``6677cd5a-0785-499b-ba99-f6bdcfb196d5``)
"""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from quorune.model import CardInstance, Event, PlayerState, StackItem
from quorune.rules.casting.additional_tap_costs import TeamworkDeclaration
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.damage_removal_11_choices import (
    HulkSmashChoiceHandler,
    JessicaJonesImpulseChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.creation_execution import execute_creation_intent
from quorune.semantic_runtime.damage_removal_hulk_jessica_runtime import (
    HULK_SMASH_CAPABILITY,
    HULK_SMASH_MODE_BITE_DAMAGE,
    HULK_SMASH_MODE_BOTH,
    HULK_SMASH_MODE_DESTROY_ARTIFACT,
    HULK_SMASH_NAME,
    HULK_SMASH_OP,
    HULK_SMASH_ORACLE_ID,
    JESSICA_JONES_CAPABILITY,
    JESSICA_JONES_NAME,
    JESSICA_JONES_OP,
    JESSICA_JONES_ORACLE_ID,
    STUN_COUNTER_NAME,
    HulkSmashIntent,
    JessicaJonesImpulseIntent,
    activate_jessica_jones_ability,
    bind_p2_b5_21_effect,
    build_teamwork_declaration,
    cleanup_jessica_jones_permissions,
    consume_jessica_jones_play_permission,
    jessica_jones_play_permissions,
    legal_hulk_smash_artifact_targets,
    legal_hulk_smash_opponent_creatures,
    legal_hulk_smash_source_creatures,
    pay_hulk_smash_teamwork,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result
from quorune.tap_state import untap_permanent

REPO_ROOT = Path(__file__).resolve().parent.parent
WIRE_SPEC_PATH = REPO_ROOT / "quorune" / "compiler" / "p2_wire_specs" / "p2_b5_21.json"


class _FakeSink:
    def __init__(self, *, turn_sequence: int = 1, active_player: str = "p1") -> None:
        self.players: dict[str, PlayerState] = {
            "p1": PlayerState(seat="p1", name="p1", in_game=True),
            "p2": PlayerState(seat="p2", name="p2", in_game=True),
        }
        self.state = SimpleNamespace(
            players=self.players,
            cards={},
            events=[],
            annotations=[],
            stack=[],
            turn_order=["p1", "p2"],
            turn_sequence=turn_sequence,
            active_player=active_player,
            phase="main",
            step="main",
            revision=1,
        )
        self.card_db = None
        self.semantics = SimpleNamespace(
            runtime_handler_programs_for_oracle=lambda *_args, **_kwargs: (),
            programs_for_oracle=lambda *_args, **_kwargs: (),
        )

    def semantic_program_is_current_trusted(self, _program) -> bool:
        return False

    def _log(self, actor: str, code: str, summary: str, details: dict, **_kwargs) -> None:
        self.state.revision += 1
        self.state.events.append(
            Event(
                event_id=len(self.state.events) + 1,
                revision=self.state.revision,
                turn_sequence=self.state.turn_sequence,
                active_player=self.state.active_player,
                phase=self.state.phase,
                step=self.state.step,
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    def _resolve_object(self, ref_or_id: str) -> CardInstance | None:
        if ref_or_id in self.state.cards:
            return self.state.cards[ref_or_id]
        return next((c for c in self.state.cards.values() if c.ref == ref_or_id), None)

    def _semantic_event_sources(self, *, zones: set[str] | None = None) -> list[CardInstance]:
        return [
            c
            for c in self.state.cards.values()
            if zones is None or c.zone in zones
        ]

    def _dispatch_semantic_event(self, *_args, **_kwargs) -> None:
        return None

    @property
    def active_seats(self) -> list[str]:
        return [seat for seat, p in self.players.items() if p.in_game]

    def _effective_card_data(self, card: CardInstance) -> dict:
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        return {
            "name": card.printed_name,
            "type_line": ann.get("type_line", ""),
            "power": ann.get("power"),
            "toughness": ann.get("toughness"),
            "keywords": ann.get("keywords", []),
        }

    def _type_parts(self, type_line: str) -> tuple[frozenset[str], frozenset[str], frozenset[str]]:
        from quorune.characteristic_evaluation import type_parts

        return type_parts(type_line)

    def _numeric_stat(self, object_id: str, stat: str) -> int:
        card = self.state.cards[object_id]
        ann = card.annotations if isinstance(card.annotations, dict) else {}
        base = int(ann.get(stat, 0) or 0)
        mod = int(ann.get(f"{stat}_mod", 0) or 0)
        counters = card.counters if isinstance(card.counters, dict) else {}
        if stat in ("power", "toughness"):
            mod += int(counters.get("+1/+1", 0) or 0)
            mod -= int(counters.get("-1/-1", 0) or 0)
        return base + mod

    def effective_power(self, object_id: str, *, _maximum_layer=None) -> int:
        return self._numeric_stat(object_id, "power")

    def add_card(
        self,
        object_id: str,
        *,
        name: str,
        owner: str,
        zone: str,
        oracle_id: str = "00000000-0000-0000-0000-000000000001",
        controller: str | None = None,
        type_line: str = "",
        power: int | None = None,
        toughness: int | None = None,
        keywords: list[str] | None = None,
        tapped: bool = False,
        power_mod: int = 0,
        summoning_sick: bool = False,
    ) -> CardInstance:
        ctrl = controller or owner
        ann: dict = {"type_line": type_line}
        if power is not None:
            ann["power"] = power
        if toughness is not None:
            ann["toughness"] = toughness
        if keywords:
            ann["keywords"] = list(keywords)
        if power_mod:
            ann["power_mod"] = power_mod
        if summoning_sick:
            ann["summoning_sick"] = True
        card = CardInstance(
            object_id=object_id,
            ref=f"ref:{object_id}",
            oracle_id=oracle_id,
            printed_name=name,
            marked_damage=0,
            annotations=ann,
            zone=zone,
            owner=owner,
            controller=ctrl,
            tapped=tapped,
        )
        self.state.cards[object_id] = card
        zone_list = self.players[owner].zones.setdefault(zone, [])
        if object_id not in zone_list:
            zone_list.append(object_id)
        return card


class TestP2Sb201(unittest.TestCase):
    def test_wire_spec_and_registry_p2_sb_201(self) -> None:
        spec = json.loads(WIRE_SPEC_PATH.read_text(encoding="utf-8"))
        self.assertEqual(spec["schema_version"], 1)
        self.assertEqual(len(spec["handlers"]), 2)
        for handler in spec["handlers"]:
            self.assertNotIn("oracle_id", handler)
            self.assertNotIn("oracle_text_hash", handler)
            for node in handler["nodes"]:
                mat = node["match"]["exact_material"]
                self.assertNotIn("(", mat)
                self.assertTrue(node["lowerable"])

        registry = default_semantic_choice_registry()
        self.assertIn(HULK_SMASH_OP, registry.operations)
        self.assertIn(JESSICA_JONES_OP, registry.operations)
        self.assertIsInstance(
            registry.handler_for_operation(HULK_SMASH_OP),
            HulkSmashChoiceHandler,
        )
        self.assertIsInstance(
            registry.handler_for_operation(JESSICA_JONES_OP),
            JessicaJonesImpulseChoiceHandler,
        )

    def test_hulk_smash_legal_targets_and_single_mode_destroy_p2_sb_201(self) -> None:
        sink = _FakeSink()
        sink.add_card(
            "hs",
            name=HULK_SMASH_NAME,
            owner="p1",
            zone="stack",
            oracle_id=HULK_SMASH_ORACLE_ID,
            type_line="Instant",
        )
        sol_ring = sink.add_card(
            "ring",
            name="Sol Ring",
            owner="p2",
            zone="battlefield",
            type_line="Artifact",
        )
        sink.add_card(
            "myr",
            name="Myr",
            owner="p2",
            zone="battlefield",
            type_line="Artifact Creature — Myr",
            power=1,
            toughness=1,
        )
        sink.add_card(
            "hex_art",
            name="Hex Artifact",
            owner="p2",
            zone="battlefield",
            type_line="Artifact",
            keywords=["hexproof"],
        )
        ind_art = sink.add_card(
            "ind_art",
            name="Darksteel Relic",
            owner="p2",
            zone="battlefield",
            type_line="Artifact",
            keywords=["indestructible"],
        )
        legal_arts = legal_hulk_smash_artifact_targets(sink, "p1")
        self.assertEqual(set(legal_arts), {sol_ring.ref, ind_art.ref})

        # Destroy Sol Ring
        _code, details = execute_creation_intent(
            sink,
            HulkSmashIntent(
                actor="p1",
                source_ref="ref:hs",
                teamwork_used=False,
                mode=HULK_SMASH_MODE_DESTROY_ARTIFACT,
                artifact_target_ref=sol_ring.ref,
                turn_sequence=1,
            ),
        )
        self.assertTrue(details["artifact_destroyed"])
        self.assertEqual(sol_ring.zone, "graveyard")

        # Indestructible survives
        _code, ind_details = execute_creation_intent(
            sink,
            HulkSmashIntent(
                actor="p1",
                source_ref="ref:hs",
                teamwork_used=False,
                mode=HULK_SMASH_MODE_DESTROY_ARTIFACT,
                artifact_target_ref=ind_art.ref,
                turn_sequence=1,
            ),
        )
        self.assertFalse(ind_details["artifact_destroyed"])
        self.assertTrue(ind_details["artifact_indestructible"])
        self.assertEqual(ind_art.zone, "battlefield")

    def test_hulk_smash_teamwork_payment_and_both_modes_p2_sb_201(self) -> None:
        sink = _FakeSink()
        hs = sink.add_card(
            "hs",
            name=HULK_SMASH_NAME,
            owner="p1",
            zone="hand",
            oracle_id=HULK_SMASH_ORACLE_ID,
            type_line="Instant",
        )
        c1 = sink.add_card(
            "c1",
            name="Gamma Brute",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Gamma",
            power=3,
            toughness=3,
        )
        c2 = sink.add_card(
            "c2",
            name="Sidekick",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Human",
            power=2,
            toughness=2,
        )
        opp_art = sink.add_card(
            "art",
            name="Signet",
            owner="p2",
            zone="battlefield",
            type_line="Artifact",
        )
        opp_cr = sink.add_card(
            "opp_c",
            name="Defender",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Wall",
            power=0,
            toughness=5,
        )

        # Insufficient teamwork power fails
        weak_decl = build_teamwork_declaration(sink, [c2.ref])
        self.assertIsInstance(weak_decl, TeamworkDeclaration)
        with self.assertRaises(ValueError):
            pay_hulk_smash_teamwork(sink, "p1", hs, weak_decl)

        # Sufficient teamwork power succeeds and taps both creatures
        decl = build_teamwork_declaration(sink, [c1.ref, c2.ref])
        paid = pay_hulk_smash_teamwork(sink, "p1", hs, decl)
        self.assertEqual(len(paid), 2)
        self.assertTrue(c1.tapped)
        self.assertTrue(c2.tapped)

        # Choice handler forces BOTH mode when teamwork_used=True
        handler = HulkSmashChoiceHandler()
        prep = handler.prepare(
            {
                "op": HULK_SMASH_OP,
                "p2_b5_21_version": 1,
                "_actor": "p1",
                "_source_ref": hs.ref,
                "teamwork_used": True,
                "artifact_target_ref": opp_art.ref,
                "source_creature_ref": c1.ref,
                "target_creature_ref": opp_cr.ref,
            },
            sink,
        )
        self.assertIsNone(prep.request)
        self.assertEqual(prep.continuation_effect["mode"], HULK_SMASH_MODE_BOTH)

        # Execute both modes even if c1 is later boosted (Layer 7c power at resolution)
        c1.annotations["power_mod"] = 1
        _code, details = execute_creation_intent(sink, prep.preparation_intents[0])
        self.assertTrue(details["artifact_destroyed"])
        self.assertEqual(opp_art.zone, "graveyard")
        self.assertTrue(details["bite_resolved"])
        self.assertEqual(details["damage_dealt"], 4)
        self.assertEqual(opp_cr.marked_damage, 4)

    def test_hulk_smash_partial_fizzle_and_bite_mode_p2_sb_201(self) -> None:
        sink = _FakeSink()
        c1 = sink.add_card(
            "c1",
            name="Hulk",
            owner="p1",
            zone="battlefield",
            type_line="Creature — Hero",
            power=5,
            toughness=5,
        )
        opp_cr = sink.add_card(
            "opp_c",
            name="Bear",
            owner="p2",
            zone="battlefield",
            type_line="Creature — Bear",
            power=2,
            toughness=2,
        )
        self.assertEqual(legal_hulk_smash_source_creatures(sink, "p1"), (c1.ref,))
        self.assertEqual(legal_hulk_smash_opponent_creatures(sink, "p1"), (opp_cr.ref,))

        # Artifact already gone -> CR 608.2b bite mode still resolves
        _code, details = execute_creation_intent(
            sink,
            HulkSmashIntent(
                actor="p1",
                source_ref="ref:hs",
                teamwork_used=True,
                mode=HULK_SMASH_MODE_BOTH,
                artifact_target_ref="ref:missing",
                source_creature_ref=c1.ref,
                target_creature_ref=opp_cr.ref,
                turn_sequence=1,
            ),
        )
        self.assertFalse(details["artifact_destroyed"])
        self.assertEqual(details["artifact_reason"], "not_on_battlefield")
        self.assertTrue(details["bite_resolved"])
        self.assertEqual(details["damage_dealt"], 5)
        self.assertEqual(opp_cr.marked_damage, 5)

        # Single mode choice prompt works
        handler = HulkSmashChoiceHandler()
        prep = handler.prepare(
            {"op": HULK_SMASH_OP, "p2_b5_21_version": 1, "_actor": "p1", "_source_ref": "ref:hs"},
            sink,
        )
        self.assertIsNotNone(prep.request)
        comp = handler.complete(
            prep.continuation_effect,
            {"mode": HULK_SMASH_MODE_BITE_DAMAGE, "source_creature_ref": c1.ref, "target_creature_ref": opp_cr.ref},
            sink,
        )
        self.assertEqual(comp.intents[0].mode, HULK_SMASH_MODE_BITE_DAMAGE)

    def test_jessica_jones_cost_stun_impulse_and_lki_p2_sb_201(self) -> None:
        sink = _FakeSink(turn_sequence=2)
        jj = sink.add_card(
            "jj",
            name=JESSICA_JONES_NAME,
            owner="p1",
            zone="battlefield",
            oracle_id=JESSICA_JONES_ORACLE_ID,
            type_line="Legendary Creature — Human Detective Hero",
            power=2,
            toughness=3,
            summoning_sick=True,
        )
        lib1 = sink.add_card("lib1", name="Bottom Card", owner="p1", zone="library", type_line="Land")
        lib2 = sink.add_card("lib2", name="Mid Card", owner="p1", zone="library", type_line="Instant")
        lib3 = sink.add_card("lib3", name="Top Card", owner="p1", zone="library", type_line="Creature")
        self.assertEqual(sink.players["p1"].zones["library"], [lib1.object_id, lib2.object_id, lib3.object_id])

        # Summoning sickness blocks activation
        with self.assertRaises(SemanticNodeError):
            activate_jessica_jones_ability(sink, "p1", jj)

        # Clear summoning sickness and pump power to 3 (Layer 7c)
        jj.annotations["summoning_sick"] = False
        jj.annotations["power_mod"] = 1
        intent = activate_jessica_jones_ability(sink, "p1", jj)
        self.assertTrue(jj.tapped)
        self.assertEqual(jj.counters.get(STUN_COUNTER_NAME), 1)
        self.assertEqual(intent.lki_power, 3)

        # Simulate Jessica Jones leaving the battlefield before resolution (LKI still 3)
        jj.zone = "graveyard"
        sink.players["p1"].zones["battlefield"].remove(jj.object_id)

        _code, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["exile_count"], 3)
        self.assertEqual(details["exiled_object_ids"], [lib3.object_id, lib2.object_id, lib1.object_id])
        self.assertEqual(lib3.zone, "exile")
        self.assertEqual(lib2.zone, "exile")
        self.assertEqual(lib1.zone, "exile")

        # CR 400.7 play permissions installed and consumable
        perms = jessica_jones_play_permissions(sink, "p1")
        self.assertEqual(len(perms), 3)
        self.assertTrue(consume_jessica_jones_play_permission(sink, "p1", lib3.ref))
        self.assertFalse(consume_jessica_jones_play_permission(sink, "p1", lib3.ref))
        self.assertEqual(len(jessica_jones_play_permissions(sink, "p1")), 2)

        # End-of-turn cleanup expires remaining permissions
        expired = cleanup_jessica_jones_permissions(sink, turn_sequence=2)
        self.assertEqual(expired, 3)
        self.assertEqual(len(jessica_jones_play_permissions(sink, "p1")), 0)

    def test_jessica_jones_stun_counter_untap_and_zero_power_p2_sb_201(self) -> None:
        sink = _FakeSink(turn_sequence=3)
        jj = sink.add_card(
            "jj",
            name=JESSICA_JONES_NAME,
            owner="p1",
            zone="battlefield",
            oracle_id=JESSICA_JONES_ORACLE_ID,
            type_line="Legendary Creature — Human Detective Hero",
            power=2,
            toughness=3,
            power_mod=-5,
        )
        lib_top = sink.add_card("lt", name="Mountain", owner="p1", zone="library", type_line="Basic Land — Mountain")

        intent = activate_jessica_jones_ability(sink, "p1", jj)
        self.assertTrue(jj.tapped)
        self.assertEqual(jj.counters.get(STUN_COUNTER_NAME), 1)

        # Negative power clamps to 0 cards exiled
        _code, details = execute_creation_intent(sink, intent)
        self.assertEqual(details["exile_count"], 0)
        self.assertEqual(lib_top.zone, "library")

        # Native stun counter replacement on untap removes the counter instead of untapping
        did_untap = untap_permanent(sink, jj, actor="p1", reason="untap_step")
        self.assertFalse(did_untap)
        self.assertTrue(jj.tapped)
        self.assertEqual(jj.counters.get(STUN_COUNTER_NAME, 0), 0)

        # Second untap now untaps her normally
        did_untap_2 = untap_permanent(sink, jj, actor="p1", reason="untap_step")
        self.assertTrue(did_untap_2)
        self.assertFalse(jj.tapped)

    def test_stack_effect_binding_p2_sb_201(self) -> None:
        sink = _FakeSink()
        jj = sink.add_card(
            "jj",
            name=JESSICA_JONES_NAME,
            owner="p1",
            zone="battlefield",
            oracle_id=JESSICA_JONES_ORACLE_ID,
            type_line="Legendary Creature — Human Detective Hero",
            power=2,
            toughness=3,
        )
        item = StackItem(
            ref="stk:1",
            stack_id="1",
            label=JESSICA_JONES_NAME,
            kind="activated_ability",
            controller="p1",
            source_object_id=jj.object_id,
            context={"effects": [{"op": JESSICA_JONES_OP, "p2_b5_21_version": 1}]},
        )
        bound = bind_p2_b5_21_effect(sink, item, item.context["effects"][0])
        self.assertIsNotNone(bound)
        self.assertEqual(bound["_actor"], "p1")
        self.assertEqual(bound["lki_power"], 2)
        self.assertEqual(bound["_source_ref"], jj.ref)

        # Also check top-level _bind_original_occurrence_result dispatch
        item_hs = StackItem(
            ref="stk:2",
            stack_id="2",
            label=HULK_SMASH_NAME,
            kind="spell",
            controller="p1",
            source_object_id=jj.object_id,
            context={
                "teamwork_used": True,
                "effects": [{"op": HULK_SMASH_OP, "p2_b5_21_version": 1}],
            },
        )
        _it, bound_hs = _bind_original_occurrence_result(sink, item_hs, item_hs.context["effects"][0])
        self.assertEqual(bound_hs["mode"], HULK_SMASH_MODE_BOTH)
        self.assertTrue(bound_hs["teamwork_used"])


if __name__ == "__main__":
    unittest.main()
