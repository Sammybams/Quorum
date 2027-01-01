"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import type { ReactNode } from "react";
import { useEffect, useRef, useState, use } from "react";

import ConfirmEmailBanner from "@/components/confirm-email-banner";
import NewsBell from "@/components/news-bell";
import ThemeToggle from "@/components/theme-toggle";
import { apiGet, apiPost } from "@/lib/api";
import { topicForPath } from "@/lib/help";
import { SESSION_CHANGED, can, clearSession, inWorkspace, initialsOf, readSession, renameWorkspace, saveSession, type QuorumSession, type QuorumWorkspace } from "@/lib/session";
import { useTwoStep } from "@/lib/two-step";

type NavItem = { label: string; icon: string; href: string };

// Grouped by what a student body does; a section with no title sits at the top.
const navSections: { title?: string; items: NavItem[] }[] = [
  { items: [{ label: "Dashboard", icon: "dashboard", href: "dashboard" }] },
  {
    title: "Community",
    items: [
      { label: "Members", icon: "group", href: "members" },
      { label: "Events", icon: "event", href: "events" },
      { label: "Announcements", icon: "campaign", href: "announcements" },
      { label: "Links", icon: "link", href: "links" },
    ],
  },
  {
    title: "Governance",
    items: [
      { label: "Meetings", icon: "groups_3", href: "meetings" },
      { label: "Tasks", icon: "checklist", href: "tasks" },
      { label: "Reports", icon: "analytics", href: "reports" },
    ],
  },
  {
    title: "Finance",
    items: [
      { label: "Dues", icon: "receipt_long", href: "dues" },
      { label: "Fundraising", icon: "payments", href: "campaigns" },
      { label: "Budgets", icon: "account_balance", href: "budgets" },
    ],
  },
  {
    title: "Workspace",
    items: [
      { label: "Integrations", icon: "hub", href: "settings/integrations" },
      { label: "Settings", icon: "settings", href: "settings/roles" },
      { label: "Help", icon: "help", href: "help" },
    ],
  },
];

// Doing any of these sends messages to people, so they can come from your own Google account.
const SENDS_THINGS = ["meetings.manage", "tasks.assign", "announcements.publish", "members.invite"];

export default function WorkspaceLayout(
  props: {
    children: ReactNode;
    params: Promise<{ workspaceSlug: string }>;
  }
) {
  const params = use(props.params);

  const {
    children
  } = props;

  const base = `/${params.workspaceSlug}`;
  const router = useRouter();
  const pathname = usePathname();
  const [session, setSession] = useState<QuorumSession | null>(null);
  const [workspaceOpen, setWorkspaceOpen] = useState(false);
  const [profileOpen, setProfileOpen] = useState(false);
  // Only matters on phones, where the navigation is tucked behind the Menu button.
  const [menuOpen, setMenuOpen] = useState(false);
  const sideNavRef = useRef<HTMLElement | null>(null);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);
  const mainRef = useRef<HTMLElement | null>(null);
  const workspaceMenuRef = useRef<HTMLDivElement | null>(null);
  const profileMenuRef = useRef<HTMLDivElement | null>(null);
  const { status: twoStep, refresh: recheckAccount } = useTwoStep(session !== null);
  const twoStepHref = `${base}/settings/two-step`;
  const workspaceName = session?.workspace_name || params.workspaceSlug;
  const pageGuide = topicForPath(pathname.slice(base.length + 1));
  const workspaceLabel = workspaceName.split("-").join(" ");
  const prefetchTargets = [
    `${base}/dashboard`,
    `${base}/members`,
    `${base}/events`,
    `${base}/meetings`,
    `${base}/campaigns`,
    `${base}/dues`,
    `${base}/budgets`,
    `${base}/reports`,
    `${base}/tasks`,
    `${base}/links`,
    `${base}/announcements`,
    `${base}/settings/roles`,
    `${base}/settings/workspace`,
    `${base}/settings/integrations`,
    `${base}/events/new`,
  ];

  useEffect(() => {
    const current = readSession();
    if (!current?.workspace_slug) {
      router.replace("/login");
      return;
    }
    setSession(current);
  }, [router, params.workspaceSlug]); // settings can move this association to a new address

  // Associations can change their web address. Anyone on the old one is moved to the same page on the new one.
  useEffect(() => {
    const address = params.workspaceSlug;
    let current = true;
    apiGet<{ slug: string; name: string }>(`/workspaces/slug/${address}`)
      .then((found) => {
        if (!current || found.slug === address) return;
        setSession(renameWorkspace(address, found));
        const { pathname: path, search, hash } = window.location;
        router.replace(`/${found.slug}${path.slice(address.length + 1)}${search}${hash}`);
      })
      .catch(() => undefined); // the page itself says what's wrong
    return () => {
      current = false;
    };
  }, [params.workspaceSlug, router]);

  useEffect(() => {
    prefetchTargets.forEach((href) => {
      router.prefetch(href);
    });
  }, [router, base]);

  useEffect(() => {
    setMenuOpen(false);
    setProfileOpen(false);
  }, [pathname]);

  useEffect(() => {
    const reread = () => setSession(readSession());
    window.addEventListener(SESSION_CHANGED, reread);
    return () => window.removeEventListener(SESSION_CHANGED, reread);
  }, []);

  useEffect(() => {
    if (!menuOpen) {
      return;
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMenuOpen(false);
        menuButtonRef.current?.focus();
      }
    }

    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [menuOpen]);

  useEffect(() => {
    function onPointerDown(event: PointerEvent) {
      const target = event.target as Node;
      if (workspaceMenuRef.current && !workspaceMenuRef.current.contains(target)) {
        setWorkspaceOpen(false);
      }
      if (profileMenuRef.current && !profileMenuRef.current.contains(target)) {
        setProfileOpen(false);
      }
      if (sideNavRef.current && !sideNavRef.current.contains(target)) {
        setMenuOpen(false);
      }
    }

    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setWorkspaceOpen(false);
        setProfileOpen(false);
      }
    }

    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);

    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, []);

  // The chosen link disappears with the menu, so move focus on to the page itself.
  function closeMenuAfterChoice() {
    if (!menuOpen) {
      return;
    }
    setMenuOpen(false);
    mainRef.current?.focus({ preventScroll: true });
  }

  const closeProfile = () => setProfileOpen(false);

  async function signOut() {
    try {
      // The proxy revokes the tokens in the cookies and clears them.
      await apiPost("/auth/logout", session?.refresh_token ? { refresh_token: session.refresh_token } : {});
    } catch {
      // Best effort logout; local signout still proceeds.
    }
    clearSession();
    router.push("/login");
  }

  function switchWorkspace(workspace: QuorumWorkspace) {
    if (!session) {
      return;
    }
    const nextSession = inWorkspace(session, workspace);
    saveSession(nextSession);
    setSession(nextSession);
    setWorkspaceOpen(false);
    router.push(`/${workspace.workspace_slug}/dashboard`);
  }

  const initials = initialsOf(session?.member_name);

  return (
    <div className="app-shell">
      <aside
        className={`side-nav ${menuOpen ? "menu-open" : ""}`}
        ref={sideNavRef}
        onBlur={(event) => {
          // Tabbing past the last item closes the menu so it never covers the focused control.
          if (event.relatedTarget && !event.currentTarget.contains(event.relatedTarget)) {
            setMenuOpen(false);
          }
        }}
      >
        <Link href={`${base}/dashboard`} className="brand-block" prefetch onClick={closeMenuAfterChoice}>
          <img className="brand-logo-img" src="/brand/quorum-icon-circle.svg" alt="" />
          <span className="brand-copy">
            <strong>Quorum</strong>
            <small title={workspaceLabel || "Student Body Admin"}>{workspaceLabel || "Student Body Admin"}</small>
          </span>
        </Link>

        <button
          type="button"
          className="menu-button"
          ref={menuButtonRef}
          aria-expanded={menuOpen}
          aria-controls="workspace-navigation"
          onClick={() => setMenuOpen((value) => !value)}
        >
          <span className="material-symbols-outlined" aria-hidden="true">
            {menuOpen ? "close" : "menu"}
          </span>
          Menu
        </button>

        <div className="side-nav-panel" id="workspace-navigation">
          <nav className="nav-list" aria-label="Workspace">
            {navSections.map((section) => (
              <div key={section.title || "home"} className="nav-section" role="group" aria-label={section.title}>
                {section.title ? <p className="nav-section-label">{section.title}</p> : null}
                {section.items.map((item) => {
                  const href = `${base}/${item.href}`;
                  // "Settings" covers every settings page except Integrations, which has its own entry.
                  const isActive =
                    item.href === "settings/roles"
                      ? pathname.startsWith(`${base}/settings/`) && !pathname.startsWith(`${base}/settings/integrations`)
                      : pathname === href || pathname.startsWith(`${href}/`);

                  return (
                    <Link
                      key={item.href}
                      className={`nav-item ${isActive ? "active" : ""}`}
                      href={href}
                      prefetch
                      onClick={closeMenuAfterChoice}
                      aria-current={isActive ? "page" : undefined}
                    >
                      <span className="material-symbols-outlined" aria-hidden="true">
                        {item.icon}
                      </span>
                      <span>{item.label}</span>
                    </Link>
                  );
                })}
              </div>
            ))}
          </nav>

          <div className="side-nav-actions">
            <Link href={`${base}/campaigns`} className="side-action primary" prefetch onClick={closeMenuAfterChoice}>
              <span className="material-symbols-outlined" aria-hidden="true">
                add
              </span>
              <span>New Campaign</span>
            </Link>
            <button type="button" className="side-action" onClick={signOut}>
              <span className="material-symbols-outlined" aria-hidden="true">
                logout
              </span>
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </aside>

      <div className="workspace-frame">
        <header className="topbar">
          <div className="workspace-switcher" ref={workspaceMenuRef}>
            <button
              type="button"
              className="workspace-pill"
              title={session?.workspace_name || params.workspaceSlug}
              aria-expanded={workspaceOpen}
              onClick={() => {
                setWorkspaceOpen((value) => !value);
                setProfileOpen(false);
              }}
            >
              <span className="material-symbols-outlined" aria-hidden="true">
                expand_more
              </span>
              <span className="workspace-pill-text">{workspaceLabel || params.workspaceSlug}</span>
            </button>
            {workspaceOpen ? (
              <div className="workspace-menu">
                {(session?.workspaces || []).length > 0 ? (
                  session?.workspaces?.map((workspace) => (
                    <button
                      key={workspace.workspace_slug}
                      type="button"
                      className={workspace.workspace_slug === params.workspaceSlug ? "active" : ""}
                      onClick={() => switchWorkspace(workspace)}
                    >
                      <span>
                        <strong>{workspace.workspace_name}</strong>
                        <small>{workspace.role}</small>
                      </span>
                      {workspace.workspace_slug === params.workspaceSlug ? (
                        <span className="material-symbols-outlined" aria-hidden="true">
                          check
                        </span>
                      ) : null}
                    </button>
                  ))
                ) : (
                  <p>Sign in again to load your communities.</p>
                )}
                {twoStep?.available ? (
                  <Link href="/register" className="workspace-menu-new">
                    <span className="material-symbols-outlined" aria-hidden="true">
                      add
                    </span>
                    Create another association
                  </Link>
                ) : null}
              </div>
            ) : null}
          </div>
          <div className="topbar-actions">
            <ThemeToggle compact />
            {session ? <NewsBell workspaceSlug={params.workspaceSlug} /> : null}
            <Link href={`${base}/events/new`} className="btn-secondary" prefetch>
              <span className="material-symbols-outlined" aria-hidden="true">
                add
              </span>
              Create Event
            </Link>
            <div className="profile-menu-wrap" ref={profileMenuRef}>
              <button
                type="button"
                className="avatar-chip"
                aria-label="Open profile menu"
                aria-expanded={profileOpen}
                onClick={() => {
                  setProfileOpen((value) => !value);
                  setWorkspaceOpen(false);
                }}
              >
                {initials}
              </button>
              {profileOpen ? (
                <div className="profile-menu">
                  <Link href={`${base}/settings/profile`} className="profile-menu-me" onClick={closeProfile} prefetch>
                    <span className="profile-avatar" aria-hidden="true">{initials}</span>
                    <span>
                      <strong>{session?.member_name || "Quorum user"}</strong>
                      <span className="profile-role">{session?.member_role || "Member"}</span>
                      <small>View your profile</small>
                    </span>
                  </Link>

                  {twoStep?.reviews_associations ? (
                    <Link href="/admin/verification" className="profile-menu-team">
                      <span className="material-symbols-outlined" aria-hidden="true">
                        verified
                      </span>
                      <span>
                        <strong>Check associations</strong>
                        <small>Quorum team only</small>
                      </span>
                    </Link>
                  ) : null}

                  <p>Your account</p>
                  <Link href={twoStepHref} onClick={closeProfile} prefetch>
                    <span className="material-symbols-outlined" aria-hidden="true">
                      shield_lock
                    </span>
                    Two-step sign-in
                    {twoStep?.available ? (
                      <span className={`status-pill ${twoStep.on ? "ok" : "pending"}`}>{twoStep.on ? "On" : "Off"}</span>
                    ) : null}
                  </Link>
                  {SENDS_THINGS.some((permission) => can(session, params.workspaceSlug, permission)) ? (
                    <Link href={`${base}/settings/my-google`} onClick={closeProfile} prefetch>
                      <span className="material-symbols-outlined" aria-hidden="true">
                        outgoing_mail
                      </span>
                      Google account
                    </Link>
                  ) : null}

                  <p>{workspaceLabel}</p>
                  <Link href={`${base}/settings/workspace`} onClick={closeProfile} prefetch>
                    <span className="material-symbols-outlined" aria-hidden="true">
                      apartment
                    </span>
                    Association settings
                  </Link>

                  <hr />
                  <Link href={pageGuide ? `${base}/help/${pageGuide.slug}` : `${base}/help`} onClick={closeProfile} prefetch>
                    <span className="material-symbols-outlined" aria-hidden="true">
                      help
                    </span>
                    {pageGuide ? "Help with this page" : "Help"}
                  </Link>
                  <button type="button" className="profile-menu-out" onClick={signOut}>
                    <span className="material-symbols-outlined" aria-hidden="true">
                      logout
                    </span>
                    Sign out
                  </button>
                </div>
              ) : null}
            </div>
          </div>
        </header>

        <main className="workspace-canvas" ref={mainRef} tabIndex={-1}>
          {twoStep?.confirm_email && session?.role_key === "owner" ? (
            <ConfirmEmailBanner email={twoStep.confirm_email} onRecheck={recheckAccount} />
          ) : null}
          {!twoStep?.confirm_email && twoStep?.required && !twoStep.on && pathname !== twoStepHref && pathname !== `${base}/settings/payouts` ? (
            <p className="status-note is-warning two-step-banner">
              Your account can change where your association&apos;s money goes, so it needs extra protection.{" "}
              <Link href={twoStepHref}>Turn on two-step sign-in</Link>
            </p>
          ) : null}
          {children}
        </main>
      </div>
    </div>
  );
}
