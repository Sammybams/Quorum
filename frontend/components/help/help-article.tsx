"use client";

import Link from "next/link";
import { useEffect } from "react";

import BackLink from "@/components/back-link";
import { HELP_GROUPS, HELP_TOPICS, type HelpShot, findTopic } from "@/lib/help";

import HelpText from "./help-text";
import RoleTable from "./role-table";
import { useHelpViewer } from "./use-permissions";

// Grouped order, so "next" follows the order people see in the list.
const ORDERED = HELP_GROUPS.flatMap((group) => HELP_TOPICS.filter((topic) => topic.group === group));

function Screenshot({ shot }: { shot: HelpShot }) {
  return (
    <figure className="help-shot">
      {(["light", "dark"] as const).map((theme) => (
        <a key={theme} className={`help-shot-${theme}`} href={`/help/${shot.name}-${theme}.webp`} target="_blank" rel="noreferrer">
          <img src={`/help/${shot.name}-${theme}.webp`} alt={shot.alt} width={1280} height={shot.height || 800} loading="lazy" />
        </a>
      ))}
      <figcaption>
        <ol>
          {shot.points.map((point) => (
            <li key={point}>{point}</li>
          ))}
        </ol>
        <small>Select the picture to see it full size.</small>
      </figcaption>
    </figure>
  );
}

export default function HelpArticle({ workspaceSlug, slug }: { workspaceSlug: string; slug: string }) {
  const viewer = useHelpViewer(workspaceSlug);
  const topic = findTopic(slug);

  // The workspace shell scrolls inside itself, so the browser misses #links on first load.
  useEffect(() => {
    const id = window.location.hash.slice(1);
    if (id) document.getElementById(id)?.scrollIntoView({ behavior: "instant" });
  }, [slug, viewer]);

  if (!topic) return null;

  const base = `/${workspaceSlug}/help`;
  const position = ORDERED.indexOf(topic);
  const previous = ORDERED[position - 1];
  const next = ORDERED[position + 1];
  const contents = [
    ...topic.tasks.map(({ id, title }) => ({ id, title })),
    ...(slug === "roles" ? [{ id: "who-can", title: "Who can do what" }] : []),
  ];

  return (
    <section className="page-stack help-page">
      <BackLink href={base} label="All guides" />
      <header className="page-head row">
        <div>
          <p className="eyebrow">{topic.group}</p>
          <h1>{topic.title}</h1>
          <p>{topic.summary}</p>
        </div>
        {topic.page ? (
          <Link href={`/${workspaceSlug}/${topic.page.path}`} className="btn-primary">
            {topic.page.label}
          </Link>
        ) : null}
      </header>

      <div className="help-layout">
        <div className="help-body">
          {topic.tasks.map((task) => (
            <article key={task.id} id={task.id} className="panel-card help-task">
              <h2>{task.title}</h2>
              {viewer && !viewer.can(task.needs) ? (
                <p className="help-locked">
                  <span className="material-symbols-outlined" aria-hidden="true">
                    lock
                  </span>
                  Your role, {viewer.role}, can&apos;t do this. Ask your workspace owner.
                </p>
              ) : null}
              {task.intro ? (
                <p>
                  <HelpText text={task.intro} workspaceSlug={workspaceSlug} />
                </p>
              ) : null}
              {task.steps.length === 1 ? (
                <p>
                  <HelpText text={task.steps[0]} workspaceSlug={workspaceSlug} />
                </p>
              ) : (
                <ol className="help-steps">
                  {task.steps.map((step) => (
                    <li key={step}>
                      <HelpText text={step} workspaceSlug={workspaceSlug} />
                    </li>
                  ))}
                </ol>
              )}
              {task.note ? (
                <p className="help-note">
                  <strong>Good to know: </strong>
                  <HelpText text={task.note} workspaceSlug={workspaceSlug} />
                </p>
              ) : null}
              {task.shot ? <Screenshot shot={task.shot} /> : null}
            </article>
          ))}
          {slug === "roles" ? <RoleTable workspaceSlug={workspaceSlug} yourRole={viewer?.role} /> : null}
          <nav className="help-next" aria-label="More guides">
            {previous ? (
              <Link href={`${base}/${previous.slug}`}>
                <small>Previous</small>
                <strong>{previous.title}</strong>
              </Link>
            ) : (
              <span />
            )}
            {next ? (
              <Link href={`${base}/${next.slug}`}>
                <small>Next</small>
                <strong>{next.title}</strong>
              </Link>
            ) : null}
          </nav>
        </div>

        <aside className="help-aside">
          <nav aria-label="On this page">
            <h2>On this page</h2>
            <ul>
              {contents.map((item) => (
                <li key={item.id}>
                  <a href={`#${item.id}`}>{item.title}</a>
                </li>
              ))}
            </ul>
          </nav>
          <nav aria-label="All guides" className="help-all">
            <h2>All guides</h2>
            <ul>
              {ORDERED.map((item) => (
                <li key={item.slug}>
                  <Link href={`${base}/${item.slug}`} aria-current={item.slug === slug ? "page" : undefined}>
                    {item.title}
                  </Link>
                </li>
              ))}
            </ul>
          </nav>
        </aside>
      </div>
    </section>
  );
}
