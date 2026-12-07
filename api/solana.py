"""Solana side of the freeze: read a Memo transaction, and sign one with the server's fallback wallet.

The server never holds user keys. Its own wallet signs only the freeze Memo, for people without a wallet,
and every report produced that way says so.
"""
import base64
import json
import os
import time
from pathlib import Path

import httpx

MEMO_PROGRAM = "MemoSq4gqABAXKb96qnH8TysNcWxMyWCqXgDLGmfcHr"
RPC = {"devnet": "https://api.devnet.solana.com", "mainnet-beta": "https://api.mainnet-beta.solana.com"}


class Chain:
    def __init__(self, cluster: str | None = None, rpc_url: str | None = None, keypair_path: str | Path | None = None):
        self.cluster = cluster or os.environ.get("SOLANA_CLUSTER", "devnet")
        self.rpc_url = rpc_url or os.environ.get("SOLANA_RPC_URL") or RPC[self.cluster]
        self.keypair_path = Path(keypair_path or os.environ.get("SERVER_KEYPAIR", ".keys/server-signer.json"))
        if not keypair_path and os.environ.get("SERVER_KEYPAIR_JSON"):    # hosted: the keypair comes as a variable
            self.keypair_path = Path("/tmp/server-signer.json")
            self.keypair_path.write_text(os.environ["SERVER_KEYPAIR_JSON"])

    def _rpc(self, method: str, params: list):
        r = httpx.post(self.rpc_url, json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params}, timeout=30)
        r.raise_for_status()
        body = r.json()
        if body.get("error"):
            raise RuntimeError(f"{method}: {body['error'].get('message')}")
        return body["result"]

    def get_memo(self, signature: str) -> dict | None:
        """The confirmed transaction's memo, signers, block time and slot. None if it does not exist or failed."""
        try:
            tx = self._rpc("getTransaction", [signature, {"encoding": "jsonParsed", "commitment": "confirmed",
                                                          "maxSupportedTransactionVersion": 0}])
        except Exception:
            return None
        if not tx or tx.get("meta", {}).get("err"):
            return None
        msg = tx["transaction"]["message"]
        memos = [i["parsed"] for i in msg["instructions"] if i.get("programId") == MEMO_PROGRAM and isinstance(i.get("parsed"), str)]
        return {"memo": memos[0] if memos else None,
                "signers": [k["pubkey"] for k in msg["accountKeys"] if k.get("signer")],
                "block_time": tx.get("blockTime"), "slot": tx.get("slot")}

    def _keypair(self):
        from solders.keypair import Keypair

        return Keypair.from_bytes(bytes(json.loads(self.keypair_path.read_text())))

    def server_address(self) -> str | None:
        return str(self._keypair().pubkey()) if self.keypair_path.exists() else None

    def _send(self, instruction, wait_seconds: int = 30) -> str:
        """Sign one instruction with the server wallet and send it. Returns the signature once confirmed."""
        from solders.hash import Hash
        from solders.message import Message
        from solders.transaction import Transaction

        kp = self._keypair()
        blockhash = Hash.from_string(self._rpc("getLatestBlockhash", [{"commitment": "confirmed"}])["value"]["blockhash"])
        tx = Transaction([kp], Message([instruction], kp.pubkey()), blockhash)
        signature = self._rpc("sendTransaction", [base64.b64encode(bytes(tx)).decode(), {"encoding": "base64"}])
        deadline = time.time() + wait_seconds
        while time.time() < deadline:
            status = self._rpc("getSignatureStatuses", [[signature]])["value"][0]
            if status and status.get("confirmationStatus") in ("confirmed", "finalized"):
                return signature
            time.sleep(1)
        raise RuntimeError("the transaction was sent but not confirmed in time")

    def send_memo(self, text: str, wait_seconds: int = 30) -> str:
        """A Memo transaction signed by the server wallet."""
        from solders.instruction import AccountMeta, Instruction
        from solders.pubkey import Pubkey

        me = self._keypair().pubkey()
        return self._send(Instruction(Pubkey.from_string(MEMO_PROGRAM), text.encode(), [AccountMeta(me, True, True)]), wait_seconds)

    def send_sol(self, to: str, lamports: int, wait_seconds: int = 30) -> str:
        """A transfer from the server wallet: gas for a person's new wallet (devnet)."""
        from solders.pubkey import Pubkey
        from solders.system_program import TransferParams, transfer

        me = self._keypair().pubkey()
        return self._send(transfer(TransferParams(from_pubkey=me, to_pubkey=Pubkey.from_string(to), lamports=lamports)), wait_seconds)

    def explorer_url(self, signature: str) -> str:
        suffix = "" if self.cluster == "mainnet-beta" else f"?cluster={self.cluster}"
        return f"https://explorer.solana.com/tx/{signature}{suffix}"


class LocalChain:
    """Stand-in for Solana in the offline demo (`SOLANA_CLUSTER=offline`): memos are kept in a local file.
    It lets the whole flow run on a machine with no wallet and no network. It proves nothing to anyone else,
    and every screen and report produced with it says "offline"."""
    cluster = "offline"
    ADDRESS = "offline-demo-no-wallet"

    def __init__(self, folder: Path):
        self.path = Path(folder) / "offline-chain.json"

    def _all(self) -> dict:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def get_memo(self, signature: str) -> dict | None:
        return self._all().get(signature)

    def server_address(self) -> str:
        return self.ADDRESS

    def send_memo(self, text: str) -> str:
        import hashlib

        txs = self._all()
        signature = "offline-" + hashlib.sha256(f"{len(txs)}:{text}".encode()).hexdigest()[:40]
        txs[signature] = {"memo": text, "signers": [self.ADDRESS], "block_time": int(time.time()), "slot": len(txs) + 1}
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(txs))
        return signature

    def explorer_url(self, signature: str) -> str:
        return f"/verify/{signature}"
