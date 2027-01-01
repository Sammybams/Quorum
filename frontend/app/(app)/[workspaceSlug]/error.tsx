"use client";

import Link from "next/link";
import { useParams } from "next/navigation";

import { LoadProblem } from "@/components/page-problem";

// Server error messages are hidden in production builds; the digest says what kind it was.
export default function WorkspaceError({ error, reset }: { error: Error & { digest?: string }; reset: () => void }) {
  const { workspaceSlug } = useParams<{ workspaceSlug: string }>();
  return (
    <LoadProblem
      digest={error.digest}
      error={error}
      reset={reset}
      actions={
        <>
          <Link href={`/${workspaceSlug}/dashboard`} className="btn-secondary">
            Go to dashboard
          </Link>
          <Link href="/login" className="btn-ghost">
            Switch account
          </Link>
        </>
      }
    />
  );
}
