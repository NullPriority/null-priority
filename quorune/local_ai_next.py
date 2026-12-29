"""Navigator. All branches start at a legitimate seat projection and end in one offered move."""
from __future__ import annotations

from time import perf_counter

from .local_ai import Budget, LocalPilot
from .local_ai_features import ForecastHistory
from .local_ai_next_combat import improve
from .local_ai_lines import SequenceSearch
from .local_ai_resources import remember_designation, selection_grant
from .local_ai_strategy import remember_selection
from .local_ai_turn import Evaluation


class NextPilot(LocalPilot):
    """Retain the Strategist form handlers, retry memory and priority machinery."""

    implementation_id = "local-navigator-v21"

    def __init__(self, *, cancelled=lambda: False, milliseconds=150, max_expansions=4096,
                 beam_width=12, use_model=True, look_ahead=True, native=True):
        scorer = Evaluation(use_model=use_model, width=beam_width)
        super().__init__(difficulty=4, scorer=scorer, planner=SequenceSearch(scorer, look_ahead=look_ahead, native=native),
                         cancelled=cancelled, milliseconds=milliseconds,
                         max_expansions=max_expansions, beam_width=beam_width)
        self.history = ForecastHistory()

    def decide(self, observation, decision, memory):
        start = perf_counter()
        self.scorer.reset()
        self.planner.reset()
        allowance = self.max_expansions
        extra = 0 if observation.get("retry") else max(0, allowance // 8)
        self.scorer.refine = Budget(self.milliseconds, extra, self.cancelled, False)
        self.scorer.history = self.history
        try:
            self.max_expansions = allowance - extra
            reply = super().decide(observation, selection_grant(decision), memory)
            self.max_expansions = allowance
            stats = self.last_metrics
            stats["refinements"] = self.scorer.refine.expansions
            stats["expansions"] += stats["refinements"]
            stats["refinement_pruned"] = self.scorer.refine.exhausted
            board = self.scorer.board
            # Blocking changes the value of an activation even if its menu
            # remains identical. Pass exactly once and inspect the new grant.
            if (reply.choices.get("yield") == "until_public_change"
                    and board.turn.get("step") == "declare_attackers" and board.combat.get("atk")
                    and any(a.get("action") == "activate" and not a.get("mana_ability")
                            for a in decision["legal_actions"])):
                reply.choices = {}
            if not reply.automatic_fallback and board.kind in ("combat.attackers", "combat.blockers"):
                self._combat(board, decision, reply, start)
            if self.cancelled():
                raise InterruptedError("Seat control changed")
            if observation.get("principal") == f"pilot:{board.seat}":
                if self.scorer.finish and self.scorer.finish[0] == reply.action_id and not reply.automatic_fallback:
                    self.history.finish = self.scorer.finish[1]
                elif not board.stack or observation.get("retry"):
                    self.history.finish = None
                remember_selection(self.history, board, reply)
                remember_designation(self.history, board, reply)
                if self.planner.pending and not reply.automatic_fallback:
                    engine, partner = self.planner.pending
                    self.history.sequence = (engine, partner, self.history.turn + len(board.players))
            stats["continuations"] = self.planner.examined
            if hasattr(board, "_goals"):
                stats["stance"] = board._goals.stance
            stats.update(difficulty=5, plans=self.planner.visited, forecasts=self.scorer.simulated,
                         alternatives=self.scorer.branches, native_nodes=self.planner.native_nodes,
                         native_ms=self.planner.native_ms, native_pruned=self.planner.native_pruned,
                         native_skipped=self.planner.native_skipped, mana_previews=self.planner.mana_previews,
                         learned=self.scorer.use_model, latency_ms=(perf_counter() - start) * 1000)
            return reply
        finally:
            self.max_expansions = allowance
            self.scorer.reset()

    def _combat(self, board, decision, reply, start):
        name = "attackers" if board.kind == "combat.attackers" else "blocks"
        offer = next(a for a in decision["legal_actions"] if a["id"] == reply.action_id)
        form = offer.get("form") or {}
        fields = form.get("fields", ())
        if (set(reply.choices) != {name} or form.get("variants") or len(fields) != 1
                or fields[0].get("name") != name or fields[0].get("control") != "assignment_map"):
            return
        remaining = self.max_expansions - self.last_metrics["expansions"]
        ms = self.milliseconds - (perf_counter() - start) * 1000
        if ms <= 0 or remaining <= 0:
            return
        budget = Budget(ms, min(remaining, 2048), self.cancelled, False)
        initial = reply.choices[name]
        plan = improve(board, fields[0], initial, budget, self.scorer.threats)
        self.last_metrics["expansions"] += budget.expansions
        self.last_metrics["planned"] += budget.expansions
        self.last_metrics.update(combat_nodes=budget.expansions, combat_pruned=budget.exhausted,
                                 damage_previews=getattr(board, "damage_previews", 0))
        if plan != initial:
            reply.choices = {name: plan}
            reply.reason = ("Compare blocks and the return attack" if name == "attackers"
                            else "Limit damage while protecting useful blockers")
            self.last_metrics["reason"] = reply.reason
