import logging
from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import BaseModel
from sqlalchemy.orm import Session, joinedload

from app.config import settings
from app.database import get_db
from app.dependencies import get_current_admin
from app.models.invitation import JobInvitation, OnboardingSubmission
from app.models.job import Job
from app.models.scrape_session import ScrapeSession, UserImportedRealJob, UserImportedTemplate
from app.models.user import User, UserStatus
from app.schemas.auth import MessageResponse, NewPassword, UserResponse
from app.schemas.invitation import AdminInvitationListResponse, to_admin_invitation_response
from app.services import gmail
from app.services.security import generate_token, hash_password, utcnow

router = APIRouter(prefix="/admin", tags=["admin"])
logger = logging.getLogger(__name__)


class AdminUserResponse(UserResponse):
    created_at: str | None = None


class AdminUserListResponse(BaseModel):
    items: list[AdminUserResponse]
    total: int


class UpdateStatusRequest(BaseModel):
    status: UserStatus


class AdminResetPasswordRequest(BaseModel):
    password: NewPassword | None = None


def _serialize_user(user: User) -> AdminUserResponse:
    return AdminUserResponse(
        id=user.id,
        email=user.email,
        is_verified=user.is_verified,
        role=user.role,
        status=user.status,
        created_at=user.created_at.isoformat() if user.created_at else None,
    )


@router.get("/users", response_model=AdminUserListResponse)
def list_users(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    users = db.query(User).order_by(User.id.asc()).all()
    return AdminUserListResponse(
        items=[_serialize_user(user) for user in users],
        total=len(users),
    )


@router.post("/users/{user_id}/status", response_model=AdminUserResponse)
def update_user_status(
    user_id: int,
    payload: UpdateStatusRequest,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.email.lower() == settings.admin_email.lower():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot change the primary admin account status",
        )

    next_status = UserStatus(payload.status)

    if next_status == UserStatus.active and not user.is_verified:
        # Admin approval also confirms the account is ready to use
        user.is_verified = True
        user.verification_token = None
        user.verification_token_expires = None

    user.status = next_status
    db.commit()
    db.refresh(user)
    return _serialize_user(user)


@router.post("/users/{user_id}/reset-password", response_model=MessageResponse)
def admin_reset_password(
    user_id: int,
    payload: AdminResetPasswordRequest = AdminResetPasswordRequest(),
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if payload.password:
        user.hashed_password = hash_password(payload.password)
        user.reset_token = None
        user.reset_token_expires = None
        db.commit()
        return MessageResponse(message="Password updated successfully.")

    token = generate_token()
    user.reset_token = token
    user.reset_token_expires = utcnow() + timedelta(hours=settings.reset_token_expire_hours)
    db.commit()

    reset_url = f"{settings.frontend_url}/reset-password?token={token}"
    try:
        gmail.send_password_reset_email(user.email, reset_url)
    except Exception as exc:
        logger.exception("Failed to send admin-initiated reset email")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Failed to send reset email. Please try again later.",
        ) from exc

    return MessageResponse(message="Password reset link sent to the user.")


@router.delete("/users/{user_id}", response_model=MessageResponse)
def delete_user(
    user_id: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")

    if user.id == current_admin.id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove your own account")

    if user.email.lower() == settings.admin_email.lower():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Cannot remove the primary admin account")

    db.query(Job).filter(Job.user_id == user.id).delete(synchronize_session=False)
    db.query(ScrapeSession).filter(ScrapeSession.user_id == user.id).delete(synchronize_session=False)
    db.query(UserImportedTemplate).filter(UserImportedTemplate.user_id == user.id).delete(synchronize_session=False)
    db.query(UserImportedRealJob).filter(UserImportedRealJob.user_id == user.id).delete(synchronize_session=False)
    invitation_ids = [row[0] for row in db.query(JobInvitation.id).filter(JobInvitation.user_id == user.id).all()]
    if invitation_ids:
        db.query(OnboardingSubmission).filter(OnboardingSubmission.invitation_id.in_(invitation_ids)).delete(
            synchronize_session=False
        )
        db.query(JobInvitation).filter(JobInvitation.id.in_(invitation_ids)).delete(synchronize_session=False)
    db.delete(user)
    db.commit()

    return MessageResponse(message="Account removed.")


@router.get("/invitations", response_model=AdminInvitationListResponse)
def list_invitations(
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    invitations = (
        db.query(JobInvitation)
        .options(
            joinedload(JobInvitation.invited_job),
            joinedload(JobInvitation.user),
            joinedload(JobInvitation.submission),
        )
        .order_by(JobInvitation.id.desc())
        .all()
    )
    return AdminInvitationListResponse(
        items=[to_admin_invitation_response(inv) for inv in invitations],
        total=len(invitations),
    )


@router.get("/invitations/{public_id}/photos/{photo_number}")
def get_onboarding_photo(
    public_id: str,
    photo_number: int,
    current_admin: User = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    if photo_number not in (1, 2):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")
    submission = (
        db.query(OnboardingSubmission)
        .join(JobInvitation, OnboardingSubmission.invitation_id == JobInvitation.id)
        .filter(JobInvitation.public_id == public_id)
        .first()
    )
    if not submission:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Photo not found")
    data = submission.photo1 if photo_number == 1 else submission.photo2
    content_type = submission.photo1_content_type if photo_number == 1 else submission.photo2_content_type
    # Personal data: never cache, never sniff
    return Response(
        content=data,
        media_type=content_type,
        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
    )
