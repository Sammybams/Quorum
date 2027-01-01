/** Turn a name into the ending of a web address: "Chess Club" becomes "chess-club". Matches normalize_slug on the server. */
export function slugify(input: string) {
  return input
    .normalize("NFKD")
    .replace(/[\u0300-\u036f'’]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 80);
}

/** The same while someone is still typing, when a hyphen at the end may be on its way to being a word. */
export function slugifyTyping(input: string) {
  const slug = slugify(input);
  return slug && /[^a-zA-Z0-9]$/.test(input) ? `${slug}-` : slug;
}
