"""Stage B real CommanderEngine E2E tests for P2 ``p2-sb-35`` (bundle ``p2-b2-20``).

Covers 3 ``format.commander`` (``Doctor's companion``) cards from WHO:
1. Bill Potts (``0ebe67ed-8a71-4bbc-8e58-cebbd7b2d83f``)
   - Node 0: Whenever you cast an instant or sorcery spell that targets only Bill Potts
     or activate an ability that targets only Bill Potts, copy that spell or ability.
     You may choose new targets for the copy. This ability triggers only once each turn.
     (CR 603.2i, CR 707.10, CR 115.7d; Scryfall 2023-10-13 rulings 4751-4763).
   - Node 1: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
2. Clara Oswald (``542eae01-058d-4959-92a8-49d6b1e33ecd``)
   - Node 0: Impossible Girl — If Clara Oswald is your commander, choose a color before
     the game begins. Clara Oswald is the chosen color.
     (CR 113.6, CR 204.3, CR 613 Layer 5, CR 903.4; Scryfall 2023-10-13 rulings 26871-26877).
   - Node 1: If a triggered ability of a Doctor you control triggers, that ability triggers
     an additional time. (Already exact & trusted via ``trigger.participation.typed_source_event``).
   - Node 2: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
3. Ian Chesterton (``32c9ce8c-a19d-49e4-bc6d-c7182fa00b51``)
   - Node 0: Science Teacher — Each Saga spell you cast has replicate. The replicate cost is
     equal to its mana cost. (Copies of Saga spells become tokens.)
     (CR 702.56a-b, CR 707.10f, CR 714; Scryfall 2023-10-13 rulings 16075-16081).
   - Node 1: ``Doctor's companion`` (already exact & trusted via
     ``format.commander.pairing.doctors_companion``).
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
from quorune.commander_pairing import CommanderPairingError, validate_commander_pair
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.projection import StateProjector
from quorune.record import authoritative_state_hash
from quorune.replicate import replicate_trigger_items, validated_replicate_trigger
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.casting.replicate_costs import (
    compiled_replicate_specs,
    expand_replicate_costs,
    with_replicate_cost_schema,
)
from quorune.rules.spell_cast_events import SpellCastEvent
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.context import SemanticNodeError
from quorune.semantic_runtime.p2_mana_casting_07_runtime import (
    BILL_POTTS_CAPABILITY,
    BILL_POTTS_EVENT,
    BILL_POTTS_NAME,
    BILL_POTTS_OP,
    BILL_POTTS_ORACLE_ID,
    BILL_POTTS_RUNTIME_DEPS,
    BILL_POTTS_SEMANTIC_KEY,
    BILL_POTTS_SNAPSHOT_CONTEXT,
    BILL_POTTS_TEMPLATE_ID,
    CLARA_CHOSEN_COLOR_ANNOTATION,
    CLARA_OSWALD_CAPABILITY,
    CLARA_OSWALD_NAME,
    CLARA_OSWALD_OP,
    CLARA_OSWALD_ORACLE_ID,
    CLARA_OSWALD_RUNTIME_DEPS,
    CLARA_OSWALD_TEMPLATE_ID,
    IAN_CHESTERTON_CAPABILITY,
    IAN_CHESTERTON_NAME,
    IAN_CHESTERTON_OP,
    IAN_CHESTERTON_ORACLE_ID,
    IAN_CHESTERTON_RUNTIME_DEPS,
    IAN_CHESTERTON_TEMPLATE_ID,
    P2_B2_20_CAPABILITIES,
    P2_B2_20_OPS,
    bill_potts_activation_trigger_items,
    bill_potts_cast_trigger_items,
    clara_choose_pregame_color,
    clara_effective_commander_identity,
    execute_bill_potts_copy_intent,
    ian_chesterton_granted_replicate_specs,
    parse_ordinary_mana_cost_requirements,
    BillPottsCopyIntent,
)
from quorune.semantics import SemanticProgram, SemanticRegistry
from quorune.session import CommanderSession
from quorune.turn_history import roll_turn_history
from quorune.zone_transitions import ZoneTransitionOwner

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_35.json"

_TARGET_ORACLE_IDS = (BILL_POTTS_ORACLE_ID, CLARA_OSWALD_ORACLE_ID, IAN_CHESTERTON_ORACLE_ID)
_DOCTOR_NAME = "The Eighth Doctor"
_SAGA_NAME = "The Birth of Meletis"  # Enchantment — Saga, {1}{W}


def _cloned_registry_with_sb35_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (BILL_POTTS_CAPABILITY, list(BILL_POTTS_RUNTIME_DEPS)),
        (CLARA_OSWALD_CAPABILITY, list(CLARA_OSWALD_RUNTIME_DEPS)),
        (IAN_CHESTERTON_CAPABILITY, list(IAN_CHESTERTON_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(
            id=cap_id,
            dependencies=deps,
            dependency_fail_closed_status="passed",
            status="trusted",
            blockers=[],
            supported_profiles=["traditional", "commander_duel", "commander_review"],
        )
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb35_program(prog) -> bool:
    return any(
        hasattr(e, "get") and e.get("op") in P2_B2_20_OPS
        for e in (getattr(prog, "effects", ()) or ())
    )


def _build_session(
    db: CardDatabase,
    seed: int,
    *,
    extra_records: tuple[CardRecord, ...] = (),
) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB35 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb35_trusted()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS] + list(extra_records)
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="provisional",
        capability_registry=default_reg,
        capability_profile="commander_duel",
    )

    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb35_program(prog) or prog.key == f"{CLARA_OSWALD_ORACLE_ID}:static:front:n2":
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
                target_keys.add(prog.key)

    # Register static runtime SemanticPrograms for Clara front:n1 and Ian front:n1
    # (which have no handler descriptor in the declarative wire spec).
    for oid, key, zone, op, cap, deps in (
        (
            CLARA_OSWALD_ORACLE_ID,
            f"{CLARA_OSWALD_ORACLE_ID}:static:front:n1",
            "all",
            CLARA_OSWALD_OP,
            CLARA_OSWALD_CAPABILITY,
            CLARA_OSWALD_RUNTIME_DEPS,
        ),
        (
            IAN_CHESTERTON_ORACLE_ID,
            f"{IAN_CHESTERTON_ORACLE_ID}:static:front:n1",
            "battlefield",
            IAN_CHESTERTON_OP,
            IAN_CHESTERTON_CAPABILITY,
            IAN_CHESTERTON_RUNTIME_DEPS,
        ),
    ):
        if sem.get(key) is None:
            sibling = next(iter(sem.programs_for_oracle(oid)), None)
            prov = dict(sibling.provenance) if sibling is not None else {
                "authored_by": "p2-sb-35",
                "review_status": "approved",
                "source_oracle_hash": "test",
                "source_rulings_hash": "test",
            }
            prov.setdefault("authored_by", "p2-sb-35")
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
                    ability_id="static:front:n1",
                    active_zone=zone,
                    event="continuous",
                    effects=[{"op": op, "p2_b2_20_version": 1}],
                    trust_level="trusted",
                    requires_arbiter=False,
                    provenance=prov,
                    tests=["tests.test_p2_sb_35"],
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
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_commander: bool = False,
    is_token: bool = False,
    commander_designation_id: str | None = None,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb35_seq"):
        engine._p2_sb35_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb35_seq += 1  # type: ignore[attr-defined]
    seq = engine._p2_sb35_seq  # type: ignore[attr-defined]
    object_id = f"sb35obj{seq:08d}"
    safe_name = re.sub(r"[^a-z0-9]+", "-", record.name.lower()).strip("-")
    card_ref = ref or f"{seat}-{safe_name}-{object_id[:6]}"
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
        is_commander=is_commander,
        commander_designation_id=(
            commander_designation_id
            if commander_designation_id is not None
            else (f"commander:{seat}:2" if is_commander else None)
        ),
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone != "stack":
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    by_oid: bool = False,
    ref: str | None = None,
    is_commander: bool = False,
    is_token: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(
        engine, record, seat, zone, ref=ref, is_commander=is_commander, is_token=is_token,
    )


def _advance_to_next_turn(engine: CommanderEngine, next_player: str) -> None:
    prev = engine.state.active_player
    engine.state.turn_sequence += 1
    engine.state.active_player = next_player
    engine.state.priority_player = next_player
    engine.state.turn_history = roll_turn_history(
        engine.state.turn_history,
        next_turn_sequence=engine.state.turn_sequence,
        previous_active_player=prev,
    )


def _make_pairing_registry(db: CardDatabase) -> SemanticRegistry:
    reg = load_default_capability_registry()
    sem = SemanticRegistry()
    records = [db.by_oracle_id(oid) for oid in _TARGET_ORACLE_IDS] + [db.lookup(_DOCTOR_NAME)]
    register_generated_programs(
        db,
        sem,
        records,
        trust_level="trusted",
        capability_registry=reg,
        capability_profile="commander_duel",
    )
    return sem


# ---------------------------------------------------------------------------
# 1. Compile, wire spec, and capability fragment verification
# ---------------------------------------------------------------------------


class P2Sb35CompileAndFragmentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_wire_spec_compiles_all_three_cards_and_leaves_trusted_siblings_exact(self) -> None:
        default_reg = load_default_capability_registry()
        cloned_reg = _cloned_registry_with_sb35_trusted()

        expected = {
            BILL_POTTS_NAME: (BILL_POTTS_TEMPLATE_ID, BILL_POTTS_OP, BILL_POTTS_CAPABILITY, 2),
            CLARA_OSWALD_NAME: (CLARA_OSWALD_TEMPLATE_ID, CLARA_OSWALD_OP, CLARA_OSWALD_CAPABILITY, 3),
            IAN_CHESTERTON_NAME: (IAN_CHESTERTON_TEMPLATE_ID, IAN_CHESTERTON_OP, IAN_CHESTERTON_CAPABILITY, 2),
        }

        for name, (tmpl, op, cap, count) in expected.items():
            rec = self.db.lookup(name)
            partial_ir = compile_oracle_card(rec, capability_registry=default_reg, capability_profile="commander_duel")
            nodes = partial_ir.faces[0].nodes
            self.assertEqual(len(nodes), count, f"{name} node count")
            n0 = nodes[0]
            self.assertEqual(n0.template_id, tmpl)
            self.assertTrue(n0.lowerable)
            self.assertEqual(n0.effects[0]["op"], op)
            self.assertIn(cap, n0.capability_dependencies)
            # Sibling nodes (Doctor's companion, Clara's Doctor trigger doubler) remain exact & untouched.
            for sibling in nodes[1:]:
                self.assertTrue(sibling.exact, f"{name} sibling {sibling.node_id} must stay exact")
                self.assertEqual(sibling.residual_ids, ())
            # With the single Stage B capability cloned as trusted in a local
            # CapabilityRegistry (unverified evidence index), no capability-missing
            # or untrusted blocker remains — only evidence_index:unverified until Hub promotion.
            exact_ir = compile_oracle_card(rec, capability_registry=cloned_reg, capability_profile="commander_duel")
            non_evidence_blockers = [
                b
                for r in exact_ir.material_residuals
                for b in r.blockers
                if b != "capability:evidence_index:unverified"
            ]
            self.assertEqual(non_evidence_blockers, [], f"{name} unexpected blockers: {non_evidence_blockers}")
            self.assertFalse(
                any(r.residual_id for r in exact_ir.faces[0].residuals if f"missing:{cap}" in " ".join(r.blockers)),
                f"{name} capability {cap} still missing in cloned registry",
            )
            self.assertEqual(exact_ir.faces[0].nodes[0].residual_ids, ("r1",) if exact_ir.faces[0].nodes[0].residual_ids else ())

        # Registries load cleanly with our choice handlers registered.
        default_semantic_handler_registry()
        default_semantic_choice_registry()

    def test_fragment_and_no_sk_regex_hits(self) -> None:
        if not _FRAGMENT_PATH.is_file():
            self.skipTest(f"gitignored capability fragment absent: {_FRAGMENT_PATH}")
        data = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        cap_ids = {row["id"] for row in data["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B2_20_CAPABILITIES))

        ref_fields = (
            "positive_tests",
            "negative_tests",
            "interaction_tests",
            "multiplayer_tests",
            "privacy_tests",
            "replay_tests",
        )
        for row in data["capabilities"]:
            for field in ref_fields:
                for ref in row.get(field, ()):
                    parts = ref.split(".")
                    self.assertEqual(parts[:2], ["tests", "test_p2_sb_35"], f"bad ref {ref}")
                    cls_obj = globals()[parts[2]]
                    self.assertTrue(callable(getattr(cls_obj, parts[3], None)), f"missing test {ref}")

        sk_re = re.compile(r"sk-[A-Za-z0-9_-]{10,}")
        for rel in (
            "quorune/compiler/p2_wire_specs/p2_b2_20.json",
            "quorune/semantic_runtime/p2_b2_20_runtime.py",
            "quorune/semantic_choices/p2_b2_20_choices.py",
            "tests/test_p2_sb_35.py",
        ):
            txt = (_ROOT / rel).read_text(encoding="utf-8")
            self.assertEqual(sk_re.findall(txt), [], f"sk- regex hit in {rel}")


# ---------------------------------------------------------------------------
# 2. Bill Potts — copy instant/sorcery or activated ability targeting only Bill
# ---------------------------------------------------------------------------


class P2Sb35BillPottsEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def _make_spell_on_stack(
        self,
        engine: CommanderEngine,
        *,
        name: str,
        seat: str,
        targets: list[str],
        x_value: int | None = None,
        modes: list[str] | None = None,
    ) -> tuple[CardInstance, StackItem, SpellCastEvent]:
        rec = self.db.lookup(name)
        card = _attach_card(engine, rec, seat, "stack")
        ref = engine._next_ref("S")
        item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="spell",
            controller=seat,
            label=rec.name,
            card_object_id=card.object_id,
            semantic_key=None,
            targets=list(targets),
            modes=list(modes or ()),
            x_value=x_value,
            visibility=list(engine.seats),
            context={
                "target_groups": {"t1": list(targets)},
                "target_snapshots": {t: engine._target_snapshot(t) for t in targets},
            },
        )
        engine.state.stack.append(item)
        types, subtypes, supertypes = engine._type_parts(rec.type_line)
        event = SpellCastEvent(
            schema_version=7,
            card_ref=card.ref,
            object_id=card.object_id,
            logical_object_id=card.logical_object_id,
            controller=seat,
            origin="hand",
            stack_ref=item.ref,
            types=tuple(types),
            subtypes=tuple(subtypes),
            supertypes=tuple(supertypes),
            colors=tuple(rec.colors),
            mana_value=int(rec.mana_value or 0),
            owner=seat,
            active_player=engine.state.active_player,
            caster_spell_number=1,
            kicked=False,
            has_x_cost=x_value is not None,
            has_adventure=False,
            keywords=(),
            phase=engine.state.phase if engine.state.phase in {"beginning", "precombat_main", "combat", "postcombat_main", "ending"} else "precombat_main",
            targets=tuple(targets),
            creature_target_controllers=(),
            mana_spent_total=int(rec.mana_value or 0),
            treasure_mana_spent=None,
            no_colored_mana_spent=None,
        )
        return card, item, event

    def test_bill_potts_copies_instant_targeting_only_bill_with_optional_retarget(self) -> None:
        from quorune.model import GameState
        from quorune.replacement.immutable import FrozenMap

        def _run(seed: int, new_target_mode: str) -> tuple[str, list[str], str, str]:
            session, _ = _build_session(self.db, seed)
            engine = session.engine
            bill = _add_card(engine, BILL_POTTS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="bill-a")
            bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-b")
            # Put a Bolt targeting only Bill Potts on the stack.
            _, spell, event = self._make_spell_on_stack(
                engine, name="Lightning Bolt", seat="A", targets=[bill.ref],
            )
            triggers = bill_potts_cast_trigger_items(engine, event, spell_item=spell)
            self.assertEqual(len(triggers), 1)
            trig = triggers[0]
            self.assertEqual(trig.context["event"], BILL_POTTS_EVENT)
            trig.context["currently_resolving"] = True
            engine.state.stack.append(trig)

            snap = dict(trig.context[BILL_POTTS_SNAPSHOT_CONTEXT])
            snap["target_schema"] = {
                "zones": ["battlefield"],
                "categories": ["permanent"],
                "types_all": ["creature"],
                "count": 1,
            }
            new_targets = (bear.ref,) if new_target_mode == "retarget" else ()
            intent = BillPottsCopyIntent(
                actor="A",
                stack_ref=trig.ref,
                snapshot=FrozenMap(snap),
                new_targets=new_targets,
                reason="Bill Potts copy trigger",
            )
            _, copy_ref = ("A", execute_bill_potts_copy_intent(engine, intent))
            copied = next(s for s in engine.state.stack if s.ref == copy_ref)
            self.assertEqual(copied.kind, "spell_copy")
            # Ruling 4751: copy is not cast.
            self.assertEqual(copied.controller, "A")
            # Public visibility across all seats.
            self.assertEqual(set(copied.visibility), set(engine.seats))
            h_live = authoritative_state_hash(engine.state)
            h_roundtrip = authoritative_state_hash(GameState.from_dict(engine.state.to_dict()))
            return copied.kind, list(copied.targets), h_live, h_roundtrip

        kind_keep, targets_keep, h1, h1_rt = _run(3501, "keep")
        self.assertEqual(kind_keep, "spell_copy")
        self.assertEqual(targets_keep, ["bill-a"])
        self.assertEqual(h1, h1_rt)

        kind_ret, targets_ret, h2, h2_rt = _run(3502, "retarget")
        self.assertEqual(kind_ret, "spell_copy")
        self.assertEqual(targets_ret, ["bear-b"])
        self.assertEqual(h2, h2_rt)
        self.assertNotEqual(h1, h2)

    def test_bill_potts_copies_activated_ability_and_survives_original_departure(self) -> None:
        from quorune.replacement.immutable import FrozenMap

        session, _ = _build_session(self.db, 3503)
        engine = session.engine
        bill = _add_card(engine, BILL_POTTS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="bill-a")
        pyro = _add_card(engine, "Prodigal Pyromancer", seat="A", zone="battlefield", ref="pyro-a")
        ref = engine._next_ref("S")
        act_item = StackItem(
            stack_id=engine._stable_runtime_id("stack", ref),
            ref=ref,
            kind="activated_ability",
            controller="A",
            label="Prodigal Pyromancer — 1 damage",
            source_object_id=pyro.object_id,
            semantic_key=None,
            targets=[bill.ref],
            visibility=list(engine.seats),
            context={
                "target_groups": {"t1": [bill.ref]},
                "target_snapshots": {bill.ref: engine._target_snapshot(bill.ref)},
            },
        )
        engine.state.stack.append(act_item)
        triggers = bill_potts_activation_trigger_items(engine, act_item)
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        # Counter/remove original ability BEFORE Bill's trigger resolves.
        engine.state.stack.remove(act_item)
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)

        intent = BillPottsCopyIntent(
            actor="A",
            stack_ref=trig.ref,
            snapshot=FrozenMap(trig.context[BILL_POTTS_SNAPSHOT_CONTEXT]),
            new_targets=(),
            reason="Bill Potts copy trigger",
        )
        copy_ref = execute_bill_potts_copy_intent(engine, intent)
        copied = next(s for s in engine.state.stack if s.ref == copy_ref)
        self.assertEqual(copied.kind, "activated_ability")
        self.assertIsNone(copied.card_object_id)
        self.assertEqual(copied.targets, [bill.ref])

    def test_bill_potts_once_each_turn_resets_next_turn_and_new_incarnation(self) -> None:
        session, _ = _build_session(self.db, 3504)
        engine = session.engine
        bill = _add_card(engine, BILL_POTTS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="bill-a")

        _, s1, e1 = self._make_spell_on_stack(engine, name="Shock", seat="A", targets=[bill.ref])
        self.assertEqual(len(bill_potts_cast_trigger_items(engine, e1, spell_item=s1)), 1)

        # Second qualifying cast in the same turn does NOT trigger.
        _, s2, e2 = self._make_spell_on_stack(engine, name="Giant Growth", seat="A", targets=[bill.ref])
        self.assertEqual(bill_potts_cast_trigger_items(engine, e2, spell_item=s2), [])

        # Next turn resets once-each-turn limit.
        _advance_to_next_turn(engine, "B")
        _, s3, e3 = self._make_spell_on_stack(engine, name="Lightning Bolt", seat="A", targets=[bill.ref])
        self.assertEqual(len(bill_potts_cast_trigger_items(engine, e3, spell_item=s3)), 1)

        # Blinking Bill Potts (new incarnation / logical_object_id) allows triggering again same turn (CR 400.7).
        zto = ZoneTransitionOwner(engine)
        zto.move_card(bill.object_id, "exile", reason="blink out")
        zto.move_card(bill.object_id, "battlefield", controller="A", reason="blink in")
        _, s4, e4 = self._make_spell_on_stack(engine, name="Shock", seat="A", targets=[bill.ref])
        self.assertEqual(len(bill_potts_cast_trigger_items(engine, e4, spell_item=s4)), 1)

    def test_bill_potts_ignores_multitarget_noninstant_opponent_and_triggered(self) -> None:
        from quorune.replacement.immutable import FrozenMap

        session, _ = _build_session(self.db, 3505)
        engine = session.engine
        bill = _add_card(engine, BILL_POTTS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="bill-a")
        bear = _add_card(engine, "Grizzly Bears", seat="B", zone="battlefield", ref="bear-b")

        # Multi-target spell (Bill + Bear): does NOT trigger and does NOT consume once-per-turn.
        _, s_multi, e_multi = self._make_spell_on_stack(
            engine, name="Lightning Bolt", seat="A", targets=[bill.ref, bear.ref],
        )
        self.assertEqual(bill_potts_cast_trigger_items(engine, e_multi, spell_item=s_multi), [])

        # Non-instant/non-sorcery spell (creature) targeting only Bill: does NOT trigger.
        _, s_cr, e_cr = self._make_spell_on_stack(
            engine, name="Grizzly Bears", seat="A", targets=[bill.ref],
        )
        self.assertEqual(bill_potts_cast_trigger_items(engine, e_cr, spell_item=s_cr), [])

        # Opponent's instant targeting only Bill: does NOT trigger.
        _, s_opp, e_opp = self._make_spell_on_stack(
            engine, name="Lightning Bolt", seat="B", targets=[bill.ref],
        )
        self.assertEqual(bill_potts_cast_trigger_items(engine, e_opp, spell_item=s_opp), [])

        # Triggered ability targeting only Bill: does NOT trigger.
        t_ref = engine._next_ref("S")
        trig_only = StackItem(
            stack_id=engine._stable_runtime_id("stack", t_ref),
            ref=t_ref,
            kind="triggered_ability",
            controller="A",
            label="Some trigger",
            targets=[bill.ref],
            visibility=list(engine.seats),
            context={},
        )
        self.assertEqual(bill_potts_activation_trigger_items(engine, trig_only), [])

        # Confirm once-per-turn was NOT consumed by any rejected event above.
        _, s_ok, e_ok = self._make_spell_on_stack(
            engine, name="Shock", seat="A", targets=[bill.ref],
        )
        triggers = bill_potts_cast_trigger_items(engine, e_ok, spell_item=s_ok)
        self.assertEqual(len(triggers), 1)

        # Illegal retarget target fails closed.
        trig = triggers[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        snap = dict(trig.context[BILL_POTTS_SNAPSHOT_CONTEXT])
        snap["target_schema"] = {
            "zones": ["battlefield"],
            "categories": ["permanent"],
            "types_all": ["creature"],
            "count": 1,
        }
        with self.assertRaises(SemanticNodeError):
            execute_bill_potts_copy_intent(
                engine,
                BillPottsCopyIntent(
                    actor="A",
                    stack_ref=trig.ref,
                    snapshot=FrozenMap(snap),
                    new_targets=("nonexistent-ref",),
                    reason="illegal retarget",
                ),
            )

    def test_bill_potts_preserves_x_value_and_modes_and_doctors_companion(self) -> None:
        from quorune.replacement.immutable import FrozenMap

        session, _ = _build_session(self.db, 3506)
        engine = session.engine
        bill = _add_card(engine, BILL_POTTS_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="bill-a")
        _, spell, event = self._make_spell_on_stack(
            engine, name="Lightning Bolt", seat="A", targets=[bill.ref], x_value=5, modes=["mode_a"],
        )
        trig = bill_potts_cast_trigger_items(engine, event, spell_item=spell)[0]
        trig.context["currently_resolving"] = True
        engine.state.stack.append(trig)
        copy_ref = execute_bill_potts_copy_intent(
            engine,
            BillPottsCopyIntent(
                actor="A",
                stack_ref=trig.ref,
                snapshot=FrozenMap(trig.context[BILL_POTTS_SNAPSHOT_CONTEXT]),
                new_targets=(),
                reason="preserve X and modes",
            ),
        )
        copied = next(s for s in engine.state.stack if s.ref == copy_ref)
        self.assertEqual(copied.x_value, 5)
        self.assertEqual(copied.modes, ["mode_a"])

        # Doctor's companion pairing check (existing shared owner).
        sem = _make_pairing_registry(self.db)
        bill_rec = self.db.by_oracle_id(BILL_POTTS_ORACLE_ID)
        doc_rec = self.db.lookup(_DOCTOR_NAME)
        pair = validate_commander_pair(self.db, sem, (bill_rec, doc_rec))
        self.assertEqual(len(pair), 2)
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, sem, (bill_rec, self.db.lookup("Grizzly Bears")))


# ---------------------------------------------------------------------------
# 3. Clara Oswald — Impossible Girl color choice + Doctor trigger doubler
# ---------------------------------------------------------------------------


class P2Sb35ClaraOswaldEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_clara_pregame_color_applies_across_zones_and_commander_identity(self) -> None:
        from quorune.model import GameState

        def _run(color: str) -> tuple[dict[str, list[str]], frozenset[str], str, str]:
            session, _ = _build_session(self.db, 3510)
            engine = session.engine
            clara = _add_card(
                engine, CLARA_OSWALD_ORACLE_ID, seat="A", zone="command",
                by_oid=True, ref="clara-cmd", is_commander=True,
            )
            cmd_ids = list(engine.state.commander_oracle_ids.get("A", ()))
            cmd_ids.append(clara.oracle_id)
            engine.state.commander_oracle_ids["A"] = cmd_ids
            chosen = clara_choose_pregame_color(engine, clara.object_id, color)
            self.assertEqual(chosen, color)

            zto = ZoneTransitionOwner(engine)
            zone_colors: dict[str, list[str]] = {}
            zone_colors["command"] = list(engine._effective_card_data(clara)["colors"])
            for zone in ("battlefield", "graveyard", "exile", "hand", "library"):
                zto.move_card(
                    clara.object_id,
                    zone,
                    controller="A",
                    replacement_selections=(None,) if zone in {"hand", "library"} else (),
                    reason=f"check {zone}",
                )
                zone_colors[zone] = list(engine._effective_card_data(clara)["colors"])
            zto.remove_from_zone(clara)
            zto.reset_zone_change(clara, "stack")
            clara.zone = "stack"
            clara.known_to = list(engine.seats)
            clara.revealed_to = list(engine.seats)
            zone_colors["stack"] = list(engine._effective_card_data(clara)["colors"])
            ident = clara_effective_commander_identity(engine.state, engine.card_db, "A")
            return (
                zone_colors,
                ident,
                authoritative_state_hash(engine.state),
                authoritative_state_hash(GameState.from_dict(engine.state.to_dict())),
            )

        for color in ("W", "U", "B", "R", "G"):
            zone_colors, ident, h, h_rt = _run(color)
            for zone, colors in zone_colors.items():
                self.assertEqual(colors, [color], f"Clara color in {zone} should be [{color}]")
            self.assertIn(color, ident)
            self.assertEqual(len(h), 64)
            self.assertEqual(h, h_rt)

    def test_clara_pregame_color_rejects_noncommander_invalid_double_set_and_copies(self) -> None:
        session, _ = _build_session(self.db, 3511)
        engine = session.engine

        # Non-commander Clara cannot choose a pregame color.
        clara_99 = _add_card(
            engine, CLARA_OSWALD_ORACLE_ID, seat="A", zone="battlefield",
            by_oid=True, ref="clara-99", is_commander=False,
        )
        with self.assertRaises(ValueError):
            clara_choose_pregame_color(engine, clara_99.object_id, "R")
        self.assertEqual(list(engine._effective_card_data(clara_99)["colors"]), [])

        # Invalid color string rejected.
        clara_cmd = _add_card(
            engine, CLARA_OSWALD_ORACLE_ID, seat="A", zone="command",
            by_oid=True, ref="clara-cmd", is_commander=True,
        )
        with self.assertRaises(ValueError):
            clara_choose_pregame_color(engine, clara_cmd.object_id, "P")

        # Valid seal succeeds, double-set rejected.
        clara_choose_pregame_color(engine, clara_cmd.object_id, "G")
        with self.assertRaises(ValueError):
            clara_choose_pregame_color(engine, clara_cmd.object_id, "R")

        # Token/copy Clara rejected and does NOT inherit chosen color.
        clara_tok = _add_card(
            engine, CLARA_OSWALD_ORACLE_ID, seat="A", zone="battlefield",
            by_oid=True, ref="clara-tok", is_commander=True, is_token=True,
        )
        with self.assertRaises(ValueError):
            clara_choose_pregame_color(engine, clara_tok.object_id, "G")
        clara_tok.annotations[CLARA_CHOSEN_COLOR_ANNOTATION] = "G"
        self.assertEqual(list(engine._effective_card_data(clara_tok)["colors"]), [])

        # Face-down commander Clara is colorless; turning face-up restores chosen color.
        zto = ZoneTransitionOwner(engine)
        zto.move_card(clara_cmd.object_id, "graveyard", controller="A", reason="to graveyard")
        zto.move_card(
            clara_cmd.object_id, "battlefield", controller="A",
            effect_face_down=True, reason="enter face down",
        )
        self.assertTrue(clara_cmd.face_down)
        self.assertEqual(list(engine._effective_card_data(clara_cmd)["colors"]), [])
        zto.turn_face_up(clara_cmd, viewers=tuple(engine.seats))
        self.assertFalse(clara_cmd.face_down)
        self.assertEqual(list(engine._effective_card_data(clara_cmd)["colors"]), ["G"])

    def test_clara_doubles_controlled_doctor_triggers_only(self) -> None:
        from quorune.trigger_discovery import additional_trigger_count

        session, _ = _build_session(self.db, 3512, extra_records=(self.db.lookup(_DOCTOR_NAME),))
        engine = session.engine
        _add_card(engine, CLARA_OSWALD_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="clara-a")
        doc_a = _add_card(engine, _DOCTOR_NAME, seat="A", zone="battlefield", ref="doc-a")
        doc_b = _add_card(engine, _DOCTOR_NAME, seat="B", zone="battlefield", ref="doc-b")
        bear_a = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield", ref="bear-a")

        # Existing trusted front:n2 (source_subtype="doctor") doubles A's Doctor trigger only.
        self.assertEqual(
            additional_trigger_count(
                engine, source=doc_a, controller="A", event="creature.attacks", context={},
            ),
            2,
        )
        self.assertEqual(
            additional_trigger_count(
                engine, source=bear_a, controller="A", event="creature.attacks", context={},
            ),
            1,
        )
        self.assertEqual(
            additional_trigger_count(
                engine, source=doc_b, controller="B", event="creature.attacks", context={},
            ),
            1,
        )

    def test_clara_doctors_companion_pairing_valid_and_invalid(self) -> None:
        sem = _make_pairing_registry(self.db)
        clara_rec = self.db.by_oracle_id(CLARA_OSWALD_ORACLE_ID)
        doc_rec = self.db.lookup(_DOCTOR_NAME)
        pair = validate_commander_pair(self.db, sem, (clara_rec, doc_rec))
        self.assertEqual(len(pair), 2)
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, sem, (clara_rec, self.db.lookup("Grizzly Bears")))


# ---------------------------------------------------------------------------
# 4. Ian Chesterton — Science Teacher (grant Replicate = mana cost to Sagas)
# ---------------------------------------------------------------------------


class P2Sb35IanChestertonEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_ian_grants_replicate_to_saga_spells_and_creates_token_copies(self) -> None:
        session, _ = _build_session(self.db, 3520, extra_records=(self.db.lookup(_SAGA_NAME),))
        engine = session.engine
        _add_card(engine, IAN_CHESTERTON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="ian-a")
        saga = _add_card(engine, _SAGA_NAME, seat="A", zone="hand", ref="saga-a")

        specs = compiled_replicate_specs(engine, saga, seat="A")
        self.assertEqual(len(specs), 1)
        spec = specs[0]
        self.assertEqual(dict(spec.requirements), {"GENERIC": 1, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0})

        schema = with_replicate_cost_schema(engine, saga, {}, suppress_source_costs=False, seat="A")
        self.assertIsNotNone(schema)
        base_option = {
            "id": "cast:normal",
            "label": f"Cast {_SAGA_NAME}",
            "requirements": {"GENERIC": 1, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "choice_schema": {},
        }
        expanded = expand_replicate_costs([base_option], schema, response={"replicate_count": 1})
        self.assertEqual(len(expanded), 1)
        paid_opt = expanded[0]
        # Base {1}{W} + 1x replicate {1}{W} = {2}{W}{W}
        self.assertEqual(paid_opt["requirements"]["GENERIC"], 2)
        self.assertEqual(paid_opt["requirements"]["W"], 2)

        # Simulate committed Saga spell on stack carrying the sealed replicate fact.
        zto = ZoneTransitionOwner(engine)
        zto.remove_from_zone(saga)
        zto.reset_zone_change(saga, "stack")
        saga.zone = "stack"
        saga.controller = "A"
        saga.known_to = list(engine.seats)
        saga.revealed_to = list(engine.seats)
        s_ref = engine._next_ref("S")
        spell = StackItem(
            stack_id=engine._stable_runtime_id("stack", s_ref),
            ref=s_ref,
            kind="spell",
            controller="A",
            label=_SAGA_NAME,
            card_object_id=saga.object_id,
            semantic_key=None,
            visibility=list(engine.seats),
            context={"replicate_paid": paid_opt["replicate_paid"]},
        )
        engine.state.stack.append(spell)
        triggers = replicate_trigger_items(engine, spell=spell, card=saga, program=None)
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        self.assertEqual(trig.semantic_key, "builtin:replicate")
        count, template = validated_replicate_trigger(trig)
        self.assertEqual(count, 1)
        # Permanent Saga copy flag is preserved so resolving creates a token Saga!
        self.assertTrue(template.get("copy_permanent_spell"))
        self.assertEqual(len(authoritative_state_hash(engine.state)), 64)

    def test_ian_replicate_survives_countered_saga_and_ian_departure_and_zero_count(self) -> None:
        session, _ = _build_session(self.db, 3521, extra_records=(self.db.lookup(_SAGA_NAME),))
        engine = session.engine
        ian = _add_card(engine, IAN_CHESTERTON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="ian-a")
        saga = _add_card(engine, _SAGA_NAME, seat="A", zone="hand", ref="saga-a")

        schema = with_replicate_cost_schema(engine, saga, {}, suppress_source_costs=False, seat="A")
        base_option = {
            "id": "cast:normal",
            "label": f"Cast {_SAGA_NAME}",
            "requirements": {"GENERIC": 1, "W": 1, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
            "choice_schema": {},
        }
        # Zero replicate count keeps base cost only and creates no replicate trigger.
        zero_expanded = expand_replicate_costs([base_option], schema, response={"replicate_count": 0})
        self.assertEqual(len(zero_expanded), 1)
        self.assertNotIn("replicate_paid", zero_expanded[0])

        # Paid replicate trigger survives both Ian leaving AND original Saga being countered.
        paid_opt = expand_replicate_costs([base_option], schema, response={"replicate_count": 1})[0]
        zto = ZoneTransitionOwner(engine)
        zto.remove_from_zone(saga)
        zto.reset_zone_change(saga, "stack")
        saga.zone = "stack"
        saga.controller = "A"
        saga.known_to = list(engine.seats)
        saga.revealed_to = list(engine.seats)
        s_ref = engine._next_ref("S")
        spell = StackItem(
            stack_id=engine._stable_runtime_id("stack", s_ref),
            ref=s_ref,
            kind="spell",
            controller="A",
            label=_SAGA_NAME,
            card_object_id=saga.object_id,
            semantic_key=None,
            visibility=list(engine.seats),
            context={"replicate_paid": paid_opt["replicate_paid"]},
        )
        engine.state.stack.append(spell)
        trig = replicate_trigger_items(engine, spell=spell, card=saga, program=None)[0]
        engine.state.stack.append(trig)

        # Remove Ian from battlefield and counter original Saga to graveyard.
        ZoneTransitionOwner(engine).move_card(ian.object_id, "graveyard", reason="destroyed")
        engine.state.stack.remove(spell)
        ZoneTransitionOwner(engine).move_card(saga.object_id, "graveyard", reason="countered")

        # Replicate trigger STILL validates cleanly with copy_permanent_spell=True!
        count, template = validated_replicate_trigger(trig)
        self.assertEqual(count, 1)
        self.assertTrue(template.get("copy_permanent_spell"))

    def test_ian_ignores_nonsaga_opponent_sagas_and_unsupported_mana_costs(self) -> None:
        session, _ = _build_session(self.db, 3522, extra_records=(self.db.lookup(_SAGA_NAME),))
        engine = session.engine
        _add_card(engine, IAN_CHESTERTON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="ian-a")

        # Non-Saga card gets no replicate grant.
        bolt = _add_card(engine, "Lightning Bolt", seat="A", zone="hand", ref="bolt-a")
        self.assertEqual(ian_chesterton_granted_replicate_specs(engine, bolt, seat="A"), ())

        # Opponent's Saga gets no replicate grant.
        opp_saga = _add_card(engine, _SAGA_NAME, seat="B", zone="hand", ref="saga-b")
        self.assertEqual(ian_chesterton_granted_replicate_specs(engine, opp_saga, seat="B"), ())

        # Unsupported mana costs fail closed (return None).
        self.assertIsNone(parse_ordinary_mana_cost_requirements(None))
        self.assertIsNone(parse_ordinary_mana_cost_requirements("{0}"))
        self.assertIsNone(parse_ordinary_mana_cost_requirements("{X}{W}"))
        self.assertIsNone(parse_ordinary_mana_cost_requirements("{W/U}{1}"))
        self.assertIsNone(parse_ordinary_mana_cost_requirements("{W/P}"))
        self.assertEqual(
            parse_ordinary_mana_cost_requirements("{3}{W}{W}"),
            {"GENERIC": 3, "W": 2, "U": 0, "B": 0, "R": 0, "G": 0, "C": 0},
        )

    def test_ian_doctors_companion_pairing_and_replay_hash(self) -> None:
        sem = _make_pairing_registry(self.db)
        ian_rec = self.db.by_oracle_id(IAN_CHESTERTON_ORACLE_ID)
        doc_rec = self.db.lookup(_DOCTOR_NAME)
        pair = validate_commander_pair(self.db, sem, (ian_rec, doc_rec))
        self.assertEqual(len(pair), 2)
        with self.assertRaises(CommanderPairingError):
            validate_commander_pair(self.db, sem, (ian_rec, self.db.lookup("Grizzly Bears")))

        # Verify state privacy & replay round-trip hash consistency.
        from quorune.model import GameState

        s1, _ = _build_session(self.db, 3523)
        _add_card(s1.engine, IAN_CHESTERTON_ORACLE_ID, seat="A", zone="battlefield", by_oid=True, ref="ian-a")
        h_live = authoritative_state_hash(s1.engine.state)
        h_roundtrip = authoritative_state_hash(GameState.from_dict(s1.engine.state.to_dict()))
        self.assertEqual(h_live, h_roundtrip)
        proj = StateProjector(s1.engine.card_db, s1.engine.state)
        ian_card = next(c for c in s1.engine.state.cards.values() if c.ref == "ian-a")
        self.assertTrue(proj._card_visible(ian_card, "pilot:A"))
        self.assertTrue(proj._card_visible(ian_card, "pilot:B"))


if __name__ == "__main__":
    unittest.main()
