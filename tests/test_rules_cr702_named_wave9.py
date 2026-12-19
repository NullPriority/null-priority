"""Wave 9 hermetic witness tests for CR 701.3c, 701.17b, 701.19b/c, 702.54b/c, 702.122d/e."""

from __future__ import annotations

from types import SimpleNamespace
import unittest
from unittest.mock import patch

from quorune.ability_fragment_primitives import CANT_CREW_VEHICLES_KIND, CrewProhibitionSpec
from quorune.attachments import attach_objects, attach_to_player
from quorune.bloodthirst import BloodthirstSpec
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.crew import (
    CREW_HANDLER_ID,
    RESOLVED_CREW_CAPABILITY,
    RESOLVED_CREW_EVENT,
    crew_candidates,
    dispatch_resolved_crew,
)
from quorune.destruction_replacement_options import (
    DestructionReplacementSubject,
    destruction_replacement_options,
)
from quorune.errors import GameRuleError
from quorune.milling import MillRequest, prepare_mill
from quorune.model import CardInstance, PlayerState
from quorune.regeneration import (
    AURA_PROHIBITS_REGENERATION,
    AURA_REGENERATES,
    RegenerationSource,
    apply_regeneration_replacement,
    create_regeneration_shield,
    current_regeneration_sources,
    validate_regeneration_replacement,
)
from quorune.rules.activation.mill_library_cost import _cost_request
from quorune.semantic_runtime.conditional_entry_counters import VariableBloodthirstHandler


def _card(oid: str, owner: str = "A", *, zone: str = "battlefield", ref: str | None = None,
          logical_object_id: str | None = None, zone_timestamp: int = 1, regeneration_shields: int = 0):
    c = CardInstance(
        object_id=oid,
        owner=owner,
        controller=owner,
        zone=zone,
        ref=ref or f"C:{oid}",
        printed_name=oid,
        oracle_id=f"oracle-{oid}",
    )
    c.zone_timestamp = zone_timestamp
    c.regeneration_shields = regeneration_shields
    c.tapped = False
    c.marked_damage = 0
    c.deathtouch_damage = False
    c.phased_out = False
    return c


class Wave9Cr701And702Tests(unittest.TestCase):
    def test_cr702w9_attach_assigns_new_timestamp_on_retarget_only(self):
        aura = _card("aura", zone_timestamp=10)
        c1 = _card("c1", zone_timestamp=1)
        c2 = _card("c2", zone_timestamp=2)
        p_b = PlayerState(seat="B", name="B")
        p_b.in_game = True
        cards = {"aura": aura, "c1": c1, "c2": c2}
        players = {"B": p_b}

        t1 = attach_objects(cards, aura, c1, source_timestamp=20, players=players)
        self.assertTrue(t1.changed)
        self.assertEqual(20, aura.zone_timestamp)
        self.assertEqual("c1", aura.attached_to)
        self.assertEqual(["aura"], c1.attachments)

        # Re-attaching to the same target keeps timestamp unchanged (CR 701.3c).
        t_same = attach_objects(cards, aura, c1, source_timestamp=25, players=players)
        self.assertFalse(t_same.changed)
        self.assertEqual(20, aura.zone_timestamp)

        # Moving to a different object assigns the new timestamp.
        t2 = attach_objects(cards, aura, c2, source_timestamp=30, players=players)
        self.assertTrue(t2.changed)
        self.assertEqual(30, aura.zone_timestamp)
        self.assertEqual([], c1.attachments)
        self.assertEqual(["aura"], c2.attachments)

        # Moving to a player also assigns a new timestamp.
        t3 = attach_to_player(cards, players, aura, "B", source_timestamp=40)
        self.assertTrue(t3.changed)
        self.assertEqual(40, aura.zone_timestamp)
        self.assertEqual([], c2.attachments)
        self.assertEqual(["aura"], p_b.attachments)

    def test_cr702w9_mill_truncates_instruction_and_rejects_excess_cost(self):
        c1 = _card("lib1", zone="library")
        c2 = _card("lib2", zone="library")
        p_a = PlayerState(seat="A", name="A")
        p_a.in_game = True
        p_a.zones["library"] = ["lib1", "lib2"]
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": p_a}, cards={"lib1": c1, "lib2": c2}),
            _require_seat=lambda seat, in_game=False: None,
        )

        # Instruction to mill 5 with 2 cards mills only the 2 cards (CR 701.17b).
        plan = prepare_mill(host, MillRequest(actor="A", player="A", count=5, reason="effect"))
        self.assertEqual(("lib2", "lib1"), tuple(x.object_id for x in plan.top_first))
        self.assertEqual(5, plan.amount)

        # Cost to mill 1 succeeds with 2 cards, fails with empty library (CR 701.17b).
        self.assertEqual(1, _cost_request(host, "A", 1).count)
        p_a.zones["library"] = []
        with self.assertRaises(GameRuleError):
            _cost_request(host, "A", 1)

    def test_cr702w9_static_regeneration_replaces_repeatedly_without_consuming_shields(self):
        aura = _card("aura")
        creature = _card("creature", regeneration_shields=0)
        creature.attachments = ["aura"]
        aura.attached_to = "creature"
        cards = {"aura": aura, "creature": creature}
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, control_history_version=None, control_effects=()),
            _effective_card_data=lambda c, ignore_face_down=False: (
                {"type_line": "Enchantment — Aura", "keywords": [AURA_REGENERATES]}
                if c.object_id == "aura" else {"type_line": "Creature"}
            ),
            _log=lambda *args, **kwargs: None,
            _remove_object_from_combat=lambda card, reason: False,
        )
        sources = current_regeneration_sources(host, creature, {})
        self.assertEqual(1, len(sources))
        self.assertFalse(sources[0].prohibits)
        static_src = sources[0]

        subject = DestructionReplacementSubject(
            "creature", creature.ref, creature.logical_object_id, "A", "A",
            regeneration_shields=0, regeneration_sources=sources,
        )
        self.assertTrue(subject.allows_regeneration(event_prohibited=False))
        self.assertIn("static_regeneration:" + aura.logical_object_id, subject.static_replacements())

        # Applying static regeneration twice does not consume any shield (CR 701.19b).
        for _ in range(2):
            creature.tapped = False
            creature.marked_damage = 3
            apply_regeneration_replacement(
                host, "creature", actor="A", reason="destroy",
                logical_object_id=creature.logical_object_id,
                expected_shields=0, static_source=static_src,
            )
            self.assertTrue(creature.tapped)
            self.assertEqual(0, creature.marked_damage)
            self.assertEqual(0, creature.regeneration_shields)

    def test_cr702w9_regeneration_prohibition_keeps_shield_creation_separate(self):
        aura_grant = _card("aura_grant")
        aura_ban = _card("aura_ban")
        creature = _card("creature", regeneration_shields=0)
        creature.attachments = ["aura_grant", "aura_ban"]
        aura_grant.attached_to = "creature"
        aura_ban.attached_to = "creature"
        cards = {"aura_grant": aura_grant, "aura_ban": aura_ban, "creature": creature}
        logs = []
        host = SimpleNamespace(
            state=SimpleNamespace(cards=cards, control_history_version=None, control_effects=()),
            _effective_card_data=lambda c, ignore_face_down=False: (
                {"type_line": "Enchantment — Aura", "keywords": [AURA_REGENERATES]}
                if c.object_id == "aura_grant"
                else {"type_line": "Enchantment — Aura", "keywords": [AURA_PROHIBITS_REGENERATION]}
                if c.object_id == "aura_ban" else {"type_line": "Creature"}
            ),
            _log=lambda *args, **kwargs: logs.append(args[1]),
            _remove_object_from_combat=lambda card, reason: False,
        )

        # Creating a regeneration shield is allowed even under prohibition (CR 701.19c).
        create_regeneration_shield(
            host, creature.ref, actor="A", reason="activated", logical_object_id=creature.logical_object_id
        )
        self.assertEqual(1, creature.regeneration_shields)
        self.assertIn("permanent.regeneration.created", logs)

        sources = current_regeneration_sources(host, creature, {})
        subject = DestructionReplacementSubject(
            "creature", creature.ref, creature.logical_object_id, "A", "A",
            regeneration_shields=1, regeneration_sources=sources,
        )
        self.assertTrue(subject.regeneration_prohibited)
        self.assertFalse(subject.allows_regeneration(event_prohibited=False))
        self.assertFalse(subject.allows_regeneration(event_prohibited=True))
        self.assertEqual({}, subject.static_replacements())

        ban_source = RegenerationSource(
            ContinuousObjectIdentity("aura_ban", aura_ban.logical_object_id),
            ContinuousObjectIdentity("creature", creature.logical_object_id),
            prohibits=True,
        )
        with self.assertRaises(ValueError):
            validate_regeneration_replacement(
                host, "creature", actor="A", reason="destroy",
                logical_object_id=creature.logical_object_id,
                expected_shields=1, static_source=ban_source,
            )
        # Event-level prohibition ("can't be regenerated") also blocks regeneration options.
        opts = destruction_replacement_options(
            (subject,), (), batch_id="b1", apnap_order=("A",),
            cause="effect", regeneration_prohibited=True,
        )
        self.assertEqual((), opts.effects)

    def test_cr702w9_bloodthirst_x_and_multiple_instances(self):
        bx = BloodthirstSpec.parse("Bloodthirst X")
        self.assertIsNotNone(bx)
        self.assertEqual("702.54b", bx.handler_descriptor()["rule_id"])
        self.assertEqual(7, bx.entry_amount(7))
        self.assertEqual(0, bx.entry_amount(0))
        with self.assertRaises(ValueError):
            bx.entry_amount(None)
        handler = VariableBloodthirstHandler()
        self.assertIn("702.54b", handler.rule_references)
        self.assertIn("702.54c", handler.rule_references)

        # Multiple independent Bloodthirst instances each carry their own descriptor (CR 702.54c).
        b1 = BloodthirstSpec.parse("Bloodthirst 1")
        b2 = BloodthirstSpec.parse("Bloodthirst 2")
        self.assertEqual(1, b1.entry_amount(5))
        self.assertEqual(2, b2.entry_amount(5))
        self.assertEqual(3, b1.entry_amount(5) + b2.entry_amount(5))

    def test_cr702w9_crew_prohibition_and_resolved_crew_event(self):
        vehicle = _card("veh")
        pilot_ok = _card("ok")
        pilot_banned = _card("banned")
        p_a = PlayerState(seat="A", name="A")
        p_a.in_game = True
        p_a.zones["battlefield"] = ["veh", "ok", "banned"]
        cards = {"veh": vehicle, "ok": pilot_ok, "banned": pilot_banned}

        def _data(c):
            if c.object_id == "veh":
                return {"type_line": "Artifact — Vehicle", "ability_fragments": ()}
            if c.object_id == "banned":
                return {
                    "type_line": "Creature",
                    "power": "3",
                    "toughness": "3",
                    "ability_fragments": ({"kind": CANT_CREW_VEHICLES_KIND, "value": CrewProhibitionSpec().to_dict()},),
                }
            return {"type_line": "Creature", "power": "2", "toughness": "2", "ability_fragments": ()}

        dispatched = []
        program = SimpleNamespace(handlers=({"handler_id": CREW_HANDLER_ID},))
        host = SimpleNamespace(
            state=SimpleNamespace(players={"A": p_a}, cards=cards, turn_history=None),
            semantics=SimpleNamespace(get=lambda key: program if key == "crew:1" else None),
            _effective_card_data=_data,
            _type_parts=lambda line: (
                {"artifact"} if "Artifact" in line else {"creature"},
                {"vehicle"} if "Vehicle" in line else set(),
                set(),
            ),
            _dispatch_semantic_event=lambda name, ctx: dispatched.append((name, ctx)),
        )

        # CR 702.122d: creature with can't-crew-Vehicles is excluded from Vehicle crew candidates.
        cands = crew_candidates(host, "A", vehicle)
        self.assertEqual(("ok",), tuple(c.object_id for c in cands))

        # CR 702.122e: resolving a Crew ability publishes vehicle.crewed.
        item = SimpleNamespace(
            kind="activated_ability",
            semantic_key="crew:1",
            source_object_id="veh",
            ref="S:1",
            context={"source_logical_object_id": vehicle.logical_object_id},
        )
        with patch("quorune.rules.event_subscriptions.event_has_capability_subscriber",
                   side_effect=lambda _h, ev, cap: ev == RESOLVED_CREW_EVENT and cap == RESOLVED_CREW_CAPABILITY):
            dispatch_resolved_crew(host, item)
        self.assertEqual(1, len(dispatched))
        self.assertEqual(RESOLVED_CREW_EVENT, dispatched[0][0])
        self.assertEqual(vehicle.ref, dispatched[0][1]["card"])
