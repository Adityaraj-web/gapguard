import type { Metadata } from "next";
import { MarketView } from "./MarketView";
import { Foot } from "@/components/note/Masthead";

export const metadata: Metadata = { title: "Market" };

export default function Page() {
  return (
    <>
      <MarketView />
      <Foot wide />
    </>
  );
}
