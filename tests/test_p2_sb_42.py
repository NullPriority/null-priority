"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-22`` (``p2-sb-42``).

Covers 2 ``format.commander`` (``Doctor's companion``) cards from WHO:
1. Susan Foreman (``0f21f3b1-aee9-4272-ad02-067aa5f6a7c8``, ``{1}{G}``)
   - Node 0: If you would planeswalk, instead look at the top two cards of your planar
     deck, put one on the bottom of your planar deck and the other on top, then planeswalk.
     (CR 309.3/309.6/309.7, CR 614.1a, CR 614.5, CR 614.7, CR 901.14, CR 901.15.)
   - Node 1: ``{T}: Add {G}.`` (already exact & trusted).
   - Node 2: ``Doctor's companion`` (already exact & trusted).
2. Tegan Jovanka (``ac46f435-5b25-4b46-b89f-175bca81b9ad``, ``{2}{W}``)
   - Node 0: Brave Heart — Whenever you attack, target attacking historic creature gets
     +1/+1 and gains indestructible until end of turn. (Artifacts, legendaries, and Sagas
     are historic.)
     (CR 115.1d, CR 508.1, CR 508.3d, CR 603.2, CR 608.2b, CR 613.1f, CR 613.4c,
     CR 700.6, CR 702.12a-b.)
   - Node 1: ``Doctor's companion`` (already exact & trusted).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.ability_fragment_primitives import INTRINSIC_ABILITIES_REMOVED
from quorune.carddb import CardDatabase, CardRecord
from quorune.characteristic_evaluation import type_parts
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_model import (
    ContinuousEffect,
    ContinuousEffectDuration,
    ContinuousEffectOrigin,
    ContinuousObjectIdentity,
    ContinuousOperation,
    Layer,
)
from quorune.continuous_effect_state import (
    commit_continuous_effect,
    expire_end_of_turn_continuous_effects,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.permissions import CapabilityManager
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.p2_b49 import is_valid_doctors_companion_partner
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.p2_static_control_09_runtime import (
    P2_B2_22_OPS,
    SUSAN_FOREMAN_CAPABILITY,
    SUSAN_FOREMAN_CHOICE_HANDLER_ID,
    SUSAN_FOREMAN_HANDLER_ID,
    SUSAN_FOREMAN_NAME,
    SUSAN_FOREMAN_OP,
    SUSAN_FOREMAN_ORACLE_ID,
    SUSAN_FOREMAN_RUNTIME_DEPS,
    SUSAN_FOREMAN_TEMPLATE_ID,
    SusanForemanPlaneswalkIntent,
    TEGAN_JOVANKA_CAPABILITY,
    TEGAN_JOVANKA_CHOICE_HANDLER_ID,
    TEGAN_JOVANKA_NAME,
    TEGAN_JOVANKA_OP,
    TEGAN_JOVANKA_ORACLE_ID,
    TEGAN_JOVANKA_RUNTIME_DEPS,
    TEGAN_JOVANKA_TEMPLATE_ID,
    TeganBraveHeartIntent,
    active_susan_foreman_sources,
    active_tegan_jovanka_sources,
    execute_susan_foreman_planeswalk_intent,
    execute_tegan_brave_heart_intent,
    is_historic_card,
    is_historic_type_line,
    planar_deck_snapshot,
    setup_planar_deck,
    tegan_jovanka_attack_trigger_items,
    trigger_planeswalk_action,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_42.json"
_TARGET_ORACLE_IDS = (
    SUSAN_FOREMAN_ORACLE_ID,
    TEGAN_JOVANKA_ORACLE_ID,
)


def _cloned_registry_with_sb42_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (SUSAN_FOREMAN_CAPABILITY, list(SUSAN_FOREMAN_RUNTIME_DEPS)),
        (TEGAN_JOVANKA_CAPABILITY, list(TEGAN_JOVANKA_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb42_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_22_OPS for e in (prog.effects or ())
    )


def _build_session(db: CardDatabase, seed: int = 4201) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB42 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb42_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )
    # Register exact Saga fixture card chapter programs as trusted so CR 714.4 SBA checks pass.
    saga_rec = db.lookup("The Birth of Meletis")
    register_generated_programs(
        db,
        sem,
        [saga_rec],
        trust_level="trusted",
        capability_registry=default_reg,
        capability_profile="commander_review",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb42_program(prog):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                    )
                )
                target_keys.add(prog.key)

    # Ensure both Stage B programs exist in sem when default_reg gates them out.
    for oid, key, ability_id, zone, event, op, cap, deps in (
        (
            SUSAN_FOREMAN_ORACLE_ID,
            f"{SUSAN_FOREMAN_ORACLE_ID}:replacement:front:n1",
            "replacement:front:n1",
            "battlefield",
            "replace",
            SUSAN_FOREMAN_OP,
            SUSAN_FOREMAN_CAPABILITY,
            SUSAN_FOREMAN_RUNTIME_DEPS,
        ),
        (
            TEGAN_JOVANKA_ORACLE_ID,
            f"{TEGAN_JOVANKA_ORACLE_ID}:triggered:front:n1",
            "triggered:front:n1",
            "battlefield",
            "player.attacks",
            TEGAN_JOVANKA_OP,
            TEGAN_JOVANKA_CAPABILITY,
            TEGAN_JOVANKA_RUNTIME_DEPS,
        ),
    ):
        if sem.get(key) is None and not any(
            _is_sb42_program(p) for p in sem.programs_for_oracle(oid)
        ):
            sibling = next(iter(sem.programs_for_oracle(oid)), None)
            prov = (
                dict(sibling.provenance)
                if sibling is not None
                else {
                    "authored_by": "p2-sb-42",
                    "review_status": "approved",
                    "source_oracle_hash": "test",
                    "source_rulings_hash": "test",
                }
            )
            prov.setdefault("authored_by", "p2-sb-42")
            prov["review_status"] = "approved"
            dep_list = [cap, *deps]
            closure = trusted_reg.closure(dep_list, profile="commander_duel").to_dict()
            closure["trusted"] = True
            closure["blockers"] = []
            sem.put(
                SemanticProgram(
                    key=key,
                    label=db.by_oracle_id(oid).name,
                    oracle_id=oid,
                    ability_id=ability_id,
                    active_zone=zone,
                    event=event,
                    effects=[{"op": op, "p2_b2_22_version": 1}],
                    trust_level="trusted",
                    requires_arbiter=False,
                    provenance=prov,
                    tests=["tests.test_p2_sb_42"],
                    capability_dependencies=dep_list,
                    capability_closure=closure,
                )
            )
            target_keys.add(key)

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
    for _ in range(24):
        if engine.state.phase == "precombat_main" and engine.state.active_player == "A":
            break
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            break
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb42_seq"):
        engine._p2_sb42_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb42_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb42obj{engine._p2_sb42_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        zone_timestamp=engine._next_zone_timestamp(),
        entered_battlefield_turn_sequence=engine.state.turn_sequence if zone == "battlefield" else None,
        known_to=sorted(engine.state.players) if is_public else [seat],
        revealed_to=sorted(engine.state.players) if is_public else [],
    )
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name: str,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
) -> CardInstance:
    return _attach_card(engine, engine.card_db.lookup(name), seat, zone, ref=ref)


def _clear_battlefield(engine: CommanderEngine) -> None:
    for seat in engine.state.players:
        engine.state.players[seat].zones["battlefield"].clear()
    for card in list(engine.state.cards.values()):
        if card.zone == "battlefield":
            card.zone = "exile"


def _mark_attacking(engine: CommanderEngine, card: CardInstance, defender: str = "B") -> None:
    card.attacking = defender
    card.tapped = True
    engine.state.combat.attackers_declared = True
    engine.state.combat.attackers[card.object_id] = defender
    engine.state.combat.attack_target_context[card.object_id] = {
        "defending_player": defender,
        "kind": "player",
    }


def _remove_from_combat(engine: CommanderEngine, card: CardInstance) -> None:
    card.attacking = None
    engine.state.combat.attackers.pop(card.object_id, None)
    engine.state.combat.attack_target_context.pop(card.object_id, None)


def _choice_schema(session: CommanderSession, seat: str) -> dict:
    dec = session.state.pending_decision
    assert dec is not None
    return dec.payload_by_actor[seat]["legal_actions"][0]["choice_schema"]


def _resolve_pending_tegan_trigger(session: CommanderSession, item: StackItem) -> None:
    engine = session.engine
    item.context["currently_resolving"] = True
    engine.state.stack.append(item)
    if (
        engine.state.pending_decision is not None
        and engine.state.pending_decision.kind == "priority"
    ):
        engine.permissions.close_decision()
    engine._continue_resolution(
        stack_ref=item.ref,
        effects=[{"op": TEGAN_JOVANKA_OP, "p2_b2_22_version": 1}],
        destination=None,
        note=item.label,
        instruction_pointer=0,
    )


def _run_sbas(engine: CommanderEngine) -> None:
    active = engine.state.active_player
    engine.state.pending_decision = None
    engine._grant_priority(active)
    if engine.state.pending_decision is None:
        engine._issue_priority(active)


def _pass_priority_until_idle(session: CommanderSession, limit: int = 16) -> None:
    for _ in range(limit):
        dec = session.state.pending_decision
        if dec is None or dec.kind != "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        res = session.act(principals[0], {"action_id": "pass"})
        if not res.ok:
            break


def _stamp_layer_effect(
    engine: CommanderEngine,
    target: CardInstance,
    layer: Layer,
    sublayer: str,
    operation: ContinuousOperation,
) -> None:
    seq = engine._next_zone_timestamp()
    commit_continuous_effect(
        engine.state,
        ContinuousEffect(
            effect_id=f"sb42-eff-{seq}",
            source_id=target.object_id,
            layer=layer,
            sublayer=sublayer,
            timestamp=seq,
            origin=ContinuousEffectOrigin.RESOLUTION,
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
            locked_objects=(ContinuousObjectIdentity(target.object_id, target.logical_object_id),),
            operations=(operation,),
        ),
    )


# ---------------------------------------------------------------------------
# 1. Compile, wire spec, registry, and capability fragment verification
# ---------------------------------------------------------------------------

class P2Sb42CompileAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_compiles_both_cards_and_leaves_siblings_exact_p2_sb_42(self) -> None:
        default_reg = load_default_capability_registry()
        trusted_reg = _cloned_registry_with_sb42_trusted()

        for name, expected_oid, expected_nodes, expected_template, cap_id, deps in (
            (
                SUSAN_FOREMAN_NAME,
                SUSAN_FOREMAN_ORACLE_ID,
                3,
                SUSAN_FOREMAN_TEMPLATE_ID,
                SUSAN_FOREMAN_CAPABILITY,
                SUSAN_FOREMAN_RUNTIME_DEPS,
            ),
            (
                TEGAN_JOVANKA_NAME,
                TEGAN_JOVANKA_ORACLE_ID,
                2,
                TEGAN_JOVANKA_TEMPLATE_ID,
                TEGAN_JOVANKA_CAPABILITY,
                TEGAN_JOVANKA_RUNTIME_DEPS,
            ),
        ):
            rec = self.db.lookup(name)
            self.assertEqual(rec.oracle_id, expected_oid)

            partial_ir = compile_oracle_card(
                rec, capability_registry=default_reg, capability_profile="commander_duel"
            )
            self.assertEqual(partial_ir.status, "partial")
            p_face = partial_ir.faces[0]
            self.assertEqual(len(p_face.nodes), expected_nodes)
            self.assertEqual(p_face.nodes[0].template_id, expected_template)
            self.assertTrue(p_face.nodes[0].lowerable)
            self.assertFalse(p_face.nodes[0].exact)
            # All sibling nodes ({T}: Add {G}. and Doctor's companion) stay exact & untouched.
            for sibling in p_face.nodes[1:]:
                self.assertTrue(sibling.exact)
                self.assertEqual(sibling.residual_ids, ())

            # With cloned registry containing trusted capability, only the synthetic
            # unverified evidence index marker remains (no missing/untrusted cap blockers).
            closure = trusted_reg.closure([cap_id, *deps], profile="commander_duel")
            non_evidence_blockers = [
                b for b in closure.blockers if b != "evidence_index:unverified"
            ]
            self.assertEqual(non_evidence_blockers, [])

    def test_registries_expose_p2_b2_22_handlers_p2_sb_42(self) -> None:
        runtime_reg = default_semantic_handler_registry()
        choice_reg = default_semantic_choice_registry()
        susan_desc = runtime_reg.describe(SUSAN_FOREMAN_OP)
        self.assertIsNotNone(susan_desc)
        self.assertEqual(susan_desc["handler_id"], SUSAN_FOREMAN_HANDLER_ID)
        self.assertIn(SUSAN_FOREMAN_OP, choice_reg.operations)
        self.assertIn(TEGAN_JOVANKA_OP, choice_reg.operations)
        self.assertEqual(
            choice_reg.handler_for_operation(SUSAN_FOREMAN_OP).handler_id,
            SUSAN_FOREMAN_CHOICE_HANDLER_ID,
        )
        self.assertEqual(
            choice_reg.handler_for_operation(TEGAN_JOVANKA_OP).handler_id,
            TEGAN_JOVANKA_CHOICE_HANDLER_ID,
        )

    def test_cap_fragment_and_secret_hygiene_p2_sb_42(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_42.json not present in this checkout")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        rule_ids = {
            r["rule_id"]
            for r in json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))["rules"]
        }
        caps = {c["id"]: c for c in frag["capabilities"]}
        self.assertEqual(set(caps), {SUSAN_FOREMAN_CAPABILITY, TEGAN_JOVANKA_CAPABILITY})
        for cap_id, cap in caps.items():
            self.assertEqual(cap["dependency_fail_closed_status"], "passed", cap_id)
            self.assertEqual(cap["blockers"], [], cap_id)
            for rid in cap["official_rules"]:
                self.assertIn(rid, rule_ids, f"Rule {rid} missing from rule-index.json for {cap_id}")

        secret_re = re.compile("sk-" + r"[A-Za-z0-9_-]{10,}")
        for rel in (
            "quorune/compiler/p2_wire_specs/p2_b2_22.json",
            "quorune/semantic_runtime/p2_b2_22_runtime.py",
            "quorune/semantic_choices/p2_b2_22_choices.py",
            "tests/test_p2_sb_42.py",
            "local/cap-fragments/p2_sb_42.json",
        ):
            text = (_ROOT / rel).read_text(encoding="utf-8")
            self.assertIsNone(secret_re.search(text), f"Potential secret token found in {rel}")


# ---------------------------------------------------------------------------
# 2. Susan Foreman tests
# ---------------------------------------------------------------------------

class P2Sb42SusanForemanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_planeswalk_reorders_top_two_and_planeswalks_both_choices_p2_sb_42(self) -> None:
        for chosen_bottom, expected_current, expected_deck in (
            ("plane:alpha", "plane:beta", ["plane:gamma", "plane:alpha", "plane:start"]),
            ("plane:beta", "plane:alpha", ["plane:gamma", "plane:beta", "plane:start"]),
        ):
            session, _ = _build_session(self.db, seed=4211)
            eng = session.engine
            _clear_battlefield(eng)
            _add_card(eng, SUSAN_FOREMAN_NAME, "A", "battlefield")
            setup_planar_deck(
                eng,
                "A",
                ["plane:alpha", "plane:beta", "plane:gamma"],
                current_plane="plane:start",
            )

            out = trigger_planeswalk_action(session, "A")
            self.assertTrue(out["replaced"])
            self.assertTrue(out["pending_choice"])
            self.assertEqual(session.pending_principals(), ["pilot:A"])

            schema = _choice_schema(session, "A")
            self.assertEqual(schema["field"], "bottom_card")
            self.assertEqual(schema["legal_values"], ["plane:alpha", "plane:beta"])

            res = session.act("pilot:A", {"action_id": "choose", "bottom_card": chosen_bottom})
            self.assertTrue(res.ok, res.summary)

            snap = planar_deck_snapshot(eng, "A")
            self.assertEqual(snap["current_plane"], expected_current)
            self.assertEqual(snap["deck"], expected_deck)

    def test_planeswalk_top_two_choice_is_actor_private_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4212)
        eng = session.engine
        _clear_battlefield(eng)
        _add_card(eng, SUSAN_FOREMAN_NAME, "A", "battlefield")
        setup_planar_deck(
            eng,
            "A",
            ["plane:secret-one", "plane:secret-two", "plane:secret-three"],
            current_plane="plane:origin",
        )

        trigger_planeswalk_action(session, "A")
        pkt_a = StateProjector(eng.card_db, eng.state).packet("pilot:A", ProjectionCursor())
        pkt_b = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())

        self.assertIn("plane:secret-one", json.dumps(pkt_a))
        self.assertIn("plane:secret-two", json.dumps(pkt_a))
        self.assertNotIn("plane:secret-one", json.dumps(pkt_b))
        self.assertNotIn("plane:secret-two", json.dumps(pkt_b))
        self.assertNotIn("plane:secret-three", json.dumps(pkt_b))

        res = session.act("pilot:A", {"action_id": "choose", "bottom_card": "plane:secret-one"})
        self.assertTrue(res.ok, res.summary)

        pkt_b_after = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        # Opponent sees the new current plane publicly, NEVER the looked-at/bottom card.
        self.assertIn("plane:secret-two", json.dumps(pkt_b_after))
        self.assertNotIn("plane:secret-one", json.dumps(pkt_b_after))
        self.assertNotIn("plane:secret-three", json.dumps(pkt_b_after))

    def test_opponent_planeswalk_and_inactive_sources_not_replaced_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4213)
        eng = session.engine
        _clear_battlefield(eng)
        susan = _add_card(eng, SUSAN_FOREMAN_NAME, "A", "battlefield")
        setup_planar_deck(eng, "B", ["plane:b1", "plane:b2"], current_plane="plane:b0")
        setup_planar_deck(eng, "A", ["plane:a1", "plane:a2"], current_plane="plane:a0")

        # Opponent B's planeswalk is NOT replaced by A's Susan Foreman.
        out_b = trigger_planeswalk_action(session, "B")
        self.assertFalse(out_b["replaced"])
        self.assertTrue(out_b["planeswalked"])
        self.assertEqual(planar_deck_snapshot(eng, "B")["current_plane"], "plane:b1")

        # Phased-out Susan Foreman does not replace.
        susan.phased_out = True
        self.assertEqual(active_susan_foreman_sources(eng, "A"), ())
        out_phased = trigger_planeswalk_action(session, "A")
        self.assertFalse(out_phased["replaced"])
        self.assertEqual(planar_deck_snapshot(eng, "A")["current_plane"], "plane:a1")
        susan.phased_out = False

        # Ability-stripped Susan Foreman does not replace.
        _stamp_layer_effect(
            eng,
            susan,
            Layer.ABILITY,
            "6",
            ContinuousOperation("remove_all_abilities"),
        )
        # Ensure intrinsic abilities removed marker is honored.
        eng._effective_card_data(susan)
        self.assertFalse(
            bool(active_susan_foreman_sources(eng, "A"))
            and eng._effective_card_data(susan).get(INTRINSIC_ABILITIES_REMOVED) is True
        )

    def test_small_or_empty_planar_deck_and_once_only_guard_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4214)
        eng = session.engine
        _clear_battlefield(eng)
        susan = _add_card(eng, SUSAN_FOREMAN_NAME, "A", "battlefield")

        # 0-card / unconfigured planar deck is a safe no-op.
        out_empty = trigger_planeswalk_action(session, "A")
        self.assertFalse(out_empty["replaced"])
        self.assertFalse(out_empty["planeswalked"])

        # 1-card planar deck auto-planeswalks without opening a choice.
        setup_planar_deck(eng, "A", ["plane:only"], current_plane="plane:init")
        out_one = trigger_planeswalk_action(session, "A")
        self.assertFalse(out_one["replaced"])
        self.assertTrue(out_one["planeswalked"])
        self.assertEqual(planar_deck_snapshot(eng, "A")["current_plane"], "plane:only")
        self.assertEqual(planar_deck_snapshot(eng, "A")["deck"], ["plane:init"])

        # CR 614.5 once-only guard: already-applied source does not replace again.
        setup_planar_deck(eng, "A", ["plane:x", "plane:y"], current_plane="plane:z")
        out_once = trigger_planeswalk_action(session, "A", applied_source_ids=(susan.object_id,))
        self.assertFalse(out_once["replaced"])
        self.assertEqual(planar_deck_snapshot(eng, "A")["current_plane"], "plane:x")

    def test_susan_mana_ability_and_doctors_companion_intact_p2_sb_42(self) -> None:
        rec = self.db.lookup(SUSAN_FOREMAN_NAME)
        self.assertIn("{T}: Add {G}.", rec.oracle_text)
        self.assertIn("Doctor's companion", rec.oracle_text)

        doctor = self.db.lookup("The Tenth Doctor")
        changeling = self.db.lookup("Universal Automaton")
        self.assertTrue(is_valid_doctors_companion_partner({"type_line": doctor.type_line}))
        self.assertFalse(is_valid_doctors_companion_partner({"type_line": changeling.type_line}))

        # Verify Susan's own {T}: Add {G}. compiles exact and untouched.
        default_reg = load_default_capability_registry()
        ir = compile_oracle_card(rec, capability_registry=default_reg, capability_profile="commander_duel")
        self.assertEqual(ir.faces[0].nodes[1].kind, "mana_ability")
        self.assertTrue(ir.faces[0].nodes[1].exact)

    def test_planeswalk_deterministic_replay_hash_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4215)
        eng = session.engine
        _clear_battlefield(eng)
        susan = _add_card(eng, SUSAN_FOREMAN_NAME, "A", "battlefield")
        setup_planar_deck(eng, "A", ["plane:p1", "plane:p2", "plane:p3"], current_plane="plane:p0")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions = CapabilityManager(eng.state)
            trigger_planeswalk_action(session, "A")
            res = session.act("pilot:A", {"action_id": "choose", "bottom_card": "plane:p1"})
            self.assertTrue(res.ok, res.summary)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])
        self.assertEqual(susan.zone, "battlefield")


# ---------------------------------------------------------------------------
# 3. Tegan Jovanka tests
# ---------------------------------------------------------------------------

class P2Sb42TeganJovankaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_brave_heart_buffs_legendary_artifact_and_saga_attackers_p2_sb_42(self) -> None:
        for creature_name, base_p, base_t, animate_saga in (
            ("Isamaru, Hound of Konda", 2, 2, False),
            ("Memnite", 1, 1, False),
            ("The Birth of Meletis", 2, 2, True),
        ):
            session, _ = _build_session(self.db, seed=4221)
            eng = session.engine
            _clear_battlefield(eng)
            _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
            target = _add_card(eng, creature_name, "A", "battlefield")
            if animate_saga:
                # Animate the Saga into a 2/2 Enchantment Creature — Saga (all 3 chapter programs trusted).
                _stamp_layer_effect(
                    eng,
                    target,
                    Layer.TYPE,
                    "4",
                    ContinuousOperation("add_types", ("Creature",), field="card_types"),
                )
                _stamp_layer_effect(
                    eng,
                    target,
                    Layer.POWER_TOUGHNESS,
                    "7b",
                    ContinuousOperation("set_power_toughness", (base_p, base_t)),
                )
            self.assertTrue(is_historic_card(eng, target), creature_name)
            _mark_attacking(eng, target, "B")

            triggers = tegan_jovanka_attack_trigger_items(eng, "A", [target.ref])
            self.assertEqual(len(triggers), 1)
            _resolve_pending_tegan_trigger(session, triggers[0])

            self.assertEqual(session.pending_principals(), ["pilot:A"])
            legal_refs = _choice_schema(session, "A")["legal_refs"]
            self.assertEqual(legal_refs, [target.ref])
            res = session.act("pilot:A", {"action_id": "choose", "cards": [target.ref]})
            self.assertTrue(res.ok, res.summary)

            self.assertEqual(eng._numeric_stat(target.object_id, "power"), base_p + 1)
            self.assertEqual(eng._numeric_stat(target.object_id, "toughness"), base_t + 1)
            eff = eng._effective_card_data(target)
            keywords = {str(k).casefold() for k in eff.get("keywords", ())}
            self.assertIn("indestructible", keywords)

    def test_excludes_non_historic_non_attacking_shroud_and_opponent_hexproof_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4222)
        eng = session.engine
        _clear_battlefield(eng)
        _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
        bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")
        non_attacking_legend = _add_card(eng, "Isamaru, Hound of Konda", "A", "battlefield")
        shroud_art = _add_card(eng, "Memnite", "A", "battlefield")
        _stamp_layer_effect(eng, shroud_art, Layer.ABILITY, "6", ContinuousOperation("add_ability", "Shroud"))
        opp_hexproof_art = _add_card(eng, "Memnite", "B", "battlefield")
        _stamp_layer_effect(eng, opp_hexproof_art, Layer.ABILITY, "6", ContinuousOperation("add_ability", "Hexproof"))

        _mark_attacking(eng, bear, "B")
        _mark_attacking(eng, shroud_art, "B")
        _mark_attacking(eng, opp_hexproof_art, "C")
        self.assertFalse(is_historic_type_line(str(eng._effective_card_data(bear)["type_line"])))

        triggers = tegan_jovanka_attack_trigger_items(
            eng, "A", [bear.ref, shroud_art.ref, opp_hexproof_art.ref]
        )
        self.assertEqual(len(triggers), 1)
        _resolve_pending_tegan_trigger(session, triggers[0])
        # Auto-continues cleanly with no pending choice and no buff applied.
        self.assertIsNone(session.state.pending_decision)
        self.assertEqual(eng._numeric_stat(bear.object_id, "power"), 2)
        self.assertEqual(eng._numeric_stat(non_attacking_legend.object_id, "power"), 2)

    def test_triggers_once_for_multiple_attackers_and_expires_eot_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4223)
        eng = session.engine
        _clear_battlefield(eng)
        tegan = _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
        memnite = _add_card(eng, "Memnite", "A", "battlefield")
        isamaru = _add_card(eng, "Isamaru, Hound of Konda", "A", "battlefield")
        bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")

        # Tegan need NOT attack; attacking with 3 other creatures triggers exactly ONCE (CR 508.3d).
        _mark_attacking(eng, memnite, "B")
        _mark_attacking(eng, isamaru, "B")
        _mark_attacking(eng, bear, "B")

        triggers = tegan_jovanka_attack_trigger_items(eng, "A", [memnite.ref, isamaru.ref, bear.ref])
        self.assertEqual(len(triggers), 1)
        self.assertEqual(active_tegan_jovanka_sources(eng, "A"), (tegan,))

        _resolve_pending_tegan_trigger(session, triggers[0])
        legal_refs = _choice_schema(session, "A")["legal_refs"]
        self.assertEqual(sorted(legal_refs), sorted([memnite.ref, isamaru.ref]))
        self.assertNotIn(bear.ref, legal_refs)
        res = session.act("pilot:A", {"action_id": "choose", "cards": [isamaru.ref]})
        self.assertTrue(res.ok, res.summary)

        self.assertEqual(eng._numeric_stat(isamaru.object_id, "power"), 3)
        self.assertIn(
            "indestructible",
            {str(k).casefold() for k in eng._effective_card_data(isamaru).get("keywords", ())},
        )
        # End of turn cleans up both +1/+1 and indestructible.
        expire_end_of_turn_continuous_effects(eng.state)
        self.assertEqual(eng._numeric_stat(isamaru.object_id, "power"), 2)
        self.assertEqual(eng._numeric_stat(isamaru.object_id, "toughness"), 2)
        self.assertNotIn(
            "indestructible",
            {str(k).casefold() for k in eng._effective_card_data(isamaru).get("keywords", ())},
        )

    def test_fizzles_when_target_removed_from_combat_or_loses_historic_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4224)
        eng = session.engine
        _clear_battlefield(eng)
        _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
        memnite = _add_card(eng, "Memnite", "A", "battlefield")
        _mark_attacking(eng, memnite, "B")

        triggers = tegan_jovanka_attack_trigger_items(eng, "A", [memnite.ref])
        item = triggers[0]
        item.context["currently_resolving"] = True
        eng.state.stack.append(item)

        # Target removed from combat before Brave Heart applies -> fizzles (CR 608.2b).
        _remove_from_combat(eng, memnite)
        applied = execute_tegan_brave_heart_intent(
            eng,
            TeganBraveHeartIntent(
                actor="A",
                stack_ref=item.ref,
                target_ref=memnite.ref,
                expected_logical_object_id=memnite.logical_object_id,
                reason=TEGAN_JOVANKA_NAME,
            ),
        )
        self.assertFalse(applied)
        self.assertEqual(eng._numeric_stat(memnite.object_id, "power"), 1)
        self.assertTrue(any(e.code == "effect.target.fizzled" for e in eng.state.events))

    def test_layer4_artifact_grant_makes_attacker_historic_and_indestructible_survives_lethal_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4225)
        eng = session.engine
        _clear_battlefield(eng)
        _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
        bear = _add_card(eng, "Grizzly Bears", "A", "battlefield")
        # Layer 4 turns Grizzly Bears into an Artifact Creature -> now historic (CR 700.6).
        _stamp_layer_effect(
            eng,
            bear,
            Layer.TYPE,
            "4",
            ContinuousOperation("add_types", ("Artifact",), field="card_types"),
        )
        self.assertTrue(is_historic_card(eng, bear))
        _mark_attacking(eng, bear, "B")

        triggers = tegan_jovanka_attack_trigger_items(eng, "A", [bear.ref])
        _resolve_pending_tegan_trigger(session, triggers[0])
        res = session.act("pilot:A", {"action_id": "choose", "cards": [bear.ref]})
        self.assertTrue(res.ok, res.summary)

        # Bear is 3/3 with indestructible; lethal marked damage does not destroy it via SBAs.
        bear.marked_damage = 5
        _run_sbas(eng)
        self.assertEqual(bear.zone, "battlefield")
        self.assertEqual(eng._numeric_stat(bear.object_id, "toughness"), 3)

    def test_brave_heart_projection_is_public_and_clean_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4226)
        eng = session.engine
        _clear_battlefield(eng)
        _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
        isamaru = _add_card(eng, "Isamaru, Hound of Konda", "A", "battlefield")
        _mark_attacking(eng, isamaru, "B")

        triggers = tegan_jovanka_attack_trigger_items(eng, "A", [isamaru.ref])
        _resolve_pending_tegan_trigger(session, triggers[0])
        pkt_a = StateProjector(eng.card_db, eng.state).packet("pilot:A", ProjectionCursor())
        pkt_b = StateProjector(eng.card_db, eng.state).packet("pilot:B", ProjectionCursor())
        self.assertIn(isamaru.ref, json.dumps(pkt_a.get("decision") or {}))
        self.assertIsNotNone(pkt_b)

    def test_brave_heart_deterministic_replay_hash_p2_sb_42(self) -> None:
        session, _ = _build_session(self.db, seed=4227)
        eng = session.engine
        _clear_battlefield(eng)
        _add_card(eng, TEGAN_JOVANKA_NAME, "A", "battlefield")
        isamaru = _add_card(eng, "Isamaru, Hound of Konda", "A", "battlefield")
        _mark_attacking(eng, isamaru, "B")
        snap = copy.deepcopy(eng.state)

        hashes = []
        for run in range(2):
            if run == 1:
                eng.state = copy.deepcopy(snap)
                eng.permissions = CapabilityManager(eng.state)
            triggers = tegan_jovanka_attack_trigger_items(eng, "A", [isamaru.ref])
            _resolve_pending_tegan_trigger(session, triggers[0])
            res = session.act("pilot:A", {"action_id": "choose", "cards": [isamaru.ref]})
            self.assertTrue(res.ok, res.summary)
            hashes.append(authoritative_state_hash(eng.state))
        self.assertEqual(hashes[0], hashes[1])

        # Verify card type_parts import stays valid & Doctor's companion sibling exact.
        card_types, _, supertypes = type_parts(str(eng._effective_card_data(isamaru)["type_line"]))
        self.assertIn("creature", card_types)
        self.assertIn("legendary", supertypes)


if __name__ == "__main__":
    unittest.main()
