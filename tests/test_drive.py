"""Shared drive access rules."""

import unittest
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException

from app.routers import drive


class DriveAccessTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner = SimpleNamespace(id="owner", full_name="작성자", email="owner@example.com")
        self.editor = SimpleNamespace(id="editor", full_name="편집자", email="editor@example.com")
        self.owner.is_admin = False
        self.editor.is_admin = False
        self.now = datetime.now(timezone.utc)

    async def test_private_document_rejects_editor_ids(self):
        payload = drive.DriveDocumentInput(kind="post", title="개인 문서", editor_ids=["editor"])
        with self.assertRaises(HTTPException) as raised:
            await drive.create_document(payload, self.owner)
        self.assertEqual(raised.exception.status_code, 400)

    async def test_shared_visibility_includes_every_authenticated_user(self):
        query = drive._visible_query("viewer")
        self.assertEqual(query, {
            "$or": [{"owner_id": "viewer"}, {"is_shared": True}],
            "is_deleted": {"$ne": True},
        })

    async def test_shared_document_is_viewable_but_only_editors_can_edit(self):
        doc = {"owner_id": "owner", "is_shared": True, "editor_ids": ["editor"]}
        collection = SimpleNamespace(find_one=AsyncMock(return_value=doc))
        viewer = SimpleNamespace(id="viewer")
        with patch.object(drive, "_collection", return_value=collection), patch.object(drive, "parse_oid", return_value="document"):
            result = await drive.get_accessible_drive_document("document", viewer)
            self.assertIs(result, doc)
            with self.assertRaises(HTTPException) as raised:
                await drive.get_accessible_drive_document("document", viewer, require_edit=True)
        self.assertEqual(raised.exception.status_code, 403)

    async def test_editor_cannot_change_share_settings(self):
        doc = {
            "kind": "post", "title": "공유 문서", "content": "내용", "owner_id": "owner",
            "is_shared": True, "editor_ids": ["editor"], "version": 1,
        }
        collection = SimpleNamespace(find_one=AsyncMock(return_value=doc), find_one_and_update=AsyncMock())
        payload = drive.DriveDocumentInput(kind="post", title="수정", content="내용", is_shared=False, expected_version=1)
        with patch.object(drive, "_collection", return_value=collection):
            with self.assertRaises(HTTPException) as raised:
                await drive.update_document("507f1f77bcf86cd799439011", payload, self.editor)
        self.assertEqual(raised.exception.status_code, 403)
        collection.find_one_and_update.assert_not_awaited()

    async def test_owner_can_move_document_to_trash(self):
        document = {"_id": "document", "owner_id": "owner", "parent_id": None}
        collection = SimpleNamespace(
            find_one=AsyncMock(side_effect=[document, None]),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        )
        with patch.object(drive, "_collection", return_value=collection), \
             patch.object(drive, "parse_oid", return_value="document"):
            await drive.delete_document("507f1f77bcf86cd799439011", self.owner)
        self.assertTrue(collection.update_one.await_args.args[1]["$set"]["is_deleted"])

    async def test_non_owner_cannot_move_document_to_trash(self):
        document = {"_id": "document", "owner_id": "owner", "parent_id": None}
        collection = SimpleNamespace(find_one=AsyncMock(return_value=document), update_one=AsyncMock())
        with patch.object(drive, "_collection", return_value=collection), \
             patch.object(drive, "parse_oid", return_value="document"):
            with self.assertRaises(HTTPException) as raised:
                await drive.delete_document("507f1f77bcf86cd799439011", self.editor)
        self.assertEqual(raised.exception.status_code, 403)
        collection.update_one.assert_not_awaited()

    async def test_delete_moves_document_to_trash_without_purging_its_data(self):
        document = {"_id": "document", "owner_id": "owner", "parent_id": None}
        collection = SimpleNamespace(
            find_one=AsyncMock(side_effect=[document, None]),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        )
        with patch.object(drive, "_collection", return_value=collection), \
             patch.object(drive, "parse_oid", return_value="document"):
            await drive._delete_document("document", deleted_by="작성자", user_id="owner", is_admin=False)
        update = collection.update_one.await_args.args[1]
        self.assertTrue(update["$set"]["is_deleted"])
        self.assertEqual(update["$set"]["deleted_by"], "작성자")
        self.assertIn("deleted_at", update["$set"])

    async def test_delete_moves_empty_folder_to_trash(self):
        folder = {"_id": "folder", "owner_id": "owner"}
        folders = SimpleNamespace(
            find_one=AsyncMock(side_effect=[folder, None]),
            update_one=AsyncMock(return_value=SimpleNamespace(matched_count=1)),
        )
        documents = SimpleNamespace(find_one=AsyncMock(return_value=None))
        with patch.object(drive, "_folder_collection", return_value=folders), \
             patch.object(drive, "_collection", return_value=documents), \
             patch.object(drive, "parse_oid", return_value="folder"):
            await drive._move_folder_to_trash("folder", deleted_by="작성자", user_id="owner", is_admin=False)
        self.assertTrue(folders.update_one.await_args.args[1]["$set"]["is_deleted"])

    async def test_owner_can_restore_document_from_trash(self):
        document = {
            "_id": "document", "owner_id": "owner", "is_deleted": True,
            "kind": "post", "title": "Spec", "created_at": "now", "updated_at": "now",
        }
        restored = {**document, "is_deleted": False}
        collection = SimpleNamespace(
            find_one=AsyncMock(return_value=document),
            find_one_and_update=AsyncMock(return_value=restored),
        )
        with patch.object(drive, "_collection", return_value=collection), \
             patch.object(drive, "parse_oid", return_value="document"):
            result = await drive.restore_document("document", self.owner)
        self.assertEqual(result["id"], "document")
        update = collection.find_one_and_update.await_args.args[1]
        self.assertFalse(update["$set"]["is_deleted"])
        self.assertIn("deleted_at", update["$unset"])

    async def test_shared_document_can_have_independent_editors_from_folder(self):
        folder = {"owner_id": "owner", "is_shared": True, "editor_ids": ["editor"]}
        collection = SimpleNamespace(find_one=AsyncMock(return_value=folder))
        with patch.object(drive, "_folder_collection", return_value=collection), patch.object(drive, "parse_oid", return_value="folder"):
            await drive._validate_document_folder("folder", True, "owner")

    async def test_owner_can_move_document_to_accessible_folder(self):
        document = {
            "_id": "document", "kind": "post", "title": "Spec", "content": "", "owner_id": "owner",
            "is_shared": False, "editor_ids": [], "tags": [], "version": 3,
            "created_at": self.now, "updated_at": self.now,
        }
        moved = {**document, "folder_id": "folder", "version": 4}
        collection = SimpleNamespace(
            find_one=AsyncMock(return_value=document),
            find_one_and_update=AsyncMock(return_value=moved),
        )
        payload = drive.DriveDocumentMoveInput(folder_id="folder", expected_version=3)
        with patch.object(drive, "_collection", return_value=collection), \
             patch.object(drive, "parse_oid", return_value="document"), \
             patch.object(drive, "_validate_document_folder", new=AsyncMock()) as validate_folder:
            result = await drive.move_document("document", payload, self.owner)
        self.assertEqual(result["folder_id"], "folder")
        validate_folder.assert_awaited_once_with("folder", False, "owner")
        self.assertEqual(collection.find_one_and_update.await_args.args[1]["$set"]["folder_id"], "folder")

    async def test_shared_child_can_have_independent_editors_from_parent(self):
        parent = {"_id": "parent", "owner_id": "owner", "is_shared": True, "editor_ids": ["other"]}
        collection = SimpleNamespace(find_one=AsyncMock(return_value=parent))
        with patch.object(drive, "_collection", return_value=collection), patch.object(drive, "parse_oid", return_value="parent"):
            await drive._validate_parent("parent", "owner", True)

    async def test_tags_deduplicate_and_reject_oversize(self):
        self.assertEqual(drive._normalize_tags(["운영", " 운영 ", "서버"]), ["운영", "서버"])
        with self.assertRaises(HTTPException):
            drive._normalize_tags(["가" * 41])

    async def test_documents_and_presets_accept_up_to_fifty_tags(self):
        tags = [f"tag-{index}" for index in range(drive.MAX_DRIVE_TAGS)]
        document = drive.DriveDocumentInput(kind="post", title="태그 한도", tags=tags)
        preset = drive.DrivePostPresetInput(name="태그 한도", tags=tags)
        self.assertEqual(len(document.tags), 50)
        self.assertEqual(len(preset.tags), 50)
        with self.assertRaises(ValueError):
            drive.DriveDocumentInput(kind="post", title="초과", tags=[*tags, "overflow"])
        with self.assertRaises(ValueError):
            drive.DrivePostPresetInput(name="초과", tags=[*tags, "overflow"])

    async def test_document_type_defaults_omit_personal_only_types(self):
        defaults = drive._drive_document_type_defaults()
        self.assertIn("none", defaults)
        self.assertIn("resolution", defaults)
        self.assertNotIn("person", defaults)
        self.assertNotIn("inbox", defaults)

    async def test_configured_custom_document_type_is_allowed(self):
        categories = SimpleNamespace(find_one=AsyncMock(return_value={
            "key": "board_document_types",
            "items": [{"label": "회고", "value": "retrospective", "is_active": True}],
        }))
        with patch.object(drive.MongoClientManager, "get_env_categories_collection", return_value=categories):
            self.assertEqual(await drive._configured_drive_doc_type("retrospective"), "retrospective")

    async def test_inactive_document_type_cannot_be_selected_for_new_document(self):
        categories = SimpleNamespace(find_one=AsyncMock(return_value={
            "key": "board_document_types",
            "items": [{"label": "메모", "value": "note", "is_active": False}],
        }))
        with patch.object(drive.MongoClientManager, "get_env_categories_collection", return_value=categories):
            with self.assertRaises(HTTPException) as raised:
                await drive._configured_drive_doc_type("note")
        self.assertEqual(raised.exception.status_code, 400)

    async def test_created_preset_is_scoped_to_current_user_and_reuses_board_collection(self):
        collection = SimpleNamespace(
            count_documents=AsyncMock(return_value=0),
            find_one=AsyncMock(return_value=None),
            insert_one=AsyncMock(return_value=SimpleNamespace(inserted_id="preset-id")),
        )
        payload = drive.DrivePostPresetInput(name="  주간 메모  ", title="주간", content="본문", tags=[" 운영 "])
        with patch.object(drive, "_preset_collection", return_value=collection):
            result = await drive.create_post_preset(payload, self.owner)
        inserted = collection.insert_one.await_args.args[0]
        self.assertEqual(inserted["name"], "주간 메모")
        self.assertEqual(inserted["owner_id"], "owner")
        self.assertEqual(inserted["tags"], ["운영"])
        self.assertEqual(result["id"], "preset-id")
