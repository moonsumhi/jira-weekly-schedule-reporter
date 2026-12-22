<template>
  <q-dialog :model-value="modelValue" maximized transition-show="slide-up" transition-hide="slide-down"
    @update:model-value="handleDialogUpdate" @hide="dialogHistory.restoreScroll">
    <q-card :class="['work-document', { 'work-document--dark': theme.appearanceMode === 'dark' }]" :dark="theme.appearanceMode === 'dark'">
      <input ref="presetFileInput" type="file" accept=".hwp,.hwpx,.doc,.docx" hidden @change="importPresetFile" />
      <header class="document-topbar">
        <q-btn flat round dense icon="arrow_back" :aria-label="backLabel || '목록으로 돌아가기'" :disable="saving || editorUploading" @click="close" />
        <div class="document-breadcrumb"><span>작업 관리</span><q-icon name="chevron_right" size="16px" /><strong>{{ title }}</strong></div>
        <q-space />
        <span class="reading-badge"><span />{{ editing ? (creating ? '작성 모드' : '수정 모드') : '읽기 모드' }}</span>
        <q-btn flat round dense icon="close" aria-label="상세 닫기" :disable="saving || editorUploading" @click="close" />
      </header>

      <q-tabs v-if="entry && !editing && !creating" v-model="activeTab" dense no-caps align="left"
        class="document-tabs" active-color="primary" indicator-color="primary" @update:model-value="onTabChange">
        <q-tab name="document" label="문서 내용" />
        <q-tab name="history" label="이력 관리" />
      </q-tabs>

      <div v-if="loading" class="document-loading"><q-spinner size="36px" color="primary" /><span>문서를 불러오고 있습니다</span></div>
      <div v-else-if="error" class="document-loading" role="alert">
        <span>{{ error }}</span><q-btn outline color="primary" label="다시 불러오기" @click="emit('retry')" />
      </div>
      <div v-else-if="entry && activeTab === 'history' && !editing" class="document-history">
        <div class="document-history-content">
          <div class="document-history-heading">
            <div><h2>이력 관리</h2><p>{{ documentTitle }} · 수정과 내보내기 기록을 최신순으로 표시합니다.</p></div>
            <q-btn flat round dense icon="refresh" aria-label="이력 새로고침" :loading="exportHistoryLoading" @click="loadExportHistory" />
          </div>
          <div v-if="exportHistoryLoading && !exportHistory.length" class="revision-loading"><q-spinner color="primary" size="28px" /> 이력을 불러오는 중입니다.</div>
          <div v-else-if="exportHistoryError" class="revision-error" role="alert">
            {{ exportHistoryError }} <q-btn flat dense label="다시 불러오기" @click="loadExportHistory" />
          </div>
          <q-timeline v-else-if="combinedHistory.length" color="blue-grey-4">
            <q-timeline-entry v-for="item in combinedHistory" :key="item.key"
              :title="item.kind === 'revision' ? (item.revision.action === 'CREATE' ? '문서 작성' : '문서 수정') : '문서 내보내기'"
              :subtitle="formatDate(item.changedAt)" :icon="item.kind === 'revision' ? 'edit_note' : 'download'">
              <template v-if="item.kind === 'revision'">
                <div>{{ item.revision.changedBy || '수정자 미등록' }} · v{{ item.revision.version }}</div>
                <div v-if="item.revision.changedSections.length" class="document-history-detail">수정한 부분: {{ item.revision.changedSections.join(', ') }}</div>
                <q-btn v-if="item.revision.action === 'UPDATE' && item.revision.hasDiff" flat dense no-caps color="primary"
                  icon="compare_arrows" label="수정 전후 비교" class="q-mt-xs" @click="openRevision(item.revision)" />
                <div v-else-if="item.revision.action === 'UPDATE'" class="document-history-detail">이전 이력으로 비교 자료가 없습니다.</div>
              </template>
              <template v-else>
                <div>{{ item.exported.exportedBy || '수행자 미등록' }} · {{ exportFormatLabels[item.exported.format] }}</div>
                <div class="document-history-detail">사유: {{ item.exported.reason }}</div>
              </template>
            </q-timeline-entry>
          </q-timeline>
          <div v-else class="revision-empty">기록된 이력이 없습니다.</div>
        </div>
      </div>
      <div v-else-if="entry" :class="['document-layout', { 'is-editing': editing }]">
        <aside class="document-sidebar">
          <div class="sidebar-label">문서 목차 <span>{{ sections.length }}</span></div>
          <nav class="document-nav" aria-label="문서 목차">
            <button v-for="(section, index) in sections" :key="index" type="button"
              :class="['document-nav-item', { active: activeSection === index }]"
              :aria-current="activeSection === index ? 'location' : undefined" @click="goToSection(index)">
              <span class="nav-number">{{ String(index + 1).padStart(2, '0') }}</span><span>{{ displaySectionTitle(section) }}</span>
            </button>
          </nav>
          <div class="sidebar-metadata">
            <q-icon name="description" size="22px" />
            <div class="sidebar-meta-title">문서 정보</div>
            <dl><dt>작성자</dt><dd>{{ entry.createdBy || '—' }}</dd><dt>작성일</dt><dd>{{ formatDate(entry.createdAt) }}</dd>
              <dt>최종 수정자</dt><dd>{{ entry.updatedBy || entry.createdBy || '미등록' }}</dd>
              <dt>최종 수정</dt><dd>{{ formatDate(entry.updatedAt) }}</dd><dt>버전</dt><dd>v{{ entry.version }}</dd></dl>
          </div>
        </aside>

        <main ref="scrollArea" class="document-scroll" @scroll="updateActiveSection">
          <article class="document-paper">
            <header class="document-hero">
              <div class="document-kind"><q-icon name="article" size="16px" />{{ title }}</div>
              <h1>{{ documentTitle }}</h1>
              <div class="document-byline">
                <span><q-icon name="person_outline" />{{ entry.createdBy || '작성자 미등록' }}</span>
                <span v-if="workDate"><q-icon name="event" />{{ workDate }}</span>
                <span v-else><q-icon name="schedule" />{{ formatDate(entry.createdAt) }}</span>
              </div>
            </header>

            <DeploymentLinks v-if="(inspectionLinks || resultInspectionLinks) && !creating" :entry-id="entry.id" @navigate="closeImmediately" />
            <div v-if="(inspectionLinks || resultInspectionLinks) && !creating && canViewInspection" class="document-inspection-link">
              <InspectionLinks :key="`${entry.id}:${entry.version}`" :work-plan-id="inspectionLinks ? entry.id : undefined" :work-result-id="resultInspectionLinks ? entry.id : undefined" :allow-add="false" @navigate="closeImmediately" />
            </div>
            <WorkDocumentAssets v-if="linkAssets" v-model="editableAssets" :editing="editing" :disable="!!saving" @navigate="closeImmediately" />

            <template v-if="editing">
              <div v-if="saveWarning" class="document-save-warning" role="alert"><q-icon name="info" size="19px" /><span>{{ saveWarning }}</span></div>
              <div v-if="hasImportedExtraContent" class="document-save-warning" role="alert"><q-icon name="warning" size="19px" /><span>가져온 내용 중 양식에 반영되지 않은 항목이 남아 있습니다. 필요한 내용은 해당 항목에 옮겨 작성한 뒤, 남은 미반영 내용만 정리하면 저장할 수 있습니다.</span></div>
              <WorkDocumentInspectionOptions v-if="inspectionLinks && canViewInspection" v-model="inspection"
                :entry-id="creating ? undefined : entry.id" :assets="editableAssets" :data="editableData" :disable="!!saving"
                :dark="theme.appearanceMode === 'dark'" />
              <InlineDocumentEditor v-model="editableData" :sections="sections" @uploading="editorUploading = $event" />
            </template>
            <template v-else-if="view === 'markdown'">
              <WorkResultContent v-if="importedExtraPanels" :content="importedExtraPanels.base" :section-titles="markdownSectionTitles" />
              <WorkResultContent v-else :content="markdown" :section-titles="markdownSectionTitles" />
              <section
                v-if="importedExtraPanels"
                :data-section-index="importedExtraPanels.index"
                class="document-section imported-extra-section"
              >
                <div class="section-heading">
                  <span class="section-number">{{ String(importedExtraPanels.index + 1).padStart(2, '0') }}</span>
                  <h2>가져온 추가 내용</h2>
                </div>
                <div class="imported-extra-columns">
                  <article class="imported-extra-panel">
                    <h3>원본 확인</h3>
                    <WorkResultContent v-if="importedExtraPanels.original" :content="importedExtraPanels.original" />
                    <div v-else class="section-empty">원본 내용이 없습니다.</div>
                  </article>
                </div>
              </section>
            </template>
            <template v-else>
            <section v-for="(section, index) in sections" :key="index" :data-section-index="index" class="document-section">
              <div class="section-heading"><span class="section-number">{{ String(index + 1).padStart(2, '0') }}</span>
                <h2>{{ displaySectionTitle(section) }}</h2><span v-if="section.multiple" class="section-count">{{ sectionRows(section).length }}개 항목</span></div>

              <div v-if="isWorkTable(section)" class="document-table-scroll" tabindex="0" role="region" :aria-label="`${displaySectionTitle(section)} 표, 가로 스크롤 가능`">
                <table :class="['document-work-table', { 'incident-table': isIncidentTimeline(section) }]">
                  <thead><tr><th scope="col" class="row-number">No.</th><th v-for="field in tableFields(section)" :key="field.label" scope="col" :class="fieldColumnClass(field)">{{ field.label }}</th></tr></thead>
                  <tbody>
                    <template v-for="(row, rowIndex) in sectionRows(section)" :key="rowIndex">
                    <tr>
                      <th scope="row" class="row-number">{{ rowIndex + 1 }}</th>
                      <td v-for="field in tableFields(section)" :key="field.label" :class="fieldColumnClass(field)">
                        <template v-if="field.type === 'image'">
                          <div v-if="images(row[field.label]).length" class="document-images">
                            <button v-for="(src, imageIndex) in images(row[field.label])" :key="imageIndex" type="button" class="document-image"
                              :aria-label="`${field.label} ${imageIndex + 1} 확대`" @click="previewSource = src">
                              <img :src="src" :alt="`${field.label} ${imageIndex + 1}`" loading="lazy" /><span><q-icon name="zoom_in" />확대</span>
                            </button>
                          </div><div v-else class="field-empty">—</div>
                        </template>
                        <WorkResultContent v-else-if="developmentImages(section, field).length" :content="comparisonMarkdown(row, [field, ...developmentImages(section, field)])" />
                        <WorkResultContent v-else-if="isMarkdownValue(row[field.label], row[`${field.label}__format`])" :content="String(row[field.label] ?? '')" />
                        <div v-else :class="['field-value', { 'field-empty': isEmpty(row[field.label]) }]">{{ displayFieldValue(row[field.label], field) }}</div>
                      </td>
                    </tr>
                    </template>
                    <tr v-if="!sectionRows(section).length"><td :colspan="tableFields(section).length + 1" class="field-empty">등록된 항목이 없습니다.</td></tr>
                  </tbody>
                </table>
              </div>
              <div v-else-if="section.multiple" class="document-steps">
                <div v-for="(row, rowIndex) in sectionRows(section)" :key="rowIndex" class="document-step">
                  <div class="step-rail"><span>{{ String(rowIndex + 1).padStart(2, '0') }}</span></div>
                  <div class="step-card"><div class="document-field-groups">
                    <div v-for="group in workResultFieldGroups({ ...section, fields: visibleFields(section) })" :key="group.label" :class="['document-field-group', { 'comparison-side': group.label, 'whole-document': section.title === '문서 본문' }]">
                      <div v-if="group.label" class="comparison-heading">{{ group.label }}</div>
                      <template v-if="group.label">
                        <WorkResultContent v-if="comparisonMarkdown(row, group.fields)" :content="comparisonMarkdown(row, group.fields)" />
                        <div v-else class="field-empty">작성된 내용이 없습니다.</div>
                      </template>
                      <div v-else class="document-fields">
                    <div v-for="field in group.fields" :key="field.label" :class="['document-field', { wide: isWide(field, row[field.label]) }]">
                      <div class="field-label">{{ field.label }}</div>
                      <template v-if="field.type === 'image'">
                        <div v-if="images(row[field.label]).length" class="document-images">
                          <button v-for="(src, imageIndex) in images(row[field.label])" :key="imageIndex" type="button" class="document-image"
                            :aria-label="`${field.label} ${imageIndex + 1} 확대`" @click="previewSource = src">
                            <img :src="src" :alt="`${field.label} ${imageIndex + 1}`" loading="lazy" /><span><q-icon name="zoom_in" />확대</span>
                          </button>
                        </div><div v-else class="field-empty">등록된 이미지가 없습니다</div>
                      </template>
                      <WorkResultContent v-else-if="isMarkdownValue(row[field.label], row[`${field.label}__format`])" :content="String(row[field.label] ?? '')" />
                      <div v-else :class="['field-value', { 'field-empty': isEmpty(row[field.label]) }]">{{ displayFieldValue(row[field.label], field) }}</div>
                    </div>
                      </div>
                    </div>
                  </div></div>
                </div>
                <div v-if="!sectionRows(section).length" class="section-empty">등록된 항목이 없습니다.</div>
              </div>

              <div v-else class="document-fields single-fields">
                <div v-for="field in visibleFields(section)" :key="field.label" :class="['document-field', { wide: isWide(field, sectionRecord(section)[field.label]) }]">
                  <div class="field-label">{{ field.label }}</div>
                  <template v-if="field.type === 'image'">
                    <div v-if="images(sectionRecord(section)[field.label]).length" class="document-images">
                      <button v-for="(src, imageIndex) in images(sectionRecord(section)[field.label])" :key="imageIndex" type="button" class="document-image"
                        :aria-label="`${field.label} ${imageIndex + 1} 확대`" @click="previewSource = src">
                        <img :src="src" :alt="`${field.label} ${imageIndex + 1}`" loading="lazy" /><span><q-icon name="zoom_in" />확대</span>
                      </button>
                    </div><div v-else class="field-empty">등록된 이미지가 없습니다</div>
                  </template>
                  <WorkResultContent v-else-if="isMarkdownValue(sectionRecord(section)[field.label], sectionRecord(section)[`${field.label}__format`])" :content="String(sectionRecord(section)[field.label] ?? '')" />
                  <div v-else :class="['field-value', { 'field-empty': isEmpty(sectionRecord(section)[field.label]) }]">{{ displayFieldValue(sectionRecord(section)[field.label], field) }}</div>
                </div>
              </div>
            </section>
            <div v-if="!sections.length" class="section-empty">표시할 문서 항목이 없습니다.</div>
            </template>
            <div class="document-end"><span />문서 끝<span /></div>
          </article>
        </main>
      </div>
      <div v-else class="document-loading">표시할 문서가 없습니다.</div>

      <footer class="document-footer">
        <span class="footer-note"><q-icon name="description" />{{ title }}</span><q-space />
        <q-btn-dropdown v-if="editing && presetTemplateId" outline no-caps icon="bookmark" label="프리셋"
          :disable="saving || editorUploading || presetBusy" :loading="presetBusy" @show="void loadPresets()">
          <q-list style="min-width: 280px; max-height: 340px; overflow: auto">
            <q-item-label header>내 프리셋 {{ presets.length }}/20</q-item-label>
            <q-item v-for="preset in presets" :key="preset.id">
              <q-item-section>{{ preset.name }}</q-item-section>
              <q-item-section side><div class="row no-wrap">
                <q-btn flat dense color="primary" label="적용" @click="applyPreset(preset)" />
                <q-btn flat dense round icon="delete_outline" color="negative" :aria-label="`${preset.name} 프리셋 삭제`" @click="removePreset(preset)" />
              </div></q-item-section>
            </q-item>
            <q-item v-if="!presets.length"><q-item-section class="text-grey">저장된 프리셋이 없습니다.</q-item-section></q-item>
            <q-separator />
            <q-item clickable v-close-popup :disable="presets.length >= 20" @click="promptSavePreset">
              <q-item-section avatar><q-icon name="bookmark_add" /></q-item-section><q-item-section>현재 내용으로 저장</q-item-section>
            </q-item>
            <q-item clickable v-close-popup :disable="presets.length >= 20" @click="presetFileInput?.click()">
              <q-item-section avatar><q-icon name="upload_file" /></q-item-section><q-item-section>HWP/Word에서 가져오기</q-item-section>
            </q-item>
          </q-list>
        </q-btn-dropdown>
        <q-btn v-if="editing && importWarnings?.length" flat no-caps icon="error_outline" color="negative" label="에러 메시지" @click="emit('show-import-warnings')" />
        <q-btn v-if="!editing && !creating && entry && !entry.isDeleted" flat no-caps icon="delete_outline" color="negative" label="삭제" :disable="saving || exporting" @click="requestDelete" />
        <q-btn v-if="editing" flat no-caps :label="creating ? '작성 취소' : '수정 취소'" :disable="saving || editorUploading" @click="cancelEdit" />
        <q-btn v-if="editing" color="primary" no-caps icon="save" label="저장" :disable="editorUploading" :loading="saving" @click="requestSave" />
        <q-btn v-else-if="!creating" outline no-caps icon="edit_note" label="수정" :disable="loading || !entry || entry.isDeleted" @click="startEdit" />
        <q-btn-dropdown v-if="!editing" outline no-caps icon="download" label="내보내기" :loading="exporting" :disable="loading || !entry || exporting">
          <q-list>
            <q-item clickable v-close-popup @click="requestExport('md-zip')"><q-item-section>Markdown + 이미지 (.zip)</q-item-section></q-item>
            <q-item clickable v-close-popup :disable="!entry?.originalFile" @click="requestExport('original')"><q-item-section>{{ originalDownloadLabel }}</q-item-section></q-item>
            <q-item clickable v-close-popup @click="requestExport('hwp')"><q-item-section>HWP 내보내기</q-item-section></q-item>
            <q-item clickable v-close-popup @click="requestExport('docx')"><q-item-section>Word (.docx)</q-item-section></q-item>
          </q-list>
        </q-btn-dropdown>
      </footer>

      <q-dialog :model-value="!!previewSource" @update:model-value="previewSource = ''">
        <q-card class="document-preview" :dark="theme.appearanceMode === 'dark'"><q-btn flat round icon="close" class="preview-close" aria-label="이미지 닫기" v-close-popup />
          <img :src="previewSource" alt="문서 이미지 확대" /></q-card>
      </q-dialog>

      <q-dialog v-model="exportReasonDialog">
        <q-card class="export-history-dialog" :dark="theme.appearanceMode === 'dark'">
          <q-card-section class="row items-center no-wrap">
            <div class="col">
              <div class="text-h6">내보내기 사유</div>
              <div class="text-caption text-grey-7">{{ exportFormatLabels[exportTarget || 'md-zip'] }} 파일을 내보내는 사유를 입력해 주세요.</div>
            </div>
            <q-btn flat round dense icon="close" aria-label="닫기" v-close-popup />
          </q-card-section>
          <q-separator />
          <q-card-section>
            <q-input
              v-model="exportReason"
              outlined
              autofocus
              type="textarea"
              autogrow
              maxlength="1000"
              counter
              label="내보내기 사유"
              placeholder="예: 운영 변경 작업 검토 및 공유"
            />
          </q-card-section>
          <q-card-actions align="right">
            <q-btn flat label="취소" v-close-popup />
            <q-btn color="primary" icon="download" label="내보내기" :disable="!exportReason.trim()" @click="confirmExport" />
          </q-card-actions>
        </q-card>
      </q-dialog>

      <q-dialog v-model="revisionDialog">
        <q-card class="revision-dialog" :dark="theme.appearanceMode === 'dark'">
          <q-card-section class="row items-start no-wrap">
            <div class="col">
              <div class="text-h6">문서 수정 비교 · v{{ revisionDetail?.version ?? selectedRevision?.version }}</div>
              <div v-if="revisionDetail" class="text-caption text-grey-7">
                {{ revisionDetail.changedBy || '수정자 미등록' }} · {{ formatDate(revisionDetail.changedAt) }}
                <span v-if="revisionDetail.changedSections.length"> · {{ revisionDetail.changedSections.join(', ') }}</span>
              </div>
            </div>
            <q-btn flat round dense icon="close" aria-label="비교 창 닫기" v-close-popup />
          </q-card-section>
          <q-separator />
          <q-card-section v-if="revisionLoading" class="revision-loading">
            <q-spinner size="28px" color="primary" /> 비교 내용을 불러오고 있습니다.
          </q-card-section>
          <q-card-section v-else-if="revisionError" class="revision-error">
            <q-icon name="info_outline" /> {{ revisionError }}
          </q-card-section>
          <q-card-section v-else-if="revisionDetail" class="revision-dialog-body">
            <q-banner v-if="revisionDetail.changesTruncated" dense class="bg-amber-1 text-brown-9 q-mb-md">
              변경 내용이 커서 일부 값은 미리보기로 표시됩니다.
            </q-banner>
            <div v-if="revisionDisplayChanges.length" class="revision-diff-scroll">
              <table class="revision-diff-table">
                <thead><tr><th>수정 위치</th><th>수정 전</th><th>수정 후</th></tr></thead>
                <tbody>
                  <template v-for="group in revisionDisplayChanges" :key="group.key">
                    <tr v-if="group.occurrences > 1" class="revision-duplicate-row">
                      <td colspan="3">같은 변경 내용이 {{ group.occurrences }}건 있어 한 번만 표시합니다.</td>
                    </tr>
                    <tr>
                    <td class="revision-location-cell">
                      <div v-for="path in group.paths" :key="path">{{ revisionPathLabel(path) }}</div>
                    </td>
                    <td class="revision-side-cell">
                      <img v-if="revisionImage(group.change.before, group.change.beforePresent)" :src="revisionImage(group.change.before, group.change.beforePresent) || ''" alt="수정 전 이미지" />
                      <div v-else-if="!group.change.beforePresent" class="revision-no-content">내용 없음</div>
                      <WorkResultContent
                        v-else-if="revisionIsMarkdown(group.change)"
                        :content="revisionComparisonText(group.change.before, true)"
                        :revision-before="revisionComparisonText(group.change.before, group.change.beforePresent)"
                        :revision-after="revisionComparisonText(group.change.after, group.change.afterPresent)"
                        revision-side="before"
                        revision-only-changes
                      />
                      <pre v-else><template v-for="(segment, segmentIndex) in revisionTextDiff(revisionComparisonText(group.change.before, group.change.beforePresent), revisionComparisonText(group.change.after, group.change.afterPresent))" :key="segmentIndex"><span v-if="segment.kind === 'removed'" class="revision-removed">−{{ segment.text }}</span></template></pre>
                    </td>
                    <td class="revision-side-cell">
                      <img v-if="revisionImage(group.change.after, group.change.afterPresent)" :src="revisionImage(group.change.after, group.change.afterPresent) || ''" alt="수정 후 이미지" />
                      <div v-else-if="!group.change.afterPresent" class="revision-no-content">내용 없음</div>
                      <WorkResultContent
                        v-else-if="revisionIsMarkdown(group.change)"
                        :content="revisionComparisonText(group.change.after, true)"
                        :revision-before="revisionComparisonText(group.change.before, group.change.beforePresent)"
                        :revision-after="revisionComparisonText(group.change.after, group.change.afterPresent)"
                        revision-side="after"
                        revision-only-changes
                      />
                      <pre v-else><template v-for="(segment, segmentIndex) in revisionTextDiff(revisionComparisonText(group.change.before, group.change.beforePresent), revisionComparisonText(group.change.after, group.change.afterPresent))" :key="segmentIndex"><span v-if="segment.kind === 'added'" class="revision-added">+{{ segment.text }}</span></template></pre>
                    </td>
                    </tr>
                  </template>
                </tbody>
              </table>
            </div>
            <div v-else class="revision-empty">이번 저장에서 문서 내용 변경은 없습니다.</div>
          </q-card-section>
        </q-card>
      </q-dialog>
    </q-card>
  </q-dialog>
</template>

<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { onBeforeRouteLeave, onBeforeRouteUpdate } from 'vue-router'
import { createDialogHistory } from 'src/utils/dialogHistory'
import { useQuasar } from 'quasar'
import { formEntryService, type FormEntry, type FormEntryExportFormat, type FormEntryExportHistory, type FormEntryRevisionDetail, type FormEntryRevisionSummary, type WorkDocumentAsset } from 'src/services/formEntries'
import WorkDocumentAssets from './WorkDocumentAssets.vue'
import type { FormField, FormSection } from 'src/services/formTemplates'
import { comparisonMarkdown, workResultFieldGroups } from 'src/utils/workResultFields'
import WorkResultContent from './WorkResultContent.vue'
import InlineDocumentEditor from './InlineDocumentEditor.vue'
import { formEntryMarkdown } from 'src/utils/formEntryMarkdown'
import { useAuthStore } from 'stores/auth'
import { useThemeStore } from 'src/stores/theme'
import DeploymentLinks from './DeploymentLinks.vue'
import InspectionLinks from './inspection/InspectionLinks.vue'
import WorkDocumentInspectionOptions from './inspection/WorkDocumentInspectionOptions.vue'
import type { WorkDocumentInspection } from 'src/services/workDocumentInspection'
import { getErrorMessage } from 'src/utils/http/error'
import { hasMeaningfulImportedContent } from 'src/utils/importedExtraContent'
import { workDocumentPresetService, type WorkDocumentPreset } from 'src/services/workDocumentPresets'

type EditableData = Record<string, Record<string, unknown> | Record<string, unknown>[]>
type ImportWarning = { summary?: boolean; section?: string; field?: string; row?: number | null; message: string; sourcePreview?: string }
const props = defineProps<{ modelValue: boolean; loading: boolean; entry: FormEntry | null; title: string; sections: FormSection[]; creating?: boolean; exporting?: boolean; saving?: boolean; linkAssets?: boolean; inspectionLinks?: boolean; resultInspectionLinks?: boolean; saveWarning?: string; error?: string; backLabel?: string; importWarnings?: ImportWarning[]; presetTemplateId?: string | undefined }>()
const auth = useAuthStore()
const theme = useThemeStore()
const canViewInspection = computed(() => auth.me?.isAdmin || auth.me?.permissions?.includes('server_check'))
const view = ref<'markdown'>('markdown')
const activeTab = ref<'document' | 'history'>('document')
const editing = ref(false)
const inspection = ref<WorkDocumentInspection | null>(null)
const editableData = ref<EditableData>({})
const editableAssets = ref<WorkDocumentAsset[]>([])
const editorUploading = ref(false)
const editSnapshot = ref('')
const $q = useQuasar()
const presets = ref<WorkDocumentPreset[]>([])
const presetBusy = ref(false)
const presetFileInput = ref<HTMLInputElement | null>(null)
let presetRequest = 0

async function loadPresets(): Promise<void> {
  const templateId = props.presetTemplateId
  if (!templateId) { presets.value = []; return }
  const request = ++presetRequest
  try {
    const loaded = await workDocumentPresetService.list(templateId)
    if (request === presetRequest) presets.value = loaded
  } catch (error) {
    if (request === presetRequest) $q.notify({ type: 'negative', message: getErrorMessage(error, '프리셋을 불러오지 못했습니다.') })
  }
}

function promptSavePreset(): void {
  $q.dialog({
    title: '프리셋 저장', message: '현재 작성 내용을 이 문서 종류의 내 프리셋으로 저장합니다.',
    prompt: { model: '', type: 'text', label: '프리셋 이름', isValid: (value: string) => value.trim().length > 0 && value.trim().length <= 80 },
    cancel: true,
  }).onOk((name: string) => { void savePreset(name) })
}

async function savePreset(name: string): Promise<void> {
  if (!props.presetTemplateId || presetBusy.value) return
  presetBusy.value = true
  try {
    const data = JSON.parse(JSON.stringify(editableData.value)) as EditableData
    delete data['문서 본문'] // 재생성되는 Markdown 스냅샷은 프리셋에 담지 않는다.
    await workDocumentPresetService.create(props.presetTemplateId, name.trim(), data)
    await loadPresets()
    $q.notify({ type: 'positive', message: '프리셋을 저장했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '프리셋을 저장하지 못했습니다.') })
  } finally { presetBusy.value = false }
}

function applyPreset(preset: WorkDocumentPreset): void {
  $q.dialog({ title: '프리셋 적용', message: '현재 작성 내용을 프리셋 내용으로 바꿀까요?', cancel: true })
    .onOk(() => {
      editableData.value = JSON.parse(JSON.stringify(preset.data)) as EditableData
      emit('preset-applied')
      $q.notify({ type: 'positive', message: '프리셋을 적용했습니다. 내용을 확인한 뒤 저장해 주세요.' })
    })
}

function removePreset(preset: WorkDocumentPreset): void {
  $q.dialog({ title: '프리셋 삭제', message: `“${preset.name}” 프리셋을 삭제할까요?`, cancel: true })
    .onOk(() => { void (async () => {
      try {
        await workDocumentPresetService.remove(preset.id)
        await loadPresets()
        $q.notify({ type: 'positive', message: '프리셋을 삭제했습니다.' })
      } catch (error) {
        $q.notify({ type: 'negative', message: getErrorMessage(error, '프리셋을 삭제하지 못했습니다.') })
      }
    })() })
}

function importPresetFile(event: Event): void {
  const input = event.target as HTMLInputElement
  const file = input.files?.[0]
  input.value = ''
  if (!file || !props.presetTemplateId) return
  const templateId = props.presetTemplateId
  const defaultName = file.name.replace(/\.(hwp|hwpx|doc|docx)$/i, '').slice(0, 80)
  $q.dialog({
    title: '파일을 프리셋으로 가져오기',
    prompt: { model: defaultName, type: 'text', label: '프리셋 이름', isValid: (value: string) => value.trim().length > 0 && value.trim().length <= 80 },
    cancel: true,
  }).onOk((name: string) => { void (async () => {
    presetBusy.value = true
    try {
      const preset = await workDocumentPresetService.importFile(templateId, name.trim(), file)
      await loadPresets()
      $q.notify({ type: preset.warnings?.length ? 'warning' : 'positive',
        message: preset.warnings?.length ? '프리셋을 저장했습니다. 가져오지 못한 항목이 있을 수 있으니 적용 후 확인해 주세요.' : '파일을 프리셋으로 저장했습니다.' })
    } catch (error) {
      $q.notify({ type: 'negative', message: getErrorMessage(error, '파일을 프리셋으로 가져오지 못했습니다.') })
    } finally { presetBusy.value = false }
  })() })
}
const revisionDialog = ref(false)
const revisionLoading = ref(false)
const revisionError = ref('')
const selectedRevision = ref<FormEntryRevisionSummary | null>(null)
const revisionDetail = ref<FormEntryRevisionDetail | null>(null)
const revisionDisplayChanges = computed(() => {
  const changes = revisionDetail.value?.changes ?? []
  const isDocumentBodySnapshot = (path: string) => path
    .replace(/\[[^\]]*\]/g, '')
    .replace(/[.\s]/g, '')
    .startsWith('\uBB38\uC11C\uBCF8\uBB38')
  const compactText = (value: unknown, present: boolean) => revisionComparisonText(value, present)
    .normalize('NFKC')
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, '$1')
    .replace(/<[^>]*>/g, '')
    .replace(/[^0-9a-z\uAC00-\uD7A3]/gi, '')
    .toLowerCase()
  const bodyChanges = changes.filter(change => isDocumentBodySnapshot(change.path))
  const fieldChanges = changes.filter(change => !isDocumentBodySnapshot(change.path))
  const mirroredBodyPaths = new Set(bodyChanges.filter(bodyChange => {
    const bodyBefore = compactText(bodyChange.before, bodyChange.beforePresent)
    const bodyAfter = compactText(bodyChange.after, bodyChange.afterPresent)
    return fieldChanges.some(fieldChange => {
      const fieldBefore = compactText(fieldChange.before, fieldChange.beforePresent)
      const fieldAfter = compactText(fieldChange.after, fieldChange.afterPresent)
      return fieldBefore.length >= 4 && fieldAfter.length >= 4
        && bodyBefore.includes(fieldBefore)
        && bodyAfter.includes(fieldAfter)
    })
  }).map(change => change.path))
  const grouped = new Map<string, {
    key: string
    change: FormEntryRevisionDetail['changes'][number]
    paths: string[]
    occurrences: number
  }>()
  for (const change of changes) {
    if (isDocumentBodySnapshot(change.path) && mirroredBodyPaths.has(change.path)) continue
    const before = revisionComparisonText(change.before, change.beforePresent)
    const after = revisionComparisonText(change.after, change.afterPresent)
    const visibleDiff = revisionTextDiff(before, after)
      .filter((segment) => segment.kind !== 'same')
      .map((segment) => ({
        kind: segment.kind,
        text: segment.text.replace(/\s+/g, ' ').trim(),
      }))
      .filter((segment) => segment.text.length > 0)
    const key = visibleDiff.length
      ? JSON.stringify(visibleDiff)
      : JSON.stringify(['no-visible-text-change', change.path])
    const existing = grouped.get(key)
    if (existing) {
      existing.occurrences += 1
      if (!existing.paths.includes(change.path)) existing.paths.push(change.path)
    } else {
      grouped.set(key, { key, change, paths: [change.path], occurrences: 1 })
    }
  }
  return [...grouped.values()]
})
async function openRevision(revision: FormEntryRevisionSummary) {
  if (revision.action !== 'UPDATE' || !props.entry) return
  selectedRevision.value = revision
  revisionDetail.value = null
  revisionError.value = ''
  revisionDialog.value = true
  revisionLoading.value = true
  try {
    revisionDetail.value = await formEntryService.getRevision(props.entry.id, revision.version)
  } catch (error: unknown) {
    revisionError.value = getErrorMessage(error, '비교 이력을 불러오지 못했습니다.')
  } finally {
    revisionLoading.value = false
  }
}
function revisionValue(value: unknown, present: boolean): string {
  if (!present) return '값 없음'
  if (value == null || value === '') return '빈 값'
  if (typeof value === 'string') return value
  try { return JSON.stringify(value, null, 2) ?? '값을 표시할 수 없습니다.' } catch { return '값을 표시할 수 없습니다.' }
}
function revisionComparisonText(value: unknown, present: boolean): string {
  if (!present || value == null) return ''
  return typeof value === 'string' ? value : revisionValue(value, true)
}
function revisionPathLabel(path: string): string {
  const labels: string[] = []
  const rowIndexes: number[] = []
  for (const match of path.matchAll(/([^.[\]]+)|\[(\d+)\]/g)) {
    if (match[1]) labels.push(match[1].trim())
    else if (match[2]) rowIndexes.push(Number(match[2]))
  }
  const label = labels.join(' › ')
  const rows = rowIndexes.map(index => (index + 1) + '행').join(', ')
  return label + (rows ? ' (' + rows + ')' : '') || path
}
function revisionIsMarkdown(change: FormEntryRevisionDetail['changes'][number]): boolean {
  return (change.beforePresent && isMarkdownValue(change.before)) || (change.afterPresent && isMarkdownValue(change.after))
}
type RevisionTextSegment = { kind: 'same' | 'added' | 'removed'; text: string }
function revisionTextDiff(beforeText: string, afterText: string): RevisionTextSegment[] {
  const before = Array.from(beforeText)
  const after = Array.from(afterText)
  const rowSize = after.length + 1
  const cellCount = (before.length + 1) * rowSize
  if (cellCount > 500_000) {
    let prefixLength = 0
    while (prefixLength < before.length && prefixLength < after.length && before[prefixLength] === after[prefixLength]) prefixLength += 1
    let suffixLength = 0
    while (suffixLength < before.length - prefixLength && suffixLength < after.length - prefixLength && before[before.length - suffixLength - 1] === after[after.length - suffixLength - 1]) suffixLength += 1
    const fallback: RevisionTextSegment[] = [
      { kind: 'same', text: before.slice(0, prefixLength).join('') },
      { kind: 'removed', text: before.slice(prefixLength, before.length - suffixLength).join('') },
      { kind: 'added', text: after.slice(prefixLength, after.length - suffixLength).join('') },
      { kind: 'same', text: suffixLength ? before.slice(before.length - suffixLength).join('') : '' },
    ]
    return fallback.filter(segment => segment.text.length > 0)
  }

  const matrix = new Uint32Array(cellCount)
  const matrixValue = (row: number, column: number) => matrix[row * rowSize + column] ?? 0
  for (let beforeIndex = before.length - 1; beforeIndex >= 0; beforeIndex -= 1) {
    for (let afterIndex = after.length - 1; afterIndex >= 0; afterIndex -= 1) {
      const cell = beforeIndex * rowSize + afterIndex
      matrix[cell] = before[beforeIndex] === after[afterIndex]
        ? matrixValue(beforeIndex + 1, afterIndex + 1) + 1
        : Math.max(matrixValue(beforeIndex + 1, afterIndex), matrixValue(beforeIndex, afterIndex + 1))
    }
  }

  const segments: RevisionTextSegment[] = []
  const append = (kind: RevisionTextSegment['kind'], character: string) => {
    const last = segments[segments.length - 1]
    if (last?.kind === kind) last.text += character
    else segments.push({ kind, text: character })
  }
  let beforeIndex = 0
  let afterIndex = 0
  while (beforeIndex < before.length || afterIndex < after.length) {
    const beforeCharacter = before[beforeIndex]
    const afterCharacter = after[afterIndex]
    if (beforeIndex < before.length && afterIndex < after.length && beforeCharacter === afterCharacter) {
      append('same', beforeCharacter!)
      beforeIndex += 1
      afterIndex += 1
    } else if (afterIndex < after.length && (beforeIndex === before.length || matrixValue(beforeIndex, afterIndex + 1) >= matrixValue(beforeIndex + 1, afterIndex))) {
      append('added', afterCharacter!)
      afterIndex += 1
    } else {
      append('removed', beforeCharacter!)
      beforeIndex += 1
    }
  }
  return segments
}
function revisionImage(value: unknown, present: boolean): string | null {
  if (!present || typeof value !== 'string') return null
  return /^(data:image\/|\/api\/uploads\/form_entries\/|https?:\/\/[^\s]+\.(?:png|jpe?g|gif|webp|bmp)(?:\?[^\s]*)?$)/i.test(value) ? value : null
}
function cloneEntryData(): EditableData { return JSON.parse(JSON.stringify(props.entry?.data ?? {})) as EditableData }
function cloneEntryAssets() { return (props.entry?.linkedAssets ?? []).map(asset => ({ ...asset })) }
function snapshot(value: EditableData): string { return JSON.stringify({ data: value, assets: editableAssets.value.map(a => a.id) }) }
const isEditDirty = computed(() => editing.value && (!!inspection.value || snapshot(editableData.value) !== editSnapshot.value))
function importedExtraSection() {
  return props.sections.find((section) => section.title.replaceAll(' ', '') === '가져온추가내용')
}
function importedExtraEditorText(): string {
  const section = importedExtraSection()
  if (!section) return ''
  const stored = editableData.value[section.title]
  const rows = Array.isArray(stored) ? stored : stored ? [stored] : []
  const contentField = section.fields.find((field) => field.label.replaceAll(' ', '') === '내용')?.label
    ?? section.fields[0]?.label
  if (!contentField) return ''
  return rows
    .map((row) => row && typeof row[contentField] === 'string' ? row[contentField] : '')
    .join('\n\n')
}
const hasImportedExtraContent = computed(() => {
  if (!editing.value) return false
  return hasMeaningfulImportedContent(importedExtraEditorText())
})
function startEdit() {
  activeTab.value = 'document'
  inspection.value = null
  editorUploading.value = false
  editableData.value = cloneEntryData()
  editableAssets.value = cloneEntryAssets()
  editSnapshot.value = snapshot(editableData.value)
  editing.value = true
}
function requestSave(): void {
  if (hasImportedExtraContent.value) {
    $q.notify({ type: 'warning', message: '가져온 내용 중 양식에 반영되지 않은 항목이 남아 있습니다. 필요한 내용은 해당 항목에 옮겨 작성한 뒤, 남은 미반영 내용만 정리하면 저장할 수 있습니다.', timeout: 10000 })
    return
  }
  const extraSection = importedExtraSection()
  if (extraSection) delete editableData.value[extraSection.title]
  emit('save', editableData.value, props.linkAssets ? editableAssets.value.map(asset => asset.id) : undefined, inspection.value)
}
function discardEdit() {
  inspection.value = null
  editorUploading.value = false
  editableData.value = cloneEntryData()
  editableAssets.value = cloneEntryAssets()
  editSnapshot.value = snapshot(editableData.value)
  editing.value = false
}
function confirmDiscard(onOk: () => void): void {
  if (!isEditDirty.value) {
    onOk()
    return
  }
  $q.dialog({
    title: '저장하지 않은 변경사항이 있습니다',
    message: '저장하지 않고 닫으시겠습니까?',
    cancel: { label: '취소', flat: true },
    ok: { label: '닫기', color: 'negative' },
  }).onOk(onOk)
}
function cancelEdit() {
  confirmDiscard(() => {
    discardEdit()
    if (props.creating) closeImmediately()
  })
}
function withoutDocumentTitle(source: string): string {
  const lines = source.split('\n')
  if (/^\s*#\s+/.test(lines[0] ?? '')) {
    lines.shift()
    while (lines[0]?.trim() === '') lines.shift()
  }
  return lines.join('\n')
}
const markdown = computed(() => withoutDocumentTitle(formEntryMarkdown(
  props.title,
  props.sections,
  props.entry?.data ?? {},
  window.location.origin,
)))
type ImportedExtraPanels = { index: number; base: string; original: string; mapping: string }
function normalizedHeading(value: string): string {
  return value.replace(/[\s*_`~]/g, '').toLocaleLowerCase()
}
function markdownSectionBody(source: string, headings: RegExpMatchArray[], index: number): string {
  const current = headings[index]
  if (!current || current.index == null) return ''
  const start = current.index + current[0].length
  const next = headings[index + 1]
  const end = next?.index ?? source.length
  return source.slice(start, end).trim()
}
const importedExtraPanels = computed<ImportedExtraPanels | null>(() => {
  const source = markdown.value
  const headingPattern = /^##\s+([^\n]+?)\s*$/gm
  const headings = [...source.matchAll(headingPattern)]
  const extraIndex = headings.findIndex((heading) => normalizedHeading(heading[1] ?? '') === '가져온추가내용')
  const extraSection = props.sections.findIndex((section) => normalizedHeading(section.title) === '가져온추가내용')
  if (extraSection < 0) return null

  const storedExtra = props.entry?.data[props.sections[extraSection]?.title ?? '']
  const storedRows = Array.isArray(storedExtra) ? storedExtra : storedExtra ? [storedExtra] : []
  const rawExtra = storedRows.map((row) => {
    if (!row || typeof row !== 'object' || Array.isArray(row)) return ''
    const record = row as Record<string, unknown>
    const value = record['내용'] ?? record['문서 본문'] ?? Object.values(record).find((item) => typeof item === 'string')
    return typeof value === 'string' ? value : ''
  }).filter(Boolean).join('\n\n').trim()

  const extraHeading = extraIndex >= 0 ? headings[extraIndex] : undefined
  const base = extraHeading?.index != null ? source.slice(0, extraHeading.index).trim() : source
  // The imported-extra block may contain its own level-two headings
  // ("원본 내용" and "매핑 확인"), so it extends to the end of the document.
  const generatedExtra = extraHeading ? source.slice(extraHeading.index + extraHeading[0].length).trim() : ''
  const extraSource = rawExtra || generatedExtra
  if (!extraSource) return null
  const extraHeadings = [...extraSource.matchAll(headingPattern)]
  const originalIndex = extraHeadings.findIndex((heading) => normalizedHeading(heading[1] ?? '') === '원본내용')
  const mappingIndex = extraHeadings.findIndex((heading) => normalizedHeading(heading[1] ?? '') === '매핑확인')
  const original = originalIndex >= 0 ? markdownSectionBody(extraSource, extraHeadings, originalIndex) : extraSource
  const mapping = mappingIndex >= 0 ? markdownSectionBody(extraSource, extraHeadings, mappingIndex) : ''
  return { index: extraSection, base, original, mapping }
})
function displaySectionTitle(section: FormSection): string {
  const normalized = section.title.replace(/\s/g, '')
  if (normalized === '기본정보') return '작업 개요'
  if (normalized === '작업시간표') return '세부 작업 절차'
  const fields = section.fields.map((field) => field.label.replace(/\s/g, ''))
  if (normalized === '담당자' && fields.some((label) => ['검토의견', '서명', '검토내용'].includes(label))) return '검토/서명'
  return section.title
}
const markdownSectionTitles = computed(() => props.sections.map(displaySectionTitle))
const originalDownloadLabel = '원본 파일 다운로드'
watch(() => [props.modelValue, props.entry?.id, props.entry?.version, props.loading, props.creating], () => {
  if (props.modelValue && editing.value && props.saveWarning) return
  inspection.value = null
  editorUploading.value = false
  view.value = 'markdown'
  editing.value = Boolean(props.creating && props.modelValue && props.entry)
  editableData.value = cloneEntryData()
  editableAssets.value = cloneEntryAssets()
  editSnapshot.value = snapshot(editableData.value)
})
function isWorkTable(section: FormSection): boolean {
  const title = section.title.replace(/\s/g, '')
  return isIncidentTimeline(section) || isWorkTarget(section) || (['작업내용', '개발내용', '세부작업내용'].includes(title) && section.fields.length > 1)
}
function visibleFields(section: FormSection): FormField[] {
  const title = section.title.replace(/\s/g, '')
  const isTestSection = title === '\uD14C\uC2A4\uD2B8\uACC4\uD68D'
    || title.startsWith('\uD14C\uC2A4\uD2B8\uCF00\uC774\uC2A4')
    || title.startsWith('\uD14C\uC2A4\uD2B8\uACB0\uACFC')
  if (!isTestSection) return section.fields
  return section.fields.filter((field) => {
    const label = field.label.replace(/\s/g, '').toLowerCase()
    return label !== 'no' && label !== 'no.' && label !== '\uBC88\uD638'
  })
}
function isIncidentTimeline(section: FormSection): boolean {
  return section.title.replace(/\s/g, '') === '발생경과및조치사항'
}
function isWorkTarget(section: FormSection): boolean { return section.title.replace(/\s/g, '') === '작업대상' }
function isDevelopmentImage(field: FormField): boolean {
  return field.type === 'image' && field.label.replace(/\s/g, '') === '개발이미지'
}
function fieldColumnClass(field: FormField): string | undefined {
  return field.label.replace(/\s/g, '') === '제목' ? 'title-column' : undefined
}
function developmentImages(section: FormSection, field: FormField): FormField[] {
  const target = section.fields.find(item => item.label === '세부 작업 내용')
    ?? section.fields.find(item => item.type === 'textarea')
  return field === target ? section.fields.filter(isDevelopmentImage) : []
}
function tableFields(section: FormSection): FormField[] {
  const fields = visibleFields(section).filter(field => !isDevelopmentImage(field))
  if (!isWorkTarget(section)) return fields
  const note = fields.find(field => field.label.trim() === '비고')
  const ordered = fields.filter(field => field.label.trim() !== '비고')
  if (!note) return ordered
  const hostnameIndex = ordered.findIndex(field => field.label.replace(/\s/g, '').toUpperCase() === 'HOSTNAME')
  ordered.splice(hostnameIndex >= 0 ? hostnameIndex + 1 : ordered.length, 0, note)
  return ordered
}
const emit = defineEmits<{ 'update:modelValue': [value: boolean]; save: [value: EditableData, assetIds?: string[], inspection?: WorkDocumentInspection | null]; export: [reason: string]; 'export-file': [format: 'hwp' | 'docx', reason: string]; 'download-original': [reason: string]; 'show-import-warnings': []; 'preset-applied': []; delete: [entry: FormEntry]; retry: [] }>()
const scrollArea = ref<HTMLElement | null>(null)
const activeSection = ref(0)
const previewSource = ref('')
const exportReasonDialog = ref(false)
const exportReason = ref('')
const exportTarget = ref<FormEntryExportFormat | null>(null)
const exportHistoryLoading = ref(false)
const exportHistoryError = ref('')
const exportHistory = ref<FormEntryExportHistory[]>([])
type DocumentHistoryItem =
  | { kind: 'revision'; key: string; changedAt: string | null | undefined; revision: FormEntryRevisionSummary }
  | { kind: 'export'; key: string; changedAt: string | null | undefined; exported: FormEntryExportHistory }
const combinedHistory = computed<DocumentHistoryItem[]>(() => [
  ...(props.entry?.revisionHistory ?? []).map((revision): DocumentHistoryItem => ({
    kind: 'revision', key: `revision-${revision.version}-${revision.action}`, changedAt: revision.changedAt, revision,
  })),
  ...exportHistory.value.map((exported): DocumentHistoryItem => ({
    kind: 'export', key: `export-${exported.id}`, changedAt: exported.exportedAt, exported,
  })),
].sort((a, b) => (Date.parse(b.changedAt ?? '') || 0) - (Date.parse(a.changedAt ?? '') || 0)))
let historyRequest = 0
const exportFormatLabels: Record<FormEntryExportFormat, string> = {
  hwp: 'HWP',
  docx: 'Word (.docx)',
  'md-zip': 'Markdown + 이미지 (.zip)',
  original: '원본 파일',
}
function requestExport(format: FormEntryExportFormat) {
  if (!props.entry || props.exporting) return
  exportTarget.value = format
  exportReason.value = ''
  exportReasonDialog.value = true
}
function confirmExport() {
  const reason = exportReason.value.trim()
  const format = exportTarget.value
  if (!reason || !format) return
  exportReasonDialog.value = false
  if (format === 'md-zip') emit('export', reason)
  else if (format === 'original') emit('download-original', reason)
  else emit('export-file', format, reason)
}
function onTabChange(tab: string | number) {
  if (tab === 'history') void loadExportHistory()
}
async function loadExportHistory() {
  if (!props.entry || exportHistoryLoading.value) return
  const request = ++historyRequest
  const entryId = props.entry.id
  exportHistoryLoading.value = true
  exportHistoryError.value = ''
  try {
    const items = await formEntryService.getExportHistory(entryId)
    if (request === historyRequest) exportHistory.value = items
  } catch (error: unknown) {
    if (request === historyRequest) exportHistoryError.value = getErrorMessage(error, '내보내기 이력을 불러오지 못했습니다.')
  } finally {
    if (request === historyRequest) exportHistoryLoading.value = false
  }
}
watch(() => [props.modelValue, props.entry?.id], () => {
  ++historyRequest
  activeTab.value = 'document'
  exportHistory.value = []
  exportHistoryError.value = ''
  exportHistoryLoading.value = false
})
watch(() => props.exporting, (exporting, wasExporting) => {
  if (wasExporting && !exporting && activeTab.value === 'history') void loadExportHistory()
})
type DocumentRow = Record<string, unknown>
function asRecord(value: unknown): DocumentRow { return value && typeof value === 'object' && !Array.isArray(value) ? value as DocumentRow : {} }
function sectionRecord(section: FormSection): DocumentRow { return asRecord(props.entry?.data[section.title]) }
function sectionRows(section: FormSection): DocumentRow[] {
  const value = props.entry?.data[section.title]
  return Array.isArray(value) ? value.map(asRecord) : value ? [asRecord(value)] : []
}
function displayValue(value: unknown): string {
  if (value == null || value === '') return '-'
  if (typeof value === 'boolean') return value ? '예' : '아니오'
  if (typeof value === 'number' || typeof value === 'string') return String(value)
  return Array.isArray(value) ? value.map(displayValue).join('\n') : JSON.stringify(value)
}
function isCompletionField(field: FormField): boolean {
  const label = field.label.replace(/[\s*_()[\]{}:：/\\-]/g, '')
  return label === '완료여부' || (label.includes('완료') && label.includes('여부'))
}
function completionChoice(value: unknown): boolean | null {
  if (value === true || value === false) return value
  if (typeof value !== 'string') return null
  if (value === 'true' || value === '성공' || value === '예') return true
  if (value === 'false' || value === '실패' || value === '아니오') return false
  return null
}
function displayFieldValue(value: unknown, field: FormField): string {
  const choice = isCompletionField(field) ? completionChoice(value) : null
  return choice === null ? displayValue(value) : (choice ? '성공' : '실패')
}
function isEmpty(value: unknown) { return value == null || value === '' || (Array.isArray(value) && !value.length) }
function images(value: unknown): string[] { return (Array.isArray(value) ? value : [value]).filter((item): item is string => typeof item === 'string' && !!item.trim()) }
function isMarkdownValue(value: unknown, format?: unknown): boolean {
  if (typeof value !== 'string' || !value.trim()) return false
  if (format === 'markdown') return true
  const lines = value.split(/\r?\n/)
  return lines.some((line, index) => {
    const separator = lines[index + 1] ?? ''
    return /^\s*\|.*\|\s*$/.test(line)
      && /^\s*\|(?:\s*:?-{3,}:?\s*\|)+\s*$/.test(separator)
  })
}
function isWide(field: FormField, value: unknown) { return field.fullWidth || field.type === 'textarea' || field.type === 'image' || displayValue(value).length > 90 || displayValue(value).includes('\n') }
function findField(labels: string[]): string {
  for (const section of props.sections.filter((item) => !item.multiple)) {
    const record = sectionRecord(section)
    for (const label of labels) { if (!isEmpty(record[label])) return displayValue(record[label]) }
  }
  return ''
}
const documentTitle = computed(() => findField(['작업명', '작업 제목', '제목', '작업 명', '문서명', '신청명', '처리 목적']) || props.title)
const workDate = computed(() => findField(['작업 일시', '작업 기간 (시작)', '작업일', '신청일자', '신청일', '작성일']).replace('T', ' '))
function formatDate(value?: string | null) {
  if (!value) return '—'
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '—' : date.toLocaleString('sv-SE', { timeZone: 'Asia/Seoul' }).slice(0, 16)
}
function closeImmediately() { emit('update:modelValue', false) }
function close() { if (!props.saving) confirmDiscard(closeImmediately) }
const dialogHistory = createDialogHistory(window, () => {
  // Keep Back contained in this dialog if saving or discard confirmation keeps it open.
  void dialogHistory.setOpen(true)
  if (!editorUploading.value) close()
})
watch(() => props.modelValue, (open) => { void dialogHistory.setOpen(open) }, { immediate: true })
async function closeBeforeNavigation() {
  if (props.modelValue) closeImmediately()
  await dialogHistory.close()
}
onBeforeRouteLeave(closeBeforeNavigation)
onBeforeRouteUpdate(closeBeforeNavigation)
onBeforeUnmount(() => dialogHistory.dispose())
function requestDelete() { if (props.entry && !props.entry.isDeleted) emit('delete', props.entry) }
function handleDialogUpdate(open: boolean) {
  if (open) emit('update:modelValue', true)
  else close()
}
function goToSection(index: number) {
  const element = scrollArea.value?.querySelector<HTMLElement>(`[data-section-index="${index}"]`)
  element?.scrollIntoView({ behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth', block: 'start' })
  activeSection.value = index
}
function updateActiveSection() {
  const area = scrollArea.value
  if (!area) return
  const top = area.getBoundingClientRect().top + 90
  let current = 0
  area.querySelectorAll<HTMLElement>('[data-section-index]').forEach((element, index) => {
    if (element.getBoundingClientRect().top <= top) current = index
  })
  activeSection.value = current
}
watch(() => [props.modelValue, props.entry?.id, props.loading], async () => {
  activeSection.value = 0
  previewSource.value = ''
  await nextTick()
  if (scrollArea.value) scrollArea.value.scrollTop = 0
})
</script>

<style scoped src="./workDocument.css"></style>
<style scoped>
.document-save-warning { display: flex; gap: 8px; padding: 12px; margin-bottom: 16px; border-radius: 8px; background: #fff4de; color: #775521; font-size: 13px; line-height: 1.7; }
.document-save-warning .q-icon { flex-shrink: 0; margin-top: 2px; }
.document-tabs { flex-shrink: 0; padding: 0 24px; background: #fff; border-bottom: 1px solid var(--line); }
.document-history { flex: 1; min-height: 0; overflow-y: auto; padding: 32px 24px; }
.document-history-content { max-width: 900px; min-height: 100%; margin: 0 auto; padding: 32px 40px; background: #fff; border: 1px solid var(--line); border-radius: 10px; }
.document-history-heading { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; margin-bottom: 28px; }
.document-history-heading h2 { margin: 0 0 6px; font-size: 22px; line-height: 1.3; }
.document-history-heading p { margin: 0; color: var(--muted); font-size: 13px; }
.document-history-detail { margin-top: 6px; white-space: pre-wrap; overflow-wrap: anywhere; color: var(--muted); }
:global(body.body--dark) .document-tabs, :global(body.body--dark) .document-history-content { background: #182334; }
.work-document--dark .document-tabs, .work-document--dark .document-history-content { background: #182334; color: #e2e8f0; border-color: #334155; }
.work-document--dark .revision-diff-table th { background: #223047; color: #e2e8f0; }
.work-document--dark .revision-diff-table td { background: #182334; color: #e2e8f0; }
.work-document--dark .revision-duplicate-row td { background: #3b321e; color: #f6d98f; }
.work-document--dark .imported-extra-panel { background: #182334; border-color: #475569; }
.work-document--dark .document-save-warning { background: #3b321e; color: #f6d98f; }
@media (max-width: 600px) { .document-tabs { padding: 0 12px; }.document-history { padding: 12px; }.document-history-content { padding: 20px; } }
.revision-dialog { display: flex; flex-direction: column; width: min(1200px, 94vw); max-width: 94vw; max-height: 90vh; }
.revision-dialog-body { min-height: 0; overflow: auto; }
.revision-loading, .revision-error, .revision-empty { display: flex; align-items: center; justify-content: center; gap: 10px; min-height: 140px; color: var(--muted); text-align: center; }
.revision-added { padding: 1px 3px; border-radius: 3px; background: #cffafe; color: #0e7490; font-weight: 700; }
.revision-removed { padding: 1px 3px; border-radius: 3px; background: #ffedd5; color: #c2410c; font-weight: 700; }
.revision-diff-scroll { max-width: 100%; overflow: auto; border: 1px solid var(--line); border-radius: 8px; }
.revision-diff-table { width: 100%; min-width: 760px; table-layout: fixed; border-collapse: collapse; }
.revision-diff-table th { padding: 10px 12px; background: #f8fafc; font-weight: 700; text-align: center; border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); }
.revision-diff-table th:first-child, .revision-diff-table td:first-child { width: 22%; }
.revision-diff-table th:nth-child(2), .revision-diff-table td:nth-child(2), .revision-diff-table th:nth-child(3), .revision-diff-table td:nth-child(3) { width: 39%; }
.revision-diff-table td { padding: 12px; vertical-align: top; border-right: 1px solid var(--line); border-bottom: 1px solid var(--line); text-align: left; }
.revision-duplicate-row td { padding: 6px 12px; background: #fefce8; color: #854d0e; font-size: 12px; text-align: left; }
.revision-location-cell { overflow-wrap: anywhere; color: var(--muted); font-size: 13px; }
.revision-location-cell > div + div { margin-top: 6px; }
.revision-side-cell { overflow-wrap: anywhere; }
.revision-no-content { color: var(--muted); font-style: italic; }
.revision-diff-table pre { max-height: 360px; margin: 0; overflow: auto; white-space: pre-wrap; overflow-wrap: anywhere; font: inherit; line-height: 1.6; }
.revision-diff-table img { display: block; max-width: 100%; max-height: 360px; object-fit: contain; }
.revision-diff-table .work-result-content { max-width: 100%; overflow-wrap: anywhere; }
.document-inspection-link { display: flex; justify-content: flex-end; margin: 0 0 12px; }
.imported-extra-columns { display: grid; grid-template-columns: minmax(0, 1fr); gap: 18px; align-items: start; }
.imported-extra-panel { min-width: 0; padding: 18px; border: 1px solid #cbd5e1; border-radius: 10px; background: #fff; }
.imported-extra-panel h3 { margin: 0 0 14px; padding-bottom: 10px; border-bottom: 2px solid #94a3b8; font-size: 16px; font-weight: 700; text-align: center; }
.imported-extra-panel:last-child h3 { border-bottom-color: var(--q-primary); color: var(--q-primary); }
.imported-extra-panel :deep(.work-result-content) { font-size: 13px; }
.export-history-dialog { width: min(1000px, 94vw); max-width: 94vw; max-height: 90vh; overflow: hidden; }
</style>
