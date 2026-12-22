"use client";
// Moves through the steps of /timeline and shows the state after each. Text and values arrive ready from the server
// (lib/timeline.ts), without the transactions, which stay in the page's list. The first render, also without
// JavaScript, is the final state. At either end a button stays focusable (aria-disabled), so keyboard focus is not lost.
import { useState } from "react";
import { GapStrip } from "@/components/note/GapStrip";
import type { StripModel } from "@/lib/gapstrip";
import type { View } from "@/lib/timeline";

export function Stepper({ views, strip }: { views: readonly View[]; strip: StripModel }) {
  const last = views.length - 1;
  const [i, setI] = useState(last);
  const v = views[i];
  const go = (to: number) => setI(Math.min(last, Math.max(0, to)));
  const button = (label: string, to: number, off: boolean) => (
    <button type="button" className="btn" aria-disabled={off} onClick={() => !off && go(to)}>
      {label}
    </button>
  );
  return (
    <div id="stepper">
      <GapStrip model={strip} id="gg-hatch-window" current={String(v.n)} />
      <div className="row stepper-nav">
        {button("First step", 0, i === 0)}
        {button("Previous", i - 1, i === 0)}
        {button("Next", i + 1, i === last)}
      </div>
      <noscript>
        <p className="note">The buttons need JavaScript. This is the final state; every step is in the list below.</p>
      </noscript>
      <div className="two">
        <div aria-live="polite">
          <p className="when">
            Step {v.n} of {last} · <span className="num">{v.when}</span>
          </p>
          <h3>{v.title}</h3>
          <p>{v.text}</p>
          <p className="after">
            <a href={`#step-${v.n}`}>Its numbers and transactions</a>
          </p>
        </div>
        <table className="tbl" id="state">
          <caption>After this step</caption>
          <tbody>
            {v.state.map((s) => (
              <tr key={s.name}>
                <th scope="row">{s.name}</th>
                <td className="r num">
                  {s.cells.map((c) => (
                    <span key={c.t} className="line" title={c.title}>
                      {c.t}
                    </span>
                  ))}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
