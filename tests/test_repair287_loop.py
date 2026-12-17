import test_closure273_consent as consent
from quorune.record import authoritative_state_hash


class OutputTests(consent.LocalConsentTests):
    test_private_ordered_shortening = None
    test_refusal_stale_ticket_and_unanimity = None

    async def send(self, seat, op, **fields):
        return await self.actor.loop_shortcut("pilot:" + seat, {"pass_review": op, **fields})

    async def test_change_output_at_agreed_stop(self):
        game = self.game
        source = self.fixture.add(game.engine, "Manalith", seat="B")
        self.fixture.prepare(game)
        self.fixture.checkpoint(game)
        mode = next(a for a in game.engine._activated_abilities(source) if a.mana_ability)
        tap = dict(seat="B", source=source.ref, ability=mode.ability_id, color="G", amount=1)
        before = authoritative_state_hash(game.state)
        revision = game.state.revision
        with self.assertRaises(ValueError):
            await self.send("A", "offer", revision=revision, parts=["A", dict(tap, color="C")])
        parts = ["A", tap]
        await self.send("A", "offer", revision=revision, parts=[dict(count=1, body=parts)])
        prompt = await self.send("B", "poll")
        self.assertEqual(parts, prompt["prefix"])
        key = prompt["review"]
        await self.send("B", "vote", review=key, prefix=parts, stop=1)
        await self.send("C", "vote", review=key, prefix=["A"])
        self.assertIsNone(await self.send("B", "poll"))
        await self.send("D", "vote", review=key, prefix=["A"])
        self.assertTrue((await self.send("B", "poll"))["replacement"])
        action = "activate:{source}:{ability}".format(**tap)
        for choice in ({"mana_choice": "g"}, {"mana_output": {"G": 1, "U": 0}}):
            with self.assertRaises(ValueError):
                await self.send("B", "replace", review=key, response=dict(action_id=action, choices=choice))
        self.assertEqual(before, authoritative_state_hash(game.state))
        self.writer.save.assert_not_called()
        await self.send("B", "replace", review=key, response=dict(action_id=action, mana_output={"U": 1}))
        self.assertTrue(game.state.cards[source.object_id].tapped)
        self.writer.save.assert_called_once()
