"""Shared Drive XLSX configuration and callback protection."""

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import jwt
from fastapi import HTTPException
from openpyxl import Workbook

from app.routers import drive_excel


DOCUMENT_ID = "507f1f77bcf86cd799439011"
SECRET = "a" * 64


class DriveExcelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.owner = SimpleNamespace(id="owner", full_name="작성자", email="owner@example.com")
        self.editor = SimpleNamespace(id="editor", full_name="편집자", email="editor@example.com")
        self.document = {
            "_id": DOCUMENT_ID, "kind": "excel", "title": "작업표", "owner_id": "owner",
            "is_shared": True, "editor_ids": ["editor"],
        }

    async def test_config_creates_xlsx_and_respects_view_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(drive_excel, "STORAGE", Path(directory)), \
                 patch.object(drive_excel, "get_accessible_drive_document",
                              new=AsyncMock(return_value=self.document)), \
                 patch.dict("os.environ", {"ONLYOFFICE_JWT_SECRET": SECRET}):
                result = await drive_excel.excel_config(DOCUMENT_ID, False, self.editor)
                self.assertTrue(Path(directory, f"{DOCUMENT_ID}.xlsx").is_file())
                self.assertEqual(result["config"]["documentType"], "cell")
                self.assertEqual(result["config"]["editorConfig"]["mode"], "edit")
                self.assertEqual(result["config"]["document"]["fileType"], "xlsx")
                self.assertEqual(result["config"]["document"]["permissions"]["edit"], True)
                viewed = await drive_excel.excel_config(DOCUMENT_ID, True, self.editor)
                self.assertEqual(viewed["config"]["editorConfig"]["mode"], "view")

    async def test_callback_requires_document_server_signature(self):
        token = jwt.encode({"scope": "callback", "document": DOCUMENT_ID}, SECRET, algorithm="HS256")
        with patch.dict("os.environ", {"ONLYOFFICE_JWT_SECRET": SECRET}):
            with self.assertRaises(HTTPException) as raised:
                await drive_excel.excel_callback(DOCUMENT_ID, None, token, None)
        self.assertEqual(raised.exception.status_code, 403)

    def test_workbook_text_is_searchable(self):
        workbook = Workbook()
        workbook.active["A1"] = "서버 자산"
        workbook.active["B1"] = "담당자"
        stream = BytesIO()
        workbook.save(stream)
        self.assertIn("서버 자산", drive_excel._workbook_search_text(stream.getvalue()))
