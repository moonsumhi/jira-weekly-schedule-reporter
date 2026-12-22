"""SR deployment API. IDs are calendar month + regular round (e.g. 2026-12-2)."""
import asyncio
from typing import Annotated, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query, Response
from pydantic import BaseModel, ConfigDict, Field

from app.db.mongo import MongoClientManager as M
from app.models.user import UserPublic
from app.routers.auth import get_current_user
from app.services import inspection_work_plans as documents
from app.services.sr import deployments as d, deployment_reports as reports
from app.services.sr import deployment_hwpx, deployment_markdown

router = APIRouter()
Kind = Literal['PLAN', 'RESULT']


def operator(user: UserPublic = Depends(get_current_user)):
    d.allow(d.can_read(user))
    return user


Operator = Annotated[UserPublic, Depends(operator)]


class Input(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True, str_max_length=5000)


class Edit(Input):
    version: int = Field(ge=1)


class Schedule(Edit):
    lead_id: str | None = None
    start: str | None = None
    end: str | None = None
    actual_start: str | None = None
    actual_end: str | None = None


class Phase(Edit):
    action: Literal['cancel']
    reason: str


class Selection(Edit):
    ids: list[str] = Field(min_length=1, max_length=200)
    reason: str = ''


class Arrange(Edit):
    action: Literal['remove', 'order']
    position: int = 1
    scheduled: str = ''
    document_note: str = ''
    reason: str = ''


class Move(Edit):
    target: str
    reason: str


class Link(Edit):
    kind: Kind
    entry_id: str
    sr_ids: list[str] = Field(min_length=1, max_length=500)
    plan_id: str = ''
    remove: bool = False


class Document(Edit):
    kind: Kind
    action: Literal['draft', 'save', 'refresh', 'confirm']
    notes: dict[str, str] | None = None
    worker_ids: dict[str, list[str] | None] = Field(default_factory=dict)
    excluded_images: dict[str, list[str]] = Field(default_factory=dict)
    reason: str = ''


@router.get('')
async def index(user: Operator, month: str = ''):
    if month:
        d.validate_month(month)
    return [d.summary(doc) async for doc in d.rounds().find(
        {'month': month} if month else {},
        {'history': 0, 'reports.snapshot': 0, 'reports.notes': 0, 'reports.excluded_images': 0, 'links': 0}
    ).sort('_id', -1)]


@router.post('/months/{month}')
async def create(month: str, user: Operator):
    await d.create(month, user)
    return await index(user, month)


@router.get('/leads')
async def leads(user: Operator):
    d.allow(d.is_sr_manager(user))
    return [{'id': str(u['_id']), 'name': u.get('full_name') or u['email']}
            async for u in M.get_users_collection().find(d.lead_query(), {'full_name': 1, 'email': 1}).sort('full_name', 1)]


@router.get('/candidates')
async def candidates(user: Operator, search: str = Query('', max_length=200), review: bool = False,
                     offset: int = Query(0, ge=0)):
    return await d.available(search, review, offset)


@router.get('/sr/{sid}')
async def history(sid: str, user: UserPublic = Depends(get_current_user)):
    return await d.history_for_sr(sid, user)


@router.get('/documents')
async def search_documents(user: Operator, kind: Kind, search: str = Query('', max_length=200),
                           asset: str = Query('', max_length=200)):
    d.allow(d.has_job(user))
    found = await documents.search_documents(search, kind=kind, asset_search=asset)
    return [reports.pack(r) for r in found['items']]


@router.get('/documents/{entry_id}')
async def links(entry_id: str, user: Operator):
    d.allow(d.has_job(user))
    data = []
    async for doc in d.rounds().find({'links.id': entry_id}).sort('_id', -1):
        ref = next(r for r in doc['links'] if r['id'] == entry_id)
        if not ref['sr_ids']:
            continue
        data.append({'id': doc['_id'], 'numbers': [
            r['sr_no'] for r in doc['items'] if r['sr_id'] in ref['sr_ids']]})
    return data


@router.get('/{key}')
async def detail(key: str, user: Operator):
    return await reports.detail(await d.get(key), user)


@router.put('/{key}/schedule')
async def schedule(key: str, body: Schedule, user: Operator):
    await d.schedule(await d.get(key, body.version), body, user)


@router.post('/{key}/phase')
async def phase(key: str, body: Phase, user: Operator):
    await reports.cancel(await d.get(key, body.version), body, user)


@router.post('/{key}/items')
async def add(key: str, body: Selection, user: Operator):
    await d.add(await d.get(key, body.version), body, user)


@router.put('/{key}/items/{sid}')
async def arrange(key: str, sid: str, body: Arrange, user: Operator):
    await d.arrange(await d.get(key, body.version), sid, body, user)


@router.post('/{key}/items/{sid}/move')
async def move(key: str, sid: str, body: Move, user: Operator):
    doc = await d.get(key)
    row = d.item(doc, sid)
    if (row.get('moving') or row.get('to')) != body.target:
        d.check(doc['version'] == body.version, '회차가 변경되었습니다.', 409)
    await d.transfer(doc, sid, body.target, body.reason, user)


@router.put('/{key}/links')
async def link(key: str, body: Link, user: Operator):
    await reports.link(await d.get(key, body.version), body, user)


@router.post('/{key}/reports')
async def report(key: str, body: Document, user: Operator):
    await reports.report(await d.get(key, body.version), body, user)


@router.get('/{key}/reports/{kind}/{edition}/{extension}')
async def download_report(key: str, kind: Kind, edition: int, extension: Literal['hwpx', 'md'],
                          user: Operator, version: int | None = None):
    doc = await d.get(key, version)
    selected = next((r for r in doc['reports'] if r['kind'] == kind and r['edition'] == edition), None)
    d.check(selected, '해당 판본을 찾을 수 없습니다.', 404)
    pages = (await reports.present(doc, selected, user))['pages']
    if extension == 'md':
        export, media_type = deployment_markdown.export, 'text/markdown'
    else:
        export, media_type = deployment_hwpx.export, 'application/hwp+zip'
    content = await asyncio.to_thread(export, pages)
    name = reports.filename(doc, selected, extension)
    return Response(content, media_type=media_type, headers={
        'Content-Disposition': "attachment; filename*=UTF-8''" + quote(name), 'Cache-Control': 'private, no-store'})
