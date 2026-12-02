import { notFound, permanentRedirect } from "next/navigation";

import { getCampaignBySlug } from "@/lib/api/campaigns";

// Old platform-wide URL (/donate/{slug}). Campaign pages now live at /{workspace}/donate/{slug}.
export default async function LegacyDonateRedirect({ params }: { params: { campaignSlug: string } }) {
  const campaign = await getCampaignBySlug(params.campaignSlug);
  if (!campaign?.path) notFound();
  permanentRedirect(campaign.path);
}
