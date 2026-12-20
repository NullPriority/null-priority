"""Stage B tests for P2 Bundle ``p2-b3-21`` (``p2-sb-81``).

Cards:
- Emergent Woodwurm (``a74e41b4-6284-453c-a586-d575735dca65``)
- Excise the Imperfect (``d3264482-2a5a-45e8-987f-593b8aceac12``)
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace

from quorune.carddb import CardDatabase
from quorune.compiler.p2_wire_specs import load_p2_wire_spec_handlers
from quorune.engine import CommanderEngine
from quorune.model import CardInstance, DeckDefinition, DeckEntry, StackItem
from quorune.oracle_ir import compile_oracle_card
from quorune.semantic_choices.defaults import default_semantic_choice_registry
from quorune.semantic_choices.model import ObjectChoice, SemanticChoiceContext
from quorune.semantic_choices.p2_b3_21_choices import WoodwurmAttackChoiceHandler
from quorune.semantic_runtime.creation_execution import CREATION_INTENT_TYPES, execute_creation_intent
from quorune.semantic_runtime.p2_b3_21_runtime import (
    EMERGENT_WOODWURM_NAME,
    EMERGENT_WOODWURM_ORACLE_ID,
    EXCISE_CAPABILITY,
    EXCISE_OP,
    EXCISE_THE_IMPERFECT_NAME,
    EXCISE_THE_IMPERFECT_ORACLE_ID,
    ExciseTheImperfectIntent,
    P2_B3_21_INTENT_TYPES,
    WOODWURM_ATTACK_CAPABILITY,
    WOODWURM_ATTACK_CHOICE_HANDLER_ID,
    WOODWURM_ATTACK_OP,
    WOODWURM_ATTACK_TEMPLATE_ID,
    WOODWURM_BACKUP_CAPABILITY,
    WOODWURM_BACKUP_OP,
    WOODWURM_BACKUP_TEMPLATE_ID,
    WoodwurmAttackCommitIntent,
    WoodwurmBackupIntent,
    bind_p2_b3_21_effect,
)
from quorune.semantic_runtime.stack_effect_binding import _bind_original_occurrence_result

PINNED_DB = Path(
    os.environ.get(
        "MTG_CARD_DB",
        r"F:\NullPriority-development\Format-Readiness-20261215\candidate287\catalog\cards.sqlite3",
    )
)


def _db() -> CardDatabase:
    return CardDatabase(PINNED_DB)


def _make_engine(db: CardDatabase) -> CommanderEngine:
    entries_a = [DeckEntry("Forest", 99, "main")]
    entries_b = [DeckEntry("Plains", 99, "main")]
    deck_a = DeckDefinition(
        name="DeckA",
        entries=entries_a,
        commanders=[DeckEntry("Emergent Woodwurm", 1, "commander")],
    )
    deck_b = DeckDefinition(
        name="DeckB",
        entries=entries_b,
        commanders=[DeckEntry("Forest", 1, "commander")],
    )
    return CommanderEngine.create(db, [deck_a, deck_b], seed=81)


def _put_card_on_battlefield(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    card_name: str,
    ref: str,
) -> CardInstance:
    record = db.lookup(card_name)
    inst = CardInstance(
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="battlefield",
    )
    engine.state.cards[inst.object_id] = inst
    player = engine.state.players[seat]
    if inst.object_id not in player.battlefield:
        player.battlefield.append(inst.object_id)
    return inst


def _put_card_in_library_top(
    engine: CommanderEngine,
    db: CardDatabase,
    seat: str,
    card_name: str,
    ref: str,
) -> CardInstance:
    record = db.lookup(card_name)
    inst = CardInstance(
        ref=ref,
        oracle_id=record.oracle_id,
        printed_name=record.name,
        owner=seat,
        controller=seat,
        zone="library",
    )
    engine.state.cards[inst.object_id] = inst
    engine.state.players[seat].library.append(inst.object_id)
    return inst


# ---------------------------------------------------------------------------
# Wire spec & compiler tests
# ---------------------------------------------------------------------------


def test_wire_spec_loads_and_matches_real_db_p2_sb_81() -> None:
    db = _db()
    woodwurm = db.lookup(EMERGENT_WOODWURM_NAME)
    excise = db.lookup(EXCISE_THE_IMPERFECT_NAME)
    assert woodwurm.oracle_id == EMERGENT_WOODWURM_ORACLE_ID
    assert excise.oracle_id == EXCISE_THE_IMPERFECT_ORACLE_ID

    handlers = load_p2_wire_spec_handlers()
    all_faces = set().union(*(h.face_names for h in handlers))
    assert EMERGENT_WOODWURM_NAME in all_faces
    assert EXCISE_THE_IMPERFECT_NAME in all_faces

    for intent_cls in P2_B3_21_INTENT_TYPES:
        assert intent_cls in CREATION_INTENT_TYPES


def test_compile_emergent_woodwurm_nodes_p2_sb_81() -> None:
    db = _db()
    ir = compile_oracle_card(db.lookup(EMERGENT_WOODWURM_NAME))
    assert len(ir.faces) == 1
    face = ir.faces[0]
    assert len(face.nodes) == 2

    backup_node, attack_node = face.nodes
    assert backup_node.kind == "triggered_ability"
    assert backup_node.event == "permanent.enter"
    assert backup_node.template_id == WOODWURM_BACKUP_TEMPLATE_ID
    assert backup_node.effects[0]["op"] == WOODWURM_BACKUP_OP
    assert WOODWURM_BACKUP_CAPABILITY in backup_node.capability_dependencies

    assert attack_node.kind == "triggered_ability"
    assert attack_node.event == "creature.attacks"
    assert attack_node.template_id == WOODWURM_ATTACK_TEMPLATE_ID
    assert attack_node.effects[0]["op"] == WOODWURM_ATTACK_OP
    assert WOODWURM_ATTACK_CAPABILITY in attack_node.capability_dependencies


def test_compile_excise_the_imperfect_node_p2_sb_81() -> None:
    db = _db()
    ir = compile_oracle_card(db.lookup(EXCISE_THE_IMPERFECT_NAME))
    assert len(ir.faces) == 1
    face = ir.faces[0]
    assert len(face.nodes) == 1

    node = face.nodes[0]
    assert node.kind == "spell_ability"
    assert node.event == "resolve"
    assert node.template_id == "p2-b3-21-excise-the-imperfect-v1"
    assert node.effects[0]["op"] == EXCISE_OP
    assert EXCISE_CAPABILITY in node.capability_dependencies
    assert node.target_schema is not None
    assert node.target_schema.get("exclude_types") == ("land",) or node.target_schema.get("exclude_types") == ["land"]


def test_choice_registry_contains_woodwurm_handler_p2_sb_81() -> None:
    registry = default_semantic_choice_registry()
    desc = registry.describe(WOODWURM_ATTACK_OP)
    assert desc is not None
    assert desc["handler_id"] == WOODWURM_ATTACK_CHOICE_HANDLER_ID
    assert desc["operation"] == WOODWURM_ATTACK_OP


# ---------------------------------------------------------------------------
# Emergent Woodwurm runtime tests
# ---------------------------------------------------------------------------


def test_woodwurm_backup_self_places_counters_without_grant_p2_sb_81() -> None:
    db = _db()
    engine = _make_engine(db)
    seats = list(engine.state.players)
    p1 = seats[0]

    wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-1")
    item = StackItem(
        ref="stack-backup-self",
        stack_id="stack-backup-self",
        label="Emergent Woodwurm Backup 3",
        controller=p1,
        targets=(wurm.ref,),
        source_object_id=wurm.object_id,
    )
    intent = bind_p2_b3_21_effect(engine, item, {"op": WOODWURM_BACKUP_OP, "amount": 3})
    assert isinstance(intent, WoodwurmBackupIntent)
    result = execute_creation_intent(engine, intent)
    assert result["counters_placed"] == 3
    assert result["granted"] is False
    assert wurm.counters.get("+1/+1") == 3


def test_woodwurm_backup_other_creature_places_counters_and_grants_p2_sb_81() -> None:
    db = _db()
    engine = _make_engine(db)
    seats = list(engine.state.players)
    p1 = seats[0]

    wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-1")
    bear = _put_card_on_battlefield(engine, db, p1, "Grizzly Bears", "bear-1")
    fake_attack_key = "emergent-woodwurm:front:n2"
    engine.semantics[fake_attack_key] = SimpleNamespace(
        template_id=WOODWURM_ATTACK_TEMPLATE_ID,
        event="creature.attacks",
    )

    item = StackItem(
        ref="stack-backup-other",
        stack_id="stack-backup-other",
        label="Emergent Woodwurm Backup 3",
        controller=p1,
        targets=(bear.ref,),
        source_object_id=wurm.object_id,
    )
    intent = bind_p2_b3_21_effect(engine, item, {"op": WOODWURM_BACKUP_OP, "amount": 3})
    assert isinstance(intent, WoodwurmBackupIntent)
    result = execute_creation_intent(engine, intent)
    assert result["counters_placed"] == 3
    assert result["granted"] is True
    assert bear.counters.get("+1/+1") == 3
    assert wurm.counters.get("+1/+1", 0) == 0


def test_woodwurm_attack_choice_and_commit_puts_permanent_and_bottoms_rest_p2_sb_81() -> None:
    db = _db()
    engine = _make_engine(db)
    seats = list(engine.state.players)
    p1 = seats[0]

    wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-atk")
    # Put 4 cards on top of library (end of list = top).
    # Top 4 should be: Grizzly Bears (mv 2, eligible), Lightning Bolt (instant, NOT eligible),
    # Forest (land permanent, mv 0, eligible), Emergent Woodwurm (mv 7, NOT eligible since X=4).
    c_wurm = _put_card_in_library_top(engine, db, p1, EMERGENT_WOODWURM_NAME, "lib-wurm")
    c_forest = _put_card_in_library_top(engine, db, p1, "Forest", "lib-forest")
    c_bolt = _put_card_in_library_top(engine, db, p1, "Lightning Bolt", "lib-bolt")
    c_bear = _put_card_in_library_top(engine, db, p1, "Grizzly Bears", "lib-bear")

    item = StackItem(
        ref="stack-atk-1",
        stack_id="stack-atk-1",
        label="Emergent Woodwurm attack trigger",
        controller=p1,
        source_object_id=wurm.object_id,
    )
    bound_item, effect = _bind_original_occurrence_result(engine, item, {"op": WOODWURM_ATTACK_OP})
    assert bound_item is item
    assert effect["max_mana_value"] == 4
    assert set(effect["looked_refs"]) == {c_bear.ref, c_bolt.ref, c_forest.ref, c_wurm.ref}
    assert set(effect["eligible_refs"]) == {c_bear.ref, c_forest.ref}

    handler = WoodwurmAttackChoiceHandler()
    ctx = SimpleNamespace(
        actor=p1,
        stack_controller=p1,
        query=SimpleNamespace(active_seats=tuple(seats)),
    )
    prep = handler.prepare(effect, ctx)
    assert prep.request is not None
    assert isinstance(prep.request.choice, ObjectChoice)
    assert prep.request.choice.visibility == "actor_private"
    assert prep.request.choice.minimum == 0
    assert prep.request.choice.maximum == 1

    continuation = SimpleNamespace(effect=prep.continuation_effect)
    completion = handler.complete(continuation, {"chosen_refs": [c_bear.ref]}, ctx)
    assert len(completion.intents) == 1
    commit = completion.intents[0]
    assert isinstance(commit, WoodwurmAttackCommitIntent)

    res = execute_creation_intent(engine, commit)
    assert res["put_onto_battlefield"] == c_bear.ref
    assert res["bottomed_count"] == 3
    assert c_bear.zone == "battlefield"
    assert c_bear.controller == p1

    # Remaining 3 looked cards are at index 0..2 (bottom of library).
    bottom_three = set(engine.state.players[p1].library[:3])
    assert bottom_three == {c_bolt.object_id, c_forest.object_id, c_wurm.object_id}


def test_woodwurm_attack_decline_bottoms_all_looked_cards_p2_sb_81() -> None:
    db = _db()
    engine = _make_engine(db)
    seats = list(engine.state.players)
    p1 = seats[0]

    wurm = _put_card_on_battlefield(engine, db, p1, EMERGENT_WOODWURM_NAME, "wurm-atk-2")
    c_bear = _put_card_in_library_top(engine, db, p1, "Grizzly Bears", "lib-bear-2")
    c_forest = _put_card_in_library_top(engine, db, p1, "Forest", "lib-forest-2")

    item = StackItem(
        ref="stack-atk-2",
        stack_id="stack-atk-2",
        label="Emergent Woodwurm attack trigger",
        controller=p1,
        source_object_id=wurm.object_id,
    )
    effect = bind_p2_b3_21_effect(engine, item, {"op": WOODWURM_ATTACK_OP})
    handler = WoodwurmAttackChoiceHandler()
    ctx = SimpleNamespace(
        actor=p1,
        stack_controller=p1,
        query=SimpleNamespace(active_seats=tuple(seats)),
    )
    prep = handler.prepare(effect, ctx)
    completion = handler.complete(SimpleNamespace(effect=prep.continuation_effect), {"chosen_refs": []}, ctx)
    res = execute_creation_intent(engine, completion.intents[0])
    assert res["put_onto_battlefield"] is None
    assert c_bear.zone == "library"
    assert c_forest.zone == "library"
    assert res["bottomed_count"] == 4


# ---------------------------------------------------------------------------
# Excise the Imperfect runtime tests
# ---------------------------------------------------------------------------


def test_excise_the_imperfect_exiles_and_opponent_incubates_mv_p2_sb_81() -> None:
    db = _db()
    engine = _make_engine(db)
    seats = list(engine.state.players)
    p1, p2 = seats[0], seats[1]

    # Put a mana-value 4 creature under p2's control.
    target = _put_card_on_battlefield(engine, db, p2, "Hill Giant", "p2-giant")
    item = StackItem(
        ref="stack-excise-1",
        stack_id="stack-excise-1",
        label=EXCISE_THE_IMPERFECT_NAME,
        controller=p1,
        targets=(target.ref,),
    )
    bound_item, intent = _bind_original_occurrence_result(engine, item, {"op": EXCISE_OP})
    assert bound_item is item
    assert isinstance(intent, ExciseTheImperfectIntent)

    res = execute_creation_intent(engine, intent)
    assert res["exiled"] == target.ref
    assert res["incubate_controller"] == p2
    assert res["incubated"] == 4
    assert target.zone == "exile"
    assert len(res["tokens"]) == 1

    token_ref = res["tokens"][0]
    token = next(c for c in engine.state.cards.values() if c.ref == token_ref)
    assert token.controller == p2
    assert token.zone == "battlefield"
    assert token.counters.get("+1/+1") == 4


def test_excise_the_imperfect_skips_land_target_p2_sb_81() -> None:
    db = _db()
    engine = _make_engine(db)
    seats = list(engine.state.players)
    p1, p2 = seats[0], seats[1]

    land = _put_card_on_battlefield(engine, db, p2, "Plains", "p2-plains")
    item = StackItem(
        ref="stack-excise-land",
        stack_id="stack-excise-land",
        label=EXCISE_THE_IMPERFECT_NAME,
        controller=p1,
        targets=(land.ref,),
    )
    intent = bind_p2_b3_21_effect(engine, item, {"op": EXCISE_OP})
    res = execute_creation_intent(engine, intent)
    assert res["exiled"] is None
    assert res["skipped"] == "target_not_nonland_permanent"
    assert land.zone == "battlefield"
