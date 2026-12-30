// The public support address. Set NEXT_PUBLIC_SUPPORT_EMAIL once a real inbox exists; until then
// pages leave the contact link out rather than show an address nobody receives.
export const SUPPORT_EMAIL = (process.env.NEXT_PUBLIC_SUPPORT_EMAIL || "").trim();
