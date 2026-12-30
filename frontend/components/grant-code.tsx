"use client";

import Link from "next/link";

import CodeField from "@/components/code-field";
import { useTwoStep } from "@/lib/two-step";

/** Shown when a change would let someone control the association's money or ownership: it takes a fresh code. */
export default function GrantCode({
  workspaceSlug,
  value,
  onChange,
  note = "",
}: {
  workspaceSlug: string;
  value: string;
  onChange: (value: string) => void;
  note?: string;
}) {
  const { status } = useTwoStep();
  if (status?.on) {
    return (
      <CodeField
        value={value}
        onChange={onChange}
        hint={`This gives control of the bank account or the workspace, so enter the code from your authenticator app. ${note}`.trim()}
      />
    );
  }
  if (status?.required) {
    return (
      <p className="status-note is-warning">
        This gives control of the bank account or the workspace.{" "}
        <Link href={`/${workspaceSlug}/settings/two-step`}>Turn on two-step sign-in</Link> first.
      </p>
    );
  }
  return null;
}
