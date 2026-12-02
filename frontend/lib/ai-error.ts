/**
 * Older records stored the raw Anthropic error body (JSON). Newer ones store a
 * plain sentence. Show the sentence, or a readable stand-in for the old JSON.
 */
export function aiErrorText(message: string | null | undefined): string | null {
  if (!message) return null;
  const text = message.trim();
  if (!text.startsWith("{")) return text;
  if (/credit balance/i.test(text)) {
    return "The Anthropic account behind this server is out of credits. Add credits in the Anthropic Console, then try again.";
  }
  return "The AI service returned an error.";
}

const MINUTES_STATUS: Record<string, string> = {
  draft: "Draft",
  generating: "Drafting with AI…",
  generated: "Drafted by AI",
  published: "Published",
  manual_draft: "Manual draft",
  generation_failed: "AI unavailable · manual draft",
};

export function minutesStatusLabel(status: string | null | undefined) {
  if (!status) return "Not started";
  return MINUTES_STATUS[status] || status.replace(/_/g, " ");
}
