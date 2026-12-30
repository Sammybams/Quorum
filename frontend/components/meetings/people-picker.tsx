"use client";

import { useEffect, useState } from "react";

import { apiGet } from "@/lib/api";
import type { Page } from "@/lib/paging";

export type Person = { id: number; name: string };
type Member = { id: number; full_name: string; role: string };

/** Search the workspace's members and tick the ones you want, or just one with `single`. */
export default function PeoplePicker({
  workspaceId,
  chosen,
  onChange,
  label = "People invited",
  single = false,
}: {
  workspaceId: number;
  chosen: Person[];
  onChange: (people: Person[]) => void;
  label?: string;
  single?: boolean;
}) {
  const [query, setQuery] = useState("");
  const [found, setFound] = useState<Page<Member> | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    let current = true;
    const timer = window.setTimeout(
      async () => {
        try {
          const page = await apiGet<Page<Member>>(`/workspaces/${workspaceId}/members?limit=50&q=${encodeURIComponent(query.trim())}`);
          if (current) {
            setFound(page);
            setFailed(false);
          }
        } catch {
          if (current) setFailed(true);
        }
      },
      query ? 250 : 0,
    );
    return () => {
      current = false;
      window.clearTimeout(timer);
    };
  }, [query, workspaceId]);

  const picked = new Set(chosen.map((person) => person.id));

  return (
    <div className="people-picker">
      {chosen.length ? (
        <ul className="people-chips" aria-label={label}>
          {chosen.map((person) => (
            <li key={person.id}>
              {person.name}
              <button type="button" aria-label={`Remove ${person.name}`} onClick={() => onChange(chosen.filter((item) => item.id !== person.id))}>
                <span className="material-symbols-outlined" aria-hidden="true">
                  close
                </span>
              </button>
            </li>
          ))}
        </ul>
      ) : null}
      <input
        type="search"
        aria-label="Search members"
        placeholder="Search members by name or email"
        value={query}
        onChange={(event) => setQuery(event.target.value)}
        onKeyDown={(event) => (event.key === "Enter" ? event.preventDefault() : undefined)}
      />
      <div className="people-options">
        {failed ? (
          <p className="muted-copy">We couldn&apos;t load your members. Try searching again.</p>
        ) : !found ? (
          <p className="muted-copy">Finding members…</p>
        ) : found.items.length === 0 ? (
          <p className="muted-copy">No member matches that.</p>
        ) : (
          found.items.map((member) => (
            <label key={member.id} className="check-row">
              <input
                type="checkbox"
                checked={picked.has(member.id)}
                onChange={(event) =>
                  onChange(
                    event.target.checked
                      ? [...(single ? [] : chosen), { id: member.id, name: member.full_name }]
                      : chosen.filter((item) => item.id !== member.id),
                  )
                }
              />
              <span>
                <strong>{member.full_name}</strong>
                <small>{member.role}</small>
              </span>
            </label>
          ))
        )}
        {found && found.total > found.items.length ? (
          <p className="muted-copy">Showing {found.items.length} of {found.total}. Search to find someone else.</p>
        ) : null}
      </div>
    </div>
  );
}
