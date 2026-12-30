import { SkeletonHead, SkeletonLines } from "@/components/skeleton";

export default function WorkspaceLoading() {
  return (
    <section className="page-stack" aria-busy="true">
      <SkeletonHead />
      <section className="content-grid">
        <article className="panel-card skeleton-panel">
          <SkeletonLines lines={6} />
        </article>
        <article className="panel-card skeleton-panel" aria-hidden="true">
          <SkeletonLines lines={3} />
        </article>
      </section>
    </section>
  );
}
