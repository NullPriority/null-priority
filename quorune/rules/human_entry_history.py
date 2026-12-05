"""Declare the closed query for a controlled Human entering this turn."""
from ..public_history_query_model import (
    OTHER_HUMAN_ENTRY_CAPABILITY as CAPABILITY,
    OTHER_HUMAN_ENTRY_QUERY_VERSION as QUERY_VERSION,
    PublicHistoryQuerySpec,
)

def query():
    return PublicHistoryQuerySpec('permanent_entered',relation='controller',creature_subtype='human',
                                  exclude_source=True,schema_version=QUERY_VERSION)
