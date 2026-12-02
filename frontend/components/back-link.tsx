import Link from "next/link";

/** "← Back to …" link shown above a page heading. */
export default function BackLink({ href, label }: { href: string; label: string }) {
  return (
    <Link href={href} className="back-link">
      <span className="material-symbols-outlined" aria-hidden="true">
        arrow_back
      </span>
      {label}
    </Link>
  );
}
