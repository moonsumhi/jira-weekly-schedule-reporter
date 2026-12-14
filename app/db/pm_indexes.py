"""PM 컬렉션 MongoDB 인덱스 초기화."""
import logging

from pymongo.errors import DuplicateKeyError

from app.db.mongo import MongoClientManager


async def create_pm_indexes() -> None:
    db = MongoClientManager.get_db()

    await db[MongoClientManager.PM_ORGANIZATIONS].create_index("slug", unique=True)

    await db[MongoClientManager.PM_ORG_MEMBERS].create_index(
        [("org_id", 1), ("user_id", 1)], unique=True
    )
    await db[MongoClientManager.PM_ORG_MEMBERS].create_index("user_id")

    await db[MongoClientManager.PM_PROJECTS].create_index(
        [("org_id", 1), ("key", 1)], unique=True
    )
    await db[MongoClientManager.PM_PROJECTS].create_index("org_id")

    await db[MongoClientManager.PM_PROJECT_MEMBERS].create_index(
        [("project_id", 1), ("user_id", 1)], unique=True
    )
    await db[MongoClientManager.PM_PROJECT_MEMBERS].create_index("user_id")

    await db[MongoClientManager.PM_PROJECT_ACCESS_REQUESTS].create_index(
        [("project_id", 1), ("user_id", 1)], unique=True
    )
    await db[MongoClientManager.PM_PROJECT_ACCESS_REQUESTS].create_index(
        [("project_id", 1), ("status", 1)]
    )

    await db[MongoClientManager.PM_ISSUES].create_index(
        [("project_id", 1), ("number", 1)], unique=True
    )
    await db[MongoClientManager.PM_ISSUES].create_index([("project_id", 1), ("status", 1)])
    await db[MongoClientManager.PM_ISSUES].create_index("assignee_id")
    await db[MongoClientManager.PM_ISSUES].create_index("sprint_id")

    work = db[MongoClientManager.PM_ANNUAL_WORK]
    await work.create_index([("year", 1), ("category", 1), ("name", 1)], unique=True)
    await work.create_index("issues.id", unique=True, partialFilterExpression={"issues.id": {"$exists": True}})
    await work.create_index([("year", 1), ("templates.id", 1)], unique=True,
                            partialFilterExpression={"templates.id": {"$exists": True}})
    # 수동 생성과 자동 생성이 같은 회차를 동시에 확인하는 경우도 보호한다.
    try:
        await db[MongoClientManager.PM_ISSUES].create_index(
            [("recurring_template_id", 1), ("occurrence_date", 1)], unique=True,
            partialFilterExpression={"recurring_template_id": {"$type": "objectId"},
                                     "occurrence_date": {"$type": "string"}},
        )
    except DuplicateKeyError:
        logging.getLogger(__name__).exception("기존 반복 이슈에 중복 회차가 있어 고유 인덱스를 만들 수 없습니다.")

    await db[MongoClientManager.PM_SPRINTS].create_index("project_id")

    await db[MongoClientManager.PM_LABELS].create_index(
        [("project_id", 1), ("name", 1)], unique=True
    )

    await db[MongoClientManager.PM_ISSUE_COMMENTS].create_index("issue_id")
    await db[MongoClientManager.PM_ISSUE_HISTORY].create_index("issue_id")
