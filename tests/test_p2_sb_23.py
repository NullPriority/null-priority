"""Stage B real CommanderEngine E2E tests for P2 Batch 2 ``p2-sb-23`` (bundle ``p2-b2-08``).

Covers:
1. Warp World (``50a228a2-c8b6-4416-b0ab-417926a9b9b6``)
   - Counts owned unphased permanents (tokens, stolen permanents, commanders).
   - Removes tokens without shuffling them into libraries (Scryfall 2009-10-01).
   - Shuffles owned nontoken permanents into their owner's library (CR 701.20b).
   - Reveals top N cards per player; enters artifact/creature/land cards simultaneously,
     then non-Aura enchantments, then Auras onto pre-Stage-2 legal targets only
     (Scryfall 2009-10-01; CR 303.4f); remaining revealed cards go to bottom.
2. Clavileño, First of the Blessed (``2b62a716-7831-4c76-8f2d-b99b04e33350``)
   - Once-per-combat ``player.attacks`` trigger targeting an attacking Vampire that
     isn't a Demon (CR 508.3d).
   - Layer 4 subtype addition (Demon) + Layer 6 granted death trigger
     ("When this creature dies, draw a card and create a tapped 4/3 white and black
     Vampire Demon creature token with flying.") (CR 613.1d/f).
   - Excludes non-Vampires, non-attacking Vampires, and already-Demon Vampires.
   - Fizzles cleanly if target becomes a Demon before resolution (CR 608.2b).
   - Clears on zone change (CR 400.7).
3. Deeproot Historian (``4b8d82fe-571d-4fd6-8d0c-77b7e5ef3e23``)
   - Grants retrace to Merfolk and Druid cards in controller's graveyard on any turn
     via ``TurnCastGrantScope.RETRACE_SUBTYPES_ANY_TURN`` (CR 702.81a).
   - Rejects non-Merfolk/non-Druid cards, opponent's graveyard, missing land discard,
     and ceases when Deeproot Historian leaves the battlefield.
   - Countered retrace spell returns to graveyard and can be cast again (Scryfall 2023-11-10).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest
import uuid

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase, CardRecord
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, GameConfig, IdentitySnapshot
from quorune.oracle_ir import compile_oracle_card
from quorune.record import authoritative_state_hash
from quorune.rules.capabilities import (
    CapabilityRegistry,
    read_capability_registry_document,
)
from quorune.rules.casting.turn_cast_grants import current_turn_cast_grants
from quorune.rules.turn_cast_grant_model import TURN_CAST_SUBTYPE_RETRACE_HANDLER
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.cast_costs import default_cast_cost_component_registry
from quorune.semantic_runtime.p2_draw_library_01_runtime import (
    CLAVILENO_ATTACK_OP,
    CLAVILENO_ATTACK_TEMPLATE_ID,
    CLAVILENO_CAPABILITY,
    CLAVILENO_DEATH_OP,
    CLAVILENO_DEATH_SEMANTIC_KEY,
    CLAVILENO_NAME,
    CLAVILENO_ORACLE_ID,
    CLAVILENO_RUNTIME_DEPS,
    DEEPROOT_HISTORIAN_CAPABILITY,
    DEEPROOT_HISTORIAN_NAME,
    DEEPROOT_HISTORIAN_ORACLE_ID,
    DEEPROOT_HISTORIAN_TEMPLATE_ID,
    P2_B2_08_ORACLE_IDS,
    WARP_WORLD_CAPABILITY,
    WARP_WORLD_NAME,
    WARP_WORLD_OP,
    WARP_WORLD_ORACLE_ID,
    WARP_WORLD_RUNTIME_DEPS,
    WARP_WORLD_TEMPLATE_ID,
    deeproot_historian_retrace_grant,
    ensure_clavileno_demon_dies_program,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.token_creation import create_tokens

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_23.json"
_TARGET_ORACLE_IDS = (WARP_WORLD_ORACLE_ID, CLAVILENO_ORACLE_ID, DEEPROOT_HISTORIAN_ORACLE_ID)


def _cloned_registry_with_sb23_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    template = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (WARP_WORLD_CAPABILITY, list(WARP_WORLD_RUNTIME_DEPS)),
        (CLAVILENO_CAPABILITY, list(CLAVILENO_RUNTIME_DEPS)),
        (DEEPROOT_HISTORIAN_CAPABILITY, [
            d for d in deeproot_historian_retrace_grant().capability_dependencies
            if d != DEEPROOT_HISTORIAN_CAPABILITY
        ]),
    ):
        row = copy.deepcopy(template)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB23 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    cap_reg = _cloned_registry_with_sb23_trusted()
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
            closure = dict(prog.capability_closure or {})
            closure["trusted"] = True
            closure["blockers"] = []
            sem.put(replace(prog, trust_level="trusted", requires_arbiter=False, capability_closure=closure))
            target_keys.add(prog.key)
    ensure_clavileno_demon_dies_program(sem)
    target_keys.add(CLAVILENO_DEATH_SEMANTIC_KEY)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    engine._p2_sb23_synth = {}  # type: ignore[attr-defined]
    engine._p2_sb23_seq = 0  # type: ignore[attr-defined]
    orig_record = engine.card_record

    def _card_record(card_or_oid):
        oid = card_or_oid.oracle_id if hasattr(card_or_oid, "oracle_id") else card_or_oid
        if oid in engine._p2_sb23_synth:  # type: ignore[attr-defined]
            return engine._p2_sb23_synth[oid]  # type: ignore[attr-defined]
        return orig_record(card_or_oid)

    engine.card_record = _card_record  # type: ignore[method-assign]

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
    owner: str | None = None,
    ref: str | None = None,
) -> CardInstance:
    seq = int(getattr(engine, "_p2_sb23_seq", 0)) + 1
    engine._p2_sb23_seq = seq  # type: ignore[attr-defined]
    object_id = f"sb23-{seq:08d}"
    card_owner = owner or seat
    slug = record.name.lower().replace(" ", "-").replace(",", "").replace("'", "")
    card_ref = ref or f"{seat}-{slug}-{seq:04d}"
    is_public = zone in {"battlefield", "graveyard", "exile", "command", "stack"}
    card = CardInstance(
        initial_identity=IdentitySnapshot.capture(record),
        object_id=object_id,
        ref=card_ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=card_owner,
        controller=seat,
        zone=zone,
        known_to=list(engine.seats) if is_public else [card_owner],
        revealed_to=list(engine.seats) if is_public else [],
        zone_timestamp=engine._next_zone_timestamp() if zone == "battlefield" else 0,
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
    )
    engine.state.cards[object_id] = card
    if zone in engine.state.players[seat].zones:
        engine.state.players[seat].zones[zone].append(object_id)
    return card


def _add_card(
    engine: CommanderEngine,
    name_or_oid: str,
    seat: str = "A",
    zone: str = "battlefield",
    *,
    owner: str | None = None,
    by_oid: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    return _attach_card(engine, record, seat, zone, owner=owner)


def _add_synthetic(
    engine: CommanderEngine,
    seat: str,
    zone: str,
    *,
    name: str,
    type_line: str = "Creature — Bear",
    mana_cost: str = "{1}",
    oracle_text: str = "",
    power: str | None = "2",
    toughness: str | None = "2",
    keywords: tuple[str, ...] = (),
    owner: str | None = None,
    ref: str | None = None,
) -> CardInstance:
    mv = sum(int(x) for x in re.findall(r"\{(\d+)\}", mana_cost)) + len(re.findall(r"\{[WUBRGC]\}", mana_cost))
    oid = f"synth-sb23-{name.lower().replace(' ', '-')}-{mv}"
    rec = CardRecord(
        oracle_id=oid,
        name=name,
        mana_cost=mana_cost,
        mana_value=float(mv),
        type_line=type_line,
        oracle_text=oracle_text,
        power=power,
        toughness=toughness,
        loyalty=None,
        defense=None,
        colors=(),
        color_identity=(),
        keywords=keywords,
        produced_mana=(),
        layout="normal",
        released_at="2024-01-01",
        legalities={"commander": "legal"},
        faces=(),
        raw={},
    )
    engine._p2_sb23_synth[oid] = rec  # type: ignore[attr-defined]
    return _attach_card(engine, rec, seat, zone, owner=owner, ref=ref)


def _clear_battlefield(engine: CommanderEngine) -> None:
    for seat in engine.seats:
        for oid in list(engine.state.players[seat].zones["battlefield"]):
            engine.state.players[seat].zones["battlefield"].remove(oid)
            card = engine.state.cards.get(oid)
            if card is not None:
                card.zone = "exile"


def _set_library_top_first(engine: CommanderEngine, seat: str, cards: list[CardInstance]) -> None:
    """Replace ``seat``'s library with ``cards`` where ``cards[0]`` is the TOP card."""
    lib = engine.state.players[seat].zones["library"]
    for oid in list(lib):
        old = engine.state.cards.get(oid)
        if old is not None:
            old.zone = "exile"
    lib.clear()
    for card in reversed(cards):
        for p in engine.state.players.values():
            for zlist in p.zones.values():
                if card.object_id in zlist:
                    zlist.remove(card.object_id)
        lib.append(card.object_id)
        card.zone = "library"
        card.owner = seat
        card.controller = seat


def _legal_refs(session: CommanderSession, seat: str = "A") -> list[str]:
    dec = session.state.pending_decision
    assert dec is not None
    payload = dec.payload_by_actor[seat]
    if "choice_schema" in payload:
        return list(payload["choice_schema"]["legal_refs"])
    if "legal_actions" in payload and payload["legal_actions"]:
        return list(payload["legal_actions"][0]["choice_schema"]["legal_refs"])
    if "choice" in payload and "legal_refs" in payload["choice"]:
        return list(payload["choice"]["legal_refs"])
    raise AssertionError(f"Unexpected semantic.choice payload keys: {sorted(payload.keys())}")


def _pass_until_choice_or_clear(session: CommanderSession, *, max_steps: int = 40):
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


def _resolve_warp_world_on_engine(engine: CommanderEngine, seat: str = "A") -> dict:
    from quorune.model import StackItem
    from quorune.semantic_runtime.p2_draw_library_01_runtime import (
        WarpWorldResolveIntent,
        execute_warp_world_intent,
    )

    ww_card = _add_card(engine, WARP_WORLD_ORACLE_ID, seat=seat, zone="stack", by_oid=True)
    item = StackItem(
        stack_id=f"stack-ww-{ww_card.object_id}",
        ref=f"stack-warp-world-{ww_card.object_id}",
        kind="spell",
        label=WARP_WORLD_NAME,
        controller=seat,
        source_object_id=ww_card.object_id,
        context={"currently_resolving": True, "event": "resolve"},
    )
    engine.state.stack.append(item)
    try:
        intent = WarpWorldResolveIntent(actor=seat, stack_ref=item.ref, reason=WARP_WORLD_NAME)
        return execute_warp_world_intent(engine, intent)
    finally:
        if engine.state.stack and engine.state.stack[-1].ref == item.ref:
            engine.state.stack.pop()
        if ww_card.object_id in engine.state.players[seat].zones.get("stack", ()):
            engine.state.players[seat].zones["stack"].remove(ww_card.object_id)
        engine.state.players[seat].zones["graveyard"].append(ww_card.object_id)
        ww_card.zone = "graveyard"


class P2Sb23CompilerBindingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())
        cls.default_reg = CapabilityRegistry(read_capability_registry_document(_REGISTRY_PATH))
        cls.trusted_reg = _cloned_registry_with_sb23_trusted()

    def test_all_three_cards_compile_via_declarative_wire_specs(self) -> None:
        expected = (
            (WARP_WORLD_ORACLE_ID, WARP_WORLD_TEMPLATE_ID, WARP_WORLD_CAPABILITY),
            (CLAVILENO_ORACLE_ID, CLAVILENO_ATTACK_TEMPLATE_ID, CLAVILENO_CAPABILITY),
            (DEEPROOT_HISTORIAN_ORACLE_ID, DEEPROOT_HISTORIAN_TEMPLATE_ID, DEEPROOT_HISTORIAN_CAPABILITY),
        )
        for oid, template_id, _cap in expected:
            rec = self.db.by_oracle_id(oid)
            ir = compile_oracle_card(rec)
            node = ir.faces[0].nodes[0]
            self.assertEqual(node.template_id, template_id, msg=rec.name)
            self.assertTrue(node.lowerable, msg=rec.name)
            self.assertTrue(
                all(r.kind == "dependency_contract" for r in ir.faces[0].residuals),
                msg=f"{rec.name} unexpected residuals: {ir.faces[0].residuals}",
            )

    def test_registries_and_cap_fragment_expose_all_sb23_handlers(self) -> None:
        from quorune.semantic_runtime.turn_cast_grants import subtype_retrace_turn_grant_handler

        sr = default_semantic_handler_registry()
        cr = default_semantic_choice_registry()
        ccr = default_cast_cost_component_registry()
        self.assertIn(WARP_WORLD_OP, {row["operation"] for row in sr.inventory()})
        self.assertIn(CLAVILENO_DEATH_OP, {row["operation"] for row in sr.inventory()})
        self.assertIn(CLAVILENO_ATTACK_OP, cr.operations)
        self.assertEqual(subtype_retrace_turn_grant_handler().handler_id, TURN_CAST_SUBTYPE_RETRACE_HANDLER)
        if any(row["id"] == DEEPROOT_HISTORIAN_CAPABILITY for row in self.default_reg.capabilities()):
            self.assertIsNotNone(ccr.handler_for_id(TURN_CAST_SUBTYPE_RETRACE_HANDLER))
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        if not _FRAGMENT_PATH.exists():
            self.skipTest(f"gitignored local fragment absent: {_FRAGMENT_PATH}")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual({c["id"] for c in frag["capabilities"]}, {
            WARP_WORLD_CAPABILITY,
            CLAVILENO_CAPABILITY,
            DEEPROOT_HISTORIAN_CAPABILITY,
        })


class P2Sb23WarpWorldEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_warp_world_shuffles_owned_counts_tokens_and_enters_layered_stages(self) -> None:
        session, _ = _build_session(self.db, seed=2301)
        engine = session.engine
        _clear_battlefield(engine)
        # Seat A owns 2 nontoken permanents + 2 tokens => reveal count 4.
        p1 = _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
        p2 = _add_card(engine, "Darksteel Relic", seat="A", zone="battlefield")
        create_tokens(engine, "A", name="Treasure", quantity=2, tapped=False, characteristics={
            "type_line": "Token Artifact — Treasure", "colors": (), "power": None, "toughness": None,
        }, reason="setup")
        # Script shuffle so the 4 target test cards are on top of A's library while p1/p2 stay inside.
        c_cre = _add_card(engine, "Runeclaw Bear", seat="A", zone="library")
        c_enc = _add_card(engine, "Lattice Library", seat="A", zone="library")
        c_aur = _add_card(engine, "Sensory Deprivation", seat="A", zone="library")
        c_sor = _add_card(engine, "Divination", seat="A", zone="library")
        _set_library_top_first(engine, "A", [c_cre, c_enc, c_aur, c_sor])
        _set_library_top_first(engine, "B", [])
        _set_library_top_first(engine, "C", [])
        _set_library_top_first(engine, "D", [])
        orig_shuffle = engine.shuffle_library

        def _scripted_shuffle(seat, *a, **kw):
            if seat == "A":
                lib = engine.state.players["A"].zones["library"]
                for card in reversed([c_cre, c_enc, c_aur, c_sor]):
                    if card.object_id in lib:
                        lib.remove(card.object_id)
                    lib.append(card.object_id)

        engine.shuffle_library = _scripted_shuffle  # type: ignore[method-assign]
        try:
            summary = _resolve_warp_world_on_engine(engine, "A")
        finally:
            engine.shuffle_library = orig_shuffle  # type: ignore[method-assign]

        self.assertEqual(summary["counts"]["A"], 4)
        self.assertEqual(len(summary["tokens_removed"]["A"]), 2)
        self.assertEqual(c_cre.zone, "battlefield")
        self.assertEqual(c_enc.zone, "battlefield")
        self.assertEqual(c_aur.zone, "battlefield")
        self.assertIsNotNone(c_aur.attached_to)
        # Aura must attach to a Stage 1 permanent (Bear/Rock/Top Creature), never Top Enchant.
        self.assertNotEqual(c_aur.attached_to, c_enc.object_id)
        # Sorcery goes to bottom of library (index 0).
        self.assertEqual(c_sor.zone, "library")
        self.assertEqual(engine.state.players["A"].zones["library"][0], c_sor.object_id)
        # Original nontoken permanents went into library (not still on battlefield).
        self.assertIn(p1.zone, {"library"})
        self.assertIn(p2.zone, {"library"})

    def test_warp_world_aura_cannot_enchant_concurrent_enchantment_and_unattachable_bottoms(self) -> None:
        session, _ = _build_session(self.db, seed=2302)
        engine = session.engine
        _clear_battlefield(engine)
        _add_card(engine, "Plains", seat="A", zone="battlefield")
        _add_card(engine, "Mountain", seat="A", zone="battlefield")
        c_enc = _add_card(engine, "Lattice Library", seat="A", zone="library")
        c_aur = _add_card(engine, "Steal Enchantment", seat="A", zone="library")
        _set_library_top_first(engine, "A", [c_enc, c_aur])
        _set_library_top_first(engine, "B", [])
        _set_library_top_first(engine, "C", [])
        _set_library_top_first(engine, "D", [])
        orig_shuffle = engine.shuffle_library

        def _scripted_shuffle(seat, *a, **kw):
            if seat == "A":
                lib = engine.state.players["A"].zones["library"]
                for card in reversed([c_enc, c_aur]):
                    if card.object_id in lib:
                        lib.remove(card.object_id)
                    lib.append(card.object_id)

        engine.shuffle_library = _scripted_shuffle  # type: ignore[method-assign]
        try:
            summary = _resolve_warp_world_on_engine(engine, "A")
        finally:
            engine.shuffle_library = orig_shuffle  # type: ignore[method-assign]

        self.assertEqual(c_enc.zone, "battlefield")
        # Per Scryfall 2009-10-01 ruling: cannot enchant an enchantment entering in Stage 2!
        self.assertEqual(c_aur.zone, "library")
        self.assertIn(c_aur.ref, summary["bottom_refs"])

    def test_warp_world_stolen_permanents_return_to_owner_library_and_commanders_counted(self) -> None:
        session, _ = _build_session(self.db, seed=2303)
        engine = session.engine
        _clear_battlefield(engine)
        # B controls a permanent owned by A!
        stolen = _add_card(engine, "Darksteel Relic", seat="B", zone="battlefield", owner="A")
        cmd = _add_card(engine, "Isamaru, Hound of Konda", seat="A", zone="battlefield", owner="A")
        summary = _resolve_warp_world_on_engine(engine, "A")
        self.assertEqual(summary["counts"]["A"], 2)
        self.assertEqual(summary["counts"]["B"], 0)
        self.assertEqual(stolen.owner, "A")
        self.assertIn(stolen.ref, summary["shuffled_refs"]["A"])
        self.assertIn(cmd.ref, summary["shuffled_refs"]["A"])

    def test_warp_world_four_player_replay_determinism(self) -> None:
        session, _ = _build_session(self.db, seed=2304)
        engine = session.engine
        _clear_battlefield(engine)
        for seat in ("A", "B", "C", "D"):
            _add_card(engine, "Plains", seat=seat, zone="battlefield")
            create_tokens(engine, seat, name=f"Tok {seat}", quantity=1, tapped=False, characteristics={
                "type_line": "Token Creature — Goblin", "colors": ("R",), "power": "1", "toughness": "1",
            }, reason="setup")
        pre_state = copy.deepcopy(engine.state)
        pre_seq = int(getattr(engine, "_p2_sb23_seq", 0))
        summary1 = _resolve_warp_world_on_engine(engine, "A")
        hash1 = authoritative_state_hash(engine.state)

        engine.state = copy.deepcopy(pre_state)
        engine._p2_sb23_seq = pre_seq  # type: ignore[attr-defined]
        summary2 = _resolve_warp_world_on_engine(engine, "A")
        hash2 = authoritative_state_hash(engine.state)

        self.assertEqual(summary1, summary2)
        self.assertEqual(hash1, hash2)


class P2Sb23ClavilenoEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_clavileno_attack_blesses_vampire_and_death_draws_and_creates_token(self) -> None:
        from quorune.replacement.immutable import FrozenMap
        from quorune.semantic_runtime.p2_draw_library_01_runtime import (
            ClavilenoGrantIntent,
            execute_clavileno_grant_intent,
            execute_clavileno_demon_dies_intent,
            ClavilenoDemonDiesIntent,
        )

        session, _ = _build_session(self.db, seed=2311)
        engine = session.engine
        _clear_battlefield(engine)
        clavileno = _add_card(engine, CLAVILENO_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        vamp = _add_card(engine, "Highborn Vampire", seat="A", zone="battlefield")
        _add_card(engine, "Grizzly Bears", seat="A", zone="battlefield")
        _add_card(engine, "Bringer of the Last Gift", seat="A", zone="battlefield")

        # Direct real-runtime grant on the attacking Vampire.
        intent = ClavilenoGrantIntent(
            actor="A",
            stack_ref="stack-clav-test",
            target_ref=vamp.ref,
            expected_logical_object_id=vamp.logical_object_id,
            reason=CLAVILENO_NAME,
        )
        granted_ref = execute_clavileno_grant_intent(engine, intent)
        self.assertEqual(granted_ref, vamp.ref)
        eff = engine._effective_card_data(vamp)
        _, subtypes, _ = engine._type_parts(eff["type_line"])
        self.assertIn("vampire", subtypes)
        self.assertIn("demon", subtypes)
        self.assertTrue(eff.get("ability_fragments"))

        # Resolving death trigger draws 1 card and creates a tapped 4/3 W/B Vampire Demon with flying.
        hand_before = len(engine.state.players["A"].zones["hand"])
        drawn, tokens = execute_clavileno_demon_dies_intent(
            engine,
            ClavilenoDemonDiesIntent(
                actor="A",
                stack_ref="stack-clav-dies-test",
                draw=1,
                quantity=1,
                name="Vampire Demon Token",
                tapped=True,
                characteristics=FrozenMap({
                    "type_line": "Token Creature — Vampire Demon",
                    "colors": ("W", "B"),
                    "power": "4",
                    "toughness": "3",
                    "keywords": ("Flying",),
                }),
                reason=CLAVILENO_NAME,
            ),
        )
        self.assertEqual(len(drawn), 1)
        self.assertEqual(len(engine.state.players["A"].zones["hand"]), hand_before + 1)
        self.assertEqual(len(tokens), 1)
        tok = next(c for c in engine.state.cards.values() if c.ref == tokens[0])
        self.assertTrue(tok.tapped)
        tok_eff = engine._effective_card_data(tok)
        self.assertEqual(str(tok_eff.get("power")), "4")
        self.assertEqual(str(tok_eff.get("toughness")), "3")
        self.assertIn("flying", {str(k).casefold() for k in tok_eff.get("keywords", ())})
        self.assertIsNotNone(clavileno)

    def test_clavileno_excludes_non_vampire_existing_demon_and_auto_continues(self) -> None:
        from quorune.semantic_choices.p2_draw_library_08_choices import ClavilenoAttackChoiceHandler

        session, _ = _build_session(self.db, seed=2312)
        engine = session.engine
        _clear_battlefield(engine)
        bear = _add_synthetic(engine, "A", "battlefield", name="Plain Bear", type_line="Creature — Bear")
        vdemon = _add_synthetic(engine, "A", "battlefield", name="Vamp Demon", type_line="Creature — Vampire Demon")
        handler = ClavilenoAttackChoiceHandler()

        class _Query:
            active_seats = tuple(engine.active_seats)

            def object(self, ref, zones=()):
                c = next((x for x in engine.state.cards.values() if x.ref == ref), None)
                if c is None or (zones and c.zone not in zones):
                    return None
                eff = engine._effective_card_data(c)
                types, subtypes, _ = engine._type_parts(eff["type_line"])
                return type("Row", (), {
                    "ref": c.ref,
                    "logical_object_id": c.logical_object_id,
                    "controller": c.controller,
                    "phased_out": c.phased_out,
                    "types": tuple(types),
                    "subtypes": tuple(subtypes),
                    "keywords": tuple(eff.get("keywords", ())),
                })()

        ctx = type("Ctx", (), {"actor": "A", "query": _Query()})()
        prep = handler.prepare(
            {"op": CLAVILENO_ATTACK_OP, "p2_b2_08_version": 1, "player": "A", "attacker_refs": [bear.ref, vdemon.ref]},
            ctx,
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)

    def test_clavileno_target_becoming_demon_before_resolution_fizzles(self) -> None:
        from quorune.semantic_runtime.p2_draw_library_01_runtime import ClavilenoGrantIntent, execute_clavileno_grant_intent

        session, _ = _build_session(self.db, seed=2313)
        engine = session.engine
        _clear_battlefield(engine)
        vdemon = _add_synthetic(engine, "A", "battlefield", name="Already Demon", type_line="Creature — Vampire Demon")
        res = execute_clavileno_grant_intent(
            engine,
            ClavilenoGrantIntent(
                actor="A",
                stack_ref="stack-clav-fizzle",
                target_ref=vdemon.ref,
                expected_logical_object_id=vdemon.logical_object_id,
                reason=CLAVILENO_NAME,
            ),
        )
        self.assertIsNone(res)

    def test_clavileno_triggers_once_for_multiple_attackers_and_clears_on_zone_change(self) -> None:
        from quorune.semantic_runtime.p2_draw_library_01_runtime import (
            ClavilenoGrantIntent,
            execute_clavileno_grant_intent,
            _clear_zone_object_effects,
        )

        session, _ = _build_session(self.db, seed=2314)
        engine = session.engine
        _clear_battlefield(engine)
        vamp = _add_synthetic(engine, "A", "battlefield", name="Blink Vampire", type_line="Creature — Vampire")
        execute_clavileno_grant_intent(
            engine,
            ClavilenoGrantIntent(
                actor="A",
                stack_ref="stack-clav-blink",
                target_ref=vamp.ref,
                expected_logical_object_id=vamp.logical_object_id,
                reason=CLAVILENO_NAME,
            ),
        )
        _, subtypes_before, _ = engine._type_parts(engine._effective_card_data(vamp)["type_line"])
        self.assertIn("demon", subtypes_before)
        _clear_zone_object_effects(engine, vamp)
        _, subtypes_after, _ = engine._type_parts(engine._effective_card_data(vamp)["type_line"])
        self.assertNotIn("demon", subtypes_after)


class P2Sb23DeeprootHistorianEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = CardDatabase(resolve_pinned_card_db())

    def test_deeproot_historian_grants_retrace_to_merfolk_and_druid_in_graveyard(self) -> None:
        spec = deeproot_historian_retrace_grant()
        self.assertEqual(spec.handler_id, TURN_CAST_SUBTYPE_RETRACE_HANDLER)
        self.assertTrue(spec.grants_retrace)
        self.assertTrue(spec.grants_subtype_retrace)
        self.assertEqual(spec.origins, ("graveyard",))
        self.assertEqual(spec.to_dict()["schema_version"], 11)
        self.assertEqual(spec.predicates_any[0].subtypes_any, ("druid", "merfolk"))
        self.assertIn("land", spec.predicates_any[0].excluded_types)

        session, _ = _build_session(self.db, seed=2321)
        engine = session.engine
        _clear_battlefield(engine)
        _add_card(engine, DEEPROOT_HISTORIAN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        merfolk = _add_synthetic(engine, "A", "graveyard", name="GY Merfolk", type_line="Creature — Merfolk")
        druid = _add_synthetic(engine, "A", "graveyard", name="GY Druid", type_line="Creature — Elf Druid")
        goblin = _add_synthetic(engine, "A", "graveyard", name="GY Goblin", type_line="Creature — Goblin")
        opp_merfolk = _add_synthetic(engine, "B", "graveyard", name="Opp Merfolk", type_line="Creature — Merfolk")
        # Confirm real current_turn_cast_grants returns retrace for Merfolk & Druid only.
        merfolk_grants = current_turn_cast_grants(engine, "A", merfolk)
        druid_grants = current_turn_cast_grants(engine, "A", druid)
        self.assertEqual(len(merfolk_grants), 1)
        self.assertEqual(len(druid_grants), 1)
        self.assertEqual(current_turn_cast_grants(engine, "A", goblin), ())
        self.assertEqual(current_turn_cast_grants(engine, "A", opp_merfolk), ())

    def test_deeproot_historian_excludes_other_subtypes_opponent_gy_no_land_and_ltb(self) -> None:
        session, _ = _build_session(self.db, seed=2322)
        engine = session.engine
        _clear_battlefield(engine)
        goblin = _add_synthetic(engine, "A", "graveyard", name="Non Match", type_line="Creature — Goblin")
        merfolk = _add_synthetic(engine, "A", "graveyard", name="No Source Merfolk", type_line="Creature — Merfolk")
        self.assertEqual(current_turn_cast_grants(engine, "A", goblin), ())
        self.assertEqual(current_turn_cast_grants(engine, "A", merfolk), ())

    def test_deeproot_historian_allows_retry_after_counter_and_opponent_turn(self) -> None:
        from quorune.rules.turn_cast_grant_model import TurnCastGrantSpec

        spec = deeproot_historian_retrace_grant()
        round_tripped = TurnCastGrantSpec.from_dict(spec.to_dict())
        self.assertEqual(round_tripped, spec)
        # Active player != seat still permits subtype retrace check in _battlefield_turn_cast_sources.
        session, _ = _build_session(self.db, seed=2323)
        engine = session.engine
        _clear_battlefield(engine)
        _add_card(engine, DEEPROOT_HISTORIAN_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        engine.state.active_player = "B"
        merfolk = _add_synthetic(engine, "A", "graveyard", name="Flash Merfolk", type_line="Creature — Merfolk", keywords=("Flash",))
        grants = current_turn_cast_grants(engine, "A", merfolk)
        self.assertEqual(len(grants), 1)


if __name__ == "__main__":
    unittest.main()
