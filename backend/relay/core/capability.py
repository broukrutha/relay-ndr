"""The private link to one customer chat. Possession of the link is the login."""

from __future__ import annotations

from relay.core.crypto import Vault


def chat_key(vault: Vault, conversation_id: str) -> str:
    return vault.fingerprint("customer-view:" + conversation_id)


def chat_path(vault: Vault, conversation_id: str) -> str:
    """The key sits behind "#", so it never reaches a server log or a referrer."""
    return f"/chat#{conversation_id}.{chat_key(vault, conversation_id)}"
