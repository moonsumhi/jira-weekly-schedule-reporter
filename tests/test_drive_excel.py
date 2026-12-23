"""Shared Drive XLSX configuration and callback protection."""

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import jwt
from fastapi import HTTPException, UploadFile
from openpyxl import Workbook, load_workbook

from app.routers import drive, drive_excel


DOCUMENT_ID = "507f1f77bcf86cd799439011"
SECRET = "a" * 64


class DriveExcelTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.history_collection = SimpleNamespace(insert_one=AsyncMock())
        self.history_patcher = patch.object(drive, "_history_collection", return_value=self.history_collection)
        self.history_patcher.start()
        self.addCleanup(self.history_patcher.stop)
        self.owner = SimpleNamespace(id="owner", full_name="작성자", email="owner@example.com")
        self.editor = SimpleNamespace(id="editor", full_name="편집자", email="editor@example.com")
        self.document = {
            "_id": DOCUMENT_ID, "kind": "excel", "title": "작업표", "owner_id": "owner",
            "is_shared": True, "editor_ids": ["editor"],
        }

    async def test_thumbnail_uses_first_visible_sheet_and_bounds(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory, f"{DOCUMENT_ID}.xlsx")
            book = Workbook()
            book.active["A1"] = "hidden"
            book.active.sheet_state = "hidden"
            sheet = book.create_sheet("preview")
            sheet["B1"] = 0
            sheet["D7"] = "=SUM(B1:B2)"
            sheet["E8"] = "omitted"
            book.save(path)
            with patch.object(drive_excel, "STORAGE", Path(directory)), patch.object(
                drive_excel, "get_accessible_drive_document", return_value=self.document
            ):
                rows = await drive_excel.excel_thumbnail(DOCUMENT_ID, self.owner)
            self.assertEqual(len(rows), 7)
            self.assertEqual(rows[0], ["", "0", "", ""])
            self.assertEqual(rows[-1], ["", "", "", "=SUM(B1:B2)"])

    async def test_thumbnail_denies_inaccessible_document_before_reading(self):
        with patch.object(drive_excel, "get_accessible_drive_document", side_effect=HTTPException(403)), patch.object(
            drive_excel, "_thumbnail_rows"
        ) as read:
            with self.assertRaises(HTTPException):
                await drive_excel.excel_thumbnail(DOCUMENT_ID, self.editor)
            read.assert_not_called()

    async def test_config_creates_xlsx_and_respects_view_mode(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(drive_excel, "STORAGE", Path(directory)), \
                 patch.object(drive_excel, "get_accessible_drive_document",
                              new=AsyncMock(return_value=self.document)), \
                 patch.object(drive_excel, "record_drive_document_history", new=AsyncMock()), \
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

    def test_callback_cache_path_normalizes_public_virtual_path(self):
        with patch.object(drive_excel, "PUBLIC_URL", "http://10.32.95.10:9000/onlyoffice"):
            path = drive_excel._callback_cache_path(
                "http://10.32.95.10:9000/onlyoffice/cache/files/data/file.xlsx?token=ignored"
            )
        self.assertEqual(path, "/cache/files/data/file.xlsx")

    def test_callback_cache_path_accepts_internal_onlyoffice_url(self):
        with patch.object(drive_excel, "PUBLIC_URL", "http://10.32.95.10:9000/onlyoffice"):
            path = drive_excel._callback_cache_path("http://drive-onlyoffice/cache/files/data/file.xlsx")
        self.assertEqual(path, "/cache/files/data/file.xlsx")

    def test_callback_cache_path_rejects_untrusted_origin(self):
        with patch.object(drive_excel, "PUBLIC_URL", "http://10.32.95.10:9000/onlyoffice"):
            path = drive_excel._callback_cache_path("http://attacker.example/onlyoffice/cache/files/data/file.xlsx")
        self.assertIsNone(path)

    def test_workbook_text_is_searchable(self):
        workbook = Workbook()
        workbook.active["A1"] = "서버 자산"
        workbook.active["B1"] = "담당자"
        stream = BytesIO()
        workbook.save(stream)
        self.assertIn("서버 자산", drive_excel._workbook_search_text(stream.getvalue()))

    def test_csv_converts_to_excel_and_keeps_formula_like_values_as_text(self):
        csv_content = "이름,수식\n홍길동,=1+1\n".encode("utf-8-sig")
        workbook_bytes = drive_excel._csv_to_xlsx(csv_content)
        workbook = load_workbook(BytesIO(workbook_bytes), data_only=False)
        sheet = workbook.active
        self.assertEqual(sheet["A1"].value, "이름")
        self.assertEqual(sheet["A2"].value, "홍길동")
        self.assertEqual(sheet["B2"].value, "=1+1")
        self.assertEqual(sheet["B2"].data_type, "s")
        self.assertIn("홍길동", drive_excel._workbook_search_text(workbook_bytes))
        workbook.close()

    def test_csv_cp949_encoding_converts_to_excel(self):
        workbook_bytes = drive_excel._csv_to_xlsx("이름,부서\n홍길동,운영팀".encode("cp949"))
        workbook = load_workbook(BytesIO(workbook_bytes), data_only=False)
        self.assertEqual(workbook.active["A2"].value, "홍길동")
        self.assertEqual(workbook.active["B2"].value, "운영팀")
        workbook.close()

    async def test_csv_upload_is_saved_as_searchable_xlsx_document(self):
        collection = SimpleNamespace(update_one=AsyncMock())
        database = {"drive_documents": collection}
        csv_file = UploadFile(
            filename="자산목록.csv",
            file=BytesIO("호스트명,IP\n서버-01,10.0.0.1".encode("utf-8-sig")),
        )
        with tempfile.TemporaryDirectory() as directory, \
             patch.object(drive_excel, "STORAGE", Path(directory)), \
             patch.object(drive_excel, "_excel_document", new=AsyncMock(return_value=self.document)), \
             patch.object(drive_excel, "ensure_drive_document_version_baseline", new=AsyncMock()), \
             patch.object(drive_excel, "record_drive_document_history", new=AsyncMock()), \
             patch.object(drive_excel.MongoClientManager, "get_db", return_value=database):
            result = await drive_excel.upload_excel(DOCUMENT_ID, csv_file, self.owner)
            path = Path(directory, f"{DOCUMENT_ID}.xlsx")
            self.assertEqual(result, {"uploaded": True})
            self.assertTrue(path.is_file())
            workbook = load_workbook(path, data_only=False)
            self.assertEqual(workbook.active["A2"].value, "서버-01")
            workbook.close()
            updated = collection.update_one.await_args.args[1]["$set"]
            self.assertIn("서버-01", updated["search_text"])
