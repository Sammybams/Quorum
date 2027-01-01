"use client";

import Link from "next/link";

import { LoadProblem } from "@/components/page-problem";

export default function AppError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  return (
    <main className="page-problem-screen">
      <LoadProblem
        digest={error.digest}
        error={error}
        reset={reset}
        actions={
          <Link href="/" className="btn-secondary">
            Go to Quorum
          </Link>
        }
      />
    </main>
  );
}
