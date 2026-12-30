"use client";

import Link from "next/link";
import { useState } from "react";

import { FIRST_STEPS, HELP_GROUPS, HELP_TOPICS, searchHelp } from "@/lib/help";
import { SUPPORT_EMAIL } from "@/lib/support";

import { useHelpViewer } from "./use-permissions";

export default function HelpHome({ workspaceSlug }: { workspaceSlug: string }) {
  const viewer = useHelpViewer(workspaceSlug);
  const [query, setQuery] = useState("");
  const base = `/${workspaceSlug}/help`;
  const results = searchHelp(query);
  const steps = viewer
    ? FIRST_STEPS.filter((step) => viewer.can(step.needs) && !(step.hideIf && viewer.can(step.hideIf)))
    : [];

  return (
    <section className="page-stack help-page">
      <header className="page-head">
        <p className="eyebrow">Help</p>
        <h1>How can we help?</h1>
        <p>Step-by-step guides with pictures, and links straight to the right page.</p>
      </header>

      <label className="help-search">
        <span className="material-symbols-outlined" aria-hidden="true">
          search
        </span>
        <input
          type="search"
          placeholder="Search, for example “record a payment”"
          aria-label="Search the guide"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </label>

      {query.trim() ? (
        <section aria-live="polite">
          <h2 className="help-group-title">
            {results.length ? `${results.length} ${results.length === 1 ? "result" : "results"}` : "Nothing found"}
          </h2>
          {results.length ? (
            <ul className="help-results">
              {results.map(({ topic, task }) => (
                <li key={`${topic.slug}-${task.id}`}>
                  <Link href={`${base}/${topic.slug}#${task.id}`}>
                    <strong>{task.title}</strong>
                    <small>{topic.title}</small>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <p className="muted-copy">Try fewer or simpler words, such as “dues” or “invite”.</p>
          )}
        </section>
      ) : (
        <>
          {viewer && steps.length ? (
            <section className="panel-card help-start">
              <h2>Start here</h2>
              <p>Picked for your role, {viewer.role}.</p>
              <ol>
                {steps.map((step) => (
                  <li key={step.title}>
                    <Link href={`${base}/${step.to}`}>
                      <strong>{step.title}</strong>
                      <span>{step.text}</span>
                    </Link>
                  </li>
                ))}
              </ol>
            </section>
          ) : null}

          {HELP_GROUPS.map((group) => (
            <section key={group}>
              <h2 className="help-group-title">{group}</h2>
              <div className="help-topic-grid">
                {HELP_TOPICS.filter((topic) => topic.group === group).map((topic) => (
                  <Link key={topic.slug} href={`${base}/${topic.slug}`} className="help-topic-card">
                    <span className="material-symbols-outlined" aria-hidden="true">
                      {topic.icon}
                    </span>
                    <span>
                      <strong>{topic.title}</strong>
                      <small>{topic.summary}</small>
                    </span>
                  </Link>
                ))}
              </div>
            </section>
          ))}
        </>
      )}

      <p className="muted-copy">
        Can&apos;t find what you need? Ask your workspace owner
        {SUPPORT_EMAIL ? (
          <>
            , or email <a href={`mailto:${SUPPORT_EMAIL}`}>{SUPPORT_EMAIL}</a>
          </>
        ) : null}
        .
      </p>
    </section>
  );
}
