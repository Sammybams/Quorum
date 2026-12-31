// Takes the guide's screenshots with Chrome. See README.md.
import { execFileSync, spawn } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const APP = "http://localhost:3012";
const CHROME = process.env.CHROME || "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome";
const OUT = join(dirname(fileURLToPath(import.meta.url)), "../../frontend/public/help");
const SITE = "quorum-taupe.vercel.app"; // the address shown in the pictures
const SLUG = "engineering-faculty-council-demo";
const WIDTH = 1280;
const HEIGHT = 800;

// "css" or "css|text". `mark` is in the same order as `points` in frontend/lib/help.ts.
// `top` scrolls that element into the middle first; `height` makes a taller picture.
const SHOTS = [
  { name: "dashboard", path: "dashboard", mark: [".side-nav a|Members", ".workspace-pill-text", ".avatar-chip"] },
  { name: "members", path: "members", mark: ["button|Invite", "button|Export CSV", 'input[name="q"]'] },
  { name: "invite", path: "members", click: ["button|Invite"], mark: ["button|Generate link", '.form-stack input[type="email"]', "button|Send invitation"] },
  { name: "roles", path: "settings/roles", mark: [".role-card", ".settings-editor-card input", ".settings-editor-card label|members.view"] },
  { name: "dues", path: "dues?open=1", height: 1000, mark: ["button|Edit", "input[placeholder='Search name or email']", "button|Not paid", "button|Mark paid"] },
  { name: "dues-new", path: "dues", click: ["button|New dues"], mark: [".modal-card input", "button|Create dues"] },
  { name: "payouts", path: "settings/payouts", mark: ["form select", "input[placeholder='10 digits']", "button|Check account"] },
  { name: "campaigns", height: 1000, path: "campaigns", mark: ["button|New Campaign", "button|Copy link", "button|Add funding stream"] },
  { name: "budgets", height: 1060, path: "budgets", mark: ["button|New budget", "button|Log spend", "button|Add line"] },
  { name: "event-new", path: "events/new", mark: ["main form input", ".event-admin-cover-actions > *", "button[type=submit]|Create"] },
  { name: "event", path: "events/{event}", mark: ["button|Edit details", "button|Copy link", "input[placeholder='Search name or email']"] },
  { name: "meeting-new", path: "meetings/new", height: 1180, mark: ["main form input", "main fieldset label|Create a Google Meet link", "main fieldset label|Choose people"] },
  { name: "meeting", height: 1000, path: "meetings/{meeting}", click: ["summary|Transcript"], mark: [".transcript-card button|Upload a file", "button|Draft minutes with AI", "button|Write them myself"] },
  { name: "announcements", path: "announcements", mark: ["main form input", "main form label|Who should see it", "main form button[type=submit]"] },
  { name: "links", path: "links", mark: ["button|New Link", "main table button"] },
  { name: "reports", height: 1000, path: "reports", mark: ["button|Semester", "button|Generate audit report", "h2|eports"] },
  { name: "workspace", path: "settings/workspace", mark: ["main form input", "button|Save settings", "h2|Transfer"] },
  { name: "integrations", path: "settings/integrations", mark: ["button|Continue with Google", "button|Connect"] },
  { name: "pay-page", path: "/{slug}/pay/{cycle}", online: true, mark: ["main p, main span, main small|Paid to", "input[type=email]", "button|Pay"] },
];

const only = process.argv.slice(2);
const profile = mkdtempSync(join(tmpdir(), "help-shots-"));
const chrome = spawn(CHROME, ["--headless=new", "--remote-debugging-port=9333", `--user-data-dir=${profile}`, "--hide-scrollbars", "--no-first-run", "about:blank"], { stdio: "ignore" });
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function connect() {
  let reason;
  for (let attempt = 0; attempt < 100; attempt += 1) {
    try {
      const pages = await (await fetch("http://127.0.0.1:9333/json")).json();
      const socket = new WebSocket(pages.find((page) => page.type === "page").webSocketDebuggerUrl);
      await new Promise((resolve, reject) => Object.assign(socket, { onopen: resolve, onerror: reject }));
      let id = 0;
      const waiting = new Map();
      socket.onmessage = ({ data }) => {
        const message = JSON.parse(data);
        waiting.get(message.id)?.(message);
        waiting.delete(message.id);
      };
      return (method, params = {}) =>
        new Promise((resolve, reject) => {
          id += 1;
          waiting.set(id, (message) => (message.error ? reject(new Error(`${method}: ${message.error.message}`)) : resolve(message.result)));
          socket.send(JSON.stringify({ id, method, params }));
        });
    } catch (error) {
      reason = error;
      await sleep(200);
    }
  }
  throw new Error("Couldn't connect to Chrome", { cause: reason });
}

// Runs inside the page.
const HELPERS = `
  window.__find = (spec) => {
    const [css, text = ""] = spec.split("|");
    const seen = [...document.querySelectorAll(css)].filter((el) => el.getClientRects().length);
    if (!text) return seen[0];
    const want = text.toLowerCase();
    const words = (el) => (el.innerText || el.value || el.getAttribute("aria-label") || "").trim().toLowerCase();
    return seen.find((el) => words(el) === want) || seen.find((el) => words(el).includes(want));
  };
  window.__mark = (specs) => specs.filter((spec, index) => {
    const el = window.__find(spec);
    if (!el) return true;
    // Headings and paragraphs are as wide as their column, so measure their words instead.
    const words = document.createRange();
    words.selectNodeContents(el);
    const isText = /^(H\\d|P|SPAN)$/.test(el.tagName);
    const box = (isText ? words : el).getBoundingClientRect();
    const dot = document.createElement("div");
    dot.textContent = index + 1;
    const left = Math.min(Math.max(box.right + (isText ? 4 : -15), 4), innerWidth - 32), top = Math.min(Math.max(box.top - 15, 4), innerHeight - 32);
    dot.style.cssText = "position:fixed;z-index:99999;width:28px;height:28px;border-radius:50%;background:#b91c1c;color:#fff;font:600 15px/28px Inter,sans-serif;text-align:center;box-shadow:0 0 0 3px #fff,0 2px 8px rgba(0,0,0,.4);left:" + left + "px;top:" + top + "px";
    document.body.append(dot);
    return box.top < 0 || box.top > innerHeight - 10;
  });
`;

const SHOW_REAL_ADDRESS = `
  for (let walk = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT), node; (node = walk.nextNode()); )
    node.data = node.data.replace("http://localhost:3012", "https://${SITE}").replace("localhost:3012", "${SITE}");
`;

const problems = [];
try {
  const send = await connect();
  const run = async (expression) => {
    const { result, exceptionDetails } = await send("Runtime.evaluate", { expression, awaitPromise: true, returnByValue: true });
    if (exceptionDetails) throw new Error(exceptionDetails.exception?.description || exceptionDetails.text);
    return result.value;
  };
  const until = async (expression, what) => {
    for (let attempt = 0; attempt < 75; attempt += 1) {
      if (await run(expression).catch(() => false)) return;
      await sleep(200);
    }
    throw new Error(`Timed out waiting for ${what}`);
  };
  const open = async (url) => {
    await send("Page.navigate", { url });
    await sleep(500);
    await until("document.readyState === 'complete'", url);
    await run(HELPERS);
  };
  let token = "";
  // Called from here, not from the page: the app's pages may only talk to their own address.
  const api = async (path, body, method = body ? "POST" : "GET") => {
    const response = await fetch(`http://localhost:8012/api/v1${path}`, {
      method, headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` }, body: body && JSON.stringify(body),
    });
    if (!response.ok) throw new Error(`${path} ${response.status} ${await response.text()}`);
    return response.json();
  };

  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: HEIGHT, deviceScaleFactor: 1.5, mobile: false });
  await open(`${APP}/login`);
  await until(`!!window.__find("button|Explore demo")`, "the demo button");
  await run(`window.__find("button|Explore demo").click()`);
  await until(`location.pathname.includes("/dashboard")`, "the dashboard");

  token = (await api("/auth/demo-login", {})).access_token;
  const workspace = (await api(`/workspaces/slug/${SLUG}`)).id;
  const first = async (path) => {
    const list = await api(`/workspaces/${workspace}/${path}`);
    return (list.items || list)[0].id;
  };
  const ids = { slug: SLUG, cycle: await first("dues-cycles"), event: await first("events"), meeting: await first("meetings?when=past") };

  let online = false;
  for (const shot of SHOTS.filter(({ name }) => !only.length || only.includes(name))) {
    if (shot.online && !online) {
      await api(`/workspaces/${workspace}/payout-account`, { bank_id: 1, account_number: "0123456789", password: "any" }, "PUT").catch((error) => problems.push(error.message));
      online = true;
    }
    const path = shot.path.replace(/\{(\w+)\}/g, (_, key) => ids[key]);
    try {
      await send("Emulation.setDeviceMetricsOverride", { width: WIDTH, height: shot.height || HEIGHT, deviceScaleFactor: 1.5, mobile: false });
      await open(path.startsWith("/") ? APP + path : `${APP}/${SLUG}/${path}`);
      for (const spec of [...(shot.click || []), shot.mark[0]]) {
        await until(`!!window.__find(${JSON.stringify(spec)})`, spec);
        if (shot.click?.includes(spec)) await run(`window.__find(${JSON.stringify(spec)}).click()`);
      }
      await sleep(800);
      await until(`!/Loading|Checking…/.test(document.body.innerText)`, "the page to finish loading");
      await run("document.activeElement?.blur()");
      await run(SHOW_REAL_ADDRESS);
      // Otherwise a picture can catch colours halfway between light and dark.
      await run(`document.head.insertAdjacentHTML("beforeend", "<style>*, *::before, *::after { transition: none !important; }</style>")`);
      if (shot.top) await run(`window.__find(${JSON.stringify(shot.top)}).scrollIntoView({ block: "center" })`);
      await sleep(200);
      const missed = await run(`window.__mark(${JSON.stringify(shot.mark)})`);
      if (missed.length) problems.push(`${shot.name}: not in the picture: ${missed.join(", ")}`);
      for (const theme of ["light", "dark"]) {
        // Use the switch where there is one, so its picture matches the theme.
        await run(`(() => { const root = document.documentElement, toggle = document.querySelector(".theme-toggle");
          if (root.dataset.theme !== "${theme}" && toggle) toggle.click();
          root.dataset.theme = root.style.colorScheme = "${theme}"; })()`);
        await sleep(350);
        const { data } = await send("Page.captureScreenshot", { format: "png" });
        const png = join(profile, "shot.png");
        writeFileSync(png, Buffer.from(data, "base64"));
        execFileSync("cwebp", ["-quiet", "-q", "80", png, "-o", join(OUT, `${shot.name}-${theme}.webp`)]);
      }
    } catch (error) {
      problems.push(`${shot.name}: ${error.message}`);
    }
  }
} finally {
  chrome.kill();
  await sleep(500);
  rmSync(profile, { recursive: true, force: true });
}
console.log(problems.length ? problems.join("\n") : "All pictures taken.");
process.exitCode = problems.length ? 1 : 0;
