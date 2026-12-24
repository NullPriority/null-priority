"""Stage B live runtime, privacy, LKI, and ruling tests for Zara, Renegade Recruiter."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
import unittest

from quorune.carddb import CardDatabase
from quorune.entity_models import StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.replacement.immutable import FrozenMap
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.p2_b1_w02 import CAP_ZARA_RENEGADE_RECRUITER
from quorune.semantic_choices.defending_hand_sneak_attack import (
    ZaraAttackChoiceHandler,
    ZaraAttackRecipientChoiceHandler,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.creation_execution import (
    CREATION_INTENT_TYPES,
    execute_creation_intent,
)
from quorune.semantic_runtime.defending_hand_sneak_attack import (
    ZARA_ATTACK_HANDLER_ID,
    ZARA_ATTACK_OP,
    ZARA_RECIPIENT_HANDLER_ID,
    ZARA_RECIPIENT_OP,
    ZARA_RETURN_HANDLER_ID,
    ZARA_RETURN_OP,
    ZaraDelayedReturnHandler,
    ZaraDelayedReturnIntent,
    ZaraSneakAttackEntryIntent,
    bind_zara_attack_trigger,
)
from common import resolve_pinned_card_db

REPO_ROOT = Path(__file__).resolve().parent.parent
FRAGMENT_PATH = REPO_ROOT / "tests" / "fixtures" / "cap-fragments" / "zara_renegade_recruiter.json"
PROFILE = "commander_review"


def _registry_with_zara_fragment(base: CapabilityRegistry) -> CapabilityRegistry:
    raw = read_capability_registry_document(REPO_ROOT / "quorune" / "rules" / "capability-registry.json")
    frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    caps = raw["capabilities"]
    template = next(
        c for c in (caps if isinstance(caps, list) else caps.values()) if c.get("status") == "trusted"
    )
    existing_ids = {entry["id"] for entry in caps} if isinstance(caps, list) else set(caps)
    for entry in frag["capabilities"]:
        promoted = dict(template)
        promoted["id"] = entry["id"]
        promoted["version"] = entry["version"]
        promoted["status"] = "trusted"
        promoted["official_rules"] = list(entry["official_rules"])
        promoted["supported_profiles"] = list(entry["supported_profiles"])
        promoted["dependencies"] = list(entry["dependencies"])
        promoted["implementation_components"] = list(entry["implementation_components"])
        promoted["blockers"] = []
        tests = list(entry["tests"])
        for field in (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        ):
            promoted[field] = tests
        if entry["id"] in existing_ids:
            continue
        if isinstance(caps, list):
            caps.append(promoted)
        else:
            caps[entry["id"]] = promoted
        existing_ids.add(entry["id"])
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(base.evidence_fingerprint)
    return reg


class _FakeRow:
    def __init__(
        self,
        *,
        ref: str,
        object_id: str,
        logical_object_id: str,
        owner: str,
        controller: str,
        zone: str,
        types: tuple[str, ...],
        phased_out: bool = False,
    ) -> None:
        self.ref = ref
        self.object_id = object_id
        self.logical_object_id = logical_object_id
        self.owner = owner
        self.controller = controller
        self.zone = zone
        self.types = types
        self.phased_out = phased_out


class _FakeQuery:
    def __init__(self, rows: list[_FakeRow], active_seats: tuple[str, ...] = ("p1", "p2", "p3")) -> None:
        self._rows = list(rows)
        self.active_seats = active_seats

    def objects(self, *, zones: tuple[str, ...] = (), owner: str | None = None, controller: str | None = None):
        for row in self._rows:
            if zones and row.zone not in zones:
                continue
            if owner is not None and row.owner != owner:
                continue
            if controller is not None and row.controller != controller:
                continue
            yield row

    def object(self, ref: str, *, zones: tuple[str, ...] = ()):
        for row in self._rows:
            if row.ref != ref:
                continue
            if zones and row.zone not in zones:
                continue
            return row
        return None


class _FakeGameState:
    def __init__(self, cards: dict[str, Any], stack: list[StackItem], seats: tuple[str, ...]) -> None:
        self.cards = cards
        self.stack = stack
        self.turn_sequence = 1
        self.delayed_triggers: list[Any] = []
        self.players = {
            seat: SimpleNamespace(seat=seat, in_game=True, zones={"hand": [], "battlefield": []})
            for seat in seats
        }
        self.combat = SimpleNamespace(attackers={})
        self.teams = {seat: seat for seat in seats}
        self.turn_order = list(seats)


class ZaraRenegadeRecruiterTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.base_reg = load_default_capability_registry()
        cls.frag_reg = _registry_with_zara_fragment(cls.base_reg)

    def _compile(self, reg: CapabilityRegistry):
        card = self.db.lookup("Zara, Renegade Recruiter")
        return compile_oracle_card(card, capability_registry=reg, capability_profile=PROFILE)

    def test_compiler_fail_closed_and_exact_with_fragment(self) -> None:
        from tests.common import registry_without_capability

        base_ir = self._compile(registry_without_capability(CAP_ZARA_RENEGADE_RECRUITER))
        self.assertEqual(base_ir.status, "partial")
        nodes = base_ir.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertTrue(nodes[0].exact)
        self.assertFalse(nodes[1].exact)
        self.assertIn(CAP_ZARA_RENEGADE_RECRUITER, nodes[1].capability_dependencies)

        frag_ir = self._compile(self.frag_reg)
        self.assertEqual(frag_ir.status, "exact")
        self.assertTrue(all(n.exact for n in frag_ir.faces[0].nodes))
        self.assertTrue(nodes[1].lowerable)
        self.assertEqual(nodes[1].effects[0]["op"], ZARA_ATTACK_OP)

    def test_default_registries_wire_zara_handlers_and_intents(self) -> None:
        choice_registry = default_semantic_choice_registry()
        self.assertIsNotNone(choice_registry.handler_for_operation(ZARA_ATTACK_OP))
        self.assertEqual(choice_registry.handler_for_operation(ZARA_ATTACK_OP).handler_id, ZARA_ATTACK_HANDLER_ID)
        self.assertIsNotNone(choice_registry.handler_for_operation(ZARA_RECIPIENT_OP))
        self.assertEqual(choice_registry.handler_for_operation(ZARA_RECIPIENT_OP).handler_id, ZARA_RECIPIENT_HANDLER_ID)

        runtime_registry = default_semantic_handler_registry()
        return_desc = runtime_registry.describe(ZARA_RETURN_OP)
        self.assertIsNotNone(return_desc)
        self.assertEqual(return_desc["handler_id"], ZARA_RETURN_HANDLER_ID)

        self.assertIn(ZaraSneakAttackEntryIntent, CREATION_INTENT_TYPES)
        self.assertIn(ZaraDelayedReturnIntent, CREATION_INTENT_TYPES)

    def test_bind_zara_attack_trigger_resolves_player_and_planeswalker_defender(self) -> None:
        zara = SimpleNamespace(
            object_id="obj-zara",
            ref="P1",
            logical_object_id="log-zara",
            controller="p1",
        )
        jace = SimpleNamespace(
            object_id="obj-jace",
            ref="P2-PW",
            logical_object_id="log-jace",
            controller="p3",
        )
        state = _FakeGameState(cards={"obj-zara": zara, "obj-jace": jace}, stack=[], seats=("p1", "p2", "p3"))
        host = SimpleNamespace(
            state=state,
            active_seats=("p1", "p2", "p3"),
            _resolve_object=lambda _actor, ref, zones=None: jace if ref == "P2-PW" else None,
        )

        # Attacking a player directly.
        item_player = StackItem(
            stack_id="st-1",
            ref="S1",
            kind="triggered_ability",
            controller="p1",
            label="Zara trigger",
            source_object_id="obj-zara",
            context={"currently_resolving": True, "defender": "p2"},
        )
        bound = bind_zara_attack_trigger(host, item_player, {"op": ZARA_ATTACK_OP})
        self.assertEqual(bound["defending_player"], "p2")
        self.assertEqual(bound["player"], "p1")
        self.assertEqual(bound["source_object_id"], "obj-zara")

        # Ruling 65045: attacking a planeswalker resolves its controller as defending player.
        item_pw = StackItem(
            stack_id="st-2",
            ref="S2",
            kind="triggered_ability",
            controller="p1",
            label="Zara trigger",
            source_object_id="obj-zara",
            context={"currently_resolving": True, "defender": "P2-PW"},
        )
        bound_pw = bind_zara_attack_trigger(host, item_pw, {"op": ZARA_ATTACK_OP})
        self.assertEqual(bound_pw["defending_player"], "p3")

        # Rejects non-resolving stack item.
        with self.assertRaises(ValueError):
            bind_zara_attack_trigger(
                host,
                StackItem(
                    stack_id="st-3",
                    ref="S3",
                    kind="triggered_ability",
                    controller="p1",
                    label="Zara trigger",
                    source_object_id="obj-zara",
                    context={"currently_resolving": False},
                ),
                {"op": ZARA_ATTACK_OP},
            )

    def test_choice_handler_privacy_autocontinue_and_recipient_followup(self) -> None:
        handler = ZaraAttackChoiceHandler()
        recipient_handler = ZaraAttackRecipientChoiceHandler()

        # No creatures in defending player's hand -> AutoContinue.
        noncreature_only = [
            _FakeRow(
                ref="H1",
                object_id="obj-inst",
                logical_object_id="log-inst",
                owner="p2",
                controller="p2",
                zone="hand",
                types=("Instant",),
            )
        ]
        ctx_empty = SimpleNamespace(actor="p1", query=_FakeQuery(noncreature_only))
        effect = {
            "op": ZARA_ATTACK_OP,
            "p2_b1_w02_version": 1,
            "player": "p1",
            "defending_player": "p2",
            "source_ref": "P1",
            "source_object_id": "obj-zara",
            "source_logical_object_id": "log-zara",
        }
        prep_empty = handler.prepare(effect, ctx_empty)
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        # Hand with creature + noncreature: only creature is offered, visibility is actor_private,
        # and public_context never leaks hand card refs.
        hand_rows = [
            _FakeRow(
                ref="H1",
                object_id="obj-inst",
                logical_object_id="log-inst",
                owner="p2",
                controller="p2",
                zone="hand",
                types=("Instant",),
            ),
            _FakeRow(
                ref="H2",
                object_id="obj-wall",
                logical_object_id="log-wall",
                owner="p2",
                controller="p2",
                zone="hand",
                types=("Creature",),
            ),
        ]
        ctx = SimpleNamespace(actor="p1", query=_FakeQuery(hand_rows))
        prep = handler.prepare(effect, ctx)
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.visibility, "actor_private")
        self.assertEqual(prep.request.choice.legal_refs, ("H2",))
        self.assertTrue(prep.request.choice.optional)
        self.assertEqual(prep.request.choice.minimum, 0)
        self.assertEqual(prep.request.public_context["defending_player"], "p2")
        self.assertEqual(prep.request.public_context["hand_size"], 2)
        from quorune.choice_forms import build_action_form
        form = build_action_form(
            {"id": "choose", "choice_schema": prep.request.choice.choice_schema()},
            decision_kind="semantic.choice", context=dict(prep.request.public_context),
        )
        field, = form["fields"]
        self.assertEqual(("card", "ref", False), (field["name"], field["control"], field["required"]))
        self.assertNotIn("H1", json.dumps(form))
        self.assertNotIn("H1", json.dumps(dict(prep.request.public_context)))
        self.assertNotIn("H2", json.dumps(dict(prep.request.public_context)))

        cont = SimpleNamespace(
            effect=prep.continuation_effect,
            stack_ref="S1",
            semantic_frame=SimpleNamespace(label="Zara, Renegade Recruiter"),
        )

        # Declining optional choice emits no intents.
        declined = handler.complete(cont, {"card": None}, _FakeQuery(hand_rows))
        self.assertEqual(declined.intents, ())
        self.assertEqual(declined.prepend_effects, ())

        # Negative: cannot choose non-creature card H1.
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"card": "H1"}, _FakeQuery(hand_rows))

        # No planeswalkers -> directly emits ZaraSneakAttackEntryIntent attacking p2.
        direct = handler.complete(cont, {"card": "H2"}, _FakeQuery(hand_rows))
        self.assertEqual(len(direct.intents), 1)
        intent = direct.intents[0]
        self.assertIsInstance(intent, ZaraSneakAttackEntryIntent)
        self.assertEqual(intent.defender_ref, "p2")
        self.assertIsNone(intent.defender_logical_object_id)

        # With a planeswalker controlled by p2 -> emits recipient follow-up choice.
        pw_row = _FakeRow(
            ref="PW1",
            object_id="obj-pw",
            logical_object_id="log-pw",
            owner="p2",
            controller="p2",
            zone="battlefield",
            types=("Planeswalker",),
        )
        query_with_pw = _FakeQuery(hand_rows + [pw_row])
        with_pw = handler.complete(cont, {"card": "H2"}, query_with_pw)
        self.assertEqual(with_pw.intents, ())
        self.assertEqual(len(with_pw.prepend_effects), 1)
        followup_effect = with_pw.prepend_effects[0]
        self.assertEqual(followup_effect["op"], ZARA_RECIPIENT_OP)

        rec_prep = recipient_handler.prepare(followup_effect, SimpleNamespace(actor="p1", query=query_with_pw))
        self.assertEqual(set(rec_prep.request.choice.legal_values), {"p2", "PW1"})
        rec_cont = SimpleNamespace(effect=rec_prep.continuation_effect, stack_ref="S1")
        rec_done = recipient_handler.complete(rec_cont, {"recipient": "PW1"}, query_with_pw)
        self.assertEqual(len(rec_done.intents), 1)
        self.assertEqual(rec_done.intents[0].defender_ref, "PW1")
        self.assertEqual(rec_done.intents[0].defender_logical_object_id, "log-pw")

    def test_executor_entry_and_delayed_return_lki_and_left_game(self) -> None:
        from unittest.mock import patch

        card = SimpleNamespace(
            object_id="obj-wall",
            ref="H2",
            logical_object_id="log-wall-1",
            owner="p2",
            controller="p2",
            zone="hand",
            phased_out=False,
        )
        item = StackItem(
            stack_id="st-1",
            ref="S1",
            kind="triggered_ability",
            controller="p1",
            label="Zara trigger",
            source_object_id="obj-zara",
            context={"currently_resolving": True},
        )
        state = _FakeGameState(cards={"obj-wall": card}, stack=[item], seats=("p1", "p2", "p3"))
        sink = SimpleNamespace(
            state=state,
            active_seats=("p1", "p2", "p3"),
            _effective_card_data=lambda _c: {"type_line": "Creature — Wall", "keywords": ["Defender"]},
            _type_parts=lambda tl: (tuple(tl.split("—")[0].strip().split()), (), ()),
            _resolve_object=lambda _a, ref, zones=None: None,
        )

        moved_calls: list[dict] = []

        class _StubTransitionOwner:
            def __init__(self, _sink) -> None:
                pass

            def move_cards_simultaneously(self, changes, **kwargs):
                moved_calls.append({"changes": changes, **kwargs})
                obj_id, dest = changes[0]
                c = state.cards[obj_id]
                c.zone = dest
                if dest == "battlefield":
                    c.controller = kwargs["destination_controllers"][obj_id]
                    c.logical_object_id = "log-wall-2"
                elif dest == "hand":
                    c.controller = c.owner
                    c.logical_object_id = "log-wall-3"
                return [c]

        scheduled_calls: list[dict] = []

        def _stub_schedule(s, **kwargs):
            scheduled_calls.append(kwargs)
            return SimpleNamespace(ref="DT1")

        entry_intent = ZaraSneakAttackEntryIntent(
            actor="p1",
            stack_ref="S1",
            defending_player="p2",
            card_ref="H2",
            card_object_id="obj-wall",
            expected_logical_object_id="log-wall-1",
            defender_ref="p2",
            defender_logical_object_id=None,
            source_object_id="obj-zara",
            source_logical_object_id="log-zara",
            reason="Zara, Renegade Recruiter",
        )
        with (
            patch("quorune.zone_transitions.ZoneTransitionOwner", _StubTransitionOwner),
            patch("quorune.team.TeamLedger.read", return_value=SimpleNamespace(are_opponents=lambda a, b: a != b)),
            patch("quorune.rules.attacking_card_entry.is_attacking_player", return_value=True),
            patch("quorune.trigger_processing.schedule_delayed_trigger", _stub_schedule),
        ):
            actor, result = execute_creation_intent(sink, entry_intent)

        self.assertEqual(actor, "p1")
        self.assertEqual(result["entered_logical_object_id"], "log-wall-2")
        self.assertEqual(result["delayed_trigger_ref"], "DT1")
        self.assertEqual(result["attacking_target"], "p2")
        self.assertTrue(moved_calls[0]["tapped"])
        self.assertEqual(moved_calls[0]["destination_controllers"], {"obj-wall": "p1"})
        self.assertIn("obj-wall", moved_calls[0]["attacking_entries"])
        self.assertEqual(scheduled_calls[0]["event_kind"], "step.begin")
        self.assertTrue(scheduled_calls[0]["once"])

        dyn_effect = scheduled_calls[0]["stack_template"]["context"]["dynamic_effects"][0]
        self.assertEqual(dyn_effect["op"], ZARA_RETURN_OP)
        self.assertEqual(dyn_effect["expected_logical_object_id"], "log-wall-2")

        # Ruling 65048: delayed return moves the SAME battlefield incarnation back to owner's hand.
        return_intent = ZaraDelayedReturnIntent(
            actor="p1",
            stack_ref="S1",
            card_object_id="obj-wall",
            expected_logical_object_id="log-wall-2",
            owner="p2",
            reason="Zara delayed return",
        )
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _StubTransitionOwner):
            _, ret_out = execute_creation_intent(sink, return_intent)
        self.assertEqual(ret_out["action"], "return_to_owner_hand")
        self.assertEqual(card.zone, "hand")
        self.assertEqual(card.controller, "p2")

        # Ruling 65048: LKI mismatch (left battlefield or blinked) -> no-op.
        card.zone = "battlefield"
        card.logical_object_id = "log-wall-blinked"
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _StubTransitionOwner):
            _, lki_out = execute_creation_intent(sink, return_intent)
        self.assertEqual(lki_out["action"], "no_op_left_battlefield")

        # Ruling 65049: owner left the game -> leave_game_with_owner.
        sink.active_seats = ("p1", "p3")
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _StubTransitionOwner):
            _, owner_left = execute_creation_intent(sink, return_intent)
        self.assertEqual(owner_left["action"], "leave_game_with_owner")

        # Ruling 65049: controller left the game -> controller_left_game.
        sink.active_seats = ("p2", "p3")
        with patch("quorune.zone_transitions.ZoneTransitionOwner", _StubTransitionOwner):
            _, ctrl_left = execute_creation_intent(sink, return_intent)
        self.assertEqual(ctrl_left["action"], "controller_left_game")


if __name__ == "__main__":
    unittest.main()
