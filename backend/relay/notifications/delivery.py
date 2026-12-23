"""What can go wrong when a notification is handed to a provider."""

from __future__ import annotations


class DeliveryError(Exception):
    """Messages are short and never contain an address, a key or message text."""


class TryLater(DeliveryError):
    """Not delivered now; the same notification may be sent again."""


class Gone(DeliveryError):
    """This address no longer exists: stop using it."""


class Rejected(DeliveryError):
    """The provider refused this notification; sending it again will not help."""
