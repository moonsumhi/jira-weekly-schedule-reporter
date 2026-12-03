import unittest
from unittest.mock import AsyncMock, patch

from app.db import startup


class SystemMenuSyncTests(unittest.IsolatedAsyncioTestCase):
    async def test_new_submenu_is_added_without_overwriting_existing_settings(self):
        existing = {"title": "사용자 지정 이름", "icon": "custom", "link": "/old"}
        menu = {
            "submenus": [existing],
            "sub_order": ["/old"],
        }
        collection = type("Menus", (), {})()
        collection.find_one = AsyncMock(return_value=menu)
        collection.update_one = AsyncMock()
        extras = {"example": {"submenus": [
            {"title": "기본 이름", "icon": "default", "link": "/old"},
            {"title": "새 메뉴", "icon": "new", "link": "/new"},
        ]}}

        with patch.object(startup, "_SYSTEM_MENU_EXTRAS", extras), patch.object(
            startup.MongoClientManager, "get_menus_collection", return_value=collection
        ):
            await startup.seed_system_menu_extras()

        collection.update_one.assert_awaited_once_with(
            {"slug": "example"},
            {"$set": {"submenus": [existing, extras["example"]["submenus"][1]],
                      "sub_order": ["/old", "/new"]}},
        )
        self.assertEqual(menu["submenus"], [existing])

    async def test_repeated_sync_does_not_rewrite_existing_submenus(self):
        collection = type("Menus", (), {})()
        collection.find_one = AsyncMock(return_value={
            "submenus": [{"title": "사용자 지정", "icon": "custom", "link": "/old"}],
        })
        collection.update_one = AsyncMock()

        with patch.object(startup, "_SYSTEM_MENU_EXTRAS", {
            "example": {"submenus": [{"title": "기본", "icon": "default", "link": "/old"}]}
        }), patch.object(startup.MongoClientManager, "get_menus_collection", return_value=collection):
            await startup.seed_system_menu_extras()

        collection.update_one.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
