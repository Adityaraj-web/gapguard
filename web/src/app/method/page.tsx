import type { Metadata } from "next";

export const metadata: Metadata = { title: "Method" };

// Step-3 placeholder: /method is built in F10 step 5.
export default function Page() {
  return (
    <>
      <h1 style={{ fontSize: 24, lineHeight: "32px", fontWeight: 600, margin: 0 }}>Method</h1>
      <p className="meta">Not built yet (F10 step 5).</p>
    </>
  );
}
