from typing import Literal, Optional
from pydantic import BaseModel, Field


class RegisterRequest(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: str = Field(..., max_length=254)
    mobile_number: str = Field(..., min_length=8, max_length=20)
    password: str = Field(..., min_length=12, max_length=128)


class RegisterResponse(BaseModel):
    message: str
    challenge_id: str
    expires_in_seconds: int
    resend_cooldown_seconds: int
    masked_mobile: str


class SendOTPRequest(BaseModel):
    challenge_id: Optional[str] = None
    email: Optional[str] = None
    purpose: Literal["registration", "password_reset"]


class SendOTPResponse(BaseModel):
    message: str
    challenge_id: Optional[str] = None
    expires_in_seconds: int
    resend_cooldown_seconds: int


class VerifyOTPRequest(BaseModel):
    challenge_id: str = Field(..., min_length=10, max_length=128)
    otp: str = Field(..., pattern=r"^\d{6}$")
    purpose: Literal["registration", "password_reset"]


class VerifyOTPResponse(BaseModel):
    message: str
    verified: bool
    purpose: str
    reset_token: Optional[str] = None
    reset_expires_in_seconds: Optional[int] = None


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=254)
    password: str = Field(..., min_length=1, max_length=128)


class UserPublic(BaseModel):
    id: int
    full_name: str
    email: str
    mobile_masked: str
    is_mobile_verified: bool
    account_status: str


class AuthSessionResponse(BaseModel):
    message: str
    user: UserPublic


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., max_length=254)


class ForgotPasswordResponse(BaseModel):
    message: str
    challenge_id: Optional[str] = None
    expires_in_seconds: int
    resend_cooldown_seconds: int


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(..., min_length=20, max_length=256)
    new_password: str = Field(..., min_length=12, max_length=128)


class MessageResponse(BaseModel):
    message: str


class CsrfResponse(BaseModel):
    csrf_token: str
