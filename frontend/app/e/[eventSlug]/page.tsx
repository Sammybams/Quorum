import { notFound, permanentRedirect } from "next/navigation";

import { getEventBySlug } from "@/lib/api/events";

// Old platform-wide URL (/e/{slug}). Event pages now live at /{workspace}/e/{slug}.
export default async function LegacyEventRedirect(props: { params: Promise<{ eventSlug: string }> }) {
  const params = await props.params;
  const event = await getEventBySlug(params.eventSlug);
  if (!event?.path) notFound();
  permanentRedirect(event.path);
}
