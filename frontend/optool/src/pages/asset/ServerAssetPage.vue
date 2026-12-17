<template>
  <q-page class="q-pa-md bo-page asset-page">
    <header class="asset-page-heading bo-page-heading justify-between">
      <div>
        <h1 class="bo-page-title">자산 관리</h1>
        <p class="bo-page-description">등록된 자산과 운영 이력을 확인합니다.</p>
      </div>
      <div v-if="category !== '랙'" class="asset-toolbar bo-page-actions">
        <q-btn
          v-if="trashView" flat dense no-caps color="primary"
          icon="arrow_back" label="자산 목록"
          @click="trashView = false"
        >
          <q-tooltip>휴지통을 닫고 자산 목록으로 돌아갑니다.</q-tooltip>
        </q-btn>
        <q-separator v-if="trashView" vertical inset />
        <div v-if="trashView" class="text-weight-medium">{{ category || '전체' }} 자산 휴지통</div>

        <template v-if="!trashView">
          <!-- Import 결과 알림 (있을 때만) -->
          <q-btn
            v-if="importFailedRows.filter(r => !r.retrySuccess).length > 0"
            flat dense no-caps icon="error_outline" color="negative"
            :label="`실패 ${importFailedRows.filter(r => !r.retrySuccess).length}`"
            @click="importResultTab = 'failed'; importFailDialog = true"
          />
          <q-btn
            v-if="importSkippedRows.length > 0"
            flat dense no-caps icon="skip_next" color="warning"
            :label="`건너뜀 ${importSkippedRows.length}`"
            @click="importResultTab = 'skipped'; importFailDialog = true"
          />
          <q-btn
            v-if="duplicateSkippedRows.filter(r => !r.separateSaved).length > 0"
            flat dense no-caps icon="add_circle_outline" color="teal"
            :label="`별도저장 ${duplicateSkippedRows.filter(r => !r.separateSaved).length}`"
            @click="importResultTab = 'separate'; importFailDialog = true"
          />

          <!-- 더보기: 유틸리티 모음 -->
          <q-btn outline no-caps icon="more_horiz" label="더보기" class="asset-more-button">
            <q-menu anchor="bottom right" self="top right">
              <q-list style="min-width: 200px">
                <q-item clickable v-close-popup @click="openColVisDialog">
                  <q-item-section avatar><q-icon name="view_column" /></q-item-section>
                  <q-item-section>컬럼 상세보기</q-item-section>
                </q-item>
                <q-separator />
                <q-item clickable v-close-popup @click="templateChoiceDialog = true">
                  <q-item-section avatar><q-icon name="file_download" /></q-item-section>
                  <q-item-section>템플릿 다운로드</q-item-section>
                </q-item>
                <q-item clickable v-close-popup @click="triggerImport">
                  <q-item-section avatar><q-icon name="upload_file" /></q-item-section>
                  <q-item-section>엑셀 가져오기</q-item-section>
                </q-item>
                <q-item v-if="inspectionAuth.me?.isAdmin" clickable v-close-popup @click="openImportHistory()">
                  <q-item-section avatar><q-icon name="history" /></q-item-section>
                  <q-item-section>자산 등록 이력 및 롤백</q-item-section>
                </q-item>
                <q-item clickable v-close-popup :disable="exportLoading" @click="doExport">
                  <q-item-section avatar>
                    <q-spinner v-if="exportLoading" size="20px" />
                    <q-icon v-else name="download" />
                  </q-item-section>
                  <q-item-section>엑셀 다운로드</q-item-section>
                </q-item>
                <q-separator />
                <q-item clickable v-close-popup @click="trashView = true">
                  <q-item-section avatar><q-icon name="delete_outline" /></q-item-section>
                  <q-item-section>휴지통 (삭제된 자산)</q-item-section>
                  <q-item-section side><q-badge v-if="deletedCount" color="grey-6">{{ deletedCount }}</q-badge></q-item-section>
                </q-item>
              </q-list>
            </q-menu>
          </q-btn>

          <input ref="importFileInput" type="file" accept=".xlsx,.xls" style="display:none" @change="onImportFile" />

          <q-btn
            color="primary" unelevated no-caps
            icon="add"
            :label="category ? `${category} 등록` : '자산 등록'"
            @click="category ? openCreate() : (assetTypeDialog = true)"
          />
        </template>
      </div>
    </header>
    <!-- 카테고리 탭 (항상 표시, 랙 포함) -->
    <q-tabs
      :model-value="category || '전체'"
      dense no-caps align="left"
      active-color="primary" indicator-color="primary"
      class="asset-cat-tabs q-mb-md"
      @update:model-value="v => selectCategoryTab(String(v))"
    >
      <q-tab v-for="c in assetCategoryTabs" :key="c" :name="c" :label="c" />
    </q-tabs>

    <!-- 랙 카테고리는 전용 배치 관리 화면으로 분기 -->
    <RackManagementPage v-if="category === '랙'" />

    <template v-else>
    <!-- 상태 요약 (일반 뷰: 클릭 시 필터) -->
    <div v-if="!trashView" class="asset-summary row items-center q-gutter-xs q-mb-md">
      <q-chip
        dense clickable
        class="asset-status-chip" :class="{ 'asset-status-all': !includedStatusFilters.length && !excludedStatusFilters.length }"
        color="grey-2" text-color="grey-8"
        :aria-pressed="!includedStatusFilters.length && !excludedStatusFilters.length"
        @click="clearStatusFilters"
      >전체 <strong>{{ visibleTotal }}</strong></q-chip>
      <q-chip
        v-for="s in ['운영', '점검', '미사용', '폐기예정', '폐기']" :key="s"
        dense clickable
        :class="['asset-status-chip', { 'asset-status-chip--unused': s === '미사용' }]"
        :icon="excludedStatusFilters.includes(s) ? 'remove_circle_outline' : undefined"
        :color="includedStatusFilters.includes(s) ? statusColor(s) : excludedStatusFilters.includes(s) ? 'red-1' : 'grey-2'"
        :text-color="includedStatusFilters.includes(s) ? 'white' : excludedStatusFilters.includes(s) ? 'red-9' : 'grey-8'"
        :aria-pressed="includedStatusFilters.includes(s) || excludedStatusFilters.includes(s)"
        @click="toggleStatusFilter(s)"
      >{{ s }} <strong>{{ statusSummary[s] }}</strong>{{ excludedStatusFilters.includes(s) ? ' 제외' : '' }}</q-chip>
      <q-space />
      <q-chip
        v-if="deletedCount" dense clickable icon="delete_outline"
        class="asset-trash-chip"
        color="grey-3" text-color="grey-8"
        @click="trashView = true"
      >휴지통 {{ deletedCount }}</q-chip>
    </div>

    <q-banner v-if="selectedActiveServerCount" rounded class="q-mb-md bg-blue-1 text-blue-9">
      <template #avatar><q-icon name="swap_horiz" color="primary" /></template>
      서버 자산 {{ selectedActiveServerCount }}건을 선택했습니다. 선택한 서버의 담당자를 한 번에 이관할 수 있습니다.
      <template #action>
        <q-btn dense unelevated color="primary" label="담당자 일괄 이관" icon="swap_horiz" @click="openBulkTransferDialog" />
        <q-btn flat dense color="grey-7" label="선택 해제" @click="clearAssetSelection" />
      </template>
    </q-banner>

    <!-- 휴지통 안내 + 일괄 작업 바 -->
    <q-banner v-if="trashView" rounded class="trash-guide q-mb-md">
      <template #avatar><q-icon name="delete_outline" color="blue-grey-7" /></template>
      <div class="text-weight-medium">휴지통 · 삭제된 자산 {{ deletedCount }}건</div>
      <div class="text-caption text-grey-7">
        복원하거나 영구 삭제할 수 있습니다. 영구 삭제한 데이터는 복구할 수 없습니다.
      </div>
      <template #action>
        <template v-if="selectedIds.size > 0">
          <q-btn dense unelevated no-caps color="positive" icon="restore"
            :label="`복원 (${selectedIds.size})`" :loading="bulkRestoring" @click="confirmBulkRestore" />
          <q-btn dense unelevated no-caps color="negative" icon="delete_forever" class="q-ml-sm"
            :label="`영구삭제 (${selectedIds.size})`" :loading="bulkPurging" @click="confirmBulkPurge" />
        </template>
        <span v-else class="text-caption text-grey-6">행을 선택하거나 각 행의 복원/영구삭제 버튼을 사용하세요.</span>
      </template>
    </q-banner>

    <q-card flat bordered class="asset-results">
      <!-- Filters -->
      <q-card-section class="asset-filter-bar row items-center q-gutter-sm">
        <q-select
          v-model="filterCol"
          :options="filterColOptions"
          option-value="key"
          option-label="label"
          emit-value
          map-options
          dense
          outlined
          clearable
          :display-value="filterCol ? (filterColOptions.find(o => o.key === filterCol)?.label ?? filterCol) : '전체 검색'"
          style="min-width: 140px;"
          @update:model-value="filter = ''"
        />
        <!-- 선택된 컬럼에 고유값이 있으면 드롭다운, 없으면 텍스트 입력 -->
        <q-select
          v-if="filterColUniqueValues.length"
          v-model="filter"
          :options="_filterColFiltered.length || filter ? _filterColFiltered : filterColUniqueValues"
          dense
          outlined
          clearable
          use-input
          input-debounce="0"
          placeholder="값 선택 또는 입력"
          class="col"
          @filter="filterColSearch"
        />
        <q-input
          v-else
          v-model="filter"
          dense
          outlined
          clearable
          debounce="200"
          placeholder="검색어 입력" aria-label="자산 검색"
          class="col"
          @clear="filter = ''"
        />
        <q-btn
          v-if="!trashView"
          flat dense no-caps icon="tune" label="상세 필터"
          class="asset-filter-button"
          :class="{ 'asset-filter-button--active': advancedFilterOpen }"
          :color="advancedFilterOpen ? 'indigo-7' : 'grey-7'"
          @click="advancedFilterOpen = !advancedFilterOpen"
        >
          <q-badge
            v-if="advancedFilterCount"
            color="indigo-7" :label="advancedFilterCount" rounded
            class="advanced-filter-count q-ml-xs"
          />
        </q-btn>
      </q-card-section>

      <!-- 상세 필터 -->
      <q-slide-transition>
        <q-card-section v-show="advancedFilterOpen && !trashView" class="asset-advanced-filter q-pt-none">
          <q-separator class="q-mb-md" />
          <div class="asset-advanced-filter__header row items-center q-mb-sm">
            <div>
              <div class="text-subtitle2 text-grey-9">상세 필터</div>
              <div class="text-caption text-grey-6">각 항목에서 복수 선택할 수 있으며, 선택한 조건을 조합해 결과를 좁힐 수 있습니다.</div>
            </div>
            <q-space />
            <q-btn
              v-if="advancedFilterCount"
              flat dense no-caps icon="restart_alt" label="상세 필터 초기화" color="grey-7"
              @click="clearAdvancedFilters"
            />
          </div>
          <div class="row q-col-gutter-md q-row-gutter-md">
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.locations" :options="locationFilterOptions"
                :display-value="filterSelectionDisplay(advancedFilters.locations)"
                label="위치" outlined dense clearable multiple bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="place" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.departments" :options="departmentFilterOptions"
                :display-value="filterSelectionDisplay(advancedFilters.departments)"
                label="소속부서/사업" outlined dense clearable multiple bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="business" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.manufacturers" :options="manufacturerFilterOptions"
                :display-value="filterSelectionDisplay(advancedFilters.manufacturers)"
                label="제조사" outlined dense clearable multiple bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="precision_manufacturing" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.operatingSystems" :options="operatingSystemFilterOptions"
                :display-value="filterSelectionDisplay(advancedFilters.operatingSystems)"
                :label="assetProductLabel(category)"
                outlined dense clearable multiple bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="memory" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.managers" :options="managerFilterOptions"
                :display-value="filterSelectionDisplay(advancedFilters.managers)"
                label="담당자" outlined dense clearable multiple bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="person" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.tags" :options="tagFilterOptions"
                :display-value="filterSelectionDisplay(advancedFilters.tags)"
                label="태그" outlined dense clearable multiple bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="sell" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-6 col-md-4">
              <q-select
                v-model="advancedFilters.eosStatuses" :options="EOS_FILTER_OPTIONS"
                :display-value="filterSelectionDisplay(advancedFilters.eosStatuses?.map(eosFilterLabel) ?? [])"
                label="EoS(서비스 종료) 여부" outlined dense clearable multiple emit-value map-options bg-color="white"
                class="advanced-filter-field"
              >
                <template #prepend><q-icon name="event_busy" size="17px" color="grey-5" /></template>
              </q-select>
            </div>
            <div class="col-12 col-sm-12 col-md-4">
              <div class="row q-col-gutter-sm">
                <div class="col-12 col-sm-6">
                  <q-input
                    v-model="advancedFilters.acquiredFrom" type="date"
                    label="도입일자 시작" outlined dense clearable bg-color="white"
                    class="advanced-filter-field"
                  >
                    <template #prepend><q-icon name="date_range" size="17px" color="grey-5" /></template>
                  </q-input>
                </div>
                <div class="col-12 col-sm-6">
                  <q-input
                    v-model="advancedFilters.acquiredTo" type="date"
                    label="도입일자 종료" outlined dense clearable bg-color="white"
                    class="advanced-filter-field"
                  >
                    <template #prepend><q-icon name="date_range" size="17px" color="grey-5" /></template>
                  </q-input>
                </div>
              </div>
              <div v-if="advancedDateInvalid" class="text-negative text-caption q-mt-xs">
                시작일이 종료일보다 늦습니다.
              </div>
            </div>
          </div>
        </q-card-section>
      </q-slide-transition>

      <!-- 적용된 필터 태그 -->
      <q-card-section v-if="hasActiveFilters" class="q-pt-none q-pb-sm row items-center q-gutter-xs">
        <span class="text-caption text-grey-6 q-mr-xs">적용 필터</span>
        <q-chip v-if="filter" dense removable color="blue-grey-1" text-color="blue-grey-9" @remove="filter = ''">
          검색: {{ filter }}
        </q-chip>
        <q-chip
          v-for="status in includedStatusFilters" :key="`included-${status}`"
          dense removable :color="statusColor(status)" text-color="white"
          @remove="removeStatusFilter(status, 'included')"
        >
          상태: {{ status }}
        </q-chip>
        <q-chip
          v-for="status in excludedStatusFilters" :key="`excluded-${status}`"
          dense removable color="red-1" text-color="red-9"
          @remove="removeStatusFilter(status, 'excluded')"
        >
          상태 제외: {{ status }}
        </q-chip>
        <q-chip
          v-for="chip in advancedFilterChips" :key="chip.key"
          dense removable color="indigo-1" text-color="indigo-9"
          @remove="clearAdvancedFilter(chip.key)"
        >
          {{ chip.label }}: {{ chip.value }}
        </q-chip>
        <q-space />
        <q-btn flat dense no-caps size="sm" color="grey-7" label="전체 초기화" @click="clearAllFilters" />
      </q-card-section>

      <q-separator />

      <!-- Table -->
      <q-card-section class="q-pa-none">
        <q-table
          :rows="filteredRows"
          :columns="columns"
          row-key="id"
          :loading="loading"
          :pagination="pagination"
          @update:pagination="onPagination"
          @row-click="onAssetRowClick"
          flat
          bordered
          rows-per-page-label="페이지당 자산"
          class="sticky-header-table asset-clickable-table"
          style="max-height: calc(100vh - 200px)"
        >
          <!-- Custom header with sort + checkboxes -->
          <template #header="props">
            <q-tr :props="props">
              <th
                v-for="(col, idx) in props.cols"
                :key="idx"
                :class="[
                  'text-' + (col.align ?? 'left'),
                  'q-table__th',
                  { 'cursor-pointer select-none': col.name !== 'actions' && col.name !== 'select' },
                  { 'sticky-actions-col': col.name === 'actions' },
                  { 'bulk-select-col': col.name === 'select' },
                ]"
                :style="col.headerStyle"
                @click="col.name !== 'actions' && col.name !== 'select' && toggleSort(col)"
              >
                <div class="row items-center no-wrap q-gutter-xs">
                  <q-checkbox
                    v-if="col.name === 'select'"
                    :model-value="bulkSelectState"
                    dense
                    :color="trashView ? 'negative' : 'primary'"
                    @update:model-value="toggleAllDeleted"
                    @click.stop
                  >
                    <q-tooltip>{{ trashView ? '현재 목록의 삭제된 자산 전체 선택' : '현재 목록의 서버 자산 전체 선택' }}</q-tooltip>
                  </q-checkbox>
                  <span v-else>{{ col.label }}</span>
                  <q-icon
                    v-if="col.name !== 'actions' && col.name !== 'select' && tableSortKey === getSortKey(col)"
                    :name="tableSortDesc ? 'arrow_downward' : 'arrow_upward'"
                    size="xs"
                    color="primary"
                  />
                  <q-icon
                    v-else-if="col.name !== 'actions' && col.name !== 'select'"
                    name="unfold_more"
                    size="xs"
                    color="grey-4"
                  />
                  <q-checkbox
                    v-if="col.name !== 'actions' && col.name !== 'assetType' && col.name !== 'select'"
                    :model-value="true"
                    dense
                    size="xs"
                    color="grey-6"
                    class="col-hide-checkbox"
                    @update:model-value="removeCol(col)"
                    @click.stop
                  />
                </div>
              </th>
            </q-tr>
          </template>
          <!-- 일괄 선택 체크박스: 휴지통에서는 삭제 자산, 일반 목록에서는 서버 자산 -->
          <template #body-cell-select="props">
            <q-td :props="props" class="bulk-select-col">
              <q-checkbox v-if="trashView ? props.row.isDeleted : isServerAssetRow(props.row) && !props.row.isDeleted"
                :model-value="selectedIds.has(props.row.id)"
                dense
                :color="trashView ? 'negative' : 'primary'"
                @update:model-value="toggleRowSelected(props.row.id)"
                @click.stop
              />
            </q-td>
          </template>

          <!-- Asset Type (전체 탭) -->
          <template #body-cell-assetType="props">
            <q-td :props="props" :class="{ 'cell-deleted': props.row.isDeleted }">
              <q-badge outline :color="assetTypeColor(props.row)">
                {{ (props.row.fields?.['자산유형']) || '서버' }}
              </q-badge>
            </q-td>
          </template>

          <!-- IP -->
          <template #body-cell-ip="props">
            <q-td :props="props" :class="{ 'cell-deleted': props.row.isDeleted }">
              <span class="text-mono">{{ props.row.ip }}</span>
            </q-td>
          </template>

          <!-- NAME -->
          <template #body-cell-name="props">
            <q-td :props="props" :class="{ 'cell-deleted': props.row.isDeleted }">
              <span role="button" tabindex="0" :aria-label="`${props.row.name} 상세 열기`"
                @click.stop="openDetailView(props.row)"
                @keydown.enter.prevent="openDetailView(props.row)"
                @keydown.space.prevent="openDetailView(props.row)">{{ props.row.fields?.['자산유형'] === '스토리지' ? storageFormIdentity(props.row).__name__ || '-' : props.row.name }}</span>
            </q-td>
          </template>

          <!-- Dynamic fields -->
          <template #body-cell-field="props">
            <q-td :props="props" :class="{ 'cell-deleted': props.row.isDeleted }">
              <!-- EOS action badge -->
              <template v-if="isVmware(props.row.fields) && (colKey(props.col) === EOL_STATUS_KEY || colKey(props.col) === EOL_DATE_KEY)">
                <q-badge v-if="colKey(props.col) === EOL_STATUS_KEY" :color="vmwareGuidanceState(props.row.fields).color" outline>
                  {{ vmwareGuidanceState(props.row.fields).label }}
                </q-badge>
                <span v-else>{{ vmwareGuidance(props.row.fields) }}</span>
                <LifecycleGuidanceNote v-if="colKey(props.col) === EOL_STATUS_KEY" />
              </template>
              <template v-else-if="colKey(props.col) === EOS_STATUS_KEY">
                <template v-if="props.row.fields?.['운영체제']">
                  <q-badge :color="getField(props.row, EOS_STATUS_KEY) ? eosStatusColor(getField(props.row, EOS_STATUS_KEY)) : 'grey'" outline>
                    {{ getField(props.row, EOS_STATUS_KEY) ? eosStatusLabel(getField(props.row, EOS_STATUS_KEY)) : '확인 불가' }}
                  </q-badge>
                </template>
                <q-badge v-else color="grey" outline>확인 불가</q-badge>
                <LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(props.row.fields, 'eos')" />
              </template>

              <!-- EOL status badge -->
              <template v-else-if="colKey(props.col) === EOL_STATUS_KEY">
                <template v-if="props.row.fields?.['운영체제']">
                  <q-badge :color="getField(props.row, EOL_STATUS_KEY) ? eolStatusColor(getField(props.row, EOL_STATUS_KEY)) : 'grey'" outline>
                    {{ getField(props.row, EOL_STATUS_KEY) ? eolStatusLabel(getField(props.row, EOL_STATUS_KEY)) : '확인 불가' }}
                  </q-badge>
                </template>
                <q-badge v-else color="grey" outline>확인 불가</q-badge>
                <LifecycleReferenceButton label="EoL" :entry="assetLifecycleEvidence(props.row.fields, 'eol')" />
              </template>

              <!-- EOS date + soon warning -->
              <template v-else-if="colKey(props.col) === EOS_DATE_KEY">
                <span>{{ getField(props.row, EOS_DATE_KEY) || '확인 불가' }}</span>
                <q-icon
                  v-if="isDateSoon(getField(props.row, EOS_DATE_KEY), eosSoonDays)"
                  name="warning"
                  class="q-ml-xs text-warning"
                />
              </template>

              <!-- 상태: 색상 배지 -->
              <template v-else-if="colKey(props.col) === '상태'">
                <q-badge v-if="getField(props.row, '상태')" :color="statusColor(getField(props.row, '상태') as string)">
                  {{ getField(props.row, '상태') }}
                </q-badge>
                <span v-else>-</span>
              </template>

              <!-- 운영체제: OS + version 함께 표시 -->
              <template v-else-if="colKey(props.col) === '운영체제'">
                <span>{{ displayValue(getField(props.row, '운영체제')) }}</span>
                <span v-if="getField(props.row, 'version')" class="text-grey-6 q-ml-xs" style="font-size: 0.85em;">
                  {{ displayValue(getField(props.row, 'version')) }}
                </span>
              </template>

              <!-- 태그 -->
              <template v-else-if="colKey(props.col) === TAGS_KEY">
                <q-chip
                  v-for="tag in (getField(props.row, TAGS_KEY) as string[] ?? []).slice(0, 2)"
                  :key="tag"
                  square dense color="primary" text-color="white" class="q-mr-xs"
                >#{{ tag }}</q-chip>
                <q-chip
                  v-if="((getField(props.row, TAGS_KEY) as string[]) ?? []).length > 2"
                  square dense color="grey-5" text-color="white" class="cursor-pointer q-mr-xs"
                >
                  +{{ ((getField(props.row, TAGS_KEY) as string[]) ?? []).length - 2 }}개 더
                  <q-popup-proxy>
                    <q-card flat bordered class="q-pa-sm" style="max-width: 300px">
                      <div class="row q-gutter-xs">
                        <q-chip
                          v-for="tag in (getField(props.row, TAGS_KEY) as string[] ?? [])"
                          :key="tag"
                          square dense color="primary" text-color="white"
                        >#{{ tag }}</q-chip>
                      </div>
                    </q-card>
                  </q-popup-proxy>
                </q-chip>
              </template>

              <template v-else-if="props.row.fields?.['자산유형'] === '스토리지' && ['총물리용량', '사용가능용량', '디스크개별용량'].includes(colKey(props.col))">
                <span>{{ storageCapacityText({ [colKey(props.col)]: detailEditValue(getField(props.row, colKey(props.col))), [colKey(props.col) + '단위']: detailEditValue(getField(props.row, colKey(props.col) + '단위')) }, colKey(props.col)) }}</span>
              </template>
              <template v-else-if="props.row.fields?.['자산유형'] === '소프트웨어' && colKey(props.col) === '구분'">
                <span>{{ softwareCategoryLabel(displayValue(getField(props.row, '구분'))) }}</span>
              </template>
              <!-- Normal dynamic field -->
              <template v-else>
                <span>{{ formatCell(props.col, props.value) }}</span>
              </template>
            </q-td>
          </template>

          <!-- Actions -->
          <template #body-cell-actions="props">
            <q-td :props="props" :class="{ 'cell-deleted-actions': props.row.isDeleted, 'sticky-actions-col': true }" style="padding: 4px 8px; white-space: nowrap">
              <div class="row items-center no-wrap q-gutter-xs">
                <template v-if="props.row.isDeleted">
                  <q-btn
                    dense
                    outline
                    size="12px"
                    icon="restore"
                    color="positive"
                    label="복원"
                    @click.stop="doRestore(props.row)"
                  />
                  <q-btn
                    dense
                    outline
                    size="12px"
                    icon="delete_forever"
                    color="negative"
                    label="영구삭제"
                    @click.stop="confirmPurge(props.row)"
                  />
                </template>
              </div>
            </q-td>
          </template>

          <template #no-data>
            <div class="full-width row flex-center q-pa-lg text-grey-6">
              표시할 데이터가 없습니다.
            </div>
          </template>
        </q-table>
      </q-card-section>
    </q-card>

    <!-- Create dialog -->
    <q-dialog v-model="templateChoiceDialog">
      <q-card style="width: 460px; max-width: 90vw">
        <q-card-section class="row items-center">
          <div class="text-h6">템플릿 다운로드</div>
          <q-space />
          <q-btn flat round dense icon="close" v-close-popup aria-label="닫기" />
        </q-card-section>
        <q-separator />
        <q-list separator>
          <q-item clickable v-close-popup @click="downloadTemplate">
            <q-item-section avatar><q-icon name="table_view" color="primary" /></q-item-section>
            <q-item-section>
              <q-item-label>전체 자산</q-item-label>
              <q-item-label caption>자산 기본 정보용 · 이 화면의 엑셀 가져오기로 등록</q-item-label>
            </q-item-section>
            <q-item-section side><q-icon name="download" /></q-item-section>
          </q-item>
          <q-item clickable v-close-popup @click="downloadHardwareTemplate">
            <q-item-section avatar><q-icon name="memory" color="primary" /></q-item-section>
            <q-item-section>
              <q-item-label>서버 자산 하드웨어 정보</q-item-label>
              <q-item-label caption>CPU·메모리·디스크 등 · 전용 일괄 등록 스크립트로 적용</q-item-label>
            </q-item-section>
            <q-item-section side><q-icon name="download" /></q-item-section>
          </q-item>
        </q-list>
      </q-card>
    </q-dialog>

    <q-dialog v-model="createDialog" :persistent="actingType === 'create'" @hide="createOverrideCategory = ''">
      <AssetCategoryFormDialog category="소프트웨어" v-if="activeCreateCategory === '소프트웨어'" v-model="softwareCreateValues" v-model:model-tags="createTags"
        :saving="actingType === 'create'" @submit="doCreate" @cancel="createDialog = false" />
      <AssetCategoryFormDialog category="스토리지" v-else-if="activeCreateCategory === '스토리지'" v-model="storageCreateValues" v-model:model-tags="createTags"
        :saving="actingType === 'create'" @submit="doCreate" @cancel="createDialog = false" />
      <q-card v-else class="server-form-card">
        <!-- 상단: 호스트명 & IP 강조 필드 -->
        <q-card-section class="q-pb-sm">
          <div class="top-field-row">
            <span class="top-field-label">{{ activeCreateCategory === '소프트웨어' ? '관리명' : '호스트명' }}<span class="req-star">*</span>:</span>
            <q-input v-model="createName" borderless dense class="top-field-input" :placeholder="activeCreateCategory === '소프트웨어' ? '예: 운영 관리 소프트웨어' : 'hostname'" />
          </div>
          <div class="top-field-row q-mt-sm">
            <span class="top-field-label">IP<span v-if="activeCreateCategory !== '소프트웨어'" class="req-star">*</span>:</span>
            <div class="col">
              <q-input v-model="createIp" borderless dense class="top-field-input" placeholder="192.168.0.1" @blur="checkDuplicateIp" />
              <div v-if="createIpError" class="text-negative text-caption q-mt-xs">{{ createIpError }}</div>
            </div>
          </div>
        </q-card-section>

        <!-- 기본 정보 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">기본 정보</span>
          </div>
          <div class="section-divider" />
        </q-card-section>

        <!-- 기본 정보 그리드 -->
        <q-card-section class="q-py-md">
          <div class="row q-col-gutter-x-lg q-col-gutter-y-md">
            <div class="col-6 form-field">
              <div class="field-label">자산명 <span class="req-star">*</span></div>
              <q-input v-model="createFields['서버명']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">{{ activeCreateCategory === '스토리지' ? '스토리지 유형' : '구분' }} <span class="req-star">*</span></div>
              <q-select v-if="(activeCreateCategory) === '스토리지'" v-model="createFields['구분']" :options="STORAGE_TYPES" use-input new-value-mode="add-unique" borderless dense class="field-input" aria-label="스토리지 유형" />
              <q-input v-else v-model="createFields['구분']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">상태</div>
              <q-select v-model="createFields['상태']" :options="STATUS_OPTIONS" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">자산번호 <span class="req-star">*</span></div>
              <q-input v-model="createFields['자산번호']" borderless dense class="field-input" />
            </div>
            <div v-if="(activeCreateCategory) !== '소프트웨어'" class="col-6 form-field">
              <div class="field-label">RackNo.</div>
              <q-input v-model="createFields['rack_no']" borderless dense readonly class="field-input" placeholder="랙 배치 시 자동" />
            </div>
            <div v-if="(activeCreateCategory) !== '소프트웨어'" class="col-6 form-field">
              <div class="field-label">Rack Unit No.</div>
              <q-input v-model="createFields['rack_unit_no']" borderless dense readonly class="field-input" placeholder="랙 배치 시 자동" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">자산관리번호</div>
              <q-input v-model="createFields['자산관리번호']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">SN</div>
              <q-input v-model="createFields['SN']" borderless dense class="field-input" />
            </div>
            <div v-if="(activeCreateCategory) !== '소프트웨어'" class="col-6 form-field">
              <div class="field-label">위치 <span v-if="!isCreateLocationLocked" class="req-star">*</span></div>
              <q-input
                v-if="isCreateLocationLocked"
                :model-value="createFields['위치']"
                borderless dense readonly class="field-input" placeholder="랙 배치로 관리"
              />
              <template v-else>
                <q-select
                  v-model="createLocationSelect"
                  :options="activeCreateCategory === 'DBMS' ? DBMS_LOCATION_OPTIONS : LOCATION_OPTIONS"
                  borderless dense clearable class="field-input"
                  @update:model-value="val => { if (val && val !== '기타') createFields['위치'] = val; else createFields['위치'] = '' }"
                />
                <q-input
                  v-if="createLocationSelect === '기타'"
                  v-model="createFields['위치']"
                  borderless dense placeholder="위치 직접 입력" class="field-input q-mt-xs"
                />
              </template>
            </div>
            <div class="col-6 form-field">
              <div class="field-label">설명 <span class="req-star">*</span></div>
              <q-input v-model="createFields['설명']" borderless dense class="field-input" />
            </div>
          </div>
        </q-card-section>

        <!-- 운영체제 / 기종 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">{{ assetProductLabel(activeCreateCategory) }}</span>
          </div>
          <div class="section-divider" />
          <!-- DBMS: DB 종류 + 시리즈 + 패치버전 -->
          <template v-if="activeCreateCategory === 'DBMS'">
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-4 form-field">
                <div class="field-label">DB 종류 <span class="req-star">*</span></div>
                <q-select
                  v-model="createFields['운영체제']"
                  :options="Object.keys(DBMS_TREE)"
                  borderless dense clearable class="field-input"
                  @update:model-value="() => { createDbSeries = ''; createFields['version'] = '' }"
                />
              </div>
              <div class="col-4 form-field">
                <div class="field-label">시리즈 <span class="req-star">*</span></div>
                <q-select
                  v-if="createFields['운영체제']"
                  v-model="createDbSeries"
                  :options="Object.keys(DBMS_TREE[createFields['운영체제']] ?? {})"
                  borderless dense clearable class="field-input"
                  @update:model-value="(val) => { const p = DBMS_TREE[createFields['운영체제'] ?? '']?.[val ?? ''] ?? []; createFields['version'] = p.length ? '' : (val ?? '') }"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
              <div class="col-4 form-field">
                <div class="field-label">버전</div>
                <q-select
                  v-if="createDbSeries && (DBMS_TREE[createFields['운영체제'] ?? '']?.[createDbSeries] ?? []).length"
                  v-model="createFields['version']"
                  :options="DBMS_TREE[createFields['운영체제'] ?? '']?.[createDbSeries] ?? []"
                  borderless dense clearable class="field-input"
                />
                <div v-else-if="createDbSeries" class="field-input field-disabled">-</div>
                <div v-else class="field-input field-disabled">-</div>
              </div>
            </div>
            <div v-if="createEosStatusText" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(createEosStatus)">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(createFields, 'eos')" /></span><strong>{{ createEosStatusText }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">{{ lifecycleDateLabel(createEosStatus) }}</span><strong>{{ createEosDateText }}</strong></span>
            </div>
          </template>
          <!-- 정보보호시스템: 기종 + 수량 -->
          <template v-else-if="activeCreateCategory === '정보보호시스템'">
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-6 form-field">
                <div class="field-label">기종 <span class="req-star">*</span></div>
                <q-input v-model="createFields['운영체제']" borderless dense class="field-input" placeholder="기종 입력" />
              </div>
              <div class="col-6 form-field">
                <div class="field-label">수량</div>
                <q-input v-model="createFields['수량']" borderless dense class="field-input" type="number" placeholder="0" />
              </div>
            </div>
            <div v-if="createEosStatusText" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(createEosStatus)">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(createFields, 'eos')" /></span><strong>{{ createEosStatusText }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">종료 일자</span><strong>{{ createEosDateText }}</strong></span>
            </div>
          </template>
          <template v-else-if="isExtendedAssetCategory(activeCreateCategory)">
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-8 form-field">
                <div class="field-label">{{ assetProductLabel(activeCreateCategory) }} <span class="req-star">*</span></div>
                <q-input v-model="createFields['운영체제']" borderless dense class="field-input"
                  :placeholder="activeCreateCategory === '스토리지' ? '스토리지 기종 입력' : '소프트웨어 제품명 입력'" />
              </div>
              <div class="col-4 form-field">
                <div class="field-label">{{ activeCreateCategory === '스토리지' ? '펌웨어 버전' : '버전' }}</div>
                <q-input v-model="createFields['version']" borderless dense class="field-input" />
              </div>
            </div>
            <div v-if="createEosStatusText" class="eos-banner q-mt-sm" :class="eosBannerClass(createEosStatus)">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(createFields, 'eos')" /></span><strong>{{ createEosStatusText }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">종료 일자</span><strong>{{ createEosDateText }}</strong></span>
            </div>
          </template>
          <!-- 네트워크: 자유 입력 -->
          <template v-else-if="activeCreateCategory === '네트워크'">
            <div class="row q-col-gutter-x-md q-mt-xs">
              <div class="col-12 form-field">
                <div class="field-label">기종 <span class="req-star">*</span></div>
                <q-input v-model="createFields['운영체제']" borderless dense class="field-input" placeholder="예: Cisco Nexus C93180YC-EX" />
              </div>
            </div>
            <!-- 자동 감지된 경우 -->
            <div v-if="createEosStatusText" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(createEosStatus)">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(createFields, 'eos')" /></span><strong>{{ createEosStatusText }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">종료 일자</span><strong>{{ createEosDateText }}</strong></span>
            </div>
          </template>
          <!-- 일반: 캐스케이드 드롭다운 -->
          <template v-else>
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-3 form-field">
                <div class="field-label">OS 계열 <span class="req-star">*</span></div>
                <q-select
                  v-model="createOsFamily"
                  :options="Object.keys(OS_TREE)"
                  borderless dense clearable class="field-input"
                  @update:model-value="val => { createFields['운영체제'] = val === '기타' ? '기타' : ''; createOsMajor = ''; createFields['version'] = '' }"
                />
              </div>
              <div class="col-3 form-field">
                <div class="field-label">배포판</div>
                <div v-if="createOsFamily === '기타'" class="field-input field-disabled">기타</div>
                <q-select
                  v-else
                  v-model="createFields['운영체제']"
                  :options="osDistOptions(createOsFamily)"
                  borderless dense clearable class="field-input"
                  :disable="!createOsFamily"
                  @update:model-value="() => { createOsMajor = ''; createFields['version'] = '' }"
                />
              </div>
              <div class="col-3 form-field">
                <div class="field-label">메이저 버전</div>
                <q-select
                  v-if="createFields['운영체제'] && createOsFamily !== '기타'"
                  v-model="createOsMajor"
                  :options="osMajorOptions(createFields['운영체제'] ?? '')"
                  borderless dense clearable class="field-input"
                  @update:model-value="val => {
                    createFields['version'] = val ?? ''
                  }"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
              <div class="col-3 form-field">
                <div class="field-label">마이너 버전</div>
                <q-select
                  v-if="createOsMajor && osMinorOptions(createFields['운영체제'] ?? '', createOsMajor).length"
                  :model-value="osMinorOptions(createFields['운영체제'] ?? '', createOsMajor).includes(createFields['version'] ?? '') ? createFields['version'] : null"
                  :options="osMinorOptions(createFields['운영체제'] ?? '', createOsMajor)"
                  borderless dense clearable class="field-input"
                  @update:model-value="val => { createFields['version'] = val ?? createOsMajor }"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
            </div>
            <!-- EoS 자동 표시 -->
            <div v-if="createEosStatusText" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(createEosStatus)">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(createFields, 'eos')" /></span><strong>{{ createEosStatusText }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">{{ lifecycleDateLabel(createEosStatus) }}</span><strong>{{ createEosDateText }}</strong></span>
            </div>
          </template>
          <CiscoSoftwareLifecycle :fields="createFields" editable @change="(key, value) => createFields[key] = value" />
          <div v-if="isVmware(createFields) ? secondaryLifecycle(createFields).date : createFields[EOL_STATUS_KEY]" class="eos-banner q-mt-sm"
               :class="secondaryLifecycle(createFields).bannerClass">
            <span class="eos-item"><span class="eos-item-label">{{ secondaryLifecycle(createFields).label }}<LifecycleGuidanceNote v-if="isVmware(createFields)" /><LifecycleReferenceButton v-else label="EoL" :entry="assetLifecycleEvidence(createFields, 'eol')" /></span><strong>{{ secondaryLifecycle(createFields).statusLabel }}</strong></span>
            <span class="eos-sep">·</span>
            <span class="eos-item"><span class="eos-item-label">{{ lifecycleDateLabel(createFields[EOL_STATUS_KEY]) }}</span><strong>{{ secondaryLifecycle(createFields).date || '확인 불가' }}</strong></span>
          </div>
        </q-card-section>


        <!-- 도입 정보 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">도입 정보</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div class="col-6 form-field">
              <div class="field-label">제조사 <span v-if="activeCreateCategory === '정보보호시스템'" class="req-star">*</span></div>
              <q-input v-model="createFields['제조사']" borderless dense class="field-input" placeholder="제조사 입력" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">용도(상세)</div>
              <q-input v-model="createFields['용도']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">소속부서/사업</div>
              <q-input v-model="createFields['소속부서']" borderless dense class="field-input" />
            </div>
            <div v-if="!isExtendedAssetCategory(activeCreateCategory)" class="col-6 form-field">
              <div class="field-label">제품명(모델명)</div>
              <q-input v-model="createFields['제품명']" borderless dense class="field-input" />
            </div>
            <div class="col-12 form-field">
              <div class="field-label">사양</div>
              <q-input v-model="createFields['사양']" borderless dense class="field-input" placeholder="예: G5217 3GHz 8C*2 RAM128GB 960GB" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">도입사업</div>
              <q-input v-model="createFields['도입사업']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">납품회사</div>
              <q-input v-model="createFields['납품회사']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">담당자</div>
              <q-input v-model="createFields['담당자']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">도입가격</div>
              <q-input v-model="createFields['도입가격']" borderless dense class="field-input" type="number" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">도입일자(취득일자)</div>
              <q-input v-model="createFields['도입일자']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">수령일</div>
              <q-input v-model="createFields['수령일']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">변경일</div>
              <q-input v-model="createFields['변경일']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">변경사항</div>
              <q-select
                v-model="createFields['변경사항']"
                :options="CHANGE_TYPE_OPTIONS"
                emit-value map-options clearable
                borderless dense class="field-input"
              />
            </div>
          </div>
        </q-card-section>

        <!-- 기타 정보 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">기타 정보</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div class="col-4 form-field">
              <div class="field-label">ISMS-P 대상 여부</div>
              <q-select
                v-model="createFields[ISMS_P_KEY]"
                :options="ismsPOptions"
                borderless dense emit-value map-options
                clearable
                class="field-input"
              />
            </div>
            <div class="col form-field">
              <div class="field-label">ISMS-P 비고</div>
              <q-input v-model="createFields['ISMS-P비고']" borderless dense class="field-input" />
            </div>
            <template v-if="activeCreateCategory === '서버' || !activeCreateCategory">
              <div class="col-4 form-field">
                <div class="field-label">VADA 설치여부</div>
                <q-select
                  v-model="createFields[VADA_KEY]"
                  :options="vadaOptions"
                  borderless dense emit-value map-options
                  clearable
                  class="field-input"
                />
              </div>
              <div class="col form-field">
                <div class="field-label">VADA 비고</div>
                <q-input v-model="createFields['VADA비고']" borderless dense class="field-input" />
              </div>
              <div class="col-12">
                <div class="row">
                  <div class="col-4 form-field">
                    <div class="field-label">Elastic 설치여부</div>
                    <q-select v-model="createFields[ELASTIC_KEY]" :options="elasticOptions" borderless dense emit-value map-options clearable class="field-input" />
                  </div>
                </div>
              </div>
              <div class="col-4 form-field">
                <div class="field-label">백신 여부</div>
                <q-select
                  v-model="createFields[ANTIVIRUS_KEY]"
                  :options="antivirusOptions"
                  borderless dense emit-value map-options
                  clearable
                  class="field-input"
                />
              </div>
              <div class="col form-field">
                <div class="field-label">백신 비고</div>
                <q-input v-model="createFields['백신비고']" borderless dense class="field-input" />
              </div>
              <div class="col-4 form-field">
                <div class="field-label">폐기 일정</div>
                <q-input v-model="createFields['폐기일정']" borderless dense class="field-input" :type="('date' as any)" />
              </div>
              <div class="col form-field">
                <div class="field-label">폐기 관련 비고</div>
                <q-input v-model="createFields['폐기비고']" borderless dense class="field-input" />
              </div>
            </template>
            <div class="col-12 form-field">
              <div class="field-label">비고</div>
              <q-input v-model="createFields['비고']" borderless dense class="field-input" />
            </div>
            <div class="col-12 form-field q-mt-xs">
              <div class="field-label">태그</div>
              <q-select
                v-model="createTags"
                use-input use-chips multiple
                hide-dropdown-icon
                input-debounce="0"
                new-value-mode="add-unique"
                borderless dense class="field-input"
                placeholder="#태그 입력 후 Enter"
              />
            </div>
          </div>
        </q-card-section>

        <!-- 유지보수 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">유지보수</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div class="col-6 form-field">
              <div class="field-label">유지보수 계약 여부</div>
              <q-select
                v-model="createFields['유지보수계약구분']"
                :options="maintenanceContractOptions"
                borderless dense emit-value map-options clearable
                class="field-input"
              />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">현 유지보수 종료일자</div>
              <q-input v-model="createFields['유지보수종료일자']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">유지보수 업체</div>
              <q-input v-model="createFields['유지보수업체']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">유지보수 연락처</div>
              <q-input v-model="createFields['유지보수연락처']" borderless dense class="field-input" />
            </div>
            <div class="col-12 form-field">
              <div class="field-label">유지보수 특이사항</div>
              <q-input v-model="createFields['유지보수특이사항']" borderless dense class="field-input" />
            </div>
          </div>
        </q-card-section>

        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" v-close-popup class="q-mr-sm" />
          <q-btn
            class="create-btn"
            label="생성"
            :loading="actingType === 'create'"
            @click="doCreate"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Edit base (ip/name) dialog -->
    <q-dialog v-model="editBaseDialog">
      <q-card style="width: 520px; max-width: 95vw;">
        <q-card-section>
          <div class="text-h6">기본 정보 수정</div>
          <div class="text-caption text-grey-7 q-mt-xs">
            {{ editingBaseKey === 'ip' ? 'IP' : 'HostName' }} 수정
          </div>

          <q-input
            v-model="editBaseValue"
            outlined
            dense
            :label="editingBaseKey === 'ip' ? 'IP' : 'HostName'"
            class="q-mt-md"
          />
        </q-card-section>

        <q-separator />
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn
            color="primary"
            label="저장"
            :loading="actingType === 'editBase' && actingId === (selectedRow ? String(selectedRow.id) : null)"
            @click="doEditBase"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Edit field dialog -->
    <q-dialog v-model="editFieldDialog">
      <q-card style="width: 560px; max-width: 95vw;">
        <q-card-section>
          <div class="text-h6">필드 수정</div>
          <div class="text-caption text-grey-7 q-mt-xs">
            Key: <b>{{ editFieldKey }}</b>
          </div>

          <!-- 수령일 / 변경일 -->
          <template v-if="editFieldKey === '수령일' || editFieldKey === '변경일'">
            <q-input
              v-model="editFieldText"
              :type="('date' as any)"
              outlined dense
              :label="editFieldKey"
              class="q-mt-md"
            />
          </template>

          <!-- 변경사항 -->
          <template v-else-if="editFieldKey === '변경사항'">
            <q-select
              v-model="editFieldText"
              :options="CHANGE_TYPE_OPTIONS"
              outlined dense emit-value map-options
              label="변경사항(신규/변경/폐기)"
              class="q-mt-md"
            />
          </template>

          <!-- 설치 여부 -->
          <template v-else-if="editFieldKey === VADA_KEY || editFieldKey === ELASTIC_KEY">
            <q-select
              v-model="editFieldText"
              :options="vadaOptions"
              outlined dense emit-value map-options
              :label="fieldLabel(editFieldKey)"
              class="q-mt-md"
            />
          </template>

          <!-- 백신 여부 -->
          <template v-else-if="editFieldKey === ANTIVIRUS_KEY">
            <q-select
              v-model="editFieldText"
              :options="antivirusOptions"
              outlined dense emit-value map-options
              label="백신 여부"
              class="q-mt-md"
            />
          </template>

          <!-- 유지보수 계약 여부 -->
          <template v-else-if="editFieldKey === '유지보수계약구분'">
            <q-select
              v-model="editFieldText"
              :options="maintenanceContractOptions"
              outlined dense emit-value map-options clearable
              label="유지보수 계약 여부"
              class="q-mt-md"
            />
          </template>

          <!-- ISMS-P 대상 여부 -->
          <template v-else-if="editFieldKey === ISMS_P_KEY">
            <q-select
              v-model="editFieldText"
              :options="ismsPOptions"
              outlined dense emit-value map-options
              label="ISMS-P 대상 여부"
              class="q-mt-md"
            />
          </template>

          <!-- 위치 드롭다운 -->
          <template v-else-if="editFieldKey === '위치'">
            <q-select
              v-model="editFieldLocationSelect"
              :options="LOCATION_OPTIONS"
              outlined dense clearable label="위치 선택"
              class="q-mt-md"
              @update:model-value="val => { if (val && val !== '기타') editFieldText = val; else editFieldText = '' }"
            />
            <q-input
              v-if="editFieldLocationSelect === '기타'"
              v-model="editFieldText"
              outlined dense label="위치 직접 입력"
              class="q-mt-sm" placeholder="위치를 입력하세요"
            />
          </template>

          <template v-else-if="editFieldKey === '운영체제' && isExtendedAssetCategory(selectedRow?.fields?.['자산유형'] || category)">
            <q-input v-model="editFieldText" outlined dense :label="assetProductLabel(selectedRow?.fields?.['자산유형'] || category)" class="q-mt-md" />
            <q-input v-model="editFieldVersionText" outlined dense label="버전" class="q-mt-sm" />
          </template>
          <!-- 운영체제 cascading (Version도 통합) -->
          <template v-else-if="editFieldKey === '운영체제'">
            <q-select
              v-model="editFieldOsFamily"
              :options="Object.keys(OS_TREE)"
              outlined dense clearable label="OS 계열"
              class="q-mt-md"
              @update:model-value="editFieldText = ''; editFieldMajor = ''; editFieldVersionText = ''"
            />
            <q-select
              v-if="editFieldOsFamily"
              v-model="editFieldText"
              :options="osDistOptions(editFieldOsFamily)"
              outlined dense clearable label="배포판"
              class="q-mt-sm"
              @update:model-value="() => { editFieldMajor = ''; editFieldVersionText = '' }"
            />
            <template v-if="editFieldText && editFieldOsFamily !== '기타'">
              <q-select
                v-model="editFieldMajor"
                :options="osMajorOptions(editFieldText)"
                outlined dense clearable label="메이저 버전"
                class="q-mt-sm"
                @update:model-value="val => {
                  editFieldVersionText = val ?? ''
                }"
              />
              <q-select
                v-if="editFieldMajor && osMinorOptions(editFieldText, editFieldMajor).length"
                :model-value="osMinorOptions(editFieldText, editFieldMajor).includes(editFieldVersionText) ? editFieldVersionText : null"
                :options="osMinorOptions(editFieldText, editFieldMajor)"
                outlined dense clearable label="마이너 버전"
                class="q-mt-sm"
                @update:model-value="val => { editFieldVersionText = val ?? editFieldMajor }"
              />
            </template>
          </template>

          <!-- others: textarea for flexible -->
          <template v-else>
            <q-input
              v-model="editFieldText"
              type="textarea"
              outlined
              autogrow
              label="값"
              class="q-mt-md"
              hint="문자/숫자/boolean/JSON 모두 가능 (JSON은 그대로 입력)"
            />
          </template>
        </q-card-section>

        <q-separator />
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn
            color="primary"
            label="저장"
            :loading="actingType === 'editField' && actingId === (selectedRow ? String(selectedRow.id) : null)"
            @click="doEditField"
          />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Export 컬럼 선택 다이얼로그 -->

    <!-- Row edit dialog (목록에서 직접 편집할 때 사용) -->
    <q-dialog v-model="rowEditDialog" :persistent="rowEditSaving">
      <AssetCategoryFormDialog category="소프트웨어" v-if="rowEditTarget?.fields?.['자산유형'] === '소프트웨어'" v-model="rowEditValues" v-model:model-tags="rowEditTags"
        editing :own-id="rowEditTarget.id" :saving="rowEditSaving" @submit="doRowEdit" @cancel="rowEditDialog = false" />
      <AssetCategoryFormDialog category="스토리지" v-else-if="rowEditTarget?.fields?.['자산유형'] === '스토리지'" v-model="rowEditValues" v-model:model-tags="rowEditTags"
        editing :own-id="rowEditTarget.id" :saving="rowEditSaving" @submit="doRowEdit" @cancel="rowEditDialog = false" />
      <q-card v-else-if="rowEditTarget" class="server-form-card">
        <!-- 상단: 호스트명 & IP -->
        <q-card-section class="q-pb-sm row items-center">
          <div class="col">
            <div class="top-field-row">
              <span class="top-field-label">{{ rowEditTarget.fields?.['자산유형'] === '소프트웨어' ? '관리명' : '호스트명' }}:</span>
              <q-input v-model="rowEditValues['__name__']" borderless dense class="top-field-input" />
            </div>
            <div class="top-field-row q-mt-sm">
              <span class="top-field-label">IP:</span>
              <q-input v-model="rowEditValues['__ip__']" borderless dense class="top-field-input" />
            </div>
          </div>
          <q-btn flat dense round icon="close" v-close-popup class="q-ml-md self-start" />
        </q-card-section>

        <!-- 기본 정보 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">기본 정보</span>
          </div>
          <div class="section-divider" />
        </q-card-section>
        <q-card-section class="q-py-md">
          <div class="row q-col-gutter-x-lg q-col-gutter-y-md">
            <div class="col-6 form-field">
              <div class="field-label">자산명</div>
              <q-input v-model="rowEditValues['서버명']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">{{ rowEditTarget.fields?.['자산유형'] === '스토리지' ? '스토리지 유형' : '구분' }}</div>
              <q-select v-if="(rowEditTarget?.fields?.['자산유형'] || category) === '스토리지'" v-model="rowEditValues['구분']" :options="STORAGE_TYPES" use-input new-value-mode="add-unique" borderless dense class="field-input" aria-label="스토리지 유형" />
              <q-input v-else v-model="rowEditValues['구분']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">상태</div>
              <q-select v-model="rowEditValues['상태']" :options="STATUS_OPTIONS" borderless dense clearable class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">자산번호</div>
              <q-input v-model="rowEditValues['자산번호']" borderless dense class="field-input" />
            </div>
            <div v-if="(rowEditTarget?.fields?.['자산유형'] || category) !== '소프트웨어'" class="col-6 form-field">
              <div class="field-label">RackNo.</div>
              <q-input v-model="rowEditValues['rack_no']" borderless dense readonly class="field-input" placeholder="랙 배치로 관리" />
            </div>
            <div v-if="(rowEditTarget?.fields?.['자산유형'] || category) !== '소프트웨어'" class="col-6 form-field">
              <div class="field-label">Rack Unit No.</div>
              <q-input v-model="rowEditValues['rack_unit_no']" borderless dense readonly class="field-input" placeholder="랙 배치로 관리" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">자산관리번호</div>
              <q-input v-model="rowEditValues['자산관리번호']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">SN</div>
              <q-input v-model="rowEditValues['SN']" borderless dense class="field-input" />
            </div>
            <div v-if="(rowEditTarget?.fields?.['자산유형'] || category) !== '소프트웨어'" class="col-6 form-field">
              <div class="field-label">위치</div>
              <q-input
                v-if="isRowEditLocationLocked"
                :model-value="rowEditValues['위치']"
                dense borderless readonly class="field-input" placeholder="랙 배치로 관리"
              />
              <template v-else>
                <q-select
                  v-model="rowEditLocationSelect"
                  :options="rowEditTarget?.fields?.['자산유형'] === 'DBMS' ? DBMS_LOCATION_OPTIONS : LOCATION_OPTIONS"
                  dense borderless clearable class="field-input"
                  @update:model-value="val => { if (val && val !== '기타') rowEditValues['위치'] = val; else rowEditValues['위치'] = '' }"
                />
                <q-input
                  v-if="rowEditLocationSelect === '기타'"
                  v-model="rowEditValues['위치']"
                  dense borderless placeholder="위치 직접 입력" class="field-input q-mt-xs"
                />
              </template>
            </div>
            <div class="col-6 form-field">
              <div class="field-label">설명</div>
              <q-input v-model="rowEditValues['설명']" borderless dense class="field-input" />
            </div>
          </div>
        </q-card-section>

        <!-- 운영체제 / 기종 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">{{ assetProductLabel(rowEditTarget?.fields?.['자산유형'] || category) }}</span>
          </div>
          <div class="section-divider" />
          <!-- DBMS: DB 종류 + 시리즈 + 버전 cascade -->
          <template v-if="(rowEditTarget?.fields?.['자산유형'] || category) === 'DBMS'">
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-4 form-field">
                <div class="field-label">DB 종류</div>
                <q-select
                  v-model="rowEditValues['운영체제']"
                  :options="Object.keys(DBMS_TREE)"
                  dense borderless clearable class="field-input"
                  @update:model-value="() => { rowEditDbSeries = ''; rowEditValues['version'] = '' }"
                />
              </div>
              <div class="col-4 form-field">
                <div class="field-label">시리즈</div>
                <q-select
                  v-if="rowEditValues['운영체제']"
                  v-model="rowEditDbSeries"
                  :options="Object.keys(DBMS_TREE[rowEditValues['운영체제']] ?? {})"
                  dense borderless clearable class="field-input"
                  @update:model-value="(val) => { const p = DBMS_TREE[rowEditValues['운영체제'] ?? '']?.[val ?? ''] ?? []; rowEditValues['version'] = p.length ? '' : (val ?? '') }"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
              <div class="col-4 form-field">
                <div class="field-label">버전</div>
                <q-select
                  v-if="rowEditDbSeries && (DBMS_TREE[rowEditValues['운영체제'] ?? '']?.[rowEditDbSeries] ?? []).length"
                  v-model="rowEditValues['version']"
                  :options="DBMS_TREE[rowEditValues['운영체제'] ?? '']?.[rowEditDbSeries] ?? []"
                  dense borderless clearable class="field-input"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
            </div>
            <div v-if="rowEditValues[EOS_STATUS_KEY]" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(rowEditValues[EOS_STATUS_KEY])">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(rowEditValues, 'eos')" /></span><strong>{{ eosStatusLabel(rowEditValues[EOS_STATUS_KEY]) }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">종료 일자</span><strong>{{ rowEditValues[EOS_DATE_KEY] || '확인 불가' }}</strong></span>
            </div>
          </template>
          <!-- 네트워크 / 정보보호시스템: 자유 입력 -->
          <template v-else-if="isFreeformAssetProduct(rowEditTarget?.fields?.['자산유형'] || category)">
            <div class="row q-col-gutter-x-md q-mt-xs">
              <div class="col form-field">
                <div class="field-label">{{ assetProductLabel(rowEditTarget?.fields?.['자산유형'] || category) }}</div>
                <q-input v-model="rowEditValues['운영체제']" borderless dense class="field-input" />
              </div>
              <div v-if="isExtendedAssetCategory(rowEditTarget?.fields?.['자산유형'] || category)" class="col-4 form-field">
                <div class="field-label">{{ (rowEditTarget?.fields?.['자산유형'] || category) === '스토리지' ? '펌웨어 버전' : '버전' }}</div>
                <q-input v-model="rowEditValues['version']" borderless dense class="field-input" />
              </div>
            </div>
            <!-- 자동 감지된 경우 -->
            <div v-if="rowEditValues[EOS_STATUS_KEY]" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(rowEditValues[EOS_STATUS_KEY])">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(rowEditValues, 'eos')" /></span><strong>{{ eosStatusLabel(rowEditValues[EOS_STATUS_KEY]) }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">종료 일자</span><strong>{{ rowEditValues[EOS_DATE_KEY] || '확인 불가' }}</strong></span>
            </div>
          </template>
          <!-- 일반: 캐스케이드 드롭다운 -->
          <template v-else>
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-3 form-field">
                <div class="field-label">OS 계열</div>
                <q-select
                  v-model="rowEditOsFamily"
                  :options="Object.keys(OS_TREE)"
                  dense borderless clearable class="field-input"
                  @update:model-value="val => {
                    if (val === '기타') { rowEditValues['운영체제'] = '기타'; rowEditMajor = ''; rowEditValues['version'] = ''; return }
                    const curDist = rowEditValues['운영체제'] ?? ''
                    if (!val || !osDistOptions(val).includes(curDist)) { rowEditValues['운영체제'] = ''; rowEditMajor = ''; rowEditValues['version'] = '' }
                    else { rowEditMajor = detectOsMajor(curDist, rowEditValues['version'] ?? '') }
                  }"
                />
              </div>
              <div class="col-3 form-field">
                <div class="field-label">배포판</div>
                <div v-if="rowEditOsFamily === '기타'" class="field-input field-disabled">기타</div>
                <q-select
                  v-else-if="rowEditOsFamily"
                  v-model="rowEditValues['운영체제']"
                  :options="osDistOptions(rowEditOsFamily)"
                  dense borderless clearable class="field-input"
                  @update:model-value="() => { rowEditMajor = ''; rowEditValues['version'] = '' }"
                />
                <q-input
                  v-else-if="rowEditValues['운영체제']"
                  v-model="rowEditValues['운영체제']"
                  borderless dense class="field-input"
                  placeholder="OS 직접 입력"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
              <div class="col-3 form-field">
                <div class="field-label">메이저 버전</div>
                <q-select
                  v-if="rowEditValues['운영체제'] && rowEditOsFamily !== '기타'"
                  v-model="rowEditMajor"
                  :options="osMajorOptions(rowEditValues['운영체제'] ?? '')"
                  dense borderless clearable class="field-input"
                  @update:model-value="val => {
                    rowEditValues['version'] = val ?? ''
                  }"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
              <div class="col-3 form-field">
                <div class="field-label">마이너 버전</div>
                <q-select
                  v-if="rowEditMajor && osMinorOptions(rowEditValues['운영체제'] ?? '', rowEditMajor).length"
                  :model-value="osMinorOptions(rowEditValues['운영체제'] ?? '', rowEditMajor).includes(rowEditValues['version'] ?? '') ? rowEditValues['version'] : null"
                  :options="osMinorOptions(rowEditValues['운영체제'] ?? '', rowEditMajor)"
                  dense borderless clearable class="field-input"
                  @update:model-value="val => { rowEditValues['version'] = val ?? rowEditMajor }"
                />
                <div v-else class="field-input field-disabled">-</div>
              </div>
            </div>
            <!-- EoS 자동 표시 -->
            <div v-if="rowEditValues[EOS_STATUS_KEY]" class="eos-banner q-mt-sm"
                 :class="eosBannerClass(rowEditValues[EOS_STATUS_KEY])">
              <span class="eos-item"><span class="eos-item-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(rowEditValues, 'eos')" /></span><strong>{{ eosStatusLabel(rowEditValues[EOS_STATUS_KEY]) }}</strong></span>
              <span class="eos-sep">·</span>
              <span class="eos-item"><span class="eos-item-label">{{ lifecycleDateLabel(rowEditValues[EOS_STATUS_KEY]) }}</span><strong>{{ rowEditValues[EOS_DATE_KEY] || '확인 불가' }}</strong></span>
            </div>
          </template>
          <CiscoSoftwareLifecycle :fields="rowEditValues" editable @change="(key, value) => rowEditValues[key] = value" />
          <div v-if="isVmware(rowEditValues) ? secondaryLifecycle(rowEditValues).date : rowEditValues[EOL_STATUS_KEY]" class="eos-banner q-mt-sm"
               :class="secondaryLifecycle(rowEditValues).bannerClass">
            <span class="eos-item"><span class="eos-item-label">{{ secondaryLifecycle(rowEditValues).label }}<LifecycleGuidanceNote v-if="isVmware(rowEditValues)" /><LifecycleReferenceButton v-else label="EoL" :entry="assetLifecycleEvidence(rowEditValues, 'eol')" /></span><strong>{{ secondaryLifecycle(rowEditValues).statusLabel }}</strong></span>
            <span class="eos-sep">·</span>
            <span class="eos-item"><span class="eos-item-label">{{ lifecycleDateLabel(rowEditValues[EOL_STATUS_KEY]) }}</span><strong>{{ secondaryLifecycle(rowEditValues).date || '확인 불가' }}</strong></span>
          </div>
        </q-card-section>


        <!-- 도입 정보 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">도입 정보</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div class="col-6 form-field">
              <div class="field-label">제조사</div>
              <q-input v-model="rowEditValues['제조사']" borderless dense class="field-input" />
            </div>
            <div v-if="(rowEditTarget?.fields?.['자산유형'] || category) === '정보보호시스템'" class="col-6 form-field">
              <div class="field-label">수량</div>
              <q-input v-model="rowEditValues['수량']" type="number" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">용도(상세)</div>
              <q-input v-model="rowEditValues['용도']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">소속부서/사업</div>
              <q-input v-model="rowEditValues['소속부서']" borderless dense class="field-input" />
            </div>
            <div v-if="!isExtendedAssetCategory(rowEditTarget?.fields?.['자산유형'] || category) || (rowEditValues['제품명'] && rowEditValues['제품명'] !== rowEditValues['운영체제'])" class="col-6 form-field">
              <div class="field-label">제품명(모델명)</div>
              <q-input v-model="rowEditValues['제품명']" borderless dense class="field-input" />
            </div>
            <div class="col-12 form-field">
              <div class="field-label">사양</div>
              <q-input v-model="rowEditValues['사양']" borderless dense class="field-input" placeholder="예: G5217 3GHz 8C*2 RAM128GB 960GB" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">도입사업</div>
              <q-input v-model="rowEditValues['도입사업']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">납품회사</div>
              <q-input v-model="rowEditValues['납품회사']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">담당자</div>
              <q-input v-model="rowEditValues['담당자']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">도입가격</div>
              <q-input v-model="rowEditValues['도입가격']" borderless dense class="field-input" type="number" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">도입일자(취득일자)</div>
              <q-input v-model="rowEditValues['도입일자']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">수령일</div>
              <q-input v-model="rowEditValues['수령일']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">변경일</div>
              <q-input v-model="rowEditValues['변경일']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">변경사항</div>
              <q-select
                v-model="rowEditValues['변경사항']"
                :options="CHANGE_TYPE_OPTIONS"
                emit-value map-options clearable
                borderless dense class="field-input"
              />
            </div>
          </div>
        </q-card-section>

        <!-- 기타 정보 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">기타 정보</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div class="col-4 form-field">
              <div class="field-label">ISMS-P 대상 여부</div>
              <q-select
                v-model="rowEditValues[ISMS_P_KEY]"
                :options="ismsPOptions"
                borderless dense emit-value map-options
                clearable
                class="field-input"
              />
            </div>
            <div class="col form-field">
              <div class="field-label">ISMS-P 비고</div>
              <q-input v-model="rowEditValues['ISMS-P비고']" borderless dense class="field-input" />
            </div>
            <template v-if="!rowEditTarget?.fields?.['자산유형'] || rowEditTarget?.fields?.['자산유형'] === '서버'">
              <div class="col-4 form-field">
                <div class="field-label">VADA 설치여부</div>
                <q-select
                  v-model="rowEditValues[VADA_KEY]"
                  :options="vadaOptions"
                  borderless dense emit-value map-options
                  clearable
                  class="field-input"
                />
              </div>
              <div class="col form-field">
                <div class="field-label">VADA 비고</div>
                <q-input v-model="rowEditValues['VADA비고']" borderless dense class="field-input" />
              </div>
              <div class="col-12">
                <div class="row">
                  <div class="col-4 form-field">
                    <div class="field-label">Elastic 설치여부</div>
                    <q-select v-model="rowEditValues[ELASTIC_KEY]" :options="elasticOptions" borderless dense emit-value map-options clearable class="field-input" />
                  </div>
                </div>
              </div>
              <div class="col-4 form-field">
                <div class="field-label">백신 여부</div>
                <q-select
                  v-model="rowEditValues[ANTIVIRUS_KEY]"
                  :options="antivirusOptions"
                  borderless dense emit-value map-options
                  clearable
                  class="field-input"
                />
              </div>
              <div class="col form-field">
                <div class="field-label">백신 비고</div>
                <q-input v-model="rowEditValues['백신비고']" borderless dense class="field-input" />
              </div>
              <div class="col-4 form-field">
                <div class="field-label">폐기 일정</div>
                <q-input v-model="rowEditValues['폐기일정']" borderless dense class="field-input" :type="('date' as any)" />
              </div>
              <div class="col form-field">
                <div class="field-label">폐기 관련 비고</div>
                <q-input v-model="rowEditValues['폐기비고']" borderless dense class="field-input" />
              </div>
            </template>
            <div class="col-12 form-field">
              <div class="field-label">비고</div>
              <q-input v-model="rowEditValues['비고']" borderless dense class="field-input" />
            </div>
            <div class="col-12 form-field q-mt-xs">
              <div class="field-label">태그</div>
              <q-select
                v-model="rowEditTags"
                use-input use-chips multiple
                hide-dropdown-icon
                input-debounce="0"
                new-value-mode="add-unique"
                borderless dense class="field-input"
                placeholder="#태그 입력 후 Enter"
              />
            </div>
          </div>
        </q-card-section>

        <!-- 유지보수 섹션 -->
        <q-card-section class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">유지보수</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div class="col-6 form-field">
              <div class="field-label">유지보수 계약 여부</div>
              <q-select
                v-model="rowEditValues['유지보수계약구분']"
                :options="maintenanceContractOptions"
                borderless dense emit-value map-options clearable
                class="field-input"
              />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">현 유지보수 종료일자</div>
              <q-input v-model="rowEditValues['유지보수종료일자']" borderless dense class="field-input" :type="('date' as any)" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">유지보수 업체</div>
              <q-input v-model="rowEditValues['유지보수업체']" borderless dense class="field-input" />
            </div>
            <div class="col-6 form-field">
              <div class="field-label">유지보수 연락처</div>
              <q-input v-model="rowEditValues['유지보수연락처']" borderless dense class="field-input" />
            </div>
            <div class="col-12 form-field">
              <div class="field-label">유지보수 특이사항</div>
              <q-input v-model="rowEditValues['유지보수특이사항']" borderless dense class="field-input" />
            </div>
          </div>
        </q-card-section>

        <!-- 추가 필드 섹션 (커스텀/임포트 필드) -->
        <q-card-section v-if="rowEditExtraFields.length" class="q-py-sm">
          <div class="section-title-row">
            <span class="section-title">추가 필드</span>
          </div>
          <div class="section-divider" />
          <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
            <div v-for="k in rowEditExtraFields" :key="k" class="col-6 form-field">
              <div class="field-label">{{ fieldLabel(k) }}</div>
              <q-input :model-value="rowEditValues[k] ?? ''" @update:model-value="v => { rowEditValues[k] = String(v) }" borderless dense class="field-input" />
            </div>
          </div>
        </q-card-section>

        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" v-close-popup class="q-mr-sm" />
          <q-btn class="create-btn" label="저장" :loading="rowEditSaving" @click="doRowEdit" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Detail view dialog -->
    <q-drawer :model-value="detailDialog" side="right" overlay bordered :width="Math.min(600, $q.screen.width)" class="asset-detail-drawer" @update:model-value="onDetailVisibility">
      <div v-if="detailTarget" class="column no-wrap" style="height: 100%;">
        <!-- 상단: 호스트명 & IP -->
        <q-card-section class="q-pb-sm row items-center" style="flex-shrink: 0;">
          <div class="col">
            <div class="top-field-row">
              <span class="top-field-label">{{ isSoftwareDetail ? '관리명' : '호스트명' }}:</span>
              <q-input v-if="detailEditing" v-model="rowEditValues['__name__']" borderless dense class="top-field-input" :aria-label="isSoftwareDetail ? '관리명' : '호스트명'" :disable="rowEditSaving" hide-bottom-space />
              <span v-else class="top-field-value">{{ isStorageDetail ? storageFormIdentity(detailTarget).__name__ || '-' : detailTarget.name }}</span>
            </div>
            <div v-if="!isSoftwareDetail || detailTarget.ip" class="top-field-row q-mt-sm asset-detail-ip">
              <span class="top-field-label">IP:</span>
              <q-input v-if="detailEditing" v-model="rowEditValues['__ip__']" borderless dense class="top-field-input" aria-label="IP" :disable="rowEditSaving" />
              <span v-else class="top-field-value">{{ detailTarget.ip || '-' }}</span>
            </div>
          </div>
          <q-btn flat dense round icon="close" aria-label="상세 닫기" class="q-ml-md self-start" @click="closeDetail" />
        </q-card-section>

        <q-tabs
          v-model="detailTab"
          dense no-caps align="left"
          active-color="primary" indicator-color="primary"
          class="asset-detail-tabs" style="flex-shrink: 0;"
        >
          <q-tab name="basic" label="기본정보" />
          <q-tab name="config" label="구성정보" />
          <q-tab v-if="canViewSystemInfo" name="system-info" label="하드웨어 정보" />
          <q-tab name="location" label="위치·연결" />
          <q-tab v-if="inspectionAuth.me?.isAdmin || inspectionAuth.me?.permissions?.includes('asset')" name="work-documents" label="운영 이력" />
          <q-tab name="history" label="변경이력" @click="loadDetailHistory" />
        </q-tabs>

        <q-tab-panels v-model="detailTab" animated class="col scroll" style="min-height: 0; overflow-y: auto;">
        <q-tab-panel name="basic" class="q-pa-none">
          <SoftwareAssetFields v-if="isSoftwareDetail" v-model="typedAssetDetailValues" section="basic" :editing="detailEditing" :disabled="rowEditSaving" :validated="softwareEditValidated" />
          <StorageAssetFields v-else-if="isStorageDetail" v-model="typedAssetDetailValues" section="basic" :editing="detailEditing" :disabled="rowEditSaving" :validated="storageEditValidated" :own-id="detailTarget.id" />
          <template v-else>
          <!-- 기본 정보 -->
          <q-card-section class="q-py-sm">
            <div class="section-title-row">
              <span class="section-title">기본 정보</span>
            </div>
            <div class="section-divider" />
          </q-card-section>
          <q-card-section class="q-py-md">
            <div class="row q-col-gutter-x-lg q-col-gutter-y-md">
              <div class="col-6 form-field">
                <div class="field-label">자산명</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['서버명']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['서버명']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">{{ detailTarget.fields?.['자산유형'] === '스토리지' ? '스토리지 유형' : '구분' }}</div>
                <q-select v-if="detailEditing && detailTarget.fields?.['자산유형'] === '스토리지'" v-model="rowEditValues['구분']" :options="STORAGE_TYPES" use-input new-value-mode="add-unique" borderless dense class="field-input" aria-label="스토리지 유형" />
                <q-input v-else-if="detailEditing" v-model="rowEditValues['구분']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['구분']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">상태</div>
                <q-select v-if="detailEditing" v-model="rowEditValues['상태']" :options="STATUS_OPTIONS" borderless dense class="field-input" />
                <div v-else class="detail-value">
                  <q-badge v-if="detailTarget.fields?.['상태']" :color="statusColor(detailTarget.fields['상태'] as string)">
                    {{ detailTarget.fields['상태'] }}
                  </q-badge>
                  <span v-else>-</span>
                </div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">자산번호</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['자산번호']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.assetNo ?? detailTarget.fields?.['자산번호']) }}</div>
              </div>
              <div v-if="(detailTarget.fields?.['자산유형']) !== '소프트웨어'" class="col-6 form-field">
                <div class="field-label">RackNo.</div>
                <div class="detail-value">
                  <template v-if="detailTarget.fields?.['rack_no']">{{ displayValue(detailTarget.fields?.['rack_no']) }}</template>
                  <span v-else class="text-grey-5">랙 배치로 관리 (미배치)</span>
                </div>
              </div>
              <div v-if="(detailTarget.fields?.['자산유형']) !== '소프트웨어'" class="col-6 form-field">
                <div class="field-label">Rack Unit No.</div>
                <div class="detail-value">
                  <template v-if="detailTarget.fields?.['rack_unit_no']">{{ displayValue(detailTarget.fields?.['rack_unit_no']) }}</template>
                  <span v-else class="text-grey-5">랙 배치로 관리</span>
                </div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">자산관리번호</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['자산관리번호']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['자산관리번호']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">SN</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['SN']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['SN']) }}</div>
              </div>
              <div v-if="(detailTarget.fields?.['자산유형']) !== '소프트웨어'" class="col-6 form-field">
                <div class="field-label">위치</div>
                <template v-if="detailEditing">
                  <q-input
                    v-if="isRowEditLocationLocked"
                    :model-value="rowEditValues['위치']"
                    borderless dense readonly class="field-input" placeholder="랙 배치로 관리"
                  />
                  <template v-else>
                    <q-select
                      v-model="rowEditLocationSelect"
                      :options="detailTarget.fields?.['자산유형'] === 'DBMS' ? DBMS_LOCATION_OPTIONS : LOCATION_OPTIONS"
                      borderless dense clearable class="field-input"
                      @update:model-value="val => { if (val && val !== '기타') rowEditValues['위치'] = val; else rowEditValues['위치'] = '' }"
                    />
                    <q-input
                      v-if="rowEditLocationSelect === '기타'"
                      v-model="rowEditValues['위치']"
                      borderless dense placeholder="위치 직접 입력" class="field-input q-mt-xs"
                    />
                  </template>
                </template>
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['위치']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">설명</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['설명']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['설명']) }}</div>
              </div>
            </div>
          </q-card-section>
          </template>
        </q-tab-panel>

        <q-tab-panel name="config" class="q-pa-none">
          <SoftwareAssetFields v-if="isSoftwareDetail" v-model="typedAssetDetailValues" section="config" :editing="detailEditing" :disabled="rowEditSaving" :validated="softwareEditValidated" />
          <StorageAssetFields v-else-if="isStorageDetail" v-model="typedAssetDetailValues" section="config" :editing="detailEditing" :disabled="rowEditSaving" :validated="storageEditValidated" />
          <template v-else>
          <!-- 운영체제 / 기종 -->
          <q-card-section class="q-py-sm">
            <div class="section-title-row">
              <span class="section-title">{{ assetProductLabel(detailTarget.fields?.['자산유형']) }}</span>
            </div>
            <div class="section-divider" />
            <!-- 네트워크 / 정보보호시스템: 기종 + EoS -->
            <template v-if="isFreeformAssetProduct(detailTarget.fields?.['자산유형'])">
              <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
                <div :class="detailTarget.fields?.['자산유형'] === '정보보호시스템' || isExtendedAssetCategory(detailTarget.fields?.['자산유형']) ? 'col-8 form-field' : 'col-12 form-field'">
                  <div class="field-label">{{ assetProductLabel(detailTarget.fields?.['자산유형']) }}</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['운영체제']" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['운영체제']) }}</div>
                </div>
                <div v-if="detailTarget.fields?.['자산유형'] === '정보보호시스템'" class="col-4 form-field">
                  <div class="field-label">수량</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['수량']" type="number" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['수량']) }}</div>
                </div>
                <div v-if="isExtendedAssetCategory(detailTarget.fields?.['자산유형'])" class="col-4 form-field">
                  <div class="field-label">{{ detailTarget.fields?.['자산유형'] === '스토리지' ? '펌웨어 버전' : '버전' }}</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['version']" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['version']) }}</div>
                </div>
              </div>
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(detailLifecycleFields, 'eos')" /></div>
                  <div class="detail-value">
                    <q-badge
                      v-if="(detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY])"
                      :color="eosStatusColor((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) as string)"
                      outline
                    >
                      {{ eosStatusLabel((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) as string) }}
                    </q-badge>
                    <span v-else>-</span>
                  </div>
                </div>
                <div class="col form-field">
                  <div class="field-label">{{ lifecycleDateLabel((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]), 'EoS') }}</div>
                  <div class="detail-value">{{ (detailEditing ? rowEditValues[EOS_DATE_KEY] : detailTarget.fields?.[EOS_DATE_KEY]) || '-' }}</div>
                </div>
              </div>
            </template>
            <!-- DBMS: DB 종류 + 버전 + EoS -->
            <template v-else-if="detailTarget.fields?.['자산유형'] === 'DBMS'">
              <div v-if="detailEditing" class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
                <div class="col-4 form-field">
                  <div class="field-label">DB 종류</div>
                  <q-select
                    v-model="rowEditValues['운영체제']"
                    :options="Object.keys(DBMS_TREE)"
                    borderless dense clearable class="field-input"
                    @update:model-value="() => { rowEditDbSeries = ''; rowEditValues['version'] = '' }"
                  />
                </div>
                <div class="col-4 form-field">
                  <div class="field-label">시리즈</div>
                  <q-select
                    v-if="rowEditValues['운영체제']"
                    v-model="rowEditDbSeries"
                    :options="Object.keys(DBMS_TREE[rowEditValues['운영체제']] ?? {})"
                    borderless dense clearable class="field-input"
                    @update:model-value="val => { const versions = DBMS_TREE[rowEditValues['운영체제'] ?? '']?.[val ?? ''] ?? []; rowEditValues['version'] = versions.length ? '' : (val ?? '') }"
                  />
                  <div v-else class="field-input field-disabled">-</div>
                </div>
                <div class="col-4 form-field">
                  <div class="field-label">버전</div>
                  <q-select
                    v-if="rowEditDbSeries && (DBMS_TREE[rowEditValues['운영체제'] ?? '']?.[rowEditDbSeries] ?? []).length"
                    v-model="rowEditValues['version']"
                    :options="DBMS_TREE[rowEditValues['운영체제'] ?? '']?.[rowEditDbSeries] ?? []"
                    borderless dense clearable class="field-input"
                  />
                  <div v-else class="field-input field-disabled">-</div>
                </div>
              </div>
              <div v-else class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
                <div class="col-6 form-field">
                  <div class="field-label">DB 종류</div>
                  <div class="detail-value">{{ displayValue(detailTarget.fields?.['운영체제']) }}</div>
                </div>
                <div class="col-6 form-field">
                  <div class="field-label">버전</div>
                  <div class="detail-value">{{ displayValue(detailTarget.fields?.['version']) }}</div>
                </div>
              </div>
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(detailLifecycleFields, 'eos')" /></div>
                  <div class="detail-value">
                    <template v-if="(detailEditing ? rowEditValues['운영체제'] : detailTarget.fields?.['운영체제'])">
                      <q-badge :color="(detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) ? eosStatusColor((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) as string) : 'grey'" outline>
                        {{ (detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) ? eosStatusLabel((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) as string) : '확인 불가' }}
                      </q-badge>
                    </template>
                    <q-badge v-else color="grey" outline>확인 불가</q-badge>
                  </div>
                </div>
                <div class="col form-field">
                  <div class="field-label">{{ lifecycleDateLabel((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]), 'EoS') }}</div>
                  <div class="detail-value">{{ (detailEditing ? rowEditValues[EOS_DATE_KEY] : detailTarget.fields?.[EOS_DATE_KEY]) || '확인 불가' }}</div>
                </div>
              </div>
            </template>
            <!-- 일반: OS + EoS 정보 -->
            <template v-else>
              <div v-if="detailEditing" class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
                <div class="col-6 form-field">
                  <div class="field-label">OS 계열</div>
                  <q-select
                    v-model="rowEditOsFamily"
                    :options="Object.keys(OS_TREE)"
                    borderless dense clearable class="field-input"
                    @update:model-value="val => {
                      if (val === '기타') { rowEditValues['운영체제'] = '기타'; rowEditMajor = ''; rowEditValues['version'] = ''; return }
                      rowEditValues['운영체제'] = ''
                      rowEditMajor = ''
                      rowEditValues['version'] = ''
                    }"
                  />
                </div>
                <div class="col-6 form-field">
                  <div class="field-label">배포판</div>
                  <div v-if="rowEditOsFamily === '기타'" class="field-input field-disabled">기타</div>
                  <q-select
                    v-else
                    v-model="rowEditValues['운영체제']"
                    :options="osDistOptions(rowEditOsFamily)"
                    :disable="!rowEditOsFamily"
                    borderless dense clearable class="field-input"
                    @update:model-value="() => { rowEditMajor = ''; rowEditValues['version'] = '' }"
                  />
                </div>
                <div class="col-6 form-field">
                  <div class="field-label">메이저 버전</div>
                  <q-select
                    v-if="rowEditValues['운영체제'] && rowEditOsFamily !== '기타'"
                    v-model="rowEditMajor"
                    :options="osMajorOptions(rowEditValues['운영체제'] ?? '')"
                    borderless dense clearable class="field-input"
                    @update:model-value="val => {
                      rowEditValues['version'] = val ?? ''
                    }"
                  />
                  <div v-else class="field-input field-disabled">-</div>
                </div>
                <div class="col-6 form-field">
                  <div class="field-label">마이너 버전</div>
                  <q-select
                    v-if="rowEditMajor && osMinorOptions(rowEditValues['운영체제'] ?? '', rowEditMajor).length"
                    :model-value="osMinorOptions(rowEditValues['운영체제'] ?? '', rowEditMajor).includes(rowEditValues['version'] ?? '') ? rowEditValues['version'] : null"
                    :options="osMinorOptions(rowEditValues['운영체제'] ?? '', rowEditMajor)"
                    borderless dense clearable class="field-input"
                    @update:model-value="val => { rowEditValues['version'] = val ?? rowEditMajor }"
                  />
                  <div v-else class="field-input field-disabled">-</div>
                </div>
              </div>
              <div v-else class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
                <div class="col-6 form-field">
                  <div class="field-label">배포판</div>
                  <div class="detail-value">{{ displayValue(detailTarget.fields?.['운영체제']) }}</div>
                </div>
                <div class="col-6 form-field">
                  <div class="field-label">버전</div>
                  <div class="detail-value">{{ displayValue(detailTarget.fields?.['version']) }}</div>
                </div>
              </div>
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">EoS(서비스 종료) 여부<LifecycleReferenceButton label="EoS" :entry="assetLifecycleEvidence(detailLifecycleFields, 'eos')" /></div>
                  <div class="detail-value">
                    <template v-if="(detailEditing ? rowEditValues['운영체제'] : detailTarget.fields?.['운영체제'])">
                      <q-badge :color="(detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) ? eosStatusColor((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) as string) : 'grey'" outline>
                        {{ (detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) ? eosStatusLabel((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]) as string) : '확인 불가' }}
                      </q-badge>
                    </template>
                    <q-badge v-else color="grey" outline>확인 불가</q-badge>
                  </div>
                </div>
                <div class="col form-field">
                  <div class="field-label">{{ lifecycleDateLabel((detailEditing ? rowEditValues[EOS_STATUS_KEY] : detailTarget.fields?.[EOS_STATUS_KEY]), 'EoS') }}</div>
                  <div class="detail-value">{{ (detailEditing ? rowEditValues[EOS_DATE_KEY] : detailTarget.fields?.[EOS_DATE_KEY]) || '확인 불가' }}</div>
                </div>
              </div>
            </template>
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-4 form-field">
                <div class="field-label">{{ secondaryLifecycle(detailLifecycleFields).label }}<LifecycleGuidanceNote v-if="isVmware(detailLifecycleFields)" /><LifecycleReferenceButton v-else label="EoL" :entry="assetLifecycleEvidence(detailLifecycleFields, 'eol')" /></div>
                <div class="detail-value">
                  <q-badge v-if="isVmware(detailLifecycleFields) || detailLifecycleFields?.[EOL_STATUS_KEY]" :color="secondaryLifecycle(detailLifecycleFields).color" outline>
                    {{ secondaryLifecycle(detailLifecycleFields).statusLabel }}
                  </q-badge>
                  <span v-else>-</span>
                </div>
              </div>
              <div class="col form-field">
                <div class="field-label">{{ lifecycleDateLabel(detailLifecycleFields?.[EOL_STATUS_KEY], isVmware(detailLifecycleFields) ? 'EoTG' : 'EoL') }}</div>
                <div class="detail-value">{{ secondaryLifecycle(detailLifecycleFields).date || '-' }}</div>
              </div>
            </div>
            <CiscoSoftwareLifecycle :fields="detailLifecycleFields" :editable="detailEditing" @change="(key, value) => rowEditValues[key] = value" />
          </q-card-section>


          <!-- 도입 정보 -->
          <q-card-section class="q-py-sm">
            <div class="section-title-row">
              <span class="section-title">도입 정보</span>
            </div>
            <div class="section-divider" />
            <div class="row q-col-gutter-x-md q-col-gutter-y-md q-mt-xs">
              <div class="col-6 form-field">
                <div class="field-label">제조사</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['제조사']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['제조사']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">용도(상세)</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['용도']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['용도']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">소속부서/사업</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['소속부서']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['소속부서']) }}</div>
              </div>
              <div v-if="!isExtendedAssetCategory(detailTarget.fields?.['자산유형']) || (detailTarget.fields?.['제품명'] && detailTarget.fields['제품명'] !== detailTarget.fields['운영체제'])" class="col-6 form-field">
                <div class="field-label">제품명(모델명)</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['제품명']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['제품명']) }}</div>
              </div>
              <div class="col-12 form-field">
                <div class="field-label">사양</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['사양']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['사양']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">도입사업</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['도입사업']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['도입사업']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">납품회사</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['납품회사']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['납품회사']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">담당자</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['담당자']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['담당자']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">도입가격</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['도입가격']" type="number" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayPrice(detailTarget.fields?.['도입가격']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">도입일자(취득일자)</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['도입일자']" type="date" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['도입일자']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">수령일</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['수령일']" type="date" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['수령일']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">변경일</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['변경일']" type="date" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['변경일']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">변경사항</div>
                <q-select
                  v-if="detailEditing"
                  v-model="rowEditValues['변경사항']"
                  :options="CHANGE_TYPE_OPTIONS"
                  emit-value map-options clearable
                  borderless dense class="field-input"
                />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['변경사항']) }}</div>
              </div>
            </div>
          </q-card-section>

          <!-- 기타 정보 -->
          <q-card-section class="q-py-sm">
            <div class="section-title-row">
              <span class="section-title">기타 정보</span>
            </div>
            <div class="section-divider" />
            <div class="row q-col-gutter-x-md q-mt-xs">
              <div class="col-4 form-field">
                <div class="field-label">ISMS-P 대상 여부</div>
                <q-select v-if="detailEditing" v-model="rowEditValues[ISMS_P_KEY]" :options="ismsPOptions" emit-value map-options clearable borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.[ISMS_P_KEY]) }}</div>
              </div>
              <div class="col form-field">
                <div class="field-label">ISMS-P 비고</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['ISMS-P비고']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['ISMS-P비고']) }}</div>
              </div>
            </div>
            <template v-if="!detailTarget.fields?.['자산유형'] || detailTarget.fields?.['자산유형'] === '서버'">
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">백신 여부</div>
                  <q-select v-if="detailEditing" v-model="rowEditValues[ANTIVIRUS_KEY]" :options="antivirusOptions" emit-value map-options clearable borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.[ANTIVIRUS_KEY]) }}</div>
                </div>
                <div class="col form-field">
                  <div class="field-label">백신 비고</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['백신비고']" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['백신비고']) }}</div>
                </div>
              </div>
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">VADA 설치여부</div>
                  <q-select v-if="detailEditing" v-model="rowEditValues[VADA_KEY]" :options="vadaOptions" emit-value map-options clearable borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.[VADA_KEY]) }}</div>
                </div>
                <div class="col form-field">
                  <div class="field-label">VADA 비고</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['VADA비고']" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['VADA비고']) }}</div>
                </div>
              </div>
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">Elastic 설치여부</div>
                  <q-select v-if="detailEditing" v-model="rowEditValues[ELASTIC_KEY]" :options="elasticOptions" emit-value map-options clearable borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.[ELASTIC_KEY]) }}</div>
                </div>
              </div>
              <div class="row q-col-gutter-x-md q-mt-sm">
                <div class="col-4 form-field">
                  <div class="field-label">폐기 일정</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['폐기일정']" type="date" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['폐기일정']) }}</div>
                </div>
                <div class="col form-field">
                  <div class="field-label">폐기 관련 비고</div>
                  <q-input v-if="detailEditing" v-model="rowEditValues['폐기비고']" borderless dense class="field-input" />
                  <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['폐기비고']) }}</div>
                </div>
              </div>
            </template>
            <div class="row q-col-gutter-x-md q-mt-sm">
              <div class="col-12 form-field">
                <div class="field-label">비고</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['비고']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['비고']) }}</div>
              </div>
            </div>
          </q-card-section>

          <!-- 유지보수 -->
          <q-card-section class="q-py-sm">
            <div class="section-title-row">
              <span class="section-title">유지보수</span>
            </div>
            <div class="section-divider" />
            <div class="row q-col-gutter-x-md q-mt-xs">
              <div class="col-6 form-field">
                <div class="field-label">유지보수 계약 여부</div>
                <q-select
                  v-if="detailEditing"
                  v-model="rowEditValues['유지보수계약구분']"
                  :options="maintenanceContractOptions"
                  borderless dense emit-value map-options clearable
                  class="field-input"
                />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['유지보수계약구분']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">현 유지보수 종료일자</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['유지보수종료일자']" type="date" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['유지보수종료일자']) }}</div>
              </div>
            </div>
            <div class="row q-col-gutter-x-md q-mt-sm">
              <div class="col-6 form-field">
                <div class="field-label">유지보수 업체</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['유지보수업체']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['유지보수업체']) }}</div>
              </div>
              <div class="col-6 form-field">
                <div class="field-label">유지보수 연락처</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['유지보수연락처']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['유지보수연락처']) }}</div>
              </div>
            </div>
            <div class="row q-col-gutter-x-md q-mt-sm">
              <div class="col-12 form-field">
                <div class="field-label">유지보수 특이사항</div>
                <q-input v-if="detailEditing" v-model="rowEditValues['유지보수특이사항']" borderless dense class="field-input" />
                <div v-else class="detail-value">{{ displayValue(detailTarget.fields?.['유지보수특이사항']) }}</div>
              </div>
            </div>
          </q-card-section>
          </template>
        </q-tab-panel>

        <!-- 패널 순서를 위 탭과 맞춰 슬라이드 방향을 유지한다. -->
        <q-tab-panel v-if="canViewSystemInfo" name="system-info" class="q-pa-none">
          <AssetSystemInfo :key="detailTarget.id" :model-value="detailEditing ? rowEditSystemInfo : detailSystemInfo"
            :editing="detailEditing" :disabled="rowEditSaving" @update:model-value="value => rowEditSystemInfo = value" />
        </q-tab-panel>

        <q-tab-panel name="location" :class="isSoftwareDetail ? 'q-pa-none' : 'q-pa-md'">
          <SoftwareAssetFields v-if="isSoftwareDetail" v-model="typedAssetDetailValues" section="usage" :editing="detailEditing" :own-id="detailTarget.id" :disabled="rowEditSaving" :validated="softwareEditValidated" />
          <p v-if="isStorageDetail" class="text-caption q-mb-lg" style="color: var(--bo-muted)">장비의 물리 위치는 랙 배치도에서 관리합니다.</p>
          <div v-if="detailTarget.fields?.['자산유형'] !== '소프트웨어'" class="row q-col-gutter-x-lg q-col-gutter-y-md">
            <div class="col-6 form-field">
              <div class="field-label">위치(서버실)</div>
              <div class="detail-value">{{ displayValue(detailTarget.fields?.['위치']) || '-' }}</div>
            </div>
            <div class="col-6 form-field">
              <div class="field-label">랙</div>
              <div class="detail-value">
                <template v-if="detailTarget.fields?.['rack_no']">{{ displayValue(detailTarget.fields?.['rack_no']) }}</template>
                <span v-else class="text-grey-5">미배치</span>
              </div>
            </div>
            <div class="col-6 form-field">
              <div class="field-label">U 위치</div>
              <div class="detail-value">
                <template v-if="detailTarget.fields?.['rack_unit_no']">U{{ displayValue(detailTarget.fields?.['rack_unit_no']) }}</template>
                <span v-else>-</span>
              </div>
            </div>
          </div>
          <q-btn v-if="detailTarget.fields?.['rack_no']" flat dense no-caps color="primary" icon="grid_view"
            label="랙 배치도에서 보기" class="q-mt-md" @click="goToRack()" />
          <StorageAssetFields v-if="isStorageDetail" v-model="typedAssetDetailValues" section="location" :editing="detailEditing" :disabled="rowEditSaving" :validated="storageEditValidated" :own-id="detailTarget.id" class="storage-location-links" />
          <AssetSoftwareConnections v-if="['서버', 'VMware'].includes(String(detailTarget.fields?.['자산유형'] || '서버'))"
            :key="detailTarget.id" :asset-id="detailTarget.id" :category="String(detailTarget.fields?.['자산유형'] || '서버')"
            :asset-deleted="!!detailTarget.isDeleted" :disabled="detailEditing" @navigate="closeDetail" @updated="onLinkedSoftwareUpdated" />
        </q-tab-panel>

        <q-tab-panel name="work-documents" class="q-pa-md">
          <AssetWorkDocuments v-if="inspectionAuth.me?.isAdmin || inspectionAuth.me?.permissions?.includes('asset')" :key="detailTarget.id" :asset-id="detailTarget.id" :asset-deleted="!!detailTarget.isDeleted" @navigate="closeDetail" />
        </q-tab-panel>
        <q-tab-panel name="history" class="q-pa-md">
          <div v-if="loadingDetailHistory" class="text-grey text-center q-pa-md">불러오는 중…</div>
          <q-timeline v-else-if="detailHistory.length" color="blue-grey-4">
            <q-timeline-entry
              v-for="h in detailHistory" :key="h.id"
              :title="h.action" :subtitle="fmtHistoryDate(h.changedAt)"
            >
              <div v-if="h.source === 'import_rollback'" class="text-caption text-negative">Import 롤백</div>
              <div v-else-if="h.source === 'import'" class="text-caption text-grey-7">Excel Import</div>
              <div v-else-if="h.source === 'mcp'" class="text-caption text-grey-7">MCP 등록</div>
              <div v-if="h.action === 'CREATE'" class="text-caption">
                생성자: {{ h.changedBy || detailTarget.createdBy || '확인 불가' }}
              </div>
              <div v-else-if="h.diff && h.diff.length" class="text-caption">
                <div v-for="(d, i) in h.diff" :key="i">{{ d.path }}: {{ displayValue(d.before) }} → {{ displayValue(d.after) }}</div>
              </div>
            </q-timeline-entry>
          </q-timeline>
          <div v-else class="text-grey text-center q-pa-md">변경 이력이 없습니다.</div>
        </q-tab-panel>
        </q-tab-panels>

        <q-separator style="flex-shrink: 0;" />
        <!-- 하단: 태그(왼쪽) + 버튼(오른쪽) -->
        <div class="row items-center q-px-md q-py-sm" style="flex-shrink: 0;">
          <div class="row q-gutter-xs flex-wrap col">
            <q-select
              v-if="detailEditing"
              v-model="rowEditTags"
              use-input use-chips multiple hide-dropdown-icon
              input-debounce="0" new-value-mode="add-unique"
              borderless dense class="field-input full-width"
              placeholder="#태그 입력 후 Enter"
            />
            <q-chip
              v-else
              v-for="tag in (detailTarget.fields?.[TAGS_KEY] as string[] ?? [])"
              :key="tag"
              square dense
              color="grey-3" text-color="grey-8"
              class="detail-tag-chip"
              style="font-size: 11px; height: 20px; padding: 0 6px;"
            >#{{ tag }}</q-chip>
          </div>
          <div class="row q-gutter-xs" style="flex-shrink:0">
            <template v-if="detailEditing">
              <q-btn flat label="취소" :disable="rowEditSaving" @click="cancelDetailEdit" />
              <q-btn class="create-btn" label="저장" :loading="rowEditSaving" @click="doRowEdit" />
            </template>
            <template v-else>
              <q-btn flat label="닫기" @click="closeDetail" />
              <q-btn
                v-if="!detailTarget?.isDeleted"
                flat icon="delete" label="삭제" color="negative"
                @click="confirmDelete(detailTarget)"
              />
              <q-btn v-if="!detailTarget?.isDeleted" class="create-btn" icon="edit" label="편집" @click="openDetailEdit" />
            </template>
          </div>
        </div>
      </div>
    </q-drawer>

    <q-dialog v-model="bulkTransferDialog" persistent>
      <q-card style="width: 560px; max-width: 95vw;">
        <q-card-section class="row items-center">
          <div class="text-h6">서버 담당자 일괄 이관</div><q-space /><q-btn flat round dense icon="close" v-close-popup />
        </q-card-section>
        <q-card-section class="q-pt-none">
          <div class="text-body2 q-mb-md">선택한 {{ bulkTransferTargets.length }}개 서버의 담당자를 새 담당자로 변경합니다. 변경 이력은 자산별로 기록됩니다.</div>
          <q-select
            v-model="bulkTransferUserId" :options="bulkTransferUserOptions"
            option-label="name" option-value="id" emit-value map-options use-input fill-input hide-selected
            input-debounce="0" label="이관할 담당자 *" outlined dense
            @filter="filterBulkTransferUsers"
          >
            <template #option="scope"><q-item v-bind="scope.itemProps"><q-item-section><q-item-label>{{ scope.opt.name }}</q-item-label><q-item-label caption>{{ scope.opt.email }}<span v-if="scope.opt.team"> · {{ scope.opt.team }}</span></q-item-label></q-item-section></q-item></template>
          </q-select>
          <div class="text-caption text-grey-6 q-mt-sm">선택한 서버에 저장된 기존 담당자 값을 새 담당자로 교체합니다.</div>
          <q-list bordered separator class="q-mt-md" style="max-height: 220px; overflow-y: auto">
            <q-item v-for="server in bulkTransferTargets" :key="server.id" dense>
              <q-item-section><q-item-label>{{ server.name }}</q-item-label><q-item-label caption>{{ server.ip }} · 현재: {{ displayValue(server.fields?.['담당자']) || '미지정' }}</q-item-label></q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" v-close-popup :disable="bulkTransferring" />
          <q-btn unelevated color="primary" icon="swap_horiz" label="이관" :loading="bulkTransferring" :disable="!bulkTransferUserId || !bulkTransferTargets.length" @click="confirmBulkTransfer" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- 삭제 확인 다이얼로그 -->
    <q-dialog v-model="deleteDialog" no-backdrop-dismiss no-route-dismiss>
      <q-card style="min-width: 400px;">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6 text-negative">삭제 확인</div>
          <q-space />
          <q-btn icon="close" flat round dense v-close-popup />
        </q-card-section>
        <q-card-section v-if="deleteTarget">
          <div class="text-body2 q-mb-md">
            <span class="text-weight-bold">{{ deleteTarget.ip }}</span> /
            <span class="text-weight-bold">{{ deleteTarget.name }}</span>
            을(를) 삭제합니다.
          </div>
          <div class="field-label q-mb-xs">삭제 사유 (선택)</div>
          <q-input
            v-model="deleteReason"
            type="textarea"
            outlined
            dense
            rows="3"
            placeholder="삭제 사유를 입력하세요"
          />
        </q-card-section>
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="negative" label="삭제" :loading="actingType === 'delete'" @click="doDelete(deleteTarget!)" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- 컬럼 상세보기 다이얼로그 -->
    <q-dialog v-model="colVisDialog">
      <q-card style="min-width:460px; max-width:560px">
        <q-card-section class="row items-center q-pb-none">
          <div class="text-h6">컬럼 표시 설정</div>
          <q-space />
          <q-btn icon="close" flat round dense v-close-popup />
        </q-card-section>

        <!-- 프리셋 영역 -->
        <q-card-section class="q-pt-sm q-pb-xs">
          <div class="text-caption text-grey-7 q-mb-xs">저장된 프리셋</div>
          <div v-if="colPresets.length === 0" class="text-caption text-grey-5">저장된 프리셋이 없습니다.</div>
          <div v-else class="row q-gutter-xs flex-wrap">
            <q-chip
              v-for="p in colPresets"
              :key="p.name"
              clickable
              color="blue-1"
              text-color="blue-9"
              @click="applyPreset(p)"
            >
              {{ p.name }}
              <q-btn flat round dense icon="close" size="xs" color="grey-6" class="q-ml-xs" @click.stop="deletePreset(p.name)" />
            </q-chip>
          </div>
          <div class="row q-gutter-sm q-mt-sm items-center">
            <q-input v-model="newPresetName" outlined dense label="프리셋 이름" style="flex:1" @keyup.enter="savePreset" />
            <q-btn color="primary" label="현재 설정 저장" unelevated @click="savePreset" :disable="!newPresetName.trim()" />
          </div>
        </q-card-section>

        <q-separator />

        <q-card-section style="max-height:360px; overflow-y:auto">
          <div class="text-caption text-grey-7 q-mb-xs">드래그로 순서 변경 / 체크로 표시 여부 설정</div>
          <draggable
            v-model="tempColItems"
            item-key="key"
            handle=".drag-handle"
            ghost-class="col-item-ghost"
            :force-fallback="true"
            :scroll-sensitivity="80"
            :scroll-speed="10"
          >
            <template #item="{ element }">
              <div class="row items-center q-py-xs col-item">
                <q-icon name="drag_indicator" class="drag-handle cursor-grab text-grey-5 q-mr-xs" size="18px" />
                <q-checkbox v-model="element.visible" :label="element.label" dense />
              </div>
            </template>
          </draggable>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="전체 선택" @click="tempColItems.forEach(c => c.visible = true)" />
          <q-btn flat label="전체 해제" @click="tempColItems.forEach(c => c.visible = false)" />
          <q-btn color="primary" label="적용" @click="applyColVis" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- 자산 유형 선택 다이얼로그 (전체 탭에서 자산 추가) -->
    <q-dialog v-model="assetTypeDialog">
      <q-card style="min-width:320px">
        <q-card-section>
          <div class="text-h6">자산 유형 선택</div>
        </q-card-section>
        <q-card-section>
          <q-select
            v-model="selectedAssetType"
            :options="pendingImport ? ['전체 (Excel 기준)', ...editableAssetCategories] : editableAssetCategories"
            outlined dense label="유형 선택"
          />
          <div v-if="pendingImport && selectedAssetType === '전체 (Excel 기준)'" class="text-caption text-grey q-mt-xs">
            Excel 파일의 자산유형 컬럼값을 그대로 사용합니다
          </div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="확인" :disable="!selectedAssetType" @click="onAssetTypeConfirm" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="importHistoryDialog">
      <q-card style="width: 760px; max-width: 95vw">
        <q-card-section class="row items-center">
          <div class="text-h6 col">자산 등록 이력 및 롤백</div>
          <q-btn flat round dense icon="close" v-close-popup />
        </q-card-section>
        <q-card-section class="q-pt-none text-caption text-grey-7">
          등록 이후 변경된 자산, 랙 자산 및 배치·운영 이력이 연결된 신규 자산은 건너뜁니다. 이 기능을 적용하기 전 기록은 표시되지 않습니다.
        </q-card-section>
        <q-separator />
        <q-card-section style="max-height: 60vh; overflow-y: auto">
          <div v-if="importHistoryLoading" class="text-center q-pa-md">불러오는 중…</div>
          <div v-else-if="!importBatches.length" class="text-center text-grey q-pa-md">등록 이력이 없습니다.</div>
          <q-list v-else separator>
            <q-item v-for="batch in importBatches" :key="batch.id">
              <q-item-section>
                <q-item-label>{{ batch.filename || '이름 없는 파일' }}</q-item-label>
                <q-item-label caption>{{ batch.source === 'mcp' ? 'MCP 등록' : 'Excel Import' }} · {{ fmtHistoryDate(batch.createdAt) }} · {{ batch.createdBy }} · 처리 {{ batch.writeCount }}건</q-item-label>
                <q-item-label v-if="batch.status === 'PARTIAL'" caption class="text-warning">일부 자산을 건너뛰었습니다. 이전 결과를 확인하고 필요한 자산을 직접 수정해 주세요.</q-item-label>
                <q-expansion-item v-if="batch.lastResult?.conflicts.length" dense dense-toggle label="건너뛴 자산 보기">
                  <div v-for="item in batch.lastResult.conflicts" :key="item.assetId" class="text-caption q-py-xs">
                    {{ item.category }} · {{ item.name }}: {{ item.reason }}
                  </div>
                </q-expansion-item>
                <q-item-label v-if="batch.status === 'ROLLED_BACK'" caption>롤백 완료 · {{ fmtHistoryDate(batch.rollbackAt) }}</q-item-label>
              </q-item-section>
              <q-item-section side>
                <q-btn v-if="batch.status === 'RUNNING' || batch.status === 'FINISHED' || batch.status === 'PARTIAL'" outline color="negative" :label="batch.status === 'RUNNING' ? '중단 후 롤백' : '롤백'" :disable="importRollbackLoading || importing" @click="confirmImportRollback(batch)" />
                <span v-else-if="batch.status === 'ROLLING_BACK'" class="text-caption">롤백 중</span>
              </q-item-section>
            </q-item>
          </q-list>
        </q-card-section>
        <q-card-actions v-if="importHistoryPage > 0 || importHistoryHasMore" align="right">
          <q-btn flat label="이전" :disable="importHistoryPage === 0 || importHistoryLoading" @click="openImportHistory(importHistoryPage - 1)" />
          <span class="text-caption">{{ importHistoryPage + 1 }}페이지</span>
          <q-btn flat label="다음" :disable="!importHistoryHasMore || importHistoryLoading" @click="openImportHistory(importHistoryPage + 1)" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Import 비밀번호 다이얼로그 -->
    <q-dialog v-model="importPasswordDialog" no-backdrop-dismiss no-route-dismiss>
      <q-card style="min-width:320px">
        <q-card-section>
          <div class="text-h6">파일 비밀번호 입력</div>
          <div class="text-caption text-grey q-mt-xs">선택한 파일이 암호로 보호되어 있습니다.</div>
        </q-card-section>
        <q-card-section>
          <q-input
            v-model="importPassword"
            :type="importPasswordVisible ? 'text' : 'password'"
            outlined dense autofocus
            label="비밀번호"
            @keyup.enter="importPassword && onImportPasswordConfirm()"
          >
            <template #append>
              <q-icon
                :name="importPasswordVisible ? 'visibility_off' : 'visibility'"
                class="cursor-pointer"
                @click="importPasswordVisible = !importPasswordVisible"
              />
            </template>
          </q-input>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" @click="importPasswordDialog = false; importPassword = ''" />
          <q-btn color="primary" label="확인" :disable="!importPassword" @click="onImportPasswordConfirm" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <!-- Import 결과 다이얼로그 (실패 / 건너뜀) -->
    <q-dialog v-model="importFailDialog" no-backdrop-dismiss no-route-dismiss>
      <q-card style="min-width: min(900px, 92vw); max-height: 80vh; display: flex; flex-direction: column;">
        <q-card-section class="row items-center q-pb-sm" style="flex-shrink:0">
          <q-icon name="assignment_late" color="warning" size="sm" class="q-mr-sm" />
          <div class="text-h6">Import 처리 결과</div>
          <q-space />
          <q-btn icon="close" flat round dense v-close-popup />
        </q-card-section>

        <!-- 탭 -->
        <q-tabs v-model="importResultTab" dense align="left" class="q-px-md" style="flex-shrink:0">
          <q-tab name="failed" icon="error_outline" label="실패">
            <q-badge v-if="importFailedRows.filter(r => !r.retrySuccess).length" color="negative" floating>
              {{ importFailedRows.filter(r => !r.retrySuccess).length }}
            </q-badge>
          </q-tab>
          <q-tab name="skipped" icon="skip_next" label="건너뜀">
            <q-badge v-if="importSkippedRows.length" color="grey-6" floating>
              {{ importSkippedRows.length }}
            </q-badge>
          </q-tab>
          <q-tab name="separate" icon="add_circle_outline" label="별도 저장">
            <q-badge v-if="duplicateSkippedRows.length" color="teal" floating>
              {{ duplicateSkippedRows.length }}
            </q-badge>
          </q-tab>
        </q-tabs>

        <q-separator style="flex-shrink:0" />

        <div style="flex:1; overflow-y:auto;">
          <!-- 실패 탭 -->
          <q-tab-panels v-model="importResultTab" animated>
            <q-tab-panel name="failed" class="q-pa-none">
              <div v-if="importFailedRows.length === 0" class="q-pa-md text-grey-6 text-center">실패 항목이 없습니다.</div>
              <div v-else class="text-caption text-grey-6 q-px-md q-pt-sm q-pb-xs">
                Import 중 오류가 발생한 항목입니다. 수정하거나 재시도할 수 있습니다.
              </div>
              <q-list separator>
                <q-item
                  v-for="(row, idx) in importFailedRows"
                  :key="idx"
                  class="q-pa-sm"
                  :class="row.retrySuccess ? 'bg-green-1' : ''"
                >
                  <!-- 읽기 모드 -->
                  <template v-if="failEditIdx !== idx">
                    <q-item-section>
                      <div class="row items-center q-gutter-xs flex-wrap">
                        <q-badge color="grey-5" :label="`${row.rowIndex}행`" />
                        <q-badge :color="row.isNew ? 'blue' : 'orange'" :label="row.isNew ? '신규' : '업데이트'" />
                        <span class="text-mono text-weight-medium">{{ row.ip }}</span>
                        <span class="text-grey-7 q-ml-xs">{{ row.name }}</span>
                        <q-badge v-if="!row.retrySuccess" color="negative" outline class="q-ml-sm">{{ row.error }}</q-badge>
                        <q-badge v-else color="positive" label="성공" class="q-ml-sm" />
                      </div>
                      <!-- 충돌 레코드 비교표 -->
                      <template v-if="!row.retrySuccess && row.conflictWith">
                        <div class="text-caption text-blue-grey-7 q-mt-sm q-mb-xs">겹치는 기존 레코드 비교</div>
                        <table class="conflict-diff-table">
                          <thead><tr><th>필드</th><th>기존 값</th><th>Import 값</th></tr></thead>
                          <tbody>
                            <tr :class="row.conflictWith.ip !== row.ip ? 'diff-row' : ''">
                              <td>IP</td><td>{{ row.conflictWith.ip || '—' }}</td><td>{{ row.ip || '—' }}</td>
                            </tr>
                            <tr :class="row.conflictWith.name !== row.name ? 'diff-row' : ''">
                              <td>HostName</td><td>{{ row.conflictWith.name || '—' }}</td><td>{{ row.name || '—' }}</td>
                            </tr>
                            <tr
                              v-for="k in [...new Set([...Object.keys(row.conflictWith.fields ?? {}), ...Object.keys(row.fields)])]"
                              :key="k"
                              :class="String(row.conflictWith.fields?.[k] ?? '') !== String(row.fields[k] ?? '') ? 'diff-row' : ''"
                            >
                              <td>{{ fieldLabel(k) }}</td>
                              <td>{{ row.conflictWith.fields?.[k] ?? '—' }}</td>
                              <td>{{ row.fields[k] ?? '—' }}</td>
                            </tr>
                          </tbody>
                        </table>
                      </template>
                    </q-item-section>
                    <q-item-section side style="align-self:flex-start; padding-top:4px">
                      <div v-if="!row.retrySuccess" class="column q-gutter-xs">
                        <q-btn v-if="row.conflictWith" dense unelevated color="orange-8" size="sm" icon="save" label="강제 저장" :loading="row.retrying" @click="forceApplyFailed(idx)" />
                        <q-btn dense flat size="sm" icon="edit" label="수정" @click="openFailEdit(idx)" />
                        <q-btn dense flat size="sm" icon="refresh" label="재시도" :loading="row.retrying" @click="retryFailRow(idx)" />
                      </div>
                      <q-icon v-else name="check_circle" color="positive" size="sm" />
                    </q-item-section>
                  </template>

                  <!-- 편집 모드 -->
                  <template v-else>
                    <q-item-section>
                      <div class="row q-gutter-sm q-mb-sm">
                        <q-input v-model="failEditForm.ip" label="IP" dense outlined style="min-width:150px" />
                        <q-input v-model="failEditForm.name" label="HostName" dense outlined style="min-width:150px" />
                      </div>
                      <div class="row q-gutter-sm flex-wrap">
                        <q-input
                          v-for="k in Object.keys(failEditForm.fields)"
                          :key="k"
                          v-model="failEditForm.fields[k]"
                          :label="fieldLabel(k)"
                          dense outlined style="min-width:140px; flex: 1 1 140px"
                        />
                      </div>
                    </q-item-section>
                    <q-item-section side style="align-self:flex-start; padding-top:4px">
                      <div class="column q-gutter-xs">
                        <q-btn dense unelevated color="primary" size="sm" icon="refresh" label="저장 후 재시도" :loading="failEditSaving" @click="saveAndRetry(idx)" />
                        <q-btn dense flat size="sm" icon="close" label="취소" @click="failEditIdx = -1" />
                      </div>
                    </q-item-section>
                  </template>
                </q-item>
              </q-list>
            </q-tab-panel>

            <!-- 건너뜀 탭 -->
            <q-tab-panel name="skipped" class="q-pa-none">
              <div v-if="importSkippedRows.length === 0" class="q-pa-md text-grey-6 text-center">건너뜀 항목이 없습니다.</div>
              <div v-else class="text-caption text-grey-6 q-px-md q-pt-sm q-pb-xs">
                필수 값이 없어 건너뛰어진 항목입니다. 수정 후 재시도할 수 있습니다.
              </div>
              <q-list separator>
                <q-item
                  v-for="(row, idx) in importSkippedRows"
                  :key="idx"
                  class="q-pa-sm"
                  :class="row.retrySuccess ? 'bg-green-1' : ''"
                >
                  <!-- 읽기 모드 -->
                  <template v-if="skipEditIdx !== idx">
                    <q-item-section>
                      <!-- 행 번호 + IP + HostName -->
                      <div class="row items-center q-gutter-xs flex-wrap q-mb-xs">
                        <q-badge color="grey-5" :label="`${row.rowIndex}행`" />
                        <span v-if="row.ip" class="text-mono text-weight-medium">{{ row.ip }}</span>
                        <span v-else class="text-grey-5 text-italic text-caption">IP 없음</span>
                        <span v-if="row.name" class="text-grey-7">{{ row.name }}</span>
                        <q-badge v-if="row.retrySuccess" color="positive" label="성공" />
                      </div>
                      <!-- 상세 이유 -->
                      <div v-if="!row.retrySuccess" class="row items-start q-gutter-xs">
                        <q-icon name="info" color="warning" size="14px" class="q-mt-xs" style="flex-shrink:0" />
                        <span class="text-caption text-orange-9">{{ row.reason }}</span>
                      </div>
                      <!-- 충돌 레코드 비교표 -->
                      <template v-if="!row.retrySuccess && row.conflictWith">
                        <div class="text-caption text-blue-grey-7 q-mt-sm q-mb-xs">겹치는 기존 레코드 비교</div>
                        <table class="conflict-diff-table">
                          <thead><tr><th>필드</th><th>기존 값</th><th>Import 값</th></tr></thead>
                          <tbody>
                            <tr v-if="row.ip || row.conflictWith.ip" :class="row.conflictWith.ip !== row.ip ? 'diff-row' : ''">
                              <td>IP</td><td>{{ row.conflictWith.ip || '—' }}</td><td>{{ row.ip || '—' }}</td>
                            </tr>
                            <tr :class="row.conflictWith.name !== row.name ? 'diff-row' : ''">
                              <td>HostName</td><td>{{ row.conflictWith.name || '—' }}</td><td>{{ row.name || '—' }}</td>
                            </tr>
                            <tr
                              v-for="k in [...new Set([...Object.keys(row.conflictWith.fields ?? {}), ...Object.keys(row.rawData).filter(k2 => k2 !== 'ip' && k2 !== 'name')])]"
                              :key="k"
                              :class="String(row.conflictWith.fields?.[k] ?? '') !== String(row.rawData[k] ?? '') ? 'diff-row' : ''"
                            >
                              <td>{{ fieldLabel(k) }}</td>
                              <td>{{ row.conflictWith.fields?.[k] ?? '—' }}</td>
                              <td>{{ row.rawData[k] ?? '—' }}</td>
                            </tr>
                          </tbody>
                        </table>
                      </template>
                      <!-- 원본 데이터 (충돌 없을 때만) -->
                      <div v-if="!row.retrySuccess && !row.conflictWith && Object.keys(row.rawData).length > 0" class="q-mt-xs row q-gutter-xs flex-wrap">
                        <q-chip
                          v-for="(val, key) in row.rawData"
                          :key="key"
                          dense square size="sm" color="grey-2" text-color="grey-8"
                        >
                          <span class="text-weight-medium q-mr-xs">{{ fieldLabel(String(key)) }}:</span>{{ val }}
                        </q-chip>
                      </div>
                    </q-item-section>
                    <q-item-section side style="align-self:flex-start; padding-top:4px">
                      <div v-if="!row.retrySuccess" class="column q-gutter-xs">
                        <q-btn v-if="row.conflictWith" dense unelevated color="orange-8" size="sm" icon="save" label="강제 저장" :loading="row.retrying" @click="forceApplySkip(idx)" />
                        <q-btn dense flat size="sm" icon="edit" label="수정" @click="openSkipEdit(idx)" />
                        <q-btn dense flat size="sm" icon="refresh" label="재시도" :loading="row.retrying" @click="retrySkipRow(idx)" />
                      </div>
                      <q-icon v-else name="check_circle" color="positive" size="sm" />
                    </q-item-section>
                  </template>

                  <!-- 편집 모드 -->
                  <template v-else>
                    <q-item-section>
                      <div class="row q-gutter-sm q-mb-sm">
                        <q-input v-model="skipEditForm.ip" label="IP" dense outlined style="min-width:150px" />
                        <q-input v-model="skipEditForm.name" label="HostName" dense outlined style="min-width:150px" />
                      </div>
                      <div class="row q-gutter-sm flex-wrap">
                        <q-input
                          v-for="k in Object.keys(skipEditForm.fields)"
                          :key="k"
                          v-model="skipEditForm.fields[k]"
                          :label="fieldLabel(String(k))"
                          dense outlined style="min-width:140px; flex: 1 1 140px"
                        />
                      </div>
                    </q-item-section>
                    <q-item-section side style="align-self:flex-start; padding-top:4px">
                      <div class="column q-gutter-xs">
                        <q-btn dense unelevated color="primary" size="sm" icon="refresh" label="저장 후 재시도" :loading="skipEditSaving" @click="saveAndRetrySkip(idx)" />
                        <q-btn dense flat size="sm" icon="close" label="취소" @click="skipEditIdx = -1" />
                      </div>
                    </q-item-section>
                  </template>
                </q-item>
              </q-list>
            </q-tab-panel>

            <!-- 별도 저장 탭 -->
            <q-tab-panel name="separate" class="q-pa-none">
              <div v-if="duplicateSkippedRows.length === 0" class="q-pa-md text-grey-6 text-center">별도 저장할 중복 항목이 없습니다.</div>
              <div v-else class="text-caption text-grey-6 q-px-md q-pt-sm q-pb-xs">
                중복으로 건너뛰어진 항목을 새 레코드로 별도 저장합니다. 자산번호가 겹치면 비워두거나 수정 후 저장하세요.
              </div>
              <q-list separator>
                <q-item
                  v-for="(row, idx) in duplicateSkippedRows"
                  :key="idx"
                  class="q-pa-sm"
                  :class="row.separateSaved ? 'bg-green-1' : ''"
                >
                  <template v-if="separateEditIdx !== idx">
                    <q-item-section>
                      <div class="row items-center q-gutter-xs flex-wrap q-mb-xs">
                        <q-badge color="grey-5" :label="`${row.rowIndex}행`" />
                        <span v-if="row.ip" class="text-mono text-weight-medium">{{ row.ip }}</span>
                        <span v-else class="text-grey-5 text-italic text-caption">IP 없음</span>
                        <span v-if="row.name" class="text-grey-7">{{ row.name }}</span>
                        <q-badge v-if="row.separateSaved" color="positive" label="저장됨" />
                        <q-badge v-if="row.separateError" color="negative" outline :label="row.separateError" />
                      </div>
                      <div class="row items-start q-gutter-xs q-mb-xs">
                        <q-icon name="info" color="grey-5" size="14px" class="q-mt-xs" style="flex-shrink:0" />
                        <span class="text-caption text-grey-7">{{ row.reason }}</span>
                      </div>
                      <!-- 원본 데이터 칩 -->
                      <div class="row q-gutter-xs flex-wrap">
                        <q-chip
                          v-for="(val, key) in row.rawData"
                          :key="key"
                          dense square size="sm" color="grey-2" text-color="grey-8"
                        >
                          <span class="text-weight-medium q-mr-xs">{{ fieldLabel(String(key)) }}:</span>{{ val }}
                        </q-chip>
                      </div>
                    </q-item-section>
                    <q-item-section side style="align-self:flex-start; padding-top:4px">
                      <div v-if="!row.separateSaved" class="column q-gutter-xs">
                        <q-btn dense unelevated color="teal" size="sm" icon="add_circle_outline" label="별도 저장" :loading="row.separateSaving" @click="saveDuplicateAsNew(idx)" />
                        <q-btn dense flat size="sm" icon="edit" label="수정 후 저장" @click="openSeparateEdit(idx)" />
                      </div>
                      <q-icon v-else name="check_circle" color="positive" size="sm" />
                    </q-item-section>
                  </template>

                  <!-- 편집 모드 -->
                  <template v-else>
                    <q-item-section>
                      <div class="row q-gutter-sm q-mb-sm">
                        <q-input v-model="separateEditForm.ip" label="IP" dense outlined style="min-width:150px" />
                        <q-input v-model="separateEditForm.name" label="HostName" dense outlined style="min-width:150px" />
                      </div>
                      <div class="row q-gutter-sm flex-wrap">
                        <q-input
                          v-for="k in Object.keys(separateEditForm.fields)"
                          :key="k"
                          v-model="separateEditForm.fields[k]"
                          :label="fieldLabel(k)"
                          dense outlined style="min-width:140px; flex: 1 1 140px"
                        />
                      </div>
                    </q-item-section>
                    <q-item-section side style="align-self:flex-start; padding-top:4px">
                      <div class="column q-gutter-xs">
                        <q-btn dense unelevated color="teal" size="sm" icon="add_circle_outline" label="별도 저장" :loading="row.separateSaving" @click="saveSeparateEdit(idx)" />
                        <q-btn dense flat size="sm" icon="close" label="취소" @click="separateEditIdx = -1" />
                      </div>
                    </q-item-section>
                  </template>
                </q-item>
              </q-list>
            </q-tab-panel>
          </q-tab-panels>
        </div>

        <q-separator style="flex-shrink:0" />
        <q-card-actions align="right" style="flex-shrink:0">
          <q-btn
            v-if="importResultTab === 'failed' && importFailedRows.length > 0"
            flat icon="refresh" label="전체 재시도"
            :loading="retryingAll"
            :disable="importFailedRows.every(r => r.retrySuccess)"
            @click="retryAllFailed"
          />
          <q-btn flat label="닫기" v-close-popup />
        </q-card-actions>
      </q-card>
    </q-dialog>
    </template>
  </q-page>
</template>

<script setup lang="ts">
import CiscoSoftwareLifecycle from 'src/components/CiscoSoftwareLifecycle.vue'
import LifecycleReferenceButton from 'src/components/asset/LifecycleReferenceButton.vue'
import { assetLifecycleEvidence } from 'src/services/lifecycleReferences'
import { computed, nextTick, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate, useRoute, useRouter } from 'vue-router'
import { useAuthStore } from 'stores/auth'
import AssetWorkDocuments from 'src/components/asset/AssetWorkDocuments.vue'
import AssetSystemInfo from 'src/components/asset/AssetSystemInfo.vue'
import { copySystemInformation, systemInformationError, systemInformationPayload } from 'src/types/assetSystemInfo'
import * as XLSX from 'xlsx'
import { useQuasar, type QTableProps } from 'quasar'
import draggable from 'vuedraggable'
import { api } from 'boot/axios'
import RackManagementPage from 'src/components/rack/RackManagementPage.vue'

import type { ServerAsset, AssetHistory, FieldsMap, FieldValue, EosActionStatus } from 'src/types/assets'
import { EOS_STATUS_KEY, EOS_DATE_KEY } from 'src/types/assets'
import { fetchEosMap } from 'src/services/eosData'
import { OS_TREE } from 'src/constants/osVersions'
import LifecycleGuidanceNote from 'src/components/asset/LifecycleGuidanceNote.vue'
import { normalizeVmware, getVmwareGuidanceDate, getVmwareGuidanceStatus } from 'src/services/vmwareLifecycle'
import { DBMS_TREE } from 'src/constants/dbmsVersions'
import {
  detectOsFamily, resolveDistName, osDistOptions, osMajorOptions, osMinorOptions, detectOsMajor,
  getAutoEos, getNetworkEos,
} from 'src/services/eosDetection'

import { listServers, createServer, patchServer, deleteServer, restoreServer, purgeServer, getServerHistory } from 'src/services/assets'
import { listPmUsers, type PmUser } from 'src/services/pm/users'
import { envCategoryService } from 'src/services/envCategory'
import { eolStatusColor, eolStatusLabel, getAutoEol } from 'src/services/eolData'
import { useMenuStore } from 'src/stores/menus'
import {
  ANTIVIRUS_KEY, ELASTIC_KEY, EOL_DATE_KEY, EOL_STATUS_KEY, ISMS_P_KEY, TAGS_KEY, VADA_KEY,
  assetProductLabel, isExtendedAssetCategory, isFreeformAssetProduct,
} from './assetKeys'
import { assetCategories, editableAssetCategories } from 'src/services/assetLinks'
import { CATEGORY_TEMPLATE_COLS, type TemplateCol } from './assetTemplateColumns'
import AssetCategoryFormDialog from 'src/components/asset/AssetCategoryFormDialog.vue'
import SoftwareAssetFields from 'src/components/asset/SoftwareAssetFields.vue'
import StorageAssetFields from 'src/components/asset/StorageAssetFields.vue'
import { STORAGE_FORM_FIELDS, STORAGE_IDENTITY, storageErrors, storageTextFields, storageCapacityText, storageRecordName, storageFormIdentity } from 'src/utils/storageAssetForm'
import { SOFTWARE_FORM_FIELDS, SOFTWARE_PRODUCT, softwareCategoryLabel, softwareErrors, softwareTextFields } from 'src/utils/softwareAssetForm'
import AssetSoftwareConnections from 'src/components/asset/AssetSoftwareConnections.vue'
import { ALL_DETAIL_FIELDS, DETAIL_FIELD_KEYS, LINKED_ASSET_KEY, STORAGE_TYPES, detailEditValue, detailPayload } from 'src/utils/assetTypeDetails'

const vadaOptions = [
  { label: 'O', value: 'O' },
  { label: 'X', value: 'X' },
]
const elasticOptions = vadaOptions
const antivirusOptions = [
  { label: 'O', value: 'O' },
  { label: 'X', value: 'X' },
]
const maintenanceContractOptions = antivirusOptions
const ismsPOptions = [
  { label: 'O', value: 'O' },
  { label: 'X', value: 'X' },
]
import { getErrorMessage } from 'src/utils/http/error'
import { displayValue } from 'src/utils/format/value'

function displayPrice(v: unknown): string {
  if (v === null || v === undefined || v === '') return '-'
  const n = Number(v)
  if (!isNaN(n)) return n.toLocaleString()
  // eslint-disable-next-line @typescript-eslint/no-base-to-string
  return String(v)
}

function formatCell(col: unknown, value: unknown): string {
  const c = col as { format?: (v: unknown) => string }
  return c.format ? c.format(value) : displayValue(value)
}
import { parseSmartValue } from 'src/utils/parse/smartValue'
import { formatKst, isDateSoon } from 'src/utils/time/kst'
import { eosStatusColor, eosStatusLabel, normalizeEosStatus } from 'src/utils/rules/eos'

const $q = useQuasar()
const route = useRoute()
const router = useRouter()
const menuStore = useMenuStore()
const inspectionAuth = useAuthStore()

// 사이드바 자산 하위 메뉴와 같은 순서로 카테고리 탭을 표시한다.
// 메뉴 데이터가 아직 로드되지 않은 최초 렌더링에서는 기본 순서를 사용한다.
const DEFAULT_ASSET_CATEGORY_TABS = ['전체', ...assetCategories]
const ASSET_CATEGORY_SET = new Set(DEFAULT_ASSET_CATEGORY_TABS)
const assetCategoryTabs = computed(() => {
  const assetMenu = menuStore.sidebarMenus.find((menu) => menu.slug === 'asset')
  const submenus = assetMenu?.submenus ?? []
  if (!submenus.length) return DEFAULT_ASSET_CATEGORY_TABS

  let ordered = [...submenus]
  if (assetMenu?.subOrder?.length) {
    const orderMap = new Map(assetMenu.subOrder.map((link, index) => [link, index]))
    ordered = [
      ...ordered
        .filter((submenu) => orderMap.has(submenu.link))
        .sort((a, b) => (orderMap.get(a.link) ?? Infinity) - (orderMap.get(b.link) ?? Infinity)),
      ...ordered.filter((submenu) => !orderMap.has(submenu.link)),
    ]
  }

  const tabs = ordered.map((submenu) => submenu.title).filter((title) => ASSET_CATEGORY_SET.has(title))
  return tabs.length ? tabs : DEFAULT_ASSET_CATEGORY_TABS
})

function selectCategoryTab(v: string) {
  const query = { ...route.query }
  if (v === '전체') delete query.category
  else query.category = v
  clearStatusFilters()
  void router.push({ query })
}

const category = computed(() => (route.query.category as string) || '')


watch(category, () => { void load() })
watch(() => route.query.assetId, id => {
  const linked = rows.value.find(r => r.id === id)
  if (linked) void openDetailView(linked)
}, { flush: 'post' })

const eosSoonDays = 90

// 표준 필드 키 순서 정의 (데이터에 없어도 표시 순서 보장)
const PREFERRED_FIELD_KEYS = [
  '상태',
  'rack_no',
  'rack_unit_no',
  '구분',
  '자산번호',
  '자산관리번호',
  'SN',
  '서버명',
  '설명',
  '운영체제',
  'version',
  '제조사',
  '수량',
  '용도',
  '소속부서',
  '위치',
  EOS_STATUS_KEY,
  EOS_DATE_KEY,
  EOL_STATUS_KEY,
  EOL_DATE_KEY,
  ISMS_P_KEY,
  'ISMS-P비고',
  VADA_KEY,
  'VADA비고',
  ELASTIC_KEY,
  ANTIVIRUS_KEY,
  '백신비고',
  '폐기일정',
  '폐기비고',
  '제품명',
  '사양',
  '도입사업',
  '납품회사',
  '담당자',
  '도입가격',
  '도입일자',
  '수령일',
  '변경일',
  '변경사항',
  '유지보수계약구분',
  '유지보수종료일자',
  '유지보수업체',
  '유지보수연락처',
  '유지보수특이사항',
  '비고',
]

// 필드 키 → 표시 레이블 매핑
function fieldLabel(key: string): string {
  if (key === '운영체제' && isFreeformAssetProduct(category.value)) return assetProductLabel(category.value)
  if (category.value === 'VMware') {
    if (key === EOL_STATUS_KEY) return 'EoTG 여부'
    if (key === EOL_DATE_KEY) return 'EoTG 기간'
  }
  return FIELD_LABEL_MAP[key] ?? key
}

const FIELD_LABEL_MAP: Record<string, string> = {
  ...Object.fromEntries(ALL_DETAIL_FIELDS.flatMap(f => [[f.key, f.label], ...(f.unitKey ? [[f.unitKey, `${f.label} 단위`]] : [])])),
  [LINKED_ASSET_KEY]: '연결 자산 ID',
  '상태': '상태',
  rack_no: 'RackNo.',
  rack_unit_no: 'Rack Unit No.',
  '구분': '구분',
  '자산번호': '자산번호',
  '자산관리번호': '자산관리번호',
  'SN': 'SN',
  '서버명': '자산명',
  '설명': '설명',
  '운영체제': '운영체제',
  version: 'Version',
  '제조사': '제조사',
  '수량': '수량',
  '용도': '용도(상세)',
  '소속부서': '소속부서/사업',
  '위치': '위치',
  [EOS_STATUS_KEY]: 'EoS(서비스 종료) 여부',
  [EOS_DATE_KEY]: 'EoS 서비스 종료일',
  [EOL_STATUS_KEY]: 'EoL 여부',
  [EOL_DATE_KEY]: 'EoL 기간',
  [ISMS_P_KEY]: 'ISMS-P 대상 여부',
  'ISMS-P비고': 'ISMS-P 비고',
  [VADA_KEY]: 'VADA 설치여부',
  'VADA비고': 'VADA 비고',
  [ELASTIC_KEY]: 'Elastic 설치여부',
  [ANTIVIRUS_KEY]: '백신 여부',
  '백신비고': '백신 비고',
  '폐기일정': '폐기 일정',
  '폐기비고': '폐기 관련 비고',
  '제품명': '제품명(모델명)',
  '사양': '사양',
  '도입사업': '도입사업',
  '납품회사': '납품회사',
  '담당자': '담당자',
  '도입가격': '도입가격',
  '도입일자': '도입일자(취득일자)',
  '수령일': '수령일',
  '변경일': '변경일',
  '변경사항': '변경사항(신규/변경/폐기)',
  '유지보수계약구분': '유지보수 계약 여부',
  '유지보수종료일자': '현 유지보수 종료일자',
  '유지보수업체': '유지보수 업체',
  '유지보수연락처': '유지보수 연락처',
  '유지보수특이사항': '유지보수 특이사항',
  [TAGS_KEY]: '태그',
  '비고': '비고',
}

const CHANGE_TYPE_OPTIONS = [
  { label: '신규', value: '신규' },
  { label: '변경', value: '변경' },
  { label: '폐기', value: '폐기' },
]

const loading = ref(false)
const rows = ref<ServerAsset[]>([])
// 휴지통 뷰: 삭제된(soft-deleted) 자산만 모아 복원/영구삭제하는 화면.
const trashView = ref(false)

watch(trashView, () => {
  selectedIds.value = new Set()
})

const filter = ref('')
const filterCol = ref<string | null>(null)
const includedStatusFilters = ref<string[]>([])
const excludedStatusFilters = ref<string[]>([])
const advancedFilterOpen = ref(false)
const advancedFilters = reactive({
  locations: [] as string[] | null,
  departments: [] as string[] | null,
  manufacturers: [] as string[] | null,
  operatingSystems: [] as string[] | null,
  managers: [] as string[] | null,
  tags: [] as string[] | null,
  eosStatuses: [] as EosFilterStatus[] | null,
  acquiredFrom: null as string | null,
  acquiredTo: null as string | null,
})
const tableSortKey = ref('ip')

type AdvancedFilterKey = keyof typeof advancedFilters | 'acquiredDate'
type EosFilterStatus = EosActionStatus | 'UNKNOWN'
const EOS_FILTER_OPTIONS: Array<{ label: string; value: EosFilterStatus }> = [
  { label: '지원 기간 중', value: 'ACTIVE' },
  { label: '보안 유지보수 중', value: 'MAINTENANCE' },
  { label: '세부 버전 확인 필요', value: 'VERSION_REQUIRED' },
  { label: '근거 확인 필요', value: 'REVIEW_REQUIRED' },
  { label: 'EoS 지남', value: 'EOS' },
  { label: '확인 불가', value: 'UNKNOWN' },
]

function eosFilterLabel(status: EosFilterStatus): string {
  return status === 'UNKNOWN' ? '확인 불가' : eosStatusLabel(status)
}

function eosBannerClass(status: unknown): string {
  if (typeof status === 'string' && status.toUpperCase() === 'O') return 'eos-banner--eos'
  const normalized = normalizeEosStatus(status)
  if (normalized === 'EOS') return 'eos-banner--eos'
  if (normalized === 'MAINTENANCE') return 'eos-banner--maintenance'
  if (normalized === 'VERSION_REQUIRED' || normalized === 'REVIEW_REQUIRED') return 'eos-banner--warning'
  return 'eos-banner--active'
}

function lifecycleDateLabel(status: unknown, prefix = ''): string {
  const label = typeof status === 'string' && status.toUpperCase() === 'VERSION_REQUIRED'
    ? '종료 일자 (메이저 버전 기준)'
    : '종료 일자'
  return prefix ? `${prefix} ${label}` : label
}

function filterSelectionDisplay(values: readonly string[] | null): string {
  if (!values?.length) return ''
  if (values.length === 1) return values[0] ?? ''
  return `${values[0]} 외 ${values.length - 1}개`
}

function facetOptions(key: string, arrayItems = false): string[] {
  const values = new Set<string>()
  for (const row of rows.value) {
    if (row.isDeleted) continue
    const raw = row.fields?.[key]
    if (arrayItems && Array.isArray(raw)) {
      raw.forEach((value) => {
        if (typeof value === 'string' && value.trim()) values.add(value.trim())
      })
      continue
    }
    if ((typeof raw === 'string' || typeof raw === 'number') && String(raw).trim()) {
      values.add(String(raw).trim())
    }
  }
  return [...values].sort((a, b) => a.localeCompare(b, 'ko', { numeric: true }))
}

const locationFilterOptions = computed(() => facetOptions('위치'))
const departmentFilterOptions = computed(() => facetOptions('소속부서'))
const manufacturerFilterOptions = computed(() => facetOptions('제조사'))
const operatingSystemFilterOptions = computed(() => facetOptions('운영체제'))
const managerFilterOptions = computed(() => facetOptions('담당자'))
const tagFilterOptions = computed(() => facetOptions(TAGS_KEY, true))

const advancedFilterCount = computed(() => [
  advancedFilters.locations?.length,
  advancedFilters.departments?.length,
  advancedFilters.manufacturers?.length,
  advancedFilters.operatingSystems?.length,
  advancedFilters.managers?.length,
  advancedFilters.tags?.length,
  advancedFilters.eosStatuses?.length,
  advancedFilters.acquiredFrom || advancedFilters.acquiredTo,
].filter(Boolean).length)
const advancedDateInvalid = computed(() => !!(
  advancedFilters.acquiredFrom
  && advancedFilters.acquiredTo
  && advancedFilters.acquiredFrom > advancedFilters.acquiredTo
))

const advancedFilterChips = computed(() => {
  const chips: Array<{ key: AdvancedFilterKey; label: string; value: string }> = []
  const addMulti = (key: AdvancedFilterKey, label: string, values: string[] | null) => {
    if (values?.length) chips.push({ key, label, value: values.join(', ') })
  }
  addMulti('locations', '위치', advancedFilters.locations)
  addMulti('departments', '소속부서/사업', advancedFilters.departments)
  addMulti('manufacturers', '제조사', advancedFilters.manufacturers)
  addMulti('operatingSystems', '운영체제/기종', advancedFilters.operatingSystems)
  addMulti('managers', '담당자', advancedFilters.managers)
  addMulti('tags', '태그', advancedFilters.tags)
  if (advancedFilters.eosStatuses?.length) {
    chips.push({
      key: 'eosStatuses',
      label: 'EoS(서비스 종료) 여부',
      value: advancedFilters.eosStatuses.map(eosFilterLabel).join(', '),
    })
  }
  if (advancedFilters.acquiredFrom || advancedFilters.acquiredTo) {
    chips.push({
      key: 'acquiredDate',
      label: '도입일자',
      value: `${advancedFilters.acquiredFrom || '처음'} ~ ${advancedFilters.acquiredTo || '현재'}`,
    })
  }
  return chips
})

function clearAdvancedFilter(key: AdvancedFilterKey) {
  switch (key) {
    case 'locations': advancedFilters.locations = []; break
    case 'departments': advancedFilters.departments = []; break
    case 'manufacturers': advancedFilters.manufacturers = []; break
    case 'operatingSystems': advancedFilters.operatingSystems = []; break
    case 'managers': advancedFilters.managers = []; break
    case 'tags': advancedFilters.tags = []; break
    case 'eosStatuses': advancedFilters.eosStatuses = []; break
    case 'acquiredDate':
      advancedFilters.acquiredFrom = null
      advancedFilters.acquiredTo = null
      break
    case 'acquiredFrom': advancedFilters.acquiredFrom = null; break
    case 'acquiredTo': advancedFilters.acquiredTo = null; break
  }
}

function clearAdvancedFilters() {
  Object.assign(advancedFilters, {
    locations: [], departments: [], manufacturers: [],
    operatingSystems: [], managers: [], tags: [], eosStatuses: [],
    acquiredFrom: null, acquiredTo: null,
  })
}

// 상태 요약 (정상(비삭제) 자산 기준)
const statusSummary = computed(() => {
  const c: Record<string, number> = { 운영: 0, 점검: 0, 미사용: 0, 폐기예정: 0, 폐기: 0 }
  for (const r of rows.value) {
    if (r.isDeleted) continue
    const s = (r.fields?.['상태'] as string) ?? ''
    if (s in c) c[s]!++
  }
  return c
})
const visibleTotal = computed(() => rows.value.filter((r) => !r.isDeleted).length)
const deletedCount = computed(() => rows.value.filter((r) => r.isDeleted).length)
function toggleStatusFilter(s: string) {
  const includedIndex = includedStatusFilters.value.indexOf(s)
  if (includedIndex >= 0) {
    includedStatusFilters.value.splice(includedIndex, 1)
    excludedStatusFilters.value.push(s)
    return
  }
  const excludedIndex = excludedStatusFilters.value.indexOf(s)
  if (excludedIndex >= 0) {
    excludedStatusFilters.value.splice(excludedIndex, 1)
    return
  }
  includedStatusFilters.value.push(s)
}
function removeStatusFilter(s: string, mode: 'included' | 'excluded') {
  const target = mode === 'included' ? includedStatusFilters : excludedStatusFilters
  target.value = target.value.filter((status) => status !== s)
}
function clearStatusFilters() {
  includedStatusFilters.value = []
  excludedStatusFilters.value = []
}

const hasActiveFilters = computed(
  () => !!(
    includedStatusFilters.value.length
    || excludedStatusFilters.value.length
    || filter.value
    || advancedFilterCount.value
  ),
)
function clearAllFilters() {
  clearStatusFilters()
  filter.value = ''
  filterCol.value = null
  clearAdvancedFilters()
}
const tableSortDesc = ref(false)

function getSortKey(col: { name: string; [k: string]: unknown }): string {
  if (col.name === 'ip') return 'ip'
  if (col.name === 'name') return 'name'
  if (col.name === 'assetType') return '__assetType__'
  return (col.fieldKey as string | undefined) ?? col.name
}

function toggleSort(col: { name: string; [k: string]: unknown }) {
  const key = getSortKey(col)
  if (tableSortKey.value === key) {
    tableSortDesc.value = !tableSortDesc.value
  } else {
    tableSortKey.value = key
    tableSortDesc.value = false
  }
}

function getSortVal(row: ServerAsset, key: string): string {
  if (key === 'ip') return row.ip
  if (key === 'name') return row.name
  if (key === 'assetId') return row.assetId ?? ''
  if (key === '__assetType__') return (row.fields?.['자산유형'] as string) || '서버'
  if (key === 'createdAt') return row.createdAt ?? ''
  const v = key === '자산번호' ? (row.assetNo ?? row.fields?.[key]) : row.fields?.[key]
  if (Array.isArray(v)) return (v as string[]).join(',')
  // displayValue()는 빈 값을 화면 표시용 '-'로 바꾸는데, 정렬에 그대로 쓰면 빈 값들이
  // 로케일 정렬 규칙상 '-' 문자 위치(항상 맨 앞/뒤가 아님)에 끼어들어 순서가 뒤섞인다.
  // 정렬용으로는 빈 값을 빈 문자열로 둬서 항상 한쪽 끝에 모이게 한다.
  if (v === null || v === undefined || v === '') return ''
  if (row.fields?.['자산유형'] === '소프트웨어' && key === '구분') return softwareCategoryLabel(displayValue(v))
  return displayValue(v)
}

// 검색 대상 컬럼 옵션 — IP, HostName + 현재 보이는 동적 필드
const filterColOptions = computed(() => {
  const keys = category.value === '소프트웨어'
    ? ['__name__', ...SOFTWARE_FORM_FIELDS.map(f => f.key), TAGS_KEY]
    : category.value === '스토리지' ? [...STORAGE_FORM_FIELDS.map(f => f.key), TAGS_KEY] : ['__ip__', '__name__', ...COLUMN_DISPLAY_ORDER]
  return [...new Set(keys)].map(key => ({ key, label: assetColumnLabel(key) }))
})

// 선택된 컬럼의 고유값 목록 (50개 이하일 때만 드롭다운 표시)
const _filterColAllValues = computed<string[]>(() => {
  const col = filterCol.value
  if (!col) return []
  const set = new Set<string>()
  for (const r of rows.value) {
    if (col === '__ip__') {
      if (r.ip) set.add(r.ip)
    } else if (col === '__name__') {
      if (r.name) set.add(r.name)
    } else if (col === TAGS_KEY) {
      // 태그는 배열 — 개별 태그를 각각 옵션으로
      const tags = r.fields?.[TAGS_KEY]
      if (Array.isArray(tags)) (tags as string[]).forEach(t => t && set.add(t))
    } else {
      const raw = r.fields?.['자산유형'] === '소프트웨어' && col === '구분'
        ? softwareCategoryLabel(displayValue(r.fields?.[col])) : displayValue(r.fields?.[col])
      if (raw && raw !== '-') set.add(raw)
    }
  }
  return Array.from(set).sort()
})

const filterColUniqueValues = computed<string[]>(() =>
  _filterColAllValues.value.length > 0 && _filterColAllValues.value.length <= 50
    ? _filterColAllValues.value
    : []
)

const _filterColFiltered = ref<string[]>([])

function filterColSearch(val: string, update: (fn: () => void) => void) {
  update(() => {
    const q = val.toLowerCase()
    _filterColFiltered.value = q
      ? _filterColAllValues.value.filter((v) => v.toLowerCase().includes(q))
      : _filterColAllValues.value
  })
}

const pagination = ref<NonNullable<QTableProps['pagination']>>({
  page: 1,
  rowsPerPage: 10,
  sortBy: null,
  descending: false,
})

watch(
  () => [
    filter.value,
    includedStatusFilters.value.join('|'),
    excludedStatusFilters.value.join('|'),
    JSON.stringify(advancedFilters),
  ],
  () => { pagination.value.page = 1 },
)

function onPagination(p: NonNullable<QTableProps['pagination']>) {
  pagination.value = { ...p, sortBy: null, descending: false }
}

function lifecycleText(value: unknown): string {
  return typeof value === 'string' || typeof value === 'number' ? String(value) : ''
}
function isVmware(fields: Record<string, unknown> | undefined): boolean {
  return Boolean(normalizeVmware(lifecycleText(fields?.['운영체제'])))
}
function vmwareGuidance(fields: Record<string, unknown> | undefined): string {
  return getVmwareGuidanceDate(lifecycleText(fields?.['운영체제']), lifecycleText(fields?.['version']))?.slice(0, 7) ?? '확인 불가'
}

function vmwareGuidanceState(fields: Record<string, unknown> | undefined) {
  return getVmwareGuidanceStatus(getVmwareGuidanceDate(lifecycleText(fields?.['운영체제']), lifecycleText(fields?.['version'])))
}

function secondaryLifecycle(fields: Record<string, unknown> | undefined) {
  if (isVmware(fields)) {
    const status = vmwareGuidanceState(fields)
    return {
      label: 'EoTG 여부', statusLabel: status.label, color: status.color,
      date: getVmwareGuidanceDate(lifecycleText(fields?.['운영체제']), lifecycleText(fields?.['version']))?.slice(0, 7) ?? '',
      bannerClass: status.color === 'negative' ? 'eos-banner--eos' : status.color === 'warning' ? 'eos-banner--warning' : 'eos-banner--unknown',
    }
  }
  return {
    label: 'EoL 여부', statusLabel: eolStatusLabel(fields?.[EOL_STATUS_KEY]), color: eolStatusColor(fields?.[EOL_STATUS_KEY]),
    date: lifecycleText(fields?.[EOL_DATE_KEY]), bannerClass: eosBannerClass(fields?.[EOL_STATUS_KEY]),
  }
}

function getField(row: ServerAsset, key: string): FieldValue | undefined {
  if (isVmware(row.fields) && (key === EOL_STATUS_KEY || key === EOL_DATE_KEY)) return undefined
  return row.fields?.[key]
}


type ColumnWithFieldKey = {
  name: string
  label: string
  fieldKey?: string
}

function colKey(col: unknown): string {
  if (typeof col === 'object' && col !== null) {
    const c = col as ColumnWithFieldKey
    return c.fieldKey ?? c.label
  }
  return ''
}

function assetColumnLabel(key: string): string {
  if (category.value === '스토리지') {
    const field = STORAGE_FORM_FIELDS.find(f => f.key === key)
    if (field) return field.label
  }
  if (category.value === '소프트웨어') {
    if (key === '__name__' || key === '서버명') return '소프트웨어명'
    const field = SOFTWARE_FORM_FIELDS.find(f => f.key === key)
    if (field) return field.label
  }
  return key === '__name__' ? 'HostName' : key === '__ip__' ? 'IP' : key === 'createdAt' ? '작성일' : fieldLabel(key)
}

// 컬럼 표시 순서 — '__ip__'/'__name__'은 IP/HostName 고정 컬럼 위치 마커
const COLUMN_DISPLAY_ORDER = [
  '상태', 'rack_no', 'rack_unit_no', '구분', '자산번호', '자산관리번호', 'SN', '__ip__', '__name__', '서버명', '설명', '운영체제', 'version', '제조사', '수량', '용도', '소속부서', '위치',
  EOS_STATUS_KEY, EOS_DATE_KEY, EOL_STATUS_KEY, EOL_DATE_KEY, ISMS_P_KEY, 'ISMS-P비고', VADA_KEY, 'VADA비고', ELASTIC_KEY, ANTIVIRUS_KEY, '백신비고', '폐기일정', '폐기비고', '제품명', '사양', '도입사업', '납품회사', '담당자', '도입가격', '도입일자', '수령일', '변경일', '변경사항', '유지보수계약구분', '유지보수종료일자', '유지보수업체', '유지보수연락처', '유지보수특이사항', TAGS_KEY, '비고',
] as const

// 컬럼 선택 다이얼로그
const COL_OPTIONS = [
  ...COLUMN_DISPLAY_ORDER.map((k) => {
    if (k === '__ip__') return { key: '__ip__', label: 'IP' }
    if (k === '__name__') return { key: '__name__', label: 'HostName' }
    return { key: k, label: fieldLabel(k) }
  }),
  ...ALL_DETAIL_FIELDS.map(f => ({ key: f.key, label: f.label })),
  { key: 'createdAt', label: '작성일' },
]

const CATEGORY_DEFAULT_COLS: Record<string, string[]> = { '스토리지': ['서버명', '구분', '운영체제', '총물리용량', '사용가능용량', '상태'], '소프트웨어': ['__name__', '구분', 'version', '자산번호', '사용권형태', '사용권만료일', '상태'] }
const DEFAULT_COL_KEYS = ['__ip__', '__name__', '자산번호', EOS_STATUS_KEY]

function loadColKeys(cat: string): string[] {
  try {
    const saved = localStorage.getItem(`asset-col-vis:${cat}`)
    if (saved) {
      const keys = JSON.parse(saved) as string[]
      const oldStorageDefaults = ['__name__', '구분', '운영체제', '총물리용량', '사용가능용량', '상태']
      if (cat === '스토리지' && JSON.stringify(keys) === JSON.stringify(oldStorageDefaults)) return [...CATEGORY_DEFAULT_COLS['스토리지']!]
      if (!isExtendedAssetCategory(cat) || JSON.stringify(keys) !== JSON.stringify(DEFAULT_COL_KEYS)) return keys
    }
  } catch { /* ignore */ }
  return [...(CATEGORY_DEFAULT_COLS[cat] ?? DEFAULT_COL_KEYS)]
}

function saveColKeys(cat: string, keys: string[]) {
  try { localStorage.setItem(`asset-col-vis:${cat}`, JSON.stringify(keys)) } catch { /* ignore */ }
}

interface ColItem { key: string; label: string; visible: boolean }

function buildColItems(visibleKeys: string[]): ColItem[] {
  const visSet = new Set(visibleKeys)
  // 선택된 컬럼을 지정된 순서대로, 나머지는 뒤에
  const ordered = visibleKeys
    .filter((k) => COL_OPTIONS.find((c) => c.key === k))
    .map((k) => {
      const opt = COL_OPTIONS.find((c) => c.key === k)!
      return { key: k, label: assetColumnLabel(opt.key), visible: true }
    })
  const rest = COL_OPTIONS
    .filter((c) => !visSet.has(c.key))
    .map((c) => ({ key: c.key, label: assetColumnLabel(c.key), visible: false }))
  return [...ordered, ...rest]
}

const visibleColKeys = ref<string[]>(loadColKeys(category.value))
const colVisDialog = ref(false)
const tempColKeys = ref<string[]>([...visibleColKeys.value])
const tempColItems = ref<ColItem[]>(buildColItems(visibleColKeys.value))

function assetTypeColor(row: ServerAsset): string {
  const t = (row.fields?.['자산유형'] as string) || '서버'
  if (t === '서버') return 'blue'
  if (t === '네트워크') return 'teal'
  if (t === '스토리지') return 'cyan-8'
  if (t === '소프트웨어') return 'indigo'
  if (t === 'DBMS') return 'deep-purple'
  if (t === '정보보호시스템') return 'orange'
  if (t === 'VMware') return 'green'
  return 'grey'
}

function removeCol(col: { name: string; fieldKey?: string }) {
  const key = col.name === 'ip' ? '__ip__' : col.name === 'name' ? '__name__' : (col as { fieldKey?: string }).fieldKey ?? col.name
  visibleColKeys.value = visibleColKeys.value.filter((k) => k !== key)
}

function openColVisDialog() {
  tempColItems.value = buildColItems(visibleColKeys.value)
  tempColKeys.value = [...visibleColKeys.value]
  loadPresets()
  newPresetName.value = ''
  colVisDialog.value = true
}

function applyColVis() {
  const keys = tempColItems.value.filter((c) => c.visible).map((c) => c.key)
  visibleColKeys.value = keys
  tempColKeys.value = keys
  saveColKeys(category.value, keys)
  colVisDialog.value = false
}

// ── 컬럼 프리셋 ──────────────────────────────────────────────────────────────
interface ColPreset { name: string; keys: string[] }
const newPresetName = ref('')
const colPresets = ref<ColPreset[]>([])

function presetsStorageKey() {
  return `asset-col-presets:${category.value}`
}

function loadPresets() {
  try {
    const saved = localStorage.getItem(presetsStorageKey())
    colPresets.value = saved ? (JSON.parse(saved) as ColPreset[]) : []
  } catch { colPresets.value = [] }
}

function savePreset() {
  const name = newPresetName.value.trim()
  if (!name) return
  const keys = tempColItems.value.filter((c) => c.visible).map((c) => c.key)
  const existing = colPresets.value.findIndex((p) => p.name === name)
  const preset: ColPreset = { name, keys }
  if (existing >= 0) colPresets.value[existing] = preset
  else colPresets.value.push(preset)
  try { localStorage.setItem(presetsStorageKey(), JSON.stringify(colPresets.value)) } catch { /* ignore */ }
  newPresetName.value = ''
}

function applyPreset(p: ColPreset) {
  tempColItems.value = buildColItems(p.keys)
  tempColKeys.value = [...p.keys]
}

function deletePreset(name: string) {
  colPresets.value = colPresets.value.filter((p) => p.name !== name)
  try { localStorage.setItem(presetsStorageKey(), JSON.stringify(colPresets.value)) } catch { /* ignore */ }
}

watch(category, (cat) => {
  visibleColKeys.value = loadColKeys(cat)
  tempColItems.value = buildColItems(visibleColKeys.value)
}, { immediate: true })

const columns = computed<NonNullable<QTableProps['columns']>>(() => {
  const visSet = new Set(visibleColKeys.value)

  function makeFieldCol(k: string) {
    const base = {
      name: 'field',
      label: assetColumnLabel(k),
      field: (row: unknown) => {
        if (typeof row === 'object' && row !== null) {
          const r = row as ServerAsset
          if (k === '자산번호') return r.assetNo ?? r.fields?.[k]
          if (k === '서버명' && r.fields?.['자산유형'] === '스토리지') return storageFormIdentity(r)['서버명']
          return r.fields?.[k]
        }
        return undefined
      },
      align: 'left' as const,
      sortable: true,
      fieldKey: k,
    }
    if (k === '도입가격') {
      return {
        ...base,
        format: (val: unknown): string => {
          if (val === null || val === undefined || val === '') return '-'
          const n = Number(val)
          if (!isNaN(n)) return n.toLocaleString()
          // eslint-disable-next-line @typescript-eslint/no-base-to-string
          return String(val)
        },
      }
    }
    return base
  }

  const result: NonNullable<QTableProps['columns']> = []

  if (trashView.value || !category.value || category.value === '서버') {
    result.push({
      name: 'select', label: '', field: 'select', align: 'center',
      style: 'width: 48px; min-width: 48px; max-width: 48px',
      headerStyle: 'width: 48px; min-width: 48px; max-width: 48px',
    })
  }

  // 전체 탭에서만 자산 종류 컬럼을 맨 앞에 추가
  if (!category.value) {
    result.push({
      name: 'assetType',
      label: '자산 종류',
      field: (row: unknown) => {
        const r = row as ServerAsset
        return (r.fields?.['자산유형'] as string) || '서버'
      },
      align: 'left',
      sortable: true,
    })
  }

  for (const key of visibleColKeys.value) {
    if (key === '__ip__') {
      result.push({ name: 'ip', label: 'IP', field: 'ip', align: 'left', sortable: true })
    } else if (key === '__name__') {
      result.push({ name: 'name', label: assetColumnLabel('__name__'), field: 'name', align: 'left', sortable: true })
    } else if (key !== 'createdAt') {
      result.push(makeFieldCol(key))
    }
  }

  if (visSet.has('createdAt')) {
    result.push({
      name: 'createdAt',
      label: '작성일',
      field: (row: unknown) => (row as ServerAsset).createdAt ?? '',
      align: 'left',
      sortable: true,
      format: (val: unknown) => (val ? formatKst(val as string) : '-'),
    })
  }

  if (trashView.value) {
    result.push({ name: 'actions', label: '', field: 'actions', align: 'right', style: 'width: 1px; white-space: nowrap', headerStyle: 'width: 1px; white-space: nowrap' })
  }
  return result
})

function matchesFieldSelection(row: ServerAsset, key: string, selected: string[] | null): boolean {
  if (!selected?.length) return true
  const raw = row.fields?.[key]
  if (Array.isArray(raw)) {
    return raw.some((value) => typeof value === 'string' && selected.includes(value.trim()))
  }
  if (typeof raw !== 'string' && typeof raw !== 'number') return false
  return selected.includes(String(raw).trim())
}

function assetDateValue(row: ServerAsset, key: string): string {
  const raw = row.fields?.[key]
  if (typeof raw !== 'string' && typeof raw !== 'number') return ''
  return String(raw).trim().slice(0, 10)
}

const filteredRows = computed(() => {
  const q = (filter.value ?? '').trim().toLowerCase()

  return rows.value.filter((r) => {
    // 휴지통 뷰: 삭제된 자산만, 상태/패싯 필터는 무시하고 텍스트 검색만 적용
    if (trashView.value) {
      if (!r.isDeleted) return false
    } else {
      // 일반 뷰: 삭제된 항목 숨김
      if (r.isDeleted) return false

      // 상태 필터 (요약 카운트 클릭)
      const status = (r.fields?.['상태'] as string) ?? ''
      if (includedStatusFilters.value.length && !includedStatusFilters.value.includes(status)) return false
      if (excludedStatusFilters.value.includes(status)) return false

      // 상세 필터
      if (!matchesFieldSelection(r, '위치', advancedFilters.locations)) return false
      if (!matchesFieldSelection(r, '소속부서', advancedFilters.departments)) return false
      if (!matchesFieldSelection(r, '제조사', advancedFilters.manufacturers)) return false
      if (!matchesFieldSelection(r, '운영체제', advancedFilters.operatingSystems)) return false
      if (!matchesFieldSelection(r, '담당자', advancedFilters.managers)) return false
      if (!matchesFieldSelection(r, TAGS_KEY, advancedFilters.tags)) return false
      if (advancedFilters.eosStatuses?.length) {
        const eosStatus = normalizeEosStatus(r.fields?.[EOS_STATUS_KEY]) ?? 'UNKNOWN'
        if (!advancedFilters.eosStatuses.includes(eosStatus)) return false
      }

      const acquiredDate = assetDateValue(r, '도입일자')
      if (advancedFilters.acquiredFrom && (!acquiredDate || acquiredDate < advancedFilters.acquiredFrom)) return false
      if (advancedFilters.acquiredTo && (!acquiredDate || acquiredDate > advancedFilters.acquiredTo)) return false
    }

    // 텍스트 검색
    if (q) {
      let matchText = false
      const col = filterCol.value
      if (!col) {
        // 전체 컬럼 검색
        matchText =
          (r.assetId ?? '').toLowerCase().includes(q) ||
          r.ip.toLowerCase().includes(q) ||
          r.name.toLowerCase().includes(q) ||
          Object.values(r.fields ?? {}).some((v) => displayValue(v).toLowerCase().includes(q)) ||
          (r.fields?.['자산유형'] === '소프트웨어' && softwareCategoryLabel(displayValue(r.fields?.['구분'])).toLowerCase().includes(q))
      } else if (col === '__asset_id__') {
        matchText = (r.assetId ?? '').toLowerCase().includes(q)
      } else if (col === '__ip__') {
        matchText = r.ip.toLowerCase().includes(q)
      } else if (col === '__name__') {
        matchText = r.name.toLowerCase().includes(q)
      } else if (col === TAGS_KEY) {
        const tags = r.fields?.[TAGS_KEY]
        matchText = Array.isArray(tags)
          ? (tags as string[]).some(t => t.toLowerCase().includes(q))
          : false
      } else {
        matchText = displayValue(r.fields?.[col]).toLowerCase().includes(q) ||
          (r.fields?.['자산유형'] === '소프트웨어' && col === '구분' && softwareCategoryLabel(displayValue(r.fields?.[col])).toLowerCase().includes(q))
      }
      if (!matchText) return false
    }

    return true
  }).sort((a, b) => {
    const sk = tableSortKey.value
    if (!sk) return 0
    const av = getSortVal(a, sk)
    const bv = getSortVal(b, sk)
    const cmp = av.localeCompare(bv, 'ko', { numeric: true })
    return tableSortDesc.value ? -cmp : cmp
  })
})

// 라이프사이클 맵을 기준으로 화면 표시 값을 on-the-fly로 보완한다 (DB 미수정).
// 자동 산출 값이므로 기존에 저장된 상태가 있어도 최신 판정으로 덮어쓴다.

function enrichEosEol(row: ServerAsset): void {
  const dist = (row.fields?.['운영체제'] as string) ?? ''
  if (!dist) return
  const version = (row.fields?.['version'] as string) ?? ''
  const assetType = (row.fields?.['자산유형'] as string) || category.value || '서버'
  const series = Object.keys(DBMS_TREE[dist] ?? {}).find(s =>
    (DBMS_TREE[dist]?.[s] ?? []).includes(version)) ?? ''
  const eos = getAutoEos(dist, version)
    ?? (series ? getAutoEos(dist, series) : null)
    ?? (['네트워크', '정보보호시스템'].includes(assetType) ? getNetworkEos(dist) : null)
  if (eos) {
    row.fields[EOS_STATUS_KEY] = eos.status
    row.fields[EOS_DATE_KEY] = eos.date
  }
  const eol = getAutoEol(dist, version) ?? (series ? getAutoEol(dist, series) : null)
  if (isVmware(row.fields)) {
    row.fields[EOL_STATUS_KEY] = null
    row.fields[EOL_DATE_KEY] = null
  }
  if (eol) {
    row.fields[EOL_STATUS_KEY] = eol.status
    row.fields[EOL_DATE_KEY] = eol.date
  }
}

function isServerAssetRow(row: ServerAsset): boolean {
  return ((row.fields?.['자산유형'] as string) || category.value || '서버') === '서버'
}

const selectableDeletedRows = computed(() => filteredRows.value.filter((row) => row.isDeleted))
const selectableServerRows = computed(() => filteredRows.value.filter((row) => !row.isDeleted && isServerAssetRow(row)))
const selectedActiveServerCount = computed(() => rows.value.filter(row => selectedIds.value.has(row.id) && !row.isDeleted && isServerAssetRow(row)).length)
const bulkTransferTargets = computed(() => rows.value.filter(row => selectedIds.value.has(row.id) && !row.isDeleted && isServerAssetRow(row)))
const bulkSelectState = computed<boolean | null>(() => {
  const selectable = trashView.value ? selectableDeletedRows.value : selectableServerRows.value
  if (!selectable.length) return false
  const selectedCount = selectable.filter((row) => selectedIds.value.has(row.id)).length
  if (selectedCount === 0) return false
  if (selectedCount === selectable.length) return true
  return null
})

async function load() {
  loading.value = true
  try {
    rows.value = await listServers(true, category.value || undefined)
    const linkedAsset = rows.value.find(r => r.id === route.query.assetId)
    if (linkedAsset) void openDetailView(linkedAsset)
    // 라이프사이클 맵의 최신 판정으로 화면 표시 값을 보완 (DB 미수정)
    await fetchEosMap()
    for (const row of rows.value) {
      enrichEosEol(row)
    }
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '조회 실패') })
  } finally {
    loading.value = false
  }
}

/** Create */
/** 자산 유형 선택 다이얼로그 (전체 탭) */
const assetTypeDialog = ref(false)
const selectedAssetType = ref('')
const createOverrideCategory = ref('')
const activeCreateCategory = computed(() => createOverrideCategory.value || category.value)
const pendingImport = ref(false)
const importOverrideCategory = ref('')

function onAssetTypeConfirm() {
  assetTypeDialog.value = false
  const target = selectedAssetType.value
  selectedAssetType.value = ''
  if (!target) return
  if (pendingImport.value) {
    pendingImport.value = false
    importOverrideCategory.value = target === '전체 (Excel 기준)' ? '' : target
    importFileInput.value?.click()
    return
  }
  createOverrideCategory.value = target
  openCreate()
}

const CREATE_REQUIRED_KEYS = ['구분', '자산번호', '서버명', '설명'] as const
const createOsFamily = ref('')
const createOsMajor = ref('')
const createDbSeries = ref('')
const createLocationSelect = ref('')

const createDialog = ref(false)
const createIp = ref('')
const createIpError = ref('')

function checkDuplicateIp() {
  const ip = createIp.value.trim()
  if (!ip) { createIpError.value = ''; return }
  const assetType = createFields.value['자산유형'] || '서버'
  const dup = rows.value.some(r => {
    if (r.isDeleted || r.ip !== ip) return false
    const t = (r.fields?.['자산유형'] as string) || '서버'
    return t === assetType
  })
  createIpError.value = dup ? `이미 사용 중인 IP입니다. (${assetType})` : ''
}
const createName = ref('')
const createFields = ref<Record<string, string>>({})
const createTags = ref<string[]>([])
const storageCreateValues = computed({
  get: (): Record<string, string> => ({ ...createFields.value, __name__: createName.value, __ip__: createIp.value }),
  set: values => {
    const { __name__, __ip__, ...fields } = values
    createName.value = __name__ || ''
    createIp.value = __ip__ || ''
    createFields.value = fields
  },
})
const softwareCreateValues = computed({
  get: (): Record<string, string> => ({ ...createFields.value, __name__: createName.value }),
  set: values => {
    const { __name__, ...fields } = values
    createName.value = __name__ || ''
    createFields.value = fields
  },
})


// 자산 상태 옵션 (fields['상태'])
const STATUS_OPTIONS = ['운영', '점검', '미사용', '폐기예정', '폐기']
function statusColor(s?: string | null): string {
  return s === '운영' ? 'positive'
    : s === '점검' ? 'orange'
    : s === '폐기예정' ? 'negative'
    : s === '폐기' ? 'blue-grey-8'
    : 'grey'
}

// 위치 옵션은 Admin > 환경설정(env_categories: asset_location)에서 관리한다. 아래는 폴백.
const LOCATION_PRESETS = ref<string[]>(['암빅데이터센터', '정보화팀', '정보보호팀'])
const LOCATION_OPTIONS = computed(() => [...LOCATION_PRESETS.value, '기타'])
const DBMS_LOCATION_OPTIONS = ['암빅데이터센터', 'Closed DMZ', '기타']

// 랙 장착 카테고리는 위치를 랙 배치에서 미러링하므로 서버 폼에선 읽기전용
const PLACEABLE_CATS = ['서버', '네트워크', '정보보호시스템', '스토리지']
const isCreateLocationLocked = computed(() => PLACEABLE_CATS.includes(activeCreateCategory.value))
const isRowEditLocationLocked = computed(() =>
  PLACEABLE_CATS.includes((rowEditTarget.value?.fields?.['자산유형'] as string) || category.value || '서버'),
)

async function loadLocationOptions() {
  try {
    const items = await envCategoryService.itemsByKey('asset_location')
    if (items.length) LOCATION_PRESETS.value = items.map((i) => i.value || i.label)
  } catch { /* 폴백 유지 */ }
}

const actingId = ref<string | null>(null)
const actingType = ref<'create' | 'editBase' | 'editField' | 'delete' | null>(null)

function openCreate() {
  createIp.value = ''
  createIpError.value = ''
  createName.value = ''
  createFields.value = (activeCreateCategory.value && activeCreateCategory.value !== '서버') ? { '자산유형': activeCreateCategory.value } : {}
  createFields.value['상태'] = '운영'  // 기본 상태
  createOsFamily.value = ''
  createDbSeries.value = ''
  createTags.value = []
  createLocationSelect.value = ''
  createEosStatusText.value = ''
  createEosDateText.value = ''
  createEosStatus.value = null
  createDialog.value = true
}

const createEosStatusText = ref('')
const createEosDateText = ref('')
const createEosStatus = ref<EosActionStatus | null>(null)

watch(
  () => [createFields.value['운영체제'], createFields.value['version'], createDbSeries.value, createOsMajor.value] as const,
  async ([dist, version, series, major]) => {
    await fetchEosMap()
    const eos = getAutoEos(dist ?? '', version ?? '')
      ?? (series ? getAutoEos(dist ?? '', series) : null)
      ?? (['네트워크', '정보보호시스템'].includes(activeCreateCategory.value) ? getNetworkEos(dist ?? '') : null)
    if (eos) {
      createFields.value[EOS_STATUS_KEY] = eos.status
      createFields.value[EOS_DATE_KEY] = eos.date
      createEosStatusText.value = eosStatusLabel(eos.status)
      createEosDateText.value = eos.date
      createEosStatus.value = eos.status
    } else {
      createFields.value[EOS_STATUS_KEY] = ''
      createFields.value[EOS_DATE_KEY] = ''
      createEosStatusText.value = ''
      createEosDateText.value = ''
      createEosStatus.value = null
    }
    const eol = getAutoEol(dist ?? '', version ?? '')
      ?? (major ? getAutoEol(dist ?? '', major) : null)
      ?? (series ? getAutoEol(dist ?? '', series) : null)
    if (eol) {
      createFields.value[EOL_STATUS_KEY] = eol.status
      createFields.value[EOL_DATE_KEY] = eol.date
    } else {
      createFields.value[EOL_STATUS_KEY] = ''
      createFields.value[EOL_DATE_KEY] = ''
    }
  }
)

async function doCreate() {
  if (activeCreateCategory.value === '스토리지') {
    const error = Object.values(storageErrors(storageCreateValues.value))[0]
    if (error) { $q.notify({ type: 'warning', message: error }); return }
  }
  if (activeCreateCategory.value === '소프트웨어') {
    const values = softwareCreateValues.value
    const error = Object.values(softwareErrors(values))[0]
    if (error) { $q.notify({ type: 'warning', message: error }); return }
    createFields.value['서버명'] = values['__name__']?.trim() || values['운영체제']?.trim() || ''
  }
  const ip = createIp.value.trim()
  const name = activeCreateCategory.value === '스토리지' ? storageRecordName(storageCreateValues.value)
    : createName.value.trim() || (activeCreateCategory.value === '소프트웨어' ? createFields.value['운영체제']?.trim() || '' : '')
  if (!ip && !isExtendedAssetCategory(activeCreateCategory.value)) {
    $q.notify({ type: 'warning', message: 'IP는 필수입니다.' })
    return
  }
  if (!name) {
    $q.notify({ type: 'warning', message: activeCreateCategory.value === '소프트웨어' ? '관리명은 필수입니다.' : '호스트명은 필수입니다.' })
    return
  }
  for (const k of CREATE_REQUIRED_KEYS) {
    if (!(createFields.value[k] ?? '').toString().trim()) {
      $q.notify({ type: 'warning', message: `${fieldLabel(k)}은(는) 필수입니다.` })
      return
    }
  }

  // OS / 기종 / DBMS 필수 체크
  if (activeCreateCategory.value === 'DBMS') {
    if (!createFields.value['운영체제']) {
      $q.notify({ type: 'warning', message: 'DB 종류는 필수입니다.' })
      return
    }
    if (!createDbSeries.value) {
      $q.notify({ type: 'warning', message: '시리즈는 필수입니다.' })
      return
    }
  } else if (activeCreateCategory.value === '정보보호시스템') {
    if (!createFields.value['운영체제']) {
      $q.notify({ type: 'warning', message: '기종은 필수입니다.' })
      return
    }
    if (!createFields.value['제조사']) {
      $q.notify({ type: 'warning', message: '제조사는 필수입니다.' })
      return
    }
  } else if (isFreeformAssetProduct(activeCreateCategory.value)) {
    if (!createFields.value['운영체제']?.trim()) {
      $q.notify({ type: 'warning', message: `${assetProductLabel(activeCreateCategory.value)}은 필수입니다.` })
      return
    }
  } else {
    if (!createOsFamily.value) {
      $q.notify({ type: 'warning', message: 'OS 계열은 필수입니다.' })
      return
    }
    if (!createFields.value['운영체제']) {
      $q.notify({ type: 'warning', message: '배포판은 필수입니다.' })
      return
    }
  }

  actingType.value = 'create'
  try {
    const fields: FieldsMap = {}
    for (const [k, v] of Object.entries(createFields.value)) {
      if (k === '자산번호' || (isExtendedAssetCategory(activeCreateCategory.value) && DETAIL_FIELD_KEYS.has(k))) continue  // structured fields are serialized below
      if ([EOS_STATUS_KEY, EOS_DATE_KEY, EOL_STATUS_KEY, EOL_DATE_KEY].some(key => key === k)) continue
      if ((v ?? '').toString().trim()) fields[k] = k.startsWith('Cisco 소프트웨어') || (isExtendedAssetCategory(activeCreateCategory.value) && ['운영체제', 'version'].includes(k)) ? v : parseSmartValue(v)
    }
    if (activeCreateCategory.value === '소프트웨어') Object.assign(fields, softwareTextFields(softwareCreateValues.value))
    if (activeCreateCategory.value === '스토리지') Object.assign(fields, storageTextFields(storageCreateValues.value))
    Object.assign(fields, detailPayload(createFields.value, activeCreateCategory.value))
    if (createTags.value.length) fields[TAGS_KEY] = createTags.value
    // 자산유형을 초기 생성 시부터 전달 → 같은 IP·다른 자산유형 레코드 허용
    const assetNo = (createFields.value['자산번호'] ?? '').toString().trim() || null
    const patched = await createServer(ip, name, Object.keys(fields).length > 0 ? fields : undefined, assetNo, activeCreateCategory.value || undefined, undefined, undefined, true, createDbSeries.value || undefined)
    rows.value = [patched, ...rows.value]
    createDialog.value = false
    $q.notify({ type: 'positive', message: '생성 완료' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '생성 실패') })
  } finally {
    actingType.value = null
  }
}

/** Edit base */
const editBaseDialog = ref(false)
const selectedRow = ref<ServerAsset | null>(null)
const editingBaseKey = ref<'ip' | 'name'>('name')
const editBaseValue = ref('')

// eslint-disable-next-line @typescript-eslint/no-unused-vars
function openEditBase(row: ServerAsset, key: 'ip' | 'name') {
  selectedRow.value = row
  editingBaseKey.value = key
  editBaseValue.value = key === 'ip' ? row.ip : row.name
  editBaseDialog.value = true
}

async function doEditBase() {
  if (!selectedRow.value) return
  const key = editingBaseKey.value
  const val = editBaseValue.value.trim()
  if (!val) {
    $q.notify({ type: 'warning', message: '값을 입력하세요.' })
    return
  }

  actingId.value = String(selectedRow.value.id)
  actingType.value = 'editBase'
  try {
    const rowCat = (selectedRow.value.fields?.['자산유형'] as string) || category.value || '서버'
    const updated = await patchServer(String(selectedRow.value.id), { [key]: val }, rowCat)
    rows.value = rows.value.map((r) => (r.id === selectedRow.value!.id ? updated : r))
    editBaseDialog.value = false
    $q.notify({ type: 'positive', message: '저장됨' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '저장 실패') })
  } finally {
    actingId.value = null
    actingType.value = null
  }
}

/** Edit field */
const AUTO_LIFECYCLE_FIELDS = new Set<string>([
  EOS_STATUS_KEY,
  EOS_DATE_KEY,
  EOL_STATUS_KEY,
  EOL_DATE_KEY,
])
const editFieldDialog = ref(false)
const editFieldKey = ref('')
const editFieldValue = ref<EosActionStatus | null>(null)
const editFieldText = ref('')
const editFieldOsFamily = ref('')
const editFieldMajor = ref('')
const editFieldVersionText = ref('')
const editFieldLocationSelect = ref('')

// eslint-disable-next-line @typescript-eslint/no-unused-vars
function openEditField(row: ServerAsset, key: string) {
  if (AUTO_LIFECYCLE_FIELDS.has(key)) {
    $q.notify({ type: 'info', message: 'EoS/EoL 정보는 제품과 버전을 기준으로 자동 매핑됩니다.' })
    return
  }
  selectedRow.value = row
  editFieldKey.value = key

  const current = key === '자산번호' ? (row.assetNo ?? row.fields?.[key]) : row.fields?.[key]
  if (key === EOS_STATUS_KEY) {
    editFieldValue.value = normalizeEosStatus(current)
    editFieldText.value = ''
    editFieldOsFamily.value = ''
    editFieldVersionText.value = ''
  } else {
    editFieldText.value = typeof current === 'string' ? current : displayValue(current)
    editFieldValue.value = null
    if (key === '운영체제') {
      const ver = row.fields?.['version']
      const vmware = normalizeVmware(editFieldText.value, typeof ver === 'string' || typeof ver === 'number' ? String(ver) : '')
      if (vmware) editFieldText.value = vmware.dist
      editFieldOsFamily.value = detectOsFamily(editFieldText.value)
      if (editFieldOsFamily.value && !osDistOptions(editFieldOsFamily.value).includes(editFieldText.value)) {
        editFieldOsFamily.value = ''
      }
      editFieldVersionText.value = vmware?.version ?? (typeof ver === 'string' ? ver : '')
      editFieldMajor.value = editFieldOsFamily.value ? detectOsMajor(editFieldText.value, editFieldVersionText.value) : ''
      editFieldLocationSelect.value = ''
    } else if (key === '위치') {
      const locVal = editFieldText.value
      editFieldLocationSelect.value = LOCATION_PRESETS.value.includes(locVal) ? locVal : (locVal ? '기타' : '')
      editFieldOsFamily.value = ''
      editFieldVersionText.value = ''
    } else {
      editFieldOsFamily.value = ''
      editFieldVersionText.value = ''
      editFieldLocationSelect.value = ''
    }
  }

  editFieldDialog.value = true
}

async function doEditField() {
  if (!selectedRow.value) return
  const key = editFieldKey.value.trim()
  if (!key) return
  if (AUTO_LIFECYCLE_FIELDS.has(key)) {
    editFieldDialog.value = false
    $q.notify({ type: 'info', message: 'EoS/EoL 정보는 직접 수정할 수 없습니다.' })
    return
  }

  const value: FieldValue =
    key === EOS_STATUS_KEY ? (editFieldValue.value ?? null) : parseSmartValue(editFieldText.value)

  actingId.value = String(selectedRow.value.id)
  actingType.value = 'editField'
  try {
    const nextFields: FieldsMap = { ...(selectedRow.value.fields || {}) }
    if (key === '자산번호') {
      // 자산번호는 top-level asset_no로 저장
      const rowCat2 = (selectedRow.value.fields?.['자산유형'] as string) || category.value || '서버'
      const updated = await patchServer(String(selectedRow.value.id), { asset_no: (value as string) || null }, rowCat2)
      rows.value = rows.value.map((r) => (r.id === selectedRow.value!.id ? updated : r))
      editFieldDialog.value = false
      $q.notify({ type: 'positive', message: '저장됨' })
      return
    }
    nextFields[key] = value
    if (key === '운영체제' && (editFieldOsFamily.value || isExtendedAssetCategory(selectedRow.value.fields?.['자산유형'] || category.value))) {
      nextFields['version'] = editFieldVersionText.value || null
      const eos = getAutoEos(editFieldText.value, editFieldVersionText.value)
      nextFields[EOS_STATUS_KEY] = eos?.status ?? null
      nextFields[EOS_DATE_KEY] = eos?.date ?? null
      const eol = getAutoEol(editFieldText.value, editFieldVersionText.value)
      nextFields[EOL_STATUS_KEY] = eol?.status ?? null
      nextFields[EOL_DATE_KEY] = eol?.date ?? null
    }
    const rowCat3 = (selectedRow.value.fields?.['자산유형'] as string) || category.value || '서버'
    const updated = await patchServer(String(selectedRow.value.id), { fields: nextFields }, rowCat3)
    rows.value = rows.value.map((r) => (r.id === selectedRow.value!.id ? updated : r))
    editFieldDialog.value = false
    $q.notify({ type: 'positive', message: '저장됨' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '저장 실패') })
  } finally {
    actingId.value = null
    actingType.value = null
  }
}


/** Delete */
const deleteDialog = ref(false)
const deleteTarget = ref<ServerAsset | null>(null)
const deleteReason = ref('')

function confirmDelete(row: ServerAsset) {
  deleteTarget.value = row
  deleteReason.value = ''
  deleteDialog.value = true
}

async function doDelete(row: ServerAsset) {
  actingId.value = String(row.id)
  actingType.value = 'delete'
  try {
    const deleted = await deleteServer(row.id, deleteReason.value.trim() || undefined, (row.fields?.['자산유형'] as string) || category.value || '서버')
    rows.value = rows.value.map((r) => (r.id === row.id ? deleted : r))
    if (detailTarget.value?.id === row.id) detailTarget.value = deleted
    deleteDialog.value = false
    $q.notify({ type: 'info', message: '삭제됨' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '삭제 실패') })
  } finally {
    actingId.value = null
    actingType.value = null
  }
}

async function doRestore(row: ServerAsset) {
  actingId.value = String(row.id)
  actingType.value = 'delete'
  try {
    const restored = await restoreServer(row.id, (row.fields?.['자산유형'] as string) || category.value || '서버')
    rows.value = rows.value.map((r) => (r.id === row.id ? restored : r))
    $q.notify({ type: 'positive', message: '복원됨' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '복원 실패') })
  } finally {
    actingId.value = null
    actingType.value = null
  }
}

/** 영구 삭제 (단건) */
function confirmPurge(row: ServerAsset) {
  $q.dialog({
    title: '영구 삭제',
    message: `"${row.name}" 자산을 완전히 삭제하시겠습니까?<br>이 작업은 되돌릴 수 없습니다.`,
    html: true,
    cancel: true,
    noBackdropDismiss: true, noRouteDismiss: true,
    ok: { label: '삭제', color: 'negative' },
  }).onOk(() => {
    $q.dialog({
      title: '최종 확인',
      message: `"${row.name}" 자산을 정말로 영구 삭제하시겠습니까?<br>복구할 수 없습니다.`,
      html: true,
      cancel: true,
      noBackdropDismiss: true, noRouteDismiss: true,
      ok: { label: '영구 삭제', color: 'negative' },
    }).onOk(() => void doPurge(row))
  })
}

async function doPurge(row: ServerAsset) {
  actingId.value = String(row.id)
  actingType.value = 'delete'
  try {
    await purgeServer(row.id, (row.fields?.['자산유형'] as string) || category.value || '서버')
    rows.value = rows.value.filter((r) => r.id !== row.id)
    selectedIds.value.delete(row.id)
    $q.notify({ type: 'positive', message: '영구 삭제됨' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '영구 삭제 실패') })
  } finally {
    actingId.value = null
    actingType.value = null
  }
}

/** 휴지통 일괄 작업 (선택 복원 / 영구삭제) */
const selectedIds = ref<Set<string>>(new Set())
watch(category, () => { selectedIds.value = new Set() })
watch([filter, trashView], () => { selectedIds.value = new Set() })
function clearAssetSelection() {
  selectedIds.value = new Set()
}
const bulkPurging = ref(false)
const bulkRestoring = ref(false)
const bulkTransferDialog = ref(false)
const bulkTransferring = ref(false)
const allBulkTransferUsers = ref<PmUser[]>([])
const bulkTransferUserOptions = ref<PmUser[]>([])
const bulkTransferUserId = ref('')

async function openBulkTransferDialog() {
  bulkTransferUserId.value = ''
  bulkTransferDialog.value = true
  try {
    allBulkTransferUsers.value = await listPmUsers()
    bulkTransferUserOptions.value = allBulkTransferUsers.value
  } catch (err: unknown) {
    bulkTransferDialog.value = false
    $q.notify({ type: 'negative', message: getErrorMessage(err, '담당자 목록을 불러오지 못했습니다.') })
  }
}

function filterBulkTransferUsers(value: string, update: (fn: () => void) => void) {
  update(() => {
    const needle = value.trim().toLocaleLowerCase()
    bulkTransferUserOptions.value = needle
      ? allBulkTransferUsers.value.filter(user => `${user.name} ${user.email} ${user.team ?? ''}`.toLocaleLowerCase().includes(needle))
      : allBulkTransferUsers.value
  })
}

function confirmBulkTransfer() {
  const targetUser = allBulkTransferUsers.value.find(user => user.id === bulkTransferUserId.value)
  if (!targetUser || !bulkTransferTargets.value.length) return
  $q.dialog({
    title: '담당자 일괄 이관',
    message: `선택한 서버 ${bulkTransferTargets.value.length}건의 담당자를 '${targetUser.name}'(으)로 변경하시겠습니까? 자산 변경 이력에 기록됩니다.`,
    cancel: true,
    ok: { label: '이관', color: 'primary', unelevated: true },
  }).onOk(() => void doBulkTransfer(targetUser))
}

async function doBulkTransfer(targetUser: PmUser) {
  const targets = [...bulkTransferTargets.value]
  bulkTransferring.value = true
  try {
    const results = await Promise.allSettled(targets.map(row => patchServer(
      row.id,
      {
        fields: { ...(row.fields ?? {}), '담당자': targetUser.name },
        ...(row.version !== undefined ? { version: row.version } : {}),
      },
      (row.fields?.['자산유형'] as string) || '서버',
    )))
    let succeeded = 0
    results.forEach((result, index) => {
      if (result.status !== 'fulfilled') return
      succeeded += 1
      const rowIndex = rows.value.findIndex(row => row.id === targets[index]?.id)
      if (rowIndex >= 0) rows.value[rowIndex] = result.value
      selectedIds.value.delete(targets[index]!.id)
    })
    selectedIds.value = new Set(selectedIds.value)
    const failed = targets.length - succeeded
    if (!failed) {
      bulkTransferDialog.value = false
      $q.notify({ type: 'positive', message: `${succeeded}개 서버의 담당자를 ${targetUser.name}(으)로 이관했습니다.` })
    } else {
      $q.notify({ type: 'warning', message: `${succeeded}건 이관 완료, ${failed}건 실패했습니다. 실패한 서버는 다시 선택해 처리할 수 있습니다.` })
    }
  } finally {
    bulkTransferring.value = false
  }
}

function toggleRowSelected(id: string) {
  const next = new Set(selectedIds.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  selectedIds.value = next
}

function toggleAllDeleted() {
  const selectableIds = (trashView.value ? selectableDeletedRows.value : selectableServerRows.value).map((row) => row.id)
  const next = new Set(selectedIds.value)
  const shouldSelectAll = selectableIds.some((id) => !next.has(id))
  for (const id of selectableIds) {
    if (shouldSelectAll) next.add(id)
    else next.delete(id)
  }
  selectedIds.value = next
}

function confirmBulkPurge() {
  const targets = rows.value.filter((r) => selectedIds.value.has(r.id))
  if (targets.length === 0) return
  $q.dialog({
    title: '영구 삭제',
    message: `선택한 ${targets.length}건을 완전히 삭제하시겠습니까?<br>이 작업은 되돌릴 수 없습니다.`,
    html: true,
    cancel: true,
    noBackdropDismiss: true, noRouteDismiss: true,
    ok: { label: '삭제', color: 'negative' },
  }).onOk(() => {
    $q.dialog({
      title: '최종 확인',
      message: `선택한 ${targets.length}건을 정말로 영구 삭제하시겠습니까?<br>복구할 수 없습니다.`,
      html: true,
      cancel: true,
      noBackdropDismiss: true, noRouteDismiss: true,
      ok: { label: '영구 삭제', color: 'negative' },
    }).onOk(() => void doBulkPurge(targets))
  })
}

async function doBulkPurge(targets: ServerAsset[]) {
  bulkPurging.value = true
  try {
    const results = await Promise.allSettled(
      targets.map((r) => purgeServer(r.id, (r.fields?.['자산유형'] as string) || category.value || '서버')),
    )
    const succeededIds = new Set(
      targets.filter((_, i) => results[i]?.status === 'fulfilled').map((r) => r.id),
    )
    rows.value = rows.value.filter((r) => !succeededIds.has(r.id))
    selectedIds.value = new Set([...selectedIds.value].filter((id) => !succeededIds.has(id)))
    const failedCount = targets.length - succeededIds.size
    if (failedCount > 0) {
      $q.notify({ type: 'negative', message: `${succeededIds.size}건 영구 삭제됨, ${failedCount}건 실패` })
    } else {
      $q.notify({ type: 'positive', message: `${succeededIds.size}건 영구 삭제됨` })
    }
  } finally {
    bulkPurging.value = false
  }
}

function confirmBulkRestore() {
  const targets = rows.value.filter((r) => selectedIds.value.has(r.id))
  if (targets.length === 0) return
  $q.dialog({
    title: '복원',
    message: `선택한 ${targets.length}건을 복원하시겠습니까?`,
    cancel: true,
    ok: { label: '복원', color: 'positive', unelevated: true },
  }).onOk(() => void doBulkRestore(targets))
}

async function doBulkRestore(targets: ServerAsset[]) {
  bulkRestoring.value = true
  try {
    const results = await Promise.allSettled(
      targets.map((r) => restoreServer(r.id, (r.fields?.['자산유형'] as string) || category.value || '서버')),
    )
    const ok = results.filter((r) => r.status === 'fulfilled').length
    const fail = targets.length - ok
    selectedIds.value = new Set()
    await load()
    $q.notify({
      type: fail ? 'warning' : 'positive',
      message: `${ok}건 복원됨${fail ? `, ${fail}건 실패` : ''}`,
    })
  } finally {
    bulkRestoring.value = false
  }
}

/** History */
/** Detail view */
const detailDialog = ref(false)
const detailTarget = ref<ServerAsset | null>(null)
function onLinkedSoftwareUpdated(software: ServerAsset) {
  rows.value = rows.value.map(row => row.id === software.id ? { ...row, ...software } : row)
}
const isSoftwareDetail = computed(() => detailTarget.value?.fields?.['자산유형'] === '소프트웨어')
const softwareEditValidated = ref(false)
const storageEditValidated = ref(false)
const isStorageDetail = computed(() => detailTarget.value?.fields?.['자산유형'] === '스토리지')
const typedAssetDetailValues = computed({
  get: (): Record<string, string> => detailEditing.value ? rowEditValues.value : {
    ...Object.fromEntries(Object.entries(detailTarget.value?.fields || {}).map(([key, value]) => [key, detailEditValue(value)])),
    __ip__: detailTarget.value?.ip || '', __name__: detailTarget.value?.name || '', '자산번호': detailTarget.value?.assetNo || detailEditValue(detailTarget.value?.fields?.['자산번호']),
    ...(isStorageDetail.value && detailTarget.value ? storageFormIdentity(detailTarget.value) : {}),
  },
  set: values => { rowEditValues.value = values },
})
const rowEditSystemInfo = ref(copySystemInformation())
const detailSystemInfo = computed(() => copySystemInformation(detailTarget.value?.systemInfo))
const canViewSystemInfo = computed(() => !!detailTarget.value
  && (detailTarget.value.fields?.['자산유형'] || '서버') === '서버'
  && !!(inspectionAuth.me?.isAdmin || inspectionAuth.me?.permissions?.includes('asset')))
const detailTab = ref('basic')
const detailHistory = ref<AssetHistory[]>([])
const loadingDetailHistory = ref(false)
const detailEditing = ref(false)
const systemInfoDirty = computed(() => detailEditing.value && JSON.stringify(rowEditSystemInfo.value) !== JSON.stringify(detailSystemInfo.value))
const detailLifecycleFields = computed(() => detailEditing.value ? rowEditValues.value : detailTarget.value?.fields)

async function openDetailView(row: ServerAsset) {
  if (!await allowDetailClose()) return
  detailEditing.value = false
  detailTarget.value = row
  detailTab.value = canViewSystemInfo.value && route.query.assetId === row.id && route.query.detailTab === 'system-info'
    ? 'system-info' : 'basic'
  detailHistory.value = []
  detailDialog.value = true
  // 방금 생성한 자산처럼 목록 새로고침(load())을 거치지 않고 바로 상세를 연
  // 경우, EoS/EoL 계산이 아직 안 됐을 수 있어 여기서도 한 번 더 시도한다.
  if (!row.fields?.[EOS_STATUS_KEY] || !row.fields?.[EOL_STATUS_KEY]) {
    await fetchEosMap()
    enrichEosEol(row)
  }
}

function onAssetRowClick(event: Event, row: ServerAsset) {
  const target = event.target
  if (target instanceof Element && target.closest('button, a, input, [role="button"], .q-checkbox, .q-chip')) return
  void openDetailView(row)
}

async function loadDetailHistory() {
  const t = detailTarget.value
  if (!t) return
  loadingDetailHistory.value = true
  try {
    const cat = (t.fields?.['자산유형'] as string) || category.value || '서버'
    detailHistory.value = await getServerHistory(t.id, cat)
  } catch {
    detailHistory.value = []
  } finally {
    loadingDetailHistory.value = false
  }
}

function fmtHistoryDate(s?: string): string {
  return s ? new Date(s).toLocaleString('ko-KR') : ''
}

function goToRack() {
  detailDialog.value = false
  const query = { ...route.query, category: '랙' }
  void router.push({ query })
}

/** Row edit */
const rowEditDialog = ref(false)
const rowEditTarget = ref<ServerAsset | null>(null)
const rowEditValues = ref<Record<string, string>>({})
const rowEditTags = ref<string[]>([])
const rowEditSaving = ref(false)
const rowEditOsFamily = ref('')
const rowEditMajor = ref('')
const rowEditDbSeries = ref('')
const rowEditLocationSelect = ref('')

// 편집 다이얼로그에 표시할 필드 목록 (label + key)
// 자산 유형별로 편집 폼에서 제외할 필드
const CATEGORY_EXCLUDED_FIELDS: Record<string, string[]> = {
  '서버': ['수량'],
  '네트워크': ['수량'],
  'DBMS': ['수량'],
}

const rowEditFields = computed(() => {
  if (!rowEditTarget.value) return []
  const assetType = (rowEditTarget.value.fields?.['자산유형'] as string) || '서버'
  const excluded = new Set(CATEGORY_EXCLUDED_FIELDS[assetType] ?? [])
  const result: { key: string; label: string }[] = []
  for (const key of COLUMN_DISPLAY_ORDER) {
    if (excluded.has(key)) continue
    if (key === '__ip__') result.push({ key: '__ip__', label: 'IP' })
    else if (key === '__name__') result.push({ key: '__name__', label: 'HostName' })
    else result.push({ key, label: fieldLabel(key) })
  }
  // 추가 필드
  const ordered = new Set(COLUMN_DISPLAY_ORDER as readonly string[])
  for (const k of Object.keys(rowEditTarget.value.fields ?? {})) {
    if (!ordered.has(k) && !excluded.has(k)) result.push({ key: k, label: fieldLabel(k) })
  }
  for (const key of ['Cisco 소프트웨어', 'Cisco 소프트웨어 버전']) {
    if (key in rowEditValues.value && !result.some(field => field.key === key)) result.push({ key, label: key })
  }
  return result
})

// 편집 다이얼로그 템플릿에서 이미 하드코딩된 필드 키 목록
const EDIT_DIALOG_COVERED_KEYS = new Set([
  'Cisco 소프트웨어', 'Cisco 소프트웨어 버전',
  '자산유형', '상태', '서버명', '구분', '자산번호', 'rack_no', 'rack_unit_no', '자산관리번호', 'SN', '위치', '설명',
  '운영체제', 'version', '제조사', '수량', EOS_STATUS_KEY, EOS_DATE_KEY, EOL_STATUS_KEY, EOL_DATE_KEY, ISMS_P_KEY, 'ISMS-P비고', VADA_KEY, 'VADA비고', ELASTIC_KEY, ANTIVIRUS_KEY, '백신비고', '폐기일정', '폐기비고',
  '용도', '소속부서', '제품명', '사양', '도입사업', '납품회사', '담당자', '도입가격', '도입일자', '수령일', '변경일', '변경사항',
  '유지보수계약구분', '유지보수종료일자', '유지보수업체', '유지보수연락처', '유지보수특이사항',
  '비고', TAGS_KEY,
])

// 편집 다이얼로그에 하드코딩 섹션이 없어서 별도로 렌더링해야 할 추가 필드
const rowEditExtraFields = computed(() => {
  if (!rowEditTarget.value) return []
  return Object.keys(rowEditTarget.value.fields ?? {}).filter(
    k => !EDIT_DIALOG_COVERED_KEYS.has(k) && !(isExtendedAssetCategory(rowEditTarget.value?.fields?.['자산유형']) && DETAIL_FIELD_KEYS.has(k))
  )
})

function prepareRowEdit(row: ServerAsset) {
  softwareEditValidated.value = false
  storageEditValidated.value = false
  rowEditTarget.value = row
  rowEditSystemInfo.value = copySystemInformation(row.systemInfo)
  const vals: Record<string, string> = {
    __ip__: row.ip,
    __name__: row.name,
  }
  for (const [k, v] of Object.entries(row.fields ?? {})) {
    if (k === TAGS_KEY) continue
    if (isExtendedAssetCategory(row.fields?.['자산유형']) || DETAIL_FIELD_KEYS.has(k)) { vals[k] = detailEditValue(v); continue }
    vals[k] = typeof v === 'string' ? v : displayValue(v)
  }
  if (row.fields?.['자산유형'] === '스토리지') Object.assign(vals, storageFormIdentity(row))
  // assetNo는 top-level 필드; fields에 없는 경우 대비
  if (row.assetNo != null) vals['자산번호'] = row.assetNo
  rowEditValues.value = vals
  rowEditTags.value = Array.isArray(row.fields?.[TAGS_KEY]) ? [...(row.fields?.[TAGS_KEY] as string[])] : []
  const vmware = normalizeVmware(vals['운영체제'] ?? '', vals['version'] ?? '')
  if (vmware) vals['version'] = vmware.version
  const osDist = vmware?.dist ?? resolveDistName((vals['운영체제'] ?? '').trim())
  if (osDist !== vals['운영체제']) vals['운영체제'] = osDist
  const detectedFamily = detectOsFamily(osDist)
  rowEditOsFamily.value = detectedFamily || (osDist === '기타' ? '기타' : '')
  if (rowEditOsFamily.value && rowEditOsFamily.value !== '기타' && !osDistOptions(rowEditOsFamily.value).includes(osDist)) {
    rowEditOsFamily.value = ''
  }
  rowEditMajor.value = rowEditOsFamily.value ? detectOsMajor(osDist, (vals['version'] ?? '').trim()) : ''
  const assetTypeVal = (row.fields?.['자산유형'] as string) || ''
  if (assetTypeVal === 'DBMS' && vals['운영체제']) {
    const dbKind = vals['운영체제'] ?? ''
    rowEditDbSeries.value = Object.keys(DBMS_TREE[dbKind] ?? {}).find(s =>
      s === (vals['version'] ?? '') || (DBMS_TREE[dbKind]?.[s] ?? []).includes(vals['version'] ?? '')) ?? ''
  } else {
    rowEditDbSeries.value = ''
  }
  const locVal = vals['위치'] ?? ''
  const locationPresets = assetTypeVal === 'DBMS'
    ? DBMS_LOCATION_OPTIONS.filter(option => option !== '기타')
    : LOCATION_PRESETS.value
  rowEditLocationSelect.value = locationPresets.includes(locVal) ? locVal : (locVal ? '기타' : '')
}

function openDetailEdit() {
  if (!detailTarget.value) return
  prepareRowEdit(detailTarget.value)
  detailEditing.value = true
}

function cancelDetailEdit() {
  detailEditing.value = false
}

async function closeDetail() {
  if (!await allowDetailClose()) return
  detailEditing.value = false
  detailDialog.value = false
}

async function allowDetailClose() {
  if (rowEditSaving.value) return false
  if (!systemInfoDirty.value) return true
  return new Promise<boolean>(resolve => {
    $q.dialog({ title: '편집 취소', message: '저장하지 않은 시스템 정보가 있습니다. 편집을 취소할까요?',
      cancel: { label: '계속 편집', flat: true }, ok: { label: '편집 취소', color: 'primary' } })
      .onOk(() => resolve(true)).onCancel(() => resolve(false))
  })
}
async function guardSystemInfoNavigation() {
  if (!await allowDetailClose()) return false
  detailEditing.value = false
  return true
}
onBeforeRouteLeave(guardSystemInfoNavigation)
onBeforeRouteUpdate(guardSystemInfoNavigation)
function protectSystemInfoDraft(event: BeforeUnloadEvent) {
  if (systemInfoDirty.value) { event.preventDefault(); event.returnValue = '' }
}
onMounted(() => window.addEventListener('beforeunload', protectSystemInfoDraft))
onBeforeUnmount(() => window.removeEventListener('beforeunload', protectSystemInfoDraft))

function onDetailVisibility(visible: boolean) {
  if (visible) detailDialog.value = true
  else void closeDetail()
}

async function refreshRowEditLifecycle() {
  await fetchEosMap()
  const dist = rowEditValues.value['운영체제'] ?? ''
  const version = rowEditValues.value['version'] ?? ''
  const rowAssetType = (rowEditTarget.value?.fields?.['자산유형'] as string) || category.value
  const eos = getAutoEos(dist, version)
    ?? (['네트워크', '정보보호시스템'].includes(rowAssetType) ? getNetworkEos(dist) : null)
  if (eos) {
    rowEditValues.value[EOS_STATUS_KEY] = eos.status
    rowEditValues.value[EOS_DATE_KEY] = eos.date
  } else {
    rowEditValues.value[EOS_STATUS_KEY] = ''
    rowEditValues.value[EOS_DATE_KEY] = ''
  }
  const eol = getAutoEol(dist, version)
    ?? (rowEditMajor.value ? getAutoEol(dist, rowEditMajor.value) : null)
  if (eol) {
    rowEditValues.value[EOL_STATUS_KEY] = eol.status
    rowEditValues.value[EOL_DATE_KEY] = eol.date
  } else {
    rowEditValues.value[EOL_STATUS_KEY] = ''
    rowEditValues.value[EOL_DATE_KEY] = ''
  }
}

watch(
  () => [rowEditValues.value['운영체제'], rowEditValues.value['version'], rowEditMajor.value] as const,
  () => void refreshRowEditLifecycle(),
)

async function doRowEdit() {
  if (!rowEditTarget.value) return
  if (rowEditTarget.value.fields?.['자산유형'] === '스토리지') {
    storageEditValidated.value = true
    const errors = storageErrors(rowEditValues.value)
    const key = Object.keys(errors)[0]
    if (key) {
      detailTab.value = key !== '운영체제' && STORAGE_IDENTITY.some(f => f.key === key) ? 'basic' : 'config'
      $q.notify({ type: 'warning', message: errors[key] || '입력 내용을 확인하세요.' })
      await nextTick()
      document.querySelector<HTMLInputElement>('.asset-detail-drawer .q-field--error input, .asset-detail-drawer .q-field--error textarea')?.focus()
      return
    }
  }
  if (rowEditTarget.value.fields?.['자산유형'] === '소프트웨어') {
    softwareEditValidated.value = true
    const errors = softwareErrors(rowEditValues.value)
    const key = Object.keys(errors)[0]
    if (key) {
      detailTab.value = SOFTWARE_PRODUCT.some(f => f.key === key && f.key !== 'version') ? 'basic' : 'config'
      $q.notify({ type: 'warning', message: errors[key] || '입력 내용을 확인하세요.' })
      await nextTick()
      document.querySelector<HTMLInputElement>('.asset-detail-drawer .q-field--error input, .asset-detail-drawer .q-field--error textarea')?.focus()
      return
    }
  }
  if (systemInfoDirty.value) {
    const error = systemInformationError(rowEditSystemInfo.value)
    if (error) {
      detailTab.value = 'system-info'
      $q.notify({ type: 'negative', message: error })
      await nextTick()
      document.querySelector<HTMLInputElement>('.system-info .q-field--error input')?.focus()
      return
    }
  }
  rowEditSaving.value = true
  try {
    // 다른 필드만 편집하더라도 저장 시점의 최신 스냅샷으로 자동 정보를 갱신한다.
    await refreshRowEditLifecycle()
    const row = rowEditTarget.value
    const newIp = (rowEditValues.value['__ip__'] ?? '').trim()
    const rowCat = ((row.fields?.['자산유형'] as string) || category.value || '서버')
    const newName = rowCat === '스토리지' ? storageRecordName(rowEditValues.value) : (rowEditValues.value['__name__'] ?? '').trim()
      || (rowCat === '소프트웨어' ? rowEditValues.value['운영체제']?.trim() || '' : '')
    // 필드 변경
    const newFields: FieldsMap = { ...(row.fields ?? {}) }
    delete newFields['자산번호']  // top-level asset_no 필드로 분리
    for (const { key } of rowEditFields.value) {
      if (key === '__ip__' || key === '__name__' || key === '자산번호' || (isExtendedAssetCategory(rowCat) && DETAIL_FIELD_KEYS.has(key))) continue
      const val = (rowEditValues.value[key] ?? '').toString().trim()
      // Preserve untouched imported values, including identifiers with leading zeros.
      if (isExtendedAssetCategory(rowCat) && val === detailEditValue(row.fields?.[key]).trim()) continue
      newFields[key] = val ? (key.startsWith('Cisco 소프트웨어') || (isExtendedAssetCategory(rowCat) && ['운영체제', 'version'].includes(key)) ? val : parseSmartValue(val)) : null
    }
    if (rowCat === '소프트웨어') Object.assign(newFields, softwareTextFields(rowEditValues.value))
    if (rowCat === '스토리지') Object.assign(newFields, storageTextFields(rowEditValues.value))
    Object.assign(newFields, detailPayload(rowEditValues.value, rowCat))
    newFields[TAGS_KEY] = rowEditTags.value.length ? rowEditTags.value : null
    const rowEditAssetNo = (rowEditValues.value['자산번호'] ?? '').trim() || null
    // 기본·구성·시스템 정보를 한 번에 저장해 일부 탭만 저장되는 일을 방지한다.
    const updated = await patchServer(String(row.id), {
      fields: newFields, asset_no: rowEditAssetNo,
      ...(row.version != null ? { version: row.version } : {}),
      ...(newIp || isExtendedAssetCategory(rowCat) ? { ip: newIp } : {}), ...(newName ? { name: newName } : {}),
      ...(canViewSystemInfo.value && systemInfoDirty.value ? { system_info: systemInformationPayload(rowEditSystemInfo.value) } : {}),
    }, rowCat)

    rows.value = rows.value.map((r) => (r.id === row.id ? updated : r))
    rowEditTarget.value = updated
    if (detailEditing.value) {
      detailTarget.value = updated
      detailEditing.value = false
    } else {
      rowEditDialog.value = false
    }
    $q.notify({ type: 'positive', message: '저장 완료' })
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '저장 실패') })
  } finally {
    rowEditSaving.value = false
  }
}

/** Export */
const exportLoading = ref(false)

async function doExport() {
  exportLoading.value = true
  try {
    const sourceRows = filteredRows.value
    const colOrder = [...new Set([...COLUMN_DISPLAY_ORDER, 'createdAt', ...sourceRows.flatMap(row => [...DETAIL_FIELD_KEYS].filter(key => key in (row.fields ?? {})))])]

    // 전체 탭일 때 맨 앞에 자산 종류 추가
    const finalCols = !category.value ? ['__assetType__', ...colOrder] : colOrder

    const header = finalCols.map(k => {
      if (k === '__asset_id__') return 'Asset ID'
      if (k === '__ip__') return 'IP'
      if (k === '__name__') return 'HostName'
      if (k === '__assetType__') return '자산 종류'
      if (k === 'createdAt') return '작성일'
      return fieldLabel(k)
    })

    const dataRows = sourceRows.map(row =>
      finalCols.map(k => {
        if (k === '__asset_id__') return row.assetId ?? ''
        if (k === '__ip__') return row.ip
        if (k === '__name__') return row.name
        if (k === '__assetType__') return (row.fields?.['자산유형'] as string) || '서버'
        if (k === 'createdAt') return row.createdAt ? formatKst(row.createdAt) : ''
        const v = row.fields?.[k]
        if (v === null || v === undefined) return ''
        if (typeof v === 'string' || typeof v === 'number' || typeof v === 'boolean') return String(v)
        return JSON.stringify(v)
      })
    )

    const ws = XLSX.utils.aoa_to_sheet([header, ...dataRows])
    const wb = XLSX.utils.book_new()
    XLSX.utils.book_append_sheet(wb, ws, '서버자산')

    const filename = `서버자산_${new Date().toISOString().slice(0, 10)}.xlsx`
    const buf = XLSX.write(wb, { bookType: 'xlsx', type: 'array' }) as ArrayBuffer
    const form = new FormData()
    form.append('file', new Blob([buf]), filename)

    const res = await api.post<Blob>('/assets/encrypt-xlsx', form, {
      params: { filename },
      responseType: 'blob',
    })

    const url = URL.createObjectURL(res.data)
    const a = document.createElement('a')
    a.href = url
    a.download = filename
    a.click()
    URL.revokeObjectURL(url)
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, 'Export 실패') })
  } finally {
    exportLoading.value = false
  }
}

/** Template Download — CATEGORY_TEMPLATE_COLS 는 ./assetTemplateColumns 로 분리 */

// 전체 탭용 — 모든 컬럼
const DEFAULT_TEMPLATE_COLS: TemplateCol[] = [
  { key: 'asset_id',    label: 'Asset ID (고유키, 재import 시 매칭용)', sample: '' },
  { key: 'ip',          label: 'IP' },
  { key: 'name',        label: 'HostName' },
  { key: '자산유형',    label: '자산유형(서버 / 네트워크 / 스토리지 / 소프트웨어 / DBMS / 정보보호시스템 / VMware)', sample: '' },
  ...COLUMN_DISPLAY_ORDER
    .filter(k => k !== '__ip__' && k !== '__name__')
    .map(k => {
      if (k === '운영체제') return { key: k, label: '운영체제 / 배포판 / 기종 / DB종류' }
      if (k === '서버명')   return { key: k, label: '서버명 / 자산명' }
      return { key: k, label: fieldLabel(k) }
    }),
]

const templateChoiceDialog = ref(false)

function downloadTemplate() {
  const cat = ''
  const baseCols = CATEGORY_TEMPLATE_COLS[cat] ?? DEFAULT_TEMPLATE_COLS

  // 페이지와 동일한 순서로 정렬
  const displayOrder = ['asset_id', 'ip', 'name', '자산유형', ...COLUMN_DISPLAY_ORDER.map((k) =>
    k === '__ip__' ? 'ip' : k === '__name__' ? 'name' : (k as string)
  )]
  const sorted = [...baseCols].sort((a, b) => {
    const ai = displayOrder.indexOf(a.key)
    const bi = displayOrder.indexOf(b.key)
    return (ai === -1 ? 999 : ai) - (bi === -1 ? 999 : bi)
  })

  const headers = sorted.map((c) => {
    if (c.key === 'asset_id') return 'Asset ID'
    if (c.key === 'ip') return 'IP'
    if (c.key === 'name') return 'HostName'
    return c.label ?? fieldLabel(c.key)
  })

  const sample = sorted.map((c) => c.sample ?? '')
  const ws = XLSX.utils.aoa_to_sheet([headers, sample])
  const wb = XLSX.utils.book_new()
  const sheetName = cat || '전체자산'
  XLSX.utils.book_append_sheet(wb, ws, sheetName)
  XLSX.writeFile(wb, `${sheetName}_템플릿.xlsx`)
}

function downloadHardwareTemplate() {
  const link = document.createElement('a')
  link.href = '/templates/server-hardware-bulk.xlsx'
  link.download = '서버자산_하드웨어정보_HostName_템플릿.xlsx'
  link.click()
}

/** Import */
function normalizeOsName(v: string): string {
  return resolveDistName(v.trim())
}
const importFileInput = ref<HTMLInputElement | null>(null)
const importing = ref(false)
const importBatchId = ref<string | null>(null)
const importBatchFilename = ref('')
const importHistoryDialog = ref(false)
const importHistoryLoading = ref(false)
const importHistoryPage = ref(0)
const importHistoryHasMore = ref(false)
const importRollbackLoading = ref(false)
type ImportBatch = { id: string; filename: string; source?: string; createdBy: string; createdAt: string; status: string; writeCount: number; rollbackAt?: string; lastResult?: ImportRollbackResult }
type ImportRollbackResult = { restored: number; deleted: number; conflicts: { category: string; assetId: string; name: string; reason: string }[] }
const importBatches = ref<ImportBatch[]>([])

async function openImportHistory(page = 0) {
  importHistoryDialog.value = true
  importHistoryLoading.value = true
  try {
    const batches = (await api.get<ImportBatch[]>('/assets/imports', { params: { skip: page * 50, limit: 51 } })).data
    importBatches.value = batches.slice(0, 50)
    importHistoryHasMore.value = batches.length > 50
    importHistoryPage.value = page
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '자산 등록 이력을 불러오지 못했습니다.') })
  } finally { importHistoryLoading.value = false }
}

function confirmImportRollback(batch: ImportBatch) {
  const warning = batch.status === 'RUNNING' ? '진행 중인 등록을 중단합니다. ' : ''
  $q.dialog({ title: '자산 등록 롤백', message: `${warning}${batch.filename}의 변경을 되돌리시겠습니까? 신규 자산은 삭제 처리하고 기존 자산은 등록 전 값으로 복원합니다. 이후 변경된 자산은 건너뜁니다.`, cancel: true, persistent: true })
    .onOk(() => { void runImportRollback(batch) })
}

async function runImportRollback(batch: ImportBatch) {
  importRollbackLoading.value = true
  try {
    const result = (await api.post<ImportRollbackResult>(`/assets/imports/${batch.id}/rollback`)).data
    await load()
    await openImportHistory(importHistoryPage.value)
    if (result.conflicts.length) {
      $q.dialog({ title: `롤백 완료: 복원 ${result.restored}건, 삭제 ${result.deleted}건`, message: `건너뜀 ${result.conflicts.length}건:\n` + result.conflicts.map(item => `${item.category} · ${item.name}: ${item.reason}`).join('\n'), ok: '확인' })
    } else {
      $q.notify({ type: 'positive', message: `롤백 완료: 기존 자산 복원 ${result.restored}건, 신규 자산 삭제 ${result.deleted}건` })
    }
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '자산 등록 롤백에 실패했습니다.') })
  } finally { importRollbackLoading.value = false }
}

function activeImportId(): string {
  if (!importBatchId.value) throw new Error('Import 이력이 없어 저장할 수 없습니다. 파일을 다시 선택해 주세요.')
  return importBatchId.value
}

function createImportedServer(ip: string, name: string, fields?: FieldsMap, assetNo?: string | null, category?: string, assetId?: string | null) {
  return createServer(ip, name, fields, assetNo, category, assetId, activeImportId())
}
function patchImportedServer(id: string, payload: Parameters<typeof patchServer>[1], category: string, version: number | null | undefined) {
  return patchServer(id, { ...payload, version: version ?? 1 }, category, activeImportId())
}


interface ImportFailedRow {
  rowIndex: number
  ip: string
  name: string
  fields: Record<string, string>
  error: string
  isNew: boolean
  retrying: boolean
  retrySuccess: boolean
  conflictWith?: ServerAsset | null
}

interface ImportSkippedRow {
  rowIndex: number
  ip: string
  name: string
  reason: string
  rawData: Record<string, string>
  retrying: boolean
  retrySuccess: boolean
  conflictWith?: ServerAsset | null
  separateSaving?: boolean
  separateSaved?: boolean
  separateError?: string
}

const importFailDialog = ref(false)
const importFailedRows = ref<ImportFailedRow[]>([])
const importSkippedRows = ref<ImportSkippedRow[]>([])
const importResultTab = ref<'failed' | 'skipped' | 'separate'>('failed')
const pendingImportBuf = ref<ArrayBuffer | null>(null)
const importPasswordDialog = ref(false)
const importPassword = ref('')
const importPasswordVisible = ref(false)
const skipEditIdx = ref(-1)
const skipEditForm = ref<{ ip: string; name: string; fields: Record<string, string> }>({ ip: '', name: '', fields: {} })
const skipEditSaving = ref(false)

// 별도 저장 탭
const duplicateSkippedRows = computed(() =>
  importSkippedRows.value.filter(r => r.reason.startsWith('중복 행'))
)
const separateEditIdx = ref(-1)
const separateEditForm = ref<{ ip: string; name: string; fields: Record<string, string> }>({ ip: '', name: '', fields: {} })

function openSeparateEdit(idx: number) {
  const row = duplicateSkippedRows.value[idx]!
  const fields: Record<string, string> = {}
  for (const [k, v] of Object.entries(row.rawData)) {
    if (k !== 'ip' && k !== 'name') fields[k] = v
  }
  separateEditForm.value = { ip: row.ip, name: row.name, fields }
  separateEditIdx.value = idx
}

async function _doSaveSeparate(row: ImportSkippedRow, ip: string, name: string, fields: Record<string, string>) {
  const importAssetId = fields['asset_id'] || null
  const createFields: FieldsMap = {}
  for (const [k, v] of Object.entries(fields)) {
    if (k !== 'asset_id' && v) createFields[k] = v
  }
  const rowCat = (fields['자산유형'] || importOverrideCategory.value || category.value || '서버')
  const newServer = await createImportedServer(ip, name || ip, Object.keys(createFields).length > 0 ? createFields : undefined, undefined, rowCat, importAssetId)
  rows.value = [newServer, ...rows.value]
  row.separateSaved = true
  row.separateError = ''
}

async function saveDuplicateAsNew(idx: number) {
  const row = duplicateSkippedRows.value[idx]!
  row.separateSaving = true
  row.separateError = ''
  try {
    const fields: Record<string, string> = {}
    for (const [k, v] of Object.entries(row.rawData)) {
      if (k !== 'ip' && k !== 'name') fields[k] = v
    }
    await _doSaveSeparate(row, row.ip, row.name, fields)
  } catch (err: unknown) {
    row.separateError = getErrorMessage(err, '저장 실패')
  } finally {
    row.separateSaving = false
  }
}

async function saveSeparateEdit(idx: number) {
  const row = duplicateSkippedRows.value[idx]!
  row.separateSaving = true
  row.separateError = ''
  try {
    await _doSaveSeparate(row, separateEditForm.value.ip, separateEditForm.value.name, separateEditForm.value.fields)
    separateEditIdx.value = -1
  } catch (err: unknown) {
    row.separateError = getErrorMessage(err, '저장 실패')
  } finally {
    row.separateSaving = false
  }
}
const failEditIdx = ref(-1)
const failEditForm = ref<{ ip: string; name: string; fields: Record<string, string> }>({ ip: '', name: '', fields: {} })
const failEditSaving = ref(false)
const retryingAll = ref(false)

function openFailEdit(idx: number) {
  const row = importFailedRows.value[idx]!
  failEditForm.value = { ip: row.ip, name: row.name, fields: { ...row.fields } }
  failEditIdx.value = idx
}

async function doImportRowRetry(row: ImportFailedRow) {
  const rowAssetType = row.fields['자산유형'] || '서버'
  const existing = rows.value.find(r => {
    if (r.isDeleted) return false
    const t = (r.fields?.['자산유형'] as string) || '서버'
    if (t !== rowAssetType) return false
    // IP가 있으면 IP 기준, 없으면 hostname 기준 매칭
    if (row.ip) return r.ip === row.ip
    return r.name === row.name
  })
  if (existing) {
    const nextFields = { ...(existing.fields ?? {}), ...row.fields }
    const retryAssetId = row.fields['asset_id'] || existing.assetId || null
    const patch: Record<string, unknown> = { fields: nextFields, asset_id: retryAssetId }
    if (row.name && row.name !== existing.name) patch['name'] = row.name
    const retryCat = row.fields['자산유형'] || importOverrideCategory.value || category.value || '서버'
    const updated_ = await patchImportedServer(String(existing.id), patch, retryCat, existing.version)
    rows.value = rows.value.map(r => r.id === existing.id ? updated_ : r)
  } else {
    const createF = { ...row.fields }
    const retryAssetId = row.fields['asset_id'] || null
    const retryCatNew = row.fields['자산유형'] || importOverrideCategory.value || category.value || '서버'
    const newServer = await createImportedServer(row.ip, row.name || row.ip, Object.keys(createF).length > 0 ? createF : undefined, undefined, retryCatNew, retryAssetId)
    rows.value = [newServer, ...rows.value]
  }
}

async function retryFailRow(idx: number) {
  const row = importFailedRows.value[idx]!
  row.retrying = true
  try {
    await doImportRowRetry(row)
    row.retrySuccess = true
  } catch (err: unknown) {
    row.error = getErrorMessage(err, '재시도 실패')
  } finally {
    row.retrying = false
  }
}

async function saveAndRetry(idx: number) {
  const row = importFailedRows.value[idx]!
  row.ip = failEditForm.value.ip
  row.name = failEditForm.value.name
  row.fields = { ...failEditForm.value.fields }
  failEditIdx.value = -1
  failEditSaving.value = true
  await retryFailRow(idx)
  failEditSaving.value = false
}

async function retryAllFailed() {
  retryingAll.value = true
  for (let i = 0; i < importFailedRows.value.length; i++) {
    const row = importFailedRows.value[i]!
    if (row.retrySuccess) continue
    await retryFailRow(i)
  }
  retryingAll.value = false
}

function openSkipEdit(idx: number) {
  const row = importSkippedRows.value[idx]!
  const fields: Record<string, string> = {}
  for (const [k, v] of Object.entries(row.rawData)) {
    if (k !== 'ip' && k !== 'name') fields[k] = v
  }
  skipEditForm.value = { ip: row.ip, name: row.name, fields }
  skipEditIdx.value = idx
}

async function retrySkipRow(idx: number) {
  const row = importSkippedRows.value[idx]!
  row.retrying = true
  try {
    const fields: Record<string, string> = {}
    for (const [k, v] of Object.entries(row.rawData)) {
      if (k !== 'ip' && k !== 'name') fields[k] = v
    }
    await doImportRowRetry({ ...row, fields, isNew: !rows.value.some(r => !r.isDeleted && r.ip === row.ip), error: '', retrying: false, retrySuccess: false })
    row.retrySuccess = true
  } catch (err: unknown) {
    row.reason = getErrorMessage(err, '재시도 실패')
  } finally {
    row.retrying = false
  }
}

async function saveAndRetrySkip(idx: number) {
  const row = importSkippedRows.value[idx]!
  row.ip = skipEditForm.value.ip
  row.name = skipEditForm.value.name
  // rawData를 편집된 값으로 업데이트해서 retrySkipRow에서 반영되도록
  for (const [k, v] of Object.entries(skipEditForm.value.fields)) {
    row.rawData[k] = v
  }
  skipEditIdx.value = -1
  skipEditSaving.value = true
  await retrySkipRow(idx)
  skipEditSaving.value = false
}

async function forceApplySkip(idx: number) {
  const row = importSkippedRows.value[idx]!
  row.retrying = true
  try {
    const existing = row.conflictWith
    if (!existing) { await retrySkipRow(idx); return }
    const newFields: Record<string, string> = {}
    for (const [k, v] of Object.entries(row.rawData)) {
      if (k !== 'ip' && k !== 'name') newFields[k] = v
    }
    const nextFields = { ...(existing.fields ?? {}), ...newFields }
    const skipAssetId = newFields['asset_id'] ?? existing.assetId ?? null
    const patch: Record<string, unknown> = { fields: nextFields, asset_id: skipAssetId }
    if (row.name && row.name !== existing.name) patch['name'] = row.name
    const skipCat = ((existing.fields?.['자산유형'] as string) || importOverrideCategory.value || category.value || '서버')
    const updated_ = await patchImportedServer(String(existing.id), patch, skipCat, existing.version)
    rows.value = rows.value.map(r => r.id === existing.id ? updated_ : r)
    row.retrySuccess = true
  } catch (err: unknown) {
    row.reason = getErrorMessage(err, '강제 저장 실패')
  } finally {
    row.retrying = false
  }
}

async function forceApplyFailed(idx: number) {
  const row = importFailedRows.value[idx]!
  row.retrying = true
  try {
    const existing = row.conflictWith
    if (!existing) { await retryFailRow(idx); return }
    const nextFields = { ...(existing.fields ?? {}), ...row.fields }
    const failAssetId = row.fields['asset_id'] || existing.assetId || null
    const patch: Record<string, unknown> = { fields: nextFields, asset_id: failAssetId }
    if (row.name && row.name !== existing.name) patch['name'] = row.name
    const failCat = ((existing.fields?.['자산유형'] as string) || importOverrideCategory.value || category.value || '서버')
    const updated_ = await patchImportedServer(String(existing.id), patch, failCat, existing.version)
    rows.value = rows.value.map(r => r.id === existing.id ? updated_ : r)
    row.retrySuccess = true
  } catch (err: unknown) {
    row.error = getErrorMessage(err, '강제 저장 실패')
  } finally {
    row.retrying = false
  }
}

function triggerImport() {
  importOverrideCategory.value = ''
  importFileInput.value?.click()
}


async function onImportPasswordConfirm() {
  if (!pendingImportBuf.value) return
  if (importing.value) return
  importPasswordDialog.value = false
  importing.value = true
  try {
    const blob = new Blob([pendingImportBuf.value])
    const form = new FormData()
    form.append('file', blob, 'import.xlsx')
    const res = await api.post<ArrayBuffer>(
      `/assets/decrypt-xlsx?password=${encodeURIComponent(importPassword.value)}`,
      form,
      { responseType: 'arraybuffer' },
    )
    await _runImport(res.data, '')
  } catch (err: unknown) {
    $q.notify({ type: 'negative', message: getErrorMessage(err, '비밀번호가 올바르지 않습니다.') })
  } finally {
    importing.value = false
    importPassword.value = ''
    importPasswordVisible.value = false
  }
}

async function onImportFile(e: Event) {
  const file = (e.target as HTMLInputElement).files?.[0]
  if (!file) return
  if (importing.value) return
  importBatchFilename.value = file.name
  importBatchId.value = null
  importFailedRows.value = []
  importSkippedRows.value = []
  importing.value = true
  ;(e.target as HTMLInputElement).value = ''

  try {
    const buf = await file.arrayBuffer()
    pendingImportBuf.value = buf
    await _runImport(buf, '')
  } catch (err: unknown) {
    console.error('[Import] onImportFile unhandled error:', err)
  } finally {
    importing.value = false
  }
}

function _showPasswordDialog() {
  importPassword.value = ''
  importPasswordVisible.value = false
  importPasswordDialog.value = true
}

async function _runImport(buf: ArrayBuffer, password: string) {
  importing.value = true
  try {
    await fetchEosMap()
    const wb = XLSX.read(buf, { type: 'array', cellDates: true, ...(password ? { password } : {}) })
    const ws = wb.Sheets[wb.SheetNames[0]!]
    if (!ws) throw new Error('시트를 찾을 수 없습니다.')

    const allRows = XLSX.utils.sheet_to_json<unknown[]>(ws, { header: 1, defval: '' })
    if (allRows.length < 2) throw new Error('데이터가 없습니다.')

    // 첫 행 = 헤더, 헤더로 컬럼 키 매핑
    const headerRow = (allRows[0] as unknown[]).map(h => String(h).trim())

    const labelToKey: Record<string, string> = {
      ...Object.fromEntries(ALL_DETAIL_FIELDS.flatMap(f => [[f.label, f.key], ...(f.unitKey ? [[`${f.label} 단위`, f.unitKey]] : [])])),
      '연결 자산 ID': LINKED_ASSET_KEY,
      'IP': 'ip',
      'HostName': 'name',
      'Asset ID': 'asset_id',
      'asset_id': 'asset_id',
      '__asset_id__': 'asset_id',
      // 하위 호환 (구 템플릿 라벨)
      '배포판': '운영체제',
      'DB종류': '운영체제',
      'VADA설치여부': VADA_KEY,
      'Elastic설치여부': ELASTIC_KEY,
      'Elastic 설치 여부': ELASTIC_KEY,
      '백신여부': ANTIVIRUS_KEY,
      '백신 여부': ANTIVIRUS_KEY,
      'ISMS-P대상여부': ISMS_P_KEY,
      'ISMS-P 대상 여부': ISMS_P_KEY,
      'ISMS-P비고': 'ISMS-P비고',
      'VADA비고': 'VADA비고',
      '백신비고': '백신비고',
      '유지보수 계약 여부': '유지보수계약구분',
      '유지보수 계약구분': '유지보수계약구분',
      'EoL여부': EOL_STATUS_KEY,
      'EoL종료일자': EOL_DATE_KEY,
      'EoS여부': EOS_STATUS_KEY,
      'EoS종료일자': EOS_DATE_KEY,
      // 합성 라벨 (key / display 형식)
      '자산유형(서버 / 네트워크 / DBMS / 정보보호시스템 / VMware)': '자산유형',
      '자산유형(서버 / 네트워크 / 스토리지 / 소프트웨어 / DBMS / 정보보호시스템 / VMware)': '자산유형',
      '운영체제 / 제품명': '운영체제',
      '버전': 'version',
      '펌웨어 버전': 'version',
      '자산 종류': '자산유형',
      '운영체제 / 배포판': '운영체제',
      '운영체제 / 기종': '운영체제',
      '운영체제 / DB종류': '운영체제',
      '운영체제 / 버전': '운영체제',
      '운영체제 / 배포판 / 기종 / DB종류': '운영체제',
      '서버명 / 자산명': '서버명',
      '중분류(구분)': '구분',
      '용도(상세)': '용도',
      '소속부서/사업': '소속부서',
      '제품명(모델명)': '제품명',
      '도입일자(취득일자)': '도입일자',
      'Rack Unit No.': 'rack_unit_no',
      // FIELD_LABEL_MAP 역방향 (현재 라벨 → 키)
      ...Object.fromEntries(Object.entries(FIELD_LABEL_MAP).map(([k, v]) => [v, k])),
    }
    // 모든 알려진 필드키에 대해: 현재 카테고리 기준 fieldLabel() 결과 및 키 자체를 모두 매핑
    const allKnownKeys = [...PREFERRED_FIELD_KEYS, '자산유형', TAGS_KEY, VADA_KEY, 'VADA비고', ANTIVIRUS_KEY, '백신비고', ISMS_P_KEY, 'ISMS-P비고', EOS_STATUS_KEY, EOS_DATE_KEY, EOL_STATUS_KEY, EOL_DATE_KEY]
    for (const k of allKnownKeys) {
      const label = fieldLabel(k)
      if (!labelToKey[label]) labelToKey[label] = k
      if (!labelToKey[k]) labelToKey[k] = k
    }
    // 네트워크 기종은 항상 운영체제로
    labelToKey['기종'] = '운영체제'

    const colKeys = headerRow.map(h => labelToKey[h] ?? h)

    // asset_id 기준 맵 (1순위 PK 매칭)
    const assetIdIndex = colKeys.indexOf('asset_id')
    console.log('[Import] headerRow:', headerRow)
    console.log('[Import] colKeys:', colKeys)
    console.log('[Import] assetIdIndex:', assetIdIndex, '/ ipIndex will be:', colKeys.indexOf('ip'))
    // asset_id 매칭은 현재 탭(카테고리)에 국한되지 않고 전체 카테고리를 대상으로 해야 한다.
    // (예: "서버" 탭에서 import해도, 자산유형이 비어있는 행이 실제로는 DBMS 자산일 수 있으므로
    //  asset_id로 전체에서 찾아, 그 자산의 실제 자산유형으로 업데이트해야 카테고리별 중복 생성을 막을 수 있음)
    const allAssetsForMatching = await listServers(true)
    const existingByAssetId = new Map(allAssetsForMatching.filter(r => !r.isDeleted && r.assetId).map(r => [r.assetId!, r]))
    console.log('[Import] existingByAssetId size:', existingByAssetId.size)

    // IP 기준으로 기존 서버 맵 (폴백)
    const ipIndex = colKeys.indexOf('ip')

    // ip + 자산유형 + hostname 복합키 (같은 IP라도 hostname이 다르면 별개 레코드)
    const assetTypeKey = (r: { ip: string; name: string; fields?: Record<string, unknown> | null }) =>
      `${r.ip}__${(r.fields?.['자산유형'] as string) || '서버'}__${r.name}`
    const existingByIp = new Map(rows.value.filter(r => !r.isDeleted && r.ip).map(r => [assetTypeKey(r), r]))

    // hostname 기준 맵 (IP가 없는 행 매칭용)
    const assetTypeNameKey = (r: { name: string; fields?: Record<string, unknown> | null }) =>
      `${r.name}__${(r.fields?.['자산유형'] as string) || '서버'}`
    const existingByName = new Map(rows.value.filter(r => !r.isDeleted && r.name).map(r => [assetTypeNameKey(r), r]))

    console.log('[Import] rows.value:', rows.value.length, '/ existingByIp keys:', existingByIp.size, '/ filteredRows:', filteredRows.value.length)

    const batch = await api.post<{ id: string }>('/assets/imports', { filename: importBatchFilename.value })
    importBatchId.value = batch.data.id

    let created = 0
    const updatedIds = new Set<string>()
    const processedKeys = new Set<string>() // 이번 import에서 이미 처리한 key 추적 (중복 감지용)
    const newFailedRows: ImportFailedRow[] = []
    const newSkippedRows: ImportSkippedRow[] = []

    for (let rowIdx = 0; rowIdx < allRows.slice(1).length; rowIdx++) {
      const rawRow = allRows.slice(1)[rowIdx]!
      const row = Array.isArray(rawRow) ? rawRow : []
      function cellStr(val: unknown, colKey?: string): string {
        if (val === null || val === undefined) return ''
        if (typeof val === 'number') {
          const s = String(val)
          // version 필드: Excel이 "8.10" 등을 숫자 8.1로 변환하는 현상 보정 (x.1 → x.10)
          // 숫자로 들어온 경우에만 적용 (문자열 "8.1"은 그대로 유지)
          if (colKey === 'version' && /^\d+\.1$/.test(s)) return s.replace(/\.1$/, '.10')
          return s
        }
        if (typeof val === 'string' || typeof val === 'boolean') return String(val)
        // cellDates: true 로 인해 Date 객체가 올 수 있음 → YYYY-MM-DD로 변환
        if (val instanceof Date && !Number.isNaN(val.getTime())) {
          const y = val.getFullYear()
          const m = String(val.getMonth() + 1).padStart(2, '0')
          const d = String(val.getDate()).padStart(2, '0')
          return `${y}-${m}-${d}`
        }
        return ''
      }

      const ip = cellStr(row[ipIndex]).trim()

      // 행 원본 데이터 수집 (건너뜀 사유 표시용)
      const rawData: Record<string, string> = {}
      colKeys.forEach((k, i) => { const v = cellStr(row[i]).trim(); if (v) rawData[k] = v })

      if (!ip) {
        const nameIdx2 = colKeys.indexOf('name')
        const hostname2 = nameIdx2 >= 0 ? cellStr(row[nameIdx2]).trim() : ''

        if (!hostname2) {
          // IP도 hostname도 없음 → asset_id로 시도, 없으면 건너뜀
          const fields2Empty: Record<string, string> = {}
          colKeys.forEach((k, i) => {
            if (k === 'ip' || k === 'name' || k === 'asset_id' || k === '__asset_id__') return
            if (k === 'rack_no' || k === 'rack_unit_no') return  // 랙 위치는 rack_placements 가 원본
            const v = cellStr(row[i], k).trim()
            if (v) fields2Empty[k] = v
          })
          const importAssetId2Empty = assetIdIndex >= 0 ? cellStr(row[assetIdIndex]).trim() || null : null
          const existingByNo2Empty = importAssetId2Empty ? existingByAssetId.get(importAssetId2Empty) : undefined
          if (existingByNo2Empty) {
            const nextFields2Empty = { ...(existingByNo2Empty.fields ?? {}), ...fields2Empty }
            try {
              const updated2Empty = await patchImportedServer(String(existingByNo2Empty.id), { fields: nextFields2Empty, asset_id: importAssetId2Empty ?? existingByNo2Empty.assetId ?? null }, ((existingByNo2Empty.fields?.['자산유형'] as string) || fields2Empty['자산유형'] || importOverrideCategory.value || category.value || '서버'), existingByNo2Empty.version)
              rows.value = rows.value.map(r => r.id === existingByNo2Empty.id ? updated2Empty : r)
              existingByAssetId.set(importAssetId2Empty!, updated2Empty)
              updatedIds.add(String(existingByNo2Empty.id))
            } catch (err: unknown) {
              newFailedRows.push({ rowIndex: rowIdx + 2, ip: '', name: '', fields: fields2Empty, error: getErrorMessage(err, '오류'), isNew: false, retrying: false, retrySuccess: false })
            }
          } else if (importAssetId2Empty) {
            // Asset ID는 있지만 기존 레코드 없음 → 신규 생성
            const createF2Empty = { ...fields2Empty }
            try {
              const newServer2Empty = await createImportedServer('', '', Object.keys(createF2Empty).length > 0 ? createF2Empty : undefined, undefined, fields2Empty['자산유형'] || importOverrideCategory.value || category.value || '서버', importAssetId2Empty)
              rows.value = [newServer2Empty, ...rows.value]
              existingByAssetId.set(importAssetId2Empty, newServer2Empty)
              created++
            } catch (err: unknown) {
              newFailedRows.push({ rowIndex: rowIdx + 2, ip: '', name: '', fields: fields2Empty, error: getErrorMessage(err, '오류'), isNew: true, retrying: false, retrySuccess: false })
            }
          } else {
            const hasAnyData = Object.keys(rawData).some(k => k !== 'ip' && rawData[k])
            const reason = hasAnyData
              ? 'IP와 HostName이 모두 비어 있음 — 어떤 자산인지 특정할 수 없습니다.'
              : '해당 행 전체가 비어 있습니다.'
            newSkippedRows.push({ rowIndex: rowIdx + 2, ip: '', name: '', reason, rawData, retrying: false, retrySuccess: false })
          }
          continue
        }

        // IP 없고 hostname 있음 → hostname 기준으로 처리
        const fields2: Record<string, string> = {}
        colKeys.forEach((k, i) => {
          if (k === 'ip' || k === 'name' || k === 'asset_id' || k === '__asset_id__') return
          if (k === 'rack_no' || k === 'rack_unit_no') return  // 랙 위치는 rack_placements 가 원본
          let v = cellStr(row[i], k).trim()
          if (k === EOS_DATE_KEY && /^\d{4}-\d{2}-\d{2}/.test(v)) v = v.slice(0, 7)
          if (k === '운영체제') v = normalizeOsName(v)
          if (v) fields2[k] = v
        })
        const rowAssetType2 = fields2['자산유형'] || '서버'
        if (!fields2[EOS_STATUS_KEY]) {
          const eos = getAutoEos(fields2['운영체제'] ?? '', fields2['version'] ?? '')
            ?? (['네트워크', '정보보호시스템'].includes(rowAssetType2) ? getNetworkEos(fields2['운영체제'] ?? '') : null)
          if (eos) { fields2[EOS_STATUS_KEY] = eos.status; fields2[EOS_DATE_KEY] = eos.date }
        }

        const importAssetId2 = assetIdIndex >= 0 ? cellStr(row[assetIdIndex]).trim() || null : null
        const nameKey = `${hostname2}__${rowAssetType2}`
        const isNew2 = !existingByName.has(nameKey)
        try {
          const existing2 = existingByName.get(nameKey)
          if (existing2) {
            // hostname 기준 기존 서버 업데이트
            const nextFields2 = { ...(existing2.fields ?? {}), ...fields2 }
            // 중복 행 검사: 이미 처리한 key이고 변경 사항이 없으면 생략
            if (processedKeys.has(nameKey)) {
              const curFields2 = existing2.fields ?? {}
              const noFieldChange2 = Object.entries(nextFields2).every(([k, v]) => JSON.stringify(v) === JSON.stringify(curFields2[k] ?? ''))
              if (noFieldChange2) {
                newSkippedRows.push({ rowIndex: rowIdx + 2, ip: '', name: hostname2, reason: '중복 행 — 동일한 데이터가 이미 처리됨', rawData: { ...rawData }, retrying: false, retrySuccess: false, conflictWith: existing2 })
                processedKeys.add(nameKey)
                continue
              }
            }
            const updated2 = await patchImportedServer(String(existing2.id), { fields: nextFields2, asset_id: importAssetId2 ?? existing2.assetId ?? null }, rowAssetType2, existing2.version)
            rows.value = rows.value.map(r => r.id === existing2.id ? updated2 : r)
            existingByName.set(nameKey, updated2)
            updatedIds.add(String(existing2.id))
            processedKeys.add(nameKey)
          } else {
            // asset_id 기준 기존 레코드 폴백 조회
            const existingByNo2 = importAssetId2 ? existingByAssetId.get(importAssetId2) : undefined
            if (existingByNo2) {
              const nextFields2 = { ...(existingByNo2.fields ?? {}), ...fields2 }
              const updated2 = await patchImportedServer(String(existingByNo2.id), { fields: nextFields2, asset_id: importAssetId2 ?? existingByNo2.assetId ?? null }, (existingByNo2.fields?.['자산유형'] as string) || rowAssetType2, existingByNo2.version)
              rows.value = rows.value.map(r => r.id === existingByNo2.id ? updated2 : r)
              existingByName.set(nameKey, updated2)
              existingByAssetId.set(importAssetId2!, updated2)
              updatedIds.add(String(existingByNo2.id))
              processedKeys.add(nameKey)
            } else {
              // hostname만으로 신규 생성 (IP 빈 값)
              const createF2 = { ...fields2 }
              const newServer2 = await createImportedServer('', hostname2, Object.keys(createF2).length > 0 ? createF2 : undefined, undefined, rowAssetType2, importAssetId2)
              rows.value = [newServer2, ...rows.value]
              existingByName.set(nameKey, newServer2)
              if (importAssetId2) existingByAssetId.set(importAssetId2, newServer2)
              processedKeys.add(nameKey)
              created++
            }
          }
        } catch (rowErr2: unknown) {
          newFailedRows.push({
            rowIndex: rowIdx + 2,
            ip: '',
            name: hostname2,
            fields: { ...fields2 },
            error: getErrorMessage(rowErr2, '오류'),
            isNew: isNew2,
            retrying: false,
            retrySuccess: false,
          })
        }
        continue
      }

      const nameIdx = colKeys.indexOf('name')
      const hostname = nameIdx >= 0 ? cellStr(row[nameIdx]).trim() : ''

      // 동적 필드 수집
      const fields: Record<string, string> = {}
      colKeys.forEach((k, i) => {
        if (k === 'ip' || k === 'name' || k === 'asset_id' || k === '__asset_id__') return
        if (k === 'rack_no' || k === 'rack_unit_no') return  // 랙 위치는 rack_placements 가 원본
        let v = cellStr(row[i], k).trim()
        // EoS 종료 일자는 YYYY-MM 형식으로 정규화
        if (k === EOS_DATE_KEY && /^\d{4}-\d{2}-\d{2}/.test(v)) v = v.slice(0, 7)
        if (k === '운영체제') v = normalizeOsName(v)
        if (v) fields[k] = v
      })

      const rowAssetType = fields['자산유형'] || '서버'

      // 운영체제 + 버전이 있으면 EoS 자동 기입 (명시된 값이 없을 때만)
      if (!fields[EOS_STATUS_KEY]) {
        const eos = getAutoEos(fields['운영체제'] ?? '', fields['version'] ?? '')
          ?? (['네트워크', '정보보호시스템'].includes(rowAssetType) ? getNetworkEos(fields['운영체제'] ?? '') : null)
        if (eos) {
          fields[EOS_STATUS_KEY] = eos.status
          fields[EOS_DATE_KEY] = eos.date
        }
      }
      const importAssetId = assetIdIndex >= 0 ? cellStr(row[assetIdIndex]).trim() || null : null
      // ip + 자산유형 + hostname 복합키 → 같은 IP라도 hostname이 다르면 별개 레코드
      const rowKey = `${ip}__${rowAssetType}__${hostname}`

      // 매칭 우선순위: 1) asset_id  2) IP+자산유형+hostname
      const existingByNo = importAssetId ? existingByAssetId.get(importAssetId) : undefined
      const ipCandidate = existingByIp.get(rowKey)
      // asset_id가 있는데 IP 매칭 레코드의 asset_id와 다르면 → 별개 레코드
      const ipMatch = ipCandidate && (!importAssetId || !ipCandidate.assetId || ipCandidate.assetId === importAssetId)
        ? ipCandidate : undefined
      const existing = existingByNo ?? ipMatch
      const matchKey = existingByNo ? `assetId:${importAssetId}` : rowKey
      const isNew = !existing
      try {
        if (existing) {
          // 기존 서버 업데이트
          const nextFields = { ...(existing.fields ?? {}), ...fields }
          // 중복 행 검사: 이미 처리한 key이고 변경 사항이 없으면 생략
          if (processedKeys.has(matchKey)) {
            const curFields = existing.fields ?? {}
            const noFieldChange = Object.entries(nextFields).every(([k, v]) => JSON.stringify(v) === JSON.stringify(curFields[k] ?? ''))
            const noNameChange = !hostname || hostname === existing.name
            if (noFieldChange && noNameChange) {
              newSkippedRows.push({ rowIndex: rowIdx + 2, ip, name: hostname, reason: '중복 행 — 동일한 데이터가 이미 처리됨', rawData: { ...rawData }, retrying: false, retrySuccess: false, conflictWith: existing })
            } else {
              newSkippedRows.push({ rowIndex: rowIdx + 2, ip, name: hostname, reason: '중복 행 — 같은 자산을 다른 행에서 이미 처리함 (데이터 상이)', rawData: { ...rawData }, retrying: false, retrySuccess: false, conflictWith: existing })
            }
            continue
          }
          const patch: Record<string, unknown> = { fields: nextFields, asset_id: importAssetId ?? existing.assetId ?? null }
          if (hostname && hostname !== existing.name) patch['name'] = hostname
          if (ip && ip !== existing.ip) patch['ip'] = ip
          // asset_id로 다른 카테고리의 기존 자산을 찾은 경우, import 행의 (비어있을 수 있는) 자산유형이 아니라
          // 기존 자산의 실제 자산유형을 우선해 그 카테고리로 업데이트한다.
          const patchCategory = (existing.fields?.['자산유형'] as string) || rowAssetType
          const updated_ = await patchImportedServer(String(existing.id), patch, patchCategory, existing.version)
          rows.value = rows.value.map(r => r.id === existing.id ? updated_ : r)
          existingByIp.set(rowKey, updated_)
          if (importAssetId) existingByAssetId.set(importAssetId, updated_)
          updatedIds.add(String(existing.id))
          processedKeys.add(matchKey)
        } else {
          // 신규 서버 생성 — HostName 없으면 IP를 기본값으로 사용
          const createF = { ...fields }
          const newServer = await createImportedServer(ip, hostname || ip, Object.keys(createF).length > 0 ? createF : undefined, undefined, rowAssetType, importAssetId)
          rows.value = [newServer, ...rows.value]
          existingByIp.set(rowKey, newServer)
          if (importAssetId) existingByAssetId.set(importAssetId, newServer)
          processedKeys.add(rowKey)
          created++
        }
      } catch (rowErr: unknown) {
        const conflictWith = existingByIp.get(rowKey)
          ?? (hostname ? rows.value.find(r => r.name === hostname && !r.isDeleted) : null)
          ?? null
        newFailedRows.push({
          rowIndex: rowIdx + 2, // 엑셀 행 번호 (헤더=1, 첫 데이터=2)
          ip,
          name: hostname,
          fields: { ...fields },
          error: getErrorMessage(rowErr, '오류'),
          isNew,
          retrying: false,
          retrySuccess: false,
          conflictWith,
        })
      }
    }
    console.log('[Import] done — created:', created, '/ updatedIds.size:', updatedIds.size, '/ processedKeys.size:', processedKeys.size, '/ skipped:', newSkippedRows.length, '/ failed:', newFailedRows.length)

    if (newFailedRows.length > 0 || newSkippedRows.length > 0) {
      importFailedRows.value = newFailedRows
      importSkippedRows.value = newSkippedRows
      importResultTab.value = newFailedRows.length > 0 ? 'failed' : 'skipped'
      importFailDialog.value = true
    }

    const updated = updatedIds.size
    const skipped = newSkippedRows.length
    const totalVisible = filteredRows.value.length
    const totalAll = rows.value.length
    const filterNote = totalAll !== totalVisible
      ? ` — 필터로 인해 ${totalVisible}건 표시 중 (전체 ${totalAll}건)`
      : ''
    $q.notify({
      type: newFailedRows.length > 0 ? 'warning' : 'positive',
      message: `Import 완료: 신규 ${created}건, 업데이트 ${updated}건${skipped ? `, 건너뜀 ${skipped}건` : ''}${newFailedRows.length ? `, 실패 ${newFailedRows.length}건` : ''}${filterNote}`,
    })
  } catch (err: unknown) {
    const errMsg = err instanceof Error ? err.message : String(err)
    const lower = errMsg.toLowerCase()
    if (lower.includes('file is password') || (lower.includes('password') && !lower.includes('incorrect'))) {
      _showPasswordDialog()
    } else if (lower.includes('incorrect') || lower.includes('wrong')) {
      _showPasswordDialog()
      $q.notify({ type: 'negative', message: '비밀번호가 틀렸습니다.' })
    } else if (lower.includes('unsupported') || lower.includes('scheme')) {
      $q.notify({ type: 'negative', message: '지원하지 않는 암호화 방식입니다.' })
    } else {
      $q.notify({ type: 'negative', message: getErrorMessage(err, 'Import 실패') })
    }
  } finally {
    if (importBatchId.value) {
      try { await api.post(`/assets/imports/${importBatchId.value}/finish`) }
      catch { $q.notify({ type: 'warning', message: 'Import 종료 상태를 기록하지 못했습니다. 관리자가 이력에서 확인해 주세요.' }) }
    }
    importing.value = false
  }
}

onMounted(() => {
  void fetchEosMap()  // endoflife.date 에서 EoS 맵 로드 (백그라운드)
  void loadLocationOptions()  // 위치 옵션(환경설정) 로드
  void load()
})
</script>

<style scoped>
.asset-cat-tabs { border-bottom: 1px solid var(--bo-border); }
.asset-cat-tabs :deep(.q-tabs__arrow) { background: var(--bo-canvas); }
.asset-results .asset-filter-bar { padding: 8px 16px 14px; }
.asset-summary .asset-status-chip {
  border-radius: 6px;
  padding: 6px 10px;
  min-height: 32px;
  font-size: 13px;
}
.asset-summary .asset-status-chip.bg-grey-2 { background: transparent !important; color: var(--bo-secondary) !important; }
.asset-summary .asset-status-chip.asset-status-all {
  background: var(--bo-accent-soft) !important;
  color: var(--bo-accent-ink) !important;
}
.asset-status-chip strong { font-weight: 650; margin-left: 6px; font-variant-numeric: tabular-nums; }
.asset-results .sticky-header-table thead tr th { background: var(--bo-surface-subtle); }
.asset-results .sticky-header-table tbody tr:hover { background: var(--bo-surface-subtle); }
@media (max-width: 599px) {
  .asset-summary { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 4px; margin-left: 0; }
  .asset-summary .q-space { display: none; }
  .asset-summary .asset-status-chip { margin: 0; padding-inline: 6px; min-height: 34px; }
  .asset-summary .asset-status-chip :deep(.q-chip__content) { justify-content: center; }
  .asset-summary .asset-trash-chip { grid-column: 1 / -1; justify-self: end; }
  .asset-page-heading .asset-toolbar { justify-content: flex-end; }
}
.asset-toolbar {
  min-height: 40px;
}
.asset-summary {
  min-height: 32px;
}
.asset-summary :deep(.q-chip) {
  margin-top: 0;
  margin-bottom: 0;
}
.bulk-delete-guide {
  border: 1px solid #ffcdd2;
  background: #fff5f5;
}
.trash-guide {
  border: 1px solid #cfd8dc;
  background: #f5f7f8;
}
.bulk-select-col {
  width: 48px;
  min-width: 48px;
  max-width: 48px;
  padding-left: 8px !important;
  padding-right: 8px !important;
  text-align: center;
  background: #fff8f8 !important;
}
.asset-filter-bar {
  min-height: 64px;
  padding-top: 12px;
  padding-bottom: 12px;
}
.asset-filter-bar :deep(.q-field__control) {
  min-height: 40px;
  height: 40px;
}
@media (max-width: 599px) {
  .asset-filter-bar > .q-field.col {
    flex: 1 1 calc(100% - 8px);
    order: 2;
    width: calc(100% - 8px);
  }
  .asset-filter-bar > .q-btn { margin-left: auto; }
}
.advanced-filter-count {
  min-width: 18px;
  min-height: 18px;
  justify-content: center;
  font-size: 11px;
  line-height: 18px;
}
.asset-advanced-filter {
  background: #f8f9fc;
  padding-bottom: 18px;
}
.asset-advanced-filter__header {
  min-height: 42px;
}
.asset-advanced-filter :deep(.q-field__control) {
  min-height: 44px;
  height: 44px;
}
.asset-advanced-filter :deep(.q-field__label) {
  color: #616161;
  font-weight: 500;
}
.advanced-filter-field :deep(.q-field__native),
.advanced-filter-field :deep(.q-field__input) {
  min-width: 0;
  overflow: hidden;
  text-overflow: ellipsis;
  white-space: nowrap;
}
.conflict-diff-table {
  border-collapse: collapse;
  font-size: 12px;
  width: 100%;
  margin-top: 2px;
}
.conflict-diff-table th,
.conflict-diff-table td {
  border: 1px solid #e0e0e0;
  padding: 3px 8px;
  white-space: nowrap;
}
.conflict-diff-table th {
  background: #f5f5f5;
  font-weight: 600;
  color: #555;
}
.conflict-diff-table .diff-row {
  background: #fff8e1;
}
.conflict-diff-table .diff-row td:first-child {
  font-weight: 600;
}
.conflict-diff-table .diff-row td:nth-child(2) {
  color: #b71c1c;
  text-decoration: line-through;
}
.conflict-diff-table .diff-row td:nth-child(3) {
  color: #1b5e20;
  font-weight: 600;
}

.sticky-header-table thead tr th {
  position: sticky;
  top: 0;
  z-index: 2;
  background: white;
  height: 44px;
  padding: 0 12px;
  vertical-align: middle;
}
.sticky-header-table tbody td {
  height: 44px;
  padding: 6px 12px;
  vertical-align: middle;
}
.sticky-header-table :deep(.q-table__bottom) {
  min-height: 48px;
}

.sticky-actions-col {
  position: sticky;
  right: 0;
  background: white;
  box-shadow: -2px 0 4px rgba(0, 0, 0, 0.08);
}

thead .sticky-actions-col {
  z-index: 4;
}

tbody .sticky-actions-col {
  z-index: 1;
}

.doc-table {
  border-collapse: collapse;
  border: 1px solid #9e9e9e;
  font-size: 13px;
}
.doc-table th,
.doc-table td {
  border: 1px solid #9e9e9e;
}
.section-title-cell {
  background-color: #d6d6d6;
  font-weight: bold;
  text-align: center;
  padding: 5px 10px;
  font-size: 13px;
}
.label-cell {
  background-color: #f0f0f0;
  font-weight: 500;
  padding: 5px 10px;
  white-space: nowrap;
  vertical-align: middle;
  font-size: 12px;
  width: 120px;
}
.value-cell {
  background-color: #ffffff;
  padding: 5px 10px;
  vertical-align: middle;
  font-size: 13px;
}

/* 회색 구분 바 */
.gray-section-bar {
  background: #f5f5f5;
  padding: 8px 16px;
  font-size: 12px;
  color: #888;
  text-align: center;
  letter-spacing: 0.5px;
}

/* EoS 배너 */
.eos-banner--unknown { background: #f5f5f5; color: #616161; }
.eos-banner {
  display: flex;
  align-items: center;
  gap: 12px;
  padding: 8px 12px;
  border-radius: 6px;
  font-size: 13px;
}
.eos-banner--active {
  background: #e8f5e9;
  color: #2e7d32;
}
.eos-banner--maintenance {
  background: #e3f2fd;
  color: #1565c0;
}
.eos-banner--warning {
  background: #fff3e0;
  color: #e65100;
}
.eos-banner--eos {
  background: #fce4ec;
  color: #c62828;
}
.eos-item {
  display: flex;
  align-items: center;
  gap: 6px;
}
.eos-item-label {
  font-size: 11px;
  opacity: 0.7;
}
.eos-sep {
  opacity: 0.4;
}

/* 상세보기 값 표시 */
.top-field-value {
  font-size: 16px;
  color: #333;
  border-bottom: 1px solid rgba(0, 0, 0, 0.1);
  flex: 1;
  padding: 4px 0;
  min-height: 32px;
  line-height: 24px;
  min-width: 0;
  overflow-wrap: anywhere;
}
@media (max-width: 600px) {
  .asset-detail-ip { flex-wrap: wrap; row-gap: 6px; }
  .asset-detail-ip .top-field-value { min-width: calc(100% - 92px); }
}

.asset-detail-drawer .form-field {
  justify-content: flex-end;
}
.asset-clickable-table :deep(tbody tr) {
  cursor: pointer;
}
.asset-clickable-table [role='button']:focus-visible {
  outline: 2px solid var(--q-primary);
  outline-offset: 2px;
}
.asset-detail-drawer .q-tab-panel > .q-card__section {
  padding-left: 16px;
  padding-right: 16px;
}

/* 삭제된 행 스타일 */
.cell-deleted {
  text-decoration: line-through;
  background-color: #f5f5f5 !important;
  color: rgba(0, 0, 0, 0.35) !important;
}
.cell-deleted-actions > * {
  opacity: 0.7;
}
.cell-deleted-actions {
  background-color: #f5f5f5 !important;
}
.col-item:hover {
  background: #f5f5f5;
  border-radius: 4px;
}
.col-item-ghost {
  opacity: 0.4;
  background: #c8ebfb;
}
.cursor-grab {
  cursor: grab;
}
.cursor-grab:active {
  cursor: grabbing;
}
</style>

<style scoped src="../../css/asset-detail-fields.css"></style>

<style scoped>
.storage-location-links { margin: 16px -16px 0; }
</style>

<style scoped src="../../css/asset-form-layout.css"></style>
