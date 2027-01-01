import { redirect } from "next/navigation";

import { fetchQuorum } from "@/lib/upstream";

type ResolveResponse = {
  destination_url: string;
  click_count: number;
};

const API_URL = process.env.API_URL || process.env.NEXT_PUBLIC_API_BASE_URL || "http://localhost:8000/api/v1";

export default async function ShortLinkResolverPage(props: { params: Promise<{ slug: string }> }) {
  const params = await props.params;
  const res = await fetchQuorum(`${API_URL}/public/r/${params.slug}`, { cache: "no-store" }, 20_000);
  if (res.status === 410) {
    redirect(`/link-expired?slug=${params.slug}`);
  }
  if (!res.ok) {
    redirect("/");
  }
  const data = (await res.json()) as ResolveResponse;
  redirect(data.destination_url);
}
