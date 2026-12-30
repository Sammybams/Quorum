import Link from "next/link";

import Pager from "@/components/pager";
import { linkName, meetingPlace, meetingStatus, meetingTypeLabel, meetingWhen, type Meeting } from "@/lib/meeting";
import { pageNumber, pageQuery, PAGE_SIZE, type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";

type Workspace = { id: number; slug: string; name: string };

function MeetingRow({ meeting, base }: { meeting: Meeting; base: string }) {
  const when = meetingWhen(meeting);
  const status = meetingStatus(meeting);
  const cancelled = meeting.status === "cancelled";
  const canJoin = meeting.virtual_link && !cancelled && when && when.phase !== "over";
  return (
    <li className={`meeting-row ${cancelled ? "is-cancelled" : ""}`}>
      <span className="event-date-tile" aria-hidden="true">
        <small>{when?.month || "–"}</small>
        <strong>{when?.day || "?"}</strong>
      </span>
      <div className="meeting-row-main">
        <h3>
          <Link href={`${base}/${meeting.id}`}>{meeting.title}</Link>
        </h3>
        <p>
          {[when ? `${when.shortDate}, ${when.hours}` : meeting.scheduled_for, meetingPlace(meeting)].filter(Boolean).join(" · ")}
        </p>
        <p>{meetingTypeLabel(meeting.meeting_type)}</p>
      </div>
      <div className="meeting-row-side">
        <span className={`status-pill plain ${status.tone}`}>{status.label}</span>
        {canJoin ? (
          <a href={meeting.virtual_link!} target="_blank" rel="noreferrer" className="btn-secondary" title={`Opens ${linkName(meeting.virtual_link!)}`}>
            <span className="material-symbols-outlined" aria-hidden="true">
              videocam
            </span>
            Join
          </a>
        ) : null}
      </div>
    </li>
  );
}

export default async function MeetingsPage(
  props: {
    params: Promise<{ workspaceSlug: string }>;
    searchParams?: Promise<Record<string, string | string[] | undefined>>;
  }
) {
  const searchParams = await props.searchParams;
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const page = pageNumber(searchParams);
  const [upcoming, past] = await Promise.all([
    serverApiGet<Page<Meeting>>(`/workspaces/${workspace.id}/meetings?when=upcoming&limit=100`),
    serverApiGet<Page<Meeting>>(`/workspaces/${workspace.id}/meetings?when=past&${pageQuery(page)}`),
  ]);
  const base = `/${workspace.slug}/meetings`;

  return (
    <section className="page-stack">
      <header className="page-head row">
        <div>
          <h1>Meetings</h1>
          <p>
            {upcoming.total} coming up · {past.total} past
          </p>
        </div>
        <Link href={`${base}/new`} className="btn-primary">
          <span className="material-symbols-outlined" aria-hidden="true">
            add
          </span>
          Schedule meeting
        </Link>
      </header>
      {upcoming.total + past.total === 0 ? (
        <article className="panel-card">
          <div className="empty-state">
            <span className="material-symbols-outlined" aria-hidden="true">
              groups_3
            </span>
            <h2>No meetings yet</h2>
            <p>Schedule one to invite people, share the agenda and write up the minutes afterwards.</p>
          </div>
        </article>
      ) : (
        <>
          {page === 1 ? (
            <section className="meeting-section">
              <h2>Today and coming up</h2>
              {upcoming.items.length ? (
                <ul className="panel-card meeting-list">
                  {upcoming.items.map((meeting) => (
                    <MeetingRow key={meeting.id} meeting={meeting} base={base} />
                  ))}
                </ul>
              ) : (
                <p className="panel-card muted-copy">Nothing is scheduled.</p>
              )}
            </section>
          ) : null}
          {past.total ? (
            <section className="meeting-section">
              <h2>Past meetings</h2>
              <ul className="panel-card meeting-list">
                {past.items.map((meeting) => (
                  <MeetingRow key={meeting.id} meeting={meeting} base={base} />
                ))}
              </ul>
              <Pager page={page} pageSize={PAGE_SIZE} total={past.total} basePath={base} noun="past meetings" />
            </section>
          ) : null}
        </>
      )}
    </section>
  );
}
