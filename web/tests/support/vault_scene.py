"""Native chapter-II checkpoint with ordinary compiler admission and pilot permissions."""

from unittest import TestCase

from common import resolve_pinned_card_db
from inherited_composition_fixture import InheritedNativeFixture
from quorune.carddb import CardDatabase
from quorune.deck import DeckDefinition, DeckEntry
from quorune.rules.capabilities import load_default_capability_registry
from quorune.saga_progression import dispatch_saga_chapters
from quorune.semantic_runtime.tokens_counters_04_runtime import is_vault11_secret_vote_decision
from quorune.trigger_processing import enqueue_trigger_batch


class _ChapterScene(InheritedNativeFixture, TestCase):
    """Reuse the common native session fixture, without any card-specific trust overrides."""


def build_vault_scene(stack):
    scene = _ChapterScene()
    scene.db = CardDatabase(resolve_pinned_card_db())
    stack.callback(scene.db.close)
    scene.registry = load_default_capability_registry()
    scene.deck = DeckDefinition(
        "Secret creature vote",
        [DeckEntry("Isamaru, Hound of Konda", 1, "commander"), DeckEntry("Plains", 40)],
        ["Isamaru, Hound of Konda"],
    )
    game = scene.session(1105)
    engine = game.engine
    for seat in "BCD":
        scene.add(engine, "Grizzly Bears", seat=seat, ref=f"{seat}91")
    saga = scene.add(engine, "Vault 11: Voter's Dilemma")
    scene.assert_closed(game, saga)
    saga.counters["lore"] = 2
    triggers = []
    dispatch_saga_chapters(engine, saga, previous_lore=1, trigger_batch=triggers)
    enqueue_trigger_batch(engine, triggers)
    engine._grant_priority("A")
    engine.pump()
    scene.checkpoint(game)
    scene.resolve(game)
    if not game.state.pending_decision or not is_vault11_secret_vote_decision(game.state.pending_decision):
        raise ValueError("Chapter II did not issue a secret creature vote")
    return game
