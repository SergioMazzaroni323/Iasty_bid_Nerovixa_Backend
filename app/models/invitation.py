import enum
import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, Enum, ForeignKey, Index, LargeBinary, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class InvitationStatus(str, enum.Enum):
    invited = "invited"
    submitted = "submitted"
    cancelled = "cancelled"


class InvitedJob(Base):
    """A job offer that gets sent to users as an invitation."""

    __tablename__ = "invited_jobs"

    id: Mapped[int] = mapped_column(primary_key=True)
    company_name: Mapped[str] = mapped_column(String(255), nullable=False)
    required_role: Mapped[str] = mapped_column(String(255), nullable=False)
    pay_rate: Mapped[str] = mapped_column(String(128), nullable=False)
    manager: Mapped[str] = mapped_column(String(255), nullable=False)
    employment_type: Mapped[str] = mapped_column(String(64), nullable=False)
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class JobInvitation(Base):
    """One user's invitation to an InvitedJob. `public_id` is the id used in /onboarding/<id>."""

    __tablename__ = "job_invitations"
    __table_args__ = (
        Index("uq_job_invitations_user_job", "user_id", "invited_job_id", unique=True),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(
        String(36), unique=True, index=True, nullable=False, default=lambda: str(uuid.uuid4())
    )
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True, nullable=False)
    invited_job_id: Mapped[int] = mapped_column(ForeignKey("invited_jobs.id"), index=True, nullable=False)
    status: Mapped[InvitationStatus] = mapped_column(
        Enum(InvitationStatus, native_enum=False, values_callable=lambda e: [i.value for i in e]),
        default=InvitationStatus.invited,
        nullable=False,
    )
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), onupdate=func.now())

    invited_job = relationship("InvitedJob")
    user = relationship("User")
    submission = relationship("OnboardingSubmission", uselist=False, back_populates="invitation")


class OnboardingSubmission(Base):
    """Candidate data submitted from the onboarding page, including both photos."""

    __tablename__ = "onboarding_submissions"

    id: Mapped[int] = mapped_column(primary_key=True)
    invitation_id: Mapped[int] = mapped_column(
        ForeignKey("job_invitations.id"), unique=True, index=True, nullable=False
    )
    first_name: Mapped[str] = mapped_column(String(128), nullable=False)
    last_name: Mapped[str] = mapped_column(String(128), nullable=False)
    birthday: Mapped[date] = mapped_column(Date, nullable=False)
    phone: Mapped[str] = mapped_column(String(64), nullable=False)
    email: Mapped[str] = mapped_column(String(255), nullable=False)
    address: Mapped[str] = mapped_column(Text, nullable=False)
    website: Mapped[str | None] = mapped_column(String(2048), nullable=True)
    photo1: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    photo1_content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    photo2: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    photo2_content_type: Mapped[str] = mapped_column(String(64), nullable=False)
    submitted_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    invitation = relationship("JobInvitation", back_populates="submission")
