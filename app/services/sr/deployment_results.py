"""Complete SRs after the first signed deployment result has been committed."""
import asyncio
import logging
from datetime import datetime, timedelta

from bson import ObjectId
from pymongo import ReturnDocument

from app.db.mongo import MongoClientManager as M
from app.models.user import UserPublic
from app.services.sr import deployments as d

logger = logging.getLogger(__name__)
OPEN = {'SUBMITTED', 'REVIEWING', 'APPROVED', 'PENDING_INFO', 'ASSIGNED', 'IN_PROGRESS'}


def targets(doc):
    if doc['phase'] != 'REVIEW':
        return []
    return [r for r in doc['items'] if d.included(r) and not r.get('pre_move') and not r.get('to')
            and not r.get('moving') and not r.get('blocked') and not r.get('completed')
            and r['status'] in OPEN and (r.get('result') or {}).get('outcome') in (None, 'SUCCESS')]


def prepare(doc, confirmed, user):
    """Commit the work with the signed edition. A losing version check has no SR side effects."""
    jobs = {r['sr_id']: str(ObjectId()) for r in targets(doc)}
    if jobs:
        doc['completion'] = {
            'jobs': jobs, 'confirmed': confirmed, 'retry_after': d.now() + timedelta(minutes=2),
            'actor': user.model_dump(include={'id', 'email', 'full_name'}),
        }
    for row in doc['items']:
        # Legacy manual requests have finished or expired by this point. Do not repeat PM work.
        op = row.pop('processing', None)
        if op and row['status'] == 'COMPLETED':
            row.update(applied=True, completed=True)
        if (row.get('result') or {}).get('outcome') in ('FAILED', 'ROLLBACK', 'SKIPPED'):
            row['applied'] = True


async def complete_one(doc, row, token, user):
    from app.routers.sr.admin_requests import notify_sr_status

    sid = row['sr_id']
    sr = await d.requests().find_one({'_id': d.oid(sid)})
    when = datetime.fromisoformat(doc['completion']['confirmed'])
    actor = user.full_name or user.email
    if not sr or sr.get('deleted_at'):
        return False
    if sr.get('deployment_item') != token:
        if sr['status'] != row['status'] or (not row['applied'] and d.blocked(sr, row)):
            return False
        year, month = doc['month'].split('-')
        text = (sr.get('process_result') or '').strip()
        message = f"{year}년 {int(month)}월 {doc['number']}차 정기 배포로 요청 사항을 처리했습니다."
        at = (row.get('result') or {}).get('at') or d.on_deployment_date(doc, *d.actual_times(doc))[1]
        updates = {'status': 'COMPLETED', 'actual_completed_at': when, 'deployed': True,
                   'deployed_at': datetime.fromisoformat(at) if at else when,
                   'deployment_item': token, 'updated_at': when, 'updated_by': actor}
        if not text:
            updates['process_result'] = message
        updated = await d.requests().find_one_and_update(
            {'_id': sr['_id'], 'deleted_at': None, 'status': sr['status'],
             'updated_at': sr.get('updated_at'), 'deployment_item': sr.get('deployment_item')},
            {'$set': updates}, return_document=ReturnDocument.AFTER)
        if not updated:
            # Another worker may have finished the same write, or a user changed the SR.
            updated = await d.requests().find_one({'_id': sr['_id'], 'deployment_item': token})
            if not updated:
                return False
        sr = updated

    # Retrying after a crash must not create duplicate status history or send a second email.
    await M.get_db()[M.SR_STATUS_HISTORIES].update_one({'_id': ObjectId(token)}, {'$setOnInsert': {
        'sr_id': sid, 'previous_status': row['status'], 'new_status': 'COMPLETED',
        'reason': doc['_id'] + ' 배포결과서 확정', 'process_result': sr['process_result'],
        'changed_by': actor, 'changed_at': when}}, upsert=True)
    claimed = await d.requests().update_one(
        {'_id': sr['_id'], 'deployment_item': token, 'deployment_notified': {'$ne': token}},
        {'$set': {'deployment_notified': token}})
    if claimed.modified_count and sr['status'] == 'COMPLETED':
        try:
            await notify_sr_status(sr, sr, sid, row['status'], 'COMPLETED', user)
        except Exception:
            logger.exception('Completion notification failed for %s %s', doc['_id'], sid)
    row.update(status='COMPLETED', applied=True, completed=True, error='')
    if not row['result']:
        row['result'] = {'outcome': 'SUCCESS', 'note': '', 'at': d.kst(sr['deployed_at'])}
    return True


async def finish(doc):
    work = doc['completion']
    user = UserPublic(**work['actor'])
    limit = asyncio.Semaphore(6)

    async def process(sid, token):
        row = d.item(doc, sid)
        try:
            async with limit:
                completed = await complete_one(doc, row, token, user)
        except Exception:
            logger.exception('Deployment completion failed for %s %s', doc['_id'], sid)
            row['error'] = 'SR 처리 완료를 자동으로 다시 시도합니다.'
            return None
        del work['jobs'][sid]
        if completed:
            return row['sr_no'] + ' · 처리 완료'
        row['error'] = '확정 후 SR이 변경되어 자동 처리에서 제외했습니다.'
        return row['sr_no'] + ' · 변경으로 제외'

    outcomes = await asyncio.gather(*(process(sid, token) for sid, token in work['jobs'].items()))
    changes = [text for text in outcomes if text]
    if work['jobs']:
        work['retry_after'] = d.now() + timedelta(minutes=1)
        # Repeated failures must not fill up the round history.
        if not changes and work.get('retrying'):
            return
        work['retrying'] = True
    else:
        doc.pop('completion')
    action = 'SR 자동 처리 재시도 대기' if work['jobs'] else 'SR 자동 처리 완료'
    await d.save(doc, user, action, f"{len(changes)}건 확인", changes=changes, finishing=True)


async def run(doc):
    try:
        await finish(doc)
    except Exception:
        # The signed edition and the original tokens are already durable.
        logger.exception('Could not finish confirmed deployment %s', doc['_id'])


async def resume_due():
    while True:
        now = d.now()
        doc = await d.rounds().find_one_and_update(
            {'phase': 'CLOSED', 'completion.retry_after': {'$lte': now}},
            {'$set': {'completion.retry_after': now + timedelta(minutes=2)}},
            return_document=ReturnDocument.AFTER)
        if not doc:
            return
        await run(doc)


async def retry_pending():
    """Recover interrupted confirmations. Only newly committed jobs can be resumed."""
    while True:
        await asyncio.sleep(60)
        try:
            await resume_due()
        except Exception:
            logger.exception('Failed to resume deployment completion')
