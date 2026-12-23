// A transaction on the explorer, shortened. Plain markup: the static pages use this instead of Live.tsx's TxHash.
import { txUrl } from "@/config/links";

export function TxLink({ hash }: { hash: string }) {
  return (
    <a href={txUrl(hash)} className="hash">
      {hash.slice(0, 10)}…{hash.slice(-6)}
    </a>
  );
}
