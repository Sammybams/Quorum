import os
from datetime import datetime
from typing import Annotated, ClassVar, Generic, Literal, TypeVar

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints, computed_field, field_validator, model_validator

from .utils.validate import (
    check_new_password, clean_email, clean_image_link, clean_meeting_time, clean_optional_email, clean_time_zone, clean_web_link,
)

T = TypeVar("T")


class Input(BaseModel):
    """Base for everything people send in. Fields not listed on the model are dropped, so extra ones
    (role, workspace_id, status...) never reach the database. Text is capped unless a field says otherwise,
    and "infinity" isn't a number here: one such amount would make a whole page fail to load."""

    model_config = ConfigDict(extra="ignore", str_max_length=20_000, str_strip_whitespace=True, allow_inf_nan=False)


class Changes(Input):
    """Base for edits, where a field left out stays as it is. `keep` lists fields that can never be empty: a null
    there is treated as "left out", because one saved null would stop every list showing that record from loading."""

    keep: ClassVar[frozenset[str]] = frozenset()

    @model_validator(mode="before")
    @classmethod
    def _drop_nulls(cls, data):
        if isinstance(data, dict):
            return {key: value for key, value in data.items() if not (value is None and key in cls.keep)}
        return data


# Passwords are checked exactly as typed, spaces included.
AS_TYPED = ConfigDict(str_strip_whitespace=False)
PersonName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)]


Money = Annotated[float, Field(gt=0, le=100_000_000_000, allow_inf_nan=False)]
Email = Annotated[str, AfterValidator(clean_email)]
OptionalEmail = Annotated[str | None, AfterValidator(clean_optional_email)]
NewPassword = Annotated[str, Field(max_length=256), AfterValidator(check_new_password)]
WebLink = Annotated[str | None, Field(max_length=2000), AfterValidator(clean_web_link)]
Short = Annotated[str, Field(max_length=200)]
MeetingTime = Annotated[str, Field(max_length=40), AfterValidator(clean_meeting_time)]
TimeZone = Annotated[str, Field(max_length=64), AfterValidator(clean_time_zone)]
DayText = Annotated[str, StringConstraints(pattern=r"^\d{4}-\d{2}-\d{2}$")]
MemberIds = Annotated[list[int], Field(max_length=1000)]
GuestEmails = Annotated[list[Email], Field(max_length=30)]
Agenda = Annotated[list[Annotated[str, Field(max_length=500)]], Field(max_length=100)]
SignInCode = Annotated[str, Field(max_length=40)]  # from an authenticator app, or a recovery code


class Page(BaseModel, Generic[T]):
    """One page of a list. `total` counts every match, not just this page."""

    items: list[T]
    total: int
    limit: int
    offset: int


class WorkspaceBase(BaseModel):
    name: str
    slug: str
    description: str | None = None


class WorkspaceCreate(WorkspaceBase, Input):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(min_length=2, max_length=120)
    university: Short | None = None
    body_type: Short | None = None
    faculty: Short | None = None
    admin_role: Short | None = None


class WorkspaceOut(WorkspaceBase):
    id: int
    created_at: datetime
    verified: bool = False

    model_config = {"from_attributes": True}

    @model_validator(mode="before")
    @classmethod
    def _for_people(cls, workspace):
        from .new_workspace import readable_description
        from .verification import is_verified

        if not isinstance(workspace, dict):
            return workspace
        return {**workspace, "verified": is_verified(workspace), "description": readable_description(workspace.get("description"))}


class AddressCheck(BaseModel):
    address: str
    free: bool
    problem: str | None = None
    suggestion: str | None = None


class VerificationAsk(Input):
    school: str = Field(min_length=2, max_length=200)
    proof: str = Field(min_length=10, max_length=1000)
    link: WebLink = None


class VerificationOut(BaseModel):
    status: Literal["none", "pending", "verified", "declined", "changed"]
    school: str | None = None
    reason: str | None = None
    requested_at: datetime | None = None


class VerificationReviewOut(VerificationOut):
    workspace_id: int
    name: str
    slug: str
    proof: str | None = None
    link: str | None = None
    created_at: datetime
    owner_name: str | None = None
    owner_email: str | None = None
    owner_email_confirmed: bool
    members: int


CheckKind = Literal["school_page", "school_staff", "officer", "document", "official_pages"]


class VerificationCheck(Input):
    kind: CheckKind
    found: str = Field(min_length=5, max_length=1000)  # only the Quorum team sees this


class VerificationDecision(Input):
    approve: bool
    checks: list[VerificationCheck] = Field(default_factory=list, max_length=5)
    public_note: str | None = Field(default=None, max_length=300)
    private_note: str | None = Field(default=None, max_length=2000)
    reason: str | None = Field(default=None, max_length=500)
    # What the reviewer was looking at, so a name changed at the last moment can't slip through.
    name: str
    slug: str


class EvidenceFileOut(BaseModel):
    id: int
    name: str
    size: int
    uploaded_by: str | None = None
    created_at: datetime


class PastReviewOut(BaseModel):
    id: int
    decision: Literal["verified", "declined"]
    name: str
    slug: str
    checks: list[VerificationCheck] = []
    public_note: str | None = None
    private_note: str | None = None
    reason: str | None = None
    reviewer: str | None = None
    created_at: datetime
    files: list[EvidenceFileOut] = []


class VerificationRecordOut(BaseModel):
    """Everything the Quorum team has on one association."""
    waiting_files: list[EvidenceFileOut]
    reviews: list[PastReviewOut]


class PublicCheckOut(BaseModel):
    title: str
    text: str


class PublicVerificationOut(BaseModel):
    """What anyone sees when they tap the badge."""
    name: str
    slug: str
    school: str | None = None
    checked_on: datetime
    checks: list[PublicCheckOut]
    note: str | None = None


class TeamMemberOut(BaseModel):
    user_id: int
    full_name: str
    email: str
    role: Literal["creator", "reviewer"]
    ready: bool  # two-step sign-in is on, so they can start
    added_by: str | None = None
    created_at: datetime


class TeamMeOut(BaseModel):
    role: Literal["creator", "reviewer"] | None
    two_step_on: bool


class TeamAdd(Input):
    email: Email
    role: Literal["creator", "reviewer"]
    code: str | None = Field(default=None, max_length=40)


class TeamRemove(Input):
    code: str | None = Field(default=None, max_length=40)


class WorkspaceUpdate(Changes):
    keep = frozenset({"name", "slug"})

    name: str | None = Field(default=None, min_length=2, max_length=120)
    slug: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None


class MemberBase(BaseModel):
    full_name: str
    email: str
    role: str = "member"
    level: str | None = None


class MemberCreate(MemberBase, Input):
    full_name: str = Field(min_length=2, max_length=120)
    email: Email
    role: Short = "member"
    level: Short | None = None
    code: SignInCode | None = None


class MemberRoleUpdate(Input):
    role_id: int
    code: SignInCode | None = None


class MemberOut(MemberBase):
    id: int
    workspace_id: int
    dues_status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class RoleOut(BaseModel):
    id: int
    workspace_id: int
    key: str
    name: str
    description: str | None = None
    is_system_role: bool
    permissions: list[str]
    can_assign: bool = False  # whether the person asking may give this role to someone
    created_at: datetime

    model_config = {"from_attributes": True}


class RoleCreate(Input):
    name: str = Field(min_length=2, max_length=120)
    description: str | None = None
    permissions: list[str] = []


class RoleUpdate(Changes):
    keep = frozenset({"name", "permissions"})

    name: str | None = Field(default=None, min_length=2, max_length=120)
    description: str | None = None
    permissions: list[str] | None = None
    code: SignInCode | None = None


class UserOut(BaseModel):
    id: int
    full_name: str
    email: str
    phone: str | None = None
    email_verified: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class WorkspaceMemberOut(BaseModel):
    id: int
    workspace_id: int
    user_id: int
    role_id: int
    full_name: str
    email: str
    role: str
    role_key: str
    level: str | None = None
    dues_status: str
    status: str
    is_general_member: bool
    created_at: datetime
    can_change_role: bool = False  # whether the person asking may do these to this member
    can_remove: bool = False


class DuesCycleCreate(Input):
    name: str = Field(min_length=2, max_length=160)
    amount: Money
    deadline: str | None = None


class DuesCycleUpdate(Input):
    """Only what is sent changes. A null deadline removes it."""

    name: str | None = Field(default=None, min_length=2, max_length=160)
    amount: Money | None = None
    deadline: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")
    closed: bool | None = None


class DuesCycleOut(BaseModel):
    name: str
    amount: float
    deadline: str | None = None
    closed_at: datetime | None = None  # closed: members can't pay it online any more
    id: int
    workspace_id: int
    created_at: datetime

    model_config = {"from_attributes": True}


class DuesPaymentCreate(Input):
    member_id: int | None = None
    amount: Money | None = None  # defaults to the cycle amount
    method: Short = "manual"
    gateway_ref: Short | None = None
    receipt_url: WebLink = None
    # Record money already received (cash / transfer) as paid in one step.
    mark_paid: bool = False


class DuesPaymentCheckoutCreate(Input):
    member_id: int | None = None
    email: OptionalEmail = None
    amount: Money | None = None


class DuesPaymentOut(BaseModel):
    id: int
    workspace_id: int
    cycle_id: int
    member_id: int | None = None
    member_name: str | None = None
    amount: float
    method: str
    gateway_ref: str | None = None
    receipt_url: str | None = None
    status: str
    confirmed_by_user_id: int | None = None
    confirmed_at: datetime | None = None
    created_at: datetime


class DuesRosterEntry(BaseModel):
    member_id: int
    full_name: str
    email: str | None = None
    status: Literal["paid", "pending", "unpaid"]
    # The payment to confirm when status is "pending".
    pending_payment_id: int | None = None
    is_former: bool = False  # removed from the workspace after paying


class DuesRosterCounts(BaseModel):
    all: int = 0
    paid: int = 0
    pending: int = 0
    unpaid: int = 0


class DuesRosterPage(Page[DuesRosterEntry]):
    """Members for one cycle, unpaid first. `counts` ignores the status filter so the tabs stay filled."""

    counts: DuesRosterCounts


class DuesCycleSummary(BaseModel):
    cycle_id: int
    paid_members: int
    pending_members: int
    collected: float
    expected: float


class DuesSummaryOut(BaseModel):
    member_count: int
    total_collected: float
    paid_payments: int
    pending_payments: int
    cycles: list[DuesCycleSummary]


class DuesPaymentCheckoutResponse(BaseModel):
    payment: DuesPaymentOut
    payment_reference: str
    checkout_url: str | None = None
    access_code: str | None = None
    provider: str = "paystack"


class BankOut(BaseModel):
    id: int
    name: str


class BankAccountIn(Input):
    bank_id: int
    account_number: str = Field(max_length=30)


class BankAccountCheckOut(BaseModel):
    bank_name: str
    account_name: str


class PayoutAccountUpdate(BankAccountIn):
    model_config = AS_TYPED

    password: str = Field(max_length=200)
    code: SignInCode | None = None


class PayoutAccountOut(BaseModel):
    # `open`: online payments are switched on for Quorum. `ready`: this association can be paid now.
    open: bool
    ready: bool
    bank_name: str | None = None
    account_name: str | None = None
    account_last4: str | None = None
    updated_by: str | None = None
    updated_at: datetime | None = None
    platform_fee_percent: float = 0
    can_manage: bool = False


class PublicDuesOut(BaseModel):
    workspace_name: str
    workspace_slug: str
    cycle_id: int
    cycle_name: str
    amount: float
    deadline: str | None = None
    online_payments: bool
    closed: bool = False
    # Whose bank account the money goes to, so students can tell it is really their association.
    verified: bool = False
    paid_to: str | None = None


class PublicDuesCheckoutCreate(Input):
    email: Email


class PublicDuesCheckoutOut(BaseModel):
    checkout_url: str


class PublicDuesReceiptOut(BaseModel):
    status: Literal["paid", "pending"]
    reference: str
    workspace_name: str
    cycle_name: str
    member_name: str | None = None
    amount: float
    paid_at: datetime | None = None


def _clean_location_url(value: str | None) -> str | None:
    """Map links are optional and must be plain web links (no javascript: or data: URLs)."""
    if value is None:
        return None
    try:
        return clean_web_link(value)
    except ValueError:
        raise ValueError("Map link must be a web address starting with https://") from None


class EventBase(BaseModel):
    title: str
    slug: str
    event_type: str = "social"
    starts_at: str
    venue: str | None = None
    description: str | None = None
    rsvp_enabled: bool = True
    capacity: int | None = Field(default=None, ge=1)
    thumbnail_url: str | None = None
    location_url: str | None = None


class EventCreate(EventBase, Input):
    title: str = Field(min_length=1, max_length=180)
    slug: Short
    event_type: Short = "social"
    starts_at: Short
    venue: str | None = Field(default=None, max_length=300)
    thumbnail_url: str | None = Field(default=None, max_length=2000)
    location_url: str | None = Field(default=None, max_length=500)

    _check_location_url = field_validator("location_url")(_clean_location_url)
    _check_thumbnail_url = field_validator("thumbnail_url")(clean_image_link)


class EventOut(EventBase):
    id: int
    workspace_id: int
    rsvp_count: int
    created_at: datetime

    model_config = {"from_attributes": True}


class EventUpdate(Changes):
    keep = frozenset({"title", "event_type", "starts_at", "rsvp_enabled"})

    title: str | None = None
    event_type: str | None = None
    starts_at: str | None = None
    venue: str | None = None
    description: str | None = None
    rsvp_enabled: bool | None = None
    capacity: int | None = Field(default=None, ge=1)
    location_url: str | None = Field(default=None, max_length=500)

    _check_location_url = field_validator("location_url")(_clean_location_url)


class EventCoverUpload(Input):
    # A data URL from the browser (the page resizes the image first), e.g. "data:image/jpeg;base64,...".
    data_url: str = Field(min_length=32, max_length=4_000_000)


class EventAttendeeCreate(Input):
    full_name: str = Field(min_length=2, max_length=120)
    email: Email


class EventAttendeeOut(BaseModel):
    id: int
    event_id: int
    workspace_id: int
    member_id: int | None = None
    full_name: str
    email: str
    status: str
    rsvp_at: datetime
    checked_in_at: datetime | None = None


class EventDetailOut(EventOut):
    # The most recent RSVPs only; page through the rest with GET .../attendees.
    attendees: list[EventAttendeeOut] = Field(default_factory=list)
    attendee_count: int = 0
    checked_in_count: int = 0
    can_view_attendees: bool = False


class EventAnalyticsPoint(BaseModel):
    label: str
    value: int


class EventAnalyticsOut(BaseModel):
    total_events: int
    total_rsvps: int
    total_checked_in: int
    by_type: list[EventAnalyticsPoint]


class CampaignBase(BaseModel):
    name: str
    slug: str
    target_amount: float


class CampaignCreate(CampaignBase, Input):
    name: str = Field(min_length=1, max_length=180)
    slug: Short
    target_amount: float = Field(ge=0, le=100_000_000_000)


class CampaignOut(CampaignBase):
    id: int
    workspace_id: int
    raised_amount: float
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class FundingStreamBase(BaseModel):
    name: str
    stream_type: str = "general"
    target_amount: float | None = None


class FundingStreamCreate(FundingStreamBase, Input):
    name: str = Field(min_length=2, max_length=160)
    stream_type: Short = "general"
    target_amount: float | None = Field(default=None, ge=0, le=100_000_000_000)


class FundingStreamOut(FundingStreamBase):
    id: int
    workspace_id: int
    campaign_id: int
    raised_amount: float = 0
    created_at: datetime


class ContributionCreate(Input):
    stream_id: int | None = None
    contributor_name: Short | None = None
    contributor_email: OptionalEmail = None
    amount: Money
    method: Short = "manual"
    gateway_ref: Short | None = None
    receipt_url: WebLink = None
    is_anonymous: bool = False


class ContributionOut(BaseModel):
    id: int
    workspace_id: int
    campaign_id: int
    stream_id: int | None = None
    stream_name: str | None = None
    contributor_name: str | None = None
    contributor_email: str | None = None
    amount: float
    method: str
    gateway_ref: str | None = None
    receipt_url: str | None = None
    is_anonymous: bool
    status: str
    confirmed_by_user_id: int | None = None
    confirmed_at: datetime | None = None
    created_at: datetime


class CampaignDetailOut(CampaignOut):
    funding_streams: list[FundingStreamOut] = Field(default_factory=list)
    contributions: list[ContributionOut] = Field(default_factory=list)  # newest 50
    contribution_count: int = 0
    contributor_count: int = 0


class PublicContributionCreate(Input):
    stream_id: int | None = None
    contributor_name: Short | None = None
    contributor_email: OptionalEmail = None
    amount: Money
    is_anonymous: bool = False


class PublicContributionResponse(BaseModel):
    contribution: ContributionOut
    payment_reference: str
    checkout_url: str | None = None
    access_code: str | None = None
    provider: str = "paystack"


class LinkBase(BaseModel):
    slug: str
    destination_url: str
    title: str | None = None
    expires_at: datetime | None = None


class LinkCreate(LinkBase, Input):
    slug: str = Field(min_length=1, max_length=80)
    destination_url: str = Field(min_length=8, max_length=2000)
    title: str | None = Field(default=None, max_length=200)


class LinkUpdate(Changes):
    keep = frozenset({"slug", "destination_url", "is_active"})

    slug: str | None = Field(default=None, min_length=1, max_length=80)
    destination_url: str | None = Field(default=None, min_length=8, max_length=2000)
    title: str | None = Field(default=None, max_length=200)
    expires_at: datetime | None = None
    is_active: bool | None = None


class LinkSummaryOut(BaseModel):
    total: int
    active: int
    clicks: int


class LinkOut(LinkBase):
    id: int
    workspace_id: int
    click_count: int
    is_active: bool
    created_at: datetime

    @computed_field
    @property
    def short_url(self) -> str:
        from .utils.urls import app_base_url

        return f"{app_base_url()}/{self.slug}"

    model_config = {"from_attributes": True}


class ClickRequest(Input):
    link_id: int
    referer: str | None = Field(default=None, max_length=2000)
    user_agent: str | None = Field(default=None, max_length=1000)


class DailyClickCount(BaseModel):
    day: str
    count: int


class LinkAnalyticsOut(BaseModel):
    link_id: int
    total: int
    daily: list[DailyClickCount]


class AnnouncementCreate(Input):
    title: str = Field(min_length=2, max_length=180)
    body: str = Field(min_length=2, max_length=10_000)
    status: str = "published"
    is_pinned: bool = False
    published_at: datetime | None = None
    scheduled_for: datetime | None = None
    audience: str = "all_members"
    channels: list[str] = Field(default_factory=lambda: ["in_app"])
    target_role_ids: list[int] = Field(default_factory=list)
    target_levels: list[str] = Field(default_factory=list)


class AnnouncementUpdate(Changes):
    keep = frozenset({"title", "body", "status", "is_pinned", "audience", "channels", "target_role_ids", "target_levels"})

    title: str | None = Field(default=None, min_length=2, max_length=180)
    body: str | None = Field(default=None, min_length=2, max_length=10_000)
    status: str | None = None
    is_pinned: bool | None = None
    published_at: datetime | None = None
    scheduled_for: datetime | None = None
    audience: str | None = None
    channels: list[str] | None = None
    target_role_ids: list[int] | None = None
    target_levels: list[str] | None = None


class AnnouncementOut(BaseModel):
    id: int
    workspace_id: int
    title: str
    body: str
    status: str
    is_pinned: bool
    published_at: datetime | None = None
    scheduled_for: datetime | None = None
    delivered_at: datetime | None = None
    delivery_count: int = 0
    audience: str = "all_members"
    channels: list[str] = Field(default_factory=list)
    target_role_ids: list[int] = Field(default_factory=list)
    target_levels: list[str] = Field(default_factory=list)
    archived_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class AuthLoginRequest(Input):
    model_config = AS_TYPED

    workspace_slug: Short | None = None
    email: str = Field(max_length=254)
    password: str | None = Field(default=None, max_length=256)
    code: SignInCode | None = None


class CodeNeeded(BaseModel):
    """The password was right, but this account also needs a code. Carries nothing that signs anyone in."""

    code_needed: Literal[True] = True


class TwoStepStatus(BaseModel):
    on: bool
    required: bool
    available: bool  # false for the shared demo
    recovery_codes_left: int = 0
    confirm_email: str | None = None  # the owner's email, while it still needs confirming
    reviews_associations: bool = False  # on the Quorum team


class PasswordConfirm(Input):
    model_config = AS_TYPED

    password: str = Field(max_length=256)


class PasswordAndCode(PasswordConfirm):
    code: SignInCode


class TwoStepSetup(BaseModel):
    secret: str
    app_link: str


class TwoStepTurnOn(Input):
    code: SignInCode


class RecoveryCodes(BaseModel):
    recovery_codes: list[str]


class TwoStepOn(RecoveryCodes):
    # Everyone else is signed out, so this device gets a new session.
    access_token: str
    refresh_token: str


class AuthLoginResponse(BaseModel):
    workspace_slug: str
    workspace_name: str
    member_id: int
    member_name: str
    member_role: str
    user_id: int | None = None
    role_key: str | None = None
    access_token: str | None = None
    refresh_token: str | None = None
    token_type: str = "bearer"
    workspaces: list["AuthMeWorkspace"] = Field(default_factory=list)


class AuthRegisterRequest(Input):
    model_config = AS_TYPED

    organization_name: PersonName
    workspace_slug: str = Field(min_length=2, max_length=120)
    university: Short | None = None
    body_type: Short | None = None
    faculty: Short | None = None
    admin_name: PersonName
    admin_email: Email
    phone_number: Annotated[str, Field(max_length=40)] | None = None
    admin_role: Short | None = None
    password: NewPassword


class AuthMeWorkspace(BaseModel):
    workspace_slug: str
    workspace_name: str
    member_id: int
    role: str
    role_key: str
    permissions: list[str]


class AuthMeResponse(BaseModel):
    user: UserOut
    workspaces: list[AuthMeWorkspace]


class ProfileUpdate(Input):
    full_name: PersonName
    phone: Annotated[str, Field(max_length=40)] | None = None


class RefreshTokenRequest(Input):
    refresh_token: str


class LogoutRequest(Input):
    refresh_token: str | None = None
    access_token: str | None = None


class ForgotPasswordRequest(Input):
    email: str = Field(max_length=254)


class ResetPasswordRequest(Input):
    model_config = AS_TYPED

    token: str
    password: NewPassword


class VerifyEmailRequest(Input):
    token: str


class AuthStatusResponse(BaseModel):
    ok: bool = True
    message: str


class InvitationCreate(Input):
    email: Email
    role_id: int
    note: str | None = Field(default=None, max_length=1000)
    code: SignInCode | None = None


class InvitationOut(BaseModel):
    id: int
    workspace_id: int
    email: str
    role_id: int
    role_name: str
    token: str | None = None  # left out when the role can do more than the person asking, or controls money
    status: str
    email_delivery_status: str | None = None
    email_delivery_provider: str | None = None
    email_delivery_sender: str | None = None
    expires_at: datetime | None = None
    created_at: datetime


class InviteLinkCreate(Input):
    role_id: int
    expires_at: datetime | None = None
    code: SignInCode | None = None


class InviteLinkOut(BaseModel):
    id: int
    workspace_id: int
    role_id: int
    role_name: str
    token: str | None = None  # left out when the role can do more than the person asking, or controls money
    is_active: bool
    expires_at: datetime | None = None
    created_at: datetime


class InvitePreview(BaseModel):
    workspace_name: str
    workspace_slug: str
    email: str | None = None
    role_name: str
    expires_at: datetime | None = None


class InvitationAccept(Input):
    model_config = AS_TYPED

    full_name: PersonName
    password: str = Field(min_length=1, max_length=256)  # a new password, or an existing account's current one
    phone_number: Annotated[str, Field(max_length=40)] | None = None
    code: SignInCode | None = None


class InviteLinkAccept(InvitationAccept):
    email: Email


class TransferOwnershipRequest(Input):
    model_config = AS_TYPED

    target_member_id: int
    password: str = Field(max_length=256)
    code: SignInCode | None = None
    fallback_role_id: int | None = None


class TransferRoleRequest(Input):
    target_member_id: int
    role_id: int
    outgoing_member_role_id: int | None = None
    code: SignInCode | None = None


class OwnGoogleStart(Input):
    meeting_id: int | None = None  # come back to editing this meeting, instead of a new one
    back: Literal["settings"] | None = None  # or to the person's own Google page


class GoogleOAuthComplete(Input):
    code: str = Field(min_length=1, max_length=2000)
    state: str = Field(min_length=1, max_length=4000)


class IntegrationOut(BaseModel):
    provider: str
    status: str
    configured: bool
    connected_email: str | None = None
    scopes: list[str] = Field(default_factory=list)
    connected_at: datetime | None = None
    expires_at: datetime | None = None
    metadata: dict[str, str] = Field(default_factory=dict)


class GoogleOAuthStartOut(BaseModel):
    authorization_url: str


class FirefliesTranscriptImportRequest(Input):
    transcript_id: str = Field(min_length=2)


class FirefliesConnectRequest(Input):
    api_key: str = Field(min_length=8, max_length=512, pattern=r"^[\x21-\x7e]+$")


class FirefliesTranscriptSummaryOut(BaseModel):
    id: str
    title: str | None = None
    date: datetime | None = None
    duration_minutes: float | None = None


class DashboardCounts(BaseModel):
    members: int
    dues_cycles: int
    events: int
    campaigns: int
    links: int
    reports: int = 0
    paid_members: int
    pending_members: int
    tasks: int = 0
    pending_tasks: int = 0
    meetings: int = 0


class RecentActivityItem(BaseModel):
    type: str
    title: str
    description: str
    created_at: datetime
    # What the item points at, so the dashboard can link to it.
    entity_id: int | None = None
    actor: str | None = None
    amount: float | None = None
    status: str | None = None


class ReportMetricOut(BaseModel):
    metric_key: str
    label: str
    actual_value: str
    target_value: str | None = None
    met_target: bool | None = None
    score: float | None = None
    status: str
    operator: str | None = None
    raw_actual: float | None = None
    raw_target: float | None = None


class ReportCategorySnapshotOut(BaseModel):
    category_key: str
    title: str
    weight: float
    category_score: float
    metrics: list[ReportMetricOut] = Field(default_factory=list)


class ReportCategoryNarrativeOut(BaseModel):
    category_key: str
    title: str
    headline_verdict: str
    went_well: list[str] = Field(default_factory=list)
    underperformed: list[str] = Field(default_factory=list)
    watch_out_flag: str | None = None


class ReportRecommendationOut(BaseModel):
    data_finding: str
    action: str
    expected_outcome: str
    priority: str
    responsible_role: str


class ReportNarrativeOut(BaseModel):
    executive_summary: list[str] = Field(default_factory=list)
    period_highlights: list[str] = Field(default_factory=list)
    categories: list[ReportCategoryNarrativeOut] = Field(default_factory=list)
    recommendations: list[ReportRecommendationOut] = Field(default_factory=list)
    handover_note: list[str] = Field(default_factory=list)


class ReportSummaryOut(BaseModel):
    id: int
    workspace_id: int
    title: str
    period_start: str
    period_end: str
    period_label: str | None = None
    status: str
    overall_score: float | None = None
    overall_grade: str | None = None
    generated_at: datetime | None = None
    pdf_url: str | None = None
    created_at: datetime


class ReportDetailOut(ReportSummaryOut):
    enabled_categories: list[str] = Field(default_factory=list)
    context_notes: str | None = None
    generation_error: str | None = None
    data_snapshot: list[ReportCategorySnapshotOut] = Field(default_factory=list)
    ai_narrative: ReportNarrativeOut | None = None


class ReportGenerateRequest(Input):
    title: str = Field(min_length=4, max_length=180)
    period_start: str
    period_end: str
    period_label: str | None = None
    enabled_categories: list[str] = Field(
        default_factory=lambda: ["membership", "dues", "events", "meetings", "fundraising", "communication", "ai_usage"]
    )
    context_notes: str | None = None


class WorkspaceLatestReport(BaseModel):
    id: int
    title: str
    period_label: str | None = None
    status: str
    overall_score: float | None = None
    overall_grade: str | None = None
    generated_at: datetime | None = None


class WorkspaceOverview(BaseModel):
    workspace: WorkspaceOut
    counts: DashboardCounts
    recent_events: list[EventOut]
    upcoming_events: list[EventOut] = Field(default_factory=list)
    active_campaigns: list[CampaignOut]
    dues_cycles: list[DuesCycleOut]
    links: list[LinkOut]
    announcements: list[AnnouncementOut]
    recent_activity: list[RecentActivityItem] = Field(default_factory=list)
    latest_report: WorkspaceLatestReport | None = None


class TaskCreate(Input):
    title: str = Field(min_length=2, max_length=180)
    description: str | None = None
    assigned_to_member_id: int | None = None
    due_date: str | None = None
    priority: str = "medium"
    status: str = "todo"
    linked_module: str | None = None
    linked_id: int | None = None


class TaskUpdate(Changes):
    keep = frozenset({"title", "priority", "status"})

    title: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = None
    assigned_to_member_id: int | None = None
    due_date: str | None = None
    priority: str | None = None
    status: str | None = None


class TaskStatusUpdate(Input):
    status: Literal["todo", "in_progress", "blocked", "done"]


class NotificationOut(BaseModel):
    id: int
    title: str
    body: str = ""
    link: str | None = None
    read_at: datetime | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationsOut(BaseModel):
    items: list[NotificationOut]
    unread: int


class TaskOut(BaseModel):
    id: int
    workspace_id: int
    title: str
    description: str | None = None
    assigned_to_member_id: int | None = None
    assigned_to_name: str | None = None
    due_date: str | None = None
    priority: str
    status: str
    mine: bool = False  # given to the person asking
    linked_module: str | None = None
    linked_id: int | None = None
    created_by_user_id: int | None = None
    created_at: datetime


class MeetingCreate(Input):
    title: str = Field(min_length=2, max_length=180)
    meeting_type: str = "general"
    scheduled_for: MeetingTime
    venue: Short | None = None
    virtual_link: WebLink = None
    agenda: Agenda = Field(default_factory=list)
    quorum_threshold: int | None = None
    duration_minutes: int = Field(default=60, ge=15, le=600)
    time_zone: TimeZone = "Africa/Lagos"
    # Who to invite: every member, or the ones chosen. Guests are people outside the workspace (Google only).
    invite_members: bool = False
    invitee_member_ids: MemberIds = Field(default_factory=list)
    guest_emails: GuestEmails = Field(default_factory=list)
    # Google: the person's own account ("mine") or the shared one ("workspace")
    schedule_on_google: bool = False
    google_account: Literal["mine", "workspace"] | None = None
    create_meet_link: bool = True
    add_fireflies_notetaker: bool = False


class MeetingUpdate(Changes):
    keep = frozenset({
        "title", "meeting_type", "scheduled_for", "agenda", "status", "duration_minutes", "time_zone",
        "invite_members", "invitee_member_ids", "guest_emails",
    })

    title: str | None = Field(default=None, min_length=2, max_length=180)
    meeting_type: str | None = None
    scheduled_for: MeetingTime | None = None
    venue: Short | None = None
    virtual_link: WebLink = None
    agenda: Agenda | None = None
    quorum_threshold: int | None = None
    status: Short | None = None
    duration_minutes: int | None = Field(default=None, ge=15, le=600)
    time_zone: TimeZone | None = None
    invite_members: bool | None = None
    invitee_member_ids: MemberIds | None = None
    guest_emails: GuestEmails | None = None
    # Only instructions for this save; not kept on the meeting.
    schedule_on_google: bool = False
    google_account: Literal["mine", "workspace"] | None = None
    create_meet_link: bool = False
    add_fireflies_notetaker: bool = False


class MeetingMinutesUpdate(Changes):
    keep = frozenset({"decisions"})

    summary: str | None = None
    content: str | None = Field(default=None, max_length=400_000)
    attendance_summary: str | None = None
    decisions: list[str] | None = None


class TranscriptFileOut(BaseModel):
    text: str


class AttendanceUpdate(Input):
    member_ids: MemberIds
    others: list[Short] = Field(default_factory=list, max_length=200)  # people who were there but aren't members


class TranscriptUpload(Input):
    transcript: str = Field(min_length=10, max_length=2_000_000)  # the route explains the real limit
    draft: bool = True  # also have AI write the minutes from it


class MeetingOut(BaseModel):
    id: int
    workspace_id: int
    title: str
    meeting_type: str
    scheduled_for: str
    venue: str | None = None
    virtual_link: str | None = None
    agenda: list[str] = Field(default_factory=list)
    quorum_threshold: int | None = None
    status: str
    transcript: str | None = None
    transcript_source: str | None = None
    attendee_count: int = 0
    created_by_user_id: int | None = None
    created_at: datetime
    virtual_link_provider: str | None = None
    calendar_event_link: str | None = None
    scheduling_warning: str | None = None
    duration_minutes: int = 60
    minutes_state: Literal["none", "drafting", "draft", "published"] = "none"


class IntegrationStatusOut(BaseModel):
    """What meeting pages need to know; readable by anyone who can view meetings."""

    google_connected: bool
    google_calendar: bool
    google_email: str | None = None
    fireflies_connected: bool
    # The asking person's own Google account, and whether they could connect one
    my_google_calendar: bool = False
    my_google_email: str | None = None
    can_connect_google: bool = False
    is_demo: bool = False
    my_google_gmail: bool = False
    email_invites: bool = False  # this person's messages can be emailed
    email_from: str | None = None  # the Gmail they go out from; None means Quorum's own address
    ai_ready: bool = False


class MeetingMinutesOut(BaseModel):
    id: int
    meeting_id: int
    summary: str | None = None
    content: str | None = None
    attendance_summary: str | None = None
    decisions: list[str] = Field(default_factory=list)
    ai_status: str = "draft"
    generated_by_model: str | None = None
    generated_at: datetime | None = None
    generation_error: str | None = None
    published_at: datetime | None = None
    published_by_user_id: int | None = None
    created_at: datetime
    updated_at: datetime


class ActionItemCreate(Input):
    description: str = Field(min_length=2)
    assigned_to_member_id: int | None = None
    due_date: str | None = None


class ActionItemUpdate(Changes):
    keep = frozenset({"description"})

    description: str | None = Field(default=None, min_length=2, max_length=500)
    assigned_to_member_id: int | None = None
    due_date: DayText | None = None


class ActionItemOut(BaseModel):
    id: int
    meeting_id: int
    description: str
    assigned_to_member_id: int | None = None
    assigned_to_name: str | None = None
    due_date: str | None = None
    status: str
    generated_by: str | None = None
    created_at: datetime


class InviteeOut(BaseModel):
    member_id: int
    name: str


class MeetingDetailOut(MeetingOut):
    invite_members: bool = False
    invitees: list[InviteeOut] = Field(default_factory=list)
    guest_emails: list[str] = Field(default_factory=list)  # only for people who can manage meetings
    guest_count: int = 0
    # Who was there: None until someone records it or a call does
    present: list[InviteeOut] | None = None
    present_others: list[str] = Field(default_factory=list)
    attendance_source: str | None = None
    attendance_line: str | None = None
    on_google: bool = False
    can_manage: bool = False
    can_publish: bool = False
    minutes: MeetingMinutesOut | None = None
    action_items: list[ActionItemOut] = Field(default_factory=list)


class BudgetCreate(Input):
    name: str = Field(min_length=2, max_length=180)
    description: str | None = None
    period_label: str | None = None


class BudgetUpdate(Changes):
    keep = frozenset({"name", "status"})

    name: str | None = Field(default=None, min_length=2, max_length=180)
    description: str | None = None
    period_label: str | None = None
    status: Literal["draft", "active", "closed"] | None = None


class BudgetLineUpdate(Changes):
    keep = frozenset({"name", "planned_amount"})

    name: str | None = Field(default=None, min_length=2, max_length=180)
    planned_amount: Money | None = None
    notes: str | None = None


class ExpenditureUpdate(Changes):
    keep = frozenset({"amount"})

    amount: Money | None = None
    notes: str | None = None
    spent_at: str | None = None


class ExpenditureOut(BaseModel):
    id: int
    budget_line_id: int
    amount: float
    notes: str | None = None
    spent_at: str | None = None
    created_at: datetime


class BudgetLineCreate(Input):
    name: str = Field(min_length=2, max_length=180)
    planned_amount: Money
    notes: str | None = None


class ExpenditureCreate(Input):
    amount: Money
    notes: str | None = None
    spent_at: str | None = None


class BudgetLineOut(BaseModel):
    id: int
    budget_id: int
    name: str
    planned_amount: float
    actual_amount: float
    notes: str | None = None
    created_at: datetime


class BudgetOut(BaseModel):
    id: int
    workspace_id: int
    name: str
    description: str | None = None
    period_label: str | None = None
    status: str
    planned_total: float
    actual_total: float
    created_at: datetime


class BudgetDetailOut(BudgetOut):
    lines: list[BudgetLineOut] = Field(default_factory=list)
