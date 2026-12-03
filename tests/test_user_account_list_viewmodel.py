import unittest
from datetime import UTC, datetime
from unittest.mock import AsyncMock, MagicMock, call, patch

from src.dtos.user_account import UserAccountDTO
from src.viewmodels.user_account_list import UserAccountListViewModel


class UserAccountListViewModelTests(unittest.IsolatedAsyncioTestCase):
    def make_user(self, user_id: int = 0) -> UserAccountDTO:
        """Create a representative account DTO for list-view-model tests.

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

    def make_view_model(
        self,
    ) -> tuple[UserAccountListViewModel, MagicMock, AsyncMock]:
        """Build a view model with mocked grid and account model.

        Returns:
            The view model, grid mock, and model mock.
        """
        users = MagicMock()
        model = AsyncMock()
        with (
            patch("src.viewmodels.user_account_list.GridList", return_value=users),
            patch(
                "src.viewmodels.user_account_list.UserAccountModel",
                return_value=model,
            ),
            patch.object(UserAccountListViewModel, "subscribe"),
        ):
            view_model = UserAccountListViewModel()
        return view_model, users, model

    def test_initialization_creates_grid_model_and_load_subscription(self) -> None:
        """Initialize the grid and model and subscribe to list reloads."""
        users = MagicMock()
        model = AsyncMock()

        with (
            patch("src.viewmodels.user_account_list.GridList", return_value=users),
            patch(
                "src.viewmodels.user_account_list.UserAccountModel",
                return_value=model,
            ),
            patch.object(UserAccountListViewModel, "subscribe") as subscribe,
        ):
            view_model = UserAccountListViewModel()

        self.assertIs(view_model.users, users)
        self.assertIs(view_model.model, model)
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)
        subscribe.assert_called_once_with(
            channel="user_login_list", message="load", handler=view_model._on_load
        )

    async def test_load_converts_accounts_and_replaces_grid_contents(self) -> None:
        """Convert loaded account DTOs to dictionaries for the grid."""
        view_model, users, model = self.make_view_model()
        accounts = [self.make_user(user_id=12), self.make_user(user_id=13)]
        model.list.return_value = accounts

        await view_model.load()

        model.list.assert_awaited_once_with()
        users.replace.assert_called_once_with(
            [account.to_dict() for account in accounts]
        )

    async def test_load_replaces_grid_with_empty_list(self) -> None:
        """Clear the grid when the model returns no accounts."""
        view_model, users, model = self.make_view_model()
        model.list.return_value = []

        await view_model.load()

        users.replace.assert_called_once_with([])

    async def test_load_failure_preserves_grid_without_replacing_contents(self) -> None:
        """Propagate list failures without replacing current grid contents."""
        view_model, users, model = self.make_view_model()
        model.list.side_effect = RuntimeError("list failed")

        with self.assertRaisesRegex(RuntimeError, "list failed"):
            await view_model.load()

        users.replace.assert_not_called()

    async def test_load_action_and_notification_dispatch_to_load(self) -> None:
        """Handle both explicit load actions and subscribed notifications."""
        view_model, users, model = self.make_view_model()
        model.list.return_value = []

        action_result = await view_model._on_call("load")
        await view_model._on_load()

        self.assertIsNone(action_result)
        self.assertEqual(model.list.await_count, 2)
        self.assertEqual(users.replace.call_args_list, [call([]), call([])])

    async def test_user_selection_updates_id_and_delete_enabled_state(self) -> None:
        """Convert the selected ID and enable deletion only for nonzero IDs."""
        view_model, _, _ = self.make_view_model()

        await view_model._on_call("user_selected", user_id="12")

        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

        await view_model._on_call("user_selected", user_id="0")

        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_missing_or_invalid_selection_does_not_change_selection(self) -> None:
        """Keep the selection unchanged when its ID is absent or invalid."""
        view_model, _, _ = self.make_view_model()
        view_model.selected_id = 8
        view_model.delete_enabled = True

        await view_model._on_call("user_selected")
        self.assertEqual(view_model.selected_id, 8)
        self.assertTrue(view_model.delete_enabled)

        with self.assertRaises(ValueError):
            await view_model._on_call("user_selected", user_id="not-an-id")

        self.assertEqual(view_model.selected_id, 8)
        self.assertTrue(view_model.delete_enabled)

    async def test_delete_uses_supplied_id_reloads_and_resets_selection(self) -> None:
        """Delete the requested account, reload the grid, and reset selection."""
        view_model, users, model = self.make_view_model()
        view_model.selected_id = 99
        view_model.delete_enabled = True
        model.list.return_value = [self.make_user(user_id=12)]

        result = await view_model._on_call("delete", user_id=12)

        self.assertIsNone(result)
        self.assertEqual(model.method_calls, [call.delete(user_id=12), call.list()])
        users.replace.assert_called_once_with([self.make_user(user_id=12).to_dict()])
        self.assertEqual(view_model.selected_id, 0)
        self.assertFalse(view_model.delete_enabled)

    async def test_delete_without_id_does_not_delete_or_reload(self) -> None:
        """Ignore delete actions with a missing or zero account ID."""
        for kwargs in ({}, {"user_id": 0}):
            with self.subTest(kwargs=kwargs):
                view_model, users, model = self.make_view_model()
                view_model.selected_id = 8
                view_model.delete_enabled = True

                await view_model._on_call("delete", **kwargs)

                model.delete.assert_not_awaited()
                model.list.assert_not_awaited()
                users.replace.assert_not_called()
                self.assertEqual(view_model.selected_id, 8)
                self.assertTrue(view_model.delete_enabled)

    async def test_delete_failure_preserves_selection_and_does_not_reload(self) -> None:
        """Propagate delete failures without reloading or clearing selection."""
        view_model, users, model = self.make_view_model()
        model.delete.side_effect = RuntimeError("delete failed")
        view_model.selected_id = 12
        view_model.delete_enabled = True

        with self.assertRaisesRegex(RuntimeError, "delete failed"):
            await view_model._on_call("delete", user_id=12)

        model.list.assert_not_awaited()
        users.replace.assert_not_called()
        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

    async def test_reload_failure_after_delete_preserves_selection(self) -> None:
        """Keep selection and grid intact if reloading after deletion fails."""
        view_model, users, model = self.make_view_model()
        model.list.side_effect = RuntimeError("reload failed")
        view_model.selected_id = 12
        view_model.delete_enabled = True

        with self.assertRaisesRegex(RuntimeError, "reload failed"):
            await view_model._on_call("delete", user_id=12)

        model.delete.assert_awaited_once_with(user_id=12)
        users.replace.assert_not_called()
        self.assertEqual(view_model.selected_id, 12)
        self.assertTrue(view_model.delete_enabled)

    async def test_unknown_action_has_no_effect(self) -> None:
        """Ignore unknown actions without touching the model or grid."""
        view_model, users, model = self.make_view_model()
        view_model.selected_id = 8
        view_model.delete_enabled = True

        result = await view_model._on_call("unknown")

        self.assertIsNone(result)
        model.list.assert_not_awaited()
        model.delete.assert_not_awaited()
        users.replace.assert_not_called()
        self.assertEqual(view_model.selected_id, 8)
        self.assertTrue(view_model.delete_enabled)


if __name__ == "__main__":
    unittest.main()
