/** Shown only when someone at Quorum has checked who the association is. */
export default function VerifiedBadge({ verified }: { verified?: boolean }) {
  if (!verified) return null;
  return (
    <span className="verified-badge" title="Quorum has checked that this association is who it says it is.">
      <span className="material-symbols-outlined" aria-hidden="true">
        verified
      </span>
      Verified
    </span>
  );
}
