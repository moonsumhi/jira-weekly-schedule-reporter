"""붙임 1의 서비스 기능별 우선순위 표와 보고서의 서비스명 검색 기준."""
import re


# 앞 네 칸은 붙임에 그대로 출력한다. 마지막 칸은 시스템명에 쓰이는 별칭이다.
# 분류가 병합된 줄은 바로 위 세부 분류를 이어받는다.
SERVICE_PRIORITIES = [
    ('대외 서비스', '유료 서비스', '분석환경 서비스 (가상화 운영관리 포함)', '100',
     ('분석환경', '가상화 운영관리')),
    ('', '', 'NCDC포털 내 결재 및 데이터 제공 기능', '',
     tuple(portal + function for portal in ('NCDC', 'NCDC포털', '국가암데이터센터 포털')
           for function in ('결재', '결제', '데이터 제공', '내 결재', '내 결제', '내 데이터 제공'))),
    ('', '', '결합전문기관 시스템(결합 기능)', '', ('결합전문기관 시스템',)),
    ('', '대국민 포털', 'NCDC포털 (일반 기능), 암모니터링, CONNECT, K-CORE, 결합전문기관 서비스', '80',
     ('NCDC', 'NCDC포털', '국가암데이터센터 포털')),
    ('', '특정 사용자 포털', 'eCRF 솔루션 사용자 기능 (유료서비스)', '100', ('eCRF',)),
    ('', '', 'eCRF 솔루션 관리 기능', '60', ()),
    ('', '외부 연계 서비스', 'openAPI', '70', ()),
    ('내부 서비스', '내부 포털', '암임상데이터통합시스템, 암단백유전체분석포털', '50', ()),
    ('', '', '환류정보시스템', '30', ()),
    ('', '분석환경 관리', '분석환경내부패키지 서버', '70', ('분석환경 내부패키지',)),
    ('', '내부 서비스', 'SAS, Tableau, IDOL 조회', '50', ('IDOL',)),
    ('', '관리용 서비스', 'Jenkins, ScheduleManager, 망연계 사이트', '40', ('망연계',)),
]


def normalized(text):
    return re.sub(r'[\s_./()\-]+', '', text.lower())


def category_rules():
    """검색어가 겹치면 일반 서비스명보다 구체적인 기능명을 먼저 검색한다."""
    category = ''
    rules = {}
    for _, label, services, _, aliases in SERVICE_PRIORITIES:
        category = label or category
        for name in [*services.split(', '), *aliases]:
            rules[normalized(name)] = category
    return sorted(rules.items(), key=lambda pair: -len(pair[0]))


CATEGORY_RULES = category_rules()


def service_category(service):
    name = normalized(service)
    for target, category in CATEGORY_RULES:
        if target not in name:
            continue
        # CONNECT와 Connection처럼 영문 단어의 일부만 일치하는 경우를 제외한다.
        if target.isascii() and not re.search(r'(?<![a-z])' + re.escape(target) + r'(?![a-z])',
                                              service.lower() + ' ' + name):
            continue
        return category
    return ''
