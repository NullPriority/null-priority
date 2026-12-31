"""Source-spanned fixed exile and distributed-copy ingress."""
from ..native_rules import native
native_exile_distributed_copy_body = native.native_exile_distributed_copy_body
from ..rules.exile_distributed_copy import MECHANIC, exile_effect, target_schema


def exile_distributed_copy_template(text):
    if not native_exile_distributed_copy_body(' '.join(text.split())):
        return None
    return ('target-exile-distributed-copies-v1', (exile_effect(),), target_schema(),
            ('exile', 'cr-115-targets', MECHANIC))
