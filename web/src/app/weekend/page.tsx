import type { Metadata } from "next";
import { WeekendView } from "./WeekendView";
import { Foot } from "@/components/note/Masthead";

export const metadata: Metadata = { title: "Weekend" };

export default function Page() {
  return (
    <>
      <WeekendView />
      <Foot wide />
    </>
  );
}
