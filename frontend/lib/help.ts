/**
 * The in-app user guide. Pages in app/(app)/[workspaceSlug]/help render this file, so changing the
 * guide means editing the text here. Screenshots are retaken with scripts/help-screenshots.
 *
 * Text can use **bold** for things on screen and [words](path) for links. Paths are inside the
 * workspace ("dues", "help/members#invite").
 */

export type HelpShot = {
  /** public/help/<name>-light.webp and <name>-dark.webp */
  name: string;
  /** Only when it isn't 800; matches `height` in capture.mjs. */
  height?: number;
  alt: string;
  /** What the numbered markers in the picture point at, in order. */
  points: string[];
};

export type HelpTask = {
  id: string;
  title: string;
  /** Permission needed to do this. Left out when anyone in the workspace can. */
  needs?: string;
  intro?: string;
  steps: string[];
  /** Other words people might search for. */
  keywords?: string;
  note?: string;
  shot?: HelpShot;
};

export type HelpTopic = {
  slug: string;
  title: string;
  group: string;
  icon: string;
  summary: string;
  /** The page this guide is about, for the "Open" button and "Guide for this page". */
  page?: { path: string; label: string };
  tasks: HelpTask[];
};

export const HELP_GROUPS = ["Getting around", "People", "Money", "Activities", "Settings", "Troubleshooting"];

export const HELP_TOPICS: HelpTopic[] = [
  {
    slug: "finding-your-way",
    title: "Find your way around",
    group: "Getting around",
    icon: "explore",
    summary: "The menu, the dashboard, switching workspaces and dark mode.",
    page: { path: "dashboard", label: "Open Dashboard" },
    tasks: [
      {
        id: "layout",
        title: "What's on the screen",
        steps: [
          "Use the **menu** to move between pages. On a phone, tap **Menu** at the top to open it.",
          "The **Dashboard** shows members, dues, events and recent activity. Click any number to open that page.",
          "Click your **initials** at the top right for your settings, this guide and **Sign out**.",
        ],
        shot: {
          name: "dashboard",
          alt: "The dashboard with the menu, workspace name and profile button marked",
          points: ["The menu", "The workspace you're in", "Your profile menu"],
        },
      },
      {
        id: "switch",
        title: "Switch to another workspace",
        intro: "One account can belong to several associations.",
        steps: ["Click the **workspace name** at the top of the page.", "Choose the workspace you want."],
      },
      {
        id: "dark-mode",
        title: "Change to light or dark mode",
        keywords: "theme night",
        steps: ["Click the **sun or moon switch** at the top right. Your choice is remembered on that device."],
      },
    ],
  },
  {
    slug: "members",
    title: "Members and invitations",
    group: "People",
    icon: "group",
    summary: "Invite people, change someone's role, remove past officers and export the list.",
    page: { path: "members", label: "Open Members" },
    tasks: [
      {
        id: "invite",
        title: "Invite one person by email",
        keywords: "add a new member",
        needs: "members.invite",
        steps: [
          "Open [Members](members) and click **Invite**.",
          "Enter their email and choose a role. [What each role can do](help/roles#who-can).",
          "Add a personal note if you like, then click **Send invitation**.",
        ],
        note: "The link in the email works for 72 hours. If the email doesn't arrive, use **Copy invite link** next to their name under Pending invitations and send it yourself.",
        shot: {
          name: "invite",
          alt: "The Invite members window",
          points: ["Create a join link for a group", "The person's email", "Send the invitation"],
        },
      },
      {
        id: "join-link",
        title: "Invite many people with one link",
        keywords: "add new members whatsapp join",
        needs: "members.invite",
        steps: [
          "Open [Members](members) and click **Invite**.",
          "Choose the role everyone should get, then click **Generate link**.",
          "Click **Copy link** and share it in your group chat.",
        ],
        note: "Anyone with the link can join with that role, so choose **Core Member** for a link you share widely. Core Member links work for 30 days and other roles for 7. Click **Turn off** next to a link to stop it sooner. You can only give roles that can do no more than yours.",
      },
      {
        id: "find",
        title: "Find a member",
        steps: [
          "Open [Members](members).",
          "Type a name or email in the search box and click **Search**.",
          "The **Current dues** column shows whether they've paid your newest dues.",
        ],
        shot: {
          name: "members",
          alt: "The member registry",
          points: ["Invite people", "Download the list", "Search by name or email"],
        },
      },
      {
        id: "change-role",
        title: "Change someone's role",
        keywords: "promote demote make secretary officer admin",
        needs: "members.edit",
        steps: [
          "Open [Members](members) and click **Change role** next to the person.",
          "Choose the new role, then click **Save role**. It applies straight away.",
        ],
        note: "You can only give roles that can do no more than yours. If the new role can't invite people, invitations they sent and all your join links stop working, so make a new link if you still need one.",
      },
      {
        id: "remove-member",
        title: "Remove a member or past officer",
        keywords: "delete kick leave graduate former officer revoke access",
        needs: "members.remove",
        steps: [
          "Open [Members](members) and find the person.",
          "Click **Remove**, then **Remove member** to confirm.",
        ],
        note: "They lose access straight away, even where they're already signed in. Their dues, payments and attendance stay in your records. To bring them back, [invite them again](help/members#invite) by email. A join link won't work for them.",
      },
      {
        id: "export",
        title: "Download the member list",
        steps: ["Open [Members](members) and click **Export CSV**.", "Open the file in Excel or Google Sheets."],
      },
    ],
  },
  {
    slug: "roles",
    title: "Roles and permissions",
    group: "People",
    icon: "admin_panel_settings",
    summary: "Who can do what in your workspace, and how to make your own roles.",
    page: { path: "settings/roles", label: "Open Roles" },
    tasks: [
      {
        id: "create-role",
        title: "Create a role",
        keywords: "permission permissions treasurer admin",
        needs: "roles.manage",
        intro: "For example, a Treasurer who can manage dues but not settings.",
        steps: [
          "Open [Roles & permissions](settings/roles).",
          "Under **Create role**, enter a name and a short description.",
          "Tick what the role should be able to do, then click **Create role**.",
          "Choose the new role the next time you [invite someone](help/members#invite).",
        ],
        note: "Give people only what they need. **billing.manage** lets someone change the bank account your dues are paid into.",
        shot: {
          name: "roles",
          alt: "The Roles and permissions page",
          points: ["Your workspace's roles", "Name the new role", "Choose what it can do"],
        },
      },
      {
        id: "edit-role",
        title: "Change what a role can do",
        needs: "roles.manage",
        steps: [
          "Open [Roles & permissions](settings/roles) and click the role.",
          "Tick or untick permissions, then click **Save role**.",
        ],
        note: "People may need to sign out and back in before this guide shows their new permissions.",
      },
    ],
  },
  {
    slug: "dues",
    title: "Dues",
    group: "Money",
    icon: "receipt_long",
    summary: "Set dues for a session, record payments and see who hasn't paid.",
    page: { path: "dues", label: "Open Dues" },
    tasks: [
      {
        id: "create-cycle",
        title: "Set dues for a session",
        keywords: "create new dues cycle levy fee",
        needs: "dues.manage",
        intro: "One set of dues is one round of payments, such as “2026 Session Dues”. You can have several open at once.",
        steps: [
          "Open [Dues](dues) and click **New dues**.",
          "Enter the name, the amount each member pays and a due date if there is one.",
          "Click **Create dues**. The next window shows how members can pay.",
        ],
        note: "Everyone on your [Members](members) page owes it, and people who join later are added automatically.",
        shot: {
          name: "dues-new",
          alt: "The New dues window",
          points: ["Name the dues", "Save it"],
        },
      },
      {
        id: "edit-close",
        title: "Edit, close or reopen dues",
        keywords: "change amount deadline stop collecting end",
        needs: "dues.manage",
        steps: [
          "Open [Dues](dues) and click the dues.",
          "Click **Edit** to change the name, amount or due date.",
          "Click **Close dues** to stop members paying online, or **Reopen** to start again.",
        ],
        note: "The amount is fixed once a payment is recorded. Dues stay open after their due date until you close them, and closing one doesn't affect the others.",
      },
      {
        id: "record",
        title: "Record cash or a bank transfer",
        keywords: "record a payment manually mark as paid receipt",
        needs: "dues.confirm_payment",
        steps: [
          "Open [Dues](dues) and click the dues.",
          "Find the member and click **Mark paid**.",
          "Choose how they paid, add a reference if you have one, then click **Save as paid**.",
        ],
        shot: {
          name: "dues",
          height: 1000,
          alt: "One set of dues, opened",
          points: ["Edit or close these dues", "Search for a member", "Show only people who haven't paid", "Record a payment"],
        },
      },
      {
        id: "unpaid",
        title: "See who hasn't paid",
        keywords: "unpaid defaulters owing debtors",
        steps: ["Open [Dues](dues) and click the dues.", "Click the **Not paid** filter above the member list."],
        note: "On your newest dues, **Remind people who haven't paid** writes an announcement to them for you to check and send.",
      },
      {
        id: "share-link",
        title: "Let members pay online",
        intro: "Your workspace owner has to [add your bank account](help/online-payments#add-account) first.",
        steps: [
          "Open [Dues](dues) and click the dues.",
          "Under **How members pay**, click **Copy payment link** or **QR code**.",
          "Share it. Each member enters their email, pays, and is marked as paid automatically.",
        ],
      },
      {
        id: "confirm",
        title: "Confirm a pending payment",
        needs: "dues.confirm_payment",
        steps: [
          "Open [Dues](dues), click the dues, then the **Pending** filter.",
          "Check that the money has arrived in your account.",
          "Click **Confirm** next to the member.",
        ],
      },
    ],
  },
  {
    slug: "online-payments",
    title: "Online payments",
    group: "Money",
    icon: "account_balance_wallet",
    summary: "Add your association's bank account so members can pay online.",
    page: { path: "settings/payouts", label: "Open Online payments" },
    tasks: [
      {
        id: "add-account",
        title: "Add your bank account",
        keywords: "payout paystack",
        needs: "billing.manage",
        intro: "If the page says online payments aren't open yet, keep recording payments by hand for now. Once they're open, turn on [two-step sign-in](help/two-step#turn-on) first.",
        steps: [
          "Open [Online payments](settings/payouts).",
          "Choose your bank, enter the 10-digit account number and click **Check account**.",
          "Check that the name shown is your association's.",
          "Enter your Quorum password and the code from your phone, then click **Use this account**.",
        ],
        note: "Everyone who can change this account gets an email when it changes. If you get one you didn't expect, turn off online payments and speak to your officers.",
        shot: {
          name: "payouts",
          alt: "The form for adding a bank account",
          points: ["Choose your bank", "Enter the account number", "See whose account it is"],
        },
      },
      {
        id: "how-members-pay",
        title: "What members see when they pay",
        steps: [
          "They open the link you shared and check the amount and whose account it goes to.",
          "They enter the email your association has for them and click **Pay**.",
          "After paying, they get a receipt they can print or save.",
        ],
        note: "If their email isn't recognised, check how it's written in [Members](members).",
        shot: {
          name: "pay-page",
          alt: "The public page where a member pays dues",
          points: ["Whose account the money goes to", "The member's email", "Pay"],
        },
      },
      {
        id: "turn-off",
        title: "Change the account or stop online payments",
        needs: "billing.manage",
        steps: [
          "Open [Online payments](settings/payouts).",
          "Click **Change bank account** or **Turn off online payments**.",
        ],
      },
    ],
  },
  {
    slug: "fundraising",
    title: "Fundraising",
    group: "Money",
    icon: "volunteer_activism",
    summary: "Run a campaign, share its donation page and track what's raised.",
    page: { path: "campaigns", label: "Open Fundraising" },
    tasks: [
      {
        id: "create",
        title: "Start a campaign",
        keywords: "donation donate",
        needs: "campaigns.manage",
        steps: [
          "Open [Fundraising](campaigns) and click **New Campaign**.",
          "Enter a name and target amount, then click **Create campaign**.",
          "Under **Campaign status**, click **Copy link** to share the public donation page.",
        ],
        shot: {
          name: "campaigns",
          height: 1000,
          alt: "A fundraising campaign",
          points: ["Start a campaign", "Copy the donation page link", "Split the campaign into parts"],
        },
      },
      {
        id: "streams",
        title: "Split a campaign into parts",
        needs: "campaigns.manage",
        intro: "Funding streams show where money comes from or what it's for, such as sponsors or venue.",
        steps: [
          "Open [Fundraising](campaigns).",
          "Under **Add stream**, enter a name and target, then click **Add funding stream**.",
        ],
      },
      {
        id: "confirm",
        title: "Confirm a contribution",
        needs: "campaigns.confirm_contribution",
        steps: [
          "Open [Fundraising](campaigns) and find it in the **Contribution ledger**.",
          "Check that the money arrived, then click **Confirm**. It's then added to the total.",
        ],
      },
    ],
  },
  {
    slug: "budgets",
    title: "Budgets",
    group: "Money",
    icon: "account_balance",
    summary: "Plan spending, log what you spend and see what's left.",
    page: { path: "budgets", label: "Open Budgets" },
    tasks: [
      {
        id: "create",
        title: "Create a budget",
        needs: "budgets.manage",
        steps: [
          "Open [Budgets](budgets) and click **New budget**.",
          "Enter a name and period, then click **Create budget**.",
          "Under **Add a line**, enter each item and its planned amount, then click **Add line**.",
        ],
        shot: {
          name: "budgets",
          height: 1060,
          alt: "A budget with its lines",
          points: ["Start a budget", "Log money spent on a line", "Add another line"],
        },
      },
      {
        id: "log-spend",
        title: "Log money you've spent",
        keywords: "record expense spending",
        needs: "budgets.manage",
        steps: [
          "Open [Budgets](budgets) and choose the budget.",
          "On the right line, enter the amount and what it was for, then click **Log spend**.",
          "Made a mistake? Open the line's **spend history** to correct or remove the entry.",
        ],
      },
    ],
  },
  {
    slug: "events",
    title: "Events",
    group: "Activities",
    icon: "event",
    summary: "Create an event page, collect RSVPs and check people in.",
    page: { path: "events", label: "Open Events" },
    tasks: [
      {
        id: "create",
        title: "Create an event",
        needs: "events.manage",
        steps: [
          "Click **Create Event** at the top of any page.",
          "Enter the title, type, date, time and venue. A map link and capacity are optional.",
          "Click **Upload a flyer**, or keep the poster Quorum makes. Square images work best.",
          "Click **Create Event**.",
        ],
        shot: {
          name: "event-new",
          alt: "The form for a new event",
          points: ["Name the event", "Add a flyer", "Save it"],
        },
      },
      {
        id: "share",
        title: "Share the event",
        steps: [
          "Open [Events](events) and choose the event.",
          "Click **Copy link** and send it. Anyone can RSVP without a Quorum account.",
        ],
        shot: {
          name: "event",
          alt: "An event page with its guest list",
          points: ["Change the details", "Copy the public link", "Search the guest list"],
        },
      },
      {
        id: "check-in",
        title: "Check people in at the door",
        keywords: "attendance",
        needs: "events.attendance",
        steps: [
          "Open the event and scroll to **Guest list**.",
          "Search for the person's name or email.",
          "Click **Check in**. The attendance figures update straight away.",
        ],
      },
    ],
  },
  {
    slug: "meetings",
    title: "Meetings and minutes",
    group: "Activities",
    icon: "groups_3",
    summary: "Schedule a meeting, then turn the transcript into minutes.",
    page: { path: "meetings", label: "Open Meetings" },
    tasks: [
      {
        id: "schedule",
        title: "Schedule a meeting",
        needs: "meetings.manage",
        steps: [
          "Open [Meetings](meetings) and click **Schedule meeting**.",
          "Enter the title, date, start time and agenda.",
          "Under **Online link**, let Quorum create a Google Meet link, or paste your own from Zoom, Teams or anywhere else.",
          "Under **Who's invited**, choose every member or pick people. The line below says who will be emailed.",
          "Click **Schedule meeting**.",
        ],
        shot: {
          name: "meeting-new",
          alt: "The form for a new meeting",
          points: ["Name the meeting", "Choose how people join online", "Choose who to invite"],
        },
      },
      {
        id: "own-google",
        title: "Use your own Google account",
        needs: "meetings.manage",
        intro: "Invites, tasks and announcements then come from you, and meetings go on your calendar. Quorum can't read your inbox.",
        steps: [
          "Open the profile menu, then [Your Google account](settings/my-google), and click **Connect my Google**.",
          "Choose your account and tick the calendar and email boxes.",
        ],
        note: "If you haven't connected one, messages go out from the workspace's Google account, or from Quorum. Google may say it hasn't verified the app, or that access is blocked, while Quorum's review is in progress. You can still paste your own link.",
      },
      {
        id: "change",
        title: "Change or cancel a meeting",
        needs: "meetings.manage",
        steps: [
          "Open the meeting and click **Edit** to change the time, link or people.",
          "To call it off, click **Cancel meeting**.",
        ],
        note: "People you invited are told about both.",
      },
      {
        id: "minutes",
        title: "Write the minutes",
        needs: "meetings.manage",
        steps: [
          "Open the meeting and find **Transcript**.",
          "Upload a Word, PDF, text or captions file, or paste the words in. You may also see **Get it from Google Meet** and **Import from Fireflies**.",
          "Click **Draft minutes with AI**, then wait a minute or so.",
          "Read the draft carefully. AI can get names, dates and decisions wrong. Click **Edit minutes** to correct it.",
        ],
        note: "Prefer to type? Click **Write them myself** and the same headings are laid out for you. Each AI draft uses [AI credits](help/ai-credits).",
        shot: {
          name: "meeting",
          height: 1000,
          alt: "A meeting with its transcript and minutes",
          points: ["Upload or paste the transcript", "Have AI draft the minutes", "Or write them yourself"],
        },
      },
      {
        id: "attendance",
        title: "Record who was there",
        needs: "meetings.manage",
        steps: [
          "Open the meeting and find **Who was there**.",
          "Click **Record attendance** and tick the people who came. The count goes into the minutes.",
        ],
        note: "Google Meet and Fireflies fill this in for you. From an uploaded transcript we can only tell who spoke, so check it and add anyone who was quiet.",
      },
      {
        id: "action-items",
        title: "Give out action items",
        needs: "meetings.manage",
        steps: [
          "Under **Action items**, check what AI picked out, or click **Add one**.",
          "Click **Edit** to choose who's doing it and when it's due.",
        ],
        note: "Each one becomes a [task](tasks). People are told when the minutes are published.",
      },
      {
        id: "publish",
        title: "Publish the minutes",
        needs: "meetings.publish_minutes",
        steps: ["Open the meeting and check the minutes.", "Click **Publish minutes**."],
        note: "Until then, only people who manage meetings or publish minutes can see them.",
      },
    ],
  },
  {
    slug: "tasks",
    title: "Tasks",
    group: "Activities",
    icon: "checklist",
    summary: "See what's been agreed, who's doing it and when it's due.",
    page: { path: "tasks", label: "Open Tasks" },
    tasks: [
      {
        id: "view",
        title: "See what needs doing",
        needs: "tasks.view",
        steps: [
          "Open [Tasks](tasks) to see each task, who it's assigned to, its due date and its status.",
          "Tasks agreed in a meeting are also listed under **Action items** on that meeting's page.",
        ],
      },
      {
        id: "update",
        title: "Say how a task is going",
        needs: "tasks.view",
        steps: ["Open [Tasks](tasks) and find yours.", "Change its status to **In progress**, **Blocked** or **Done**."],
      },
      {
        id: "add",
        title: "Give someone a task",
        needs: "tasks.assign",
        steps: [
          "Open [Tasks](tasks) and click **New task**.",
          "Say what needs doing, choose who's doing it and set a due date.",
          "Click **Add task**. They're told in Quorum, and by email from you if you've connected [your Google account](settings/my-google).",
        ],
      },
    ],
  },
  {
    slug: "announcements",
    title: "Announcements",
    group: "Activities",
    icon: "campaign",
    summary: "Send updates to everyone, or only the people who need them.",
    page: { path: "announcements", label: "Open Announcements" },
    tasks: [
      {
        id: "publish",
        title: "Send an announcement",
        needs: "announcements.publish",
        steps: [
          "Open [Announcements](announcements) and fill in **New announcement**.",
          "Under **Who should see it**, choose all members, one role, or members who owe dues.",
          "Tick **Email** if it should reach their inbox too.",
          "Click **Publish**.",
        ],
        note: "Announcements for **All members** also appear on your [public portal](help/links#portal), so leave out anything private.",
        shot: {
          name: "announcements",
          alt: "The Announcements page",
          points: ["Write the title", "Choose who gets it", "Send it"],
        },
      },
      {
        id: "schedule",
        title: "Schedule one for later",
        needs: "announcements.publish",
        steps: [
          "Under **When**, choose **Schedule** and pick the date and time.",
          "Click **Schedule**.",
        ],
        note: "It goes out the first time someone opens Announcements after that time. For something urgent, publish it yourself.",
      },
      {
        id: "pin",
        title: "Pin or remove an announcement",
        needs: "announcements.publish",
        steps: ["Find it in the list.", "Click **Pin** to keep it at the top, or **Archive** to take it down."],
      },
    ],
  },
  {
    slug: "links",
    title: "Links and public portal",
    group: "Activities",
    icon: "link",
    summary: "Make short links that count clicks, and share one page with everything on it.",
    page: { path: "links", label: "Open Links" },
    tasks: [
      {
        id: "create",
        title: "Make a short link",
        needs: "settings.edit",
        steps: [
          "Open [Links](links) and click **New Link**.",
          "Type the short ending you want and paste the full address it should open.",
          "Add a label and an expiry date if you like, then click **Create link**.",
        ],
        note: "The Links page counts how often each one is clicked.",
        shot: {
          name: "links",
          alt: "The Links page",
          points: ["Make a link", "Copy a short link"],
        },
      },
      {
        id: "portal",
        title: "Share your public portal",
        intro: "The portal is one public page with your active links, events and announcements for all members.",
        steps: ["Open [your public portal](/portal/{workspace}).", "Copy the address from your browser and share it."],
      },
    ],
  },
  {
    slug: "reports",
    title: "Reports",
    group: "Activities",
    icon: "analytics",
    summary: "Get a scored review of a semester to share or hand over.",
    page: { path: "reports", label: "Open Reports" },
    tasks: [
      {
        id: "generate",
        title: "Generate a report",
        needs: "reports.generate",
        steps: [
          "Open [Reports](reports) and enter a title.",
          "Choose **Semester**, **Last 90 days** or **Session to date**, or set your own dates.",
          "Add notes about anything the numbers won't show, then click **Generate audit report**.",
          "The scores appear first. The written summary follows in a minute or so.",
        ],
        note: "The written part uses [AI credits](help/ai-credits). Check it before sharing.",
        shot: {
          name: "reports",
          height: 1000,
          alt: "The Reports page",
          points: ["Pick the period", "Generate the report", "Past reports"],
        },
      },
      {
        id: "print",
        title: "Print or save a report",
        keywords: "pdf download",
        needs: "reports.view",
        steps: ["Open [Reports](reports) and choose a report.", "Click **Print / Save PDF**."],
      },
    ],
  },
  {
    slug: "workspace",
    title: "Workspace settings and handover",
    group: "Settings",
    icon: "settings",
    summary: "Change your association's name, and pass it to the next leader.",
    page: { path: "settings/workspace", label: "Open Workspace settings" },
    tasks: [
      {
        id: "profile",
        title: "Change your workspace's name or address",
        needs: "settings.edit",
        steps: [
          "Open [Workspace settings](settings/workspace).",
          "Change the name, web address or description, then click **Save settings**.",
        ],
        note: "Links you've already shared keep working after you change your web address, and nobody else can take the old one. You can change it up to 5 times.",
        shot: {
          name: "workspace",
          alt: "The Workspace settings page",
          points: ["Your association's name", "Save changes", "Hand over to a new owner"],
        },
      },
      {
        id: "verified",
        title: "Get the Verified badge",
        keywords: "verified badge real trust official",
        needs: "settings.edit",
        intro: "The badge shows members that Quorum has checked who you are. It's optional.",
        steps: [
          "Open [Workspace settings](settings/workspace) and find **Verified badge**.",
          "Choose your school and tell us how we can check, such as your staff adviser's name or a school page that lists your officers.",
          "Click **Ask to be verified**. We'll tell you when we've checked.",
        ],
        note: "People can tap the badge to see which checks you passed, but not your documents or who we spoke to. The badge belongs to the name and web address we checked. If you change either one, ask again.",
      },
      {
        id: "another",
        title: "Create another association",
        keywords: "second new association workspace club",
        steps: [
          "Click your association's name at the top of the page, then **Create another association**.",
          "Fill in its details and click **Create association**. You use the same email and password for both.",
        ],
        note: "The shared demo can't create associations. Sign in with your own account.",
      },
      {
        id: "handover",
        title: "Hand over to the next officers",
        keywords: "handover transfer ownership new president change owner",
        needs: "ownership.transfer",
        steps: [
          "[Generate a report](help/reports#generate) for the session so the new officers know where things stand.",
          "[Invite the new owner](help/members#invite) and make sure they've joined.",
          "Open [Workspace settings](settings/workspace) and find **Transfer workspace ownership**.",
          "Choose the new owner and the role you'll have afterwards, confirm your password (and your code, if you use [two-step sign-in](help/two-step)), then click **Transfer ownership**.",
          "[Remove past officers](help/members#remove-member), or change their role, so nobody keeps access they no longer need.",
          "Ask the new owner to check the [bank account](settings/payouts) and [Google connection](settings/integrations).",
        ],
        note: "Only the new owner can give ownership back, so check the name before you confirm.",
      },
    ],
  },
  {
    slug: "two-step",
    title: "Two-step sign-in",
    group: "Settings",
    icon: "verified_user",
    summary: "Ask for a code from your phone as well as your password.",
    page: { path: "settings/two-step", label: "Open Two-step sign-in" },
    tasks: [
      {
        id: "turn-on",
        title: "Turn it on",
        keywords: "2fa authenticator security code phone protect password",
        intro: "Anyone can use it. Once online payments are open, you need it to change the bank account, hand over the workspace, or give someone a role that can.",
        steps: [
          "Install an authenticator app on your phone, such as Google Authenticator.",
          "Open [Two-step sign-in](settings/two-step), click **Turn on two-step sign-in** and enter your password.",
          "Scan the picture with the app, then enter the 6-digit code it shows.",
          "Save your recovery codes somewhere safe that isn't your phone.",
        ],
        note: "Never give a code to anyone, even someone who says they're from Quorum.",
      },
      {
        id: "lost-phone",
        title: "You lost or changed your phone",
        keywords: "recovery code locked out new phone",
        steps: [
          "On the sign-in page, enter your password, then click **I don't have my phone** and enter a recovery code.",
          "Open [Two-step sign-in](settings/two-step), click **Turn off** and use another recovery code.",
          "Turn it on again with your new phone.",
        ],
        note: "Each recovery code works once. Resetting your password doesn't turn off two-step sign-in.",
      },
    ],
  },
  {
    slug: "google",
    title: "Google and Fireflies",
    group: "Settings",
    icon: "hub",
    summary: "Connect Calendar, Meet and Gmail, or bring in Fireflies recordings.",
    page: { path: "settings/integrations", label: "Open Integrations" },
    tasks: [
      {
        id: "connect",
        title: "Connect Google",
        needs: "integrations.manage",
        intro: "One shared account for the whole workspace: meetings with Meet links, transcripts, and emails for anyone who hasn't connected their own.",
        steps: [
          "Open [Integrations](settings/integrations) and click **Continue with Google**.",
          "Sign in with the account that should own your association's meetings. A shared association account is best.",
          "Tick every permission you want to use, then continue.",
        ],
        note: "Google may say it hasn't verified the app, or that access is blocked, while Quorum's review is in progress. Everything else works without Google.",
        shot: {
          name: "integrations",
          alt: "The Integrations page",
          points: ["Connect Google", "Connect Fireflies"],
        },
      },
      {
        id: "fireflies",
        title: "Connect Fireflies",
        needs: "integrations.manage",
        steps: [
          "In Fireflies, open Settings, then Developer settings, and copy your API key.",
          "Open [Integrations](settings/integrations), paste the key under **Fireflies.ai** and click **Connect**.",
        ],
        note: "The key is stored encrypted. Treat it like a password.",
      },
    ],
  },
  {
    slug: "ai-credits",
    title: "AI credits",
    group: "Settings",
    icon: "auto_awesome",
    summary: "How AI drafts are counted, and how to turn them on.",
    page: { path: "settings/integrations", label: "See your credits" },
    tasks: [
      {
        id: "how",
        title: "How credits work",
        steps: [
          "Your workspace gets free credits every month.",
          "Each set of minutes or report written by AI uses some. A draft that fails costs nothing.",
          "When they run out, you can still save transcripts and make reports with the standard template until the next month.",
        ],
      },
      {
        id: "check",
        title: "See how many are left",
        needs: "integrations.manage",
        steps: ["Open [Integrations](settings/integrations) and scroll to **AI assistance**."],
      },
      {
        id: "verify",
        title: "Turn on AI drafts",
        needs: "ownership.transfer",
        intro: "The workspace owner has to confirm their email first.",
        steps: [
          "Open [Integrations](settings/integrations) and scroll to **AI assistance**.",
          "Click **Send the link**, then open the link in your email.",
        ],
      },
    ],
  },
  {
    slug: "problems",
    title: "Fix a problem",
    group: "Troubleshooting",
    icon: "build",
    summary: "Emails that don't arrive, permission messages and other common problems.",
    tasks: [
      {
        id: "permission",
        title: "It says “Insufficient permission”",
        keywords: "access denied error",
        steps: [
          "Your role doesn't include that action. Check [what each role can do](help/roles#who-can).",
          "Ask your workspace owner to do it, or to add it to your role.",
        ],
      },
      {
        id: "confirm-email",
        title: "It says “Confirm your email first”",
        keywords: "verify email confirmation link owner",
        steps: [
          "Open the link we sent to the workspace owner when they signed up. Check the spam folder too.",
          "To get a new link, the owner clicks **Send it again** at the top of any page.",
        ],
        note: "Until then, nobody can invite people, set dues, start a fundraiser or add a bank account. Everything else works.",
      },
      {
        id: "email",
        title: "An invitation or reset email hasn't arrived",
        steps: [
          "Check the spam folder and that the address is spelled correctly.",
          "For an invitation, open [Members](members) and use **Copy invite link** to send it yourself.",
          "For a password, go to the sign-in page, click **Forgot password?** and try again.",
        ],
      },
      {
        id: "paid-not-shown",
        title: "Someone paid but still shows as not paid",
        steps: [
          "If they paid online, ask them to open their receipt again. That checks the payment and updates it.",
          "If they paid by cash or transfer, [mark them as paid](help/dues#record).",
          "Check that you've opened the right dues.",
        ],
        note: "Don't ask anyone to pay twice until you've checked their receipt or bank statement.",
      },
      {
        id: "slow",
        title: "The first page is slow to open",
        steps: ["Quorum can take up to a minute to wake up when nobody has used it for a while. Wait, then refresh once."],
      },
      {
        id: "cannot-remove-member",
        title: "I can't remove someone or change their role",
        steps: [
          "The buttons only show if your role allows it, and only for people whose role can do no more than yours. Check [what each role can do](help/roles#who-can).",
          "You can't remove yourself or change your own role. Ask another officer.",
          "A workspace always needs an owner. To replace the only one, [transfer ownership](help/workspace#handover) first.",
        ],
      },
    ],
  },
];

/** Plain words for each permission, for the table of roles. */
export const PERMISSION_LABELS: Array<[string, string]> = [
  ["members.view", "See members"],
  ["members.invite", "Invite members"],
  ["members.edit", "Change members' roles"],
  ["members.remove", "Remove members"],
  ["dues.view", "See dues"],
  ["dues.manage", "Set up dues"],
  ["dues.confirm_payment", "Record and confirm dues payments"],
  ["billing.manage", "Change the bank account for online payments"],
  ["campaigns.view", "See fundraising"],
  ["campaigns.manage", "Run campaigns"],
  ["campaigns.confirm_contribution", "Confirm contributions"],
  ["budgets.view", "See budgets"],
  ["budgets.manage", "Manage budgets and log spending"],
  ["events.view", "See events"],
  ["events.manage", "Create and edit events"],
  ["events.attendance", "Check in guests"],
  ["meetings.view", "See meetings"],
  ["meetings.manage", "Schedule meetings and write minutes"],
  ["meetings.publish_minutes", "Publish minutes"],
  ["tasks.view", "See tasks"],
  ["announcements.view", "See announcements"],
  ["announcements.publish", "Send announcements"],
  ["reports.view", "See reports"],
  ["reports.generate", "Generate reports"],
  ["settings.edit", "Change workspace settings and short links"],
  ["integrations.manage", "Connect Google and Fireflies"],
  ["roles.manage", "Create and change roles"],
  ["ownership.transfer", "Hand over ownership"],
];

/** First things to do, in order. People see the ones their role allows. */
export const FIRST_STEPS: Array<{ needs?: string; hideIf?: string; title: string; text: string; to: string }> = [
  { title: "Look around", text: "See what's in the menu and where to find things.", to: "finding-your-way" },
  { needs: "settings.edit", title: "Set up your workspace", text: "Check the name and description people will see.", to: "workspace#profile" },
  { needs: "members.invite", title: "Invite your members", text: "Email them, or share one link in your group chat.", to: "members#join-link" },
  { needs: "dues.manage", title: "Set this session's dues", text: "Add the amount and deadline, then track who's paid.", to: "dues#create-cycle" },
  { needs: "billing.manage", title: "Add your bank account", text: "Let members pay dues online, straight to your association.", to: "online-payments#add-account" },
  { needs: "integrations.manage", title: "Connect Google", text: "Schedule meetings with Meet links from Quorum.", to: "google#connect" },
  { needs: "meetings.manage", title: "Schedule a meeting", text: "Then turn the transcript into minutes.", to: "meetings#schedule" },
  { needs: "announcements.publish", hideIf: "settings.edit", title: "Send an announcement", text: "Reach everyone, or only the people who need it.", to: "announcements#publish" },
  { needs: "reports.generate", hideIf: "settings.edit", title: "Generate a report", text: "Review the semester in one document.", to: "reports#generate" },
  { hideIf: "members.invite", title: "See what's coming up", text: "Find events and share them with friends.", to: "events#share" },
  { hideIf: "members.invite", title: "Check your tasks", text: "See what's been assigned and when it's due.", to: "tasks" },
  { hideIf: "members.invite", title: "Pay your dues", text: "What to expect when you open a payment link.", to: "online-payments#how-members-pay" },
];

export function findTopic(slug: string): HelpTopic | undefined {
  return HELP_TOPICS.find((topic) => topic.slug === slug);
}

/** The guide for the page someone is on, from its path inside the workspace ("dues", "settings/payouts"). */
export function topicForPath(path: string): HelpTopic | undefined {
  return HELP_TOPICS.find((topic) => topic.page && (path === topic.page.path || path.startsWith(`${topic.page.path}/`)));
}

function plain(text: string): string {
  return text.replace(/\*\*/g, "").replace(/\[([^\]]+)\]\([^)]+\)/g, "$1");
}

export type HelpMatch = { topic: HelpTopic; task: HelpTask };

/** Tasks containing every word searched for, best matches (words in the title) first. */
export function searchHelp(query: string): HelpMatch[] {
  const words = query.toLowerCase().split(/\s+/).map((word) => word.replace(/(?<=\w{3})s$/, "")).filter(Boolean);
  if (!words.length) return [];
  const found: Array<HelpMatch & { score: number }> = [];
  for (const topic of HELP_TOPICS) {
    for (const task of topic.tasks) {
      const title = `${task.title} ${task.keywords || ""} ${topic.title}`.toLowerCase();
      const body = plain([task.keywords, task.intro, ...task.steps, task.note].filter(Boolean).join(" ")).toLowerCase();
      if (words.every((word) => title.includes(word) || body.includes(word))) {
        found.push({ topic, task, score: words.filter((word) => title.includes(word)).length });
      }
    }
  }
  return found.sort((a, b) => b.score - a.score);
}
