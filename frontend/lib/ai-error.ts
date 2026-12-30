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
