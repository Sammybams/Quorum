"use client";

import QRCode from "qrcode";
import { FormEvent, useState } from "react";

import CodeField from "@/components/code-field";
import { SkeletonLines } from "@/components/skeleton";
import { apiPost } from "@/lib/api";
import { useTwoStep } from "@/lib/two-step";

type Setup = { secret: string; qr: string };
type Doing = "turn-on" | "turn-off" | "new-codes" | null;

export default function TwoStepPage() {
  const { status, failed, refresh } = useTwoStep();
  const [doing, setDoing] = useState<Doing>(null);
  const [setup, setSetup] = useState<Setup | null>(null);
  const [password, setPassword] = useState("");
  const [code, setCode] = useState("");
  const [recovery, setRecovery] = useState(false);
  const [codes, setCodes] = useState<string[] | null>(null);
  const [turnedOn, setTurnedOn] = useState(false); // codes from turning it on, not from replacing them
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function open(next: Doing) {
    setDoing(next);
    setSetup(null);
    setPassword("");
    setCode("");
    setRecovery(false);
    setError(null);
    setNotice(null);
  }

  function run(action: () => Promise<void>) {
    return async (event: FormEvent<HTMLFormElement>) => {
      event.preventDefault();
      setBusy(true);
      setError(null);
      try {
        await action();
      } catch (err) {
        setError(err instanceof Error ? err.message : "Something went wrong. Try again.");
      } finally {
        setBusy(false);
      }
    };
  }

  const start = run(async () => {
    const result = await apiPost<{ secret: string; app_link: string }, { password: string }>("/auth/two-step/setup", { password });
    // Drawn here in the browser, so the secret never goes to another service.
    const qr = await QRCode.toDataURL(result.app_link, { width: 400, margin: 2, errorCorrectionLevel: "M" });
    setSetup({ secret: result.secret, qr });
    setPassword("");
  });

  const finish = run(async () => {
    const result = await apiPost<{ recovery_codes: string[] }, { code: string }>("/auth/two-step/turn-on", { code });
    open(null);
    setTurnedOn(true);
    setCodes(result.recovery_codes);
    refresh();
  });

  const replaceCodes = run(async () => {
    const result = await apiPost<{ recovery_codes: string[] }, { password: string; code: string }>("/auth/two-step/recovery-codes", { password, code });
    open(null);
    setTurnedOn(false);
    setCodes(result.recovery_codes);
    refresh();
  });

  const turnOff = run(async () => {
    await apiPost("/auth/two-step/turn-off", { password, code });
    open(null);
    setNotice("Two-step sign-in is off.");
    refresh();
  });

  async function copyCodes() {
    try {
      await navigator.clipboard.writeText((codes || []).join("\n"));
      setCopied(true);
    } catch {
      setError("Your browser didn't allow copying. Download the codes or write them down.");
    }
  }

  function downloadCodes() {
    const text = `Quorum recovery codes\nEach one works once, if you don't have your phone.\n\n${(codes || []).join("\n")}\n`;
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = "quorum-recovery-codes.txt";
    anchor.click();
    URL.revokeObjectURL(url);
  }

  const passwordField = (
    <label>
      Your Quorum password
      <input type="password" autoComplete="current-password" value={password} onChange={(event) => setPassword(event.target.value)} required />
    </label>
  );
  const problem = error ? (
    <p className="form-error" role="alert">
      {error}
    </p>
  ) : null;
  const cancel = (
    <button type="button" className="btn-ghost" onClick={() => open(null)} disabled={busy}>
      Cancel
    </button>
  );

  const reached = codes ? 3 : setup ? 2 : 1;
  const progress = (
    <ol className="two-step-progress" aria-label="Steps">
      {["Confirm it's you", "Connect your phone", "Save recovery codes"].map((step, index) => (
        <li key={step} className={index < reached ? "is-reached" : undefined} aria-current={index + 1 === reached ? "step" : undefined}>
          {step}
        </li>
      ))}
    </ol>
  );

  return (
    <section className="page-stack account-page two-step-page">
      <header className="page-head">
        <p className="eyebrow">Your account</p>
        <h1>Two-step sign-in</h1>
        <p>After your password, Quorum asks for a code from your phone. Someone who learns your password still can&apos;t get in.</p>
      </header>

      {notice ? (
        <p className="status-note" role="status">
          {notice}
        </p>
      ) : null}

      <article className="panel-card">
        {codes ? (
          <>
            {turnedOn ? progress : null}
            <h2>Save your recovery codes</h2>
            <p>
              If you lose your phone, one of these gets you in. Each works once. Keep them somewhere safe that isn&apos;t your
              phone. You won&apos;t see them again.
            </p>
            <ul className="recovery-codes">
              {codes.map((item) => (
                <li key={item}>{item}</li>
              ))}
            </ul>
            {problem}
            <div className="form-actions">
              <button type="button" className="btn-secondary" onClick={copyCodes}>
                {copied ? "Copied" : "Copy"}
              </button>
              <button type="button" className="btn-secondary" onClick={downloadCodes}>
                Download
              </button>
              <button
                type="button"
                className="btn-primary"
                onClick={() => {
                  setCodes(null);
                  setCopied(false);
                  setError(null);
                  setNotice("Two-step sign-in is on. Keep your recovery codes safe.");
                }}
              >
                I&apos;ve saved them
              </button>
            </div>
          </>
        ) : !status ? (
          failed ? <p className="form-error">We couldn&apos;t load this. Refresh the page to try again.</p> : <SkeletonLines />
        ) : !status.available ? (
          <>
            <h2>Not in the demo</h2>
            <p>Everyone shares this demo account, so two-step sign-in is switched off here. Create your own workspace to use it.</p>
          </>
        ) : doing === "turn-on" && setup ? (
          <>
            {progress}
            <h2>Connect your phone</h2>
            <ol className="two-step-steps">
              <li>
                Install an authenticator app on your phone, such as Google Authenticator or Microsoft Authenticator. It&apos;s free.
              </li>
              <li>In the app, add an account and scan this picture.</li>
            </ol>
            <img className="two-step-qr" src={setup.qr} width={200} height={200} alt="QR code to scan with your authenticator app" />
            <details>
              <summary>Can&apos;t scan it?</summary>
              <p>On this phone, or if the camera won&apos;t work, choose to type a key in the app and enter this:</p>
              <code className="two-step-key">{setup.secret.match(/.{1,4}/g)?.join(" ")}</code>
            </details>
            <form className="form-stack" onSubmit={finish}>
              <CodeField value={code} onChange={setCode} hint="Enter the code the app now shows for Quorum." />
              {problem}
              <div className="form-actions">
                {cancel}
                <button type="submit" className="btn-primary" disabled={busy}>
                  {busy ? "Checking…" : "Turn on"}
                </button>
              </div>
            </form>
          </>
        ) : doing === "turn-on" ? (
          <form className="form-stack" onSubmit={start}>
            {progress}
            <h2>Confirm it&apos;s you</h2>
            {passwordField}
            {problem}
            <div className="form-actions">
              {cancel}
              <button type="submit" className="btn-primary" disabled={busy}>
                {busy ? "Checking…" : "Continue"}
              </button>
            </div>
          </form>
        ) : doing === "new-codes" ? (
          <form className="form-stack" onSubmit={replaceCodes}>
            <h2>Get new recovery codes</h2>
            <p>Your old recovery codes will stop working.</p>
            {passwordField}
            <CodeField value={code} onChange={setCode} />
            {problem}
            <div className="form-actions">
              {cancel}
              <button type="submit" className="btn-primary" disabled={busy}>
                {busy ? "Checking…" : "Get new codes"}
              </button>
            </div>
          </form>
        ) : doing === "turn-off" ? (
          <form className="form-stack" onSubmit={turnOff}>
            <h2>Turn off two-step sign-in</h2>
            <p>
              Your password alone will open your account.
              {status.required ? " You won't be able to change the bank account or hand over the workspace until you turn it on again." : ""}
            </p>
            {passwordField}
            <CodeField key={recovery ? "recovery" : "app"} value={code} onChange={setCode} recovery={recovery} />
            <button
              type="button"
              className="btn-ghost"
              onClick={() => {
                setRecovery((value) => !value);
                setCode("");
              }}
            >
              {recovery ? "Use my authenticator app" : "I don't have my phone"}
            </button>
            {problem}
            <div className="form-actions">
              {cancel}
              <button type="submit" className="btn-primary" disabled={busy}>
                {busy ? "Turning off…" : "Turn off"}
              </button>
            </div>
          </form>
        ) : status.on ? (
          <>
            <div className="two-step-hero is-on">
              <span className="material-symbols-outlined" aria-hidden="true">
                verified_user
              </span>
              <div>
                <span className="status-pill ok">On</span>
                <h2>Your account is protected</h2>
                <p>
                  {status.recovery_codes_left === 0
                    ? "You have no recovery codes left. Get new ones in case you lose your phone."
                    : `You have ${status.recovery_codes_left} recovery ${status.recovery_codes_left === 1 ? "code" : "codes"} left, in case you lose your phone.`}
                </p>
              </div>
            </div>
            <p className="muted-copy">Changing phones? Turn this off, then turn it on again with the new one.</p>
            <div className="form-actions">
              <button type="button" className="btn-ghost" onClick={() => open("turn-off")}>
                Turn off
              </button>
              <button type="button" className="btn-secondary" onClick={() => open("new-codes")}>
                Get new recovery codes
              </button>
            </div>
          </>
        ) : (
          <>
            <div className="two-step-hero">
              <span className="material-symbols-outlined" aria-hidden="true">
                shield_lock
              </span>
              <div>
                <span className="status-pill pending">Off</span>
                <h2>Only your password protects your account</h2>
                <p>
                  {status.required
                    ? "You can change the bank account or hand over the workspace, so your account needs this first."
                    : "Add a second lock. It takes about two minutes."}
                </p>
              </div>
            </div>
            <ol className="two-step-how">
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">install_mobile</span>
                <strong>Get a free app</strong>
                <span>Google Authenticator or Microsoft Authenticator, on your phone.</span>
              </li>
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">qr_code_scanner</span>
                <strong>Scan a picture</strong>
                <span>We show it here. The app then gives you a new code every 30 seconds.</span>
              </li>
              <li>
                <span className="material-symbols-outlined" aria-hidden="true">key</span>
                <strong>Save your spare codes</strong>
                <span>They let you in if you ever lose your phone.</span>
              </li>
            </ol>
            <div className="form-actions">
              <button type="button" className="btn-primary" onClick={() => open("turn-on")}>
                Turn on two-step sign-in
              </button>
            </div>
            <p className="muted-copy">Your other phones and computers will be signed out.</p>
          </>
        )}
      </article>
    </section>
  );
}
