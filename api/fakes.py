"""Stand-ins used by the tests and by the MCP self-check."""
USER_WALLET = "UserWa11et1111111111111111111111111111111111"
SERVER_WALLET = "ServerWa11et11111111111111111111111111111111"


class FakeChain:
    """Stands in for the Solana RPC: transactions are whatever the test puts in `txs`."""
    cluster = "devnet"

    def __init__(self):
        self.txs, self.sent, self.transfers = {}, 0, []

    def get_memo(self, signature):
        return self.txs.get(signature)

    def put(self, signature, memo, signer=USER_WALLET, block_time=1_796_000_000, slot=123):
        self.txs[signature] = {"memo": memo, "signers": [signer], "block_time": block_time, "slot": slot}

    def server_address(self):
        return SERVER_WALLET

    def send_memo(self, text):
        self.sent += 1
        self.put(f"server-sig-{self.sent}", text, SERVER_WALLET)
        return f"server-sig-{self.sent}"

    def send_sol(self, to, lamports):
        self.transfers.append((to, lamports))
        return f"transfer-sig-{len(self.transfers)}"

    def explorer_url(self, signature):
        return f"https://explorer.solana.com/tx/{signature}?cluster=devnet"
