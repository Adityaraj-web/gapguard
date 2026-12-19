// The REPORT strings are markdown-lite: **bold** and `code`. Bold renders at weight 600; code renders as plain text
// (mono is kept for addresses and hashes only, spec §5). The visible text equals the string with the markers removed.
import { Fragment } from "react";

export const stripMd = (s: string): string => s.replace(/\*\*|`/g, "");

export function Md({ text }: { text: string }) {
  const parts = text.split(/(\*\*[^*]+\*\*)/g);
  return (
    <>
      {parts.map((p, i) =>
        p.startsWith("**") && p.endsWith("**") ? <strong key={i}>{p.slice(2, -2).replace(/`/g, "")}</strong> : <Fragment key={i}>{p.replace(/`/g, "")}</Fragment>,
      )}
    </>
  );
}
