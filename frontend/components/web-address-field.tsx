"use client";

import { useEffect, useState } from "react";

import { apiGet } from "@/lib/api";
import { slugify, slugifyTyping } from "@/lib/slugify";
import { useAppHost } from "@/lib/use-app-host";

type Check = { address: string; free: boolean; problem: string | null; suggestion: string | null };

/** The association's web address, saying whether it's free while it's typed. Saving checks again. */
export default function WebAddressField({
  value,
  onChange,
  current,
  workspaceId,
  disabled,
}: {
  value: string;
  onChange: (value: string) => void;
  /** The address it has now, which needs no check. */
  current?: string;
  workspaceId?: number;
  disabled?: boolean;
}) {
  const host = useAppHost();
  const [check, setCheck] = useState<Check | null>(null);
  const address = slugify(value);
  const unchanged = address === current;

  useEffect(() => {
    setCheck(null);
    if (!address || unchanged) return;
    let latest = true;
    const timer = window.setTimeout(() => {
      apiGet<Check>(`/public/address?value=${encodeURIComponent(address)}${workspaceId ? `&workspace_id=${workspaceId}` : ""}`)
        .then((result) => latest && setCheck(result))
        .catch(() => undefined); // only a hint, so a failure says nothing
    }, 400);
    return () => {
      latest = false;
      window.clearTimeout(timer);
    };
  }, [address, unchanged, workspaceId]);

  return (
    <div className="web-address">
      <label>
        Web address
        <span className="slug-field">
          <span>{host}/</span>
          <input
            type="text"
            value={value}
            onChange={(event) => onChange(slugifyTyping(event.target.value))}
            onBlur={() => onChange(address)}
            autoCapitalize="none"
            autoComplete="off"
            spellCheck={false}
            maxLength={80}
            disabled={disabled}
            aria-describedby="web-address-note"
            required
          />
        </span>
      </label>
      <p id="web-address-note" role="status" className={`web-address-note ${check ? (check.free ? "is-free" : "is-taken") : ""}`}>
        {!address || unchanged ? (
          "Your public links start with this."
        ) : !check ? (
          "Checking…"
        ) : check.free ? (
          "This address is free."
        ) : (
          <>
            {check.problem}{" "}
            {check.suggestion ? (
              <button type="button" className="link-button" onClick={() => onChange(check.suggestion || "")}>
                Use {check.suggestion}
              </button>
            ) : null}
          </>
        )}
      </p>
    </div>
  );
}
