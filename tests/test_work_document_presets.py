import unittest
from io import BytesIO
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import HTTPException
from fastapi import UploadFile

from app.routers import work_document_presets as presets


class WorkDocumentPresetTests(unittest.IsolatedAsyncioTestCase):
    async def test_create_rejects_twenty_first_preset_for_same_document_kind(self):
        collection = SimpleNamespace(
            find_one=AsyncMock(return_value=None),
            count_documents=AsyncMock(return_value=20),
            insert_one=AsyncMock(),
        )
        user = SimpleNamespace(id='user-1')
        with patch.object(presets, '_template', new=AsyncMock(return_value={'title': '작업계획서(서비스)'})), \
                patch.object(presets, '_collection', return_value=collection):
            with self.assertRaises(HTTPException) as raised:
                await presets._create('template-1', '정기 작업', {'기본 정보': {}}, user)
        self.assertEqual(raised.exception.status_code, 409)
        self.assertEqual(collection.count_documents.await_args.args[0], {
            'owner_id': 'user-1', 'template_id': 'template-1',
        })
        collection.insert_one.assert_not_awaited()

    async def test_create_rejects_oversized_preset_before_insert(self):
        collection = SimpleNamespace(
            find_one=AsyncMock(return_value=None),
            count_documents=AsyncMock(return_value=0),
            insert_one=AsyncMock(),
        )
        with patch.object(presets, '_template', new=AsyncMock(return_value={'title': '작업결과서'})), \
                patch.object(presets, '_collection', return_value=collection):
            with self.assertRaises(HTTPException) as raised:
                await presets._create('template-2', '큰 문서', {'본문': {'내용': '가' * 4_500_000}}, SimpleNamespace(id='user-1'))
        self.assertEqual(raised.exception.status_code, 413)
        collection.insert_one.assert_not_awaited()

    async def test_word_import_maps_into_selected_document_kind(self):
        file = UploadFile(filename='작업결과.docx', file=BytesIO(b'word content'))
        template = {'title': '작업결과서', 'sections': [{'title': '작업 결과', 'fields': []}]}
        mapped = {'작업 결과': {'내용': '완료'}}
        create = AsyncMock(return_value={'id': 'preset-1', 'name': '결과 반복 작업'})
        with patch.object(presets, '_template', new=AsyncMock(return_value=template)), \
                patch.object(presets, 'import_document', return_value=('작업 완료', [])), \
                patch.object(presets, 'map_document', return_value=(mapped, [])), \
                patch.object(presets, '_create', new=create):
            result = await presets.import_preset('template-result', '결과 반복 작업', file,
                                                 SimpleNamespace(id='user-1', is_admin=True, permissions=[]))
        self.assertEqual(result['id'], 'preset-1')
        self.assertEqual(result['warnings'], [])
        self.assertEqual(create.await_args.args[:3], ('template-result', '결과 반복 작업', mapped))


if __name__ == '__main__':
    unittest.main()
