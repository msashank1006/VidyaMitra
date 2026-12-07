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
    otp_mode: str = "test_local"


class SendOTPRequest(BaseModel):
    challenge_id: Optional[str] = None
    email: Optional[str] = None
    purpose: Literal["registration", "password_reset"]


class SendOTPResponse(BaseModel):
    message: str
    challenge_id: Optional[str] = None
    expires_in_seconds: int
    resend_cooldown_seconds: int
    otp_mode: str = "test_local"


class VerifyOTPRequest(BaseModel):
    challenge_id: str = Field(..., min_length=10, max_length=128)
    otp: Optional[str] = Field(default=None, pattern=r"^\d{6}$")
    msg91_access_token: Optional[str] = Field(default=None, min_length=16, max_length=4096)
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
    avatar_url: str = ""


class AuthSessionResponse(BaseModel):
    message: str
    user: UserPublic


class ForgotPasswordRequest(BaseModel):
    email: str = Field(..., max_length=254)
    mobile_number: Optional[str] = Field(default=None, max_length=20)


class ForgotPasswordResponse(BaseModel):
    message: str
    challenge_id: Optional[str] = None
    expires_in_seconds: int
    resend_cooldown_seconds: int
    otp_mode: str = "test_local"


class OtpConfigResponse(BaseModel):
    otp_mode: Literal["test_local", "msg91", "msg91_widget"]
    widget_id: str = ""
    widget_token_auth: str = ""


class OtpDispatchConfirmRequest(BaseModel):
    challenge_id: str = Field(..., min_length=10, max_length=128)
    purpose: Literal["registration", "password_reset"]
    widget_req_id: Optional[str] = Field(default=None, max_length=128)


class OtpDispatchConfirmResponse(BaseModel):
    message: str
    challenge_id: str
    expires_in_seconds: int
    resend_cooldown_seconds: int


class OtpDispatchFailedRequest(BaseModel):
    challenge_id: str = Field(..., min_length=10, max_length=128)
    purpose: Literal["registration", "password_reset"]


class ResetPasswordRequest(BaseModel):
    reset_token: str = Field(..., min_length=20, max_length=256)
    new_password: str = Field(..., min_length=12, max_length=128)


class MessageResponse(BaseModel):
    message: str


class CsrfResponse(BaseModel):
    csrf_token: str
