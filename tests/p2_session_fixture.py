"""Shared opening and explicitly scoped trust setup for the P2 engine tests."""

from engine_advance_support import keep_all_mulligans_loop, pass_until_seat_main_loop


def trust_program_keys(engine, target_keys):
    """Keep the fixture's key set live and delegate every other program check."""
    orig_trusted = engine.semantic_program_is_current_trusted

    def _is_trusted(program):
        if program is not None and program.key in target_keys:
            return True
        return orig_trusted(program)

    engine.semantic_program_is_current_trusted = _is_trusted


def finish_declared_mulligans(session):
    """Keep at most sixteen pending declarations, stopping at any other choice."""
    keep_all_mulligans_loop(session)


def advance_to_a_precombat_main(engine, session):
    """Pass at most twenty-four issued priority actions toward A's main phase."""
    pass_until_seat_main_loop(session, engine=engine)
