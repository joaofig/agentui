from datetime import datetime
from typing import Any

from nicegui import binding
from nicemvvm.tools.user import get_user_name
from nicemvvm.viewmodels.view_model import ViewModel

from src.dtos.user_account import UserAccountDTO, hash_password
from src.models.user_account import UserAccountModel


@binding.bindable_dataclass
class UserAccountViewModel(ViewModel):
    """View model for editing an individual user account."""

    org_id: int = 0
    user_id: int = 0
    user_name: str = ""
    pass_hash: str = ""
    user_role: str = "User"
    change_pass: bool = False
    created_at: datetime = datetime.now()
    created_by: str = ""
    updated_at: datetime = datetime.now()
    updated_by: str = ""

    password_1: str = ""
    password_2: str = ""

    def __post_init__(self) -> None:
        """Initialize base view-model behavior after dataclass construction."""
        super().__init__()

    async def _on_call(self, msg: str, **kwargs: Any) -> Any:
        """Handle copy, save, and load actions."""
        match msg:
            case "copy":
                self.copy(kwargs.get("user"))

            case "save":
                await self.save()

            case "load":
                if "user_id" in kwargs:
                    model: UserAccountModel = UserAccountModel()
                    u = await model.load(user_id=kwargs.get("user_id", 0))
                    if u:
                        self.copy(u)
        return None

    def copy(self, user: UserAccountDTO) -> None:
        """Copy account and audit fields from a DTO.

        Args:
            user: Source account DTO.
        """
        self.org_id = user.org_id
        self.user_id = user.user_id
        self.user_name = user.user_name
        self.pass_hash = user.pass_hash
        self.user_role = user.user_role
        self.change_pass = user.change_pass
        self.created_at = user.created_on
        self.created_by = user.created_by
        self.updated_at = user.updated_on
        self.updated_by = user.updated_by

    def to_dto(self) -> UserAccountDTO:
        """Build an account DTO with the current fields and audit metadata.

        Returns:
            An account DTO populated from this view model.
        """
        is_old = self.user_id > 0
        return UserAccountDTO(
            org_id=self.org_id,
            user_id=self.user_id,
            user_name=self.user_name,
            pass_hash=self.pass_hash,
            user_role=self.user_role,
            created_on=self.created_at if is_old else datetime.now(),
            created_by=self.created_by if is_old else get_user_name(),
            updated_on=datetime.now(),
            updated_by=get_user_name(),
            change_pass=self.change_pass,
        )

    async def save(self) -> None:
        """Hash the entered password and persist the account."""
        self.pass_hash = hash_password(self.password_1)
        user = self.to_dto()
        user.log_change(self.user_id)
        model: UserAccountModel = UserAccountModel()
        await model.save(user)
        if user.user_id:
            self.user_id = user.user_id
