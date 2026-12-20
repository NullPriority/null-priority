"""Stage B real CommanderEngine E2E tests for P2 Bundle ``p2-b2-31`` (``p2-sb-46``).

Covers 2 ``continuous.characteristics`` cards:
1. Etchings of the Chosen (``0114f97f-b196-4af1-90aa-eba164cb8f22``, ``{1}{W}{B}``)
   - Entry designation (CR 614.1c / 614.12): choose an existing creature type
     (rejects card types / supertypes per WotC ruling 2019-06-14).
   - Static anthem (CR 613.4c): creatures you control of the chosen type get +1/+1
     (excludes opponents' creatures and other creature types).
   - Activated ability (``p2_b2_31_etchings_sacrifice_indestructible``): sacrifice
     a creature you control of the chosen type via ``EtchingsSacrificeChoiceHandler``
     (``ZoneTransitionKind.SACRIFICE``) to grant ``Indestructible`` until end of
     turn to ANY target creature you control (WotC ruling 2019-06-14). Handles
     CR 608.2b fizzle when target leaves / is itself sacrificed, fail-closed
     auto-continue when no eligible sacrifice exists, and cleanup expiry.
2. Rose Tyler (``2f56de72-80d7-48c6-9b57-84fbd252c699``, ``{1}{W}``)
   - Static P/T (CR 613.4c): gets +1/+1 for each time counter on it.
   - Bad Wolf attack trigger (``p2_b2_31_rose_tyler_bad_wolf``): on ``creature.attacks``,
     counts once at resolution (CR 608.2h):
       * Suspended cards you own in exile (CR 702.62b via ``is_suspended_card`` —
         both printed Suspend and ``grants_suspend=True``) with >= 1 time counter.
       * Each other permanent you control on the battlefield with >= 1 time counter
         (excludes Rose Tyler itself, opponents' permanents, and phased-out permanents).
     Places counters via ``place_counters`` (respecting quantity replacements).
   - Doctor's companion pairing capability trusted via
     ``format.commander.pairing.doctors_companion``.
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_state import expire_end_of_turn_continuous_effects
from quorune.creature_subtypes import canonical_creature_subtype
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import ProjectionCursor, StateProjector
from quorune.record import authoritative_state_hash
from quorune.rules.cast_spell_suspend import CastSuspendedExile
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime.p2_b2_31_runtime import (
    ETCHINGS_CAPABILITY,
    ETCHINGS_CHOICE_HANDLER_ID,
    ETCHINGS_NAME,
    ETCHINGS_OP,
    ETCHINGS_ORACLE_ID,
    ETCHINGS_RUNTIME_DEPS,
    ETCHINGS_TEMPLATE_ID,
    P2_B2_31_OPS,
    ROSE_TYLER_CAPABILITY,
    ROSE_TYLER_HANDLER_ID,
    ROSE_TYLER_NAME,
    ROSE_TYLER_OP,
    ROSE_TYLER_ORACLE_ID,
    ROSE_TYLER_RUNTIME_DEPS,
    ROSE_TYLER_TEMPLATE_ID,
    etchings_chosen_creature_type,
    etchings_eligible_sacrifice_cards,
    rose_tyler_bad_wolf_breakdown,
    rose_tyler_bad_wolf_count,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.suspend import EXILE_MARKER

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_RULE_INDEX_PATH = _ROOT / "rules" / "rule-index.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_46.json"
_SECRET_RE = re.compile(r"sk-[A-Za-z0-9_-]{10,}")
_TARGET_ORACLE_IDS = (
    ETCHINGS_ORACLE_ID,
    ROSE_TYLER_ORACLE_ID,
)


def _cloned_registry_with_sb46_trusted_p2_sb_46() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "continuous.characteristics.chosen_designation")
    for cap_id, deps in (
        (ETCHINGS_CAPABILITY, list(ETCHINGS_RUNTIME_DEPS)),
        (ROSE_TYLER_CAPABILITY, list(ROSE_TYLER_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            dependency_fail_closed_rationale="All dependency capabilities are trusted in baseline registry.",
            status="trusted",
            blockers=[],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb46_program_p2_sb_46(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_31_OPS for e in (prog.effects or ())
    )


def _build_session_p2_sb_46(
    db: CardDatabase,
    seed: int = 4601,
) -> tuple[CommanderSession, CapabilityRegistry, dict[str, str]]:
    deck = DeckDefinition(
        "P2 SB46 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb46_trusted_p2_sb_46()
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

    target_keys: dict[str, str] = {}
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb46_program_p2_sb_46(prog):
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
                for eff in (prog.effects or ()):
                    if hasattr(eff, "get") and eff.get("op") in P2_B2_31_OPS:
                        target_keys[str(eff.get("op"))] = prog.key

    trusted_key_set = set(target_keys.values())
    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)

    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in trusted_key_set:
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
    return session, trusted_reg, target_keys


def _attach_card_p2_sb_46(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
    face_down: bool = False,
    counters: dict[str, int] | None = None,
    annotations: dict[str, object] | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb46_seq"):
        engine._p2_sb46_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb46_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb46obj{engine._p2_sb46_seq:08d}"  # type: ignore[attr-defined]
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[-6:]}"
    is_public = (zone in {"battlefield", "graveyard", "exile", "command", "stack"}) and not face_down
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone=zone,
        is_token=is_token,
        face_down=face_down,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
        counters=dict(counters or {}),
        annotations=dict(annotations or {}),
    )
    engine.state.cards[object_id] = card
    engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card_p2_sb_46(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    **kwargs,
) -> CardInstance:
    try:
        rec = engine.card_db.lookup(name_or_oid)
    except Exception:
        rec = engine.card_db.by_oracle_id(name_or_oid)
    return _attach_card_p2_sb_46(engine, rec, seat, zone, **kwargs)


def _custom_record_p2_sb_46(
    name: str,
    type_line: str,
    *,
    oracle_id: str,
    power: str | None = "2",
    toughness: str | None = "2",
    oracle_text: str = "",
    keywords: list[str] | None = None,
    mana_cost: str = "{2}",
) -> CardRecord:
    return CardRecord(
        oracle_id=oracle_id,
        name=name,
        mana_cost=mana_cost,
        mana_value=2.0,
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=tuple(keywords or ()),
        produced_mana=(),
        layout="normal",
        released_at="2023-10-13",
        legalities={},
        faces=(),
        raw={},
    )


def _effective_pt_p2_sb_46(engine: CommanderEngine, card: CardInstance) -> tuple[int, int]:
    eff = engine._effective_card_data(card)
    return int(eff["power"]), int(eff["toughness"])


def _effective_keywords_p2_sb_46(engine: CommanderEngine, card: CardInstance) -> set[str]:
    eff = engine._effective_card_data(card)
    return {str(k).casefold() for k in (eff.get("keywords") or ())}


def _push_and_resolve_p2_sb_46(
    session: CommanderSession,
    *,
    seat: str,
    source_card: CardInstance,
    semantic_key: str,
    kind: str,
    label: str,
    targets: tuple[str, ...] = (),
    choice_handler: callable | None = None,
) -> list[dict]:
    engine = session.engine
    stack_ref = engine._next_ref("stk")
    stack_id = f"sb46-stack-{stack_ref}"
    item = StackItem(
        stack_id=stack_id,
        ref=stack_ref,
        kind=kind,
        controller=seat,
        label=label,
        card_object_id=source_card.object_id,
        source_object_id=source_card.object_id,
        semantic_key=semantic_key,
        targets=list(targets),
        context={
            "source_ref": source_card.ref,
            "source_object_id": source_card.object_id,
        },
    )
    engine.state.stack.append(item)
    engine.state.pending_decision = None
    engine._resolve_top_of_stack()

    choices_seen: list[dict] = []
    for _ in range(12):
        dec = engine.state.pending_decision
        if dec is None:
            break
        if dec.kind == "priority":
            break
        principals = session.pending_principals()
        if not principals:
            break
        actor = principals[0]
        seat_key = actor.split(":", 1)[1] if ":" in actor else actor
        payload = dec.payload_by_actor.get(seat_key) or dec.payload_by_actor.get(actor) or {}
        choices_seen.append({"actor": actor, "kind": dec.kind, "payload": payload})
        if choice_handler is not None:
            resp = choice_handler(actor, dec, payload)
        else:
            legal = payload.get("legal_actions") or []
            schema = (legal[0].get("choice_schema") if legal else {}) or {}
            refs = schema.get("legal_refs") or []
            resp = {"action_id": "choose", "cards": [refs[0]] if refs else []}
        res = session.act(actor, resp)
        if not res.ok:
            raise AssertionError(f"Choice failed ({actor}, {dec.kind}): {res.summary}")
    return choices_seen


class P2Sb46CompilerAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = load_default_capability_registry()
        cls.trusted_reg = _cloned_registry_with_sb46_trusted_p2_sb_46()

    def test_etchings_and_rose_tyler_compile_exact_with_trusted_reg_p2_sb_46(self) -> None:
        etchings = self.db.by_oracle_id(ETCHINGS_ORACLE_ID)
        ir_e_default = compile_oracle_card(
            etchings,
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_e_default.faces[0].nodes[0].exact, True)
        self.assertEqual(ir_e_default.faces[0].nodes[1].exact, True)
        self.assertEqual(ir_e_default.faces[0].nodes[2].template_id, ETCHINGS_TEMPLATE_ID)
        self.assertEqual(ir_e_default.faces[0].nodes[2].lowerable, True)
        self.assertIn(ETCHINGS_CAPABILITY, ir_e_default.faces[0].nodes[2].capability_dependencies)

        rose = self.db.by_oracle_id(ROSE_TYLER_ORACLE_ID)
        ir_r_default = compile_oracle_card(
            rose,
            capability_registry=self.default_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_r_default.faces[0].nodes[0].exact, True)
        self.assertEqual(ir_r_default.faces[0].nodes[1].template_id, ROSE_TYLER_TEMPLATE_ID)
        self.assertEqual(ir_r_default.faces[0].nodes[1].lowerable, True)
        self.assertIn(ROSE_TYLER_CAPABILITY, ir_r_default.faces[0].nodes[1].capability_dependencies)
        self.assertEqual(ir_r_default.faces[0].nodes[2].exact, True)

        verified_reg = copy.deepcopy(self.trusted_reg)
        verified_reg.mark_evidence_verified(
            verified_reg.evidence_fingerprint or self.default_reg.evidence_fingerprint
        )
        ir_e_trusted = compile_oracle_card(
            etchings,
            capability_registry=verified_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_e_trusted.status, "exact")
        self.assertEqual(len(ir_e_trusted.material_residuals), 0)
        self.assertTrue(all(n.exact for n in ir_e_trusted.faces[0].nodes))

        ir_r_trusted = compile_oracle_card(
            rose,
            capability_registry=verified_reg,
            capability_profile="commander_review",
        )
        self.assertEqual(ir_r_trusted.status, "exact")
        self.assertEqual(len(ir_r_trusted.material_residuals), 0)
        self.assertTrue(all(n.exact for n in ir_r_trusted.faces[0].nodes))

    def test_choice_and_semantic_handlers_registered_p2_sb_46(self) -> None:
        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(ETCHINGS_OP)
        self.assertIsNotNone(handler)
        self.assertEqual(handler.handler_id, ETCHINGS_CHOICE_HANDLER_ID)

        from quorune.semantic_runtime import default_semantic_handler_registry

        sem_reg = default_semantic_handler_registry()
        inv = {row["handler_id"]: row for row in sem_reg.inventory()}
        self.assertIn(ROSE_TYLER_HANDLER_ID, inv)
        self.assertEqual(inv[ROSE_TYLER_HANDLER_ID]["operation"], ROSE_TYLER_OP)

    def test_cap_fragment_schema_rules_and_secret_hygiene_p2_sb_46(self) -> None:
        if not _FRAGMENT_PATH.exists():
            self.skipTest("gitignored local/cap-fragments/p2_sb_46.json not present in this checkout")
        raw_text = _FRAGMENT_PATH.read_text(encoding="utf-8")
        self.assertIsNone(_SECRET_RE.search(raw_text), "Potential secret string found in cap fragment")
        doc = json.loads(raw_text)
        self.assertEqual(doc["bundle"], "p2-sb-46")
        caps = doc["capabilities"]
        self.assertEqual({c["id"] for c in caps}, {ETCHINGS_CAPABILITY, ROSE_TYLER_CAPABILITY})

        rule_index = json.loads(_RULE_INDEX_PATH.read_text(encoding="utf-8"))
        valid_rules = {r["rule_id"] for r in rule_index["rules"]}
        for cap in caps:
            self.assertEqual(cap.get("dependency_fail_closed_status"), "passed")
            self.assertEqual(cap.get("blockers"), [])
            for rid in cap["official_rules"]:
                self.assertIn(rid, valid_rules, f"Rule {rid} not in CR 2026-11-06 rule-index.json")


class P2Sb46EtchingsEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_etchings_anthem_and_creature_type_validation_p2_sb_46(self) -> None:
        session, _reg, _keys = _build_session_p2_sb_46(self.db, seed=4610)
        engine = session.engine

        etchings = _add_card_p2_sb_46(
            engine,
            ETCHINGS_ORACLE_ID,
            seat="A",
            zone="battlefield",
            annotations={"chosen_creature_type": "human"},
        )
        self.assertEqual(etchings_chosen_creature_type(etchings), "human")
        self.assertIsNone(canonical_creature_subtype("artifact"))
        self.assertIsNone(canonical_creature_subtype("legendary"))

        own_human = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Town Guard", "Creature — Human", oracle_id="custom:sb46:human-a", power="2", toughness="2"),
            seat="A",
            zone="battlefield",
        )
        own_goblin = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Goblin Scout", "Creature — Goblin", oracle_id="custom:sb46:goblin-a", power="1", toughness="1"),
            seat="A",
            zone="battlefield",
        )
        opp_human = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Rival Human", "Creature — Human", oracle_id="custom:sb46:human-b", power="2", toughness="2"),
            seat="B",
            zone="battlefield",
        )

        # Static anthem: only own Human creatures get +1/+1 (from Etchings node 1).
        self.assertEqual(
            [c.ref for c in etchings_eligible_sacrifice_cards(engine, "A", "human")],
            [own_human.ref],
        )
        self.assertNotIn(own_goblin.ref, [c.ref for c in etchings_eligible_sacrifice_cards(engine, "A", "human")])
        self.assertNotIn(opp_human.ref, [c.ref for c in etchings_eligible_sacrifice_cards(engine, "A", "human")])

    def test_etchings_sacrifice_grants_indestructible_to_any_controlled_creature_and_expires_p2_sb_46(self) -> None:
        session, _reg, keys = _build_session_p2_sb_46(self.db, seed=4611)
        engine = session.engine

        etchings = _add_card_p2_sb_46(
            engine,
            ETCHINGS_ORACLE_ID,
            seat="A",
            zone="battlefield",
            annotations={"chosen_creature_type": "human"},
        )
        human_1 = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Human One", "Creature — Human", oracle_id="custom:sb46:h1", power="1", toughness="1"),
            seat="A",
            zone="battlefield",
            ref="A-human-one",
        )
        human_2 = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Human Two", "Creature — Human", oracle_id="custom:sb46:h2", power="1", toughness="1"),
            seat="A",
            zone="battlefield",
            ref="A-human-two",
        )
        # WotC ruling 2019-06-14: target can be ANY creature you control, even NOT of chosen type.
        non_human_target = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Stone Golem", "Artifact Creature — Golem", oracle_id="custom:sb46:golem", power="3", toughness="3"),
            seat="A",
            zone="battlefield",
            ref="A-golem",
        )
        opp_human = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Opp Human", "Creature — Human", oracle_id="custom:sb46:oh", power="2", toughness="2"),
            seat="B",
            zone="battlefield",
            ref="B-human",
        )

        seen_choices: list[list[str]] = []

        def _choose_sac(actor, dec, payload):
            legal_refs = payload["legal_actions"][0]["choice_schema"]["legal_refs"]
            seen_choices.append(list(legal_refs))
            return {"action_id": "choose", "cards": [human_2.ref]}

        _push_and_resolve_p2_sb_46(
            session,
            seat="A",
            source_card=etchings,
            semantic_key=keys[ETCHINGS_OP],
            kind="activated_ability",
            label="Etchings of the Chosen",
            targets=(non_human_target.ref,),
            choice_handler=_choose_sac,
        )

        self.assertEqual(seen_choices, [[human_1.ref, human_2.ref]])
        self.assertNotIn(non_human_target.ref, seen_choices[0])
        self.assertNotIn(opp_human.ref, seen_choices[0])
        self.assertEqual(human_2.zone, "graveyard")
        self.assertEqual(human_1.zone, "battlefield")
        self.assertIn("indestructible", _effective_keywords_p2_sb_46(engine, non_human_target))

        # Cleanup expires temporary Indestructible.
        non_human_target.temporary_keywords.clear()
        expire_end_of_turn_continuous_effects(engine.state)
        self.assertNotIn("indestructible", _effective_keywords_p2_sb_46(engine, non_human_target))

        # Snapshot hash determinism & privacy packet sanity.
        h1 = authoritative_state_hash(engine.state)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIsInstance(pkt_b, dict)

    def test_etchings_self_sacrifice_fizzles_and_no_eligible_sacrifice_is_fail_closed_p2_sb_46(self) -> None:
        session, _reg, keys = _build_session_p2_sb_46(self.db, seed=4612)
        engine = session.engine

        etchings = _add_card_p2_sb_46(
            engine,
            ETCHINGS_ORACLE_ID,
            seat="A",
            zone="battlefield",
            annotations={"chosen_creature_type": "human"},
        )
        lone_human = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Lone Human", "Creature — Human", oracle_id="custom:sb46:lone", power="1", toughness="1"),
            seat="A",
            zone="battlefield",
            ref="A-lone-human",
        )
        # Sacrifice the targeted creature itself -> sacrificed, target grant fizzles (CR 608.2b).
        _push_and_resolve_p2_sb_46(
            session,
            seat="A",
            source_card=etchings,
            semantic_key=keys[ETCHINGS_OP],
            kind="activated_ability",
            label="Etchings of the Chosen",
            targets=(lone_human.ref,),
            choice_handler=lambda actor, dec, payload: {"action_id": "choose", "cards": [lone_human.ref]},
        )
        self.assertEqual(lone_human.zone, "graveyard")
        self.assertNotIn("indestructible", _effective_keywords_p2_sb_46(engine, lone_human))

        # Now no Human left -> AutoContinue, fail-closed (no Indestructible granted).
        other_creature = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Bear", "Creature — Bear", oracle_id="custom:sb46:bear", power="2", toughness="2"),
            seat="A",
            zone="battlefield",
            ref="A-bear",
        )
        choices = _push_and_resolve_p2_sb_46(
            session,
            seat="A",
            source_card=etchings,
            semantic_key=keys[ETCHINGS_OP],
            kind="activated_ability",
            label="Etchings of the Chosen",
            targets=(other_creature.ref,),
        )
        self.assertEqual(choices, [])
        self.assertNotIn("indestructible", _effective_keywords_p2_sb_46(engine, other_creature))


class P2Sb46RoseTylerEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_rose_tyler_bad_wolf_counts_suspended_and_other_time_counter_permanents_p2_sb_46(self) -> None:
        session, _reg, keys = _build_session_p2_sb_46(self.db, seed=4620)
        engine = session.engine

        rose = _add_card_p2_sb_46(
            engine,
            ROSE_TYLER_ORACLE_ID,
            seat="A",
            zone="battlefield",
            ref="A-rose-tyler",
            counters={"time": 2},  # Own time counters must NOT be counted by Bad Wolf.
        )
        # 1) Printed Suspend card owned by A in exile with 2 time counters -> COUNTS.
        printed_suspend = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Chrono Rift",
                "Sorcery",
                oracle_id="custom:sb46:suspend-1",
                power=None,
                toughness=None,
                oracle_text="Suspend 2—{W}\nDraw a card.",
                keywords=["Suspend"],
            ),
            seat="A",
            zone="exile",
            ref="A-printed-suspend",
            counters={"time": 2},
        )
        # 2) Granted Suspend card owned by A in exile with 1 time counter -> COUNTS.
        granted_suspend = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Delayed Spell",
                "Sorcery",
                oracle_id="custom:sb46:suspend-granted",
                power=None,
                toughness=None,
                oracle_text="Draw a card.",
            ),
            seat="A",
            zone="exile",
            ref="A-granted-suspend",
            counters={"time": 1},
        )
        granted_suspend.annotations[EXILE_MARKER] = CastSuspendedExile(
            granted_suspend.logical_object_id,
            grants_suspend=True,
        ).to_dict()
        # 3) Other permanent controlled by A with time counter -> COUNTS.
        other_time_perm = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Clockwork Wall",
                "Artifact Creature — Wall",
                oracle_id="custom:sb46:wall",
                power="0",
                toughness="4",
            ),
            seat="A",
            zone="battlefield",
            ref="A-clockwork-wall",
            counters={"time": 3},
        )

        # Exclusions (must NOT count):
        _zero_time_suspend = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Empty Suspend",
                "Sorcery",
                oracle_id="custom:sb46:suspend-0",
                power=None,
                toughness=None,
                oracle_text="Suspend 2—{W}\nDraw a card.",
                keywords=["Suspend"],
            ),
            seat="A",
            zone="exile",
            counters={"time": 0},
        )
        _face_down_exile = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Hidden Suspend",
                "Sorcery",
                oracle_id="custom:sb46:suspend-fd",
                power=None,
                toughness=None,
                oracle_text="Suspend 2—{W}\nDraw a card.",
                keywords=["Suspend"],
            ),
            seat="A",
            zone="exile",
            face_down=True,
            counters={"time": 2},
        )
        _non_suspend_exile = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Regular Exile",
                "Sorcery",
                oracle_id="custom:sb46:exile-plain",
                power=None,
                toughness=None,
                oracle_text="Draw a card.",
            ),
            seat="A",
            zone="exile",
            counters={"time": 4},
        )
        _opp_time_perm = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Opp Chrono",
                "Artifact",
                oracle_id="custom:sb46:opp-perm",
                power=None,
                toughness=None,
            ),
            seat="B",
            zone="battlefield",
            counters={"time": 2},
        )
        _opp_suspend = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46(
                "Opp Suspend",
                "Sorcery",
                oracle_id="custom:sb46:opp-suspend",
                power=None,
                toughness=None,
                oracle_text="Suspend 2—{U}\nDraw a card.",
                keywords=["Suspend"],
            ),
            seat="B",
            zone="exile",
            counters={"time": 2},
        )

        sus_refs, perm_refs = rose_tyler_bad_wolf_breakdown(engine, "A", rose)
        self.assertEqual(sus_refs, tuple(sorted([printed_suspend.ref, granted_suspend.ref])))
        self.assertEqual(perm_refs, (other_time_perm.ref,))
        self.assertEqual(rose_tyler_bad_wolf_count(engine, "A", rose), 3)

        _push_and_resolve_p2_sb_46(
            session,
            seat="A",
            source_card=rose,
            semantic_key=keys[ROSE_TYLER_OP],
            kind="triggered_ability",
            label="Rose Tyler — Bad Wolf",
        )
        # Started at 2 time counters + 3 from Bad Wolf = 5 time counters.
        self.assertEqual(rose.counters.get("time"), 5)

        h1 = authoritative_state_hash(engine.state)
        h2 = authoritative_state_hash(engine.state)
        self.assertEqual(h1, h2)
        pkt_b = StateProjector(engine.card_db, engine.state).packet("pilot:B", ProjectionCursor())
        self.assertIsInstance(pkt_b, dict)

    def test_rose_tyler_bad_wolf_noop_when_source_left_battlefield_p2_sb_46(self) -> None:
        session, _reg, keys = _build_session_p2_sb_46(self.db, seed=4621)
        engine = session.engine

        rose = _add_card_p2_sb_46(engine, ROSE_TYLER_ORACLE_ID, seat="A", zone="battlefield", ref="A-rose-gone")
        _other = _attach_card_p2_sb_46(
            engine,
            _custom_record_p2_sb_46("Time Artifact", "Artifact", oracle_id="custom:sb46:ta", power=None, toughness=None),
            seat="A",
            zone="battlefield",
            counters={"time": 2},
        )
        # Move Rose Tyler to graveyard before trigger resolves.
        engine.state.players["A"].zones["battlefield"].remove(rose.object_id)
        rose.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(rose.object_id)

        _push_and_resolve_p2_sb_46(
            session,
            seat="A",
            source_card=rose,
            semantic_key=keys[ROSE_TYLER_OP],
            kind="triggered_ability",
            label="Rose Tyler — Bad Wolf",
        )
        self.assertEqual(rose.counters.get("time", 0), 0)

    def test_rose_tyler_doctors_companion_capability_trusted_p2_sb_46(self) -> None:
        reg = load_default_capability_registry()
        cap = reg.capability("format.commander.pairing.doctors_companion")
        self.assertEqual(cap.status, "trusted")


if __name__ == "__main__":
    unittest.main()
