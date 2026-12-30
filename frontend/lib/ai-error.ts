/**
 * Older records stored the AI service's raw error (JSON) or a sentence naming it. Newer ones
 * store a plain sentence. Show that, or a neutral stand-in for the old ones.
 */
export function aiErrorText(message: string | null | undefined): string | null {
  if (!message) return null;
  const text = message.trim();
  const namesProvider = /anthropic|openai|\bxai\b|API key/i.test(text);
  return text.startsWith("{") || namesProvider ? "AI drafting wasn't available. Try again." : text;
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
