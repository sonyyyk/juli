"""Errors raised by the memory layer."""


class MemoryModelError(Exception):
    """Base class for memory layer errors (not named MemoryError: that is a builtin)."""


class NotFound(MemoryModelError):
    """A referenced memory record does not exist."""


class InvalidTransition(MemoryModelError):
    """The requested status change is not an allowed transition."""


class ActorNotAllowed(MemoryModelError):
    """The actor is not permitted to make this change (invariant 3, section 9 C8)."""


class InvariantViolation(MemoryModelError):
    """The change would break an invariant from section 3 of the specification."""


class InconsistentLink(InvariantViolation):
    """An evidence link contradicts the stored tool result (the M5 consistency guard).

    Only the user may still create it, with ``override`` and a reason."""


class ProposalDecided(InvalidTransition):
    """The proposal is no longer pending: it was already accepted, rejected or expired."""
