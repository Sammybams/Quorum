import { PageProblem } from "@/components/page-problem";

export default function WorkspaceNotFound() {
  return (
    <PageProblem icon="search_off" title="We couldn't find that">
      It may have been deleted, or it belongs to a workspace you&apos;re not in. Choose a page from the menu to carry on.
    </PageProblem>
  );
}
