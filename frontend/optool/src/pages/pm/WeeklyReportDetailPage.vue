<template>
  <q-page class="q-pa-md bo-page weekly-report-page">

    <!-- 헤더 -->
    <div class="row items-start q-mb-md q-gutter-sm bo-page-heading">
      <q-btn flat round icon="arrow_back" @click="$router.back()" />
      <div class="col">
        <div class="row items-center q-gutter-sm">
          <div role="heading" aria-level="1" class="text-h5 text-weight-bold bo-page-title">{{ report?.title }}</div>
          <q-badge v-if="report" :color="STATUS_COLOR[report.status] ?? 'grey-6'"
            :label="STATUS_KO[report.status] ?? report.status" class="q-px-sm" style="font-size:12px" />
        </div>
        <div class="text-caption text-grey-6 q-mt-xs bo-page-description">
          스케줄 관리 › 주간 보고 › 상세
          <span v-if="report">
            · {{ report.reportYear }}년 {{ report.reportWeek }}주차
            · {{ fmtDateKst(report.startDate) }} ~ {{ fmtDateKst(report.endDate) }}
            <template v-if="report.department"> · {{ report.department }}</template>
          </span>
        </div>
      </div>
      <HelpButton feature="weekly-report-detail" guide-path="/pm/schedule/guide" />
      <!-- 액션 버튼 -->
      <template v-if="report">
        <q-btn v-if="report.status === 'DRAFT'" flat icon="rate_review" label="검토 완료" color="orange" no-caps
          @click="changeStatus('REVIEWING')" />
        <q-btn v-if="report.status === 'REVIEWING'" flat icon="check_circle" label="보고 확정" color="positive" no-caps
          @click="changeStatus('CONFIRMED')" />
        <q-btn v-if="report.status === 'CONFIRMED'" flat icon="lock_open" label="확정 해제" color="grey-7" no-caps
          @click="changeStatus('REVIEWING')" />
        <q-btn flat icon="preview" label="미리보기" color="primary" no-caps @click="openPreview" />
        <q-btn flat icon="picture_as_pdf" label="PDF 출력" color="deep-orange" no-caps @click="openPrint" />
        <q-btn flat icon="download" label="Excel" color="positive" no-caps @click="downloadExcel" />
      </template>
    </div>

    <q-inner-loading :showing="loading" />

    <div v-if="report && !loading" class="column no-wrap q-gutter-md">

      <!-- 통계 카드 -->
      <div class="row q-col-gutter-sm">
        <div v-for="card in statsCards" :key="card.label" class="col-auto">
          <q-card flat bordered class="text-center q-pa-sm" style="min-width:80px">
            <div class="text-h5 text-weight-bold" :class="card.color">{{ card.value }}</div>
            <div class="text-caption text-grey-6">{{ card.label }}</div>
          </q-card>
        </div>
        <div v-if="report.adminComment" class="col-12 col-sm-auto">
          <q-card flat bordered class="q-pa-sm bg-grey-1">
            <div class="text-caption text-weight-bold text-grey-7 q-mb-xs">관리자 코멘트</div>
            <div class="content-text pre-wrap">{{ report.adminComment }}</div>
          </q-card>
        </div>
      </div>

      <!-- 자동 집계 섹션 -->
      <AutoWorkPanel v-slot="{ expanded, toggle }">
        <q-card-section class="q-py-sm q-px-md">
          <div class="row items-center">
            <div class="text-subtitle1 text-weight-bold">자동 집계 업무</div>
            <q-badge color="grey-5" :label="`총 ${report.stats.total}건`" class="q-ml-sm" />
            <q-space />
            <q-btn v-if="report.status === 'DRAFT' || report.status === 'REVIEWING'" flat dense icon="add" label="이슈 추가" size="sm" color="primary" no-caps @click="createIssueOpen = true" />
            <q-btn flat dense icon="refresh" label="새로고침" size="sm" color="teal" no-caps
              :loading="refreshing" @click="doRefresh()" />
            <q-btn flat dense :icon="expanded ? 'fullscreen_exit' : 'fullscreen'"
              :label="expanded ? '전체화면 종료' : '전체화면'" :aria-label="expanded ? '자동 집계 업무 전체화면 종료' : '자동 집계 업무 전체화면 보기'"
              :aria-pressed="expanded" size="sm" no-caps @click="toggle" />
          </div>
        </q-card-section>
        <q-separator />
        <div v-if="syncError" role="status" class="text-negative text-caption q-px-md q-py-sm">{{ syncError }}</div>
        <div class="auto-work-navigation">
          <q-tabs v-model="tab" dense align="left" class="auto-work-tabs">
            <q-tab name="project" label="프로젝트별" />
            <q-tab name="person"  label="개인별" />
            <q-tab name="all"     label="전체 업무" />
            <q-tab v-if="report.upcomingItems.length" name="upcoming" label="차주 계획" />
          </q-tabs>
          <q-select v-if="tab === 'project'" :model-value="projectView" :options="projectViewOptions"
            emit-value map-options outlined dense options-dense behavior="menu" dropdown-icon="expand_more"
            class="project-view-select" aria-label="프로젝트 보기" @update:model-value="selectProjectView">
            <template #selected-item="{ opt }">
              <span class="project-view-label">{{ opt.label }}</span>
              <span class="project-view-count">{{ opt.count === null ? '—' : `${opt.count}개` }}</span>
            </template>
            <template #option="scope">
              <q-item v-bind="scope.itemProps" class="project-view-option"
                :class="{ 'project-view-option--selected': scope.selected }">
                <q-item-section>{{ scope.opt.label }}</q-item-section>
                <q-item-section side class="project-view-count">{{ scope.opt.count === null ? '—' : `${scope.opt.count}개` }}</q-item-section>
                <q-item-section side class="project-view-check">
                  <q-icon v-if="scope.selected" name="check" size="18px" />
                </q-item-section>
              </q-item>
            </template>
          </q-select>
        </div>
        <q-card-section ref="autoWorkScroll" style="max-height:60vh;overflow-y:auto" class="q-pa-md auto-work-scroll">
          <q-tab-panels v-model="tab" animated>

            <!-- 프로젝트별 -->
            <q-tab-panel name="project" class="q-pa-none">
              <div v-if="!report.byProject.length" class="project-view-message q-pa-lg" role="status">집계된 업무가 없습니다.</div>
              <div v-else-if="projectView === 'favorites' && favoritesLoading" class="project-view-message q-pa-lg" role="status">
                <q-spinner size="20px" class="q-mr-sm" />즐겨찾기 프로젝트를 불러오는 중입니다.
              </div>
              <div v-else-if="projectView === 'favorites' && favoritesError" class="project-view-message q-pa-lg" role="status">
                <div>{{ favoritesError }}</div>
                <q-btn flat no-caps color="primary" label="다시 시도" class="q-mt-sm" @click="loadFavoriteProjects" />
                <q-btn flat no-caps color="primary" label="전체 보기" class="q-mt-sm" @click="selectProjectView('all')" />
              </div>
              <div v-else-if="!visibleProjects.length" class="project-view-message q-pa-lg" role="status">
                <div>{{ projectView === 'mine' ? '이 보고서에 내가 담당한 업무가 있는 프로젝트가 없습니다.' : '이 보고서에 즐겨찾기 프로젝트가 없습니다.' }}</div>
                <q-btn flat no-caps color="primary" label="전체 보기" class="q-mt-sm" @click="selectProjectView('all')" />
              </div>
              <q-expansion-item v-for="pb in visibleProjects" :key="pb.projectId"
                :model-value="expandedProjects[pb.projectId] ?? false" :label="pb.projectName"
                @update:model-value="expandedProjects[pb.projectId] = $event"
                :caption="[pb.orgName, `완료 ${pb.stats.completed}/${pb.stats.total}`, `${pb.stats.completionRate}%`, pb.upcoming.length ? `차주 ${pb.upcoming.length}건` : null].filter(Boolean).join(' · ')"
                class="q-mb-sm" :header-class="`${headerBg(projectIndices.get(pb.projectId) ?? 0)} ${headerText(projectIndices.get(pb.projectId) ?? 0)} text-weight-bold`">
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
                            <q-badge color="grey-5" :label="ISSUE_STATUS_KO[item.status] ?? item.status" />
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
              <div v-if="!report.byPerson.length" class="text-grey-5 text-center q-pa-lg">집계된 업무가 없습니다.</div>
              <q-expansion-item v-for="(pb, i) in report.byPerson" :key="pb.userId"
                default-opened :label="pb.userName"
                :caption="pb.stats.total ? `완료 ${pb.stats.completed}/${pb.stats.total} · ${pb.stats.completionRate}%` : '이번 주 업무 없음'"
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
                            <div class="col issue-row-title">
                              <span class="text-body2 ellipsis">{{ item.title }}</span>
                              <q-badge v-if="item.isDelayed" outline color="negative" label="지연" class="issue-delay-badge" />
                            </div>
                            <q-badge :color="PRIORITY_COLOR[item.priority]" :label="PRIORITY_KO[item.priority]" />
                            <q-badge color="grey-5" :label="ISSUE_STATUS_KO[item.status] ?? item.status" />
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
              <div v-if="!report.allItems.length" class="text-grey-5 text-center q-pa-lg">업무 없음</div>
              <q-table v-else :rows="report.allItems" :columns="workItemCols"
                flat dense row-key="issueId" :pagination="{ rowsPerPage: 20 }" no-data-label="업무 없음"
                @row-click="(_, row) => openIssueDetail(row.issueId)">
                <template #body-cell-num="props">
                  <q-td :props="props" class="text-caption text-grey-6">{{ props.row.projectName }}-{{ props.row.issueNumber }}</q-td>
                </template>
                <template #body-cell-title="props">
                  <q-td :props="props">
                    {{ props.row.title }}
                    <q-badge v-if="props.row.isDelayed" outline color="negative" label="지연" class="issue-delay-badge q-ml-sm" />
                  </q-td>
                </template>
                <template #body-cell-priority="props">
                  <q-td :props="props"><q-badge :color="PRIORITY_COLOR[props.row.priority]" :label="PRIORITY_KO[props.row.priority]" /></q-td>
                </template>
                <template #body-cell-status="props">
                  <q-td :props="props">
                    <q-badge color="grey-5" :label="ISSUE_STATUS_KO[props.row.status] ?? props.row.status" />
                  </q-td>
                </template>
              </q-table>
            </q-tab-panel>

            <!-- 차주 계획 -->
            <q-tab-panel name="upcoming" class="q-pa-none">
              <div v-if="!report.upcomingItems.length" class="text-grey-5 text-center q-pa-lg">업무 없음</div>
              <q-table v-else :rows="report.upcomingItems" :columns="workItemCols"
                flat dense row-key="issueId" :pagination="{ rowsPerPage: 20 }" no-data-label="업무 없음"
                @row-click="(_, row) => openIssueDetail(row.issueId)">
                <template #body-cell-num="props">
                  <q-td :props="props" class="text-caption text-grey-6">{{ props.row.projectName }}-{{ props.row.issueNumber }}</q-td>
                </template>
                <template #body-cell-title="props">
                  <q-td :props="props">
                    {{ props.row.title }}
                    <q-badge v-if="props.row.isDelayed" outline color="negative" label="지연" class="issue-delay-badge q-ml-sm" />
                  </q-td>
                </template>
                <template #body-cell-priority="props">
                  <q-td :props="props"><q-badge :color="PRIORITY_COLOR[props.row.priority]" :label="PRIORITY_KO[props.row.priority]" /></q-td>
                </template>
                <template #body-cell-status="props">
                  <q-td :props="props">
                    <q-badge color="grey-5" :label="ISSUE_STATUS_KO[props.row.status] ?? props.row.status" />
                  </q-td>
                </template>
              </q-table>
            </q-tab-panel>

          </q-tab-panels>
        </q-card-section>
      </AutoWorkPanel>

      <!-- 수기 항목 섹션 (주요 안건 / 특이사항 및 리스크 / 결정 필요 사항) -->
      <q-card v-for="sec in MANUAL_SECTIONS" :key="sec.section" flat bordered>
        <q-card-section class="q-py-sm q-px-md">
          <div class="row items-center">
            <q-icon :name="sec.icon" :color="sec.color" size="sm" class="q-mr-sm" />
            <div class="text-subtitle1 text-weight-bold">{{ sec.label }}</div>
            <q-badge :color="sec.color" :label="sectionItems(sec.section).length" class="q-ml-sm" />
            <q-space />
            <q-btn v-if="report.status !== 'CONFIRMED'" flat dense icon="add" label="추가" size="sm"
              :color="sec.color" no-caps @click="openAdd(sec.section)" />
          </div>
        </q-card-section>
        <q-separator />

        <!-- 항목 없음 -->
        <div v-if="!sectionItems(sec.section).length" class="text-grey-5 text-body2 text-center q-pa-md">
          항목이 없습니다.
        </div>

        <!-- 복무 현황: 테이블 뷰 -->
        <template v-else-if="sec.section === 'ATTENDANCE'">
          <q-markup-table flat dense separator="cell" class="q-ma-sm">
            <thead>
              <tr :class="$q.dark.isActive ? 'bg-blue-grey-9 text-blue-grey-1' : 'bg-grey-2'">
                <th class="text-left">이름</th>
                <th class="text-center">발생일수</th>
                <th class="text-center">총사용일수</th>
                <th class="text-center">잔여일수</th>
                <th class="text-left">비고</th>
                <th v-if="report.status !== 'CONFIRMED'" style="width:64px" />
              </tr>
            </thead>
            <tbody>
              <tr v-for="item in sectionItems('ATTENDANCE')" :key="item.id"
                :class="{ 'excluded-item': !item.includeInReport }">
                <td class="text-weight-medium">{{ item.title }}</td>
                <td class="text-center text-caption">{{ item.category ?? '-' }}</td>
                <td class="text-center text-caption">{{ item.itemType ?? '-' }}</td>
                <td class="text-center text-caption">{{ item.actionPlan ?? '-' }}</td>
                <td class="text-caption text-grey-7">{{ attendanceNote(item.content) ?? '-' }}</td>
                <td v-if="report.status !== 'CONFIRMED'" class="text-center">
                  <q-btn flat dense icon="edit" size="xs" color="grey-6" @click="openEdit(item)" />
                  <q-btn flat dense icon="delete" size="xs" color="negative" @click="removeItem(item)" />
                </td>
              </tr>
            </tbody>
          </q-markup-table>
        </template>

        <!-- 일반 섹션: 항목 목록 -->
        <template v-else>
          <div v-for="item in sectionItems(sec.section)" :key="item.id"
            class="manual-item-row q-px-md q-py-sm"
            :class="{ 'excluded-item': !item.includeInReport }">
            <div class="row items-start q-gutter-sm no-wrap">
              <!-- 포함 여부 아이콘 -->
              <q-icon :name="item.includeInReport ? 'check_circle' : 'radio_button_unchecked'"
                :color="item.includeInReport ? 'positive' : 'grey-4'" size="xs" class="q-mt-xs flex-shrink-0"
                style="cursor:pointer" @click="report.status !== 'CONFIRMED' && toggleInclude(item)" />

              <div class="col">
                <!-- 태그 행 -->
                <div class="row items-center q-gutter-xs q-mb-xs">
                  <q-badge v-if="item.category" color="blue-2" text-color="blue-9" :label="item.category" />
                  <q-badge v-if="item.agendaStatus" :color="agendaStatusColor(item.agendaStatus)" :label="item.agendaStatus" />
                  <q-badge v-if="item.itemType && item.section !== 'NETWORK'" color="purple-2" text-color="purple-9" :label="item.itemType" />
                  <q-badge v-if="item.impact" :color="impactColor(item.impact)" :label="item.impact" />
                  <span class="text-body2 text-weight-medium">{{ item.title }}</span>
                </div>

                <!-- 상세 내용 -->
                <template v-if="item.section === 'MAIN_AGENDA'">
                  <MarkdownContent v-if="item.content" :content="item.content" class="text-body2 text-grey-8 q-mb-xs" />
                </template>
                <template v-if="item.section === 'ISSUE_RISK'">
                  <div v-if="item.content" class="text-body2 text-grey-8 q-mb-xs"><span class="text-caption text-grey-6">내용:</span><MarkdownContent :content="item.content" /></div>
                  <div v-if="item.actionPlan" class="text-body2 text-grey-8"><span class="text-caption text-grey-6">대응:</span><MarkdownContent :content="item.actionPlan" /></div>
                </template>
                <template v-if="item.section === 'DECISION_REQUIRED'">
                  <div v-if="item.background" class="text-body2 text-grey-8 q-mb-xs"><span class="text-caption text-grey-6">배경:</span><MarkdownContent :content="item.background" /></div>
                  <div v-if="item.options" class="text-body2 text-grey-8 q-mb-xs"><span class="text-caption text-grey-6">선택지:</span><MarkdownContent :content="item.options" /></div>
                  <div v-if="item.requestedDecision" class="text-body2 text-grey-8 q-mb-xs"><span class="text-caption text-grey-6">요청:</span><MarkdownContent :content="item.requestedDecision" /></div>
                  <div v-if="item.desiredDate" class="text-caption text-grey-6">희망 결정일: {{ fmtDateKst(item.desiredDate) }}</div>
                </template>
                <template v-if="item.section === 'NETWORK'">
                  <div v-if="item.itemType" class="q-mb-xs">
                    <q-badge
                      :color="item.itemType === '이상' ? 'negative' : 'positive'"
                      :label="item.itemType"
                      :icon="item.itemType === '이상' ? 'warning' : 'check_circle'"
                      class="q-px-sm q-py-xs"
                      style="font-size:12px"
                    />
                  </div>
                  <MarkdownContent v-if="item.content" :content="item.content" class="q-mb-xs" />
                  <div v-if="item.actionPlan" class="text-body2 text-grey-8"><span class="text-caption text-grey-6">의견:</span> {{ item.actionPlan }}</div>
                </template>
                <template v-if="item.section === 'ANNOUNCEMENT'">
                  <MarkdownContent v-if="item.content" :content="item.content" class="text-body2 text-grey-8 q-mb-xs" />
                </template>

                <div v-if="item.owner" class="text-caption text-grey-6 q-mt-xs">담당자: {{ item.owner }}</div>
              </div>

              <!-- 수정/삭제 버튼 -->
              <div v-if="report.status !== 'CONFIRMED'" class="row q-gutter-xs flex-shrink-0">
                <q-btn flat dense icon="edit" size="xs" color="grey-6" @click="openEdit(item)" />
                <q-btn flat dense icon="delete" size="xs" color="negative" @click="removeItem(item)" />
              </div>
            </div>
          </div>
        </template>
      </q-card>

    </div>

    <!-- 수기 항목 다이얼로그 -->
    <WrItemDialog
      v-if="itemDialog.open"
      v-model="itemDialog.open"
      :report-id="reportId"
      :section="itemDialog.section"
      :item="itemDialog.item"
      @saved="onItemSaved"
    />

    <!-- 이슈 상세 다이얼로그 -->
    <IssueDetailDialog
      v-if="issueDialog.open && issueDialog.issue"
      v-model="issueDialog.open"
      :project-id="issueDialog.issue.projectId"
      :issue="issueDialog.issue"
      @updated="doRefresh()" @deleted="doRefresh()"
    />
    <ReportIssueCreateDialog v-model="createIssueOpen" @created="doRefresh()" @updated="doRefresh()" />

  </q-page>
</template>

<script setup lang="ts">
import { ref, computed, watch, onBeforeUnmount } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Notify, useQuasar } from 'quasar'
import { api } from 'boot/axios'
import {
  getWeeklyReport, changeWeeklyReportStatus, deleteManualItem,
  updateManualItem,
  type WeeklyReport, type ManualItem, type ManualItemSection, type ReportStatus,
  type ProjectBreakdown, type PersonBreakdown,
} from 'src/services/pm/reports'
import { getErrorMessage } from 'src/utils/http/error'
import { fmtDateKst } from 'src/utils/time/kst'
import { attendanceNote } from 'src/utils/reportAttendance'
import { sortWorkItemsByDate } from 'src/utils/reportProjectOrder'
import { getReportProjectViews, parseReportProjectView, type ReportProjectView } from 'src/utils/reportProjectViews'
import { listProjects } from 'src/services/pm/project'
import { useAuthStore } from 'src/stores/auth'
import WrItemDialog from './components/WrItemDialog.vue'
import AutoWorkPanel from './components/AutoWorkPanel.vue'
import IssueDetailDialog from './components/IssueDetailDialog.vue'
import ReportIssueCreateDialog from './components/ReportIssueCreateDialog.vue'
import { useReportAutoRefresh } from 'src/composables/useReportAutoRefresh'
import MarkdownContent from 'src/components/MarkdownContent.vue'
import { getLinkedIssue, type Issue } from 'src/services/pm/issue'


const $q = useQuasar()
const route  = useRoute()
const router = useRouter()

const reportId = computed(() => route.params.id as string)
const loading   = ref(false)
const refreshing = ref(false)
const syncError = ref('')
const createIssueOpen = ref(false)
let refreshRequest = 0
const report    = ref<WeeklyReport | null>(null)
const tab       = ref('project')

const auth = useAuthStore()
const currentUserId = computed(() => auth.me?.id == null ? null : String(auth.me.id))
const projectView = ref<ReportProjectView>('all')
const expandedProjects = ref<Record<string, boolean>>({})
const autoWorkScroll = ref<{ $el: HTMLElement } | null>(null)
const favoriteProjectIds = ref<string[]>([])
const favoritesLoading = ref(false)
const favoritesError = ref('')
let favoritesRequest = 0
const projectViews = computed(() => getReportProjectViews(report.value?.byProject ?? [], currentUserId.value, favoriteProjectIds.value))
const visibleProjects = computed(() => projectView.value === 'favorites' && (favoritesLoading.value || favoritesError.value)
  ? [] : projectViews.value[projectView.value])
const projectIndices = computed(() => new Map(report.value?.byProject.map((project, index) => [project.projectId, index])))
const projectViewOptions = computed(() => [
  { value: 'all' as const, label: '전체 프로젝트', count: projectViews.value.all.length },
  { value: 'mine' as const, label: '내 업무가 있는 프로젝트', count: projectViews.value.mine.length },
  { value: 'favorites' as const, label: '즐겨찾기 프로젝트', count: favoritesLoading.value || favoritesError.value ? null : projectViews.value.favorites.length },
])

function projectViewStorageKey(userId: string) {
  return `weekly-report:project-view:${encodeURIComponent(userId)}`
}

function selectProjectView(view: ReportProjectView) {
  if (projectView.value !== view) {
    expandedProjects.value = {}
    autoWorkScroll.value?.$el.scrollTo({ top: 0 })
  }
  projectView.value = view
  if (currentUserId.value !== null) {
    try { localStorage.setItem(projectViewStorageKey(currentUserId.value), view) } catch { /* Storage may be disabled. */ }
  }
}

async function loadFavoriteProjects() {
  const request = ++favoritesRequest
  favoritesLoading.value = true
  favoritesError.value = ''
  try {
    const projects = await listProjects()
    if (request === favoritesRequest) favoriteProjectIds.value = projects.filter(project => project.isFavorite).map(project => project.id)
  } catch {
    if (request === favoritesRequest) favoritesError.value = '즐겨찾기 프로젝트를 불러오지 못했습니다.'
  } finally {
    if (request === favoritesRequest) favoritesLoading.value = false
  }
}

watch(currentUserId, userId => {
  ++favoritesRequest
  favoriteProjectIds.value = []
  favoritesLoading.value = false
  favoritesError.value = ''
  expandedProjects.value = {}
  projectView.value = 'all'
  if (userId !== null) {
    try { projectView.value = parseReportProjectView(localStorage.getItem(projectViewStorageKey(userId))) } catch { /* Use the default view. */ }
    void loadFavoriteProjects()
  }
}, { immediate: true })
onBeforeUnmount(() => { ++favoritesRequest })

const itemDialog = ref<{ open: boolean; section: ManualItemSection; item: ManualItem | null }>({
  open: false, section: 'MAIN_AGENDA', item: null,
})

const issueDialog = ref<{ open: boolean; issue: Issue | null }>({ open: false, issue: null })

async function openIssueDetail(issueId: string) {
  try {
    const issue = await getLinkedIssue(issueId)
    issueDialog.value = { open: true, issue }
  } catch {
    Notify.create({ type: 'negative', message: '이슈 정보를 불러오지 못했습니다.' })
  }
}

// ── 상수 ──────────────────────────────────────────────────────────────
const STATUS_KO: Record<string, string>    = { DRAFT: '초안', REVIEWING: '검토중', CONFIRMED: '확정' }
const STATUS_COLOR: Record<string, string> = { DRAFT: 'grey-6', REVIEWING: 'orange', CONFIRMED: 'positive' }

const ISSUE_STATUS_KO: Record<string, string> = {
  BACKLOG: '백로그', TODO: '할 일', IN_PROGRESS: '진행 중', IMPLEMENTED: '완료', DONE: '완료',
}
const PRIORITY_KO: Record<string, string>    = { LOWEST: '최하', LOW: '낮음', MEDIUM: '중간', HIGH: '높음', HIGHEST: '최고' }
const PRIORITY_COLOR: Record<string, string> = { LOWEST: 'grey', LOW: 'blue-grey', MEDIUM: 'orange', HIGH: 'deep-orange', HIGHEST: 'red' }

const PALETTE = ['blue', 'teal', 'purple', 'orange', 'green', 'deep-orange', 'indigo', 'cyan', 'pink', 'amber']
function headerBg(i: number)   { return $q.dark.isActive ? 'bg-blue-grey-9' : `bg-${PALETTE[i % PALETTE.length]}-1` }
function headerText(i: number) { return `text-${PALETTE[i % PALETTE.length]}-${$q.dark.isActive ? 2 : 9}` }

const MANUAL_SECTIONS = [
  { section: 'MAIN_AGENDA'      as ManualItemSection, label: '주요 안건',           icon: 'task_alt',       color: 'blue'   },
  { section: 'ISSUE_RISK'       as ManualItemSection, label: '특이사항 및 리스크',   icon: 'warning_amber',  color: 'orange' },
  { section: 'DECISION_REQUIRED'as ManualItemSection, label: '결정 필요 사항',       icon: 'gavel',          color: 'purple' },
  { section: 'NETWORK'          as ManualItemSection, label: '네트워크',             icon: 'hub',             color: 'cyan'   },
  { section: 'ANNOUNCEMENT'     as ManualItemSection, label: '공지사항',             icon: 'campaign',       color: 'teal'   },
  { section: 'ATTENDANCE'       as ManualItemSection, label: '복무 현황',            icon: 'event_available',color: 'indigo' },
]

const workItemCols = [
  { name: 'num',      label: '번호',    field: 'issueNumber', align: 'left'   as const },
  { name: 'title',    label: '업무명',  field: 'title',       align: 'left'   as const },
  { name: 'assignee', label: '담당자',  field: 'assigneeName',align: 'left'   as const },
  { name: 'priority', label: '우선순위',field: 'priority',    align: 'center' as const },
  { name: 'status',   label: '상태',    field: 'status',      align: 'center' as const },
  { name: 'due',      label: '마감일',  field: (r: { dueDate: string | null }) => fmtDateKst(r.dueDate), align: 'center' as const },
]

// ── computed ───────────────────────────────────────────────────────────
const statsCards = computed(() => {
  if (!report.value) return []
  const s = report.value.stats
  return [
    { label: '총 업무', value: s.total,          color: 'text-grey-8'   },
    { label: '완료',    value: s.completed,      color: 'text-positive' },
    { label: '진행 중', value: s.inProgress,     color: 'text-primary'  },
    { label: '지연',    value: s.delayed,        color: 'text-negative' },
    { label: '완료율',  value: `${s.completionRate}%`, color: 'text-teal' },
  ]
})

function sectionItems(section: ManualItemSection) {
  if (!report.value) return []
  return report.value.manualItems
    .filter(i => i.section === section)
    .sort((a, b) => a.sortOrder - b.sortOrder)
}

function breakdown(pb: ProjectBreakdown | PersonBreakdown) {
  return [
    { label: '✅ 완료',     items: pb.completed,  color: 'positive' },
    { label: '🔄 진행 중',  items: pb.inProgress, color: 'primary'  },
    { label: '📌 차주 계획', items: pb.upcoming,   color: 'grey-7'   },
  ]
}

function projectBreakdown(pb: ProjectBreakdown) {
  return breakdown(pb).map(section => ({ ...section, items: sortWorkItemsByDate(section.items) }))
}

function agendaStatusColor(s: string) {
  const map: Record<string, string> = { 예정: 'blue-2', 진행중: 'orange-2', 완료: 'green-2', 지연: 'red-2', 보류: 'grey-3' }
  return map[s] ?? 'grey-2'
}

function impactColor(impact: string) {
  return impact === '높음' ? 'red-2' : impact === '보통' ? 'orange-2' : 'grey-2'
}

// ── 로드 ──────────────────────────────────────────────────────────────
async function load() {
  const id = reportId.value
  loading.value = true
  try {
    const result = await getWeeklyReport(id)
    if (reportId.value === id) report.value = result
  } catch (e) {
    if (reportId.value === id) {
      Notify.create({ type: 'negative', message: getErrorMessage(e, '로드 실패') })
      void router.back()
    }
  } finally {
    if (reportId.value === id) loading.value = false
  }
}

// 원본 이슈 변경 후에도 수기 내용과 편집 중인 입력은 유지한다.
async function doRefresh(silent = false) {
  if (!silent && currentUserId.value !== null) void loadFavoriteProjects()
  const request = ++refreshRequest
  const previous = report.value
  refreshing.value = true
  try {
    const updated = await getWeeklyReport(reportId.value, silent)
    if (request !== refreshRequest) return
    if (report.value === previous) report.value = updated
    syncError.value = ''
  } catch (e) {
    if (request !== refreshRequest) return
    syncError.value = '최신 업무를 불러오지 못했습니다. 새로고침으로 다시 시도해 주세요.'
    if (!silent) Notify.create({ type: 'negative', message: getErrorMessage(e, '새로고침 실패') })
  } finally {
    if (request === refreshRequest) refreshing.value = false
  }
}
useReportAutoRefresh(
  () => !!report.value && ['DRAFT', 'REVIEWING'].includes(report.value.status) && !loading.value && !refreshing.value,
  () => doRefresh(true),
)

// ── 상태 변경 ─────────────────────────────────────────────────────────
async function changeStatus(status: ReportStatus) {
  try {
    report.value = await changeWeeklyReportStatus(reportId.value, status)
    Notify.create({ type: 'positive', message: `상태가 '${STATUS_KO[status]}'로 변경되었습니다.` })
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '상태 변경 실패') })
  }
}

// ── 수기 항목 ─────────────────────────────────────────────────────────
function openAdd(section: ManualItemSection) {
  itemDialog.value = { open: true, section, item: null }
}

function openEdit(item: ManualItem) {
  itemDialog.value = { open: true, section: item.section, item }
}

function onItemSaved(updated: WeeklyReport) {
  report.value = updated
}

async function toggleInclude(item: ManualItem) {
  try {
    report.value = await updateManualItem(reportId.value, item.id, {
      include_in_report: !item.includeInReport,
    })
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '수정 실패') })
  }
}

async function removeItem(item: ManualItem) {
  try {
    report.value = await deleteManualItem(reportId.value, item.id)
    Notify.create({ type: 'positive', message: '삭제되었습니다.' })
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, '삭제 실패') })
  }
}

// ── 미리보기 / PDF 출력 ───────────────────────────────────────────────
function openPreview() {
  void router.push(`/pm/weekly-report/${reportId.value}/print?preview=true`)
}

function openPrint() {
  void router.push(`/pm/weekly-report/${reportId.value}/print`)
}

// ── Excel ──────────────────────────────────────────────────────────────
async function downloadExcel() {
  try {
    const res = await api.get(`/pm/weekly-reports/${reportId.value}/export`, { responseType: 'blob' })
    const url = URL.createObjectURL(res.data as Blob)
    const a = document.createElement('a')
    a.href = url; a.download = `주간보고_${reportId.value}.xlsx`
    document.body.appendChild(a); a.click()
    document.body.removeChild(a); URL.revokeObjectURL(url)
  } catch (e) {
    Notify.create({ type: 'negative', message: getErrorMessage(e, 'Excel 다운로드 실패') })
  }
}

watch(reportId, () => {
  ++refreshRequest
  refreshing.value = false
  syncError.value = ''
  report.value = null
  expandedProjects.value = {}
  createIssueOpen.value = false
  issueDialog.value = { open: false, issue: null }
  itemDialog.value.open = false
  void load()
}, { immediate: true })
</script>

<style scoped>
.auto-work-navigation {
  display: flex;
  align-items: center;
  gap: 16px;
  padding: 0 16px;
  border-bottom: 1px solid var(--bo-border);
}
.auto-work-navigation .auto-work-tabs { flex: 1 1 auto; min-width: 0; border-bottom: 0; }
.auto-work-tabs :deep(.q-tab) { min-height: 54px; }
.project-view-select { flex: 0 0 240px; margin-block: 8px; font-size: 13px; }
.project-view-select :deep(.q-field__control),
.project-view-select :deep(.q-field__native),
.project-view-select :deep(.q-field__marginal) { min-height: 36px; height: 36px; }
.project-view-select :deep(.q-field__native) { flex-wrap: nowrap; gap: 8px; padding-block: 0; }
.project-view-select :deep(.q-field__control::before) { border-color: var(--bo-border); }
.project-view-label { flex: 1; min-width: 0; color: var(--bo-secondary); }
.project-view-count { flex-shrink: 0; color: var(--bo-muted); font-size: 12px; font-variant-numeric: tabular-nums; }
.project-view-option { min-height: 42px; color: var(--bo-secondary); font-size: 13px; }
.project-view-option--selected { color: var(--bo-accent-ink); background: var(--bo-accent-soft); }
.project-view-option--selected .project-view-count,
.project-view-check { color: inherit; }
.project-view-check { width: 26px; padding-left: 8px; }
.project-view-message { color: var(--bo-secondary, #475467); text-align: center; }
@media (max-width: 767px) {
  .auto-work-navigation { flex-wrap: wrap; gap: 0; padding-inline: 12px; }
  .auto-work-navigation .auto-work-tabs { flex-basis: 100%; }
  .auto-work-tabs :deep(.q-tab) { min-height: 44px; padding-inline: 12px; }
  .project-view-select { flex-basis: 100%; margin-block: 0 10px; }
  .project-view-select :deep(.q-field__control),
  .project-view-select :deep(.q-field__native),
  .project-view-select :deep(.q-field__marginal) { min-height: 44px; height: 44px; }
  .project-view-option { min-height: 44px; }
}
.manual-item-row {
  border-top: 1px solid rgba(0,0,0,0.06);
}
.manual-item-row:hover {
  background: rgba(0,0,0,0.02);
}
.excluded-item {
  opacity: 0.45;
}
.issue-row:hover {
  background: #e8eaf6 !important;
}
.issue-row-title { display: flex; align-items: center; gap: 6px; min-width: 0; }
.issue-row-title > .ellipsis { min-width: 0; }
.issue-delay-badge { flex-shrink: 0; }
@media (max-width: 599px) {
  .issue-row-title { order: -1; flex: 0 0 calc(100% - 4px); }
}
</style>
