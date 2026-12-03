// Sign the freeze Memo with the user's wallet through Wallet Standard (Phantom and any compatible wallet).
import { Connection, PublicKey, Transaction, TransactionInstruction, clusterApiUrl } from "@solana/web3.js";
import { getWallets } from "@wallet-standard/app";
import bs58 from "bs58";
import { Buffer } from "buffer";

const SIGN_AND_SEND = "solana:signAndSendTransaction";
const CONNECT = "standard:connect";

export type Connected = { address: string; walletName: string; wallet: any; account: any };

export function availableWallets(): string[] {
  return getWallets().get().filter((w) => SIGN_AND_SEND in w.features && CONNECT in w.features).map((w) => w.name);
}

export async function connect(): Promise<Connected> {
  const wallets = getWallets().get().filter((w) => SIGN_AND_SEND in w.features && CONNECT in w.features);
  const wallet = wallets.find((w) => w.name === "Phantom") ?? wallets[0];
  if (!wallet) throw new Error("No Solana wallet found in this browser. Install Phantom, or use the server wallet.");
  const { accounts } = await (wallet.features[CONNECT] as any).connect();
  if (!accounts.length) throw new Error("The wallet did not share an account.");
  return { address: accounts[0].address, walletName: wallet.name, wallet, account: accounts[0] };
}

export async function signMemo(c: Connected, memo: string, memoProgram: string, cluster: string): Promise<string> {
  const connection = new Connection(clusterApiUrl(cluster as "devnet" | "mainnet-beta"), "confirmed");
  const payer = new PublicKey(c.address);
  const tx = new Transaction().add(
    new TransactionInstruction({
      programId: new PublicKey(memoProgram),
      keys: [{ pubkey: payer, isSigner: true, isWritable: true }],
      data: Buffer.from(memo, "utf8"),
    }),
  );
  const latest = await connection.getLatestBlockhash("confirmed");
  tx.feePayer = payer;
  tx.recentBlockhash = latest.blockhash;
  const [out] = await (c.wallet.features[SIGN_AND_SEND] as any).signAndSendTransaction({
    account: c.account,
    chain: `solana:${cluster === "mainnet-beta" ? "mainnet" : cluster}`,
    transaction: tx.serialize({ requireAllSignatures: false, verifySignatures: false }),
  });
  const signature = bs58.encode(out.signature);
  await connection.confirmTransaction({ signature, ...latest }, "confirmed");
  return signature;
}
