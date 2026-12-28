"""Candidate contact profile: first name, last name and contact number, shared by sign-up and edits."""
import re
from pydantic import BaseModel, ConfigDict, Field, field_validator

_NAME_BAD = re.compile(r"[0-9@<>{}\[\]\\/|_=+*#$%^&~`\"]")
_PHONE = re.compile(r"\(?\+?[0-9(][0-9 ()\-]*")


def clean_name(value):
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    if not value:
        raise ValueError("Enter your name")
    if len(value) > 80 or _NAME_BAD.search(value):
        raise ValueError("Use letters only, up to 80 characters")
    return value


def _malaysian(national):
    """Group a Malaysian number without its 0 or +60, e.g. 120000000 -> 12-000 0000; None if not one."""
    n = national
    if n.startswith(("1300", "1800")):
        return None
    if n[:1] == "1" and len(n) in (9, 10):                 # mobile: 1X-XXX XXXX, 1X-XXXX XXXX
        return f"{n[:2]}-{n[2:-4]} {n[-4:]}"
    if n[:1] == "3" and len(n) == 9:                       # Klang Valley: 3-XXXX XXXX
        return f"3-{n[1:5]} {n[5:]}"
    if n[:1] in "45679" and len(n) == 8:                   # other states: X-XXX XXXX
        return f"{n[0]}-{n[1:4]} {n[4:]}"
    if n[:1] == "8" and len(n) == 8:                       # Sabah and Sarawak: 8X-XXX XXX
        return f"{n[:2]}-{n[2:5]} {n[5:]}"
    return None


def format_phone(value):
    """One display format for Malaysian numbers: 01100000000, +60110000 0000 and (+60) 11-0000 0000
    all become +60 11-0000 0000. Other numbers keep the shape they were given in."""
    plus = value.lstrip("( ").startswith("+")
    digits = re.sub(r"\D", "", value)
    national = None
    if digits.startswith("60") and (plus or len(digits) in (10, 11, 12)):
        national = digits[2:]
    elif digits.startswith("0"):  # no country code starts with 0, so "+011..." is a local number
        national = digits[1:]
    grouped = _malaysian(national) if national else None
    return f"+60 {grouped}" if grouped else value


def clean_phone(value):
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    digits = re.sub(r"\D", "", value)
    if not _PHONE.fullmatch(value) or not 7 <= len(digits) <= 15:
        raise ValueError("Enter a valid contact number, for example +60 12-000 0000")
    return format_phone(value)


class ProfileFields(BaseModel):
    first_name: str = Field(max_length=200)
    last_name: str = Field(max_length=200)
    phone: str = Field(max_length=40)

    @field_validator("first_name", "last_name")
    @classmethod
    def _name(cls, value):
        return clean_name(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value):
        return clean_phone(value)


class ProfileInput(ProfileFields):
    model_config = ConfigDict(extra="forbid")


def clean_detail(value):
    """An optional short work detail (job title, department): tidy spacing, empty means none."""
    value = re.sub(r"\s+", " ", str(value or "")).strip()
    if len(value) > 120 or re.search(r"[<>{}\\`]|[\x00-\x1f]", value):
        raise ValueError("Use up to 120 characters, without symbols like < > { }")
    return value or None


class AccountInput(BaseModel):
    """Settings > Profile. Staff may leave the phone empty and add a job title and department; candidates keep the
    sign-up rules (name and phone required) and have no work details."""
    model_config = ConfigDict(extra="forbid")
    first_name: str = Field(max_length=200)
    last_name: str = Field(max_length=200)
    phone: str | None = Field(default=None, max_length=40)
    job_title: str | None = Field(default=None, max_length=200)
    department: str | None = Field(default=None, max_length=200)

    @field_validator("first_name", "last_name")
    @classmethod
    def _name(cls, value):
        return clean_name(value)

    @field_validator("phone")
    @classmethod
    def _phone(cls, value):
        return clean_phone(value) if str(value or "").strip() else None

    @field_validator("job_title", "department")
    @classmethod
    def _detail(cls, value):
        return clean_detail(value)


def full_name(user):
    """'First Last', or None when the account has no name yet."""
    if user is None:
        return None
    return " ".join(part for part in (user.first_name, user.last_name) if part) or None


def profile_complete(user):
    return bool(user and user.first_name and user.last_name and user.phone)
