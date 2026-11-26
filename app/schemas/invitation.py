from datetime import date, datetime

from pydantic import BaseModel

from app.models.invitation import InvitationStatus


class InvitedJobResponse(BaseModel):
    company_name: str
    required_role: str
    pay_rate: str
    manager: str
    employment_type: str
    start_date: date
    end_date: date

    model_config = {"from_attributes": True}


class InvitationResponse(BaseModel):
    id: str  # public id, used in /onboarding/<id>
    status: InvitationStatus
    job: InvitedJobResponse


class OnboardingDetails(BaseModel):
    first_name: str
    last_name: str
    birthday: date
    phone: str
    email: str
    address: str
    website: str | None
    submitted_at: datetime | None

    model_config = {"from_attributes": True}


class AdminInvitationResponse(InvitationResponse):
    user_id: int
    user_email: str
    created_at: datetime | None
    onboarding: OnboardingDetails | None


class AdminInvitationListResponse(BaseModel):
    items: list[AdminInvitationResponse]
    total: int


def to_invitation_response(invitation) -> InvitationResponse:
    return InvitationResponse(
        id=invitation.public_id,
        status=invitation.status,
        job=InvitedJobResponse.model_validate(invitation.invited_job),
    )


def to_admin_invitation_response(invitation) -> AdminInvitationResponse:
    submission = invitation.submission
    return AdminInvitationResponse(
        id=invitation.public_id,
        status=invitation.status,
        job=InvitedJobResponse.model_validate(invitation.invited_job),
        user_id=invitation.user_id,
        user_email=invitation.user.email,
        created_at=invitation.created_at,
        onboarding=OnboardingDetails.model_validate(submission) if submission else None,
    )
