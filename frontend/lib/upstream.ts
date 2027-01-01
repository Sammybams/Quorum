/**
 * Every call from the website's own server to the Quorum API goes through here (not for the browser).
 *
 * The API sleeps when unused, and the host's security check in front of it sometimes answers in its
 * place with a web page. Neither is an answer from Quorum, so neither may reach people as one.
 */

export const UNAVAILABLE = "QUORUM_UNAVAILABLE";
export const FORBIDDEN = "QUORUM_FORBIDDEN";
export const MISSING = "QUORUM_MISSING";
export const OFFLINE = "QUORUM_OFFLINE";

/** `digest` is the only part of a server error that reaches the browser in production. */
export class PageError extends Error {
  constructor(public digest: string, message: string = digest) {
    super(message);
  }
}

const WAITS = [500, 1500];
// Says who is calling. Passing on the visitor's browser name made these look like a browser being faked.
const USER_AGENT = "QuorumWeb/1.0";

/** The API explains a refusal in JSON, and a crash is a bare 500. Anything else came from something in front of it. */
function answeredByQuorum(res: Response) {
  return res.ok || res.status === 500 || (res.status >= 300 && res.status < 400) || (res.headers.get("content-type") || "").includes("application/json");
}

/**
 * Like fetch, but tries again when the API didn't answer, and throws UNAVAILABLE if it still doesn't.
 * A change is only sent again when the security check stopped it, because then it never arrived.
 */
export async function fetchQuorum(url: string, init: RequestInit = {}, timeout?: number): Promise<Response> {
  const headers = new Headers(init.headers);
  headers.set("user-agent", USER_AGENT);
  const reading = !init.method || init.method === "GET" || init.method === "HEAD";
  const signal = timeout ? AbortSignal.timeout(timeout) : undefined;
  let stopped = false;
  for (let attempt = 0; ; attempt += 1) {
    try {
      const res = await fetch(url, { ...init, headers, signal });
      if (answeredByQuorum(res)) return res;
      stopped = res.headers.get("cf-mitigated") === "challenge";
      // The reference the host needs to look a blocked request up. No address or token is logged.
      console.warn("Quorum API didn't answer", res.status, stopped ? "security check" : "", res.headers.get("cf-ray") || "");
      await res.body?.cancel();
    } catch (error) {
      stopped = false;
      console.warn("Quorum API unreachable", error instanceof Error ? error.name : "");
    }
    if (attempt >= WAITS.length || signal?.aborted || !(reading || stopped)) {
      throw new PageError(UNAVAILABLE, stopped || reading ? "not delivered" : "unknown");
    }
    await new Promise((resolve) => setTimeout(resolve, WAITS[attempt]));
  }
}
