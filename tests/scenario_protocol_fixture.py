"""Shared native scenario boundaries, without collecting a TestCase."""


def prepare_checkpoint(test_case, session, *closed_sources, **prepare_options):
    """Check the arranged sources, prepare priority, and freeze the replay start.

    Calls go through the original fixture instance so specialized preparation,
    readiness assertions, and checkpoint behavior keep their existing owners.
    The source order and keyword insertion order are retained by each caller.
    """
    for source in closed_sources:
        test_case.assert_closed(session, source)
    test_case.prepare(session, **prepare_options)
    test_case.checkpoint(session)


def accepted_action(test_case, bound_action, /, *args, **kwargs):
    """Run the already-bound action and retain the original result assertion."""
    result = bound_action(*args, **kwargs)
    test_case.assertTrue(result.ok, result.summary)
    return result


def rejected_action(test_case, bound_action, /, *args, **kwargs):
    """Run the already-bound action and retain the original result assertion."""
    result = bound_action(*args, **kwargs)
    test_case.assertFalse(result.ok, result.summary)
    return result


def accepted_action_without_message(test_case, bound_action, /, *args, **kwargs):
    """Run the already-bound action and retain the original result assertion."""
    result = bound_action(*args, **kwargs)
    test_case.assertTrue(result.ok)
    return result


def rejected_action_without_message(test_case, bound_action, /, *args, **kwargs):
    """Run the already-bound action and retain the original result assertion."""
    result = bound_action(*args, **kwargs)
    test_case.assertFalse(result.ok)
    return result
