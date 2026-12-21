"""Compiler, semantic-choice, and rules tests for Nahiri, the Lithomancer (C14)."""
from __future__ import annotations

import json
import os
from pathlib import Path
import unittest

from common import resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.fixed_token_production import TOKEN_LITERAL_NAME_VERSION_FIELD
from quorune.compiler.p2_face_registry import discover_p2_face_handlers
from quorune.entity_models import CardInstance
from quorune.model import GameConfig, GameState, PlayerState
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.nahiri_the_lithomancer import (
    NAHIRI_CHOICE_HANDLERS,
    NahiriKorSoldierAttachChoiceHandler,
    NahiriPutEquipmentChoiceHandler,
    NahiriStoneforgedBladeChoiceHandler,
)
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.nahiri_the_lithomancer import (
    KOR_SOLDIER_TOKEN_NAME,
    NAHIRI_MINUS_TEN_CAPABILITY,
    NAHIRI_MINUS_TEN_OP,
    NAHIRI_MINUS_TWO_CAPABILITY,
    NAHIRI_MINUS_TWO_OP,
    NAHIRI_NAME,
    NAHIRI_PLUS_TWO_CAPABILITY,
    NAHIRI_PLUS_TWO_OP,
    NahiriAttachEquipmentIntent,
    NahiriCreateKorSoldierIntent,
    NahiriCreateStoneforgedBladeIntent,
    NahiriPutEquipmentIntent,
    STONEFORGED_BLADE_EQUIP_COST,
    STONEFORGED_BLADE_NAME,
    equip_stoneforged_blade_zero,
    execute_nahiri_intent,
    is_stoneforged_blade_token,
    stoneforged_blade_bonus_for_creature,
)

_DEFAULT_DB_PATH = resolve_pinned_card_db()
_DEFAULT_REGISTRY_PATH = (
    Path(__file__).resolve().parents[1] / "quorune" / "rules" / "capability-registry.json"
)
_FRAGMENT_PATH = (
    Path(__file__).resolve().parent
    / "fixtures"
    / "cap-fragments"
    / "nahiri_the_lithomancer.json"
)
_NAHIRI_ORACLE_ID = "a554aa2c-d947-4fc6-929d-d5891f467615"
_PROFILE = "commander_review"
_FRAGMENT_CAP_IDS = (
    NAHIRI_PLUS_TWO_CAPABILITY,
    NAHIRI_MINUS_TWO_CAPABILITY,
    NAHIRI_MINUS_TEN_CAPABILITY,
)


def _load_db() -> CardDatabase:
    db_path = Path(os.environ.get("QUORUNE_TEST_CARDS_DB", str(_DEFAULT_DB_PATH)))
    if not db_path.exists():
        raise unittest.SkipTest(f"Pinned cards.sqlite3 not available at {db_path}")
    return CardDatabase(db_path)


def _registry_with_fragment_caps_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    caps = list(raw.get("capabilities", []))
    by_id = {entry["id"]: idx for idx, entry in enumerate(caps)}
    fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
    for entry in fragment["capabilities"]:
        short_tests = [t.rsplit(".", 1)[-1] for t in entry.get("tests", [])]
        pos_tests = [t for t in short_tests if "exact" in t or "plus_two" in t or "minus_" in t] or short_tests[:1]
        neg_tests = [t for t in short_tests if "fail_closed" in t or "illegal" in t or "skips" in t] or short_tests[:1]
        promoted = {
            "applicability": {
                "summary": f"Nahiri, the Lithomancer capability {entry['id']}",
                "inputs": ["Resolved Nahiri loyalty activation and canonical GameState"],
                "outputs": ["Deterministic state mutation or exact OracleNode"],
                "exclusions": ["Other planeswalkers outside Nahiri, the Lithomancer"],
            },
            "blockers": [],
            "dependencies": list(entry.get("dependencies", [])),
            "dependency_fail_closed_rationale": "Fails closed when capability is missing or untrusted.",
            "dependency_fail_closed_status": "passed",
            "id": entry["id"],
            "implementation_components": list(entry.get("implementation_components", [])),
            "implementation_mutation_rationale": "Removing the capability blocks exact compilation.",
            "implementation_mutation_status": "killed",
            "interaction_tests": short_tests,
            "multiplayer_tests": short_tests,
            "negative_tests": neg_tests,
            "official_rules": list(entry.get("official_rules", [])),
            "positive_tests": pos_tests,
            "privacy_tests": short_tests,
            "replay_tests": short_tests,
            "required_evidence": [
                "positive",
                "negative",
                "interaction",
                "replay",
                "multiplayer",
                "privacy",
            ],
            "status": "trusted",
            "supported_profiles": list(
                entry.get("supported_profiles", ["traditional", "commander_duel", "commander_review"])
            ),
            "version": entry.get("version", 1),
        }
        if entry["id"] in by_id:
            caps[by_id[entry["id"]]] = promoted
        else:
            caps.append(promoted)
    default_reg = load_default_capability_registry()
    raw["capabilities"] = caps
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


def _registry_without_fragment_caps() -> CapabilityRegistry:
    default_reg = load_default_capability_registry()
    raw = read_capability_registry_document(_DEFAULT_REGISTRY_PATH)
    excluded = set(_FRAGMENT_CAP_IDS)
    raw["capabilities"] = [
        entry for entry in raw.get("capabilities", []) if entry.get("id") not in excluded
    ]
    reg = CapabilityRegistry(raw)
    reg.mark_evidence_verified(default_reg.evidence_fingerprint)
    return reg


class _FakeContext:
    def __init__(self, host: _MiniHost, actor: str, source_ref: str) -> None:
        self.actor = actor
        self.source_ref = source_ref
        self.query = host


class _FakeFrame:
    def __init__(self, controller: str) -> None:
        self.controller = controller


class _FakeContinuation:
    def __init__(self, effect: dict[str, object], controller: str) -> None:
        self.effect = effect
        self.semantic_frame = _FakeFrame(controller)


class _MiniHost:
    def __init__(self, seats: tuple[str, ...] = ("A", "B")) -> None:
        config = GameConfig(starting_life=40)
        players = {
            seat: PlayerState(
                seat=seat,
                name=f"Player {seat}",
                life=40,
                zones={
                    "library": [],
                    "hand": [],
                    "battlefield": [],
                    "graveyard": [],
                    "exile": [],
                    "command": [],
                },
            )
            for seat in seats
        }
        self.state = GameState(
            game_id="test-nahiri",
            config=config,
            players=players,
            cards={},
            deck_names={},
            commander_oracle_ids={},
            turn_order=list(seats),
            current_turn=None,
            last_normal_turn_player=None,
            active_player=seats[0],
        )
        self.state.turn_sequence = 1
        self.state.timestamp_sequence = 1
        self.state.phase = "main"
        self.card_meta: dict[str, dict[str, object]] = {}
        self.logs: list[tuple[str, str, str, dict[str, object]]] = []
        self._seq = 0

    def add_card(
        self,
        name: str,
        *,
        owner: str = "A",
        controller: str | None = None,
        zone: str = "battlefield",
        type_line: str = "Creature — Human",
        keywords: tuple[str, ...] = (),
        tapped: bool = False,
        loyalty: int | None = None,
        is_token: bool = False,
        phased_out: bool = False,
    ) -> CardInstance:
        self._seq += 1
        oid = f"obj-{self._seq}"
        ctrl = controller if controller is not None else owner
        self.state.timestamp_sequence += 1
        card = CardInstance(
            object_id=oid,
            ref=oid,
            oracle_id=f"00000000-0000-4000-8000-{self._seq:012d}",
            printed_name=name,
            owner=owner,
            controller=ctrl,
            zone=zone,
            is_token=is_token,
            object_kind="token" if is_token else "card",
            zone_timestamp=self.state.timestamp_sequence,
            tapped=tapped,
            phased_out=phased_out,
            annotations={"type_line": type_line, "keywords": list(keywords)},
        )
        if loyalty is not None:
            card.counters["loyalty"] = loyalty
        self.state.cards[oid] = card
        dest_seat = ctrl if zone == "battlefield" else owner
        self.state.players[dest_seat].zones.setdefault(zone, []).append(oid)
        self.card_meta[oid] = {"type_line": type_line, "keywords": list(keywords)}
        return card

    def _effective_card_data(self, card: CardInstance) -> dict[str, object]:
        meta = self.card_meta.get(card.object_id)
        if meta is not None:
            return dict(meta)
        return dict(card.annotations)

    def _log(self, actor: str, code: str, summary: str, details: dict[str, object]) -> None:
        self.logs.append((actor, code, summary, dict(details)))


class NahiriTheLithomancerCompilerTests(unittest.TestCase):
    def test_fragment_metadata_and_handler_discovery(self) -> None:
        fragment = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(fragment["cards"][0]["name"], NAHIRI_NAME)
        self.assertEqual(fragment["cards"][0]["oracle_id"], _NAHIRI_ORACLE_ID)
        cap_ids = {entry["id"] for entry in fragment["capabilities"]}
        self.assertEqual(cap_ids, set(_FRAGMENT_CAP_IDS))

        handlers = discover_p2_face_handlers()
        matching = [h for h in handlers if NAHIRI_NAME in h.face_names]
        self.assertEqual(len(matching), 1)
        self.assertIn("nahiri_the_lithomancer", matching[0].source)

    def test_compile_exact_with_fragment_caps(self) -> None:
        db = _load_db()
        card = db.lookup(NAHIRI_NAME)
        reg = _registry_with_fragment_caps_trusted()

        for profile in ("commander_review", "commander_duel"):
            ir = compile_oracle_card(
                card, capability_registry=reg, capability_profile=profile
            )
            self.assertEqual(ir.status, "exact", f"Expected exact under {profile}: {ir.faces[0].residuals}")
            self.assertEqual(len(ir.faces), 1)
            face = ir.faces[0]
            self.assertEqual(len(face.nodes), 4)
            self.assertEqual(face.residuals, ())
            self.assertTrue(all(node.exact for node in face.nodes))

            self.assertEqual(face.nodes[0].cost["loyalty_delta"], 2)
            self.assertEqual(face.nodes[0].event, "activate")
            self.assertEqual(face.nodes[0].effects[0]["op"], NAHIRI_PLUS_TWO_OP)
            self.assertIn(NAHIRI_PLUS_TWO_CAPABILITY, face.nodes[0].capability_dependencies)

            self.assertEqual(face.nodes[1].cost["loyalty_delta"], -2)
            self.assertEqual(face.nodes[1].event, "activate")
            self.assertEqual(face.nodes[1].effects[0]["op"], NAHIRI_MINUS_TWO_OP)
            self.assertIn(NAHIRI_MINUS_TWO_CAPABILITY, face.nodes[1].capability_dependencies)

            self.assertEqual(face.nodes[2].cost["loyalty_delta"], -10)
            self.assertEqual(face.nodes[2].event, "activate")
            self.assertEqual(face.nodes[2].effects[0]["op"], NAHIRI_MINUS_TEN_OP)
            self.assertIn(NAHIRI_MINUS_TEN_CAPABILITY, face.nodes[2].capability_dependencies)

            self.assertEqual(face.nodes[3].template_id, "printed-commander-eligibility-v1")
            self.assertIn("format.commander.printed_eligibility", face.nodes[3].capability_dependencies)

    def test_fail_closed_without_fragment_caps(self) -> None:
        db = _load_db()
        card = db.lookup(NAHIRI_NAME)
        reg = _registry_without_fragment_caps()

        ir = compile_oracle_card(card, capability_registry=reg, capability_profile=_PROFILE)
        self.assertEqual(ir.status, "partial")
        face = ir.faces[0]
        self.assertEqual(len(face.nodes), 4)
        self.assertFalse(face.nodes[0].exact)
        self.assertFalse(face.nodes[1].exact)
        self.assertFalse(face.nodes[2].exact)
        self.assertTrue(face.nodes[3].exact)

        ir_none = compile_oracle_card(card, capability_registry=None, capability_profile=_PROFILE)
        self.assertEqual(ir_none.status, "partial")
        self.assertTrue(all(not n.exact for n in ir_none.faces[0].nodes))

    def test_default_choice_registry_registers_all_handlers(self) -> None:
        registry = default_semantic_choice_registry()
        for handler in NAHIRI_CHOICE_HANDLERS:
            resolved = registry.handler_for_operation(handler.operation)
            self.assertEqual(resolved.handler_id, handler.handler_id)


class NahiriTheLithomancerRuntimeTests(unittest.TestCase):
    def test_plus_two_creates_kor_soldier_and_attaches_equipment(self) -> None:
        host = _MiniHost()
        nahiri = host.add_card(
            NAHIRI_NAME, type_line="Legendary Planeswalker — Nahiri", loyalty=3
        )
        sword = host.add_card(
            "Sword of Body and Mind", type_line="Artifact — Equipment", zone="battlefield"
        )
        handler = NahiriKorSoldierAttachChoiceHandler()
        ctx = _FakeContext(host, "A", nahiri.ref)

        # Step 1: prepare token creation.
        prep1 = handler.prepare({"op": NAHIRI_PLUS_TWO_OP}, ctx)
        self.assertIsNone(prep1.request)
        self.assertIsNotNone(prep1.auto_continue)
        self.assertEqual(len(prep1.preparation_intents), 1)
        self.assertIsInstance(prep1.preparation_intents[0], NahiriCreateKorSoldierIntent)

        _, created = execute_nahiri_intent(host, prep1.preparation_intents[0])
        token_ref = str(created["token_ref"])
        token = host.state.cards[token_ref]
        self.assertTrue(token.is_token)
        self.assertEqual(token.object_kind, "token")
        self.assertEqual(token.printed_name, KOR_SOLDIER_TOKEN_NAME)
        self.assertEqual(token.annotations["colors"], ["W"])
        self.assertEqual(token.annotations["power"], 1)
        self.assertEqual(token.annotations["toughness"], 1)
        self.assertEqual(token.annotations["type_line"], "Token Creature — Kor Soldier")
        self.assertIn(token.object_id, host.state.players["A"].zones["battlefield"])

        # Step 2: prepare optional Equipment attachment.
        cont1 = dict(prep1.continuation_effect)
        cont1["token_ref"] = token_ref
        prep2 = handler.prepare(cont1, ctx)
        self.assertIsNotNone(prep2.request)
        self.assertEqual(prep2.request.choice.legal_refs, (sword.ref,))
        self.assertTrue(prep2.request.choice.optional)

        comp = handler.complete(
            _FakeContinuation(dict(prep2.continuation_effect), "A"),
            {"equipment_ref": [sword.ref]},
            host,
        )
        self.assertEqual(len(comp.intents), 1)
        self.assertIsInstance(comp.intents[0], NahiriAttachEquipmentIntent)
        execute_nahiri_intent(host, comp.intents[0])

        self.assertEqual(sword.attached_to, token.object_id)
        self.assertIn(sword.object_id, token.attachments)

    def test_plus_two_optional_decline_and_no_equipment(self) -> None:
        host = _MiniHost()
        nahiri = host.add_card(
            NAHIRI_NAME, type_line="Legendary Planeswalker — Nahiri", loyalty=3
        )
        handler = NahiriKorSoldierAttachChoiceHandler()
        ctx = _FakeContext(host, "A", nahiri.ref)

        # No Equipment controlled -> auto-continue with no prompt.
        _, created = execute_nahiri_intent(
            host, NahiriCreateKorSoldierIntent(controller="A", source_ref=nahiri.ref)
        )
        token_ref = str(created["token_ref"])
        prep_empty = handler.prepare(
            {"op": NAHIRI_PLUS_TWO_OP, "token_created": True, "token_ref": token_ref},
            ctx,
        )
        self.assertIsNone(prep_empty.request)
        self.assertIsNotNone(prep_empty.auto_continue)

        # With Equipment controlled -> player may decline.
        sword = host.add_card(
            "Bone Saw", type_line="Artifact — Equipment", zone="battlefield"
        )
        prep = handler.prepare(
            {"op": NAHIRI_PLUS_TWO_OP, "token_created": True, "token_ref": token_ref},
            ctx,
        )
        comp = handler.complete(
            _FakeContinuation(dict(prep.continuation_effect), "A"),
            {"equipment_ref": []},
            host,
        )
        execute_nahiri_intent(host, comp.intents[0])
        self.assertIsNone(sword.attached_to)

        # If token leaves the battlefield before attach resolves -> skip cleanly.
        token = host.state.cards[token_ref]
        token.zone = "graveyard"
        _, details = execute_nahiri_intent(
            host,
            NahiriAttachEquipmentIntent(
                controller="A",
                source_ref=nahiri.ref,
                token_ref=token_ref,
                equipment_ref=sword.ref,
            ),
        )
        self.assertTrue(details["recipient_left_battlefield"])
        self.assertIsNone(sword.attached_to)

    def test_plus_two_skips_creature_equipment_and_reattaches_from_old_host(self) -> None:
        host = _MiniHost()
        nahiri = host.add_card(
            NAHIRI_NAME, type_line="Legendary Planeswalker — Nahiri", loyalty=3
        )
        old_host = host.add_card("Leonin Shikari", type_line="Creature — Cat Soldier")
        live_eq = host.add_card("Loxodon Warhammer", type_line="Artifact — Equipment")
        live_eq.attached_to = old_host.object_id
        old_host.attachments.append(live_eq.object_id)

        # Animated Equipment creature without reconfigure cannot attach (CR 301.5c).
        animated_eq = host.add_card(
            "Animated Blade", type_line="Artifact Creature — Equipment Construct"
        )
        # Reconfigure Equipment creature CAN attach (CR 702.151).
        reconfig_eq = host.add_card(
            "Rabbit Battery",
            type_line="Artifact Creature — Equipment Rabbit",
            keywords=("reconfigure",),
        )
        # Opponent's Equipment is excluded.
        host.add_card(
            "Opponent Sword", owner="B", controller="B", type_line="Artifact — Equipment"
        )

        _, created = execute_nahiri_intent(
            host, NahiriCreateKorSoldierIntent(controller="A", source_ref=nahiri.ref)
        )
        token_ref = str(created["token_ref"])
        handler = NahiriKorSoldierAttachChoiceHandler()
        prep = handler.prepare(
            {"op": NAHIRI_PLUS_TWO_OP, "token_created": True, "token_ref": token_ref},
            _FakeContext(host, "A", nahiri.ref),
        )
        self.assertEqual(
            set(prep.request.choice.legal_refs), {live_eq.ref, reconfig_eq.ref}
        )
        self.assertNotIn(animated_eq.ref, prep.request.choice.legal_refs)

        comp = handler.complete(
            _FakeContinuation(dict(prep.continuation_effect), "A"),
            {"equipment_ref": [live_eq.ref]},
            host,
        )
        execute_nahiri_intent(host, comp.intents[0])
        self.assertEqual(live_eq.attached_to, token_ref)
        self.assertNotIn(live_eq.object_id, old_host.attachments)
        self.assertIn(live_eq.object_id, host.state.cards[token_ref].attachments)

    def test_minus_two_puts_equipment_from_hand_or_graveyard_unattached(self) -> None:
        host = _MiniHost()
        nahiri = host.add_card(
            NAHIRI_NAME, type_line="Legendary Planeswalker — Nahiri", loyalty=3
        )
        hand_eq = host.add_card(
            "Batterskull", type_line="Artifact — Equipment", zone="hand"
        )
        hand_eq.revealed_to = ["B"]
        gy_eq = host.add_card(
            "Skullclamp", type_line="Artifact — Equipment", zone="graveyard"
        )
        # Non-Equipment and opponent cards must be excluded.
        host.add_card("Sol Ring", type_line="Artifact", zone="hand")
        host.add_card("Plains", type_line="Basic Land — Plains", zone="graveyard")
        host.add_card(
            "Opp Equipment", owner="B", controller="B", type_line="Artifact — Equipment", zone="graveyard"
        )

        handler = NahiriPutEquipmentChoiceHandler()
        prep = handler.prepare({"op": NAHIRI_MINUS_TWO_OP}, _FakeContext(host, "A", nahiri.ref))
        self.assertIsNotNone(prep.request)
        self.assertEqual(set(prep.request.choice.legal_refs), {hand_eq.ref, gy_eq.ref})

        # Put from hand onto battlefield unattached.
        prev_zcc = hand_eq.zone_change_counter
        comp_hand = handler.complete(
            _FakeContinuation(dict(prep.continuation_effect), "A"),
            {"equipment_ref": hand_eq.ref},
            host,
        )
        self.assertIsInstance(comp_hand.intents[0], NahiriPutEquipmentIntent)
        _, det = execute_nahiri_intent(host, comp_hand.intents[0])
        self.assertEqual(det["from_zone"], "hand")
        self.assertTrue(det["entered_unattached"])
        self.assertEqual(hand_eq.zone, "battlefield")
        self.assertEqual(hand_eq.controller, "A")
        self.assertFalse(hand_eq.tapped)
        self.assertIsNone(hand_eq.attached_to)
        self.assertEqual(hand_eq.zone_change_counter, prev_zcc + 1)
        self.assertEqual(hand_eq.revealed_to, [])
        self.assertNotIn(hand_eq.object_id, host.state.players["A"].zones["hand"])
        self.assertIn(hand_eq.object_id, host.state.players["A"].zones["battlefield"])

        # Put from graveyard onto battlefield unattached.
        prep2 = handler.prepare({"op": NAHIRI_MINUS_TWO_OP}, _FakeContext(host, "A", nahiri.ref))
        self.assertEqual(prep2.request.choice.legal_refs, (gy_eq.ref,))
        comp_gy = handler.complete(
            _FakeContinuation(dict(prep2.continuation_effect), "A"),
            {"equipment_ref": [gy_eq.ref]},
            host,
        )
        _, det_gy = execute_nahiri_intent(host, comp_gy.intents[0])
        self.assertEqual(det_gy["from_zone"], "graveyard")
        self.assertEqual(gy_eq.zone, "battlefield")
        self.assertIsNone(gy_eq.attached_to)
        self.assertNotIn(gy_eq.object_id, host.state.players["A"].zones["graveyard"])

    def test_minus_two_privacy_hides_hand_candidates_and_rejects_illegal(self) -> None:
        host = _MiniHost()
        nahiri = host.add_card(
            NAHIRI_NAME, type_line="Legendary Planeswalker — Nahiri", loyalty=3
        )
        secret_eq = host.add_card(
            "Umezawa's Jitte", type_line="Artifact — Equipment", zone="hand"
        )
        non_eq = host.add_card("Wrath of God", type_line="Sorcery", zone="hand")
        handler = NahiriPutEquipmentChoiceHandler()
        prep = handler.prepare({"op": NAHIRI_MINUS_TWO_OP}, _FakeContext(host, "A", nahiri.ref))

        self.assertEqual(prep.request.choice.visibility, "actor_private")
        public_ctx = dict(prep.request.public_context)
        self.assertEqual(set(public_ctx.keys()), {"operation", "source_ref", "optional"})
        public_blob = json.dumps(public_ctx)
        self.assertNotIn(secret_eq.ref, public_blob)
        self.assertNotIn("Umezawa", public_blob)

        cont = _FakeContinuation(dict(prep.continuation_effect), "A")
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"equipment_ref": non_eq.ref}, host)

        # Decline works cleanly.
        comp_decline = handler.complete(cont, {"equipment_ref": []}, host)
        _, det = execute_nahiri_intent(host, comp_decline.intents[0])
        self.assertTrue(det["declined"])
        self.assertEqual(secret_eq.zone, "hand")

        # Card moving zones before complete fails closed.
        secret_eq.zone = "exile"
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"equipment_ref": secret_eq.ref}, host)

    def test_minus_ten_creates_stoneforged_blade_and_equip_zero(self) -> None:
        host = _MiniHost()
        nahiri = host.add_card(
            NAHIRI_NAME, type_line="Legendary Planeswalker — Nahiri", loyalty=10
        )
        soldier = host.add_card("Kor Soldier", type_line="Creature — Kor Soldier")
        opp_creature = host.add_card(
            "Goblin Piker", owner="B", controller="B", type_line="Creature — Goblin Warrior"
        )
        handler = NahiriStoneforgedBladeChoiceHandler()
        prep = handler.prepare({"op": NAHIRI_MINUS_TEN_OP}, _FakeContext(host, "A", nahiri.ref))
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertIsInstance(prep.preparation_intents[0], NahiriCreateStoneforgedBladeIntent)

        _, details = execute_nahiri_intent(host, prep.preparation_intents[0])
        blade_ref = str(details["token_ref"])
        blade = host.state.cards[blade_ref]
        self.assertTrue(is_stoneforged_blade_token(blade))
        self.assertEqual(blade.printed_name, STONEFORGED_BLADE_NAME)
        self.assertEqual(blade.annotations["type_line"], "Token Artifact — Equipment")
        self.assertEqual(blade.annotations["colors"], [])
        self.assertEqual(blade.annotations["keywords"], ["indestructible"])
        self.assertEqual(blade.annotations["equip_cost"], STONEFORGED_BLADE_EQUIP_COST)
        self.assertEqual(blade.annotations[TOKEN_LITERAL_NAME_VERSION_FIELD], 1)

        with self.assertRaises(SemanticChoiceError):
            handler.complete(_FakeContinuation(dict(prep.continuation_effect), "A"), {}, host)

        # Equip {0} onto controlled creature succeeds and grants +5/+5 & double strike.
        equip_stoneforged_blade_zero(
            host, controller="A", equipment_ref=blade.ref, creature_ref=soldier.ref
        )
        self.assertEqual(blade.attached_to, soldier.object_id)
        self.assertEqual(
            stoneforged_blade_bonus_for_creature(host, soldier),
            (5, 5, ("double strike",)),
        )

        # Equip {0} rejects opponent creature.
        with self.assertRaises(SemanticNodeError):
            equip_stoneforged_blade_zero(
                host, controller="A", equipment_ref=blade.ref, creature_ref=opp_creature.ref
            )


if __name__ == "__main__":
    unittest.main()
