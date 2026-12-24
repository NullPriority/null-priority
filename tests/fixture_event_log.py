"""Small event-log protocols used by explicitly named test doubles.

Each protocol keeps its original context fields and coercion rules. The model
event type is resolved at the original call point through the caller's getter.
"""


def append_fallback_state_event(self, actor, code, summary, details, get_event_type):
    self.state.events.append(
        get_event_type()(
            event_id=len(self.state.events) + 1,
            revision=int(getattr(self.state, "revision", 0) or 0),
            turn_sequence=int(getattr(self.state, "turn_sequence", 0) or 0),
            active_player=str(getattr(self.state, "active_player", actor) or actor),
            phase="main1",
            step="main1",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def append_current_state_event(self, actor, code, summary, details, get_event_type):
    self.state.events.append(
        get_event_type()(
            event_id=len(self.state.events) + 1,
            revision=0,
            turn_sequence=self.state.turn_sequence,
            active_player=self.state.active_player,
            phase=self.state.phase,
            step=self.state.step,
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def append_numbered_main_phase_event(self, actor, code, summary, details, get_event_type):
    event_id = len(self.state.events) + 1
    self.state.events.append(
        get_event_type()(
            event_id=event_id,
            revision=event_id,
            turn_sequence=self.state.turn_sequence,
            active_player="p1",
            phase="main1",
            step="main",
            actor=actor,
            code=code,
            summary=summary,
            details=dict(details),
        )
    )


def append_mapping_fixture_event(self, actor, code, summary, details):
    self.events.append(
        {
            "actor": actor,
            "code": code,
            "summary": summary,
            "details": dict(details or {}),
        }
    )
