import BackLink from "@/components/back-link";
import MeetingForm from "@/components/meetings/meeting-form";
import type { MeetingTools } from "@/lib/meeting";
import { serverApiGet } from "@/lib/server-api";

type Workspace = { id: number; slug: string; name: string };

export default async function NewMeetingPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const tools = await serverApiGet<MeetingTools>(`/workspaces/${workspace.id}/integrations/status`);

  return (
    <section className="page-stack schedule-meeting-page">
      <BackLink href={`/${workspace.slug}/meetings`} label="All meetings" />
      <header className="page-head">
        <h1>Schedule a meeting</h1>
      </header>
      <MeetingForm workspace={workspace} initialTools={tools} />
    </section>
  );
}
