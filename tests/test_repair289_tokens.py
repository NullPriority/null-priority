from copy import deepcopy
import unittest

from tests import test_creature_token_definition_replacement as fixture
from quorune.errors import GameRuleError
from quorune.token_creation import preview_token_creation, token_copy_snapshot


class TokenCallerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        case = fixture.CreatureTokenDefinitionReplacementTests
        case.setUpClass()
        cls.addClassCleanup(case.temporary.cleanup)
        cls.addClassCleanup(case.db.close)
        cls.host = case()

    def test_live_alias_and_retained_model(self):
        engine = self.host.session(28911112).engine
        card = self.host.add(engine, "Orzhov Enforcer")
        snapshot = token_copy_snapshot(engine, card)
        card.phased_out = True
        before = deepcopy(engine.state.to_dict())
        for alias in (card.ref, " orzhov enforcer ", "absent model"):
            self.assertFalse(preview_token_creation(
                engine, "B", name="", quantity=1, attacking_groups=(), copy_of=alias,
            ).specs)
            self.assertEqual([], engine.create_token("B", name="", copy_of=alias))
        self.assertEqual(before, engine.state.to_dict())
        ref, = engine.create_token("B", name="", copy_of=card.ref, copy_snapshot=snapshot)
        self.assertFalse(engine._resolve_object("B", ref).phased_out)
        card.phased_out = False
        with self.assertRaisesRegex(GameRuleError, "Ambiguous"):
            engine.create_token("B", name="", copy_of="Orzhov Enforcer")

    def test_definition_sees_modified_copy(self):
        game, source, _ = self.host.scene_with_replacement(28911105)
        engine = game.engine
        creature = self.host.add(engine, "Orzhov Enforcer")
        for model, line, expected in (
            (creature, "Artifact", "Artifact"),
            (source, "Creature", "Token Creature — Angel"),
        ):
            ref, = engine.create_token(
                "A", name="", copy_of=model.ref, characteristics={"type_line": line},
            )
            token = engine._resolve_object("A", ref)
            self.assertEqual(expected, engine._copyable_characteristics(token)["type_line"])
