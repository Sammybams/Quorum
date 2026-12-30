import type { MeetingDetail, MeetingTools } from "@/lib/meeting";
import { serverApiGet } from "@/lib/server-api";

import MeetingClient from "./meeting-client";

type Workspace = { id: number; slug: string; name: string };

export default async function MeetingPage(props: { params: Promise<{ workspaceSlug: string; meetingId: string }> }) {
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const [meeting, tools] = await Promise.all([
    serverApiGet<MeetingDetail>(`/workspaces/${workspace.id}/meetings/${params.meetingId}`),
    serverApiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`),
  ]);
  return <MeetingClient key={meeting.id} workspace={workspace} initialMeeting={meeting} tools={tools} />;
}
