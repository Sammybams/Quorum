import Link from "next/link";

import { PageProblem } from "@/components/page-problem";

export default function NotFound() {
  return (
    <main className="page-problem-screen">
      <PageProblem
        icon="search_off"
        title="We couldn't find this page"
        actions={
          <Link href="/" className="btn-primary">
            Go to Quorum
          </Link>
        }
      >
        Check the link for a typing mistake. If someone sent it to you, it may have been changed or removed.
      </PageProblem>
    </main>
  );
}
