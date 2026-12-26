"""Real Weilliptic agent identity: load it from Sentinel, then sign requests with it.

Uses weil-ai 0.1.2 as published. The private wallet key never reaches this process;
Sentinel signs on the agent's behalf (the SDK's default for agent identities).
"""
import asyncio, json
from weil_ai import build_auth_headers
from weil_wallet.client import WeilClient


class Identity:
    def __init__(self, identity: str, secret_key: str, sentinel_host: str):
        self.wallet = asyncio.run(WeilClient.get_agent_wallet(identity, secret_key, sentinel_host=sentinel_host))
        self._client = asyncio.run(WeilClient.from_identity(identity, secret_key, sentinel_host=sentinel_host))

    def sign(self, body: dict) -> dict:
        """Auth headers whose signature covers this exact body."""
        remote = lambda msg: asyncio.run(self._client.sign_message(json.loads(msg)))
        return build_auth_headers(self.wallet, signer=remote, body=body)
