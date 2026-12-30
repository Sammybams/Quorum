import Pager from "@/components/pager";
import { pageNumber, pageQuery, PAGE_SIZE, type Page } from "@/lib/paging";
import { serverApiGet } from "@/lib/server-api";
import type { ShortLink } from "@/lib/api/links";
import LinksClient from "./LinksClient";

type Workspace = { id: number; slug: string; name: string };
type LinkSummary = { total: number; active: number; clicks: number };

export default async function LinksPage(
  props: {
    params: Promise<{ workspaceSlug: string }>;
    searchParams?: Promise<Record<string, string | string[] | undefined>>;
  }
) {
  const searchParams = await props.searchParams;
  const params = await props.params;
  const workspace = await serverApiGet<Workspace>(`/workspaces/slug/${params.workspaceSlug}`);
  const page = pageNumber(searchParams);
  const [linksPage, summary] = await Promise.all([
    serverApiGet<Page<ShortLink>>(`/workspaces/${workspace.id}/links?${pageQuery(page)}`),
    serverApiGet<LinkSummary>(`/workspaces/${workspace.id}/links/summary`),
  ]);

  return (
    <section className="page-stack">
      <header className="page-head row">
        <div>
          <p className="eyebrow">Smart links</p>
          <h1>Trackable redirects</h1>
          <p>{workspace.name}</p>
        </div>
      </header>

      <div className="metric-row">
        <div className="metric-card">
          <span className="metric-label">Total links</span>
          <span className="metric-value">{summary.total}</span>
        </div>
        <div className="metric-card">
          <span className="metric-label">Active</span>
          <span className="metric-value">{summary.active}</span>
        </div>
        <div className="metric-card">
          <span className="metric-label">Total clicks</span>
          <span className="metric-value">{summary.clicks.toLocaleString()}</span>
        </div>
      </div>

      <LinksClient links={linksPage.items} workspaceId={workspace.id} />
      <Pager page={page} pageSize={PAGE_SIZE} total={linksPage.total} basePath={`/${workspace.slug}/links`} noun="links" />
    </section>
  );
}
