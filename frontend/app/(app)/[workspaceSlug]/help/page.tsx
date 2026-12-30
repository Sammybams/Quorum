import type { Metadata } from "next";

import HelpHome from "@/components/help/help-home";

export const metadata: Metadata = { title: "Help | Quorum" };

export default async function HelpPage(props: { params: Promise<{ workspaceSlug: string }> }) {
  const { workspaceSlug } = await props.params;
  return <HelpHome workspaceSlug={workspaceSlug} />;
}
