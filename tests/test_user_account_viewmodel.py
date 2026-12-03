import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, patch

from src.dtos.user_account import UserAccountDTO
from src.viewmodels.user_account import UserAccountViewModel


class UserAccountViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_user(self, user_id: int = 0) -> UserAccountDTO:
        """Create a representative account DTO for view-model tests.

        Args:
            user_id: ID to assign to the account.

        Returns:
            A populated user-account DTO.
        """
        return UserAccountDTO(
            org_id=4,
            user_id=user_id,
            user_name="account.user",
            pass_hash="stored-hash",
            user_role="Admin",
            change_pass=True,
            created_on=datetime(2026, 11, 21, 14, 50, tzinfo=UTC),
            created_by="creator",
            updated_on=datetime(2026, 11, 22, 14, 50, tzinfo=UTC),
            updated_by="editor",
        )

    def test_copy_preserves_account_and_audit_fields(self) -> None:
        """Copy account fields and audit metadata into the view model."""
        user = self.make_user(user_id=12)
        view_model = UserAccountViewModel()

        view_model.copy(user)

        self.assertEqual(view_model.org_id, user.org_id)
        self.assertEqual(view_model.user_id, user.user_id)
        self.assertEqual(view_model.user_name, user.user_name)
        self.assertEqual(view_model.pass_hash, user.pass_hash)
        self.assertEqual(view_model.user_role, user.user_role)
        self.assertEqual(view_model.change_pass, user.change_pass)
        self.assertEqual(view_model.created_at, user.created_on)
        self.assertEqual(view_model.created_by, user.created_by)
        self.assertEqual(view_model.updated_at, user.updated_on)
        self.assertEqual(view_model.updated_by, user.updated_by)

    def test_to_dto_sets_audit_fields_for_new_account(self) -> None:
        """Set creation and update audit fields for a new account."""
        created_at = datetime(2026, 11, 23, 14, 50, tzinfo=UTC)
        updated_at = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = UserAccountViewModel(
            user_name="account.user",
            pass_hash="stored-hash",
            user_role="Admin",
            change_pass=True,
        )

        with (
            patch("src.viewmodels.user_account.datetime") as mock_datetime,
            patch(
                "src.viewmodels.user_account.get_user_name",
                side_effect=["creator", "editor"],
            ),
        ):
            mock_datetime.now.side_effect = [created_at, updated_at]
            converted = view_model.to_dto()

        self.assertEqual(view_model.org_id, 0)
        self.assertEqual(converted.org_id, 0)
        self.assertEqual(converted.user_name, "account.user")
        self.assertEqual(converted.pass_hash, "stored-hash")
        self.assertEqual(converted.user_role, "Admin")
        self.assertTrue(converted.change_pass)
        self.assertEqual(converted.created_on, created_at)
        self.assertEqual(converted.created_by, "creator")
        self.assertEqual(converted.updated_on, updated_at)
        self.assertEqual(converted.updated_by, "editor")

    def test_to_dto_preserves_creation_audit_fields_for_existing_account(
        self,
    ) -> None:
        """Keep creation audit metadata and refresh update metadata."""
        user = self.make_user(user_id=12)
        updated_at = datetime(2026, 11, 24, 14, 50, tzinfo=UTC)
        view_model = UserAccountViewModel()
        view_model.copy(user)

        with (
            patch("src.viewmodels.user_account.datetime") as mock_datetime,
            patch(
                "src.viewmodels.user_account.get_user_name",
                return_value="updated-editor",
            ),
        ):
            mock_datetime.now.return_value = updated_at
            converted = view_model.to_dto()

        self.assertEqual(converted.org_id, user.org_id)
        self.assertEqual(converted.created_on, user.created_on)
        self.assertEqual(converted.created_by, user.created_by)
        self.assertEqual(converted.updated_on, updated_at)
        self.assertEqual(converted.updated_by, "updated-editor")

    async def test_save_hashes_password_and_copies_generated_id(self) -> None:
        """Hash the entered password and copy the model-generated account ID."""
        model = AsyncMock()

        async def save_user(user: UserAccountDTO) -> None:
            user.user_id = 12

        model.save.side_effect = save_user
        view_model = UserAccountViewModel(
            org_id=4,
            user_name="account.user",
            user_role="Admin",
            password_1="secret",
            change_pass=True,
        )

        with (
            patch(
                "src.viewmodels.user_account.hash_password", return_value="hashed"
            ) as hash_password,
            patch(
                "src.viewmodels.user_account.UserAccountDTO.log_change"
            ) as log_change,
            patch(
                "src.viewmodels.user_account.UserAccountModel", return_value=model
            ) as model_class,
        ):
            await view_model.save()

        self.assertEqual(view_model.user_id, 12)
        self.assertEqual(view_model.pass_hash, "hashed")
        hash_password.assert_called_once_with("secret")
        log_change.assert_called_once_with(0)
        model_class.assert_called_once_with()
        model.save.assert_awaited_once()
        saved_user = model.save.await_args.args[0]
        self.assertEqual(saved_user.org_id, 4)
        self.assertEqual(saved_user.user_name, "account.user")
        self.assertEqual(saved_user.pass_hash, "hashed")

    async def test_save_preserves_id_when_model_does_not_assign_one(self) -> None:
        """Leave the account ID unchanged when the model does not update it."""
        model = AsyncMock()
        view_model = UserAccountViewModel(
            org_id=4,
            user_id=7,
            user_name="account.user",
        )

        with (
            patch("src.viewmodels.user_account.hash_password", return_value="hashed"),
            patch("src.viewmodels.user_account.UserAccountDTO.log_change"),
            patch("src.viewmodels.user_account.UserAccountModel", return_value=model),
        ):
            await view_model.save()

        self.assertEqual(view_model.user_id, 7)
        model.save.assert_awaited_once()

    async def test_save_propagates_model_error(self) -> None:
        """Propagate errors raised while saving an account."""
        model = AsyncMock()
        model.save.side_effect = RuntimeError("save failed")
        view_model = UserAccountViewModel(org_id=4, user_name="account.user")

        with (
            patch("src.viewmodels.user_account.hash_password", return_value="hashed"),
            patch("src.viewmodels.user_account.UserAccountDTO.log_change"),
            patch("src.viewmodels.user_account.UserAccountModel", return_value=model),
            self.assertRaisesRegex(RuntimeError, "save failed"),
        ):
            await view_model.save()

        model.save.assert_awaited_once()

    async def test_copy_action_copies_account_dto(self) -> None:
        """Dispatch a copy action using the supplied account DTO."""
        view_model = UserAccountViewModel()
        user = self.make_user(user_id=12)

        result = await view_model._on_call("copy", user=user)

        self.assertIsNone(result)
        self.assertEqual(view_model.user_id, 12)
        self.assertEqual(view_model.org_id, user.org_id)

    async def test_save_action_dispatches_to_save(self) -> None:
        """Dispatch a save action to the view-model save method."""
        view_model = UserAccountViewModel()
        view_model.save = AsyncMock()

        await view_model._on_call("save")

        view_model.save.assert_awaited_once_with()

    async def test_load_action_copies_loaded_account(self) -> None:
        """Load an account by ID and copy it into the view model."""
        model = AsyncMock()
        model.load.return_value = self.make_user(user_id=12)
        view_model = UserAccountViewModel()

        with patch("src.viewmodels.user_account.UserAccountModel", return_value=model):
            await view_model._on_call("load", user_id=12)

        model.load.assert_awaited_once_with(user_id=12)
        self.assertEqual(view_model.user_id, 12)
        self.assertEqual(view_model.org_id, 4)
        self.assertEqual(view_model.user_name, "account.user")

    async def test_load_action_without_result_preserves_view_model(self) -> None:
        """Preserve current fields when a requested account is not found."""
        model = AsyncMock()
        model.load.return_value = None
        view_model = UserAccountViewModel()
        view_model.copy(self.make_user(user_id=12))

        with patch("src.viewmodels.user_account.UserAccountModel", return_value=model):
            await view_model._on_call("load", user_id=15)

        model.load.assert_awaited_once_with(user_id=15)
        self.assertEqual(view_model.user_id, 12)
        self.assertEqual(view_model.org_id, 4)
        self.assertEqual(view_model.user_name, "account.user")

    async def test_load_without_id_and_unknown_action_do_not_query(self) -> None:
        """Ignore incomplete load and unknown actions without querying."""
        view_model = UserAccountViewModel()

        with patch("src.viewmodels.user_account.UserAccountModel") as model_class:
            await view_model._on_call("load")
            await view_model._on_call("unknown")

        model_class.assert_not_called()


if __name__ == "__main__":
    unittest.main()
