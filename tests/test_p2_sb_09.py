"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-09`` (``p2-b1-18``, ``casting.disguise``).

Covers:
1. Boltbender (055e1799-8188-48f4-854e-d3e28363084f, MKC)
   - Node 1: When this creature is turned face up, you may choose new targets for any
     number of other spells and/or abilities (CR 115.5 / 115.7 / 702.168 / 708.8;
     Scryfall 2024-02-02).
2. Experiment Twelve (67a10da3-76f2-4f4a-90d1-e77abb5842fe, MKC)
   - Node 1: Whenever this creature or another creature you control is turned face up,
     put +1/+1 counters on that creature equal to its power (CR 122.1a / 603.2 /
     702.168 / 708.8; Scryfall 2024-02-02).
3. Printlifter Ooze (3cbed112-9f2b-46b4-a9c3-bfd8a6856f79, MKC)
   - Node 1: Whenever this creature or another creature you control is turned face up,
     create a 0/0 green Ooze creature token with trample. The token enters with X
     +1/+1 counters on it, where X is the number of other creatures you control
     (CR 111.1 / 122.6a / 603.2 / 702.168 / 708.8; Scryfall 2024-02-02).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.p2_engine_fixture import engine_fixture_database

import _quorune_rules_native
from quorune import native_rules
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.rules.morph_actions import dispatch_permanent_turn_face_up
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry, executor
from quorune.semantic_runtime.tokens_counters_03_runtime import (
    BOLTBENDER_CAPABILITY,
    BOLTBENDER_NAME,
    BOLTBENDER_OP,
    BOLTBENDER_ORACLE_ID,
    BOLTBENDER_RUNTIME_DEPS,
    BOLTBENDER_TEMPLATE_ID,
    EXPERIMENT_TWELVE_CAPABILITY,
    EXPERIMENT_TWELVE_NAME,
    EXPERIMENT_TWELVE_OP,
    EXPERIMENT_TWELVE_ORACLE_ID,
    EXPERIMENT_TWELVE_RUNTIME_DEPS,
    EXPERIMENT_TWELVE_TEMPLATE_ID,
    PRINTLIFTER_OOZE_CAPABILITY,
    PRINTLIFTER_OOZE_NAME,
    PRINTLIFTER_OOZE_OP,
    PRINTLIFTER_OOZE_ORACLE_ID,
    PRINTLIFTER_OOZE_RUNTIME_DEPS,
    PRINTLIFTER_OOZE_TEMPLATE_ID,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_09.json"

_TARGET_ORACLE_IDS = (
    BOLTBENDER_ORACLE_ID,
    EXPERIMENT_TWELVE_ORACLE_ID,
    PRINTLIFTER_OOZE_ORACLE_ID,
)


def _cloned_registry_with_sb09_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_definition")
    existing = {c["id"]: c for c in raw["capabilities"]}
    for cap_id, deps in (
        (BOLTBENDER_CAPABILITY, list(BOLTBENDER_RUNTIME_DEPS)),
        (EXPERIMENT_TWELVE_CAPABILITY, list(EXPERIMENT_TWELVE_RUNTIME_DEPS)),
        (PRINTLIFTER_OOZE_CAPABILITY, list(PRINTLIFTER_OOZE_RUNTIME_DEPS)),
    ):
        if cap_id in existing:
            existing[cap_id].update(dependencies=deps, status="trusted", blockers=[])
        else:
            row = copy.deepcopy(template)
            row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
            raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB09 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Forest", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb09_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=cap_reg,
        capability_profile="commander_review",
    )
    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if prog.ability_id == "trigger:front:n2":
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    for _ in range(16):
        dec = session.state.pending_decision
        if dec is None or dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        if dec.kind == "mulligan.declare":
            res = session.act(principals[0], {"action_id": "keep"})
        else:
            break
        if not res.ok:
            break
    return session, cap_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    face_down: bool = False,
    face_down_method: str | None = None,
) -> CardInstance:
    seq = getattr(engine, "_p2_sb09_seq", 0) + 1
    engine._p2_sb09_seq = seq  # type: ignore[attr-defined]
    object_id = f"sb09-obj-{seq:06d}"
    slug = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{slug}-{seq:06d}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"} and not face_down
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        face_down=face_down,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    if face_down and face_down_method:
        from quorune.compiled_morph import compiled_fixed_mana_face_down_method_spec
        from quorune.manifest import CLOAK_MARKER, MANIFEST_MARKER
        from quorune.morph import (
            MORPH_FACE_DOWN_ANNOTATION,
            MORPH_METHOD_ANNOTATION,
            face_down_characteristics,
            morph_face_down_annotation,
        )

        if face_down_method == "manifest":
            card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
        elif face_down_method == "cloak":
            card.annotations[CLOAK_MARKER] = {"schema_version": 1}
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("cloak")
        else:
            card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics(face_down_method)
            engine.state.cards[object_id] = card
            spec = compiled_fixed_mana_face_down_method_spec(engine, card, method=face_down_method)
            if spec is not None:
                card.annotations[MORPH_METHOD_ANNOTATION] = morph_face_down_annotation(spec)
            else:
                card.annotations[MANIFEST_MARKER] = {"schema_version": 1}
                card.annotations[MORPH_FACE_DOWN_ANNOTATION] = face_down_characteristics("morph")
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _restore_state(engine: CommanderEngine, saved_state: Any) -> None:
    from quorune.permissions import CapabilityManager

    engine.state = copy.deepcopy(saved_state)
    engine.permissions = CapabilityManager(engine.state)


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
    face_down: bool = False,
    face_down_method: str | None = None,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(
        engine,
        record,
        seat,
        zone,
        ref=ref,
        face_down=face_down,
        face_down_method=face_down_method,
    )


def _turn_face_up(engine: CommanderEngine, card: CardInstance, actor: str, *, flush: bool = True) -> None:
    """Turn a face-down permanent face up using the real ZoneTransitionOwner + dispatcher."""
    from quorune.zone_transitions import ZoneTransitionOwner

    changed = ZoneTransitionOwner(engine).turn_face_up(card, viewers=tuple(engine.seats))
    if not changed:
        raise AssertionError(f"Expected {card.ref} to turn face up")
    dispatch_permanent_turn_face_up(engine, card, actor)
    if flush:
        engine._grant_priority(engine.state.active_player)


def _push_targeted_spell(
    engine: CommanderEngine,
    *,
    ref: str | None = None,
    card_name: str = "Murder",
    controller: str,
    label: str,
    target_ref: str,
    target_schema: dict,
    effects: tuple[dict, ...],
) -> StackItem:
    ref = ref or engine._next_ref("S")
    sem_key = f"test:sb09:{ref}"
    rec = engine.card_db.lookup(card_name)
    spell_card = _attach_card(engine, rec, controller, "stack", ref=f"{controller}-spell-{ref}")
    engine.semantics.put(
        SemanticProgram(
            key=sem_key,
            label=label,
            effects=effects,
            oracle_id=rec.oracle_id,
            ability_id="spell:front:n1",
            active_zone="stack",
            event="resolve",
            target_schema=target_schema,
            trust_level="trusted",
            requires_arbiter=False,
            tests=("tests.test_p2_sb_09",),
            provenance={
                "authored_by": "test",
                "review_status": "approved",
                "source_oracle_hash": "0" * 64,
                "source_rulings_hash": "0" * 64,
            },
        )
    )
    orig_trusted = engine.semantic_program_is_current_trusted
    engine.semantic_program_is_current_trusted = (  # type: ignore[method-assign]
        lambda p, _k=sem_key, _o=orig_trusted: True if (p is not None and p.key == _k) else _o(p)
    )
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell",
        controller=controller,
        label=label,
        source_object_id=spell_card.object_id,
        card_object_id=spell_card.object_id,
        semantic_key=sem_key,
        targets=[target_ref],
        visibility=list(engine.seats),
        context={
            "target_groups": {"target": [target_ref]},
            "target_snapshots": {target_ref: engine._target_snapshot(target_ref)},
        },
    )
    engine.state.stack.append(item)
    return item


def _legal_refs(session: CommanderSession, seat: str = "A") -> list[str]:
    dec = session.state.pending_decision
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return list(payload["choice_schema"]["legal_refs"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return list(payload["legal_actions"][0]["choice_schema"]["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"Unexpected semantic.choice payload keys: {sorted(payload.keys())}")


def _pass_until_choice_or_clear(session: CommanderSession, *, max_steps: int = 50):
    for _ in range(max_steps):
        if not session.state.stack and not session.state.pending_trigger_batches:
            dec = session.state.pending_decision
            if dec is None or dec.kind != "semantic.choice":
                return None
        dec = session.state.pending_decision
        if dec is not None and dec.kind != "priority":
            return dec
        if not session.state.stack:
            return None
        principals = session.pending_principals()
        if not principals:
            return None
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            raise AssertionError(f"pass failed for {principals[0]}: {res.summary}")
    raise AssertionError("Exceeded max steps resolving stack")


def _creatures_controlled_by(engine: CommanderEngine, seat: str) -> list[CardInstance]:
    out = []
    for card in engine.state.cards.values():
        if card.zone == "battlefield" and not card.phased_out and card.controller == seat:
            if "creature" in engine._effective_type_parts(card)[0]:
                out.append(card)
    return out


class P2Sb09CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb09-cards.json")
        cls.default_reg = CapabilityRegistry(read_capability_registry_document(_REGISTRY_PATH))
        cls.trusted_reg = _cloned_registry_with_sb09_trusted()

    def test_native_rules_extension_and_fast_path_intact_p2_sb_09(self) -> None:
        self.assertIs(native_rules.native, _quorune_rules_native)
        self.assertTrue(Path(_quorune_rules_native.__file__).name.startswith("_quorune_rules_native") and Path(_quorune_rules_native.__file__).suffix.lower() in {".pyd", ".so"})
        self.assertGreater(len(executor._PREPARED_INTENT_ROUTES), 100)

    def test_handlers_and_choices_registered_p2_sb_09(self) -> None:
        hr = default_semantic_handler_registry()
        cr = default_semantic_choice_registry()
        self.assertIsNotNone(hr.describe(EXPERIMENT_TWELVE_OP))
        self.assertIsNotNone(hr.describe(PRINTLIFTER_OOZE_OP))
        self.assertIn(BOLTBENDER_OP, cr.operations)

    def test_compile_register_bind_all_three_cards_p2_sb_09(self) -> None:
        expected = {
            BOLTBENDER_ORACLE_ID: (BOLTBENDER_NAME, BOLTBENDER_TEMPLATE_ID, BOLTBENDER_OP, BOLTBENDER_CAPABILITY),
            EXPERIMENT_TWELVE_ORACLE_ID: (
                EXPERIMENT_TWELVE_NAME,
                EXPERIMENT_TWELVE_TEMPLATE_ID,
                EXPERIMENT_TWELVE_OP,
                EXPERIMENT_TWELVE_CAPABILITY,
            ),
            PRINTLIFTER_OOZE_ORACLE_ID: (
                PRINTLIFTER_OOZE_NAME,
                PRINTLIFTER_OOZE_TEMPLATE_ID,
                PRINTLIFTER_OOZE_OP,
                PRINTLIFTER_OOZE_CAPABILITY,
            ),
        }
        sem_trusted = SemanticRegistry()
        records = [self.db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
        register_generated_programs(
            self.db,
            sem_trusted,
            records,
            trust_level="provisional",
            capability_registry=self.trusted_reg,
            capability_profile="commander_review",
        )
        for oid, (name, tmpl, op, cap) in expected.items():
            rec = self.db.by_oracle_id(oid)
            self.assertEqual(rec.name, name)
            # Fail-closed against untrusted default registry
            ir_default = compile_oracle_card(
                rec,
                capability_registry=self.default_reg,
                capability_profile="commander_review",
            )
            node_default = ir_default.faces[0].nodes[1]
            self.assertEqual(node_default.template_id, tmpl)
            self.assertEqual(node_default.event, "permanent.turned_face_up")
            self.assertFalse(node_default.exact)
            self.assertIn(cap, node_default.capability_dependencies)

            # Exact and bindable when capability is trusted
            ir_trusted = compile_oracle_card(
                rec,
                capability_registry=self.trusted_reg,
                capability_profile="commander_review",
            )
            node_trusted = ir_trusted.faces[0].nodes[1]
            self.assertEqual(node_trusted.effects[0]["op"], op)
            self.assertTrue(node_trusted.lowerable)

            progs = [p for p in sem_trusted.programs_for_oracle(oid) if p.ability_id == "trigger:front:n2"]
            self.assertEqual(len(progs), 1)
            bound = bind_semantic_program_runtime(
                progs[0],
                capability_registry=self.trusted_reg,
                profile="commander_review",
            )
            self.assertIsNotNone(bound)
            self.assertEqual(progs[0].event, "permanent.turned_face_up")

    def test_fragment_matches_specs(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        doc = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(doc["bundle"], "p2-sb-09")
        ids = {c["id"] for c in doc["capabilities"]}
        self.assertEqual(
            ids,
            {BOLTBENDER_CAPABILITY, EXPERIMENT_TWELVE_CAPABILITY, PRINTLIFTER_OOZE_CAPABILITY},
        )
        for cap in doc["capabilities"]:
            self.assertEqual(cap["status"], "tested")
            self.assertEqual(cap["blockers"], [])
            for key in ("positive_tests", "negative_tests", "interaction_tests", "multiplayer_tests", "privacy_tests", "replay_tests"):
                self.assertTrue(cap[key], f"{cap['id']} missing {key}")


class P2Sb09BoltbenderEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb09-cards.json")

    def test_boltbender_retargets_multiple_other_spells_and_replays_deterministically(self) -> None:
        session, _ = _build_session(self.db, 2026122091)
        engine = session.engine
        boltbender = _add_card(
            engine,
            BOLTBENDER_ORACLE_ID,
            seat="A",
            zone="battlefield",
            by_oid=True,
            ref="A-boltbender",
            face_down=True,
            face_down_method="disguise",
        )
        bear_a = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A-bear")
        bear_b = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="B-bear")
        bear_c = _add_card(engine, "Grizzly Bears", seat="C", zone="battlefield", ref="C-bear")

        # Multiplayer privacy check while face down (CR 708.2)
        proj_b = session.packet("pilot:B")
        proj_a = session.packet("pilot:A")
        self.assertIn("Boltbender", str(proj_a))
        self.assertNotIn("Boltbender", str(proj_b))

        creature_schema = {
            "groups": [
                {
                    "id": "target",
                    "zones": ["battlefield"],
                    "categories": ["permanent"],
                    "types_any": ["creature"],
                    "count": 1,
                }
            ]
        }
        s1 = _push_targeted_spell(
            engine,
            card_name="Murder",
            controller="B",
            label="B Removal",
            target_ref=bear_a.ref,
            target_schema=creature_schema,
            effects=({"op": "destroy", "card": "$target.0"},),
        )
        s2 = _push_targeted_spell(
            engine,
            card_name="Hero's Downfall",
            controller="C",
            label="C Removal",
            target_ref=bear_a.ref,
            target_schema=creature_schema,
            effects=({"op": "destroy", "card": "$target.0"},),
        )

        # Snapshot exact pre-action state for bit-for-bit replay determinism check
        saved_state = copy.deepcopy(session.engine.state)

        def _execute() -> tuple[str, dict[str, str]]:
            eng = session.engine
            bb = next(c for c in eng.state.cards.values() if c.ref == boltbender.ref)
            _turn_face_up(eng, bb, "A")
            # Boltbender's own trigger sits on top of S1 and S2.
            self.assertEqual(len(eng.state.stack), 3)
            trigger_ref = eng.state.stack[-1].ref
            self.assertNotEqual(trigger_ref, s1.ref)
            self.assertNotEqual(trigger_ref, s2.ref)

            dec = _pass_until_choice_or_clear(session)
            self.assertIsNotNone(dec)
            self.assertEqual(dec.kind, "semantic.choice")
            legal = set(_legal_refs(session, "A"))
            # Excludes Boltbender's own resolving ability!
            self.assertEqual(legal, {s1.ref, s2.ref})
            self.assertNotIn(trigger_ref, legal)

            # Reject self-selection and duplicates atomically
            snap = authoritative_state_hash(eng.state)
            self.assertFalse(session.act("pilot:A", {"action_id": "choose", "stack_refs": [trigger_ref]}).ok)
            self.assertEqual(snap, authoritative_state_hash(eng.state))
            self.assertFalse(session.act("pilot:A", {"action_id": "choose", "stack_refs": [s1.ref, s1.ref]}).ok)
            self.assertEqual(snap, authoritative_state_hash(eng.state))

            # Select BOTH spells to retarget
            res = session.act("pilot:A", {"action_id": "choose", "stack_refs": [s1.ref, s2.ref]})
            self.assertTrue(res.ok, res.summary)

            # Retarget s1 -> B-bear
            dec_s1 = _pass_until_choice_or_clear(session)
            self.assertIsNotNone(dec_s1)
            self.assertEqual(dec_s1.kind, "semantic.choice")
            # Reject illegal self-target / nonexistent target
            snap_s1 = authoritative_state_hash(eng.state)
            self.assertFalse(session.act("pilot:A", {"action_id": "choose", "targets": [s1.ref]}).ok)
            self.assertEqual(snap_s1, authoritative_state_hash(eng.state))
            res_s1 = session.act("pilot:A", {"action_id": "choose", "targets": [bear_b.ref]})
            self.assertTrue(res_s1.ok, res_s1.summary)

            # Retarget s2 -> C-bear
            dec_s2 = _pass_until_choice_or_clear(session)
            self.assertIsNotNone(dec_s2)
            self.assertEqual(dec_s2.kind, "semantic.choice")
            res_s2 = session.act("pilot:A", {"action_id": "choose", "targets": [bear_c.ref]})
            self.assertTrue(res_s2.ok, res_s2.summary)

            # Let s2 and s1 resolve against their new targets!
            self.assertIsNone(_pass_until_choice_or_clear(session))
            zones = {
                "A-bear": eng.state.cards[bear_a.object_id].zone,
                "B-bear": eng.state.cards[bear_b.object_id].zone,
                "C-bear": eng.state.cards[bear_c.object_id].zone,
            }
            return authoritative_state_hash(eng.state), zones

        h1, z1 = _execute()
        _restore_state(session.engine, saved_state)
        h2, z2 = _execute()
        self.assertEqual(z1, {"A-bear": "battlefield", "B-bear": "graveyard", "C-bear": "graveyard"})
        self.assertEqual(z1, z2)
        self.assertEqual(h1, h2)

    def test_boltbender_optional_decline_and_empty_stack_autocontinue(self) -> None:
        # Empty stack auto-continues
        session1, _ = _build_session(self.db, 2026122092)
        e1 = session1.engine
        b1 = _add_card(
            e1,
            BOLTBENDER_ORACLE_ID,
            seat="A",
            zone="battlefield",
            by_oid=True,
            face_down=True,
            face_down_method="disguise",
        )
        _turn_face_up(e1, b1, "A")
        self.assertEqual(len(e1.state.stack), 1)
        e1._grant_priority(e1.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session1))

        # Decline with targeted spell on stack leaves target unchanged
        session2, _ = _build_session(self.db, 2026122093)
        e2 = session2.engine
        b2 = _add_card(
            e2,
            BOLTBENDER_ORACLE_ID,
            seat="A",
            zone="battlefield",
            by_oid=True,
            face_down=True,
            face_down_method="disguise",
        )
        bear_a = _add_card(e2, "Grizzly Bears", seat="A", zone="battlefield", ref="A-bear")
        _add_card(e2, "Grizzly Bears", seat="B", zone="battlefield", ref="B-bear")
        _push_targeted_spell(
            e2,
            controller="B",
            label="B Removal",
            target_ref=bear_a.ref,
            target_schema={
                "groups": [
                    {
                        "id": "target",
                        "zones": ["battlefield"],
                        "categories": ["permanent"],
                        "types_any": ["creature"],
                        "count": 1,
                    }
                ]
            },
            effects=({"op": "destroy", "card": "$target.0"},),
        )
        _turn_face_up(e2, b2, "A")
        e2._grant_priority(e2.state.active_player)
        dec = _pass_until_choice_or_clear(session2)
        self.assertIsNotNone(dec)
        res = session2.act("pilot:A", {"action_id": "choose", "stack_refs": []})
        self.assertTrue(res.ok, res.summary)
        self.assertIsNone(_pass_until_choice_or_clear(session2))
        self.assertEqual(e2.state.cards[bear_a.object_id].zone, "graveyard")


class P2Sb09ExperimentTwelveEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb09-cards.json")

    def test_experiment_twelve_self_flip_and_double_trigger_checks_power_on_resolution(self) -> None:
        session, _ = _build_session(self.db, 2026122094)
        exp_orig = _add_card(
            session.engine,
            EXPERIMENT_TWELVE_ORACLE_ID,
            seat="A",
            zone="battlefield",
            by_oid=True,
            ref="A-exp12",
            face_down=True,
            face_down_method="disguise",
        )
        # Multiplayer privacy check while face down
        self.assertIn("Experiment Twelve", str(session.packet("pilot:A")))
        self.assertNotIn("Experiment Twelve", str(session.packet("pilot:B")))

        saved_state = copy.deepcopy(session.engine.state)

        def _execute() -> tuple[str, int, int]:
            eng = session.engine
            exp = eng.state.cards[exp_orig.object_id]
            # Turn face up: Experiment Twelve (4/4) triggers on itself!
            _turn_face_up(eng, exp, "A")
            self.assertEqual(len(eng.state.stack), 1)
            self.assertIsNone(_pass_until_choice_or_clear(session))
            self.assertEqual(exp.counters.get("+1/+1", 0), 4)
            self.assertEqual(eng._numeric_stat(exp.object_id, "power"), 8)
            self.assertEqual(eng._numeric_stat(exp.object_id, "toughness"), 8)

            # Second trigger checks live power (8) on resolution -> +8 counters (16/16)!
            dispatch_permanent_turn_face_up(eng, exp, "A")
            eng._grant_priority(eng.state.active_player)
            self.assertEqual(len(eng.state.stack), 1)
            self.assertIsNone(_pass_until_choice_or_clear(session))
            counters = exp.counters.get("+1/+1", 0)
            power = eng._numeric_stat(exp.object_id, "power")
            return authoritative_state_hash(eng.state), counters, power

        h1, c1, p1 = _execute()
        _restore_state(session.engine, saved_state)
        h2, c2, p2 = _execute()
        self.assertEqual((c1, p1), (12, 16))
        self.assertEqual((c1, p1), (c2, p2))
        self.assertEqual(h1, h2)

    def test_experiment_twelve_other_creature_uses_live_power_and_ignores_opponent_noncreature(self) -> None:
        session, _ = _build_session(self.db, 2026122095)
        engine = session.engine
        _add_card(engine, EXPERIMENT_TWELVE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="A-exp12")

        # 1. Opponent turns creature face up -> NO trigger
        opp_fd = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", face_down=True, face_down_method="disguise")
        _turn_face_up(engine, opp_fd, "B")
        self.assertEqual(len(engine.state.stack), 0)

        # 2. Controller turns non-creature (Forest) face up -> NO trigger
        land_fd = _add_card(engine, "Forest", seat="A", zone="battlefield", face_down=True, face_down_method="manifest")
        _turn_face_up(engine, land_fd, "A")
        self.assertEqual(len(engine.state.stack), 0)

        # 3. Controller turns creature face up and pumps it before resolution -> reads live power!
        bear_fd = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A-bear", face_down=True, face_down_method="disguise")
        _turn_face_up(engine, bear_fd, "A")
        self.assertEqual(len(engine.state.stack), 1)
        # Add +3/+3 counters before resolution so live power is 5 (2 + 3)
        bear_fd.counters["+1/+1"] = 3
        engine._grant_priority(engine.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        # Gets 5 more +1/+1 counters -> 8 total counters (10/10)!
        self.assertEqual(bear_fd.counters.get("+1/+1", 0), 8)
        self.assertEqual(engine._numeric_stat(bear_fd.object_id, "power"), 10)

        # 4. Creature leaves battlefield before resolution -> clean no-op
        bear2 = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A-bear2", face_down=True, face_down_method="disguise")
        _turn_face_up(engine, bear2, "A")
        self.assertEqual(len(engine.state.stack), 1)
        engine.move_card(bear2.object_id, "graveyard", reason="removed")
        engine._grant_priority(engine.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session))


class P2Sb09PrintlifterOozeEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = engine_fixture_database(cls, "p2-sb09-cards.json")

    def test_printlifter_ooze_self_flip_counts_itself_and_replays_deterministically(self) -> None:
        session, _ = _build_session(self.db, 2026122096)
        ooze_orig = _add_card(
            session.engine,
            PRINTLIFTER_OOZE_ORACLE_ID,
            seat="A",
            zone="battlefield",
            by_oid=True,
            ref="A-ooze",
            face_down=True,
            face_down_method="disguise",
        )
        # Privacy check while face down
        self.assertIn("Printlifter Ooze", str(session.packet("pilot:A")))
        self.assertNotIn("Printlifter Ooze", str(session.packet("pilot:B")))

        saved_state = copy.deepcopy(session.engine.state)

        def _execute() -> tuple[str, int, int, int, list[str]]:
            eng = session.engine
            ooze = eng.state.cards[ooze_orig.object_id]
            # Only creature A controls is Printlifter Ooze itself -> X = 1!
            _turn_face_up(eng, ooze, "A")
            self.assertEqual(len(eng.state.stack), 1)
            self.assertIsNone(_pass_until_choice_or_clear(session))

            tokens = [c for c in eng.state.cards.values() if c.zone == "battlefield" and c.is_token and c.controller == "A"]
            self.assertEqual(len(tokens), 1)
            tok = tokens[0]
            counters = tok.counters.get("+1/+1", 0)
            power = eng._numeric_stat(tok.object_id, "power")
            toughness = eng._numeric_stat(tok.object_id, "toughness")
            eff = eng._effective_card_data(tok)
            keywords = sorted(str(k).casefold() for k in eff.get("keywords", ()))
            self.assertIn("ooze", str(eff.get("type_line", "")).casefold())
            self.assertIn("G", eff.get("colors", ()))
            return authoritative_state_hash(eng.state), counters, power, toughness, keywords

        h1, c1, p1, t1, kw1 = _execute()
        _restore_state(session.engine, saved_state)
        h2, c2, p2, t2, kw2 = _execute()
        self.assertEqual((c1, p1, t1), (1, 1, 1))
        self.assertIn("trample", kw1)
        self.assertEqual((c1, p1, t1, kw1), (c2, p2, t2, kw2))
        self.assertEqual(h1, h2)

    def test_printlifter_ooze_counts_other_creatures_and_ignores_opponents_and_noncreatures(self) -> None:
        session, _ = _build_session(self.db, 2026122097)
        engine = session.engine
        ooze = _add_card(engine, PRINTLIFTER_OOZE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="A-ooze")
        _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A-extra")
        _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="B-opp")  # opponent creature excluded

        # Opponent creature turns face up -> NO trigger
        opp_fd = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", face_down=True, face_down_method="disguise")
        _turn_face_up(engine, opp_fd, "B")
        self.assertEqual(len(engine.state.stack), 0)

        # Controlled non-creature turns face up -> NO trigger
        land_fd = _add_card(engine, "Forest", seat="A", zone="battlefield", face_down=True, face_down_method="manifest")
        _turn_face_up(engine, land_fd, "A")
        self.assertEqual(len(engine.state.stack), 0)

        # Controlled creature turns face up -> A now controls 3 creatures (ooze, extra, bear_fd) -> X = 3!
        bear_fd = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="A-bear-fd", face_down=True, face_down_method="disguise")
        _turn_face_up(engine, bear_fd, "A")
        self.assertEqual(len(engine.state.stack), 1)
        engine._grant_priority(engine.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        tokens = [c for c in engine.state.cards.values() if c.zone == "battlefield" and c.is_token and c.controller == "A"]
        self.assertEqual(len(tokens), 1)
        self.assertEqual(tokens[0].counters.get("+1/+1", 0), 3)
        self.assertEqual(engine._numeric_stat(tokens[0].object_id, "power"), 3)
        self.assertEqual(engine._numeric_stat(tokens[0].object_id, "toughness"), 3)

        # All creatures leave before resolution -> X = 0 (token enters 0/0 with 0 counters)
        _turn_face_up(engine, _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", face_down=True, face_down_method="disguise"), "A")
        self.assertEqual(len(engine.state.stack), 1)
        for c in list(_creatures_controlled_by(engine, "A")):
            engine.move_card(c.object_id, "graveyard", reason="wipe")
        engine._grant_priority(engine.state.active_player)
        self.assertIsNone(_pass_until_choice_or_clear(session))
        # Token died to SBAs (0 toughness, 0 counters) — already processed on priority grant!
        live_tokens = [c for c in engine.state.cards.values() if c.zone == "battlefield" and c.is_token and c.controller == "A"]
        self.assertEqual(len(live_tokens), 0)
        self.assertEqual(ooze.zone, "graveyard")


if __name__ == "__main__":
    unittest.main()
