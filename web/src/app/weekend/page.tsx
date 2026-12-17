import type { Metadata } from "next";
import { WeekendView } from "./WeekendView";

export const metadata: Metadata = { title: "Weekend" };

export default function Page() {
  return <WeekendView />;
}
