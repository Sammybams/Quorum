"use client";

import { SCHOOLS } from "@/lib/schools";

/** Pick a school from the list, or type one that isn't on it. */
export default function SchoolField({ value, onChange, disabled }: { value: string; onChange: (value: string) => void; disabled?: boolean }) {
  return (
    <label>
      School
      <input
        type="text"
        list="school-list"
        placeholder="Start typing, e.g. Lagos or UNILAG"
        value={value}
        onChange={(event) => onChange(event.target.value)}
        maxLength={200}
        autoComplete="off"
        disabled={disabled}
        required
      />
      <datalist id="school-list">
        {SCHOOLS.map((school) => (
          <option key={school} value={school} />
        ))}
      </datalist>
      <small className="field-hint">Not on the list? Type its full name.</small>
    </label>
  );
}
