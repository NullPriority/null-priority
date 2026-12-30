"""Local, CPU-only Commander pilot for projected v1 action forms."""
from __future__ import annotations

from random import Random
from time import perf_counter

from .local_ai_choices import complete
from .local_ai_features import enrich_observation
from .local_ai_observation import SeatHistory
from .local_ai_planning import TurnPlanner, strategic_score
from .local_ai_scoring import Candidate, Scorer, UtilityScorer, activation_key
from .pilot import PilotResponse
from .util import stable_json_sha256

__all__ = ["LocalPilot", "enrich_observation"]


class NoLegalResponse(RuntimeError):
    """The caller must pause rather than infer an unadvertised action."""


class Budget:
    def __init__(self, milliseconds, limit, cancelled, retry):
        self.deadline = perf_counter() + milliseconds / 1000
        self.limit = limit
        self.cancelled = cancelled
        self.retry = retry
        self.expansions = 0
        self.exhausted = False

    def expand(self):
        if self.cancelled():
            raise InterruptedError("Seat control changed")
        if self.expansions >= self.limit or perf_counter() >= self.deadline:
            self.exhausted = True
            return False
        self.expansions += 1
        return True


def _attempt_key(board, candidate):
    """Identify a rejected optional answer, without retaining secret packets or a capability."""
    if board.kind != "priority" or candidate.kind not in ("cast", "activate"):
        return None
    return stable_json_sha256([
        board.seat, candidate.action["id"], candidate.choices,
        sorted(board.mana_sources), board.me.get("mana", {}), board.me.get("life"),
        candidate.action.get("cost_options", ()), candidate.action.get("cost_summary"),
    ])


class LocalPilot:
    """One instance per game and principal. Decide once, then observe again."""
    provider_id = "local-ai"
    implementation_id = "local-utility-v1"

    def __init__(self, *, difficulty=None, enhanced=None, scorer: Scorer | None = None, random_seed=None,
                 cancelled=lambda: False, milliseconds=150, max_expansions=4096, beam_width=12, planner=None):
        if difficulty is not None and enhanced is not None:
            raise ValueError("Choose either a difficulty or the baseline comparison")
        if difficulty is None:
            difficulty = 4 if enhanced is None else 3 if enhanced else 2
        if type(difficulty) is not int or not 1 <= difficulty <= 4:
            raise ValueError("Local AI difficulty must be an integer from 1 to 4")
        if type(beam_width) is not int or not 1 <= beam_width <= 64:
            raise ValueError("Planning width must be between 1 and 64")
        self.beam_width = beam_width
        self.difficulty = difficulty
        self.history = SeatHistory()
        self.enhanced = difficulty >= 3
        self.scorer = scorer or UtilityScorer()
        self.plan = random_seed is None and difficulty >= 3 and (scorer is None or planner is not None)
        self.planner = planner or TurnPlanner()
        self.random = Random(random_seed) if random_seed is not None else None
        self.cancelled = cancelled
        self.milliseconds = milliseconds
        self.max_expansions = max_expansions
        self.last_metrics = {}

    def decide(self, observation, decision, memory):
        retry = bool(observation.get("retry"))
        budget = Budget(self.milliseconds, self.max_expansions, self.cancelled, retry)
        if self.cancelled():
            raise InterruptedError("Seat control changed")
        board = self.history.read(observation, decision, self.enhanced)
        board.difficulty = self.difficulty
        if retry and self.history.last_offer:
            decision_id, key = self.history.last_offer
            if decision_id == decision.get("id"):
                self.history.rejected.add(key)
        self.history.last_offer = None
        if board.kind.startswith("arbiter.") or self.history.state.get("game", {}).get("over"):
            raise NoLegalResponse("Local AI cannot act for an arbiter or after game end")
        actions = [a for a in decision["legal_actions"] if a.get("action", a["id"]) not in
                   {"concede", "concede_self", "undo", "undo_mana", "mana_undo"}]
        # Reserve an advertised pass before allocating any work to optional plays.
        actions.sort(key=lambda a: {"pass": 0, "play_land": 1, "cast": 2}.get(a.get("action"), 3))
        best = None
        shortlist = []
        eligible = 0
        candidates = skipped = 0
        failure = "no playable offer"
        for action in actions:
            if action.get("action") != "pass" and not budget.expand():
                break
            effects = board.effects(action)
            try:
                choices = {} if action.get("action") == "pass" else complete(board, action, effects, budget)
            except ValueError as exc:
                skipped += 1
                failure = str(exc)
                continue
            candidate = Candidate(action, choices, effects)
            if self.history.rejected and _attempt_key(board, candidate) in self.history.rejected:
                skipped += 1
                continue
            score, reason = self.scorer.score(board, candidate)
            if self.plan and candidate.kind in {"cast", "activate"}:
                if board.difficulty == 4:
                    score, reason = strategic_score(board, candidate, score, reason)
                if candidate.kind == "cast" and score > 0:
                    eligible += 1
                    shortlist.append((score, candidate, reason))
                    shortlist.sort(key=lambda row: -row[0])
                    if len(shortlist) > self.beam_width:
                        shortlist.pop()
            if self.random is not None:
                score, reason = self.random.random(), "Sample a completed legal offer"
            candidates += 1
            if best is None or score > best[0]:
                best = score, candidate, reason
            if retry and candidate.kind == "pass":
                break
        if self.cancelled():
            raise InterruptedError("Seat control changed")
        if best is None:
            raise NoLegalResponse(f"{board.kind} {decision.get('id')}: {failure}")
        attempts = budget.expansions
        if self.plan and not retry and board.kind == "priority" and not budget.exhausted:
            best = self.planner.select(board, best, shortlist, budget)
        if self.cancelled():
            raise InterruptedError("Seat control changed")
        _, choice, reason = best
        if (key := _attempt_key(board, choice)) is not None:
            self.history.last_offer = decision.get("id"), key
        if choice.kind == "activate":
            self.history.activations[activation_key(choice.action)] += 1
        fallback = retry or budget.exhausted or bool(skipped and choice.kind == "pass")
        reply = choice.choices
        if (choice.kind == "pass" and not fallback and not board.stack
                and board.kind == "priority" and board.turn.get("active") != board.seat
                and observation.get("principal") == f"pilot:{board.seat}"
                and "until_public_change" in board.context.get("yield_modes", ())
                and all(a.get("action") in ("pass", "activate") for a in actions)):
            # Only after considering the current offers. The engine breaks
            # this yield on a changed action signature, draw, stack or board.
            reply = {"yield": "until_public_change"}
        self.last_metrics = dict(candidates=candidates, expansions=budget.expansions, skipped=skipped,
                                 fallback=fallback, reason=reason, budget_exhausted=budget.exhausted,
                                 difficulty=self.difficulty, planned=budget.expansions - attempts,
                                 pruned=eligible - len(shortlist), unexamined=len(actions) - candidates - skipped)
        plan = {"play_land": "DEVELOP_MANA", "attack": "PRESSURE_PLAYER", "block": "PROTECT_ENGINE",
                "keep": "MULLIGAN", "mulligan": "MULLIGAN", "pass": "HOLD_INTERACTION"}.get(choice.kind)
        return PilotResponse(action_id=choice.action["id"], choices=reply,
                             plan=plan or "DEVELOP_ENGINE", reason=reason, provider=self.provider_id,
                             model=self.implementation_id, automatic_fallback=fallback)
