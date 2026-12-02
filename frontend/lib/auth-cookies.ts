// Server-only: names and options for the httpOnly cookies that hold the sign-in tokens.
// The browser never sees the tokens; /api/backend attaches them to API calls.

export const ACCESS_COOKIE = "quorum_access_token";
export const REFRESH_COOKIE = "quorum_refresh_token";
// Only the proxy's auth routes need the refresh token, so the browser sends it nowhere else.
export const REFRESH_COOKIE_PATH = "/api/backend/auth";

const ACCESS_MAX_AGE = Number(process.env.ACCESS_TOKEN_TTL_SECONDS || 60 * 60 * 24);
const REFRESH_MAX_AGE = Number(process.env.REFRESH_TOKEN_TTL_SECONDS || 60 * 60 * 24 * 30);

type CookieJar = {
  set: (options: { name: string; value: string; httpOnly: boolean; secure: boolean; sameSite: "lax" | "strict"; path: string; maxAge: number }) => unknown;
};

export function setAuthCookies(jar: CookieJar, tokens: { access_token?: string; refresh_token?: string }, secure: boolean) {
  if (tokens.access_token) {
    jar.set({ name: ACCESS_COOKIE, value: tokens.access_token, httpOnly: true, secure, sameSite: "lax", path: "/", maxAge: ACCESS_MAX_AGE });
  }
  if (tokens.refresh_token) {
    jar.set({
      name: REFRESH_COOKIE,
      value: tokens.refresh_token,
      httpOnly: true,
      secure,
      sameSite: "strict",
      path: REFRESH_COOKIE_PATH,
      maxAge: REFRESH_MAX_AGE,
    });
  }
}

export function clearAuthCookies(jar: CookieJar, secure: boolean) {
  jar.set({ name: ACCESS_COOKIE, value: "", httpOnly: true, secure, sameSite: "lax", path: "/", maxAge: 0 });
  jar.set({ name: REFRESH_COOKIE, value: "", httpOnly: true, secure, sameSite: "strict", path: REFRESH_COOKIE_PATH, maxAge: 0 });
}
