"""Deterministic identifiers for the optional CARE 3.1 demo dataset."""

import hashlib
from uuid import UUID


def stable_id(model, key):
    digest = hashlib.sha256(
        f"ohcn-care31-demo-v1/{model.lower()}/{key}".encode()
    ).digest()
    # Care read specs validate UUID4. Set variant and version while retaining stable bytes.
    return UUID(bytes=digest[:16], version=4)
