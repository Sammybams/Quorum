import { SkeletonHead, SkeletonLines } from "@/components/skeleton";

export default function MeetingLoading() {
  return (
    <section className="page-stack" aria-busy="true">
      <SkeletonHead />
      <section className="content-grid">
        <article className="panel-card skeleton-panel">
          <SkeletonLines lines={7} label="Loading meeting" />
        </article>
        <article className="panel-card skeleton-panel" aria-hidden="true">
          <SkeletonLines lines={5} />
        </article>
      </section>
    </section>
  );
}
