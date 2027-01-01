import { LoadProblem } from "@/components/page-problem";
import { UNAVAILABLE } from "@/lib/upstream";

/** Shown in place of a short link while the server can't say where it leads. Reloading tries the link again. */
export default function StartingPage() {
  return (
    <main className="page-problem-screen">
      <LoadProblem digest={UNAVAILABLE} />
    </main>
  );
}
