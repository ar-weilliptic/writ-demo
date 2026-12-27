"""Make-believe identities for the local stub. Never used in live mode."""
import hashlib, secrets
from coincurve import PrivateKey


def new_principal(name):
    """What the Weilliptic console would create: an identity, an auth key and a wallet."""
    wallet, auth = PrivateKey(), PrivateKey()
    address = "00000001" + hashlib.sha256(wallet.public_key.format(compressed=False)).hexdigest()
    return {"identity": f"weil_stub_{name}", "auth_public": auth.public_key.format().hex(), "token": secrets.token_hex(16),
            "secret": wallet.to_hex(), "public": wallet.public_key.format().hex(), "address": address}, auth.to_hex()
