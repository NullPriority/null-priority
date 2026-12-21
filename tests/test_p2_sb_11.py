"""Stage B real CommanderEngine E2E tests for P2 Batch 1 ``p2-sb-11`` (3 ``attachment.aura`` Auras).

Covers:
1. Nerd Rage (4601e4c7-74bc-44ce-9274-68ba79f8aae1, PIP)
   - Node 1: When this Aura enters, draw two cards.
   - Node 2: Enchanted creature has "You have no maximum hand size" and
     "Whenever this creature attacks, if you have ten or more cards in hand,
     it gets +10/+10 until end of turn." (CR 303.4, 109.5, 402.2, 603.4, 613.4c).
2. Overencumbered (54400ec3-f2ab-4cdf-9731-e04281bf7e90, PIP)
   - Node 1: When this Aura enters, enchanted opponent creates a Clue token,
     a Food token, and a Junk token. (CR 111.10b, 111.10f, 111.10p; Scryfall 2024-03-08).
   - Node 2: At the beginning of combat on enchanted opponent's turn, that player
     may pay {1} for each artifact they control. If they don't, creatures can't
     attack this combat. (CR 507, 508.1c, 608.2g).
3. Bigger on the Inside (8f351961-69e3-4637-b010-d13f19daca39, WHO)
   - Node 1: Enchanted permanent has "{T}: Target player adds two mana of any
     one color. The next spell they cast this turn has cascade."
     (CR 605.1a non-mana ability, CR 702.85; Scryfall 2023-10-13).
"""

from __future__ import annotations

import copy
from dataclasses import replace
import json
from pathlib import Path
import re
import unittest

from tests.common import resolve_pinned_card_db

import _quorune_rules_native
from quorune.attack_transition_engine_adapter import attack_transition_stack_items
from quorune.attachments import PLAYER_ATTACHMENT_PREFIX
from quorune.card_programs.binding import bind_semantic_program_runtime
from quorune.carddb import CardDatabase, CardRecord
from quorune.cascade import cascade_trigger_items
from quorune.compiler.program_generation import register_generated_programs
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.maximum_hand_size import effective_maximum_hand_size
from quorune.model import CardInstance, GameConfig, IdentitySnapshot, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.activation.query import current_activation_catalog
from quorune.rules.capabilities import (
    CapabilityRegistry,
    load_default_capability_registry,
    read_capability_registry_document,
)
from quorune.rules.next_spell_payment import expire_temporary_cast_ability_grants
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.static_control_01_runtime import (
    BIGGER_ON_THE_INSIDE_ABILITY_PREFIX,
    BIGGER_ON_THE_INSIDE_ACTIVATED_KEY,
    BIGGER_ON_THE_INSIDE_CAPABILITY,
    BIGGER_ON_THE_INSIDE_HANDLER_ID,
    BIGGER_ON_THE_INSIDE_NAME,
    BIGGER_ON_THE_INSIDE_OP,
    BIGGER_ON_THE_INSIDE_ORACLE_ID,
    BIGGER_ON_THE_INSIDE_RUNTIME_DEPS,
    BIGGER_ON_THE_INSIDE_STATIC_SEMANTIC_KEY,
    BIGGER_ON_THE_INSIDE_TEMPLATE_ID,
    BiggerOnTheInsideResolveIntent,
    NERD_RAGE_ATTACK_OP,
    NERD_RAGE_ATTACK_SEMANTIC_KEY,
    NERD_RAGE_CAPABILITY,
    NERD_RAGE_NAME,
    NERD_RAGE_ORACLE_ID,
    NERD_RAGE_RUNTIME_DEPS,
    NERD_RAGE_STATIC_SEMANTIC_KEY,
    NERD_RAGE_TEMPLATE_ID,
    NerdRageAttackBuffIntent,
    OVERENCUMBERED_COMBAT_CAPABILITY,
    OVERENCUMBERED_COMBAT_OP,
    OVERENCUMBERED_COMBAT_RUNTIME_DEPS,
    OVERENCUMBERED_COMBAT_TEMPLATE_ID,
    OVERENCUMBERED_ETB_CAPABILITY,
    OVERENCUMBERED_ETB_OP,
    OVERENCUMBERED_ETB_RUNTIME_DEPS,
    OVERENCUMBERED_ETB_TEMPLATE_ID,
    OVERENCUMBERED_NAME,
    OVERENCUMBERED_NO_ATTACKS_OP,
    OVERENCUMBERED_ORACLE_ID,
    OverencumberedCombatTaxIntent,
    OverencumberedEtbTokensIntent,
    P2_B1_16_CAPABILITIES,
    P2_B1_16_OPS,
    bigger_on_the_inside_granted_abilities,
    bind_bigger_on_the_inside_activated,
    bind_nerd_rage_attack_buff,
    bind_overencumbered_begin_combat_tax,
    bind_overencumbered_etb_tokens,
    clear_overencumbered_combat_lock,
    collect_nerd_rage_attack_triggers,
    ensure_p2_b1_16_programs,
    execute_bigger_on_the_inside_intent,
    execute_nerd_rage_attack_buff_intent,
    execute_overencumbered_combat_tax_intent,
    execute_overencumbered_etb_tokens_intent,
    overencumbered_blocks_combat_attacks,
    pending_bigger_on_the_inside_cascade_count,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.util import normalize_mana_bundle

_ROOT = Path(__file__).resolve().parents[1]
_REGISTRY_PATH = _ROOT / "quorune" / "rules" / "capability-registry.json"
_FRAGMENT_PATH = _ROOT / "local" / "cap-fragments" / "p2_sb_11.json"

_TARGET_ORACLE_IDS = (
    NERD_RAGE_ORACLE_ID,
    OVERENCUMBERED_ORACLE_ID,
    BIGGER_ON_THE_INSIDE_ORACLE_ID,
)


def _cloned_registry_with_sb11_trusted() -> CapabilityRegistry:
    raw = read_capability_registry_document(_REGISTRY_PATH)
    tmpl = next(c for c in raw["capabilities"] if c["id"] == "token.creation.fixed_attacking_definition")
    for cap_id, deps in (
        (NERD_RAGE_CAPABILITY, list(NERD_RAGE_RUNTIME_DEPS)),
        (OVERENCUMBERED_ETB_CAPABILITY, list(OVERENCUMBERED_ETB_RUNTIME_DEPS)),
        (OVERENCUMBERED_COMBAT_CAPABILITY, list(OVERENCUMBERED_COMBAT_RUNTIME_DEPS)),
        (BIGGER_ON_THE_INSIDE_CAPABILITY, list(BIGGER_ON_THE_INSIDE_RUNTIME_DEPS)),
    ):
        row = copy.deepcopy(tmpl)
        row.update(id=cap_id, dependencies=deps, status="trusted", blockers=[])
        raw["capabilities"].append(row)
    return CapabilityRegistry(raw)


def _is_sb11_program(prog) -> bool:
    caps = set(getattr(prog, "capability_dependencies", ()) or ())
    if caps & set(P2_B1_16_CAPABILITIES):
        return True
    return any(hasattr(e, "get") and e.get("op") in P2_B1_16_OPS for e in (prog.effects or ()))


def _build_session(db: CardDatabase, seed: int) -> tuple[CommanderSession, CapabilityRegistry]:
    deck = DeckDefinition(
        "P2 SB11 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
    trusted_reg = _cloned_registry_with_sb11_trusted()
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
    ensure_p2_b1_16_programs(sem, capability_registry=trusted_reg)

    target_keys: set[str] = {
        NERD_RAGE_ATTACK_SEMANTIC_KEY,
        NERD_RAGE_STATIC_SEMANTIC_KEY,
        BIGGER_ON_THE_INSIDE_ACTIVATED_KEY,
        BIGGER_ON_THE_INSIDE_STATIC_SEMANTIC_KEY,
    }
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if _is_sb11_program(prog):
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
    return session, trusted_reg


def _attach_card(
    engine: CommanderEngine,
    record: CardRecord,
    seat: str,
    zone: str,
    *,
    ref: str | None = None,
    is_token: bool = False,
) -> CardInstance:
    if not hasattr(engine, "_p2_sb11_seq"):
        engine._p2_sb11_seq = 0  # type: ignore[attr-defined]
    engine._p2_sb11_seq += 1  # type: ignore[attr-defined]
    object_id = f"sb11obj{engine._p2_sb11_seq:08d}"  # type: ignore[attr-defined]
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
        is_token=is_token,
        known_to=list(engine.seats) if is_public else [seat],
        revealed_to=list(engine.seats) if is_public else [],
        entered_battlefield_turn_sequence=max(0, engine.state.turn_sequence - 1) if zone == "battlefield" else None,
        zone_timestamp=engine._next_zone_timestamp(),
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
    ref: str | None = None,
    is_token: bool = False,
    by_oid: bool = False,
) -> CardInstance:
    record = engine.card_db.by_oracle_id(name_or_oid) if by_oid else engine.card_db.lookup(name_or_oid)
    assert record is not None, f"Card not found: {name_or_oid}"
    return _attach_card(engine, record, seat, zone, ref=ref, is_token=is_token)


def _attach_aura_to_card(aura: CardInstance, host_card: CardInstance) -> None:
    aura.attached_to = host_card.object_id
    if aura.object_id not in host_card.attachments:
        host_card.attachments.append(aura.object_id)


def _attach_aura_to_player(engine: CommanderEngine, aura: CardInstance, seat: str) -> None:
    aura.attached_to = f"{PLAYER_ATTACHMENT_PREFIX}{seat}"
    player = engine.state.players[seat]
    if aura.object_id not in player.attachments:
        player.attachments.append(aura.object_id)


def _detach_aura(engine: CommanderEngine, aura: CardInstance) -> None:
    prev = aura.attached_to
    aura.attached_to = None
    if prev and prev.startswith(PLAYER_ATTACHMENT_PREFIX):
        seat = prev.removeprefix(PLAYER_ATTACHMENT_PREFIX)
        if seat in engine.state.players and aura.object_id in engine.state.players[seat].attachments:
            engine.state.players[seat].attachments.remove(aura.object_id)
    elif prev and prev in engine.state.cards:
        host_card = engine.state.cards[prev]
        if aura.object_id in host_card.attachments:
            host_card.attachments.remove(aura.object_id)


def _make_trigger_item(
    engine: CommanderEngine,
    *,
    kind: str,
    controller: str,
    source: CardInstance,
    label: str,
    semantic_key: str,
    context: dict,
    targets: tuple[str, ...] = (),
) -> StackItem:
    ref = engine._next_ref("S")
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind=kind,
        controller=controller,
        label=label,
        source_object_id=source.object_id,
        semantic_key=semantic_key,
        visibility=list(engine.seats),
        context=context,
        targets=list(targets),
    )
    engine.state.stack.append(item)
    return item


def _set_hand_size(engine: CommanderEngine, seat: str, target_count: int) -> None:
    player = engine.state.players[seat]
    while len(player.zones["hand"]) < target_count:
        _add_card(engine, "Plains", seat=seat, zone="hand")
    while len(player.zones["hand"]) > target_count:
        oid = player.zones["hand"].pop()
        engine.state.cards[oid].zone = "library"
        player.zones["library"].append(oid)


def _load_db() -> CardDatabase:
    return CardDatabase(resolve_pinned_card_db())


class P2Sb11MetadataTests(unittest.TestCase):
    def test_fragment_and_native_module_sanity(self) -> None:
        self.assertIsNotNone(_quorune_rules_native)
        handler_reg = default_semantic_handler_registry()
        choice_reg = default_semantic_choice_registry()
        handler_ops = {entry["operation"] for entry in handler_reg.inventory()}
        self.assertIn(OVERENCUMBERED_ETB_OP, handler_ops)
        self.assertIn(OVERENCUMBERED_NO_ATTACKS_OP, handler_ops)
        self.assertIn(OVERENCUMBERED_COMBAT_OP, choice_reg.operations)
        self.assertIn(BIGGER_ON_THE_INSIDE_OP, choice_reg.operations)
        if not _FRAGMENT_PATH.exists():
            self.skipTest("local/cap-fragments/p2_sb_11.json is absent on CI")
        frag = json.loads(_FRAGMENT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(frag["bundle"], "p2-sb-11")
        cap_ids = {row["id"] for row in frag["capabilities"]}
        self.assertEqual(cap_ids, set(P2_B1_16_CAPABILITIES))


class P2Sb11NerdRageEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _load_db()

    def test_nerd_rage_compile_binding_and_etb_draw_two(self) -> None:
        rec = self.db.by_oracle_id(NERD_RAGE_ORACLE_ID)
        compiled = compile_oracle_card(rec)
        nodes = compiled.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertEqual(nodes[2].template_id, NERD_RAGE_TEMPLATE_ID)
        self.assertTrue(nodes[2].lowerable)
        self.assertIn(NERD_RAGE_CAPABILITY, nodes[2].capability_dependencies)

        # Verify ETB draw-two template remains intact.
        self.assertEqual(nodes[1].template_id, "draw-controller-v1")
        self.assertEqual(nodes[1].effects[0]["op"], "draw")
        self.assertEqual(nodes[1].effects[0]["count"], 2)

        session, trusted_reg = _build_session(self.db, seed=1101)
        node2_prog = next(
            p for p in session.engine.semantics.programs_for_oracle(NERD_RAGE_ORACLE_ID)
            if NERD_RAGE_CAPABILITY in (p.capability_dependencies or ())
        )
        bound = bind_semantic_program_runtime(
            node2_prog,
            capability_registry=trusted_reg,
            profile="commander_review",
        )
        self.assertIsNotNone(bound)

    def test_nerd_rage_grants_no_max_hand_size_to_creature_controller(self) -> None:
        session, _ = _build_session(self.db, seed=1102)
        eng = session.engine
        self.assertEqual(effective_maximum_hand_size(eng, "A"), 7)
        self.assertEqual(effective_maximum_hand_size(eng, "B"), 7)

        # A controls Nerd Rage attached to B's creature -> B gets no max hand size, NOT A! (CR 303.4 / 109.5)
        b_creature = _add_card(eng, "Isamaru, Hound of Konda", seat="B", zone="battlefield")
        aura = _add_card(eng, NERD_RAGE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, b_creature)

        self.assertEqual(effective_maximum_hand_size(eng, "A"), 7)
        self.assertIsNone(effective_maximum_hand_size(eng, "B"))

    def test_nerd_rage_removed_loses_no_max_hand_size(self) -> None:
        session, _ = _build_session(self.db, seed=1103)
        eng = session.engine
        creature = _add_card(eng, "Isamaru, Hound of Konda", seat="A", zone="battlefield")
        aura = _add_card(eng, NERD_RAGE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, creature)
        self.assertIsNone(effective_maximum_hand_size(eng, "A"))

        _detach_aura(eng, aura)
        aura.zone = "graveyard"
        eng.state.players["A"].zones["battlefield"].remove(aura.object_id)
        eng.state.players["A"].zones["graveyard"].append(aura.object_id)
        self.assertEqual(effective_maximum_hand_size(eng, "A"), 7)

    def test_nerd_rage_attack_trigger_intervening_if_and_buff(self) -> None:
        session, _ = _build_session(self.db, seed=1104)
        eng = session.engine
        creature = _add_card(eng, "Isamaru, Hound of Konda", seat="A", zone="battlefield")
        aura = _add_card(eng, NERD_RAGE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, creature)
        _set_hand_size(eng, "A", 10)

        class _FakeParticipant:
            object_id = creature.object_id

        class _FakeEvent:
            participants = (_FakeParticipant(),)

        triggers = collect_nerd_rage_attack_triggers(eng, _FakeEvent())
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        self.assertEqual(trig.controller, "A")
        self.assertEqual(trig.source_object_id, creature.object_id)
        self.assertEqual(trig.semantic_key, NERD_RAGE_ATTACK_SEMANTIC_KEY)

        eng.state.stack.append(trig)
        trig.context["currently_resolving"] = True
        bound = bind_nerd_rage_attack_buff(eng, trig, {"op": NERD_RAGE_ATTACK_OP})
        intent = NerdRageAttackBuffIntent(
            actor="A",
            stack_ref=trig.ref,
            attacker_ref=bound["_attacker_ref"],
            attacker_object_id=bound["_attacker_object_id"],
            attacker_logical_object_id=bound["_attacker_logical_object_id"],
            power_delta=10,
            toughness_delta=10,
            reason="Nerd Rage",
        )
        applied = execute_nerd_rage_attack_buff_intent(eng, intent)
        self.assertTrue(applied)
        eff = eng._effective_card_data(creature)
        self.assertEqual(eff["power"], "12")
        self.assertEqual(eff["toughness"], "12")

    def test_nerd_rage_attack_trigger_skipped_and_fizzles_below_ten_cards(self) -> None:
        session, _ = _build_session(self.db, seed=1105)
        eng = session.engine
        creature = _add_card(eng, "Isamaru, Hound of Konda", seat="A", zone="battlefield")
        aura = _add_card(eng, NERD_RAGE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, creature)
        _set_hand_size(eng, "A", 9)

        class _FakeParticipant:
            object_id = creature.object_id

        class _FakeEvent:
            participants = (_FakeParticipant(),)

        # CR 603.4: <10 cards at attack declaration -> does not trigger at all.
        self.assertEqual(collect_nerd_rage_attack_triggers(eng, _FakeEvent()), ())

        # CR 603.4: >=10 at attack declaration, drops to 9 before resolution -> does nothing.
        _set_hand_size(eng, "A", 10)
        triggers = collect_nerd_rage_attack_triggers(eng, _FakeEvent())
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        _set_hand_size(eng, "A", 9)
        intent = NerdRageAttackBuffIntent(
            actor="A",
            stack_ref=trig.ref,
            attacker_ref=creature.ref,
            attacker_object_id=creature.object_id,
            attacker_logical_object_id=creature.logical_object_id,
            power_delta=10,
            toughness_delta=10,
            reason="Nerd Rage",
        )
        self.assertFalse(execute_nerd_rage_attack_buff_intent(eng, intent))
        eff = eng._effective_card_data(creature)
        self.assertEqual(eff["power"], "2")
        self.assertEqual(eff["toughness"], "2")


class P2Sb11OverencumberedEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _load_db()

    def test_overencumbered_compile_and_binding(self) -> None:
        rec = self.db.by_oracle_id(OVERENCUMBERED_ORACLE_ID)
        compiled = compile_oracle_card(rec)
        nodes = compiled.faces[0].nodes
        self.assertEqual(len(nodes), 3)
        self.assertEqual(nodes[1].template_id, OVERENCUMBERED_ETB_TEMPLATE_ID)
        self.assertEqual(nodes[2].template_id, OVERENCUMBERED_COMBAT_TEMPLATE_ID)
        self.assertEqual(nodes[2].event, "step.begin")
        self.assertTrue(nodes[1].lowerable)
        self.assertTrue(nodes[2].lowerable)

    def test_overencumbered_etb_creates_clue_food_junk_for_enchanted_opponent(self) -> None:
        session, _ = _build_session(self.db, seed=1111)
        eng = session.engine
        aura = _add_card(eng, OVERENCUMBERED_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_player(eng, aura, "B")

        item = _make_trigger_item(
            eng,
            kind="triggered_ability",
            controller="A",
            source=aura,
            label="Overencumbered ETB",
            semantic_key="test:overencumbered-etb",
            context={"event": "permanent.enter.self", "currently_resolving": True},
        )
        bound = bind_overencumbered_etb_tokens(eng, item, {"op": OVERENCUMBERED_ETB_OP})
        self.assertEqual(bound["_enchanted_player"], "B")
        intent = OverencumberedEtbTokensIntent(
            actor="A",
            stack_ref=item.ref,
            enchanted_player=bound["_enchanted_player"],
            reason="Overencumbered",
        )
        created_refs = execute_overencumbered_etb_tokens_intent(eng, intent)
        self.assertEqual(len(created_refs), 3)
        b_tokens = [
            eng.state.cards[oid].printed_name
            for oid in eng.state.players["B"].zones["battlefield"]
            if eng.state.cards[oid].is_token
        ]
        self.assertEqual(sorted(b_tokens), ["Clue Token", "Food Token", "Junk Token"])

    def test_overencumbered_etb_no_tokens_without_active_opponent(self) -> None:
        session, _ = _build_session(self.db, seed=1112)
        eng = session.engine
        aura = _add_card(eng, OVERENCUMBERED_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        intent = OverencumberedEtbTokensIntent(
            actor="A",
            stack_ref="S-missing",
            enchanted_player=None,
            reason="Overencumbered",
        )
        self.assertEqual(execute_overencumbered_etb_tokens_intent(eng, intent), ())
        self.assertFalse(any(eng.state.cards[oid].is_token for oid in eng.state.players["B"].zones["battlefield"]))
        self.assertIsNotNone(aura)

    def test_overencumbered_unpaid_tax_prevents_attacks_and_clears_after_combat(self) -> None:
        session, _ = _build_session(self.db, seed=1113)
        eng = session.engine
        eng.state.active_player = "B"
        aura = _add_card(eng, OVERENCUMBERED_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_player(eng, aura, "B")
        _add_card(eng, "Isamaru, Hound of Konda", seat="B", zone="battlefield")

        # Create the 3 artifact tokens for B.
        etb_intent = OverencumberedEtbTokensIntent("A", "S-etb", "B", "Overencumbered")
        execute_overencumbered_etb_tokens_intent(eng, etb_intent)

        item = _make_trigger_item(
            eng,
            kind="triggered_ability",
            controller="A",
            source=aura,
            label="Overencumbered combat tax",
            semantic_key="test:overencumbered-tax",
            context={"event": "step.begin", "step": "beginning_combat", "source_attached_player": "B", "currently_resolving": True},
        )
        bound = bind_overencumbered_begin_combat_tax(eng, item, {"op": OVERENCUMBERED_COMBAT_OP})
        self.assertEqual(bound["player"], "B")
        self.assertEqual(bound["artifact_count"], 3)
        self.assertFalse(bound["can_pay"])

        intent = OverencumberedCombatTaxIntent("B", item.ref, paid=False, artifact_count=3, reason="Overencumbered")
        self.assertFalse(execute_overencumbered_combat_tax_intent(eng, intent))
        self.assertTrue(overencumbered_blocks_combat_attacks(eng.state))

        problem, _, gaps = eng._attack_declaration_components("B")
        self.assertEqual(problem.domains, {})
        self.assertEqual(gaps, ())

        # CR 511.3: lock clears at end of combat phase.
        clear_overencumbered_combat_lock(eng.state)
        self.assertFalse(overencumbered_blocks_combat_attacks(eng.state))

    def test_overencumbered_paid_tax_allows_attacks(self) -> None:
        session, _ = _build_session(self.db, seed=1114)
        eng = session.engine
        eng.state.active_player = "B"
        aura = _add_card(eng, OVERENCUMBERED_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_player(eng, aura, "B")
        execute_overencumbered_etb_tokens_intent(eng, OverencumberedEtbTokensIntent("A", "S-etb", "B", "Overencumbered"))

        pool = normalize_mana_bundle(eng.state.players["B"].mana_pool)
        pool["C"] = 3
        eng.state.players["B"].mana_pool = pool

        item = _make_trigger_item(
            eng,
            kind="triggered_ability",
            controller="A",
            source=aura,
            label="Overencumbered combat tax",
            semantic_key="test:overencumbered-tax",
            context={"event": "step.begin", "step": "beginning_combat", "source_attached_player": "B", "currently_resolving": True},
        )
        bound = bind_overencumbered_begin_combat_tax(eng, item, {"op": OVERENCUMBERED_COMBAT_OP})
        self.assertTrue(bound["can_pay"])
        intent = OverencumberedCombatTaxIntent("B", item.ref, paid=True, artifact_count=3, reason="Overencumbered")
        self.assertTrue(execute_overencumbered_combat_tax_intent(eng, intent))
        self.assertEqual(sum(eng.state.players["B"].mana_pool.values()), 0)
        self.assertFalse(overencumbered_blocks_combat_attacks(eng.state))

    def test_overencumbered_cannot_pay_auto_locks_attacks(self) -> None:
        session, _ = _build_session(self.db, seed=1115)
        eng = session.engine
        aura = _add_card(eng, OVERENCUMBERED_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_player(eng, aura, "B")
        execute_overencumbered_etb_tokens_intent(eng, OverencumberedEtbTokensIntent("A", "S-etb", "B", "Overencumbered"))

        handler = default_semantic_choice_registry().handler_for_operation(OVERENCUMBERED_COMBAT_OP)
        self.assertTrue(getattr(handler, "requires_round_responder", False))

        class _FakeQuery:
            active_seats = ("A", "B", "C", "D")

        class _FakeCtx:
            query = _FakeQuery()

        prep = handler.prepare(
            {"op": OVERENCUMBERED_COMBAT_OP, "p2_b1_16_version": 1, "player": "B", "artifact_count": 3, "can_pay": False},
            _FakeCtx(),
        )
        self.assertIsNone(prep.request)
        self.assertIsNotNone(prep.auto_continue)
        self.assertEqual(len(prep.auto_continue.prepend_effects), 1)
        self.assertEqual(prep.auto_continue.prepend_effects[0]["op"], OVERENCUMBERED_NO_ATTACKS_OP)


class P2Sb11BiggerOnTheInsideEngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.db = _load_db()

    def test_bigger_on_the_inside_compile_and_binding(self) -> None:
        rec = self.db.by_oracle_id(BIGGER_ON_THE_INSIDE_ORACLE_ID)
        compiled = compile_oracle_card(rec)
        nodes = compiled.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertEqual(nodes[1].template_id, BIGGER_ON_THE_INSIDE_TEMPLATE_ID)
        self.assertTrue(nodes[1].lowerable)
        self.assertIn(BIGGER_ON_THE_INSIDE_CAPABILITY, nodes[1].capability_dependencies)

    def test_bigger_on_the_inside_not_mana_ability_and_expires_at_cleanup(self) -> None:
        session, _ = _build_session(self.db, seed=1121)
        eng = session.engine
        land = _add_card(eng, "Plains", seat="A", zone="battlefield")
        aura = _add_card(eng, BIGGER_ON_THE_INSIDE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, land)

        granted = bigger_on_the_inside_granted_abilities(eng, land)
        self.assertEqual(len(granted), 1)
        ab = granted[0]
        # CR 605.1a: targets a player -> NOT a mana ability!
        self.assertFalse(ab.mana_ability)
        self.assertTrue(ab.tap_source)
        self.assertEqual(ab.target_schema["categories"], ("player",))

        # Visible in live activation catalog.
        catalog = current_activation_catalog(eng, land, eng._effective_card_data(land))
        self.assertTrue(any(a.ability_id.startswith(BIGGER_ON_THE_INSIDE_ABILITY_PREFIX) for a in catalog))

        # Resolve granting 2 red mana + next-spell cascade to player B, then expire at cleanup.
        execute_bigger_on_the_inside_intent(
            eng,
            BiggerOnTheInsideResolveIntent("B", "S-big", "R", 2, "Bigger on the Inside"),
        )
        self.assertEqual(eng.state.players["B"].mana_pool["R"], 2)
        self.assertEqual(pending_bigger_on_the_inside_cascade_count(eng, "B"), 1)
        expire_temporary_cast_ability_grants(eng.state.players["B"].stats)
        self.assertEqual(pending_bigger_on_the_inside_cascade_count(eng, "B"), 0)

    def test_bigger_on_the_inside_mana_and_cascade_resolution(self) -> None:
        session, _ = _build_session(self.db, seed=1122)
        eng = session.engine
        land = _add_card(eng, "Plains", seat="A", zone="battlefield")
        aura = _add_card(eng, BIGGER_ON_THE_INSIDE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, land)

        item = _make_trigger_item(
            eng,
            kind="activated_ability",
            controller="A",
            source=land,
            label="Bigger on the Inside activated",
            semantic_key=BIGGER_ON_THE_INSIDE_ACTIVATED_KEY,
            context={"currently_resolving": True},
            targets=("B",),
        )
        bound = bind_bigger_on_the_inside_activated(eng, item, {"op": BIGGER_ON_THE_INSIDE_OP})
        self.assertEqual(bound["player"], "B")
        res = execute_bigger_on_the_inside_intent(
            eng,
            BiggerOnTheInsideResolveIntent("B", item.ref, "G", 2, "Bigger on the Inside"),
        )
        self.assertTrue(res["resolved"])
        self.assertEqual(eng.state.players["B"].mana_pool["G"], 2)
        self.assertEqual(pending_bigger_on_the_inside_cascade_count(eng, "B"), 1)

        # Put a spell cast by B on the stack -> cascade_trigger_items emits 1 Cascade trigger and consumes the grant.
        spell_card = _add_card(eng, "Isamaru, Hound of Konda", seat="B", zone="stack")
        spell_item = StackItem(
            stack_id=eng._stable_runtime_id("stack", "S-spell-b"),
            ref="S-spell-b",
            kind="spell",
            controller="B",
            label="Isamaru, Hound of Konda",
            card_object_id=spell_card.object_id,
            visibility=list(eng.seats),
        )
        eng.state.stack.append(spell_item)
        cascade_items = cascade_trigger_items(eng, spell=spell_item, card=spell_card)
        self.assertEqual(len(cascade_items), 1)
        self.assertEqual(cascade_items[0].controller, "B")
        self.assertEqual(pending_bigger_on_the_inside_cascade_count(eng, "B"), 0)

    def test_bigger_on_the_inside_multiple_activations_stack_cascade(self) -> None:
        session, _ = _build_session(self.db, seed=1123)
        eng = session.engine
        execute_bigger_on_the_inside_intent(eng, BiggerOnTheInsideResolveIntent("B", "S-1", "R", 2, "Bigger on the Inside"))
        execute_bigger_on_the_inside_intent(eng, BiggerOnTheInsideResolveIntent("B", "S-2", "U", 2, "Bigger on the Inside"))
        self.assertEqual(eng.state.players["B"].mana_pool["R"], 2)
        self.assertEqual(eng.state.players["B"].mana_pool["U"], 2)
        self.assertEqual(pending_bigger_on_the_inside_cascade_count(eng, "B"), 2)

        spell_card = _add_card(eng, "Isamaru, Hound of Konda", seat="B", zone="stack")
        spell_item = StackItem(
            stack_id=eng._stable_runtime_id("stack", "S-spell-b2"),
            ref="S-spell-b2",
            kind="spell",
            controller="B",
            label="Isamaru, Hound of Konda",
            card_object_id=spell_card.object_id,
            visibility=list(eng.seats),
        )
        eng.state.stack.append(spell_item)
        cascade_items = cascade_trigger_items(eng, spell=spell_item, card=spell_card)
        self.assertEqual(len(cascade_items), 2)
        self.assertEqual(pending_bigger_on_the_inside_cascade_count(eng, "B"), 0)

    def test_bigger_on_the_inside_removed_aura_removes_ability(self) -> None:
        session, _ = _build_session(self.db, seed=1124)
        eng = session.engine
        land = _add_card(eng, "Plains", seat="A", zone="battlefield")
        aura = _add_card(eng, BIGGER_ON_THE_INSIDE_ORACLE_ID, seat="A", zone="battlefield", by_oid=True)
        _attach_aura_to_card(aura, land)
        self.assertEqual(len(bigger_on_the_inside_granted_abilities(eng, land)), 1)

        _detach_aura(eng, aura)
        self.assertEqual(bigger_on_the_inside_granted_abilities(eng, land), ())


if __name__ == "__main__":
    unittest.main()
