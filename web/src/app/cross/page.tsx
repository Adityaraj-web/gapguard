import type { Metadata } from "next";
import { CrossView } from "./CrossView";
import { Foot } from "@/components/note/Masthead";

export const metadata: Metadata = { title: "Opening cross" };

export default function Page() {
  return (
    <>
      <CrossView />
      <Foot wide />
    </>
  );
}
