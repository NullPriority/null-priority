from __future__ import annotations
from quorune.rules.capabilities import read_capability_registry_document

from dataclasses import replace
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from common import ROOT
from test_qualified_zone_event_queries import query_record

from quorune import tap_state
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.activation_costs import FixedTapCostCandidate
from quorune.rules.capabilities import CapabilityRegistry, load_default_capability_registry
from quorune.rules.casting.additional_tap_costs import (
    TeamworkDeclaration,
    reject_unbound_cast_declarations,
    validate_fixed_tap_payment,
)
from quorune.rules.casting.costs import _finalize_option
from quorune.rules.evidence import CapabilityEvidenceError


def _load_registry():
    try:
        return load_default_capability_registry(), True
    except CapabilityEvidenceError:
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        return CapabilityRegistry(raw), False


def _card(object_id: str, ref: str, seat: str, type_line: str = "Creature — Bear",
          *, tapped: bool = True, phased_out: bool = False, counters=None,
          effective_type_line: str | None = None):
    return SimpleNamespace(
        object_id=object_id,
        ref=ref,
        printed_name=f"Card {ref}",
        logical_object_id=f"{object_id}@1",
        zone="battlefield",
        controller=seat,
        owner=seat,
        tapped=tapped,
        phased_out=phased_out,
        is_token=False,
        counters=dict(counters or {}),
        annotations={},
        source_continuity=None,
        monstrous_value=None,
        renowned=False,
        attacking=None,
        blocking=None,
        _type_line=effective_type_line or type_line,
    )


class _UntapHost:
    def __init__(self, seats: list[str], cards: list[SimpleNamespace]):
        self.active_seats = list(seats)
        players = {seat: SimpleNamespace(zones={"battlefield": []}) for seat in seats}
        card_map = {}
        for card in cards:
            card_map[card.object_id] = card
            players[card.controller].zones["battlefield"].append(card.object_id)
        self.state = SimpleNamespace(
            players=players,
            cards=card_map,
            tap_state_event_version=1,
            control_history_version=0,
            continuous_effects=[],
            active_player=seats[0],
            phase="precombat_main",
            step="main",
        )
        self.events: list[tuple[str, dict]] = []

    def _type_parts(self, type_line: str):
        main = type_line.split("—", 1)[0].split()
        return ({part.casefold() for part in main}, set(), set())

    def _effective_card_data(self, card):
        return {"type_line": card._type_line, "colors": (), "keywords": ()}

    def _semantic_event_sources(self, *, zones=None):
        return []

    def _log(self, actor, code, message, details=None, **kwargs):
        self.events.append((code, dict(details or {})))


class UntapAllCreaturesWaveB1cTests(unittest.TestCase):
    def test_untap_all_creatures_synchronizes_control_before_dispatch(self):
        tapped_creature = _card("c1", "C1", "A", tapped=True)
        animated = _card("c2", "C2", "B", type_line="Artifact", effective_type_line="Artifact Creature", tapped=True)
        stunned = _card("c3", "C3", "C", tapped=True, counters={"stun": 1})
        phased = _card("c4", "C4", "C", tapped=True, phased_out=True)
        untapped = _card("c5", "C5", "A", tapped=False)
        artifact = _card("c6", "C6", "D", type_line="Artifact", tapped=True)
        host = _UntapHost(["A", "B", "C", "D"], [tapped_creature, animated, stunned, phased, untapped, artifact])

        call_order: list[tuple[str, object]] = []

        def tracking_sync(h, *, reason):
            call_order.append(("sync", reason))
            return False

        def tracking_dispatch(h, cards, *, tapped, reason, declared_attacker=False):
            call_order.append(("dispatch", tuple(card.ref for card in cards), tapped))

        with patch.object(tap_state, "synchronize_control_effects", side_effect=tracking_sync), \
                patch.object(tap_state, "dispatch_tap_state_members", side_effect=tracking_dispatch), \
                patch("quorune.rules.untap_permissions.untap_is_permitted", return_value=True), \
                patch.object(tap_state, "plan_counter_removals") as plan_rem, \
                patch.object(tap_state, "commit_counter_removals") as commit_rem:
            result = tap_state.untap_all_creatures(host, actor="A", reason="test")

        self.assertEqual(["C1", "C2"], result)
        self.assertEqual(
            [
                ("sync", "simultaneous source tap states changed"),
                ("dispatch", ("C1", "C2"), False),
            ],
            call_order,
        )
        self.assertFalse(tapped_creature.tapped)
        self.assertFalse(animated.tapped)
        self.assertTrue(stunned.tapped)
        plan_rem.assert_called_once()
        commit_rem.assert_called_once()
        self.assertTrue(phased.tapped)
        self.assertFalse(untapped.tapped)
        self.assertTrue(artifact.tapped)
        self.assertEqual(["C1", "C2"], host.events[-1][1]["objects"])

    def test_untap_all_creatures_no_sync_or_dispatch_when_none_untap(self):
        stunned = _card("c1", "C1", "A", tapped=True, counters={"stun": 1})
        phased = _card("c2", "C2", "B", tapped=True, phased_out=True)
        host = _UntapHost(["A", "B"], [stunned, phased])
        with patch.object(tap_state, "synchronize_control_effects") as sync, \
                patch.object(tap_state, "dispatch_tap_state_members") as dispatch, \
                patch("quorune.rules.untap_permissions.untap_is_permitted", return_value=True), \
                patch.object(tap_state, "plan_counter_removals"), \
                patch.object(tap_state, "commit_counter_removals"):
            result = tap_state.untap_all_creatures(host, actor="A", reason="test")
        self.assertEqual([], result)
        sync.assert_not_called()
        dispatch.assert_not_called()
        self.assertTrue(stunned.tapped)
        self.assertTrue(phased.tapped)


class GrantedKeywordEventWaveB1cTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.registry, cls.evidence_verified = _load_registry()

    def compile(self, text):
        record = replace(query_record(text), type_line="Artifact — Equipment", keywords=())
        return compile_oracle_card(record, capability_registry=self.registry)

    def test_oxford_comma_repeated_grants_produce_distinct_slots(self):
        for body, event in (
            ("afflict 1, afflict 2, and afflict 3", "creature.becomes_blocked"),
            ("annihilator 1, annihilator 2, and annihilator 1", "creature.attacks"),
            ("provoke, provoke, and provoke", "creature.attacks"),
            ("ingest, ingest, and ingest", "damage.dealt.self"),
        ):
            with self.subTest(body=body):
                text = "Creatures you control have " + body + "."
                ir = self.compile(text)
                nodes = [n for face in ir.faces for n in face.nodes]
                inner = [n for n in nodes if n.kind == "granted_triggered_ability"]
                outer = [n for n in nodes if n.kind == "static_ability"]
                if self.evidence_verified:
                    self.assertEqual("exact", ir.status, text)
                    self.assertEqual([event] * 3, [n.event for n in inner])
                    self.assertEqual(3, len(outer))
                    self.assertEqual(3, len({n.node_id for n in outer}))
                    self.assertEqual(3, len({n.node_id for n in inner}))
                    self.assertEqual(3, len({repr(n.handlers) for n in outer}))
                    self.assertEqual([text] * 3, [n.text for n in outer])
                else:
                    self.assertNotEqual("exact", ir.status, text)
                self.assertEqual(ir.faces, self.compile(text).faces)

    def test_splitter_handles_oxford_comma_and_expanded_prefixes(self):
        from quorune.compiler import granted_keyword_event_nodes as mod
        from quorune.compiler.ir_model import SourceSpan

        # Exercise the splitter directly with a stub _compile_keyword_grant so
        # this test also validates splitting independently of the coordinator's
        # capability-evidence fingerprint.
        calls = []

        def fake_compile(**kwargs):
            calls.append((kwargs["node_id"], kwargs["material_line"]))
            return (kwargs["node_id"], kwargs["material_line"])

        span = SourceSpan(start=0, end=10, line=1)
        common = dict(
            record=None, face_id="front", node_id="front:n1", line="stub", span=span,
            source_name="Source", trusted_mechanics=frozenset(),
            capability_registry=None, capability_profile="commander_review", residuals=[],
            effect_template=None, trigger_effect_template=None, material_line_for=lambda x: x,
        )
        with patch.object(mod, "_compile_keyword_grant", side_effect=fake_compile):
            for text, expected in (
                (
                    "Creatures you control have afflict 1, afflict 2, and afflict 3.",
                    [
                        ("front:n1:quoted-ability:1", "Creatures you control have afflict 1."),
                        ("front:n1:quoted-ability:2", "Creatures you control have afflict 2."),
                        ("front:n1:quoted-ability:3", "Creatures you control have afflict 3."),
                    ],
                ),
                (
                    "Other creatures you control have provoke and provoke.",
                    [
                        ("front:n1:quoted-ability:1", "Other creatures you control have provoke."),
                        ("front:n1:quoted-ability:2", "Other creatures you control have provoke."),
                    ],
                ),
                (
                    "Artifact creatures you control have ingest, ingest, and ingest.",
                    [
                        ("front:n1:quoted-ability:1", "Artifact creatures you control have ingest."),
                        ("front:n1:quoted-ability:2", "Artifact creatures you control have ingest."),
                        ("front:n1:quoted-ability:3", "Artifact creatures you control have ingest."),
                    ],
                ),
                (
                    "Creature tokens you control have annihilator 1 and annihilator 2.",
                    [
                        ("front:n1:quoted-ability:1", "Creature tokens you control have annihilator 1."),
                        ("front:n1:quoted-ability:2", "Creature tokens you control have annihilator 2."),
                    ],
                ),
                (
                    "All creatures have afflict 1 and afflict 2.",
                    [
                        ("front:n1:quoted-ability:1", "All creatures have afflict 1."),
                        ("front:n1:quoted-ability:2", "All creatures have afflict 2."),
                    ],
                ),
            ):
                calls.clear()
                result = mod.compile_granted_keyword_event_nodes(**common, material_line=text)
                self.assertIsNotNone(result, text)
                self.assertEqual(expected, calls, text)

            # Anthems / conditionals / malformed lists must NOT split into multiple grants.
            for text in (
                "Other creatures you control get +1/+1 and have afflict 1 and afflict 2.",
                "As long as you control an artifact, creatures you control have afflict 1 and afflict 2.",
                "Creatures you control have afflict 1, , afflict 2.",
                "Creatures you control have provoke;; provoke.",
                "Creatures you control have ingest and and ingest.",
                "Creatures you control have afflict 1, afflict 2,.",
                "Creatures you control have provoke and ingest.",
                "Creatures you control have afflict 1 and afflict 21.",
            ):
                calls.clear()
                result = mod.compile_granted_keyword_event_nodes(**common, material_line=text)
                self.assertTrue(result is None or len(calls) == 1, (text, calls))

    def test_frenzy_and_poisonous_repeated_grants_compile_exact(self):
        for body, event in (
            ("frenzy 1 and frenzy 2", "creature.unblocked"),
            ("poisonous 1 and poisonous 2", "damage.dealt.self"),
        ):
            with self.subTest(body=body):
                text = "Creatures you control have " + body + "."
                ir = self.compile(text)
                nodes = [n for face in ir.faces for n in face.nodes]
                inner = [n for n in nodes if n.kind == "granted_triggered_ability"]
                outer = [n for n in nodes if n.kind == "static_ability"]
                if self.evidence_verified:
                    self.assertEqual("exact", ir.status, text)
                    self.assertEqual([event, event], [n.event for n in inner])
                    self.assertEqual(2, len(outer))
                    self.assertEqual(2, len({n.node_id for n in outer}))
                    self.assertEqual(2, len({n.node_id for n in inner}))
                    self.assertNotEqual(outer[0].handlers, outer[1].handlers)
                else:
                    self.assertNotEqual("exact", ir.status, text)
                self.assertEqual(ir.faces, self.compile(text).faces)


class AdditionalTapCostWaveB1cTests(unittest.TestCase):
    def test_rejects_alias_keys_namespaces_camelcase_and_set_containers(self):
        claims = (
            ({"op": "teamwork"}, "Teamwork"),
            ({"template_id": "casting/additional/teamwork"}, "Teamwork"),
            ({"handler_id": "casting::teamwork"}, "Teamwork"),
            ({"method": "usedTeamwork"}, "Teamwork"),
            ({"cost_kind": "usingTeamworkCount"}, "Teamwork"),
            ({"payment_kind": "alt/beam_me_up"}, "Beam me up"),
            ({"payment_method": "BeamMeUpReturn"}, "Beam me up"),
            ({"source_kind": "kicker::sticker_kicker"}, "Sticker kicker"),
            ({"keyword": "StickerKicker"}, "Sticker kicker"),
            ({"mode": "stickerKickerCost"}, "Sticker kicker"),
            ({"predicate": "cast.used_teamwork"}, "Teamwork"),
            ({"parameter": "using_teamwork_count"}, "Teamwork"),
            ({"param": "beam_me_up"}, "Beam me up"),
            ({"rule": "sticker-kicker"}, "Sticker kicker"),
            ({"rule_id": "casting/beam-me-up:1"}, "Beam me up"),
        )
        for claim, expected in claims:
            with self.subTest(claim=claim):
                with self.assertRaisesRegex(ValueError, expected):
                    reject_unbound_cast_declarations(claim)
                with self.assertRaisesRegex(ValueError, expected):
                    validate_fixed_tap_payment(None, "A", None, claim)
                for hint in (False, True):
                    self.assertIsNone(
                        _finalize_option(
                            None, "A", None, {}, None, [claim], [], {},
                            hint=hint, spend_context=None, has_x=False, cast_type_line=None,
                        )
                    )

        # Cyclic reference and opaque/free-text fields stay safe.
        cyclic: dict[str, object] = {"label": "Teamwork", "id": "cast+offspring:teamwork"}
        cyclic["self"] = cyclic
        cyclic["targets"] = ["teamwork", "beam_me_up", "sticker_kicker"]
        self.assertEqual((), validate_fixed_tap_payment(None, "A", None, cyclic))

        # Nested mapping inside a tuple alongside a frozenset is traversed.
        nested = {"choices": frozenset({("meta", "ok")}), "extra": ({"op": "beam_me_up"},)}
        with self.assertRaisesRegex(ValueError, "Beam me up"):
            reject_unbound_cast_declarations(nested)

    def test_teamwork_declaration_edge_cases(self):
        zero = TeamworkDeclaration(0, True, ())
        with self.assertRaises(ValueError):
            TeamworkDeclaration(True, True, ())  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            zero.conditional_targets("B", required=1)  # type: ignore[arg-type]

        spell = SimpleNamespace(object_id="s1", ref="S1")
        dragon = _card("d1", "D1", "A", tapped=False)
        phased = _card("p1", "P1", "A", tapped=False, phased_out=True)
        stats = {"d1": 4, "p1": 4}
        host = _UntapHost(["A"], [dragon, phased])
        host._numeric_stat = lambda oid, stat: stats[oid]

        with patch("quorune.rules.casting.source_placement.prospective_sacrifice_read_host", return_value=host):
            # Zero threshold declared with zero creatures is valid (CR 702.194a).
            self.assertEqual((), zero.payment(host, "A", spell))
            # Phased-out creature is excluded from legal candidates.
            phased_decl = TeamworkDeclaration(
                1, True, (FixedTapCostCandidate(phased.object_id, phased.ref, phased.logical_object_id),),
            )
            with self.assertRaises(ValueError):
                phased_decl.payment(host, "A", spell)
            # Live creature with sufficient power succeeds.
            dragon_decl = TeamworkDeclaration(
                4, True, (FixedTapCostCandidate(dragon.object_id, dragon.ref, dragon.logical_object_id),),
            )
            self.assertEqual((dragon,), dragon_decl.payment(host, "A", spell))
            # Threshold strictly above power fails.
            too_high = TeamworkDeclaration(
                5, True, (FixedTapCostCandidate(dragon.object_id, dragon.ref, dragon.logical_object_id),),
            )
            with self.assertRaises(ValueError):
                too_high.payment(host, "A", spell)
