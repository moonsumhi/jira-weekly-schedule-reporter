"""Personal presets for work-plan and work-result documents."""

import asyncio
import json
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field

from app.db.mongo import MongoClientManager
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.services.work_document_assets import require_job
from app.services.work_documents import DocumentImportError, import_document
from app.services.work_form_import import map_document
from app.utils.mongo import oid

router = APIRouter()
MAX_PRESETS = 20
MAX_IMPORT_BYTES = 50 * 1024 * 1024
MAX_PRESET_BYTES = 12 * 1024 * 1024
IMPORT_SUFFIXES = ('.hwp', '.hwpx', '.doc', '.docx')


class PresetCreate(BaseModel):
    template_id: str
    name: str = Field(min_length=1, max_length=80)
    data: dict[str, Any]


def _collection():
    return MongoClientManager.get_db()['work_document_presets']


async def _template(template_id: str):
    template = await MongoClientManager.get_form_templates_collection().find_one({
        '_id': oid(template_id), 'menu': {'$regex': '^job$', '$options': 'i'},
        'is_deleted': {'$ne': True},
    })
    title = ''.join(str(template.get('title', '')).split()) if template else ''
    if not template or not title.startswith(('작업계획서', '작업결과서')):
        raise HTTPException(422, '작업계획서 또는 작업결과서 양식을 선택해 주세요.')
    return template


def _validate_data(data: dict[str, Any]) -> None:
    if len(json.dumps(data, ensure_ascii=False, default=str).encode('utf-8')) > MAX_PRESET_BYTES:
        raise HTTPException(413, '프리셋 내용은 12MB 이하로 저장해 주세요.')


def _to_out(doc: dict) -> dict:
    return {
        'id': str(doc['_id']), 'template_id': doc['template_id'],
        'name': doc['name'], 'data': doc['data'],
        'created_at': doc['created_at'].isoformat(),
    }


async def _create(template_id: str, name: str, data: dict[str, Any], user: UserPublic) -> dict:
    await _template(template_id)
    name = name.strip()
    if not name or len(name) > 80:
        raise HTTPException(422, '프리셋 이름은 1~80자로 입력해 주세요.')
    _validate_data(data)
    scope = {'owner_id': str(user.id), 'template_id': template_id}
    collection = _collection()
    if await collection.find_one({**scope, 'name': name}):
        raise HTTPException(409, '같은 문서 종류에 동일한 이름의 프리셋이 있습니다.')
    if await collection.count_documents(scope) >= MAX_PRESETS:
        raise HTTPException(409, '문서 종류별 프리셋은 최대 20개까지 저장할 수 있습니다.')
    doc = {**scope, 'name': name, 'data': data, 'created_at': datetime.now(timezone.utc)}
    result = await collection.insert_one(doc)
    doc['_id'] = result.inserted_id
    return _to_out(doc)


@router.get('')
async def list_presets(template_id: str = Query(...), user: UserPublic = Depends(get_current_user)):
    require_job(user)
    await _template(template_id)
    docs = await _collection().find({
        'owner_id': str(user.id), 'template_id': template_id,
    }).sort('created_at', -1).to_list(length=MAX_PRESETS + 1)
    return [_to_out(doc) for doc in docs]


@router.post('', status_code=201)
async def create_preset(payload: PresetCreate, user: UserPublic = Depends(get_current_user)):
    require_job(user)
    return await _create(payload.template_id, payload.name, payload.data, user)


@router.post('/import', status_code=201)
async def import_preset(
    template_id: str = Form(...), name: str = Form(...), file: UploadFile = File(...),
    user: UserPublic = Depends(get_current_user),
):
    require_job(user)
    template = await _template(template_id)
    if not (file.filename or '').lower().endswith(IMPORT_SUFFIXES):
        raise HTTPException(415, 'HWP, HWPX, DOC, DOCX 파일만 가져올 수 있습니다.')
    content = await file.read(MAX_IMPORT_BYTES + 1)
    if len(content) > MAX_IMPORT_BYTES:
        raise HTTPException(413, '파일 크기가 50MB를 초과합니다.')
    try:
        markdown, warnings = await asyncio.to_thread(import_document, content, file.filename or '')
        data, mapping_warnings = await asyncio.to_thread(map_document, markdown, template.get('sections', []))
    except DocumentImportError as exc:
        raise HTTPException(422, str(exc)) from exc
    if not data:
        raise HTTPException(422, '문서에서 프리셋으로 저장할 내용을 찾지 못했습니다.')
    preset = await _create(template_id, name, data, user)
    return {**preset, 'warnings': warnings + mapping_warnings}


@router.delete('/{preset_id}', status_code=204)
async def delete_preset(preset_id: str, user: UserPublic = Depends(get_current_user)):
    require_job(user)
    result = await _collection().delete_one({'_id': oid(preset_id), 'owner_id': str(user.id)})
    if not result.deleted_count:
        raise HTTPException(404, '프리셋을 찾을 수 없습니다.')
