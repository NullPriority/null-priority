"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b3-01``
(``p2-sb-61``).

Covers 2 cards:
1. The Rani (``ac9b0bdf-caf8-4dba-a900-e59de35e77d7``, WHO, ``{1}{U}{B}{R}``)
   - Node 0: Whenever The Rani enters or attacks, create a red Aura enchantment
     token named Mark of the Rani attached to another target creature. That
     token has enchant creature and "Enchanted creature gets +2/+2 and is goaded."
   - Node 1: Whenever a goaded creature deals combat damage to one of your
     opponents, investigate.
2. The Seventh Doctor (``43e1b053-2cb9-4b1d-9e38-100cfa7267b6``, WHO, ``{3}{W}{U}``)
   - Node 0: Whenever The Seventh Doctor attacks, choose a card in your hand.
     Defending player guesses whether that card's mana value is greater than
     the number of artifacts you control. If they guessed wrong, you may cast
     it without paying its mana cost. If you don't cast a spell this way,
     investigate.
"""

from __future__ import annotations


import copy
import json
from pathlib import Path
import unittest

import scenario_protocol_fixture as scenario
from inherited_composition_fixture import InheritedNativeFixture
from native_database_fixture import native_database_teardown
from runtime_assertion_support import assert_rejected_action_preserves_state_hash

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GoadDesignation, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.combat_triggers_06_runtime import (
    P2_B3_01_OPS,
    THE_RANI_INVESTIGATE_HANDLER_ID,
    THE_RANI_INVESTIGATE_OP,
    THE_RANI_MARK_HANDLER_ID,
    THE_RANI_MARK_OP,
    THE_RANI_MARK_TOKEN_NAME,
    THE_RANI_NAME,
    THE_RANI_ORACLE_ID,
    THE_SEVENTH_DOCTOR_HANDLER_ID,
    THE_SEVENTH_DOCTOR_NAME,
    THE_SEVENTH_DOCTOR_OP,
    THE_SEVENTH_DOCTOR_ORACLE_ID,
    is_creature_goaded,
)
from quorune.session import CommanderSession
from tests.capability_registry_support import integrated_registry as _integrated_registry
from runtime_assertion_support import find_program_key as _shared_find_program_key
from tests.engine_card_fixture_support import attach_engine_record_card
from tests.session_fixture_support import build_predicate_promoted_session
from engine_advance_support import set_phase_step

THE_RANI_MARK_STATIC_KEY = f"{THE_RANI_ORACLE_ID}:static:front:n1:token:1"
_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "tests" / "fixtures" / "cap-fragments" / "p2_sb_61.json"

_GRIZZLY_BEARS_OID = "14c8f55d-d177-4c25-a931-ebeb9e6062a0"
_SOL_RING_OID = "6ad8011d-3471-4369-9d68-b264cc027487"
_DIVINATION_OID = "273b339c-964b-4a18-8eb5-ceb8abcdfd9e"
_PLAINS_OID = "bc71ebf6-2056-41f7-be35-b2e5c34afa99"

_TARGET_ORACLE_IDS = (
    THE_RANI_ORACLE_ID,
    THE_SEVENTH_DOCTOR_ORACLE_ID,
)


def _is_sb61_program(prog) -> bool:
    return prog.key == THE_RANI_MARK_STATIC_KEY or any(
        hasattr(e, "get") and e.get("op") in P2_B3_01_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 6101) -> tuple[CommanderSession, CapabilityRegistry]:
    default_reg = load_default_capability_registry()
    trusted_reg = _integrated_registry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    session = build_predicate_promoted_session(
        db,
        records,
        deck_name="P2 SB61 Test",
        seed=seed,
        capability_registry=default_reg,
        promote_predicate=_is_sb61_program,
        opening_mode="first_action",
    )
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    controller: str | None = None,
) -> CardInstance:
    return attach_engine_record_card(
        engine,
        record,
        controller or seat,
        zone,
        seq_attr="_p2_sb61_seq",
        id_format="sb61obj{seq:08d}",
        ref_suffix_mode="id_suffix6",
        owner=seat,
        ref=ref,
        zone_seat_is_controller_on_bf=True,
    )


def _find_program_key(engine: CommanderEngine, oracle_id: str, op: str) -> str:
    return _shared_find_program_key(
        engine, oracle_id, op,
        error_template="No compiled semantic program for {oracle_id} with op={op}",
    )


def _push_trigger(
    engine: CommanderEngine,
    source_card: CardInstance,
    semantic_key: str,
    *,
    label: str,
    context: dict | None = None,
    target: CardInstance | None = None,
) -> StackItem:
    stack_ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", stack_ref),
        ref=stack_ref,
        kind="triggered_ability",
        controller=source_card.controller,
        label=label,
        source_object_id=source_card.object_id,
        card_object_id=None,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        targets=[target.ref] if target is not None else [],
        context={**(context or {}), **({"target_snapshots": {target.ref: engine._target_snapshot(target.ref)}}
                                     if target is not None else {})},
    )
    engine.permissions.close_decision()
    engine.state.stack.append(item)
    return item


def _clue_tokens_controlled_by(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    return [
        c
        for c in engine.state.cards.values()
        if c.zone == "battlefield"
        and c.controller == seat
        and c.is_token
        and c.printed_name == "Clue Token"
    ]


def _drive_stack_item(session: CommanderSession, responder) -> list[dict]:
    """Drive the top stack item until it finishes resolving or no decision remains."""
    engine = session.engine
    captured: list[dict] = []
    engine._prepare_stack_resolution()
    for _ in range(16):
        dec = engine.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        principal = principals[0]
        seat = principal.split(":", 1)[1] if ":" in principal else principal
        pkt = StateProjector(engine.card_db, engine.state).packet(principal, ProjectionCursor())
        captured.append({"seat": seat, "decision": pkt["decision"]})
        payload = responder(seat, dec.payload_by_actor.get(seat, {}), pkt["decision"])
        res = session.act(principal, payload)
        if not res.ok:
            raise AssertionError(f"Choice rejected for {seat}: {res.summary}")
    return captured


class P2Sb61MetadataAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_the_rani_compiles_with_spec_p2_sb_61(self) -> None:
        rec = self.db.by_oracle_id(THE_RANI_ORACLE_ID)
        ir = compile_oracle_card(rec)
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[0].effects[0]["op"], THE_RANI_MARK_OP)
        self.assertEqual(nodes[1].effects[0]["op"], THE_RANI_INVESTIGATE_OP)

    def test_the_seventh_doctor_compiles_with_spec_p2_sb_61(self) -> None:
        rec = self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID)
        ir = compile_oracle_card(rec)
        nodes = ir.faces[0].nodes
        self.assertEqual(len(nodes), 1)
        self.assertEqual(nodes[0].effects[0]["op"], THE_SEVENTH_DOCTOR_OP)

    def test_fragment_and_registry_handlers_p2_sb_61(self) -> None:
        reg = default_semantic_choice_registry()
        self.assertEqual(
            reg.handler_for_operation(THE_RANI_MARK_OP).handler_id,
            THE_RANI_MARK_HANDLER_ID,
        )
        self.assertEqual(
            reg.handler_for_operation(THE_RANI_INVESTIGATE_OP).handler_id,
            THE_RANI_INVESTIGATE_HANDLER_ID,
        )
        self.assertEqual(
            reg.handler_for_operation(THE_SEVENTH_DOCTOR_OP).handler_id,
            THE_SEVENTH_DOCTOR_HANDLER_ID,
        )
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-61")
        for cap in frag["capabilities"]:
            self.assertEqual(cap["dependency_fail_closed_status"], "passed")


class P2Sb61TheRaniTests(InheritedNativeFixture, unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        from common import resolve_pinned_card_db
        from quorune.deck import DeckDefinition, DeckEntry
        from quorune.rules.capabilities import load_default_capability_registry

        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.registry = load_default_capability_registry()
        cls.deck = DeckDefinition("Registered ability", [
            DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 30),
        ], ["Isamaru, Hound of Konda"])

    tearDownClass = native_database_teardown(temporary_attribute=None)

    def _mark_game(self, *, attack=False, seed=12760400):
        game = self.session(seed)
        rani = self.add(game.engine, THE_RANI_NAME, zone="battlefield" if attack else "hand")
        rani.acquired_control_turn_count = -1
        bears = self.add(game.engine, "Grizzly Bears", seat="B")
        removal = self.add(game.engine, "Disenchant", zone="hand")
        self.add(game.engine, "Plains")
        self.add(game.engine, "Wastes")
        scenario.prepare_checkpoint(self, game, rani, mana={"C": 1, "U": 1, "B": 1, "R": 1})
        if attack:
            self.attack(game, [(rani, "C")])
        else:
            self.cast(game, "A", rani)
            self.resolve_top(game)
        self.until(game, lambda g: g.state.pending_decision.kind == "semantic.target")
        return game, rani, bears, removal

    def _marks(self, game):
        return [c for c in game.state.cards.values() if c.zone == "battlefield" and c.is_token
                and c.printed_name == THE_RANI_MARK_TOKEN_NAME]

    def test_mark_target_is_announced_on_entry_or_attack(self):
        for attack in (False, True):
            with self.subTest(attack=attack):
                game, rani, bears, removal = self._mark_game(attack=attack)
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    packet = game.packet(viewer, full=True)
                    self.assertIsNone(packet["decision"])
                    self.assertNotIn(removal.ref, json.dumps(packet))
                assert_rejected_action_preserves_state_hash(
                    self, game, "pilot:A", {"action_id": "choose", "targets": [rani.ref]},
                )
                self.target(game, "A", [bears.ref])
                trigger = game.state.stack[-1]
                self.assertEqual([bears.ref], list(trigger.targets))
                self.assertFalse(self._marks(game))
                self.assertEqual("priority", game.state.pending_decision.kind)
                self.assertIsNone(self.resolve(game))
                mark, = self._marks(game)
                self.assertEqual(("A", bears.object_id), (mark.controller, mark.attached_to))
                for viewer in ("pilot:B", "pilot:C", "pilot:D", "spectator"):
                    public = json.dumps(game.packet(viewer, full=True))
                    self.assertIn(mark.ref, public)
                    self.assertNotIn(removal.ref, public)
                self.replay(game, load=True)

    def test_mark_attachment_layers_goad_and_departure(self):
        from quorune.semantic_runtime.combat_metadata import active_goading_players

        game, rani, bears, removal = self._mark_game()
        child = game.engine.semantics.get(THE_RANI_MARK_STATIC_KEY)
        self.assertTrue(game.engine.semantic_program_is_current_trusted(child))
        self.assertEqual(THE_RANI_ORACLE_ID, child.oracle_id)
        self.assertIs(child.provenance.get("granted_only"), True)
        fingerprint = game.engine.semantics.card_program_for_oracle(THE_RANI_ORACLE_ID).fingerprint
        self.assertNotIn(child.key, game.engine._effective_static_component_key_map().get(rani.object_id, ()))
        self.target(game, "A", [bears.ref])
        self.assertIsNone(self.resolve(game))
        game = self.replay(game, load=True)
        mark, = self._marks(game)
        subject = game.state.cards[bears.object_id]
        self.assertIn(child.key, game.engine._effective_static_component_key_map()[mark.object_id])
        self.assertEqual(fingerprint, game.engine.semantics.card_program_for_oracle(THE_RANI_ORACLE_ID).fingerprint)
        self.assertIn(mark.object_id, subject.attachments)
        self.assertIn("Aura", game.engine._effective_card_data(mark)["type_line"])
        self.assertEqual(["R"], list(game.engine._effective_card_data(mark)["colors"]))
        self.assertEqual(("A",), active_goading_players(game.engine, subject))
        self.assertEqual([4, 4], [game.engine._numeric_stat(bears.object_id, v) for v in ("power", "toughness")])
        self.cast(game, "A", removal, [mark.ref])
        self.assertIsNone(self.resolve(game))
        self.assertFalse(self._marks(game))
        self.assertFalse(active_goading_players(game.engine, game.state.cards[bears.object_id]))
        self.assertEqual([2, 2], [game.engine._numeric_stat(bears.object_id, v) for v in ("power", "toughness")])
        self.replay(game, load=True)

    def test_goaded_combat_event_investigates_for_opponent_only(self):
        for goaded in (True, False):
            with self.subTest(goaded=goaded):
                game = self.session(12760411 + goaded)
                rani = self.add(game.engine, THE_RANI_NAME)
                attacker = self.add(game.engine, "Grizzly Bears")
                attacker.acquired_control_turn_count = -1
                if goaded:
                    attacker.goaded_by = [GoadDesignation(
                        player="B", expires_at_turns_begun=game.state.players["B"].turns_begun + 1,
                        created_turn_sequence=game.state.turn_sequence,
                    )]
                scenario.prepare_checkpoint(self, game, rani, mana={})
                self.attack(game, [(attacker, "C")])
                self.until(game, lambda g: bool(g.state.stack) or g.state.phase == "postcombat_main")
                self.assertEqual(int(goaded), self.trigger_count(game, rani))
                self.assertIsNone(self.resolve(game))
                clues = _clue_tokens_controlled_by(game.engine, "A")
                self.assertEqual(int(goaded), len(clues))
                self.replay(game, load=True)

        # Independent goad source. A goads B's creature. D controls The Rani.
        from unittest.mock import patch
        from quorune.semantic_runtime import combat_triggers_06_runtime as owner
        from quorune.semantic_runtime.combat_metadata import active_goading_players

        game = self.session(12760424)
        rani = self.add(game.engine, THE_RANI_NAME, seat="D")
        self.assertEqual("ac9b0bdf-caf8-4dba-a900-e59de35e77d7", rani.oracle_id)
        goad = self.add(game.engine, "Disrupt Decorum", zone="hand")
        attacker = self.add(game.engine, "Grizzly Bears", seat="B", ref="foreign-dealer")
        attacker.acquired_control_turn_count = -1
        bounce = self.add(game.engine, "Unsummon", seat="B", zone="hand")
        self.add(game.engine, "Island", seat="B")
        lands = [self.add(game.engine, name, seat="D") for name in ("Plains", "Wastes")]
        hidden = self.add(game.engine, "Forest", seat="D", zone="library", ref="private-clue-draw")
        hidden.known_to = []
        hidden.revealed_to = []
        scenario.prepare_checkpoint(self, game, rani, goad, bounce, mana={"R": 2, "C": 2})
        self.cast(game, "A", goad)
        self.assertIsNone(self.resolve(game))
        self.until(game, lambda s: s.state.active_player == "B"
                   and s.state.pending_decision.kind == "combat.attackers")
        self.assertEqual(("A",), active_goading_players(game.engine, game.state.cards[attacker.object_id]))
        self.assertFalse(self._marks(game))
        assert_rejected_action_preserves_state_hash(
            self, game, "pilot:B", {"action_id": "attack", "attackers": {attacker.ref: "A"}},
        )

        def deal(session, defender):
            life = session.state.players[defender].life
            scenario.accepted_action(self, session.act, "pilot:B", {
                "action_id": "attack", "attackers": {attacker.ref: defender},
            })
            self.until(session, lambda s: bool(s.state.stack) or s.state.phase == "postcombat_main")
            self.assertEqual(life - 2, session.state.players[defender].life)
            self.assertFalse(self._marks(session))
            self.assertFalse(_clue_tokens_controlled_by(session.engine, "D"))

        friendly = self.replay(game, load=True)
        deal(friendly, "D")
        self.assertFalse(friendly.state.stack)
        self.replay(friendly, load=True)
        deal(game, "C")
        trigger, = game.state.stack
        self.assertEqual(("D", rani.object_id, "damage.dealt"),
                         (trigger.controller, trigger.source_object_id, trigger.context["event"]))
        self.assertTrue(trigger.context["goaded_creature_hit_opponent"])
        self.assertFalse(trigger.targets)
        self.assertEqual(THE_RANI_INVESTIGATE_OP, game.engine.semantics.get(trigger.semantic_key).effects[0]["op"])
        # Goad was true at damage. Bouncing the damage dealer cannot erase this occurrence.
        self.cast(game, "B", bounce, [attacker.ref])
        self.resolve_top(game)
        self.assertEqual("hand", game.state.cards[attacker.object_id].zone)
        self.assertEqual([trigger.ref], [row.ref for row in game.state.stack])
        omitted = self.replay(game, load=True)
        restored = self.replay(game, load=True)

        def investigate(session):
            self.assertIsNone(self.resolve(session))
            self.assertFalse(session.state.stack)
            clue, = _clue_tokens_controlled_by(session.engine, "D")
            self.assertEqual(("D", "D"), (clue.owner, clue.controller))
            self.assertIn("artifact", session.engine._effective_type_parts(clue)[0])
            self.assertIn("clue", session.engine._effective_type_parts(clue)[1])
            self.assertFalse(session.engine._effective_card_data(clue)["colors"])
            for seat in "ABC":
                self.assertFalse(_clue_tokens_controlled_by(session.engine, seat))
            return clue

        first = investigate(game)
        with patch.object(owner, "execute_p2_b3_01_investigate_intent",
                          return_value=("D", {"clue_refs": ()})) as missing:
            self.assertIsNone(self.resolve(omitted))
            missing.assert_called_once()
            intent = missing.call_args.args[1]
            self.assertEqual(("D", trigger.ref, owner.THE_RANI_INVESTIGATE_EVENT),
                             (intent.actor, intent.stack_ref, intent.event_code))
            self.assertFalse(omitted.state.stack)
            self.assertFalse(_clue_tokens_controlled_by(omitted.engine, "D"))
        clue = investigate(restored)
        self.assertEqual(first.ref, clue.ref)
        self.assertEqual(authoritative_state_hash(game.state), authoritative_state_hash(restored.state))

        self.priority(restored, "D")
        actions = restored.packet("pilot:D", full=True)["decision"]["ctx"]["legal"]["actions"]
        activate, = [row for row in actions if row["id"].startswith(f"activate:{clue.ref}:")]
        command = {"action_id": activate["id"], "pay": "auto"}
        assert_rejected_action_preserves_state_hash(self, restored, "pilot:A", command)
        hand = set(restored.state.players["D"].zones["hand"])
        self.assertTrue(all(not restored.state.cards[c.object_id].tapped for c in lands))
        scenario.accepted_action(self, restored.act, "pilot:D", command)
        self.assertTrue(all(restored.state.cards[c.object_id].tapped for c in lands))
        self.assertFalse(_clue_tokens_controlled_by(restored.engine, "D"))
        self.assertEqual(hand, set(restored.state.players["D"].zones["hand"]))
        resumed = self.replay(restored, load=True)
        self.assertIsNone(self.resolve(resumed))
        self.assertEqual(hand | {hidden.object_id}, set(resumed.state.players["D"].zones["hand"]))
        self.assertIn(hidden.ref, json.dumps(resumed.packet("pilot:D", full=True)))
        for viewer in ("pilot:A", "pilot:B", "pilot:C", "spectator"):
            self.assertNotIn(hidden.ref, json.dumps(resumed.packet(viewer, full=True)))
        self.replay(resumed, load=True)

    def test_investigation_authority_withdrawals_preserve_the_independent_mark(self):
        from capability_evidence_support import build_verified_capability_registry
        from common import ROOT
        from quorune.card_programs import bind_card_program_runtime
        from quorune.card_programs.adapters import compile_best_available_card_program
        from quorune.rules.capabilities import read_capability_registry_document
        from quorune.rules.evidence_storage import read_evidence_document
        from quorune.semantics import SemanticRegistry
        from scripts.update_capability_evidence import discover_tests

        card = self.db.by_oracle_id(THE_RANI_ORACLE_ID)
        profile = "commander_review"
        investigation = "trigger.the_rani.goaded_combat_damage_investigate"
        mark = "trigger.the_rani.etb_or_attack_mark_aura_token"
        suppliers = {"keyword_action.investigate.fixed", "trigger.event.normalized_damage", "trigger.placement.apnap"}
        self.assertEqual(suppliers, set(self.registry.capability(investigation)["dependencies"]))
        raw = read_capability_registry_document(ROOT / "quorune/rules/capability-registry.json")
        declarations = read_evidence_document(ROOT / "platform/capability-evidence-declarations.json")
        known = set(discover_tests(ROOT).values())

        def strict(registry):
            program = compile_best_available_card_program(
                self.db, card, semantic_registry=SemanticRegistry(), capability_registry=registry,
                capability_profile=profile,
            )
            return bind_card_program_runtime(program, capability_registry=registry,
                                             profile=profile)["strict_capability_ready"]

        self.assertTrue(strict(self.registry))
        for dependency in sorted({investigation, *suppliers}):
            with self.subTest(withdrawn=dependency):
                changed = copy.deepcopy(raw)
                row = next(r for r in changed["capabilities"] if r["id"] == dependency)
                self.assertEqual("trusted", row["status"])
                row.update(status="blocked", blockers=["Investigate dependency withheld"],
                           dependency_fail_closed_status="not_run")
                denied = build_verified_capability_registry(
                    changed, declaration_source=declarations, discovered_test_ids=known,
                )
                ir = compile_oracle_card(card, capability_registry=denied, capability_profile=profile)
                blockers = {b for r in ir.material_residuals if r.span.line == 2 for b in r.blockers}
                self.assertTrue(any(f"status:{dependency}:blocked" in b for b in blockers), blockers)
                self.assertFalse(any("evidence_index:unverified" in b for b in blockers), blockers)
                self.assertFalse(strict(denied))
                # APNAP placement is shared. The other three withdrawals must spare Mark.
                if dependency != "trigger.placement.apnap":
                    self.assertTrue(denied.closure((mark,), profile=profile).trusted)
                    mark_node, = [n for n in ir.faces[0].nodes if n.event == "permanent.enter"]
                    self.assertTrue(mark_node.exact and mark_node.lowerable)
                    self.assertEqual(THE_RANI_MARK_OP, mark_node.effects[0]["op"])
        self.assertTrue(strict(self.registry))

    def test_mark_subscription_denial_and_trigger_omission(self):
        from unittest.mock import patch
        from quorune.semantic_runtime import combat_triggers_06_runtime as owner

        for capability in ("trigger.subscription.fixed_multi_event", "trigger.event.normalized_zone_change",
                           "combat.goad.attached_creature", "target.revalidate_resolution",
                           "continuous.attached.fixed_characteristics", "attachment.aura.simple_object"):
            self.assert_shared_capability_required(THE_RANI_ORACLE_ID, capability)
        from dataclasses import replace

        game, _, _, _ = self._mark_game()
        program, = game.engine.semantics.programs_for_oracle(THE_RANI_ORACLE_ID, event="permanent.enter")
        self.assertIn("target.revalidate_resolution", owner.attached_goad_trigger_dependencies(program))
        with self.assertRaises(ValueError):
            owner.attached_goad_trigger_dependencies(replace(program, target_schema=None))
        with self.assertRaises(ValueError):
            owner.attached_goad_trigger_dependencies(replace(program, event_condition=None))

        # Keep the actual issued trigger. Substitute only its quoted definition at lookup.
        registry = game.engine.semantics
        child = registry.get(THE_RANI_MARK_STATIC_KEY)
        self.assertEqual(child.key, owner._mark_component_key(game.engine, program))
        original_get = type(registry).get
        altered = owner.mark_static_descriptor()
        altered["modifier"]["power"] = 3

        def substitute(current, key):
            if current is registry and key == child.key:
                return supplied
            return original_get(current, key)

        for case, supplied in (
            ("absent", None),
            ("foreign source", replace(child, oracle_id=THE_SEVENTH_DOCTOR_ORACLE_ID)),
            ("not granted", replace(child, provenance={**child.provenance, "granted_only": False})),
            ("stale", replace(child, provenance={**child.provenance, "source_oracle_hash": "stale"})),
            ("wrong bonus", replace(child, handlers=[altered])),
        ):
            with self.subTest(component=case), patch.object(type(registry), "get", substitute):
                with self.assertRaises(owner.SemanticNodeError):
                    owner._mark_component_key(game.engine, program)
        self.assertEqual(child.key, owner._mark_component_key(game.engine, program))

        def observe():
            game, _, bears, _ = self._mark_game(seed=12760423)
            self.target(game, "A", [bears.ref])
            self.assertIsNone(self.resolve(game))
            return len(self._marks(game))

        self.assertEqual(1, observe())
        with patch.object(owner, "execute_the_rani_mark_token_intent", return_value=("A", {})) as omitted:
            self.assertEqual(0, observe())
            self.assertEqual(1, omitted.call_count)
        self.assertEqual(1, observe())

    def test_the_rani_mark_token_creates_attached_aura_plus2_goad_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6110)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_MARK_OP)
        _push_trigger(engine, rani, key, label=THE_RANI_NAME, target=bears)

        def _pick_bears(seat, payload, _dec):
            return {"action_id": "choose", "target": [bears.ref]}

        _drive_stack_item(session, _pick_bears)

        marks = [
            c
            for c in engine.state.cards.values()
            if c.zone == "battlefield"
            and c.is_token
            and c.printed_name == THE_RANI_MARK_TOKEN_NAME
        ]
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0].attached_to, bears.object_id)
        self.assertEqual(marks[0].controller, "A")
        self.assertTrue(is_creature_goaded(engine, bears))
        from quorune.semantic_runtime.combat_metadata import active_attached_goaders

        self.assertIn("A", active_attached_goaders(engine, bears))
        self.assertFalse(bears.goaded_by)
        self.assertEqual(engine._numeric_stat(bears.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(bears.object_id, "toughness"), 4)

    def test_the_rani_mark_cannot_target_self_and_autocontinues_when_alone_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6111)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_MARK_OP)
        _push_trigger(engine, rani, key, label=THE_RANI_NAME)

        engine._prepare_stack_resolution()
        marks = [
            c
            for c in engine.state.cards.values()
            if c.zone == "battlefield"
            and c.is_token
            and c.printed_name == THE_RANI_MARK_TOKEN_NAME
        ]
        self.assertEqual(len(marks), 0)

    def test_the_rani_goaded_combat_damage_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6112)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        bears.goaded_by = [GoadDesignation(player="A", expires_at_turns_begun=2, created_turn_sequence=1)]
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_INVESTIGATE_OP)
        _push_trigger(
            engine,
            rani,
            key,
            label=THE_RANI_NAME,
            context={
                "goaded_creature_hit_opponent": True,
                "combat": True,
                "target_kind": "player",
                "target": "C",
                "source_object_id": bears.object_id,
            },
        )
        engine._prepare_stack_resolution()
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_rani_ungoaded_or_noncombat_does_not_investigate_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6113)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_INVESTIGATE_OP)
        _push_trigger(
            engine,
            rani,
            key,
            label=THE_RANI_NAME,
            context={
                "combat": True,
                "target_kind": "player",
                "target": "C",
                "source_object_id": bears.object_id,
            },
        )
        engine._prepare_stack_resolution()
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 0)

    def test_the_rani_replay_hash_deterministic_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6114)
        engine = session.engine
        rani = _attach_card(engine, self.db.by_oracle_id(THE_RANI_ORACLE_ID), "A", "battlefield")
        bears = _attach_card(engine, self.db.by_oracle_id(_GRIZZLY_BEARS_OID), "B", "battlefield")
        key = _find_program_key(engine, THE_RANI_ORACLE_ID, THE_RANI_MARK_OP)
        snap = copy.deepcopy(engine.state)

        def _pick(seat, payload, _dec):
            return {"action_id": "choose", "target": [bears.ref]}

        _push_trigger(engine, rani, key, label=THE_RANI_NAME, target=bears)
        _drive_stack_item(session, _pick)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        _push_trigger(engine, engine.state.cards[rani.object_id], key, label=THE_RANI_NAME,
                      target=engine.state.cards[bears.object_id])
        _drive_stack_item(session, _pick)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


class P2Sb61TheSeventhDoctorTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_the_seventh_doctor_wrong_guess_cast_free_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6120)
        engine = session.engine
        set_phase_step(engine, 'A', 'combat', 'declare_attackers')
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        _attach_card(engine, self.db.by_oracle_id(_SOL_RING_OID), "A", "battlefield")
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            phase = payload.get("phase") or (dec or {}).get("phase")
            if phase == "choose_card":
                return {"action_id": "choose", "card": [divination.ref]}
            if phase == "guess":
                # Privacy check: defending player must NOT see chosen card ref/name/mv.
                self.assertEqual(payload.get("artifact_count"), 1)
                self.assertNotIn("Divination", json.dumps(payload))
                self.assertNotIn(divination.ref, json.dumps(payload))
                return {"action_id": "choose", "guess": "not_greater"}
            if phase == "cast_offer":
                return {"action_id": "choose", "decision": "cast"}
            raise AssertionError(f"Unexpected phase {phase!r} (payload={payload!r})")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[divination.object_id].zone, "stack")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 0)

    def test_the_seventh_doctor_wrong_guess_decline_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6121)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            phase = payload.get("phase") or (dec or {}).get("phase")
            if phase == "choose_card":
                return {"action_id": "choose", "card": [divination.ref]}
            if phase == "guess":
                return {"action_id": "choose", "guess": "not_greater"}
            if phase == "cast_offer":
                return {"action_id": "choose", "decision": "decline"}
            raise AssertionError(f"Unexpected phase {phase!r} (payload={payload!r})")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[divination.object_id].zone, "hand")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_seventh_doctor_correct_guess_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6122)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            phase = payload.get("phase") or (dec or {}).get("phase")
            if phase == "choose_card":
                return {"action_id": "choose", "card": [divination.ref]}
            if phase == "guess":
                return {"action_id": "choose", "guess": "greater"}
            raise AssertionError(f"Unexpected phase {phase!r} (payload={payload!r})")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[divination.object_id].zone, "hand")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_seventh_doctor_land_wrong_guess_investigates_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6123)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        plains = _attach_card(engine, self.db.by_oracle_id(_PLAINS_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )

        def _respond(seat, payload, dec):
            phase = payload.get("phase") or (dec or {}).get("phase")
            if phase == "choose_card":
                return {"action_id": "choose", "card": [plains.ref]}
            if phase == "guess":
                return {"action_id": "choose", "guess": "greater"}
            raise AssertionError(f"Unexpected phase {phase!r} (payload={payload!r})")

        _drive_stack_item(session, _respond)
        self.assertEqual(engine.state.cards[plains.object_id].zone, "hand")
        self.assertEqual(len(_clue_tokens_controlled_by(engine, "A")), 1)

    def test_the_seventh_doctor_replay_hash_deterministic_p2_sb_61(self) -> None:
        session, _ = _build_session(self.db, seed=6124)
        engine = session.engine
        doc = _attach_card(
            engine, self.db.by_oracle_id(THE_SEVENTH_DOCTOR_ORACLE_ID), "A", "battlefield"
        )
        divination = _attach_card(engine, self.db.by_oracle_id(_DIVINATION_OID), "A", "hand")
        key = _find_program_key(engine, THE_SEVENTH_DOCTOR_ORACLE_ID, THE_SEVENTH_DOCTOR_OP)
        snap = copy.deepcopy(engine.state)

        def _respond(seat, payload, dec):
            phase = payload.get("phase") or (dec or {}).get("phase")
            if phase == "choose_card":
                return {"action_id": "choose", "card": [divination.ref]}
            if phase == "guess":
                return {"action_id": "choose", "guess": "greater"}
            raise AssertionError(f"Unexpected phase {phase!r} (payload={payload!r})")

        _push_trigger(
            engine, doc, key, label=THE_SEVENTH_DOCTOR_NAME, context={"defending_player": "B"}
        )
        _drive_stack_item(session, _respond)
        h1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(snap)
        engine.permissions = CapabilityManager(engine.state)
        _push_trigger(
            engine,
            engine.state.cards[doc.object_id],
            key,
            label=THE_SEVENTH_DOCTOR_NAME,
            context={"defending_player": "B"},
        )
        _drive_stack_item(session, _respond)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)


if __name__ == "__main__":
    unittest.main()
