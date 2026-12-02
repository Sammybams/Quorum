"use client";

import { useState } from "react";

export default function ShareEventButton({ title, path, className = "event-icon-button" }: { title: string; path: string; className?: string }) {
  const [copied, setCopied] = useState(false);

  async function share() {
    const url = `${window.location.origin}${path}`;
    if (navigator.share) {
      try {
        await navigator.share({ title, url });
        return;
      } catch {
        // Cancelled or unsupported: fall back to copying.
      }
    }
    await navigator.clipboard.writeText(url);
    setCopied(true);
    window.setTimeout(() => setCopied(false), 1800);
  }

  return (
    <button type="button" className={className} onClick={share}>
      <span className="material-symbols-outlined" aria-hidden="true">
        {copied ? "check" : "ios_share"}
      </span>
      {copied ? "Link copied" : "Share"}
    </button>
  );
}
