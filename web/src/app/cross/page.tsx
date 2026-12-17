import type { Metadata } from "next";
import { CrossView } from "./CrossView";

export const metadata: Metadata = { title: "Opening cross" };

export default function Page() {
  return <CrossView />;
}
