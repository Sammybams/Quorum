import type { CSSProperties } from "react";

import {
  coverUrl,
  eventDateParts,
  eventTypeLabel,
  posterPalette,
} from "@/lib/event-format";

type Props = {
  title: string;
  slug: string;
  eventType?: string | null;
  startsAt?: string | null;
  venue?: string | null;
  hostName?: string | null;
  thumbnailUrl?: string | null;
  /** A local preview (data URL) shown before the cover is uploaded. */
  previewSrc?: string | null;
  className?: string;
};

/** The event's flyer: the uploaded cover, or a generated poster when there isn't one. */
export default function EventCover({
  title,
  slug,
  eventType,
  startsAt,
  venue,
  hostName,
  thumbnailUrl,
  previewSrc,
  className = "",
}: Props) {
  const src = previewSrc || coverUrl(thumbnailUrl);
  if (src) {
    return (
      <div className={`event-cover has-image ${className}`}>
        {/* eslint-disable-next-line @next/next/no-img-element -- covers come from the API, not the Next image pipeline */}
        <img src={src} alt={`${title} cover`} />
      </div>
    );
  }

  const { deep, bright, accent } = posterPalette(slug || title);
  const date = startsAt ? eventDateParts(startsAt) : null;
  const style = {
    "--poster-deep": deep,
    "--poster-bright": bright,
    "--poster-accent": accent,
  } as CSSProperties;

  return (
    <div
      className={`event-cover event-poster ${className}`}
      style={style}
      role="img"
      aria-label={`${title} poster`}
    >
      <span className="event-poster-glow" aria-hidden="true" />
      <span className="event-poster-ring" aria-hidden="true" />
      <div className="event-poster-inner">
        <div className="event-poster-top">
          <span className="event-poster-tag">{eventTypeLabel(eventType)}</span>
          {date ? (
            <span className="event-poster-date">
              <strong>{date.day}</strong>
              <small>{date.month}</small>
            </span>
          ) : null}
        </div>
        <h3 className="event-poster-title">{title || "Your event title"}</h3>
        <div className="event-poster-foot">
          {date ? (
            <span>
              {date.weekday}
              {date.time ? ` · ${date.time}` : ""}
            </span>
          ) : null}
          {venue ? <span>{venue}</span> : null}
          {hostName ? (
            <span className="event-poster-host">{hostName}</span>
          ) : null}
        </div>
      </div>
    </div>
  );
}
