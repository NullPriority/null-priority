"""Strict unit & compiler tests for Battlemage's Bracers (C21 Lorehold Legacies)."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from types import SimpleNamespace

from common import registry_without_capability, resolve_pinned_card_db
from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.model import CardInstance, Event, GameConfig, GameState, PlayerState, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.replacement.immutable import thaw_value
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices.battlemages_bracers import (
    BATTLEMAGES_BRACERS_CHOICE_HANDLERS,
    BattlemagesBracersEntryChoiceHandler,
    BattlemagesBracersPaymentChoiceHandler,
    BattlemagesBracersRetargetChoiceHandler,
)
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_choices.registry import SemanticChoiceRegistry
from quorune.semantic_runtime.battlemages_bracers import (
    BATTLEMAGES_BRACERS_CAPABILITY,
    BATTLEMAGES_BRACERS_EVENT,
    BATTLEMAGES_BRACERS_NAME,
    BATTLEMAGES_BRACERS_OP,
    BATTLEMAGES_BRACERS_PAYMENT_OP,
    BATTLEMAGES_BRACERS_RETARGET_OP,
    BATTLEMAGES_BRACERS_STATS_KEY,
    BattlemagesBracersCopyIntent,
    can_trigger_battlemages_bracers,
    execute_battlemages_bracers_intent,
    snapshot_stack_item,
    trigger_controller_for_equipment,
)
from quorune.semantic_runtime.context import SemanticNodeError

BATTLEMAGES_BRACERS_ORACLE_ID = "bd56225e-8c80-4328-9ca0-0fff4969573d"

ROOT = Path(__file__).resolve().parents[1]
FRAGMENT_PATH = ROOT / "tests" / "fixtures" / "cap-fragments" / "battlemages_bracers.json"


def _make_card(
    object_id: str,
    ref: str,
    name: str,
    type_line: str,
    owner: str,
    zone: str,
    *,
    controller: str | None = None,
    attached_to: str | None = None,
    phased_out: bool = False,
) -> CardInstance:
    return CardInstance(
        object_id=object_id,
        ref=ref,
        oracle_id=f"00000000-0000-0000-0000-{object_id[:12].ljust(12, '0')}",
        printed_name=name,
        owner=owner,
        controller=controller or owner,
        zone=zone,
        attached_to=attached_to,
        phased_out=phased_out,
        annotations={"type_line": type_line},
    )


def _make_state(seats: tuple[str, ...] = ("A", "B", "C", "D")) -> GameState:
    players = {seat: PlayerState(seat=seat, name=seat, in_game=True) for seat in seats}
    state = GameState(
        game_id="test-battlemages-bracers",
        config=GameConfig(seed=20261221),
        players=players,
        turn_order=list(seats),
        cards={},
        deck_names={seat: f"deck-{seat}" for seat in seats},
        commander_oracle_ids={seat: [] for seat in seats},
        current_turn=None,
        last_normal_turn_player=None,
    )
    state.active_player = seats[0]
    state.turn_sequence = 1
    return state


def _make_host(state: GameState) -> SimpleNamespace:
    def _log(actor: str, code: str, summary: str, details: dict) -> None:
        state.events.append(
            Event(
                event_id=len(state.events) + 1,
                revision=int(getattr(state, "revision", 0) or 0),
                turn_sequence=int(getattr(state, "turn_sequence", 0) or 0),
                active_player=str(getattr(state, "active_player", None) or actor),
                phase=str(getattr(state, "phase", "main1")),
                step=str(getattr(state, "step", "main1")),
                actor=actor,
                code=code,
                summary=summary,
                details=dict(details),
            )
        )

    return SimpleNamespace(
        state=state,
        active_seats=tuple(seat for seat, ps in state.players.items() if ps.in_game),
        _log=_log,
    )


def _seed_board(
    *,
    seats: tuple[str, ...] = ("A", "B", "C", "D"),
    equip_controller: str = "A",
    creature_controller: str = "A",
    attached: bool = True,
    creature_type_line: str = "Creature — Human Wizard",
    equip_phased_out: bool = False,
) -> tuple[GameState, SimpleNamespace, CardInstance, CardInstance]:
    state = _make_state(seats)
    creature = _make_card(
        "obj-creature",
        "creature:1",
        "Prodigal Pyromancer",
        creature_type_line,
        creature_controller,
        "battlefield",
    )
    bracers = _make_card(
        "obj-bracers",
        "bracers:1",
        BATTLEMAGES_BRACERS_NAME,
        "Artifact — Equipment",
        equip_controller,
        "battlefield",
        attached_to=creature.object_id if attached else None,
        phased_out=equip_phased_out,
    )
    state.cards[creature.object_id] = creature
    state.cards[bracers.object_id] = bracers
    state.players[creature.controller].zones["battlefield"].append(creature.object_id)
    state.players[bracers.controller].zones["battlefield"].append(bracers.object_id)
    return state, _make_host(state), bracers, creature


def _make_activation(
    stack_id: str,
    *,
    controller: str = "A",
    source_object_id: str = "obj-creature",
    semantic_key: str = "activated:deal_damage",
    targets: list[str] | None = None,
    modes: list[str] | None = None,
    x_value: int | None = None,
    kind: str = "activated_ability",
    context: dict | None = None,
    label: str = "Deal 1 damage",
) -> StackItem:
    return StackItem(
        stack_id=stack_id,
        ref=f"stack:{stack_id}",
        kind=kind,
        controller=controller,
        label=label,
        card_object_id=None,
        source_object_id=source_object_id,
        semantic_key=semantic_key,
        targets=list(targets or []),
        modes=list(modes or []),
        x_value=x_value,
        context=dict(context or {}),
    )


def _registry_with_fragment() -> CapabilityRegistry:
    raw_base = read_capability_registry_document(
        ROOT / "quorune" / "rules" / "capability-registry.json"
    )
    raw_frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
    existing_ids = {entry["id"] for entry in raw_base["capabilities"]}
    extra = [entry for entry in raw_frag["capabilities"] if entry["id"] not in existing_ids]
    raw_base["capabilities"] = [*raw_base["capabilities"], *extra]
    reg = CapabilityRegistry(raw_base)
    reg._evidence_fingerprint = load_default_capability_registry().evidence_fingerprint
    return reg


class BattlemagesBracersTriggerAndRuntimeTests(unittest.TestCase):
    def test_mana_ability_excluded(self) -> None:
        state, host, bracers, creature = _seed_board()
        item = _make_activation("act-mana-1", source_object_id=creature.object_id, label="Add {R}")
        self.assertFalse(
            can_trigger_battlemages_bracers(host, bracers, item, is_mana_ability=True)
        )
        ctx_mana_item = _make_activation(
            "act-mana-2",
            source_object_id=creature.object_id,
            label="Add {C}",
            context={"is_mana_ability": True},
        )
        self.assertFalse(can_trigger_battlemages_bracers(host, bracers, ctx_mana_item))
        # Control check: same equipped creature with nonmana activated ability DOES trigger.
        nonmana = _make_activation("act-nonmana", source_object_id=creature.object_id)
        self.assertTrue(can_trigger_battlemages_bracers(host, bracers, nonmana))

    def test_unequipped_and_non_creature_and_phased_out_excluded(self) -> None:
        # Unequipped
        _s1, h1, b1, c1 = _seed_board(attached=False)
        item1 = _make_activation("act-1", source_object_id=c1.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h1, b1, item1))

        # Attached to a non-creature artifact
        _s2, h2, b2, c2 = _seed_board(creature_type_line="Artifact")
        item2 = _make_activation("act-2", source_object_id=c2.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h2, b2, item2))

        # Phased-out equipment
        _s3, h3, b3, c3 = _seed_board(equip_phased_out=True)
        item3 = _make_activation("act-3", source_object_id=c3.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h3, b3, item3))

        # Activation from a different permanent
        s4, h4, b4, _c4 = _seed_board()
        other = _make_card("obj-other", "other:1", "Goblin", "Creature — Goblin", "A", "battlefield")
        s4.cards[other.object_id] = other
        item4 = _make_activation("act-4", source_object_id=other.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h4, b4, item4))

        # Equipment sacrificed as cost before trigger check
        _s5, h5, b5, c5 = _seed_board()
        b5.zone = "graveyard"
        item5 = _make_activation("act-5", source_object_id=c5.object_id)
        self.assertFalse(can_trigger_battlemages_bracers(h5, b5, item5))

        # Non-activated ability (spell / triggered ability)
        _s6, h6, b6, c6 = _seed_board()
        trig_item = _make_activation("trig-6", source_object_id=c6.object_id, kind="triggered_ability")
        spell_item = _make_activation("spell-6", source_object_id=c6.object_id, kind="spell")
        self.assertFalse(can_trigger_battlemages_bracers(h6, b6, trig_item))
        self.assertFalse(can_trigger_battlemages_bracers(h6, b6, spell_item))

    def test_decline_pay_one_leaves_mana_and_stack_unchanged(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["C"] = 2
        original = _make_activation("act-decline", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "$controller",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        self.assertIsNotNone(prep.request)
        self.assertEqual(prep.request.choice.legal_values, (True, False))
        comp = pay_h.complete(host, trigger, prep.continuation_effect, prep.request, {"pay": False})
        self.assertEqual(len(comp.intents), 1)
        self.assertEqual(len(comp.prepend_effects), 0)

        _seat, details = execute_battlemages_bracers_intent(host, comp.intents[0])
        self.assertFalse(details["paid"])
        self.assertFalse(details["copied"])
        self.assertEqual(state.players["A"].mana_pool["C"], 2)
        self.assertEqual(len(state.stack), 1)
        self.assertEqual(state.players["A"].stats[BATTLEMAGES_BRACERS_STATS_KEY][-1]["reason"], "payment_declined")

    def test_unpayable_cost_auto_continues_without_copy(self) -> None:
        state, host, bracers, creature = _seed_board()
        original = _make_activation("act-broke", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        entry_h = BattlemagesBracersEntryChoiceHandler()
        prep = entry_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_OP,
                "controller": "$controller",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
            },
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(prep.auto_continue.reason, "battlemages_bracers_cost_not_payable")
        execute_battlemages_bracers_intent(host, prep.preparation_intents[0])
        self.assertEqual(len(state.stack), 1)

    def test_pay_one_copies_and_retargets_targeted_ability(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["R"] = 1
        state.players["A"].mana_pool["C"] = 1
        original = _make_activation(
            "act-bolt",
            source_object_id=creature.object_id,
            targets=["B"],
            modes=["mode_1"],
            x_value=3,
            context={"source_logical_object_id": "obj-creature:1", "announced_x": 3},
        )
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        retarget_h = BattlemagesBracersRetargetChoiceHandler()

        prep1 = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        comp1 = pay_h.complete(host, trigger, prep1.continuation_effect, prep1.request, {"pay": True})
        self.assertEqual(len(comp1.intents), 0)
        self.assertEqual(comp1.prepend_effects[0]["op"], BATTLEMAGES_BRACERS_RETARGET_OP)

        prep2 = retarget_h.prepare(host, trigger, comp1.prepend_effects[0])
        self.assertIsNotNone(prep2.request)
        comp2 = retarget_h.complete(
            host, trigger, prep2.continuation_effect, prep2.request, {"targets": ["C"]}
        )
        _seat, details = execute_battlemages_bracers_intent(host, comp2.intents[0])
        self.assertTrue(details["paid"])
        self.assertTrue(details["copied"])
        self.assertTrue(details["retargeted"])
        self.assertEqual(details["targets"], ["C"])
        # Generic cost spends C before R deterministically.
        self.assertEqual(state.players["A"].mana_pool["C"], 0)
        self.assertEqual(state.players["A"].mana_pool["R"], 1)
        self.assertEqual(len(state.stack), 2)
        copy = state.stack[-1]
        self.assertEqual(copy.kind, "activated_ability")
        self.assertEqual(copy.controller, "A")
        self.assertEqual(copy.source_object_id, creature.object_id)
        self.assertEqual(copy.semantic_key, "activated:deal_damage")
        self.assertEqual(copy.modes, ["mode_1"])
        self.assertEqual(copy.x_value, 3)
        self.assertEqual(copy.targets, ["C"])
        self.assertEqual(copy.context["copied_from_stack"], original.ref)
        self.assertTrue(copy.context["is_copy"])
        self.assertFalse(copy.context["was_cast"])

    def test_pay_one_retains_original_targets_when_omitted(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["W"] = 1
        original = _make_activation("act-keep", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        retarget_h = BattlemagesBracersRetargetChoiceHandler()
        prep = retarget_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_RETARGET_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C"],
            },
        )
        comp = retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {})
        _seat, details = execute_battlemages_bracers_intent(host, comp.intents[0])
        self.assertTrue(details["copied"])
        self.assertFalse(details["retargeted"])
        self.assertEqual(state.stack[-1].targets, ["B"])
        self.assertEqual(state.players["A"].mana_pool["W"], 0)

    def test_untargeted_ability_copies_without_retarget_prompt(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["R"] = 1
        original = _make_activation(
            "act-untargeted",
            source_object_id=creature.object_id,
            semantic_key="activated:draw_one",
            label="Draw a card",
            targets=[],
            modes=["mode_2"],
            x_value=2,
        )
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
            },
        )
        self.assertFalse(prep.request.public_context["has_targets"])
        comp = pay_h.complete(host, trigger, prep.continuation_effect, prep.request, {"pay": True})
        self.assertEqual(len(comp.prepend_effects), 0)
        self.assertEqual(len(comp.intents), 1)
        _seat, details = execute_battlemages_bracers_intent(host, comp.intents[0])
        self.assertTrue(details["copied"])
        self.assertEqual(state.stack[-1].targets, [])
        self.assertEqual(state.stack[-1].modes, ["mode_2"])
        self.assertEqual(state.stack[-1].x_value, 2)
        self.assertEqual(state.players["A"].mana_pool["R"], 0)

    def test_rejects_illegal_and_wrong_count_copy_targets(self) -> None:
        state, host, bracers, creature = _seed_board()
        state.players["A"].mana_pool["C"] = 3
        original = _make_activation("act-two", source_object_id=creature.object_id, targets=["B", "C"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep_pay = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        with self.assertRaises(SemanticChoiceError):
            pay_h.complete(host, trigger, prep_pay.continuation_effect, prep_pay.request, {"pay": "yes"})

        retarget_h = BattlemagesBracersRetargetChoiceHandler()
        prep = retarget_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_RETARGET_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        # Wrong count
        with self.assertRaises(SemanticChoiceError):
            retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {"targets": ["D"]})
        # Illegal target
        with self.assertRaises(SemanticChoiceError):
            retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {"targets": ["B", "Z"]})
        # Duplicate target when original targets are distinct
        with self.assertRaises(SemanticChoiceError):
            retarget_h.complete(host, trigger, prep.continuation_effect, prep.request, {"targets": ["D", "D"]})

        # Untargeted ability copy rejects assigned targets in runtime execution
        with self.assertRaises(SemanticNodeError):
            execute_battlemages_bracers_intent(
                host,
                BattlemagesBracersCopyIntent(
                    controller="A",
                    source_ref=bracers.ref,
                    original_stack_ref=original.ref,
                    paid=True,
                    had_targets=False,
                    new_targets=("D",),
                ),
            )

    def test_multiplayer_equipment_controller_controls_copy_and_pays(self) -> None:
        # Seat B controls the equipped creature and activates it; seat A controls Battlemage's Bracers.
        state, host, bracers, creature = _seed_board(equip_controller="A", creature_controller="B")
        state.players["A"].mana_pool["C"] = 1
        state.players["B"].mana_pool["C"] = 4
        original = _make_activation("act-mp", controller="B", source_object_id=creature.object_id, targets=["C"])
        state.stack.append(original)

        self.assertTrue(can_trigger_battlemages_bracers(host, bracers, original))
        self.assertEqual(trigger_controller_for_equipment(host, bracers), "A")

        trigger = _make_activation("trig-bb", controller="A", source_object_id=bracers.object_id, kind="triggered_ability")
        pay_h = BattlemagesBracersPaymentChoiceHandler()
        retarget_h = BattlemagesBracersRetargetChoiceHandler()
        prep1 = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "$controller",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        comp1 = pay_h.complete(host, trigger, prep1.continuation_effect, prep1.request, {"pay": True})
        prep2 = retarget_h.prepare(host, trigger, comp1.prepend_effects[0])
        comp2 = retarget_h.complete(host, trigger, prep2.continuation_effect, prep2.request, {"targets": ["D"]})
        execute_battlemages_bracers_intent(host, comp2.intents[0])

        copy = state.stack[-1]
        self.assertEqual(copy.controller, "A")
        self.assertEqual(copy.targets, ["D"])
        self.assertEqual(state.players["A"].mana_pool["C"], 0)
        self.assertEqual(state.players["B"].mana_pool["C"], 4)
        self.assertEqual(original.controller, "B")
        self.assertEqual(original.targets, ["C"])

    def test_privacy_events_omit_hidden_zone_data(self) -> None:
        state, host, bracers, creature = _seed_board()
        secret = _make_card("obj-secret", "secret:b1", "Secret Card", "Instant", "B", "hand")
        state.cards[secret.object_id] = secret
        state.players["B"].zones["hand"].append(secret.object_id)
        lib_secret = _make_card("obj-lib", "lib:c1", "Hidden Top", "Sorcery", "C", "library")
        state.cards[lib_secret.object_id] = lib_secret
        state.players["C"].zones["library"].append(lib_secret.object_id)

        state.players["A"].mana_pool["C"] = 1
        original = _make_activation("act-priv", source_object_id=creature.object_id, targets=["B"])
        state.stack.append(original)
        trigger = _make_activation("trig-bb", source_object_id=bracers.object_id, kind="triggered_ability")

        pay_h = BattlemagesBracersPaymentChoiceHandler()
        prep = pay_h.prepare(
            host,
            trigger,
            {
                "op": BATTLEMAGES_BRACERS_PAYMENT_OP,
                "controller": "A",
                "source_ref": bracers.ref,
                "original_snapshot": snapshot_stack_item(original),
                "legal_targets": ["B", "C", "D"],
            },
        )
        public_blob = json.dumps(thaw_value(prep.request.public_context))
        self.assertNotIn("secret:b1", public_blob)
        self.assertNotIn("Hidden Top", public_blob)
        self.assertNotIn("lib:c1", public_blob)

        execute_battlemages_bracers_intent(
            host,
            BattlemagesBracersCopyIntent(
                controller="A",
                source_ref=bracers.ref,
                original_stack_ref=original.ref,
                paid=True,
                had_targets=True,
                new_targets=("C",),
            ),
        )
        ev = state.events[-1]
        self.assertEqual(ev.code, BATTLEMAGES_BRACERS_EVENT)
        ev_blob = json.dumps({"summary": ev.summary, "details": ev.details})
        self.assertNotIn("secret:b1", ev_blob)
        self.assertNotIn("Hidden Top", ev_blob)
        self.assertNotIn("lib:c1", ev_blob)

    def test_deterministic_replay_state_hash(self) -> None:
        hashes: list[str] = []
        for _ in range(2):
            state, host, bracers, creature = _seed_board()
            state.players["A"].mana_pool["C"] = 2
            original = _make_activation(
                "act-replay",
                source_object_id=creature.object_id,
                targets=["B"],
                modes=["mode_1"],
                x_value=2,
            )
            state.stack.append(original)
            execute_battlemages_bracers_intent(
                host,
                BattlemagesBracersCopyIntent(
                    controller="A",
                    source_ref=bracers.ref,
                    original_stack_ref=original.ref,
                    paid=True,
                    had_targets=True,
                    new_targets=("D",),
                ),
            )
            hashes.append(authoritative_state_hash(state))
        self.assertEqual(hashes[0], hashes[1])


class BattlemagesBracersRegistrationAndCompilerTests(unittest.TestCase):
    def test_battlemages_bracers_registry_and_wire_spec_registration(self) -> None:
        registry = SemanticChoiceRegistry(())
        for handler in BATTLEMAGES_BRACERS_CHOICE_HANDLERS:
            registry.register(handler)

        handlers = load_p2_wire_spec_handlers()
        all_faces = {fn for h in handlers for fn in h.face_names}
        self.assertIn(BATTLEMAGES_BRACERS_NAME, all_faces)

    def test_battlemages_bracers_capability_fragment_schema(self) -> None:
        self.assertTrue(FRAGMENT_PATH.exists())
        frag = json.loads(FRAGMENT_PATH.read_text(encoding="utf-8"))
        caps = {entry["id"]: entry for entry in frag["capabilities"]}
        self.assertIn(BATTLEMAGES_BRACERS_CAPABILITY, caps)

        rule_index = json.loads((ROOT / "rules" / "rule-index.json").read_text(encoding="utf-8"))
        valid_rules = {str(r["rule_id"]) for r in rule_index["rules"]}
        for entry in caps.values():
            for rule_id in entry["official_rules"]:
                self.assertIn(rule_id, valid_rules)

    def test_compiler_fails_closed_without_fragment_capability(self) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            self.skipTest(f"Pinned card DB not present at {db_path}")
        db = CardDatabase(db_path)
        card = db.lookup(BATTLEMAGES_BRACERS_NAME, fuzzy=False)
        self.assertIsNotNone(card)
        self.assertEqual(card.oracle_id, BATTLEMAGES_BRACERS_ORACLE_ID)

        base_reg = registry_without_capability(BATTLEMAGES_BRACERS_CAPABILITY)
        ir = compile_oracle_card(
            card, capability_registry=base_reg, capability_profile="commander_review"
        )
        self.assertNotEqual(ir.status, "exact")
        self.assertTrue(ir.material_residuals)
        self.assertTrue(
            any(
                BATTLEMAGES_BRACERS_CAPABILITY in blocker
                for r in ir.material_residuals
                for blocker in (r.blockers or ())
            ),
            ir.material_residuals,
        )
        # Sibling static haste (node 0) and Equip {2} (node 2) stay exact.
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertTrue(nodes[0].exact)
        self.assertTrue(nodes[2].exact)

    def test_compiler_exact_with_fragment_capability(self) -> None:
        db_path = resolve_pinned_card_db()
        if not db_path.exists():
            self.skipTest(f"Pinned card DB not present at {db_path}")
        db = CardDatabase(db_path)
        card = db.lookup(BATTLEMAGES_BRACERS_NAME, fuzzy=False)
        self.assertIsNotNone(card)

        reg = _registry_with_fragment()
        ir = compile_oracle_card(
            card, capability_registry=reg, capability_profile="commander_review"
        )
        self.assertEqual(ir.status, "exact", ir.material_residuals)
        self.assertEqual(ir.material_residuals, ())
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertTrue(all(n.exact for n in nodes), nodes)
        self.assertIn(BATTLEMAGES_BRACERS_CAPABILITY, nodes[1].capability_dependencies)
        self.assertEqual(nodes[1].kind, "triggered_ability")
        self.assertEqual(nodes[1].event, "ability.nonmana.activated")
        self.assertEqual(nodes[1].effects[0]["op"], BATTLEMAGES_BRACERS_OP)


if __name__ == "__main__":
    unittest.main()
