"""Source-spanned fixed exile and distributed-copy ingress."""
from _quorune_rules_native import native_exile_distributed_copy_body
from ..rules.exile_distributed_copy import MECHANIC, exile_effect, target_schema


def exile_distributed_copy_template(text):
    if not native_exile_distributed_copy_body(' '.join(text.split())):
        return None
    return ('target-exile-distributed-copies-v1', (exile_effect(),), target_schema(),
            ('exile', 'cr-115-targets', MECHANIC))
