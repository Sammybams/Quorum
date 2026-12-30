import Link from "next/link";
import { Fragment } from "react";

/** Renders **bold** and [link](path) from lib/help.ts. Paths are inside the workspace unless they start with "/". */
export default function HelpText({ text, workspaceSlug }: { text: string; workspaceSlug: string }) {
  return (
    <>
      {text.split(/(\*\*[^*]+\*\*|\[[^\]]+\]\([^)]+\))/).map((part, index) => {
        const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
        if (link) {
          const path = link[2].replace("{workspace}", workspaceSlug);
          return (
            <Link key={index} href={path.startsWith("/") ? path : `/${workspaceSlug}/${path}`}>
              {link[1]}
            </Link>
          );
        }
        if (part.startsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
        return <Fragment key={index}>{part}</Fragment>;
      })}
    </>
  );
}
