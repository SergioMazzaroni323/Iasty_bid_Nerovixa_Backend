from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile, status
from pydantic import EmailStr
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import get_db
from app.dependencies import get_current_user
from app.models.invitation import InvitationStatus, JobInvitation, OnboardingSubmission
from app.models.user import User
from app.schemas.auth import MessageResponse
from app.schemas.invitation import InvitationResponse, to_invitation_response
from app.services.invitations import (
    MAX_PHOTO_BYTES,
    get_user_invitation,
    list_user_invitations,
    same_image,
    sniff_image_type,
)

router = APIRouter(prefix="/invitations", tags=["invitations"])


def _get_or_404(db: Session, user: User, public_id: str) -> JobInvitation:
    invitation = get_user_invitation(db, user, public_id)
    if not invitation:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    return invitation


@router.get("", response_model=list[InvitationResponse])
def my_invitations(current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return [to_invitation_response(inv) for inv in list_user_invitations(db, current_user)]


@router.get("/{public_id}", response_model=InvitationResponse)
def get_invitation(public_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return to_invitation_response(_get_or_404(db, current_user, public_id))


@router.post("/{public_id}/cancel", response_model=InvitationResponse)
def cancel_invitation(public_id: str, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    invitation = _get_or_404(db, current_user, public_id)
    if invitation.status == InvitationStatus.submitted:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Onboarding was already submitted")
    invitation.status = InvitationStatus.cancelled
    db.commit()
    db.refresh(invitation)
    return to_invitation_response(invitation)


async def _read_photo(upload: UploadFile, label: str) -> tuple[bytes, str]:
    data = await upload.read(MAX_PHOTO_BYTES + 1)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"{label} photo is required")
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"{label} photo must be {MAX_PHOTO_BYTES // (1024 * 1024)} MB or smaller",
        )
    content_type = sniff_image_type(data)
    if not content_type:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail=f"{label} photo must be a JPEG, PNG or WebP image"
        )
    return data, content_type


@router.post("/{public_id}/onboarding", response_model=MessageResponse, status_code=status.HTTP_201_CREATED)
async def submit_onboarding(
    public_id: str,
    first_name: Annotated[str, Form(min_length=1, max_length=128)],
    last_name: Annotated[str, Form(min_length=1, max_length=128)],
    birthday: Annotated[date, Form()],
    phone: Annotated[str, Form(min_length=5, max_length=64)],
    email: Annotated[EmailStr, Form()],
    address: Annotated[str, Form(min_length=3, max_length=1000)],
    photo1: Annotated[UploadFile, File()],
    photo2: Annotated[UploadFile, File()],
    website: Annotated[str | None, Form(max_length=2048)] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    invitation = _get_or_404(db, current_user, public_id)
    if invitation.status == InvitationStatus.cancelled:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="This invitation was cancelled")
    if invitation.status == InvitationStatus.submitted:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Onboarding was already submitted")

    if birthday >= date.today():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Birthday must be in the past")

    website = (website or "").strip() or None
    if website and not website.lower().startswith(("http://", "https://")):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Website must start with http:// or https://")

    photo1_data, photo1_type = await _read_photo(photo1, "First")
    photo2_data, photo2_type = await _read_photo(photo2, "Second")
    if same_image(photo1_data, photo2_data):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Please upload two different photos")

    db.add(
        OnboardingSubmission(
            invitation_id=invitation.id,
            first_name=first_name.strip(),
            last_name=last_name.strip(),
            birthday=birthday,
            phone=phone.strip(),
            email=str(email).lower(),
            address=address.strip(),
            website=website,
            photo1=photo1_data,
            photo1_content_type=photo1_type,
            photo2=photo2_data,
            photo2_content_type=photo2_type,
        )
    )
    invitation.status = InvitationStatus.submitted
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Onboarding was already submitted")

    return MessageResponse(message="Onboarding submitted successfully.")
