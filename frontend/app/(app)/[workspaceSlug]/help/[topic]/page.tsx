import type { Metadata } from "next";
import { notFound } from "next/navigation";

import HelpArticle from "@/components/help/help-article";
import { findTopic } from "@/lib/help";

type Props = { params: Promise<{ workspaceSlug: string; topic: string }> };

export async function generateMetadata(props: Props): Promise<Metadata> {
  const topic = findTopic((await props.params).topic);
  return { title: topic ? `${topic.title} | Quorum help` : "Help | Quorum" };
}

export default async function HelpTopicPage(props: Props) {
  const { workspaceSlug, topic: slug } = await props.params;
  if (!findTopic(slug)) notFound();
  return <HelpArticle workspaceSlug={workspaceSlug} slug={slug} />;
}
