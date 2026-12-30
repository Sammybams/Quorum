import { SkeletonHead, SkeletonLines } from "@/components/skeleton";

export default function MeetingFormLoading() {
  return (
    <section className="page-stack schedule-meeting-page" aria-busy="true">
      <SkeletonHead />
      <article className="panel-card skeleton-panel">
        <SkeletonLines lines={8} />
      </article>
    </section>
  );
}
