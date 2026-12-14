"""Built-in document types used when seeding board settings and migrating old data."""

BOARD_DOCUMENT_TYPE_DEFAULTS: tuple[tuple[str, str, str], ...] = (
    ("없음", "none", ""),
    (
        "빠른 기록",
        "inbox",
        "## 한 줄 요약\n\n## 기록\n\n## 후속 조치\n- [ ] \n",
    ),
    (
        "메모",
        "note",
        "## 개요\n> 핵심 내용을 한두 문장으로 정리합니다.\n\n"
        "## 본문\n\n## 참고 자료 및 관련 문서\n- \n",
    ),
    (
        "아이디어",
        "idea",
        "## 아이디어 한 줄 요약\n\n## 해결하려는 문제\n"
        "- 현재 상황:\n- 불편 또는 기회:\n\n## 제안 내용\n\n"
        "## 기대 효과\n- 사용자:\n- 업무:\n\n"
        "## 실현 가능성과 필요 자원\n- 필요한 사람 또는 시스템:\n- 예상 어려움:\n\n"
        "## 다음 단계\n- [ ] \n",
    ),
    (
        "자료",
        "source",
        "## 자료 정보\n- 제목:\n- 작성자 또는 기관:\n- 작성일:\n- 출처(URL/파일):\n\n"
        "## 핵심 요약\n1. \n2. \n3. \n\n## 업무 관련성\n\n"
        "## 참고할 내용\n\n## 검토 메모\n",
    ),
    (
        "회의",
        "meeting",
        "## 회의 정보\n- 일시:\n- 장소 또는 방식:\n- 참석자:\n- 주관:\n\n"
        "## 회의 목적\n\n## 안건\n1. \n\n## 논의 내용\n### 안건 1\n\n"
        "## 결정 사항\n- \n\n## 후속 조치\n"
        "| 할 일 | 담당자 | 기한 | 상태 |\n| --- | --- | --- | --- |\n| | | | |\n",
    ),
    (
        "결정",
        "decision",
        "## 결정 요약\n\n## 배경과 현재 상황\n\n## 검토한 선택지\n"
        "| 선택지 | 장점 | 단점 | 검토 결과 |\n| --- | --- | --- | --- |\n| | | | |\n\n"
        "## 최종 결정\n\n## 결정 이유\n\n## 영향 범위와 관련자\n\n"
        "## 실행 항목\n- [ ] 할 일 — 담당자 — 기한\n\n## 재검토 기준\n",
    ),
    (
        "해결 사례",
        "resolution",
        "## 한 줄 요약\n\n## 증상 및 영향\n- 발생 시각:\n- 영향받은 서비스·자산:\n- 관찰된 증상:\n\n"
        "## 원인\n\n## 조치 내용\n1. \n\n## 정상화 확인 방법\n- 확인 시각:\n- 확인 결과:\n\n"
        "## 재발 방지 및 후속 작업\n- [ ] \n\n## 관련 기록\n- SR·일감 번호:\n- 자산명·IP:\n- 관련 문서·로그 링크:\n",
    ),
    (
        "프로젝트",
        "project",
        "## 프로젝트 개요\n- 목적:\n- 책임자:\n- 기간:\n- 현재 상태:\n\n"
        "## 목표와 성공 기준\n- [ ] \n\n## 범위\n### 포함\n- \n### 제외\n- \n\n"
        "## 진행 현황\n- 완료:\n- 진행 중:\n- 막힘:\n\n## 주요 일정\n"
        "| 단계 | 목표일 | 상태 |\n| --- | --- | --- |\n| | | |\n\n"
        "## 위험과 대응\n| 위험 | 영향 | 대응 방안 |\n| --- | --- | --- |\n| | | |\n\n"
        "## 다음 단계\n- [ ] \n",
    ),
    (
        "사람",
        "person",
        "## 기본 정보\n- 이름:\n- 소속 및 역할:\n- 연락처:\n- 관련 프로젝트:\n\n"
        "## 관계와 역할\n\n## 협업 시 참고할 점\n\n"
        "## 주요 대화 및 이력\n\n## 참고 메모\n",
    ),
    (
        "일정",
        "event",
        "## 일정 정보\n- 일시:\n- 장소 또는 방식:\n- 주최:\n- 참석자:\n\n"
        "## 일정 목적\n\n## 준비 사항\n- [ ] \n\n## 진행 순서\n"
        "| 시간 | 내용 | 담당자 |\n| --- | --- | --- |\n| | | |\n\n"
        "## 후속 조치\n- [ ] \n",
    ),
    (
        "일지",
        "journal",
        "## 오늘의 요약\n\n## 주요 기록\n\n## 완료한 일\n- [ ] \n\n"
        "## 배운 점과 회고\n\n## 막힌 점 또는 도움이 필요한 점\n\n"
        "## 다음 할 일\n- [ ] \n",
    ),
)

# Exact templates previously seeded by the app. Startup only replaces these
# untouched defaults; templates edited by an administrator remain unchanged.
BOARD_DOCUMENT_TYPE_LEGACY_TEMPLATES: dict[str, str] = {
    "inbox": "## 기록\n\n",
    "note": "## 내용\n\n",
    "idea": "## 아이디어\n\n## 배경\n\n## 기대 효과\n",
    "source": "## 자료 요약\n\n## 출처\n\n## 참고 메모\n",
    "meeting": "## 회의 정보\n- 일시:\n- 참석자:\n\n## 안건\n\n## 논의 내용\n\n## 결정 사항\n\n## 후속 조치\n",
    "decision": "## 상황\n\n## 검토한 선택지\n\n## 결정\n\n## 결정 이유\n\n## 되돌아볼 날짜\n",
    "project": "## 목표\n\n## 범위\n\n## 진행 상황\n\n## 다음 단계\n",
    "person": "## 기본 정보\n\n## 관계 및 역할\n\n## 메모\n",
    "event": "## 일정 정보\n- 날짜:\n- 장소:\n\n## 내용\n\n## 준비 사항\n",
    "journal": "## 오늘의 기록\n\n## 배운 점\n\n## 다음 할 일\n",
}

BOARD_DOCUMENT_TYPE_VALUES = frozenset(value for _, value, _ in BOARD_DOCUMENT_TYPE_DEFAULTS)
