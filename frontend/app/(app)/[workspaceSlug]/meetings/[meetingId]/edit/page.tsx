import { redirect } from "next/navigation";

import BackLink from "@/components/back-link";
import MeetingForm from "@/components/meetings/meeting-form";
import type { MeetingDetail, MeetingTools } from "@/lib/meeting";
import { serverApiGet } from "@/lib/server-api";

type Workspace = { id: number; slug: string; name: string };

export default async function EditMeetingPage(props: { params: Promise<{ workspaceSlug: string; meetingId: string }> }) {
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const [meeting, tools] = await Promise.all([
    serverApiGet<MeetingDetail>(`/workspaces/${workspace.id}/meetings/${params.meetingId}`),
    serverApiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`),
  ]);
  const back = `/${workspace.slug}/meetings/${meeting.id}`;
  if (!meeting.can_manage || meeting.status === "cancelled") redirect(back);

  return (
    <section className="page-stack schedule-meeting-page">
      <BackLink href={back} label={meeting.title} />
      <header className="page-head">
        <h1>Edit meeting</h1>
      </header>
      <MeetingForm workspace={workspace} initialTools={tools} meeting={meeting} />
    </section>
  );
}
