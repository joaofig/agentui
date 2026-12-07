import hashlib
from datetime import datetime
from typing import Self

from nicemvvm.tools.user import dict_to_datetime
from pydantic import Field

from src.dtos.base import BaseDTO


def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode()).hexdigest()


USER_ROLES = ["Admin", "User"]


class UserAccountDTO(BaseDTO):
    org_id: int
    user_id: int
    user_name: str
    pass_hash: str
    user_role: str
    change_pass: bool = False
    created_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    created_by: str = ""
    updated_on: datetime = Field(default_factory=lambda: datetime.now().astimezone())
    updated_by: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> Self:
        return cls(
            org_id=data.get("org_id", 0),
            user_id=data.get("user_id", 0),
            user_name=data.get("user_name", ""),
            pass_hash=data.get("pass_hash", ""),
            user_role=data.get("user_role", ""),
            change_pass=data.get("change_pass", False),
            created_on=dict_to_datetime(data, "created_on"),
            created_by=data.get("created_by", "system"),
            updated_on=dict_to_datetime(data, "updated_on"),
            updated_by=data.get("updated_by", "system"),
        )

    def to_dict(self) -> dict:
        return {
            "org_id": self.org_id,
            "user_id": self.user_id,
            "user_name": self.user_name,
            "pass_hash": self.pass_hash,
            "user_role": self.user_role,
            "created_on": self.created_on.isoformat(),
            "created_by": self.created_by,
            "updated_on": self.updated_on.isoformat(),
            "updated_by": self.updated_by,
            "change_pass": self.change_pass,
            "display_updated_on": self.display_updated_on,
            "display_created_on": self.display_created_on,
        }
