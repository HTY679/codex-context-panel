"""Lossless build-time representation of the fixed o200k_base mergeable ranks."""
import base64
import hashlib

SOURCE_SHA256 = '446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d'


def pack(raw: bytes) -> bytes:
    """Store the 256 single-byte tokens, then two references per additional token.

    A reference is a 24-bit rank. Group the low, middle and high bytes separately
    so ZIP can compress the many small ranks without any special runtime codec.
    """
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError('Unexpected o200k_base source')
    ranks = {}
    seed = bytearray()
    pairs = bytearray()
    for rank, line in enumerate(raw.splitlines()):
        encoded, number = line.split()
        token = base64.b64decode(encoded, validate=True)
        if int(number) != rank or token in ranks:
            raise ValueError('Unexpected token order')
        if rank < 256:
            if len(token) != 1:
                raise ValueError('Expected single-byte token')
            seed.extend(token)
        else:
            # Only the final byte string and rank matter. Favor smaller references
            # when several shorter-token concatenations produce the same bytes.
            choices = ((ranks[token[:i]], ranks[token[i:]]) for i in range(1, len(token))
                       if token[:i] in ranks and token[i:] in ranks)
            left, right = min(choices, key=sum)
            pairs.extend(left.to_bytes(3, 'little'))
            pairs.extend(right.to_bytes(3, 'little'))
        ranks[token] = rank
    return bytes(seed + pairs[0::3] + pairs[1::3] + pairs[2::3])
