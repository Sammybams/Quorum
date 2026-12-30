import type { ReactNode } from "react";

/** Minutes are kept as plain text with "## Heading" and "- point" lines. Show them as headings and lists. */
export default function MinutesText({ text }: { text: string }) {
  const blocks: ReactNode[] = [];
  let points: string[] = [];
  const clean = (line: string) => line.replace(/\*\*(.+?)\*\*/g, "$1").trim();
  const closeList = () => {
    if (!points.length) return;
    blocks.push(
      <ul key={blocks.length}>
        {points.map((point, index) => (
          <li key={index}>{point}</li>
        ))}
      </ul>,
    );
    points = [];
  };
  for (const line of text.split("\n")) {
    const heading = /^#{1,6}\s+(.*)/.exec(line);
    const point = /^\s*[-*•]\s+(.*)/.exec(line);
    if (point) {
      points.push(clean(point[1]));
      continue;
    }
    closeList();
    if (heading) blocks.push(<h4 key={blocks.length}>{clean(heading[1])}</h4>);
    else if (line.trim()) blocks.push(<p key={blocks.length}>{clean(line)}</p>);
  }
  closeList();
  return <div className="minutes-text">{blocks}</div>;
}
