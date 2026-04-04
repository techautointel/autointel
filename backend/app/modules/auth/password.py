"""Password hashing for the auth foundation (REQ-15).

Exposes ``get_password_hasher()`` which returns a ``PasswordHasher`` instance
wrapping a ``pwdlib.PasswordHash`` configured with a single bcrypt backend. The
bcrypt cost factor is sourced from ``settings.AUTH_BCRYPT_ROUNDS`` (default
``12``, override via the ``AUTH_BCRYPT_ROUNDS`` env var).

Design note — passlib vs. pwdlib
--------------------------------
``docs/specs/auth-foundation/tasks.md`` T06 describes the implementation in
terms of ``passlib.context.CryptContext``. The current fastapi-users release
(15.x) has dropped passlib in favor of `pwdlib`_, and the project does not
depend on passlib. Per ``spec.md`` §Constraints ("Scope discipline: If the
fastapi-users 13.x API deviates from what is described here ... the
implementer defers to the library's current API; ... observable acceptance
criteria ... remain authoritative."), this module builds on pwdlib and
preserves the observable surface that the acceptance criteria in T06 assert
against (``.schemes() == ("bcrypt",)`` + ``.default_rounds``).

.. _pwdlib: https://frankie567.github.io/pwdlib/
"""

from __future__ import annotations

from dataclasses import dataclass

from pwdlib import PasswordHash
from pwdlib.hashers.bcrypt import BcryptHasher

from app.core.config import settings


@dataclass(frozen=True, slots=True)
class PasswordHasher:
    """Thin facade over ``pwdlib.PasswordHash`` exposing the observable
    surface specified by auth-foundation T06 / REQ-15.

    Callers should treat this as the auth module's canonical password
    primitive. For fastapi-users wiring (T07), pass the underlying
    ``password_hash`` to ``fastapi_users.password.PasswordHelper``.
    """

    #: The wrapped pwdlib ``PasswordHash`` — handy for fastapi-users wiring.
    password_hash: PasswordHash
    #: The effective bcrypt cost factor resolved at construction time.
    default_rounds: int

    def schemes(self) -> tuple[str, ...]:
        """Return the tuple of configured password schemes.

        Mirrors the ``passlib.context.CryptContext.schemes()`` API that T06's
        acceptance criteria are written against.
        """
        return tuple(
            hasher.__class__.__name__.replace("Hasher", "").lower()
            for hasher in self.password_hash.hashers
        )

    def hash(self, password: str) -> str:
        """Return a bcrypt hash of ``password`` (60-character string)."""
        return self.password_hash.hash(password)

    def verify(self, password: str, hashed: str) -> bool:
        """Return whether ``password`` matches the previously-hashed value."""
        verified, _ = self.password_hash.verify_and_update(password, hashed)
        return verified


def get_password_hasher() -> PasswordHasher:
    """Build a ``PasswordHasher`` with bcrypt at ``AUTH_BCRYPT_ROUNDS`` cost.

    Resolved at call time so env overrides apply to each invocation — tests
    exercise this by monkeypatching ``AUTH_BCRYPT_ROUNDS`` and re-importing.
    """
    rounds = int(settings.AUTH_BCRYPT_ROUNDS)
    bcrypt_hasher = BcryptHasher(rounds=rounds)
    return PasswordHasher(
        password_hash=PasswordHash((bcrypt_hasher,)),
        default_rounds=rounds,
    )
