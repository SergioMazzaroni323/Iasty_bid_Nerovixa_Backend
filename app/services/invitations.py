import hashlib
from datetime import date

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, joinedload

from app.models.invitation import InvitationStatus, InvitedJob, JobInvitation
from app.models.user import User, UserRole

# Seeded invitation(s). Stored in the database on startup; edit rows in the DB to change them.
INVITED_JOB_DEFINITIONS = [
    {
        "company_name": "Digital Joy",
        "required_role": "AI-trainer",
        "pay_rate": "$50/hour",
        "manager": "Severino Vento",
        "employment_type": "Contract",
        "start_date": date(2026, 11, 25),
        "end_date": date(2027, 11, 24),
    },
]

MAX_PHOTO_BYTES = 8 * 1024 * 1024
ALLOWED_PHOTO_TYPES = {"image/jpeg", "image/png", "image/webp"}


def seed_invited_jobs(db: Session) -> None:
    for data in INVITED_JOB_DEFINITIONS:
        exists = (
            db.query(InvitedJob)
            .filter(
                InvitedJob.company_name == data["company_name"],
                InvitedJob.required_role == data["required_role"],
            )
            .first()
        )
        if not exists:
            db.add(InvitedJob(**data))
    db.commit()


def ensure_user_invitations(db: Session, user: User) -> None:
    """Give a (non-admin) user an invitation for every invited job they don't have yet."""
    if user.role == UserRole.admin:
        return
    have = {
        row[0]
        for row in db.query(JobInvitation.invited_job_id).filter(JobInvitation.user_id == user.id).all()
    }
    missing = [job.id for job in db.query(InvitedJob.id).all() if job.id not in have]
    if not missing:
        return
    for job_id in missing:
        db.add(JobInvitation(user_id=user.id, invited_job_id=job_id))
    try:
        db.commit()
    except IntegrityError:
        # A concurrent request created them first (unique user/job index)
        db.rollback()


def list_user_invitations(db: Session, user: User) -> list[JobInvitation]:
    ensure_user_invitations(db, user)
    return (
        db.query(JobInvitation)
        .options(joinedload(JobInvitation.invited_job))
        .filter(JobInvitation.user_id == user.id, JobInvitation.status != InvitationStatus.cancelled)
        .order_by(JobInvitation.id.asc())
        .all()
    )


def get_user_invitation(db: Session, user: User, public_id: str) -> JobInvitation | None:
    return (
        db.query(JobInvitation)
        .options(joinedload(JobInvitation.invited_job))
        .filter(JobInvitation.public_id == public_id, JobInvitation.user_id == user.id)
        .first()
    )


def sniff_image_type(data: bytes) -> str | None:
    """Detect the real image type from the file's magic bytes (don't trust the browser's label)."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if len(data) >= 12 and data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def same_image(a: bytes, b: bytes) -> bool:
    return hashlib.sha256(a).digest() == hashlib.sha256(b).digest()
