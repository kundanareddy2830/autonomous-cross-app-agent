"""Operation-bound commit witness. Pure verification, with no provider I/O."""

from dataclasses import dataclass, replace
from hashlib import sha256
import hmac
import json

from .provider import Fields, Observation


@dataclass(frozen=True)
class Witness:
    account: str
    target: str
    operation: str
    payload_sha256: str
    authentication: str


def _payload_digest(fields: Fields) -> str:
    return sha256(json.dumps(fields, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _tag(key: bytes, account: str, target: str, operation: str, payload: str) -> str:
    message = json.dumps(["ppae-witness-v1", account, target, operation, payload], separators=(",", ":"))
    return hmac.new(key, message.encode(), sha256).hexdigest()


def issue(key: bytes, account: str, target: str, operation: str, fields: Fields) -> Witness:
    payload = _payload_digest(fields)
    return Witness(account, target, operation, payload, _tag(key, account, target, operation, payload))


def bind_readback(key: bytes, observation: Observation, witness: Witness | None,
                  *, protected_atomic_snapshot: bool) -> Observation:
    """Accept only a coherent read from a qualified, restricted writer namespace."""
    if (not protected_atomic_snapshot or not observation.fresh or witness is None
            or not isinstance(witness.operation, str) or not isinstance(witness.authentication, str)
            or witness.account != observation.account_id or witness.target != observation.target
            or witness.payload_sha256 != _payload_digest(observation.fields)):
        return replace(observation, operation=None)
    expected = _tag(key, witness.account, witness.target, witness.operation, witness.payload_sha256)
    operation = witness.operation if hmac.compare_digest(witness.authentication.encode(), expected.encode()) else None
    return replace(observation, operation=operation)
