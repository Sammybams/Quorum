import { type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";
import CampaignsClient from "./campaigns-client";

type Workspace = { id: number; slug: string; name: string };
type Campaign = {
  id: number;
  workspace_id: number;
  name: string;
  slug: string;
  target_amount: number;
  raised_amount: number;
  status: string;
};
type CampaignDetail = Campaign & {
  funding_streams: Array<{
    id: number;
    workspace_id: number;
    campaign_id: number;
    name: string;
    stream_type: string;
    target_amount: number | null;
    raised_amount: number;
  }>;
  contributions: Array<{
    id: number;
    stream_id: number | null;
    contributor_name: string | null;
    contributor_email: string | null;
    stream_name: string | null;
    amount: number;
    method: string;
    gateway_ref: string | null;
    status: string;
    created_at: string;
  }>;
  contribution_count: number;
  contributor_count: number;
};

export default async function CampaignsPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const campaignsPage = await serverApiGet<Page<Campaign>>(`/workspaces/${workspace.id}/campaigns`);
  const campaigns = campaignsPage.items;
  const selected = campaigns.find((item) => item.status === "active") || campaigns[0] || null;
  const detail = selected
    ? await serverApiGet<CampaignDetail>(`/workspaces/${workspace.id}/campaigns/${selected.id}`)
    : null;

  return <CampaignsClient workspace={workspace} initialCampaignCount={campaignsPage.total} initialDetail={detail} />;
}
