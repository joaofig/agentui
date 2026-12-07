from datetime import datetime

from beartype import beartype
from nicemvvm.tools.user import get_user_name
from pydantic import BaseModel


@beartype
def std_date_time(dt: datetime) -> str:
    text: str = dt.isoformat().replace("T", " ")[:18]
    return text


class ReadOnlyDTO(BaseModel):
    created_on: datetime = datetime.now()
    created_by: str = ""

    @property
    def display_created_on(self) -> str:
        return std_date_time(self.created_on)

    def to_dict(self) -> dict:
        return {
            "created_on": self.created_on.isoformat(),
            "created_by": self.created_by,
            "display_created_on": self.display_created_on,
        }

    def log_change(self, own_id: int):
        if own_id == 0:
            self.created_on = datetime.now()
            self.created_by = get_user_name()


class BaseDTO(ReadOnlyDTO):
    updated_on: datetime = datetime.now()
    updated_by: str = ""

    def to_dict(self) -> dict:
        return {
            "updated_on": self.updated_on.isoformat(),
            "updated_by": self.updated_by,
            "display_updated_on": self.display_updated_on,
        } | super().to_dict()

    def log_change(self, own_id: int):
        self.updated_on = datetime.now()
        self.updated_by = get_user_name()

        super().log_change(own_id)

    @property
    def display_created_on(self) -> str:
        return std_date_time(self.created_on)

    @property
    def display_updated_on(self) -> str:
        return std_date_time(self.updated_on)
