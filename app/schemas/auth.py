from typing import Annotated

from pydantic import AfterValidator, BaseModel, EmailStr, Field

from app.models.user import UserRole, UserStatus

BCRYPT_MAX_BYTES = 72


def _check_password_bytes(value: str) -> str:
    if len(value.encode("utf-8")) > BCRYPT_MAX_BYTES:
        raise ValueError(f"Password must be at most {BCRYPT_MAX_BYTES} bytes")
    return value


NewPassword = Annotated[str, Field(min_length=8, max_length=BCRYPT_MAX_BYTES), AfterValidator(_check_password_bytes)]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: NewPassword


class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(max_length=256)


class ForgotPasswordRequest(BaseModel):
    email: EmailStr


class ResetPasswordRequest(BaseModel):
    token: str
    password: NewPassword


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"


class MessageResponse(BaseModel):
    message: str


class UserResponse(BaseModel):
    id: int
    email: str
    is_verified: bool
    role: UserRole = UserRole.user
    status: UserStatus = UserStatus.pending

    model_config = {"from_attributes": True}
