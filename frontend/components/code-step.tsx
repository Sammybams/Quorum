"use client";

import { FormEvent, useState } from "react";

import CodeField from "@/components/code-field";

/** The second step of signing in, shown once the password is right. */
export default function CodeStep({
  onSubmit,
  onBack,
  busy,
  error,
  action,
}: {
  onSubmit: (code: string) => void;
  onBack: () => void;
  busy: boolean;
  error: string | null;
  action: string;
}) {
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit(code);
  }

  return (
    <form className="form-stack" onSubmit={submit}>
      <CodeField value={code} onChange={setCode} recovery={recovery} autoFocus />
      {error ? (
        <p className="form-error" role="alert">
          {error}
        </p>
      ) : null}
      <button className="btn-primary wide" type="submit" disabled={busy}>
        {busy ? "Checking..." : action}
      </button>
      <button
        className="btn-ghost wide"
        type="button"
        onClick={() => {
          setRecovery((value) => !value);
          setCode("");
        }}
      >
        {recovery ? "Use my authenticator app" : "I don't have my phone"}
      </button>
      <button className="btn-ghost wide" type="button" onClick={onBack}>
        Go back
      </button>
    </form>
  );
}
