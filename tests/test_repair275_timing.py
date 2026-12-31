import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import patch

from quorune.rules.casting import proposal as owner
from quorune.semantic_runtime import static_cast_rules as rules
from quorune.cast_timing import CastTimingPermission, cast_timing_is_legal


class TimingTests(unittest.TestCase):
    def test_repair275_timing_TimingTests_private(self):
        card = NS(zone="exile", object_id="x", logical_object_id="l", annotations={},
                  face_down=True, known_to={"A"}, revealed_to=set(), ref="card:9")
        host = NS(state=NS(cards={"x": card}), _resolve_object=lambda *a, **k: card,
                  card_record=lambda c: self.fail("private lookup"))
        for seat in "BCD":
            result = owner.build_cast_offer(host, seat, card, resolving_payment="free")
            self.assertEqual(result.reason, "zone_permission")
            with self.assertRaises(owner.CastProposalError):
                owner._resolve_cast_source(host, owner.CastProposalRequest(seat, card.ref, ("exile",),
                                                                         authorized_from_zone="exile"))
        req = owner.CastProposalRequest("A", card.ref, ("exile",), authorized_from_zone="exile")
        self.assertIs(owner._resolve_cast_source(host, req), card)
        card.known_to.clear()
        with self.assertRaises(owner.CastProposalError):
            owner._resolve_cast_source(host, req)

    def test_joint(self):
        source = NS(ref="card:9", logical_object_id="obj")
        req = owner.CastProposalRequest.from_submission("A", {"card": source.ref, "x": 1})
        role = owner.AnnouncementRole.begin(req, source, "d", ("B", "C", "D"),
                                            (("modes", False), ("modes", True)))
        seats = ("A", "B", "D")
        self.assertEqual(role.prompt("A", active=seats), ("opponent", ("B", "D")))
        with self.assertRaises(ValueError):
            role.answer("A", role.cursor, seats, "opponent", "C")
        role = role.answer("A", role.cursor, seats, "opponent", "B")
        self.assertIsNone(role.prompt("B"))
        role = role.answer("A", role.cursor, seats, "modes", ["one"])
        role = role.answer("B", role.cursor, seats, "modes", ["two"])
        self.assertEqual(role.bind(req, source, "d", seats).modes, ("one", "two"))
        with self.assertRaises(ValueError):
            role.bind(replace(req, x_value=True), source, "d", seats)

    def test_duplicates(self):
        desc = dict(handler_id=rules.SPLIT_SECOND_HANDLER_ID, schema_version=1,
                    event=rules.STATIC_CAST_RULE_EVENT)
        program = NS(handlers=[desc])
        stack = [NS(kind="spell", card_object_id="x", controller="A", chosen_face=None)]
        host = NS(state=NS(stack=stack, cards={"x": NS(zone="stack")}),
                  semantics=NS(runtime_handler_programs_for_oracle=lambda *a, **k: [program]),
                  semantic_program_is_current_trusted=lambda p: True,
                  card_record=lambda c: NS(oracle_id="id"))
        with patch.object(rules, "program_matches_face", return_value=True):
            self.assertTrue(rules.split_second_is_active(host))
            program.handlers.append(desc.copy())
            self.assertTrue(rules.split_second_is_active(host))
            program.handlers[1]["schema_version"] = True
            with self.assertRaises(rules.SemanticNodeError):
                rules.split_second_is_active(host)
            stack.clear()
            self.assertFalse(rules.split_second_is_active(host))

    def test_flash(self):
        state = NS(config=NS(strict_timing=True), active_player="B", priority_player="A", stack=[])
        card = NS(zone="graveyard")
        permission = CastTimingPermission()
        with patch.object(owner, "compiled_cast_timing_permissions", return_value=(permission,)), \
             patch("quorune.compiled_cast_timing.owned_off_battlefield_flash_permissions",
                   return_value=(permission,)), \
             patch.object(owner, "compiled_sneak_timing_permissions", return_value=()), \
             patch("quorune.rules.tap_creatures_flash_cost.tap_permanents_flash_permission",
                   return_value=()), \
             patch.object(owner, "static_cast_timing_permissions", return_value=()), \
             patch.object(owner, "_temporary_spell_permissions", return_value=()):
            permissions = owner._combined_cast_timing_permissions(
                NS(state=state), "A", card, face=None, face_name=None, face_down=False,
                include_offering=False)
        self.assertEqual(permissions, (permission,))
        self.assertTrue(cast_timing_is_legal(state, "A", "Creature", permissions))
        self.assertFalse(cast_timing_is_legal(state, "A", "Creature"))
