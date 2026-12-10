// Sign in with Privy, and the wallet Privy gives each person. This file is its own chunk: it is downloaded
// only when the server names a Privy app, so the anonymous app and the landing never pay for the SDK.
import { PrivyProvider, usePrivy } from "@privy-io/react-auth";
import { toSolanaWalletConnectors, useSignAndSendTransaction, useWallets } from "@privy-io/react-auth/solana";
import { createSolanaRpc, createSolanaRpcSubscriptions } from "@solana/kit";
import { clusterApiUrl } from "@solana/web3.js";
import { useEffect, useRef, useState } from "react";
import { User, api } from "../api";
import { short } from "../cards";
import { memoTx } from "../wallet";
import { Button } from "../ui";

// What the freeze needs from a wallet: who signs, and a way to sign and send the Memo.
export type Signer = { address: string; signMemo: (memo: string, memoProgram: string, cluster: string) => Promise<string> };
type Props = { appId: string; cluster: string; user: User | null; onUser: () => void; onSigner: (s: Signer | null) => void };

export default function Account({ appId, cluster, ...rest }: Props) {
  const net = cluster === "mainnet-beta" ? "mainnet-beta" : "devnet";      // offline has no chain: the wallet is shown, never used
  const url = clusterApiUrl(net);
  const chain = net === "devnet" ? "solana:devnet" : "solana:mainnet";
  return (
    <PrivyProvider appId={appId} config={{
      loginMethods: ["email", "google", "github", "wallet"],
      appearance: { walletChainType: "solana-only" },
      embeddedWallets: { solana: { createOnLogin: "all-users" }, ethereum: { createOnLogin: "off" } },
      externalWallets: { solana: { connectors: toSolanaWalletConnectors(), chain } },
      solana: { rpcs: { [chain]: { rpc: createSolanaRpc(url), rpcSubscriptions: createSolanaRpcSubscriptions(url.replace("https", "wss")) } } },
    }}>
      <Block cluster={cluster} {...rest} />
    </PrivyProvider>
  );
}

function Block({ cluster, user, onUser, onSigner }: Omit<Props, "appId">) {
  const { ready, authenticated, login, logout, getAccessToken } = usePrivy();
  const { wallets } = useWallets();
  const { signAndSendTransaction } = useSignAndSendTransaction();
  const mine = authenticated ? wallets.find((w) => w.standardWallet.name === "Privy") : undefined;
  const [failed, setFailed] = useState<string | null>(null);
  const sign = useRef(signAndSendTransaction);
  sign.current = signAndSendTransaction;

  // Privy says who this is; the server links this browser's key to them. Again when the wallet appears, to record it.
  useEffect(() => {
    if (!ready || !authenticated) return;
    let stale = false;
    (async () => {
      const token = await getAccessToken();
      if (!token || stale) return;
      const u = await api.privySignIn(token);
      if (u.wallet && !u.funded && cluster === "devnet") await api.fundWallet().catch(() => {});   // gas for the freeze memo, once
      if (!stale) { setFailed(null); onUser(); }
    })().catch((e) => { if (!stale) setFailed((e as Error).message); });
    return () => { stale = true; };
  }, [ready, authenticated, mine?.address]);

  useEffect(() => {
    onSigner(mine && cluster !== "offline" ? {
      address: mine.address,
      signMemo: async (memo, memoProgram, cl) => {
        const tx = await memoTx(mine.address, memo, memoProgram, cl);
        return tx.confirmed((await sign.current({ transaction: tx.bytes, wallet: mine, chain: tx.chain })).signature);
      },
    } : null);
    return () => onSigner(null);
  }, [mine?.address, cluster]);

  const signOut = async () => { await logout().catch(() => {}); await api.signOut(); };

  if (user) return (
    <div className="account">
      {user.avatar ? <img src={user.avatar} alt="" width={36} height={36} /> : <span className="gear">{(user.name ?? user.email ?? "?")[0].toUpperCase()}</span>}
      <span className="lines">
        <strong>{user.name ?? user.email ?? "Signed in"}</strong>
        <small>{user.wallet ? <span className="mono" title={`Your FinDojo wallet: ${user.wallet}`}>{short(user.wallet)}</span> : "Studies saved to your account"}</small>
      </span>
      <button className="link" onClick={signOut}>Sign out</button>
    </div>
  );
  return (
    <div className="account signin">
      <small>Sign in to create and test strategies.</small>
      {failed
        ? <><small className="error" role="alert">Could not sign in: {failed}</small><Button onClick={signOut}>Start over</Button></>
        : <Button id="sign-in" disabled={!ready || authenticated} onClick={() => login()}>{authenticated ? "Signing in…" : "Sign in"}</Button>}
    </div>
  );
}
