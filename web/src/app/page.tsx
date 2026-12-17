// Step-3 placeholder: the full headline page (table, chart, provenance) is built in F10 step 5.
import { HEADLINE_JSON } from "@/generated/headline";
import { headlineSentence, parseHeadline } from "@/lib/headline";

const h = parseHeadline(HEADLINE_JSON);

export default function Page() {
  return (
    <>
      <h1 style={{ fontSize: 24, lineHeight: "32px", fontWeight: 600, margin: 0 }}>Gapguard</h1>
      <p style={{ maxWidth: 820 }}>{headlineSentence(h).replace(/\*\*|`/g, "")}</p>
      <p className="meta">Labelled historical replay · a model. The full headline page is not built yet (F10 step 5).</p>
    </>
  );
}
