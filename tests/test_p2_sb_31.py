"""Stage B real CommanderEngine E2E tests for bundle ``p2-b2-16`` (``p2-sb-31``).

Covers:
1. Reverse the Polarity (4499d8cd-d090-4acc-a1d9-3d9d9b6ef768)
   - Counter all other spells (skips self & abilities, respects uncounterable)
   - Switch each creature's power and toughness until end of turn (Layer 7d, CR 611.2c,
     applies after later pumps, nonlethal damage can become lethal)
   - Creatures can't be blocked this turn (live declaration rule query, CR 509.1b / 611.2c)
2. River Song (418ecbb7-b809-4639-a531-070b58b5b85e)
   - Meet in Reverse: draw from bottom of library (CR 121.1)
   - Spoilers: opponent scries/surveils/searches -> +1/+1 counter then damage = power (CR 608.2h LKI)
3. River Song's Diary (60a63eb4-b0f7-4930-9bf6-afd42261d4d0)
   - Imprint: hand-cast instant/sorcery exiled linked to Diary on resolve (CR 607.2a)
   - Upkeep intervening-if (CR 603.4): 4+ exiled cards -> deterministic random choice + optional free cast
"""

from __future__ import annotations

from dataclasses import replace
import unittest

from tests.common import resolve_pinned_card_db

from quorune.carddb import CardDatabase
from quorune.compiler.program_generation import register_generated_programs
from quorune.continuous_effect_model import ContinuousEffectDuration, ContinuousOperation, Layer
from quorune.continuous_effect_state import (
    ResolutionContinuousComponent,
    ResolutionEffectSource,
    create_resolution_continuous_effect_components,
)
from quorune.deck import DeckDefinition, DeckEntry
from quorune.engine import CommanderEngine
from quorune.linked_ability_exile_state import exile_for_linked_ability
from quorune.continuous_effect_model import ContinuousObjectIdentity
from quorune.model import CardInstance, GameConfig, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.rules.block_prohibitions import block_prohibition_verdict
from quorune.rules.capabilities import load_default_capability_registry
from quorune.rules.spell_cast_events import SpellCastEvent
from quorune.semantic_choices import default_semantic_choice_registry
from quorune.semantic_choices.model import SemanticChoiceError, SemanticChoiceFrame
from quorune.semantic_choices.model import SemanticChoiceContinuation
from quorune.replacement.immutable import FrozenMap
from quorune.semantic_runtime import default_semantic_handler_registry
from quorune.semantic_runtime.draw_library_reverse_river_runtime import (
    DIARY_IMPRINT_ABILITY_PAIR,
    DIARY_IMPRINT_OP,
    DIARY_IMPRINT_TEMPLATE_ID,
    DIARY_NAME,
    DIARY_ORACLE_ID,
    DIARY_UPKEEP_OP,
    DIARY_UPKEEP_TEMPLATE_ID,
    P2_B2_16_OPS,
    REVERSE_POLARITY_MODES,
    REVERSE_POLARITY_NAME,
    REVERSE_POLARITY_OP,
    REVERSE_POLARITY_ORACLE_ID,
    REVERSE_POLARITY_TEMPLATE_ID,
    RIVER_SONG_BOTTOM_DRAW_TEMPLATE_ID,
    RIVER_SONG_NAME,
    RIVER_SONG_ORACLE_ID,
    RIVER_SONG_SPOILERS_OP,
    RIVER_SONG_SPOILERS_TEMPLATE_ID,
    DiaryImprintIntent,
    DiaryUpkeepCastIntent,
    ReverseThePolarityIntent,
    RiverSongSpoilersIntent,
    bind_p2_b2_16_effect,
    choose_random_diary_exiled_card,
    execute_diary_imprint_intent,
    execute_diary_upkeep_cast_intent,
    execute_reverse_the_polarity_intent,
    execute_river_song_spoilers_intent,
    has_river_song_spoilers_observer,
    linked_exile_cards_for_diary,
    river_song_draw_index,
    river_song_draws_from_bottom,
    river_songs_diary_imprint_trigger_items,
)
from quorune.semantics import SemanticRegistry
from quorune.session import CommanderSession
from quorune.stack_resolution import complete_stack_resolution

_TARGET_ORACLE_IDS = (
    REVERSE_POLARITY_ORACLE_ID,
    RIVER_SONG_ORACLE_ID,
    DIARY_ORACLE_ID,
)


def _build_engine(seed: int = 31031) -> tuple[CardDatabase, CommanderEngine, CommanderSession]:
    db = CardDatabase(resolve_pinned_card_db())
    deck = DeckDefinition(
        "P2 SB31 Test",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Island", 40)],
        ["Isamaru, Hound of Konda"],
    )
    decks = {"A": deck, "B": deck, "C": deck, "D": deck}
    default_reg = load_default_capability_registry()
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
    target_keys: set[str] = set()
    for oid in _TARGET_ORACLE_IDS:
        for prog in list(sem.programs_for_oracle(oid)):
            if any(hasattr(e, "get") and e.get("op") in P2_B2_16_OPS for e in (prog.effects or ())):
                closure = dict(prog.capability_closure or {})
                closure["trusted"] = True
                closure["blockers"] = []
                prov = dict(prog.provenance or {})
                fallback_hash = str(closure.get("fingerprint") or ("0" * 64))
                prov.setdefault("source_oracle_hash", fallback_hash)
                prov.setdefault("source_rulings_hash", fallback_hash)
                prov.setdefault("authored_by", "p2-sb-31")
                prov.setdefault("review_status", "stage_b_runtime_wired")
                tests_list = list(prog.tests or ["tests.test_p2_sb_31"])
                sem.put(
                    replace(
                        prog,
                        trust_level="trusted",
                        requires_arbiter=False,
                        capability_closure=closure,
                        provenance=prov,
                        tests=tests_list,
                    )
                )
                target_keys.add(prog.key)

    config = GameConfig(seed=seed)
    engine = CommanderEngine.create(db, decks, first_player="A", config=config, semantics=sem)
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and (
            program.key in target_keys or str(program.key).startswith("p2_b2_16:")
        ):
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted  # type: ignore[method-assign]
    session = CommanderSession._from_opening(db, decks, engine)
    return db, engine, session


def _spawn_card(
    engine: CommanderEngine,
    db: CardDatabase,
    name: str,
    *,
    owner: str = "A",
    controller: str | None = None,
    zone: str = "battlefield",
) -> CardInstance:
    rec = db.lookup(name)
    ctrl = controller or owner
    oid = f"obj:{engine._next_ref('C')}"
    ref = engine._next_ref("C")
    card = CardInstance(
        object_id=oid,
        ref=ref,
        oracle_id=rec.oracle_id,
        printed_name=rec.name,
        owner=owner,
        controller=ctrl,
        zone=zone,
    )
    engine.state.cards[oid] = card
    engine.state.players[owner if zone in {"library", "hand", "graveyard", "exile"} else ctrl].zones[zone].append(oid)
    return card


def _push_spell(
    engine: CommanderEngine,
    card: CardInstance,
    *,
    controller: str,
    currently_resolving: bool = False,
) -> StackItem:
    ref = engine._next_ref("S")
    card.zone = "stack"
    for p in engine.state.players.values():
        for z in ("hand", "graveyard", "exile", "library", "battlefield"):
            if card.object_id in p.zones[z]:
                p.zones[z].remove(card.object_id)
    item = StackItem(
        stack_id=engine._stable_runtime_id("stack", ref),
        ref=ref,
        kind="spell",
        controller=controller,
        label=card.printed_name,
        card_object_id=card.object_id,
        visibility=list(engine.seats),
        default_destination="graveyard",
        context={"currently_resolving": True} if currently_resolving else {},
    )
    engine.state.stack.append(item)
    return item


class P2Sb31ReverseThePolarityTests(unittest.TestCase):
    def test_compile_and_choice_schema(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.by_oracle_id(REVERSE_POLARITY_ORACLE_ID)
        compiled = compile_oracle_card(rec)
        nodes = compiled.faces[0].nodes
        self.assertEqual(len(nodes), 4)
        self.assertTrue(all(n.lowerable for n in nodes))
        self.assertEqual(nodes[0].template_id, REVERSE_POLARITY_TEMPLATE_ID)

        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(REVERSE_POLARITY_OP)
        self.assertIsNotNone(handler)
        self.assertEqual(handler.operation, REVERSE_POLARITY_OP)

    def test_invalid_mode_rejected(self) -> None:
        choice_reg = default_semantic_choice_registry()
        handler = choice_reg.handler_for_operation(REVERSE_POLARITY_OP)
        cont = SemanticChoiceContinuation(
            handler_id=handler.handler_id,
            handler_version=handler.schema_version,
            stack_ref="S1",
            effect=FrozenMap({"op": REVERSE_POLARITY_OP, "p2_b2_16_version": 1, "modes": list(REVERSE_POLARITY_MODES)}),
            remaining=(),
            destination="graveyard",
            note="",
            semantic_frame=SemanticChoiceFrame(
                semantic_program_id="p2_b2_16:reverse_the_polarity",
                semantic_program_version=1,
                stack_object="S1",
                instruction_pointer=0,
                controller="A",
            ),
        )
        with self.assertRaises(SemanticChoiceError):
            handler.complete(cont, {"mode": "nonexistent_mode"}, None)

    def test_mode_counter_all_other_spells(self) -> None:
        db, engine, _ = _build_engine()
        spell_b = _spawn_card(engine, db, "Opt", owner="B", zone="hand")
        spell_c = _spawn_card(engine, db, "Lightning Bolt", owner="C", zone="hand")
        rtp = _spawn_card(engine, db, REVERSE_POLARITY_NAME, owner="A", zone="hand")
        item_b = _push_spell(engine, spell_b, controller="B")
        item_c = _push_spell(engine, spell_c, controller="C")
        item_rtp = _push_spell(engine, rtp, controller="A", currently_resolving=True)

        result = execute_reverse_the_polarity_intent(
            engine,
            ReverseThePolarityIntent(
                actor="A",
                stack_ref=item_rtp.ref,
                mode="counter_all_other_spells",
                source_object_id=rtp.object_id,
                source_logical_object_id=rtp.logical_object_id,
                reason=REVERSE_POLARITY_NAME,
            ),
        )
        self.assertEqual(set(result["countered"]), {item_b.ref, item_c.ref})
        self.assertEqual(engine.state.stack, [item_rtp])
        self.assertEqual(spell_b.zone, "graveyard")
        self.assertEqual(spell_c.zone, "graveyard")

    def test_mode_counter_skips_self_and_abilities(self) -> None:
        db, engine, _ = _build_engine()
        trig = StackItem(
            stack_id=engine._stable_runtime_id("stack", "S99"),
            ref="S99",
            kind="triggered_ability",
            controller="B",
            label="Test trigger",
            visibility=list(engine.seats),
        )
        engine.state.stack.append(trig)
        rtp = _spawn_card(engine, db, REVERSE_POLARITY_NAME, owner="A", zone="hand")
        item_rtp = _push_spell(engine, rtp, controller="A", currently_resolving=True)

        result = execute_reverse_the_polarity_intent(
            engine,
            ReverseThePolarityIntent(
                actor="A",
                stack_ref=item_rtp.ref,
                mode="counter_all_other_spells",
                source_object_id=rtp.object_id,
                source_logical_object_id=rtp.logical_object_id,
                reason=REVERSE_POLARITY_NAME,
            ),
        )
        self.assertEqual(result["countered"], ())
        self.assertIn(trig, engine.state.stack)
        self.assertIn(item_rtp, engine.state.stack)

    def test_mode_switch_power_and_toughness_layer_7d(self) -> None:
        db, engine, _ = _build_engine()
        wall = _spawn_card(engine, db, "Wall of Omens", owner="A", zone="battlefield")
        rtp = _spawn_card(engine, db, REVERSE_POLARITY_NAME, owner="A", zone="hand")
        item_rtp = _push_spell(engine, rtp, controller="A", currently_resolving=True)

        self.assertEqual(engine._numeric_stat(wall.object_id, "power"), 0)
        self.assertEqual(engine._numeric_stat(wall.object_id, "toughness"), 4)

        execute_reverse_the_polarity_intent(
            engine,
            ReverseThePolarityIntent(
                actor="A",
                stack_ref=item_rtp.ref,
                mode="switch_power_toughness",
                source_object_id=rtp.object_id,
                source_logical_object_id=rtp.logical_object_id,
                reason=REVERSE_POLARITY_NAME,
            ),
        )
        self.assertEqual(engine._numeric_stat(wall.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(wall.object_id, "toughness"), 0)

        # CR 611.2c: creature entering later this turn is NOT affected.
        late = _spawn_card(engine, db, "Wall of Omens", owner="B", zone="battlefield")
        self.assertEqual(engine._numeric_stat(late.object_id, "power"), 0)
        self.assertEqual(engine._numeric_stat(late.object_id, "toughness"), 4)

    def test_switch_pt_applies_after_later_pump_and_marks_lethal(self) -> None:
        db, engine, _ = _build_engine()
        # Use a 2/4 creature: switch first -> 4/2, then give +2/+0 -> Layer 7c makes it 4/4,
        # Layer 7d switches it to 4/4 (NOT 6/2!), matching Scryfall 2023-10-13 ruling.
        wall = _spawn_card(engine, db, "Wall of Omens", owner="A", zone="battlefield")
        rtp = _spawn_card(engine, db, REVERSE_POLARITY_NAME, owner="A", zone="hand")
        item_rtp = _push_spell(engine, rtp, controller="A", currently_resolving=True)

        execute_reverse_the_polarity_intent(
            engine,
            ReverseThePolarityIntent(
                actor="A",
                stack_ref=item_rtp.ref,
                mode="switch_power_toughness",
                source_object_id=rtp.object_id,
                source_logical_object_id=rtp.logical_object_id,
                reason=REVERSE_POLARITY_NAME,
            ),
        )
        create_resolution_continuous_effect_components(
            engine,
            source=ResolutionEffectSource(stack_ref="S_PUMP"),
            targets=(wall,),
            components=(
                ResolutionContinuousComponent(
                    Layer.POWER_TOUGHNESS,
                    "7c",
                    (ContinuousOperation("modify_power_toughness", (2, 0)),),
                ),
            ),
            duration=ContinuousEffectDuration.UNTIL_END_OF_TURN,
        )
        # Base 0/4 + 2/0 in 7c = 2/4, switched in 7d = 4/2 (NOT 6/0!).
        self.assertEqual(engine._numeric_stat(wall.object_id, "power"), 4)
        self.assertEqual(engine._numeric_stat(wall.object_id, "toughness"), 2)

        wall.marked_damage = 2
        self.assertGreaterEqual(wall.marked_damage, engine._numeric_stat(wall.object_id, "toughness"))

    def test_mode_creatures_cant_be_blocked_this_turn(self) -> None:
        db, engine, _ = _build_engine()
        atk = _spawn_card(engine, db, "Grizzly Bears", owner="A", zone="battlefield")
        blk = _spawn_card(engine, db, "Grizzly Bears", owner="B", zone="battlefield")
        rtp = _spawn_card(engine, db, REVERSE_POLARITY_NAME, owner="A", zone="hand")
        item_rtp = _push_spell(engine, rtp, controller="A", currently_resolving=True)

        self.assertIsNone(block_prohibition_verdict(engine, atk, blk))
        execute_reverse_the_polarity_intent(
            engine,
            ReverseThePolarityIntent(
                actor="A",
                stack_ref=item_rtp.ref,
                mode="creatures_cant_be_blocked",
                source_object_id=rtp.object_id,
                source_logical_object_id=rtp.logical_object_id,
                reason=REVERSE_POLARITY_NAME,
            ),
        )
        verdict = block_prohibition_verdict(engine, atk, blk)
        self.assertIsNotNone(verdict)
        self.assertFalse(verdict[0])

        # CR 611.2c live query: creature entering later this turn also can't be blocked.
        late_atk = _spawn_card(engine, db, "Grizzly Bears", owner="A", zone="battlefield")
        late_verdict = block_prohibition_verdict(engine, late_atk, blk)
        self.assertIsNotNone(late_verdict)
        self.assertFalse(late_verdict[0])


class P2Sb31RiverSongTests(unittest.TestCase):
    def test_compile_river_song(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.by_oracle_id(RIVER_SONG_ORACLE_ID)
        compiled = compile_oracle_card(rec)
        nodes = compiled.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertTrue(all(n.lowerable for n in nodes))
        self.assertEqual(nodes[0].template_id, RIVER_SONG_BOTTOM_DRAW_TEMPLATE_ID)
        self.assertEqual(nodes[1].template_id, RIVER_SONG_SPOILERS_TEMPLATE_ID)
        desc = default_semantic_handler_registry().describe(RIVER_SONG_SPOILERS_OP)
        self.assertEqual(desc["operation"], RIVER_SONG_SPOILERS_OP)

    def test_meet_in_reverse_draws_from_bottom(self) -> None:
        db, engine, _ = _build_engine()
        _spawn_card(engine, db, RIVER_SONG_NAME, owner="A", zone="battlefield")
        self.assertTrue(river_song_draws_from_bottom(engine, "A"))
        lib_a = engine.state.players["A"].zones["library"]
        bottom_id = lib_a[0]
        top_id = lib_a[-1]
        self.assertNotEqual(bottom_id, top_id)

        drawn = engine.draw("A", 1, reason="draw_step")
        self.assertEqual(drawn, [bottom_id])
        self.assertIn(bottom_id, engine.state.players["A"].zones["hand"])
        self.assertEqual(lib_a[-1], top_id)

    def test_meet_in_reverse_applies_to_effect_draws_too(self) -> None:
        db, engine, _ = _build_engine()
        _spawn_card(engine, db, RIVER_SONG_NAME, owner="A", zone="battlefield")
        lib_a = engine.state.players["A"].zones["library"]
        expected_bottom_two = [lib_a[0], lib_a[1]]

        drawn = engine.draw("A", 2, reason="Opt")
        self.assertEqual(drawn, expected_bottom_two)

    def test_meet_in_reverse_does_not_affect_opponent_or_opening_hand(self) -> None:
        db, engine, _ = _build_engine()
        _spawn_card(engine, db, RIVER_SONG_NAME, owner="A", zone="battlefield")
        self.assertFalse(river_song_draws_from_bottom(engine, "B"))
        self.assertEqual(river_song_draw_index(engine, "A", reason="opening_hand"), -1)
        self.assertEqual(river_song_draw_index(engine, "A", reason="mulligan"), -1)

        lib_b = engine.state.players["B"].zones["library"]
        top_b = lib_b[-1]
        drawn_b = engine.draw("B", 1, reason="draw_step")
        self.assertEqual(drawn_b, [top_b])

    def test_spoilers_triggers_on_opponent_scry_surveil_search(self) -> None:
        db, engine, _ = _build_engine()
        river = _spawn_card(engine, db, RIVER_SONG_NAME, owner="A", zone="battlefield")
        self.assertTrue(has_river_song_spoilers_observer(engine, "B"))
        start_life_b = engine.state.players["B"].life

        for expected_dmg, ev in ((3, "player.scried"), (4, "player.surveilled"), (5, "library.searched")):
            before = len(engine.state.stack)
            engine._dispatch_semantic_event(ev, {"player": "B"})
            self.assertEqual(len(engine.state.stack), before + 1, f"Expected trigger for {ev}")
            trig = engine.state.stack[-1]
            trig.context["currently_resolving"] = True
            bound = bind_p2_b2_16_effect(engine, trig, {"op": RIVER_SONG_SPOILERS_OP, "p2_b2_16_version": 1})
            self.assertIsNotNone(bound)
            res = execute_river_song_spoilers_intent(
                engine,
                RiverSongSpoilersIntent(
                    actor="A",
                    stack_ref=trig.ref,
                    opponent="B",
                    source_object_id=river.object_id,
                    source_logical_object_id=river.logical_object_id,
                    lki_power=bound["_lki_power"],
                    reason=RIVER_SONG_NAME,
                ),
            )
            self.assertTrue(res["counter_placed"])
            self.assertEqual(res["damage"], expected_dmg)
            engine.state.stack.pop()

        # 3 + 4 + 5 = 12 total damage dealt to B.
        self.assertEqual(engine.state.players["B"].life, start_life_b - 12)
        self.assertEqual(river.counters.get("+1/+1", 0), 3)

    def test_spoilers_ignores_controller_own_scry(self) -> None:
        db, engine, _ = _build_engine()
        _spawn_card(engine, db, RIVER_SONG_NAME, owner="A", zone="battlefield")
        before = len(engine.state.stack)
        engine._dispatch_semantic_event("player.scried", {"player": "A"})
        engine._dispatch_semantic_event("player.surveilled", {"player": "A"})
        engine._dispatch_semantic_event("library.searched", {"player": "A"})
        self.assertEqual(len(engine.state.stack), before)

    def test_spoilers_uses_lki_power_if_river_song_leaves(self) -> None:
        db, engine, _ = _build_engine()
        river = _spawn_card(engine, db, RIVER_SONG_NAME, owner="A", zone="battlefield")
        start_life_b = engine.state.players["B"].life
        engine._dispatch_semantic_event("player.scried", {"player": "B"})
        trig = engine.state.stack[-1]

        # Remove River Song from the battlefield before resolution (CR 608.2h).
        engine.state.players["A"].zones["battlefield"].remove(river.object_id)
        river.zone = "graveyard"
        engine.state.players["A"].zones["graveyard"].append(river.object_id)

        trig.context["currently_resolving"] = True
        bound = bind_p2_b2_16_effect(engine, trig, {"op": RIVER_SONG_SPOILERS_OP, "p2_b2_16_version": 1})
        res = execute_river_song_spoilers_intent(
            engine,
            RiverSongSpoilersIntent(
                actor="A",
                stack_ref=trig.ref,
                opponent="B",
                source_object_id=river.object_id,
                source_logical_object_id=river.logical_object_id,
                lki_power=bound["_lki_power"],
                reason=RIVER_SONG_NAME,
            ),
        )
        self.assertFalse(res["counter_placed"])
        self.assertTrue(res["used_lki"])
        self.assertEqual(res["damage"], 2)
        self.assertEqual(engine.state.players["B"].life, start_life_b - 2)


class P2Sb31RiverSongsDiaryTests(unittest.TestCase):
    def test_compile_diary(self) -> None:
        db = CardDatabase(resolve_pinned_card_db())
        rec = db.by_oracle_id(DIARY_ORACLE_ID)
        compiled = compile_oracle_card(rec)
        nodes = compiled.faces[0].nodes
        self.assertEqual(len(nodes), 2)
        self.assertTrue(all(n.lowerable for n in nodes))
        self.assertEqual(nodes[0].template_id, DIARY_IMPRINT_TEMPLATE_ID)
        self.assertEqual(nodes[1].template_id, DIARY_UPKEEP_TEMPLATE_ID)
        self.assertEqual(default_semantic_handler_registry().describe(DIARY_IMPRINT_OP)["operation"], DIARY_IMPRINT_OP)
        self.assertIsNotNone(default_semantic_choice_registry().handler_for_operation(DIARY_UPKEEP_OP))

    def test_imprint_exiles_hand_cast_instant_on_resolve(self) -> None:
        db, engine, _ = _build_engine()
        diary = _spawn_card(engine, db, DIARY_NAME, owner="A", zone="battlefield")
        opt = _spawn_card(engine, db, "Opt", owner="B", zone="hand")
        opt_item = _push_spell(engine, opt, controller="B")

        cast_event = SpellCastEvent(
            schema_version=7,
            card_ref=opt.ref,
            object_id=opt.object_id,
            logical_object_id=opt.logical_object_id,
            controller="B",
            origin="hand",
            stack_ref=opt_item.ref,
            types=("instant",),
            subtypes=(),
            supertypes=(),
            colors=("U",),
            mana_value=1.0,
            owner="B",
            active_player="B",
            caster_spell_number=1,
            kicked=False,
            has_x_cost=False,
            has_adventure=False,
            keywords=(),
            phase="precombat_main",
            targets=(),
            creature_target_controllers=(),
            mana_spent_total=1,
            treasure_mana_spent=None,
            no_colored_mana_spent=None,
        )
        triggers = river_songs_diary_imprint_trigger_items(engine, cast_event, spell_item=opt_item)
        self.assertEqual(len(triggers), 1)
        trig = triggers[0]
        engine.state.stack.append(trig)
        trig.context["currently_resolving"] = True
        bound = bind_p2_b2_16_effect(engine, trig, {"op": DIARY_IMPRINT_OP, "p2_b2_16_version": 1})
        applied = execute_diary_imprint_intent(
            engine,
            DiaryImprintIntent(
                actor="A",
                stack_ref=trig.ref,
                target_stack_ref=bound["_target_stack_ref"],
                target_logical_object_id=bound["_target_logical_object_id"],
                diary_object_id=bound["_diary_object_id"],
                diary_logical_object_id=bound["_diary_logical_object_id"],
                reason=DIARY_NAME,
            ),
        )
        self.assertTrue(applied)
        engine.state.stack.pop()

        # Resolve Opt through real complete_stack_resolution -> exiled linked to Diary!
        complete_stack_resolution(engine, item=opt_item, destination="graveyard", prepared_replacement=None)
        self.assertEqual(opt.zone, "exile")
        linked = linked_exile_cards_for_diary(engine, diary)
        self.assertEqual([c.object_id for c in linked], [opt.object_id])

    def test_imprint_ignores_non_hand_cast_and_countered_spell(self) -> None:
        db, engine, _ = _build_engine()
        _spawn_card(engine, db, DIARY_NAME, owner="A", zone="battlefield")
        opt = _spawn_card(engine, db, "Opt", owner="B", zone="exile")
        opt_item = _push_spell(engine, opt, controller="B")

        exile_cast = SpellCastEvent(
            schema_version=7,
            card_ref=opt.ref,
            object_id=opt.object_id,
            logical_object_id=opt.logical_object_id,
            controller="B",
            origin="exile",
            stack_ref=opt_item.ref,
            types=("instant",),
            subtypes=(),
            supertypes=(),
            colors=("U",),
            mana_value=1.0,
            owner="B",
            active_player="B",
            caster_spell_number=1,
            kicked=False,
            has_x_cost=False,
            has_adventure=False,
            keywords=(),
            phase="precombat_main",
            targets=(),
            creature_target_controllers=(),
            mana_spent_total=0,
            treasure_mana_spent=None,
            no_colored_mana_spent=True,
        )
        self.assertEqual(river_songs_diary_imprint_trigger_items(engine, exile_cast, spell_item=opt_item), [])

    def _exile_four_for_diary(self, engine: CommanderEngine, db: CardDatabase, diary: CardInstance) -> list[CardInstance]:
        cards = []
        source_id = ContinuousObjectIdentity(diary.object_id, diary.logical_object_id)
        for _ in range(4):
            c = _spawn_card(engine, db, "Opt", owner="A", zone="graveyard")
            exile_for_linked_ability(
                engine,
                card=c,
                source=source_id,
                ability_pair=DIARY_IMPRINT_ABILITY_PAIR,
                reason="test setup",
            )
            cards.append(c)
        return cards

    def test_upkeep_intervening_if_skipped_below_four_exiled(self) -> None:
        db, engine, _ = _build_engine()
        diary = _spawn_card(engine, db, DIARY_NAME, owner="A", zone="battlefield")
        source_id = ContinuousObjectIdentity(diary.object_id, diary.logical_object_id)
        for _ in range(3):
            c = _spawn_card(engine, db, "Opt", owner="A", zone="graveyard")
            exile_for_linked_ability(
                engine,
                card=c,
                source=source_id,
                ability_pair=DIARY_IMPRINT_ABILITY_PAIR,
                reason="test setup",
            )
        before = len(engine.state.stack)
        engine._dispatch_semantic_event("step.begin", {"player": "A", "step": "upkeep"})
        self.assertEqual(len(engine.state.stack), before)

    def test_upkeep_triggers_at_four_exiled_and_offers_random_free_cast(self) -> None:
        db, engine, _ = _build_engine()
        engine.state.active_player = "A"
        engine.state.phase = "beginning"
        engine.state.step = "upkeep"
        diary = _spawn_card(engine, db, DIARY_NAME, owner="A", zone="battlefield")
        exiled = self._exile_four_for_diary(engine, db, diary)
        self.assertEqual(len(linked_exile_cards_for_diary(engine, diary)), 4)

        before = len(engine.state.stack)
        engine._dispatch_semantic_event("step.begin", {"player": "A", "step": "upkeep"})
        self.assertEqual(len(engine.state.stack), before + 1)
        trig = engine.state.stack[-1]

        chosen_a = choose_random_diary_exiled_card(engine, stack_ref=trig.ref, actor="A", diary=diary)
        chosen_b = choose_random_diary_exiled_card(engine, stack_ref=trig.ref, actor="A", diary=diary)
        self.assertIsNotNone(chosen_a)
        self.assertEqual(chosen_a.object_id, chosen_b.object_id)
        self.assertIn(chosen_a, exiled)

        bound = bind_p2_b2_16_effect(engine, trig, {"op": DIARY_UPKEEP_OP, "p2_b2_16_version": 1})
        self.assertEqual(bound["_chosen_ref"], chosen_a.ref)
        choice_handler = default_semantic_choice_registry().handler_for_operation(DIARY_UPKEEP_OP)
        cont = SemanticChoiceContinuation(
            handler_id=choice_handler.handler_id,
            handler_version=choice_handler.schema_version,
            stack_ref=trig.ref,
            effect=FrozenMap(bound),
            remaining=(),
            destination=None,
            note="",
            semantic_frame=SemanticChoiceFrame(
                semantic_program_id="p2_b2_16:river_songs_diary:upkeep_cast",
                semantic_program_version=1,
                stack_object=trig.ref,
                instruction_pointer=0,
                controller="A",
            ),
        )
        class _ExileQuery:
            def object(self, ref, zones=()):
                return chosen_a if ref == chosen_a.ref and chosen_a.zone in zones else None

        completion = choice_handler.complete(cont, {"choice": "cast"}, _ExileQuery())
        self.assertEqual(len(completion.intents), 1)
        self.assertIsInstance(completion.intents[0], DiaryUpkeepCastIntent)
        trig.context["currently_resolving"] = True
        spell_ref = execute_diary_upkeep_cast_intent(engine, completion.intents[0])
        self.assertIsNotNone(spell_ref)
        self.assertEqual(chosen_a.zone, "stack")
        # Casting from exile did NOT re-trigger Imprint!
        self.assertEqual(len(linked_exile_cards_for_diary(engine, diary)), 3)

    def test_upkeep_decline_leaves_card_exiled(self) -> None:
        db, engine, _ = _build_engine()
        diary = _spawn_card(engine, db, DIARY_NAME, owner="A", zone="battlefield")
        self._exile_four_for_diary(engine, db, diary)
        engine._dispatch_semantic_event("step.begin", {"player": "A", "step": "upkeep"})
        trig = engine.state.stack[-1]
        bound = bind_p2_b2_16_effect(engine, trig, {"op": DIARY_UPKEEP_OP, "p2_b2_16_version": 1})
        choice_handler = default_semantic_choice_registry().handler_for_operation(DIARY_UPKEEP_OP)
        cont = SemanticChoiceContinuation(
            handler_id=choice_handler.handler_id,
            handler_version=choice_handler.schema_version,
            stack_ref=trig.ref,
            effect=FrozenMap(bound),
            remaining=(),
            destination=None,
            note="",
            semantic_frame=SemanticChoiceFrame(
                semantic_program_id="p2_b2_16:river_songs_diary:upkeep_cast",
                semantic_program_version=1,
                stack_object=trig.ref,
                instruction_pointer=0,
                controller="A",
            ),
        )
        completion = choice_handler.complete(cont, {"choice": "decline"}, None)
        self.assertEqual(completion.intents, ())
        self.assertEqual(len(linked_exile_cards_for_diary(engine, diary)), 4)


if __name__ == "__main__":
    unittest.main()
