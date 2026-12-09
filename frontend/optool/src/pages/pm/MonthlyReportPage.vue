<template>
  <q-page class="monthly-page bo-page" :class="{ 'monthly-page--dark': $q.dark.isActive }">
    <div class="monthly-shell">

    <template v-if="!isDetail">
    <!-- 헤더 -->
    <div class="monthly-list-header bo-page-heading">
      <div>
        <h1 class="bo-page-title">월간 보고</h1>
        <p class="bo-page-description">한 달의 업무 실적과 주요 현황을 확인합니다.</p>
      </div>
      <div class="monthly-header-actions bo-page-actions">
        <q-btn-dropdown outline icon="download" label="내보내기" color="blue-grey-8" no-caps>
          <q-list dense>
            <q-item clickable v-close-popup @click="downloadList"><q-item-section avatar><q-icon name="table_view" /></q-item-section><q-item-section>Excel</q-item-section></q-item>
            <q-item clickable v-close-popup @click="downloadListMarkdown"><q-item-section avatar><q-icon name="description" /></q-item-section><q-item-section>Markdown</q-item-section></q-item>
          </q-list>
        </q-btn-dropdown>
        <q-btn unelevated color="primary" icon="add" label="새 보고서 생성" no-caps @click="openCreate" />
      </div>
    </div>

    <q-card v-if="canUseFeedback && myFeedback.length" flat bordered class="q-mb-md">
      <q-card-section><div class="text-subtitle1 text-weight-bold">내가 작성할 피드백</div><div class="text-caption text-grey-7">메모를 선택해 보고 내용을 작성하세요. 작성 완료하면 해당 월 주요 안건에 자동으로 반영됩니다.</div></q-card-section>
      <q-list separator><q-item v-for="item in myFeedback" :key="item.id" clickable
        :to="{ path: `/pm/monthly-report/${item.targetReportId}`, query: { feedback: item.id } }">
        <q-item-section><q-item-label>{{ item.title }}</q-item-label><q-item-label caption>{{ feedbackStatus[item.status] }}{{ item.dueDate ? ` · 기한 ${item.dueDate}` : '' }}</q-item-label></q-item-section>
        <q-item-section side><span class="text-primary text-caption">내용 작성 <q-icon name="arrow_forward" /></span></q-item-section>
      </q-item></q-list>
    </q-card>

    <!-- 필터 -->
    <q-card flat bordered class="monthly-filter q-mb-md">
      <q-card-section class="q-py-sm">
        <div class="row q-col-gutter-sm items-center">
          <div class="col-auto monthly-filter-label"><q-icon name="tune" size="18px" /> 조회 기간</div>
          <div class="col-auto">
            <q-select v-model="filter.year" :options="yearOptions" label="연도" dense outlined
              emit-value map-options clearable style="min-width:100px" @update:model-value="load" />
          </div>
          <div class="col-auto">
            <q-select v-model="filter.month" :options="monthOptions" label="월" dense outlined
              emit-value map-options clearable style="min-width:90px" @update:model-value="load" />
          </div>
          <div class="col-auto">
            <q-btn flat round dense icon="refresh" aria-label="목록 새로고침" @click="load" />
          </div>
        </div>
      </q-card-section>
    </q-card>

    <!-- 목록 -->
    <q-card flat bordered class="monthly-list-card">
      <div class="monthly-list-title"><div><strong>보고서 목록</strong><span>총 {{ reports.length }}건</span></div></div>
      <q-table :rows="reports" :columns="columns" row-key="id" flat :loading="loading" class="monthly-table"
        no-data-label="보고서가 없습니다." :pagination="{ rowsPerPage: 15 }">
        <template #body-cell-period="props">
          <q-td :props="props" class="text-caption text-grey-7">
            <span class="monthly-period">{{ props.row.reportYear }}.{{ String(props.row.reportMonth).padStart(2, '0') }}</span>
          </q-td>
        </template>
        <template #body-cell-title="props">
          <q-td :props="props"><button type="button" class="monthly-report-link" @click="openDetail(props.row)">{{ props.row.title }}</button><div v-if="props.row.department" class="monthly-report-department">{{ props.row.department }}</div></q-td>
        </template>
        <template #body-cell-stats="props">
          <q-td :props="props">
            <div class="monthly-list-stats">
              <span>전체 <b>{{ props.row.stats.total }}</b></span>
              <span>완료 <b>{{ props.row.stats.completed }}</b></span>
              <span>진행 <b>{{ props.row.stats.inProgress }}</b></span>
              <span v-if="props.row.stats.delayed" class="monthly-list-delay">지연 <b>{{ props.row.stats.delayed }}</b></span>
            </div>
          </q-td>
        </template>
        <template #body-cell-rate="props">
          <q-td :props="props">
            <div class="row items-center q-gutter-xs">
              <q-linear-progress :value="props.row.stats.completionRate / 100"
                color="positive" track-color="grey-3" style="width:60px;height:6px;border-radius:4px" />
              <span class="text-caption text-weight-bold">{{ props.row.stats.completionRate }}%</span>
            </div>
          </q-td>
        </template>
        <template #body-cell-status="props">
          <q-td :props="props"><span :class="['monthly-status', `monthly-status--${String(props.row.status).toLowerCase()}`]">{{ REPORT_STATUS_KO[props.row.status] ?? props.row.status }}</span></q-td>
        </template>
        <template #body-cell-actions="props">
          <q-td :props="props" class="q-gutter-xs">
            <q-btn flat dense icon="open_in_new" size="sm" color="primary" title="상세 보기" aria-label="상세 보기" @click="openDetail(props.row)" />
            <q-btn v-if="props.row.status !== 'CONFIRMED'" flat dense icon="edit" size="sm" color="grey-7" aria-label="보고서 수정" @click="openEdit(props.row)" />
            <q-btn v-if="props.row.status !== 'CONFIRMED'" flat dense icon="refresh" size="sm" color="teal" title="보고서 새로고침" aria-label="보고서 새로고침"
              :loading="refreshingId === props.row.id" @click="doRefresh(props.row)" />
            <q-btn-dropdown flat dense icon="download" size="sm" color="blue-grey-7" aria-label="보고서 내보내기">
              <q-list dense>
                <q-item clickable v-close-popup @click="downloadDetail(props.row.id)"><q-item-section avatar><q-icon name="table_view" /></q-item-section><q-item-section>Excel</q-item-section></q-item>
                <q-item clickable v-close-popup @click="downloadDetailMarkdown(props.row)"><q-item-section avatar><q-icon name="description" /></q-item-section><q-item-section>Markdown</q-item-section></q-item>
              </q-list>
            </q-btn-dropdown>
            <q-btn v-if="props.row.status !== 'CONFIRMED'" flat dense icon="delete" size="sm" color="negative" aria-label="보고서 삭제" @click="confirmDelete(props.row)" />
          </q-td>
        </template>
      </q-table>
    </q-card>

    <!-- 생성 다이얼로그 -->
    <q-dialog v-model="createDialog.open" no-backdrop-dismiss no-route-dismiss>
      <q-card class="monthly-report-dialog" :class="{ 'monthly-report-dialog--dark': $q.dark.isActive }" style="width:480px; max-width:96vw">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6">월간 보고 생성</div>
          <q-space /><q-btn flat round dense icon="close" @click="createDialog.open = false" />
        </q-card-section>
        <q-separator class="q-mt-sm" />
        <q-card-section class="q-gutter-sm">
          <div class="text-caption text-grey-7 q-mb-sm">
            연월을 입력하면 해당 월의 이슈 데이터가 자동으로 집계됩니다.
          </div>
          <div class="row q-col-gutter-sm">
            <div class="col-6">
              <q-input v-model.number="createForm.report_year" label="연도 *" type="number" outlined dense @update:model-value="syncCreateTitle" />
            </div>
            <div class="col-6">
              <q-select v-model="createForm.report_month" :options="monthOptions" label="월 *"
                outlined dense emit-value map-options @update:model-value="syncCreateTitle" />
            </div>
            <div class="col-12">
              <q-input v-model="createForm.title" label="제목 *" outlined dense />
            </div>
            <div class="col-12">
              <q-input v-model="createForm.department" label="부서" outlined dense />
            </div>
          </div>
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" no-caps @click="createDialog.open = false" />
          <q-btn color="primary" label="생성 (자동 집계)" :loading="createDialog.loading" no-caps @click="submitCreate" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    </template>

    <!-- 보고서 상세 페이지 -->
    <template v-else>
      <q-inner-loading :showing="detailLoading" />
      <div v-if="detailDialog.report" class="monthly-detail">
        <div class="monthly-detail-topline">
          <q-btn flat dense no-caps icon="arrow_back" label="보고서 목록" class="monthly-back" @click="goToList" />
          <span class="monthly-eyebrow">스케줄 관리 <span> / </span> 월간 보고</span>
        </div>
        <header class="monthly-hero">
          <div class="monthly-hero-main">
            <h1 class="bo-page-title">{{ detailDialog.report.title }}</h1>
            <div class="monthly-report-context"><span>{{ detailDialog.report.reportYear }}년 {{ detailDialog.report.reportMonth }}월</span><span :class="['monthly-status', `monthly-status--${detailDialog.report.status.toLowerCase()}`]">{{ REPORT_STATUS_KO[detailDialog.report.status] }}</span></div>
            <div class="monthly-meta"><span><q-icon name="business" /> {{ detailDialog.report.department || '부서 미지정' }}</span><span><q-icon name="person_outline" /> {{ detailDialog.report.createdByName || '작성자 미지정' }}</span><span><q-icon name="update" /> 마지막 집계 {{ detailDialog.report.aggregatedAt ? fmtDatetimeKst(detailDialog.report.aggregatedAt) : '기록 없음' }}<template v-if="detailDialog.report.aggregatedByName"> · {{ detailDialog.report.aggregatedByName }}</template></span></div>
          </div>
          <div class="monthly-hero-actions bo-page-actions">
            <q-btn v-if="canUseFeedback" outline color="blue-grey-8" icon="forum" :label="`${detailDialog.report.reportMonth}월 피드백 메모`" no-caps @click="feedbackOpen = true" />
            <q-btn v-if="detailDialog.report.status !== 'CONFIRMED'" outline color="blue-grey-8" icon="edit" label="수정" no-caps @click="openEdit(detailDialog.report)" />
            <q-btn-dropdown outline color="blue-grey-8" icon="download" label="내보내기" no-caps>
              <q-list dense>
                <q-item clickable v-close-popup @click="downloadDetail(detailDialog.report.id)"><q-item-section avatar><q-icon name="table_view" /></q-item-section><q-item-section>Excel</q-item-section></q-item>
                <q-item clickable v-close-popup @click="downloadDetailMarkdown(detailDialog.report)"><q-item-section avatar><q-icon name="description" /></q-item-section><q-item-section>Markdown</q-item-section></q-item>
              </q-list>
            </q-btn-dropdown>
            <q-btn v-if="detailDialog.report.status === 'DRAFT'" unelevated color="primary" icon="rate_review" label="검토 완료" no-caps :loading="changingStatus" @click="changeStatus('REVIEWING')" />
            <q-btn v-if="detailDialog.report.status === 'REVIEWING'" unelevated color="primary" icon="check_circle" label="보고 확정" no-caps :loading="changingStatus" @click="changeStatus('CONFIRMED')" />
            <q-btn v-if="detailDialog.report.status === 'CONFIRMED'" outline color="blue-grey-8" icon="lock_open" label="확정 해제" no-caps :loading="changingStatus" @click="changeStatus('REVIEWING')" />
          </div>
        </header>

        <nav class="monthly-section-nav" aria-label="월간 보고 섹션">
          <button type="button" @click="scrollToSection('monthly-agenda')">주요 안건</button><button type="button" @click="scrollToSection('monthly-risks')">특이사항 및 리스크</button><button type="button" @click="scrollToSection('monthly-decisions')">결정 필요 사항</button>
          <button type="button" @click="scrollToSection('monthly-operations')">서버 점검</button><button type="button" @click="scrollToSection('monthly-work')">업무 현황</button>
        </nav>

        <MonthlyHighlights :report="detailDialog.report" @saved="detailDialog.report = $event" />

        <section id="monthly-operations" class="monthly-surface monthly-insight-card">
          <div class="monthly-section-heading">
            <div><h2>서버 점검 <span class="monthly-section-note">자동 집계</span></h2></div>
            <q-btn v-if="detailDialog.report.status === 'DRAFT' || detailDialog.report.status === 'REVIEWING'"
              flat dense icon="refresh" label="새로고침" size="sm" color="teal" no-caps
              :loading="refreshingId === detailDialog.report.id" @click="doRefresh(detailDialog.report)">
              <q-tooltip>최신 업무 현황과 서버 점검을 불러옵니다.</q-tooltip>
            </q-btn>
          </div>
          <div class="text-caption text-grey-6 q-mb-xs">{{ previousInspectionLabel }}의 확정된 서버 점검 결과서를 자동 집계합니다. 부서별로 필터링하지 않습니다.</div>
          <template v-if="detailDialog.report.operationalSummary">
            <div v-if="detailDialog.report.operationalSummary.inspectionReports === null" class="text-caption text-grey-6 q-mt-sm">서버 점검 현황은 서버 점검 메뉴 권한이 필요합니다.</div>
            <template v-else>
              <q-banner v-if="!inspectionMonthMatches || !incompleteInspectionIssuesAvailable" rounded class="bg-orange-1 text-orange-10 q-my-sm">
                <template v-if="!inspectionMonthMatches">저장된 결과는 {{ detailDialog.report.operationalSummary.inspectionMonth ? `${detailDialog.report.operationalSummary.inspectionMonth} 점검 기준` : '기준 변경 전 집계' }}입니다.</template>
                <template v-else-if="!inspectionDetailsAvailable">이 보고서에는 서버 점검 이슈 상세가 아직 집계되지 않았습니다.</template>
                <template v-else>이 보고서에는 미완료 점검 이슈가 새 기준으로 집계되지 않았습니다.</template>
                <template v-if="detailDialog.report.status === 'CONFIRMED'">최신 기준으로 다시 집계하려면 확정을 해제해 주세요.</template>
                <template v-else>새로고침하면 {{ previousInspectionLabel }} 이슈를 가져옵니다.</template>
              </q-banner>
              <div v-if="!detailDialog.report.operationalSummary.inspectionReports.length" class="inspection-empty">{{ inspectionMonthMatches ? `확정된 ${previousInspectionLabel} 서버 점검 결과서가 없습니다.` : '기존 집계에 서버 점검 결과서가 없습니다.' }}</div>
              <template v-else-if="inspectionDetailsAvailable">
                <p v-if="detailDialog.report.operationalSummary.inspectionReports.length > 1" class="inspection-legacy-note">
                  <q-icon name="info_outline" /> 이전에 같은 달에 작성된 점검 결과서가 여러 건 있어, 기존 내용을 함께 표시합니다.
                </p>
                <div class="inspection-content">
                  <h3 class="inspection-subheading">자원 점검</h3>
                  <p v-if="inspectionMissingSources" class="inspection-notice">{{ inspectionMissingSources === inspectionReports.length ? '점검 측정 데이터가 없어 서버별 이슈를 확인할 수 없습니다.' : '일부 점검 결과에 측정 데이터가 없습니다.' }}</p>
                  <div v-if="inspectionIssues.length" class="inspection-issues">
                    <div v-for="issue in inspectionIssues" :key="issue.displayKey" class="inspection-issue">
                      <div class="inspection-issue-server"><span class="inspection-severity" :class="`inspection-severity--${issue.severity}`">{{ inspectionSeverity[issue.severity] }}</span><strong>{{ issue.hostName }}</strong><small v-if="issue.ip">{{ issue.ip }}</small><small v-if="inspectionReports.length > 1">기존 결과서 {{ issue.sourceIndex }}</small></div>
                      <div class="inspection-issue-findings"><span class="inspection-caption">확인 사항</span><ul v-if="issue.findings.length"><li v-for="(finding, index) in issue.findings" :key="index">{{ finding.label }}</li></ul><p v-else>조치 내용 확인 필요</p></div>
                      <div class="inspection-issue-action"><span class="inspection-caption">{{ inspectionActionStatus[issue.actionStatus] }}</span><p v-if="issue.sourceNote">{{ issue.sourceNote }}</p><p v-if="issue.actionMemo">{{ issue.actionMemo }}</p><p v-if="!issue.sourceNote && !issue.actionMemo" class="inspection-muted">등록된 조치 내용이 없습니다.</p></div>
                    </div>
                  </div>
                  <p v-else-if="!inspectionMissingSources" class="inspection-clear"><q-icon name="check_circle_outline" /> 확인이 필요한 서버 이슈가 없습니다.</p>
                  <div v-if="incompleteInspectionIssuesAvailable" class="inspection-followups">
                    <h3 class="inspection-subheading">미완료 점검 이슈</h3>
                    <p v-if="inspectionMissingTasks" class="inspection-muted">{{ inspectionMissingTasks === inspectionReports.length ? '점검 이슈 데이터가 없습니다.' : '일부 점검 결과에 이슈 데이터가 없습니다.' }}</p>
                    <p v-else-if="!inspectionIncompleteIssues.length" class="inspection-muted">완료되지 않은 점검 이슈가 없습니다.</p>
                    <div v-for="item in inspectionIncompleteIssues" :key="item.displayKey" class="inspection-followup"><span>{{ item.status }}</span><div><strong>{{ item.issueKey ? `${item.issueKey} · ` : '' }}{{ item.title }}</strong><p v-if="item.result">작업 내용: {{ item.result }}</p><p v-if="item.reason">{{ item.status === '이월' ? '이월 사유' : '사유' }}: {{ item.reason }}</p><p v-if="item.detail">후속 조치: {{ item.detail }}</p><small v-if="item.assignee || item.dueDate">{{ item.assignee ? `담당 ${item.assignee}` : '' }}{{ item.assignee && item.dueDate ? ' · ' : '' }}{{ item.dueDate ? `기한 ${fmtDateKst(item.dueDate)}` : '' }}</small><small v-if="inspectionReports.length > 1">기존 결과서 {{ item.sourceIndex }}</small></div></div>
                  </div>
                  <div v-if="inspectionNotes.length" class="inspection-notes"><h3 class="inspection-subheading">점검 추가 기재사항</h3><p v-for="note in inspectionNotes" :key="note.displayKey">{{ note.content }}<small v-if="inspectionReports.length > 1"> · 기존 결과서 {{ note.sourceIndex }}</small></p></div>
                </div>
              </template>
            </template>
          </template>
          <div v-else class="text-caption text-grey-6">집계된 서버 점검 현황이 없습니다. 새로고침 후 확인할 수 있습니다.</div>
        </section>

        <div id="monthly-work" class="monthly-work">
        <AutoWorkPanel v-slot="{ expanded, toggle }" label="업무 현황">
        <q-card-section class="row items-center q-py-sm q-px-md">
          <div class="text-subtitle1 text-weight-bold">업무 현황</div>
          <q-badge color="grey-5" :label="`총 ${detailDialog.report.stats.total}건`" class="q-ml-sm" />
          <q-space />
          <q-btn v-if="detailDialog.report.status === 'DRAFT' || detailDialog.report.status === 'REVIEWING'"
            flat dense icon="add" label="이슈 추가" size="sm" color="primary" no-caps @click="createIssueOpen = true" />
          <q-btn flat dense icon="refresh" label="새로고침" size="sm" color="teal" no-caps
            :loading="refreshingId === detailDialog.report.id" @click="doRefresh(detailDialog.report)" />
          <q-btn flat dense :icon="expanded ? 'fullscreen_exit' : 'fullscreen'"
            :label="expanded ? '전체화면 종료' : '전체화면'" :aria-label="expanded ? '업무 현황 전체화면 종료' : '업무 현황 전체화면 보기'"
            :aria-pressed="expanded" size="sm" no-caps @click="toggle" />
        </q-card-section>
        <q-separator />
        <div v-if="syncError" role="status" class="text-negative text-caption q-px-md q-py-sm">{{ syncError }}</div>
        <q-tabs v-model="detailTab" dense align="left" class="q-px-md">
          <q-tab name="project" label="프로젝트별" />
          <q-tab name="person"  label="개인별" />
          <q-tab name="all"     label="전체 업무" />
          <q-tab v-if="detailDialog.report.upcomingItems.length" name="upcoming" label="차월 계획" />
        </q-tabs>
        <q-separator />

        <q-card-section style="max-height:60vh;overflow-y:auto" class="q-pa-md auto-work-scroll">
          <div class="monthly-data-note"><q-icon name="info_outline" size="16px" /> 해당 월의 완료 이력과 월말 상태 기준입니다. 이력이 없거나 삭제된 업무와 이후 변경된 일정은 정확히 복원되지 않을 수 있습니다.</div>
          <q-tab-panels v-model="detailTab" animated>

            <!-- 프로젝트별 -->
            <q-tab-panel name="project" class="q-pa-none">
              <div v-if="!detailDialog.report.byProject.length" class="text-grey-5 text-center q-pa-lg">집계된 업무가 없습니다.</div>
              <q-expansion-item v-for="(pb, i) in detailDialog.report.byProject" :key="pb.projectId"
                default-opened :label="pb.projectName"
                :caption="`${pb.orgName ?? ''} · 완료 ${pb.stats.completed}/${pb.stats.total} · ${pb.stats.completionRate}%`"
                class="q-mb-sm" :header-class="`${headerBg(i)} ${headerText(i)} text-weight-bold`">
                <q-card flat>
                  <q-card-section class="q-pa-sm">
                    <template v-for="sec in projectBreakdown(pb)" :key="sec.label">
                      <div class="q-mb-sm">
                        <div class="text-caption text-weight-bold q-mb-xs" :class="`text-${sec.color}`">{{ sec.label }}</div>
                        <div v-if="sec.items.length">
                          <div v-for="item in sec.items" :key="item.issueId"
                            class="row items-center q-gutter-xs q-mb-xs q-pa-xs bg-grey-1 rounded-borders cursor-pointer issue-row"
                            @click="openIssueDetail(item.issueId)">
                            <span class="text-caption text-grey-6" style="min-width:90px">{{ item.projectName }}-{{ item.issueNumber }}</span>
                            <div class="col issue-row-title">
                              <span class="text-body2 ellipsis">{{ item.title }}</span>
                              <q-badge v-if="item.isDelayed" outline color="negative" label="지연" class="issue-delay-badge" />
                            </div>
                            <span v-if="item.assigneeName" class="text-caption text-grey-7">{{ item.assigneeName }}</span>
                            <q-badge :color="PRIORITY_COLOR[item.priority]" :label="PRIORITY_KO[item.priority]" />
                            <q-badge color="grey-5" :label="STATUS_KO[item.status] ?? item.status" />
                            <span class="text-caption text-grey-6">{{ fmtDateKst(item.startDate) }} ~ {{ fmtDateKst(item.dueDate) }}</span>
                          </div>
                        </div>
                        <div v-else class="text-caption text-grey-5 q-pl-sm">없음</div>
                      </div>
                    </template>
                  </q-card-section>
                </q-card>
              </q-expansion-item>
            </q-tab-panel>

            <!-- 개인별 -->
            <q-tab-panel name="person" class="q-pa-none">
              <div v-if="!detailDialog.report.byPerson.length" class="text-grey-5 text-center q-pa-lg">
                집계된 업무가 없습니다.
              </div>
              <q-expansion-item v-for="(pb, i) in detailDialog.report.byPerson" :key="pb.userId"
                default-opened :label="pb.userName"
                :caption="pb.stats.total ? `완료 ${pb.stats.completed}/${pb.stats.total} · ${pb.stats.completionRate}%` : '이번 달 업무 없음'"
                class="q-mb-sm" :header-class="`${headerBg(i)} ${headerText(i)} text-weight-bold`">
                <q-card flat>
                  <q-card-section class="q-pa-sm">
                    <template v-for="sec in breakdown(pb)" :key="sec.label">
                      <div class="q-mb-sm">
                        <div class="text-caption text-weight-bold q-mb-xs" :class="`text-${sec.color}`">{{ sec.label }}</div>
                        <div v-if="sec.items.length">
                          <div v-for="item in sec.items" :key="item.issueId"
                            class="row items-center q-gutter-xs q-mb-xs q-pa-xs bg-grey-1 rounded-borders cursor-pointer issue-row"
                            @click="openIssueDetail(item.issueId)">
                            <span class="text-caption text-grey-6" style="min-width:90px">{{ item.projectName }}-{{ item.issueNumber }}</span>
                            <div class="col issue-row-title"><span class="text-body2 ellipsis">{{ item.title }}</span><q-badge v-if="item.isDelayed" outline color="negative" label="지연" class="issue-delay-badge" /></div>
                            <q-badge :color="PRIORITY_COLOR[item.priority]" :label="PRIORITY_KO[item.priority]" />
                            <q-badge color="grey-5" :label="STATUS_KO[item.status] ?? item.status" />
                            <span v-if="item.dueDate" class="text-caption text-grey-6">{{ fmtDateKst(item.dueDate) }}</span>
                          </div>
                        </div>
                        <div v-else class="text-caption text-grey-5 q-pl-sm">없음</div>
                      </div>
                    </template>
                  </q-card-section>
                </q-card>
              </q-expansion-item>
            </q-tab-panel>

            <!-- 전체 업무 -->
            <q-tab-panel name="all" class="q-pa-none">
              <div v-if="!detailDialog.report.allItems.length" class="text-grey-5 text-center q-pa-lg">업무 없음</div>
              <q-table v-else :rows="detailDialog.report.allItems" :columns="workItemCols"
                flat dense row-key="issueId" :pagination="{ rowsPerPage: 20 }" no-data-label="업무 없음"
                @row-click="(_, row) => openIssueDetail(row.issueId)">
                <template #body-cell-num="props">
                  <q-td :props="props" class="text-caption text-grey-6">
                    {{ props.row.projectName }}-{{ props.row.issueNumber }}
                  </q-td>
                </template>
                <template #body-cell-title="props"><q-td :props="props">{{ props.row.title }} <q-badge v-if="props.row.isDelayed" outline color="negative" label="지연" class="q-ml-sm" /></q-td></template>
                <template #body-cell-priority="props">
                  <q-td :props="props">
                    <q-badge :color="PRIORITY_COLOR[props.row.priority]" :label="PRIORITY_KO[props.row.priority]" />
                  </q-td>
                </template>
                <template #body-cell-status="props">
                  <q-td :props="props">
                    <q-badge color="grey-5"
                      :label="STATUS_KO[props.row.status] ?? props.row.status" />
                  </q-td>
                </template>
              </q-table>
            </q-tab-panel>

            <!-- 차월 계획 -->
            <q-tab-panel name="upcoming" class="q-pa-none">
              <div v-if="!detailDialog.report.upcomingItems.length" class="text-grey-5 text-center q-pa-lg">업무 없음</div>
              <q-table v-else :rows="detailDialog.report.upcomingItems" :columns="workItemCols"
                flat dense row-key="issueId" :pagination="{ rowsPerPage: 20 }" no-data-label="업무 없음"
                @row-click="(_, row) => openIssueDetail(row.issueId)">
                <template #body-cell-num="props">
                  <q-td :props="props" class="text-caption text-grey-6">
                    {{ props.row.projectName }}-{{ props.row.issueNumber }}
                  </q-td>
                </template>
                <template #body-cell-title="props"><q-td :props="props">{{ props.row.title }} <q-badge v-if="props.row.isDelayed" outline color="negative" label="지연" class="q-ml-sm" /></q-td></template>
                <template #body-cell-priority="props">
                  <q-td :props="props">
                    <q-badge :color="PRIORITY_COLOR[props.row.priority]" :label="PRIORITY_KO[props.row.priority]" />
                  </q-td>
                </template>
                <template #body-cell-status="props">
                  <q-td :props="props">
                    <q-badge color="grey-5"
                      :label="STATUS_KO[props.row.status] ?? props.row.status" />
                  </q-td>
                </template>
              </q-table>
            </q-tab-panel>

          </q-tab-panels>

        </q-card-section>
        </AutoWorkPanel>
        </div>

        <!-- 관리자 코멘트 -->
        <section v-if="detailDialog.report.adminComment" class="monthly-surface monthly-admin-note">
          <div>
            <div class="monthly-section-heading"><div><h2>관리자 코멘트 <span class="monthly-section-note">참고</span></h2></div><q-icon name="chat_bubble_outline" size="20px" /></div>
            <div class="text-body2 q-pa-sm bg-grey-1 rounded-borders" style="white-space:pre-wrap">
              {{ detailDialog.report.adminComment }}
            </div>
          </div>
        </section>

      </div>
      <div v-else-if="!detailLoading" class="monthly-unavailable"><q-icon name="description" size="32px" /><p>보고서를 불러오지 못했습니다.</p><q-btn outline color="primary" label="보고서 목록" no-caps @click="goToList" /></div>
      <q-dialog v-model="feedbackOpen" persistent :maximized="$q.screen.width <= 800" @hide="clearFeedbackQuery">
        <MonthlyFeedback v-if="feedbackOpen && detailDialog.report && canUseFeedback" :report="detailDialog.report" @changed="reloadDetail" @close="feedbackOpen = false" @report="showFeedbackReport" />
      </q-dialog>
    </template>

    <q-dialog v-model="editDialog.open" no-backdrop-dismiss no-route-dismiss>
      <q-card class="monthly-report-dialog" :class="{ 'monthly-report-dialog--dark': $q.dark.isActive }" style="width:480px; max-width:96vw">
        <q-card-section class="row items-center q-pb-none"><div class="text-h6">보고서 수정</div><q-space /><q-btn flat round dense icon="close" aria-label="닫기" @click="editDialog.open = false" /></q-card-section>
        <q-separator class="q-mt-sm" />
        <q-card-section class="q-gutter-sm">
          <q-input v-model="editForm.title" label="제목" outlined dense />
          <q-input v-model="editForm.department" label="부서" outlined dense />
          <q-input v-model="editForm.admin_comment" label="관리자 코멘트" outlined dense type="textarea" rows="4" hint="이슈 집계 외에 관리자가 추가할 내용을 입력하세요." />
        </q-card-section>
        <q-separator /><q-card-actions align="right" class="q-pa-md"><q-btn flat label="취소" no-caps @click="editDialog.open = false" /><q-btn color="primary" label="저장" :loading="editDialog.loading" no-caps @click="submitEdit" /></q-card-actions>
      </q-card>
    </q-dialog>
    <IssueDetailDialog v-if="issueDialog.open && issueDialog.issue" v-model="issueDialog.open"
      :project-id="issueDialog.issue.projectId" :issue="issueDialog.issue" @updated="reloadDetail" @deleted="reloadDetail" />
    <ReportIssueCreateDialog v-model="createIssueOpen" @created="reloadDetail" @updated="reloadDetail" />
    </div>
  </q-page>
</template>

<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Notify, Dialog, useQuasar } from 'quasar'
import { api } from 'boot/axios'
import {
  listMonthlyReports, getMonthlyReport, createMonthlyReport, updateMonthlyReport,
  deleteMonthlyReport, changeMonthlyReportStatus,
  type MonthlyReport, type MonthlyReportCreate,
  type ReportStatus, type WorkItem, type ProjectBreakdown, type PersonBreakdown, type ReportStats,
} from 'src/services/pm/reports'
import { getErrorMessage } from 'src/utils/http/error'
import { fmtDateKst, fmtDatetimeKst } from 'src/utils/time/kst'
import { sortWorkItemsByDate } from 'src/utils/reportProjectOrder'
import MonthlyHighlights from './components/MonthlyHighlights.vue'
import MonthlyFeedback from './components/MonthlyFeedback.vue'
import { listMyFeedback, listFeedback, type MonthlyFeedback as FeedbackItem } from 'src/services/pm/monthlyFeedback'
import { useAuthStore } from 'src/stores/auth'
import AutoWorkPanel from './components/AutoWorkPanel.vue'
import IssueDetailDialog from './components/IssueDetailDialog.vue'
import ReportIssueCreateDialog from './components/ReportIssueCreateDialog.vue'
import { useReportAutoRefresh } from 'src/composables/useReportAutoRefresh'
import { getLinkedIssue, type Issue } from 'src/services/pm/issue'

// ── 레이블 맵 ─────────────────────────────────────────────────────────
const STATUS_KO: Record<string, string> = {
  BACKLOG: '백로그', TODO: '할 일', IN_PROGRESS: '진행 중', IMPLEMENTED: '완료', DONE: '완료',
}
const REPORT_STATUS_KO: Record<string, string> = { DRAFT: '초안', REVIEWING: '검토중', CONFIRMED: '확정' }
const PRIORITY_KO: Record<string, string> = {
  LOWEST: '최하', LOW: '낮음', MEDIUM: '중간', HIGH: '높음', HIGHEST: '최고',
}
const PRIORITY_COLOR: Record<string, string> = {
  LOWEST: 'grey', LOW: 'blue-grey', MEDIUM: 'orange', HIGH: 'deep-orange', HIGHEST: 'red',
}
const PALETTE = ['blue', 'teal', 'purple', 'orange', 'green', 'deep-orange', 'indigo', 'cyan', 'pink', 'amber']
const $q = useQuasar()
function headerBg(i: number) { return `bg-${PALETTE[i % PALETTE.length]}-${$q.dark.isActive ? 10 : 1}` }
function headerText(i: number) { return `text-${PALETTE[i % PALETTE.length]}-${$q.dark.isActive ? 2 : 9}` }

// ── 상태 ──────────────────────────────────────────────────────────────
const now = new Date()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const canUseFeedback = computed(() => !!auth.me && (auth.me.isAdmin || auth.me.team === '데이터운영팀'))
const feedbackOpen = ref(false)
const myFeedback = ref<FeedbackItem[]>([])
const feedbackStatus: Record<FeedbackItem['status'], string> = { REQUESTED: '작성 대기', WRITING: '작성 중', SUBMITTED: '작성 완료 필요', APPLYING: '반영 확인 필요', APPLIED: '반영 완료', CANCELLED: '요청 취소' }
const isDetail = computed(() => typeof route.params.id === 'string' && !!route.params.id)
const reports = ref<MonthlyReport[]>([])
const loading = ref(false)
const detailLoading = ref(false)
const refreshingId = ref<string | null>(null)
const syncError = ref('')
const createIssueOpen = ref(false)
let refreshRequest = 0
const changingStatus = ref(false)
const detailTab = ref('project')
const issueDialog = ref<{ open: boolean; issue: Issue | null }>({ open: false, issue: null })

async function openIssueDetail(issueId: string) {
  try {
    const issue = await getLinkedIssue(issueId)
    issueDialog.value = { open: true, issue }
  } catch {
    Notify.create({ type: 'negative', message: '이슈 정보를 불러오지 못했습니다.' })
  }
}

function routeFilter() {
  const year = typeof route.query.year === 'string' ? Number(route.query.year) : NaN
  const month = typeof route.query.month === 'string' ? Number(route.query.month) : NaN
  return {
    year: Number.isInteger(year) && year >= 1 && year <= 9999 ? year : now.getFullYear(),
    month: Number.isInteger(month) && month >= 1 && month <= 12 ? month : null,
  }
}
const filter = ref<{ year: number | null; month: number | null }>(routeFilter())

const yearOptions = computed(() => [...new Set([
  ...Array.from({ length: 5 }, (_, i) => now.getFullYear() - i),
  ...(filter.value.year ? [filter.value.year] : []),
])].sort((a, b) => b - a).map(y => ({ label: `${y}년`, value: y })))
const monthOptions = Array.from({ length: 12 }, (_, i) => ({ label: `${i + 1}월`, value: i + 1 }))

// ── 테이블 컬럼 ───────────────────────────────────────────────────────
const columns = [
  { name: 'period',  label: '기간',      field: (r: MonthlyReport) => r.reportYear * 100 + r.reportMonth, align: 'left' as const, sortable: true },
  { name: 'title',   label: '제목',      field: 'title',       align: 'left'   as const, sortable: true },
  { name: 'stats',   label: '업무 현황', field: 'stats',       align: 'left'   as const },
  { name: 'rate',    label: '완료율',    field: (r: MonthlyReport) => r.stats.completionRate, align: 'left' as const, sortable: true },
  { name: 'status',  label: '상태',      field: 'status', align: 'center' as const },
  { name: 'createdByName', label: '작성자', field: 'createdByName', align: 'left' as const },
  { name: 'actions', label: '',          field: 'id',          align: 'center' as const },
]

const workItemCols = [
  { name: 'num',      label: '번호',    field: 'issueNumber',  align: 'left'   as const },
  { name: 'title',    label: '업무명',  field: 'title',        align: 'left'   as const },
  { name: 'assignee', label: '담당자',  field: 'assigneeName', align: 'left'   as const },
  { name: 'priority', label: '우선순위',field: 'priority',     align: 'center' as const },
  { name: 'status',   label: '상태',    field: 'status',       align: 'center' as const },
  { name: 'due',      label: '마감일',  field: (r: WorkItem) => fmtDateKst(r.dueDate), align: 'center' as const },
]

function breakdown(pb: ProjectBreakdown | PersonBreakdown) {
  return [
    { label: '✅ 완료',     items: pb.completed,  color: 'positive' },
    { label: '🔄 진행 중',  items: pb.inProgress, color: 'primary'  },
    { label: '📌 차월 계획', items: pb.upcoming,   color: 'grey-7'   },
  ]
}

function projectBreakdown(pb: ProjectBreakdown) {
  return breakdown(pb).map(section => ({ ...section, items: sortWorkItemsByDate(section.items) }))
}

// ── 생성 ──────────────────────────────────────────────────────────────
const createDialog = ref({ open: false, loading: false })
const createForm = ref<MonthlyReportCreate>({
  report_year: now.getFullYear(), report_month: now.getMonth() + 1,
  title: '', department: '',
})
let generatedTitle = ''

function openCreate() {
  const year = now.getFullYear()
  const month = now.getMonth() + 1
  createForm.value = {
    report_year: year, report_month: month,
    title: `${year}년 ${month}월 월간 보고`,
    department: '',
  }
  generatedTitle = createForm.value.title
  createDialog.value = { open: true, loading: false }
}

function syncCreateTitle() {
  if (createForm.value.title === generatedTitle && createForm.value.report_year && createForm.value.report_month) {
    generatedTitle = `${createForm.value.report_year}년 ${createForm.value.report_month}월 월간 보고`
    createForm.value.title = generatedTitle
  }
}

async function submitCreate() {
  if (!Number.isInteger(createForm.value.report_year) || createForm.value.report_year < 1 || createForm.value.report_year > 9999 || !Number.isInteger(createForm.value.report_month) || createForm.value.report_month < 1 || createForm.value.report_month > 12) {
    Notify.create({ type: 'warning', message: '유효한 연도와 월을 입력해주세요.' })
    return
  }
  if (!createForm.value.title.trim()) {
    Notify.create({ type: 'warning', message: '제목을 입력해주세요.' })
    return
  }
  createDialog.value.loading = true
  try {
    await createMonthlyReport(createForm.value)
    Notify.create({ type: 'positive', message: '보고서가 생성되었습니다.' })
    createDialog.value.open = false
    await load()
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '생성 실패') })
  } finally {
    createDialog.value.loading = false
  }
}

// ── 수정 ──────────────────────────────────────────────────────────────
const editDialog = ref({ open: false, loading: false, editId: '' })
const editForm = ref({ title: '', department: '', admin_comment: '' })

function openEdit(r: MonthlyReport) {
  editForm.value = {
    title: r.title, department: r.department ?? '',
    admin_comment: r.adminComment ?? '',
  }
  editDialog.value = { open: true, loading: false, editId: r.id }
}

async function submitEdit() {
  if (!editForm.value.title.trim()) {
    Notify.create({ type: 'warning', message: '제목을 입력해주세요.' })
    return
  }
  editDialog.value.loading = true
  try {
    const updated = await updateMonthlyReport(editDialog.value.editId, {
      title: editForm.value.title.trim(),
      department: editForm.value.department,
      admin_comment: editForm.value.admin_comment,
    })
    Notify.create({ type: 'positive', message: '저장되었습니다.' })
    editDialog.value.open = false
    if (isDetail.value && detailDialog.value.report?.id === updated.id) detailDialog.value.report = updated
    else await load()
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '저장 실패') })
  } finally {
    editDialog.value.loading = false
  }
}

// ── 최신 업무 조회 ─────────────────────────────────────────────────────
async function doRefresh(r: MonthlyReport, silent = false) {
  const request = ++refreshRequest
  const previous = detailDialog.value.report
  refreshingId.value = r.id
  try {
    const updated = await getMonthlyReport(r.id, silent)
    if (request !== refreshRequest) return
    if (route.params.id === r.id && detailDialog.value.report === previous) detailDialog.value.report = updated
    reports.value = reports.value.map(report => report.id === updated.id ? updated : report)
    syncError.value = ''
  } catch (e) {
    if (request !== refreshRequest) return
    syncError.value = '최신 업무를 불러오지 못했습니다. 새로고침으로 다시 시도해 주세요.'
    if (!silent) Notify.create({ type: 'negative', message: getErrorMessage(e, '새로고침 실패') })
  } finally {
    if (request === refreshRequest) refreshingId.value = null
  }
}
useReportAutoRefresh(
  () => !!detailDialog.value.report && ['DRAFT', 'REVIEWING'].includes(detailDialog.value.report.status)
    && !detailLoading.value && !changingStatus.value && !refreshingId.value,
  async () => { if (detailDialog.value.report) await doRefresh(detailDialog.value.report, true) },
)

// ── 상세 ──────────────────────────────────────────────────────────────
const detailDialog = ref<{ report: MonthlyReport | null }>({ report: null })
const previousInspectionMonth = computed(() => {
  const report = detailDialog.value.report
  if (!report) return ''
  const year = report.reportMonth === 1 ? report.reportYear - 1 : report.reportYear
  const month = report.reportMonth === 1 ? 12 : report.reportMonth - 1
  return `${year}-${String(month).padStart(2, '0')}`
})
const previousInspectionLabel = computed(() => {
  const [year, month] = previousInspectionMonth.value.split('-')
  return `${year}년 ${Number(month)}월`
})
const inspectionMonthMatches = computed(() =>
  detailDialog.value.report?.operationalSummary?.inspectionMonth === previousInspectionMonth.value,
)
const inspectionDetailsAvailable = computed(() =>
  (detailDialog.value.report?.operationalSummary?.inspectionDetailVersion || 0) >= 1,
)
const incompleteInspectionIssuesAvailable = computed(() =>
  detailDialog.value.report?.operationalSummary?.inspectionDetailVersion === 2,
)
const inspectionReports = computed(() => detailDialog.value.report?.operationalSummary?.inspectionReports || [])
const inspectionIssues = computed(() => inspectionReports.value.flatMap((report, index) =>
  (report.issues || []).map(issue => ({ ...issue, displayKey: `${report.id}:${issue.key}`, sourceIndex: index + 1 })),
))
const inspectionIncompleteIssues = computed(() => inspectionReports.value.flatMap((report, index) =>
  (report.incompleteIssues || []).map(issue => ({ ...issue, displayKey: `${report.id}:${issue.key}`, sourceIndex: index + 1 })),
))
const inspectionNotes = computed(() => inspectionReports.value.flatMap((report, index) =>
  (report.notes || []).map((content, noteIndex) => ({ content, displayKey: `${report.id}:${noteIndex}`, sourceIndex: index + 1 })),
))
const inspectionMissingSources = computed(() => inspectionReports.value.filter(report => !report.sourceAvailable).length)
const inspectionMissingTasks = computed(() => inspectionReports.value.filter(report => !report.taskDataAvailable).length)
const inspectionSeverity = { danger: '위험', warning: '주의', missing: '측정 확인', action: '조치 확인' } as const
const inspectionActionStatus = { resolved: '조치 완료', pending: '조치 중', unregistered: '조치 미등록' } as const

function openDetail(r: MonthlyReport) {
  void router.push(`/pm/monthly-report/${r.id}`)
}

function goToList() { void router.push('/pm/monthly-report') }
function scrollToSection(id: string) { document.getElementById(id)?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
function showFeedbackReport() {
  feedbackOpen.value = false
  scrollToSection('monthly-agenda')
}
function clearFeedbackQuery() {
  if (!route.query.feedback) return
  const query = { ...route.query }
  delete query.feedback
  void router.replace({ query })
}
watch(() => [route.params.id, route.query.feedback], ([id, feedback]) => {
  feedbackOpen.value = typeof id === 'string' && typeof feedback === 'string' && !!feedback
}, { immediate: true })

async function reloadDetail() {
  if (detailDialog.value.report) await doRefresh(detailDialog.value.report)
}

async function changeStatus(status: ReportStatus) {
  if (!detailDialog.value.report) return
  const reportId = detailDialog.value.report.id
  if (status === 'CONFIRMED' && canUseFeedback.value) {
    try {
      const pending = (await listFeedback(reportId)).filter(item => item.targetReportId === reportId && !['APPLIED', 'CANCELLED'].includes(item.status))
      if (pending.length) {
        const confirmed = await new Promise<boolean>(resolve => {
          Dialog.create({ title: '미완료 피드백', message: `아직 반영되지 않은 피드백 ${pending.length}건이 있습니다. 보고서를 확정하시겠습니까?`, cancel: true }).onOk(() => resolve(true)).onCancel(() => resolve(false)).onDismiss(() => resolve(false))
        })
        if (!confirmed || route.params.id !== reportId) return
      }
    } catch (e) { Notify.create({ type: 'negative', message: getErrorMessage(e, '피드백 상태를 확인하지 못했습니다.') }); return }
  }
  changingStatus.value = true
  try {
    const updated = await changeMonthlyReportStatus(reportId, status)
    if (route.params.id === reportId) detailDialog.value.report = updated
    Notify.create({ type: 'positive', message: '보고서 상태가 변경되었습니다.' })
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '상태 변경 실패') })
  } finally {
    changingStatus.value = false
  }
}

// ── 삭제 ──────────────────────────────────────────────────────────────
function confirmDelete(r: MonthlyReport) {
  Dialog.create({
    title: '삭제 확인', message: `"${r.title}"을(를) 삭제하시겠습니까?`,
    cancel: true, noBackdropDismiss: true, noRouteDismiss: true,
  }).onOk(() => {
    void (async () => {
      try {
        await deleteMonthlyReport(r.id)
        Notify.create({ type: 'positive', message: '삭제되었습니다.' })
        await load()
      } catch (e) {
        Notify.create({ type: 'negative', message: getErrorMessage(e, '삭제 실패') })
      }
    })()
  })
}

// ── Excel ──────────────────────────────────────────────────────────────
function triggerDownload(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

function markdownCell(value: unknown): string {
  if (value === null || value === undefined) return '-'
  const text = typeof value === 'string' || typeof value === 'number' || typeof value === 'boolean'
    ? String(value)
    : Array.isArray(value) ? value.map(markdownCell).join(', ') : JSON.stringify(value) ?? ''
  if (!text.trim()) return '-'
  return text.replace(/\r?\n/g, '<br>').replace(/\|/g, '\\|')
}

function markdownTable(headers: string[], rows: unknown[][]): string {
  if (!rows.length) return '_데이터 없음_'
  return [
    `| ${headers.map(markdownCell).join(' | ')} |`,
    `| ${headers.map(() => '---').join(' | ')} |`,
    ...rows.map(row => `| ${headers.map((_, index) => markdownCell(row[index])).join(' | ')} |`),
  ].join('\n')
}

function markdownStats(stats: ReportStats): string {
  return markdownTable(['전체', '완료', '진행 중', '지연', '예정', '완료율'], [[
    stats.total, stats.completed, stats.inProgress, stats.delayed, stats.todo, `${stats.completionRate}%`,
  ]])
}

function markdownWorkItems(items: WorkItem[]): string {
  return markdownTable(
    ['이슈', '프로젝트', '제목', '유형', '상태', '우선순위', '담당자', 'Epic', '시작일', '마감일', '지연', 'Story Point'],
    items.map(item => [
      item.issueNumber ? `${item.projectName}-${item.issueNumber}` : '', item.projectName, item.title,
      item.type, STATUS_KO[item.status] ?? item.status, PRIORITY_KO[item.priority] ?? item.priority,
      item.assigneeName, item.epicTitle, fmtDateKst(item.startDate), fmtDateKst(item.dueDate),
      item.isDelayed ? '예' : '아니요', item.storyPoints,
    ]),
  )
}

function markdownBreakdowns<T extends ProjectBreakdown | PersonBreakdown>(
  title: string,
  groups: T[],
  getName: (group: T) => string,
): string[] {
  const lines = [`## ${title}`]
  if (!groups.length) return [...lines, '', '_데이터 없음_']
  for (const group of groups) {
    lines.push('', `### ${getName(group)}`, '', markdownStats(group.stats))
    for (const [section, items] of [
      ['완료', group.completed], ['진행 중', group.inProgress], ['지연', group.delayed], ['차월 계획', group.upcoming],
    ] as const) {
      if (items.length) lines.push('', `#### ${section}`, '', markdownWorkItems(items))
    }
  }
  return lines
}

function monthlyReportMarkdown(report: MonthlyReport): string {
  const lines = [
    `# ${report.title}`, '',
    `- 보고 기간: ${report.reportYear}년 ${report.reportMonth}월`,
    `- 부서: ${report.department || '미지정'}`,
    `- 상태: ${REPORT_STATUS_KO[report.status] ?? report.status}`,
    `- 작성자: ${report.createdByName || '미지정'}`,
    `- 마지막 집계: ${report.aggregatedAt ? fmtDatetimeKst(report.aggregatedAt) : '기록 없음'}${report.aggregatedByName ? ` (${report.aggregatedByName})` : ''}`,
    '', '## 업무 통계', '', markdownStats(report.stats),
    '', '## 월간 요약', '',
    markdownTable(['구분', '내용'], [
      ['주요 성과', report.highlights.accomplishments],
      ['주의 사항', report.highlights.concerns],
      ['차월 핵심 계획', report.highlights.nextPlans],
    ]),
  ]

  if (report.comparison) {
    lines.push('', '## 전월 비교', '', `기준 보고서: ${report.comparison.title}`, '', markdownTable(
      ['항목', '전월', '당월'],
      [
        ['완료', report.comparison.stats.completed, report.stats.completed],
        ['진행 중', report.comparison.stats.inProgress, report.stats.inProgress],
        ['지연', report.comparison.stats.delayed, report.stats.delayed],
      ],
    ))
  }

  if (report.operationalSummary) {
    const operational = report.operationalSummary
    lines.push('', '## 운영 현황', '', `- 집계 기준: ${operational.asOf ? fmtDatetimeKst(operational.asOf) : '기록 없음'}`)
    if (operational.sr) {
      lines.push('', '### SR 현황', '', markdownTable(['접수', '완료', '미완료'], [[
        operational.sr.received, operational.sr.completed, operational.sr.open,
      ]]))
    }
    if (operational.inspectionReports === null) {
      lines.push('', '서버 점검 현황을 조회할 권한이 없습니다.')
    } else if (operational.inspectionReports?.length) {
      for (const inspection of operational.inspectionReports) {
        lines.push('', `### 서버 점검: ${inspection.title}`, '')
        if (inspection.issues?.length) {
          lines.push(markdownTable(['서버', 'IP', '심각도', '확인 항목', '조치 상태', '조치 내용'], inspection.issues.map(issue => [
            issue.hostName, issue.ip, { danger: '위험', warning: '주의', missing: '측정 확인', action: '조치 확인' }[issue.severity],
            issue.findings.map(finding => finding.label).join(', '),
            { resolved: '조치 완료', pending: '조치 중', unregistered: '조치 미등록' }[issue.actionStatus],
            [issue.sourceNote, issue.actionMemo].filter(Boolean).join(' / '),
          ])))
        } else {
          lines.push('_확인된 서버 점검 이슈 없음_')
        }
        if (inspection.incompleteIssues?.length) {
          lines.push('', '#### 미완료 점검 이슈', '', markdownTable(
            ['상태', '이슈', '제목', '결과', '사유', '세부 내용', '담당자', '기한'],
            inspection.incompleteIssues.map(issue => [issue.status, issue.issueKey, issue.title, issue.result, issue.reason, issue.detail, issue.assignee, fmtDateKst(issue.dueDate)]),
          ))
        }
        if (inspection.notes?.length) lines.push('', '#### 점검 메모', '', ...inspection.notes.map(note => `- ${markdownCell(note)}`))
      }
    } else {
      lines.push('', '확정된 서버 점검 결과서가 없습니다.')
    }
  }

  if (report.adminComment) lines.push('', '## 관리자 코멘트', '', report.adminComment)
  lines.push('', '## 주요 안건', '', markdownTable(
    ['구분', '제목', '내용', '영향', '조치 계획', '담당자', '기한', '예정일', '상태', '출처'],
    report.insights.map(item => [
      { MAIN_AGENDA: '주요 안건', ISSUE_RISK: '이슈·리스크', DECISION_REQUIRED: '결정 요청', MILESTONE: '주요 일정' }[item.kind],
      item.title, item.content, item.impact, item.actionPlan, item.owner,
      fmtDateKst(item.dueDate), fmtDateKst(item.plannedDate), item.status, item.sourceLabel,
    ]),
  ))
  lines.push('', ...markdownBreakdowns('프로젝트별 현황', report.byProject, group => group.projectName))
  lines.push('', ...markdownBreakdowns('담당자별 현황', report.byPerson, group => group.userName))
  lines.push('', '## 전체 업무', '', markdownWorkItems(report.allItems))
  lines.push('', '## 차월 계획', '', markdownWorkItems(report.upcomingItems))
  return `${lines.join('\n')}\n`
}

function downloadMarkdown(content: string, filename: string) {
  triggerDownload(new Blob(['\uFEFF', content], { type: 'text/markdown;charset=utf-8' }), filename)
}

function downloadListMarkdown() {
  const year = filter.value.year ?? '전체'
  const period = filter.value.month ? `${year}년 ${filter.value.month}월` : `${year}년`
  const content = [
    '# 월간 보고 목록', '', `조회 기간: ${period}`, '',
    markdownTable(
      ['연도', '월', '부서', '제목', '전체', '완료', '진행 중', '지연', '완료율', '작성자', '상태'],
      reports.value.map(report => [
        report.reportYear, report.reportMonth, report.department, report.title,
        report.stats.total, report.stats.completed, report.stats.inProgress, report.stats.delayed,
        `${report.stats.completionRate}%`, report.createdByName,
        REPORT_STATUS_KO[report.status] ?? report.status,
      ]),
    ),
  ].join('\n') + '\n'
  downloadMarkdown(content, `월간보고목록_${filter.value.year ?? '전체'}년.md`)
}

function downloadDetailMarkdown(report: MonthlyReport) {
  const month = String(report.reportMonth).padStart(2, '0')
  downloadMarkdown(monthlyReportMarkdown(report), `월간보고_${report.reportYear}년_${month}월.md`)
}

async function downloadList() {
  try {
    const params: Record<string, number> = {}
    if (filter.value.year)  params.year  = filter.value.year
    if (filter.value.month) params.month = filter.value.month
    const res = await api.get('/pm/monthly-reports/export/list', { params, responseType: 'blob' })
    triggerDownload(res.data as Blob, `월간보고목록_${filter.value.year ?? '전체'}년.xlsx`)
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, 'Excel 다운로드 실패') })
  }
}

async function downloadDetail(id: string) {
  try {
    const res = await api.get(`/pm/monthly-reports/${id}/export`, { responseType: 'blob' })
    triggerDownload(res.data as Blob, `월간보고_${id}.xlsx`)
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, 'Excel 다운로드 실패') })
  }
}

// ── 로드 ──────────────────────────────────────────────────────────────
async function load() {
  loading.value = true
  try {
    reports.value = await listMonthlyReports({
      ...(filter.value.year  ? { year:  filter.value.year  } : {}),
      ...(filter.value.month ? { month: filter.value.month } : {}),
    })
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '로드 실패') })
  } finally {
    loading.value = false
  }
}

watch([canUseFeedback, isDetail], async ([allowed, detail]) => {
  if (!allowed || detail) { myFeedback.value = []; return }
  try { myFeedback.value = await listMyFeedback() }
  catch (e) { Notify.create({ type: 'negative', message: getErrorMessage(e, '작성 요청을 불러오지 못했습니다.') }) }
}, { immediate: true })

watch(() => [route.query.year, route.query.month], () => {
  filter.value = routeFilter()
  if (!isDetail.value) void load()
})

watch(() => route.params.id, async (id, _previousId, onCleanup) => {
  let active = true
  onCleanup(() => { active = false })
  ++refreshRequest
  refreshingId.value = null
  syncError.value = ''
  createIssueOpen.value = false
  detailDialog.value.report = null
  detailTab.value = 'project'
  if (typeof id !== 'string' || !id) {
    detailLoading.value = false
    await load()
    return
  }
  detailLoading.value = true
  try {
    const report = await getMonthlyReport(id)
    if (active) detailDialog.value.report = report
  } catch (e) {
    if (active) Notify.create({ type: 'negative', message: getErrorMessage(e, '보고서를 불러오지 못했습니다.') })
  } finally {
    if (active) detailLoading.value = false
  }
}, { immediate: true })
</script>

<style scoped>
.monthly-page { min-height: 100%; padding: 28px 32px 52px; background: var(--bo-canvas); color: var(--bo-text); }
.monthly-shell { position: relative; width: 100%; min-height: 200px; max-width: 1500px; margin: 0 auto; }
.monthly-list-header { display: flex; align-items: flex-end; justify-content: space-between; gap: 24px; margin-bottom: 25px; }
.monthly-list-header h1, .monthly-hero h1 { margin: 5px 0 0; color: var(--bo-text); font-size: 24px; line-height: 1.3; letter-spacing: -.02em; font-weight: 750; }
.monthly-list-header p { margin: 6px 0 0; color: var(--bo-muted); font-size: 13px; }
.monthly-header-actions, .monthly-hero-actions { display: flex; flex-wrap: wrap; align-items: center; gap: 8px; }
.monthly-header-actions :deep(.q-btn), .monthly-hero-actions :deep(.q-btn) { min-height: 38px; border-radius: var(--bo-control-radius); padding: 7px 14px; font-size: 14px; font-weight: 600; }
.monthly-filter, .monthly-list-card, .monthly-surface { background: #fff; border: 1px solid var(--bo-border); border-radius: var(--bo-radius); }
.monthly-filter-label { display: flex; align-items: center; gap: 7px; margin-right: 8px; color: var(--bo-secondary); font-size: 12px; font-weight: 700; }
.monthly-filter :deep(.q-field__control) { height: 40px; border-radius: var(--bo-control-radius); }
.monthly-list-card { overflow: hidden; }
.monthly-list-title { padding: 20px 22px 14px; color: var(--bo-text); font-size: 15px; }
.monthly-list-title span { margin-left: 9px; color: var(--bo-muted); font-size: 12px; }
.monthly-table :deep(thead tr) { background: var(--bo-surface-subtle); }
.monthly-table :deep(th) { color: var(--bo-secondary); font-size: 11px; font-weight: 700; }
.monthly-table :deep(tbody td) { height: 48px; border-color: var(--bo-surface-subtle); }
.monthly-table :deep(tbody tr:hover) { background: var(--bo-surface-subtle); }
.monthly-period { color: var(--bo-secondary); font-weight: 700; font-size: 13px; font-variant-numeric: tabular-nums; }
.monthly-report-link { max-width: 360px; padding: 0; overflow: hidden; border: 0; background: transparent; color: var(--bo-accent-ink); font: inherit; font-weight: 700; text-align: left; text-overflow: ellipsis; white-space: nowrap; cursor: pointer; }
.monthly-report-link:hover { color: var(--bo-accent-ink); text-decoration: underline; }
.monthly-report-link:focus-visible { outline: 2px solid var(--bo-accent-ink); outline-offset: 3px; border-radius: 2px; }
.monthly-report-department { margin-top: 3px; color: var(--bo-muted); font-size: 11px; }
.monthly-list-stats { display: flex; flex-wrap: wrap; gap: 10px; color: var(--bo-muted); font-size: 11px; }
.monthly-list-stats b { color: var(--bo-secondary); margin-left: 2px; }
.monthly-list-stats .monthly-list-delay, .monthly-list-stats .monthly-list-delay b { color: #c06459; }
.monthly-status { display: inline-flex; align-items: center; gap: 6px; padding: 4px 9px; border-radius: 6px; background: var(--bo-surface-subtle); color: var(--bo-muted); font-size: 11px; font-weight: 700; white-space: nowrap; }
.monthly-status::before { content: ''; width: 6px; height: 6px; border-radius: 50%; background: currentColor; }
.monthly-status--reviewing { color: #a47227; background: #fff6e6; }
.monthly-status--confirmed { color: #298374; background: #e8f5f1; }
.monthly-detail-topline { display: flex; align-items: center; gap: 18px; margin: 0 0 15px; }
.monthly-back { color: var(--bo-muted); font-size: 12px; }
.monthly-hero { display: flex; justify-content: space-between; align-items: flex-end; gap: 24px; padding: 26px 28px; border: 1px solid var(--bo-border); border-radius: var(--bo-radius); background: var(--bo-surface); }
.monthly-hero-main { min-width: 0; }
.monthly-report-context { margin-top: 10px; display: flex; align-items: center; flex-wrap: wrap; gap: 10px; color: var(--bo-secondary); font-size: 12px; font-weight: 700; }
.monthly-hero h1 { overflow-wrap: anywhere; }
.monthly-meta { display: flex; flex-wrap: wrap; gap: 8px 17px; margin-top: 13px; color: var(--bo-muted); font-size: 12px; }
.monthly-meta span { display: inline-flex; align-items: center; gap: 4px; }
.monthly-meta .q-icon { font-size: 16px; color: var(--bo-muted); }
.monthly-hero-actions { justify-content: flex-end; flex-shrink: 0; max-width: 510px; }
.monthly-section-nav { display: flex; gap: 4px; overflow-x: auto; margin: 22px 0 16px; padding-bottom: 2px; border-bottom: 1px solid var(--bo-border); }
.monthly-section-nav button { flex: 0 0 auto; padding: 9px 14px 11px; border: 0; background: transparent; color: var(--bo-muted); font: inherit; font-size: 12px; font-weight: 700; cursor: pointer; }
.monthly-section-nav button:hover, .monthly-section-nav button:focus-visible { color: var(--bo-accent-ink); background: var(--bo-accent-soft); border-radius: var(--bo-control-radius) 7px 0 0; outline: none; }
.monthly-work, .monthly-admin-note, .monthly-insight-card { scroll-margin-top: 20px; margin-bottom: 16px; }
.monthly-insight-card, .monthly-admin-note { min-width: 0; padding: 22px 24px; }
.monthly-section-heading { display: flex; align-items: center; justify-content: space-between; gap: 12px; margin-bottom: 13px; color: var(--bo-muted); }
.monthly-section-heading h2 { margin: 3px 0 0; color: var(--bo-text); font-size: 16px; line-height: 1.4; font-weight: 700; }
.monthly-section-note { margin-left: 6px; color: var(--bo-muted); font-size: 12px; font-weight: 500; }
.inspection-content { margin-top: 20px; }
.inspection-subheading { margin: 0 0 10px; color: #405a68; font-size: 13px; line-height: 1.4; font-weight: 700; }
.inspection-legacy-note { margin: 12px 0 0; color: #8a7652; font-size: 12px; line-height: 1.5; }
.inspection-caption { display: block; color: #81929d; font-size: 11px; font-weight: 700; letter-spacing: .02em; }
.inspection-issue { display: grid; grid-template-columns: minmax(145px, 1fr) minmax(180px, 1.5fr) minmax(180px, 1.5fr); gap: 18px; padding: 16px 0; border-bottom: 1px solid #edf1f3; }
.inspection-issue:last-child { border-bottom: 0; }
.inspection-issue-server { display: flex; align-items: flex-start; flex-direction: column; gap: 5px; min-width: 0; }
.inspection-issue-server strong { color: #233b49; overflow-wrap: anywhere; }
.inspection-issue-server small, .inspection-muted { color: #8797a1; }
.inspection-severity { display: inline-flex; padding: 3px 8px; border-radius: 5px; color: #5d7180; background: #eef3f6; font-size: 11px; font-weight: 700; }
.inspection-severity--danger { color: #b9473e; background: #fff0ee; }
.inspection-severity--warning { color: #a76d22; background: #fff5e4; }
.inspection-severity--missing, .inspection-severity--action { color: #516e8b; background: #eef4fa; }
.inspection-issue-findings, .inspection-issue-action { min-width: 0; color: #425968; font-size: 13px; line-height: 1.6; overflow-wrap: anywhere; }
.inspection-issue-findings ul { margin: 7px 0 0; padding-left: 17px; }
.inspection-issue-findings p, .inspection-issue-action p, .inspection-followup p, .inspection-notes p { margin: 6px 0 0; white-space: pre-wrap; overflow-wrap: anywhere; }
.inspection-notice, .inspection-clear, .inspection-empty { margin: 0; padding: 10px 0; color: #708592; font-size: 13px; }
.inspection-clear { color: #447d70; }
.inspection-followups, .inspection-notes { margin-top: 18px; padding-top: 18px; border-top: 1px solid #edf1f3; }
.inspection-followup { display: flex; align-items: flex-start; gap: 10px; padding: 8px 0; color: #425968; font-size: 13px; }
.inspection-followup > span { flex: 0 0 auto; padding: 2px 7px; border-radius: 5px; color: #9a6b28; background: #fff6e9; font-size: 11px; font-weight: 700; }
.inspection-followup small, .inspection-notes p { color: #6f8290; }
.inspection-followup small { display: block; }
.inspection-notes p { font-size: 13px; line-height: 1.6; }
.issue-row:hover { background: var(--bo-accent-soft) !important; }
.issue-row-title { display: flex; align-items: center; gap: 6px; min-width: 0; }
.issue-row-title > .ellipsis { min-width: 0; }
.issue-delay-badge { flex-shrink: 0; }
.monthly-data-note { display: flex; align-items: flex-start; gap: 6px; margin-bottom: 14px; color: #8998a5; font-size: 11px; line-height: 1.55; }
.monthly-data-note .q-icon { flex: 0 0 auto; }
.monthly-unavailable { margin: 30px 0; padding: 60px 20px; text-align: center; color: var(--bo-muted); background: #fff; border: 1px solid var(--bo-border); border-radius: var(--bo-radius); }
.monthly-page--dark { background: #101827; color: #e2e8f0; color-scheme: dark; }
.monthly-page--dark .monthly-filter,
.monthly-page--dark .monthly-list-card,
.monthly-page--dark .monthly-surface,
.monthly-page--dark .monthly-unavailable { background: #182334; border-color: #334155; color: #e2e8f0; }
.monthly-page--dark .monthly-list-header h1,
.monthly-page--dark .monthly-hero h1,
.monthly-page--dark .monthly-list-title,
.monthly-page--dark .monthly-section-heading h2,
.monthly-page--dark .inspection-issue-server strong { color: #e2e8f0; }
.monthly-page--dark .monthly-list-header p,
.monthly-page--dark .monthly-eyebrow,
.monthly-page--dark .monthly-filter-label,
.monthly-page--dark .monthly-list-title span,
.monthly-page--dark .monthly-report-department,
.monthly-page--dark .monthly-list-stats,
.monthly-page--dark .monthly-back,
.monthly-page--dark .monthly-meta,
.monthly-page--dark .monthly-section-kicker,
.monthly-page--dark .inspection-caption,
.monthly-page--dark .inspection-issue-server small,
.monthly-page--dark .inspection-muted,
.monthly-page--dark .inspection-notice,
.monthly-page--dark .inspection-empty,
.monthly-page--dark .inspection-followup small,
.monthly-page--dark .inspection-notes p,
.monthly-page--dark .monthly-data-note { color: #aebbd0; }
.monthly-page--dark .monthly-eyebrow span { color: #64748b; }
.monthly-page--dark .monthly-period,
.monthly-page--dark .monthly-list-stats b,
.monthly-page--dark .inspection-subheading,
.monthly-page--dark .inspection-issue-findings,
.monthly-page--dark .inspection-issue-action,
.monthly-page--dark .inspection-followup { color: #cbd5e1; }
.monthly-page--dark .monthly-report-link { color: #93c5fd; }
.monthly-page--dark .monthly-report-link:hover { color: #99f6e4; }
.monthly-page--dark .monthly-list-stats .monthly-list-delay,
.monthly-page--dark .monthly-list-stats .monthly-list-delay b { color: #fca5a5; }
.monthly-page--dark .monthly-status { background: #29374a; color: #cbd5e1; }
.monthly-page--dark .monthly-status--reviewing,
.monthly-page--dark .inspection-severity--warning,
.monthly-page--dark .inspection-followup > span { background: #3b3021; color: #f4cf8b; }
.monthly-page--dark .monthly-status--confirmed { background: #17372f; color: #86d7b2; }
.monthly-page--dark .monthly-hero { background: linear-gradient(112deg, #182334 0%, #19333b 100%); border-color: #334155; }
.monthly-page--dark .monthly-hero-kicker,
.monthly-page--dark .inspection-clear { color: #86d7c6; }
.monthly-page--dark .monthly-meta .q-icon { color: #aebbd0; }
.monthly-page--dark .monthly-section-nav,
.monthly-page--dark .inspection-issue,
.monthly-page--dark .inspection-followups,
.monthly-page--dark .inspection-notes { border-color: #334155; }
.monthly-page--dark .monthly-section-nav button { color: #b6c2d2; }
.monthly-page--dark .monthly-section-nav button:hover,
.monthly-page--dark .monthly-section-nav button:focus-visible { background: #1d3c40; color: #99f6e4; }
.monthly-page--dark .inspection-legacy-note { color: #e7c98d; }
.monthly-page--dark .inspection-severity { background: #29374a; color: #cbd5e1; }
.monthly-page--dark .inspection-severity--danger { background: #44272b; color: #fca5a5; }
.monthly-page--dark .inspection-severity--warning { background: #3b3021; color: #f4cf8b; }
.monthly-page--dark .inspection-severity--missing,
.monthly-page--dark .inspection-severity--action { background: #21364e; color: #bfdbfe; }
.monthly-page--dark :deep(.monthly-table thead tr),
.monthly-page--dark :deep(.monthly-table tbody tr:hover) { background: #223047; }
.monthly-page--dark :deep(.monthly-table th),
.monthly-page--dark :deep(.monthly-table tbody td) { border-color: #334155; }
.monthly-page--dark :deep(.monthly-table th) { color: #b6c2d2; }
.monthly-page--dark :deep(.text-blue-grey-8) { color: #cbd5e1 !important; }
.monthly-page--dark :deep(.text-grey-6),
.monthly-page--dark :deep(.text-grey-7) { color: #aebbd0 !important; }
.monthly-page--dark :deep(.bg-grey-1) { background: #223047 !important; }
.monthly-page--dark :deep(.bg-orange-1) { background: #3b3021 !important; }
.monthly-page--dark :deep(.text-orange-10) { color: #f4cf8b !important; }
.monthly-report-dialog--dark { background: #182334; color: #e2e8f0; border: 1px solid #334155; color-scheme: dark; }
.monthly-report-dialog--dark :deep(.text-grey-7) { color: #aebbd0 !important; }
@media (max-width: 1000px) {
  .monthly-hero { align-items: flex-start; flex-direction: column; }
  .monthly-hero-actions { justify-content: flex-start; max-width: none; }
}
@media (max-width: 700px) {
  .monthly-page { padding: 20px 15px 40px; }
  .monthly-list-header { align-items: flex-start; flex-direction: column; gap: 14px; }
  .monthly-list-header h1, .monthly-hero h1 { font-size: 23px; }
  .monthly-filter-label { width: 100%; }
  .monthly-hero { padding: 20px; }
  .monthly-insight-card, .monthly-admin-note { padding: 18px; }
  .monthly-section-nav { margin-top: 16px; }
  .inspection-issue { grid-template-columns: 1fr; gap: 12px; }
}
@media (max-width: 599px) {
  .issue-row-title { order: -1; flex: 0 0 calc(100% - 4px); }
}
</style>
