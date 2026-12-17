import type { Metadata } from "next";
import { MarketView } from "./MarketView";

export const metadata: Metadata = { title: "Market" };

export default function Page() {
  return <MarketView />;
}
