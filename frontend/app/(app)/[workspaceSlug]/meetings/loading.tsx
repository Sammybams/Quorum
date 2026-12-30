import { SkeletonHead, SkeletonRows } from "@/components/skeleton";

export default function MeetingsLoading() {
  return (
    <section className="page-stack" aria-busy="true">
      <span className="sr-only" role="status">
        Loading meetings
      </span>
      <SkeletonHead />
      <SkeletonRows />
    </section>
  );
}
