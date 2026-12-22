import type { Report } from 'src/services/srDeployments';
import type { PmUser } from 'src/services/pm/users';

export type ReportField = ReturnType<typeof reportFields>['overview'][number];
export interface ReportDraft {
  fields: Record<string, ReportField>;
  notes: Record<string, string>;
  saved: Record<string, string>;
  busy: boolean;
  update: (key: string, value: string) => void;
  chooseWorkers: (key: string) => void;
}

export function workerChoices(users: PmUser[]) {
  const clean = (text = '') => text.trim().replace(/\s+/g, ' ');
  return users
    .filter((user) => user.name?.trim())
    .map((user) => {
      const name = clean(user.name);
      const team = clean(user.team);
      return {
        id: user.id,
        name,
        team,
        email: user.email,
        label: team ? '(' + team + ') ' + name : name,
      };
    });
}

export type WorkerChoice = ReturnType<typeof workerChoices>[number];

// Linked work documents and older editions may only have names, without account IDs.
export function matchWorkers(choices: WorkerChoice[], text: string) {
  const ids = new Set<string>();
  for (const line of text.split('\n')) {
    const matches = choices.filter((w) => w.label === line.trim() || w.name === line.trim());
    if (matches.length === 1) ids.add(matches[0]!.id);
  }
  return [...ids];
}

export function allowsReportImages(name?: string) {
  return name === 'detail' || name === 'before' || name === 'after';
}

// 저장 전에도 출력 문서와 같은 규칙으로 글머리표를 표시한다.
export function showReportPrefix(prefix: string, text: string) {
  const value = text.trimStart();
  return !!prefix && !!value && !/^(?:[·•ㆍ]|!\[|(?:[-*+]|\d+[.)])\s)/.test(value);
}

// 서버에서 붙임 1의 대상 서비스와 별칭을 구체적인 이름부터 내려준다.
function serviceCategory(service: string, rules: [string, string][]) {
  const name = service.toLowerCase().replace(/[\s_./()-]+/g, '');
  for (const [target, category] of rules) {
    if (!name.includes(target)) continue;
    if (
      /^[a-z0-9]+$/.test(target) &&
      !new RegExp('(?<![a-z])' + target + '(?![a-z])').test(service.toLowerCase() + ' ' + name)
    )
      continue;
    return category;
  }
  return '';
}

export function reportFields(
  report: Report,
  notes = report.notes,
  imageChanges: Record<string, string[]> = {},
) {
  const plan = report.kind === 'PLAN';
  // Use the edition's original links, including photos hidden from the printed table.
  const photos = new Map<string, Set<string>>();
  for (const link of report.snapshot.links || []) {
    if (plan || link.unavailable || !link.reportData) continue;
    for (const side of ['before', 'after'] as const) {
      const sources = link.reportData[`${side}Images`];
      if (!sources?.length) continue;
      for (const id of link.srIds) {
        const key = side + id;
        const paths = photos.get(key) ?? new Set<string>();
        sources.forEach((src) => paths.add(src));
        photos.set(key, paths);
      }
    }
  }
  function field(name: string, title: string, hint: string, scope = '', original = '', srNo = '') {
    const key = name + scope;
    return {
      name,
      key,
      linkedImages: [...(photos.get(key) || [])],
      savedExcluded: report.excludedImages?.[key] || [],
      imagesChanged: key in imageChanges,
      title,
      editorLabel: srNo ? srNo + ' · ' + title : title,
      placeholder: title + ' 입력',
      hint,
      original,
    };
  }
  const overview = [
    field('date', '보고일', ''),
    field('writer', '작성 부서·작성자', '부서와 이름'),
  ];
  const items = report.snapshot.items.map((item, i) => ({
    ...item,
    defaults: report.defaults[i] || {},
  }));
  const byId = new Map(items.map((item) => [item.srId, item]));
  const groups = report.systems?.length
    ? report.systems
    : items.map(({ srId, defaults }) => ({ scope: srId, srIds: [srId], defaults }));
  const services = groups.map(({ scope, srIds, defaults }) => {
    const members = srIds.map((id) => byId.get(id)!);
    const first = members[0]!;
    const multi = members.length > 1;
    const input = (name: string, title: string, hint: string) =>
      field(name, title, hint, scope, defaults[name]);
    const service = input('service', '서비스명', '서비스 이름');
    const category = input('category', '구분', '붙임 1의 서비스 분류');
    if (report.categoryRules && !defaults.inheritedCategory) {
      category.original = serviceCategory(
        notes[service.key]?.trim() || service.original,
        report.categoryRules,
      );
    }
    const common = [service, category];
    if (plan)
      common.push(
        input('workers', '작업자', '작업자 선택'),
        input('slot', '작업 시간', '시작 시간과 종료 시간'),
      );
    const confirmation = plan
      ? []
      : [
          input('reviewer', '확인 담당자', '담당자 이름'),
          input('check', '확인 결과', '담당자가 확인한 내용'),
        ];
    const requests = members.map(({ srId, srNo, title, result, defaults: source }) => {
      const entry = (name: string, title: string, hint: string) =>
        field(name, title, hint, srId, source[name], srNo);
      const fields = [entry('summary', '설명', '주요 변경 내용')];
      if (plan) fields.push(entry('detail', '세부사항', '세부 작업과 확인 사항을 입력하세요.'));
      else
        fields.push(
          entry('before', '작업 전', '변경 전 상태'),
          entry('after', '작업 후', '변경 후 상태와 검증 결과'),
        );
      const worker = plan ? null : entry('workers', '작업자', '작업자 선택');
      return { srId, srNo, title, result, fields, worker };
    });
    const fields = [
      ...common,
      ...confirmation,
      ...requests.flatMap((r) => (r.worker ? [...r.fields, r.worker] : r.fields)),
    ];
    // 결과서 대상 표에서만 작업자를 모은다. 개별 SR의 편집값은 그대로 둔다.
    const workerFields = requests.flatMap((r) => (r.worker ? [r.worker] : []));
    const names = workerFields
      .flatMap((f) => (notes[f.key] || f.original).split('\n'))
      .map((line) => line.trim())
      .filter((line) => line && line !== '—');
    const sharedWorkers =
      workerFields.length > 1
        ? {
            ...field('workers', '작업자', '작업자 선택', scope, [...new Set(names)].join('\n') || '—'),
            keys: workerFields.map((f) => f.key),
          }
        : undefined;
    return {
      scope,
      members,
      common,
      confirmation,
      sharedWorkers,
      requests,
      label: multi ? 'SR ' + members.length + '건' : first.srNo,
      name: defaults.service || first.system || first.title,
      description: members.map((item) => item.srNo + ' · ' + item.title).join('\n'),
      fields,
    };
  });
  return { overview, services, plan };
}
