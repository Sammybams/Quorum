"use client";

import { ChangeEvent, useRef, useState } from "react";

import { prepareCoverImage } from "@/lib/event-format";

type Props = {
  label: string;
  onPicked: (dataUrl: string) => void | Promise<void>;
  onError?: (message: string) => void;
  disabled?: boolean;
  className?: string;
};

/** A button that opens the file picker and hands back a resized JPEG data URL. */
export default function CoverPicker({ label, onPicked, onError, disabled, className = "btn-ghost" }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [working, setWorking] = useState(false);

  async function picked(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file) return;
    setWorking(true);
    try {
      await onPicked(await prepareCoverImage(file));
    } catch (err) {
      onError?.(err instanceof Error ? err.message : "Unable to use that image.");
    } finally {
      setWorking(false);
    }
  }

  return (
    <>
      <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={picked} />
      <button type="button" className={className} onClick={() => input.current?.click()} disabled={disabled || working}>
        <span className="material-symbols-outlined" aria-hidden="true">
          add_photo_alternate
        </span>
        {working ? "Preparing…" : label}
      </button>
    </>
  );
}
