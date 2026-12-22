<template>
  <article class="deployment-sheet" :data-kind="report.kind" :aria-label="report.filename">
    <section v-for="(page, index) in report.pages" :key="index" class="paper">
      <template v-for="(part, i) in page" :key="i">
        <h2 v-if="part.type === 'title'">{{ part.text }}</h2>
        <h3 v-else-if="part.type === 'heading' || part.type === 'attachment'" :class="part.type">
          {{ part.text }}
        </h3>
        <div v-else-if="part.type === 'table'" class="grid-wrap">
          <table :class="part.style">
            <colgroup>
              <col v-for="(size, c) in part.widths" :key="c" :style="{ width: size + '%' }" />
            </colgroup>
            <template v-for="(row, r) in part.rows" :key="r">
              <tr>
                <template v-for="(cell, c) in row" :key="c">
                  <component
                    :is="r === 0 ? 'th' : 'td'"
                    v-if="span(part, r, c)"
                    v-bind="span(part, r, c)"
                    :class="{ prose: proseColumn(part.style, c, part.widths.length) }"
                  >
                    <DeploymentReportInline
                      v-if="draft && part.edits?.[r]?.[c]"
                      :parts="part.edits[r]![c]!"
                      :draft="draft"
                    />
                    <template v-else-if="part.markdown?.[r]?.[c]">
                      <div
                        v-for="(section, n) in part.markdown[r]![c]!"
                        :key="n"
                        class="report-section"
                      >
                        <span v-if="section.prefix" class="report-prefix">{{
                          section.prefix
                        }}</span>
                        <DeploymentReportMarkdown
                          :text="section.text"
                          :allow-images="allowsReportImages(section.field)"
                        />
                        <span v-if="section.suffix" class="report-suffix">{{
                          section.suffix.trimStart()
                        }}</span>
                      </div>
                    </template>
                    <template v-else>{{ cell }}</template>
                    <template v-if="!draft || !part.edits?.[r]?.[c]">
                      <img
                        v-for="(src, j) in part.images?.[r]?.[c]"
                        :key="src"
                        :src="src"
                        :alt="(c ? '작업 후' : '작업 전') + ' 사진 ' + (j + 1)"
                      />
                    </template>
                  </component>
                </template>
              </tr>
            </template>
          </table>
        </div>
        <p v-else-if="part.schedule && editSchedule" class="label">
          <button type="button" class="schedule-edit" @click="emit('schedule')">
            {{ part.text }}
            <q-icon name="edit" size="14px" />
            <q-tooltip>{{ report.kind === 'PLAN' ? '계획 시간 수정' : '실제 배포 시간 수정' }}</q-tooltip>
          </button>
        </p>
        <p v-else-if="draft && part.targets" class="label">○ (대상) {{ targets }}</p>
        <p v-else-if="draft && part.parts" :class="part.type">
          <DeploymentReportInline :parts="part.parts" :draft="draft" compact />
        </p>
        <p v-else-if="part.text" :class="part.type">{{ part.text }}</p>
      </template>
    </section>
  </article>
</template>

<script setup lang="ts">
import { computed } from 'vue';
import type { Report, ReportBlock } from 'src/services/srDeployments';
import DeploymentReportInline from './DeploymentReportInline.vue';
import DeploymentReportMarkdown from './DeploymentReportMarkdown.vue';
import { allowsReportImages, type ReportDraft } from './deploymentReportFields';

const props = defineProps<{ report: Report; draft?: ReportDraft | undefined; editSchedule?: boolean }>();
const emit = defineEmits<{ schedule: [] }>();
const targets = computed(() => {
  const names = props.report.systems?.map(({ scope }) => {
    const key = 'service' + scope;
    return props.draft?.notes[key]?.trim() || props.draft?.fields[key]?.original || '시스템 미지정';
  });
  return [...new Set(names)].join(', ');
});

function span(table: Extract<ReportBlock, { type: 'table' }>, row: number, col: number) {
  const merge = table.merges.find(
    ([r, c, height, width]) => row >= r && row < r + height && col >= c && col < c + width,
  );
  if (!merge) return {};
  if (merge[0] === row && merge[1] === col) return { rowspan: merge[2], colspan: merge[3] };
  return null;
}
function proseColumn(style: string, col: number, length: number) {
  if (style === 'scores') return col === length - 2;
  if (style === 'services') return col === 3;
  return style === 'comparison' || (col === 1 && (style === 'tasks' || !style));
}
</script>

<style scoped lang="scss">
.deployment-sheet {
  font-family: '함초롬바탕', 'Batang', 'AppleMyungjo', 'NanumMyeongjo', serif;
  color: #14181d;
  line-height: 1.55;
  letter-spacing: -0.015em;
  font-size: 16px;
  overflow-wrap: anywhere;
  word-break: keep-all;
}
.paper {
  margin: 0 auto;
  padding: 48px 6.5%;
  background: white;
  border: 1px solid #dce1e8;
  box-shadow: 0 2px 5px #09285808;
}
.paper + .paper {
  margin-top: 20px;
}
h2,
h3,
p {
  margin: 0;
  white-space: pre-line;
  font-family: inherit;
  line-height: inherit;
  letter-spacing: inherit;
}
h2,
.attachment {
  color: #0d1932;
  text-align: center;
  font-family: 'Malgun Gothic', 'Apple SD Gothic Neo', sans-serif;
  font-size: 25px;
  font-weight: 750;
  letter-spacing: -0.045em;
  padding: 6px 10px;
  line-height: 1.35;
  background: linear-gradient(#c9eeff, #f9fdff 50%, #c9eeff);
  border-block: 3px solid #124ea4;
}
.byline {
  text-align: right;
  font-size: 0.9em;
  margin-top: 5px;
}
.schedule-edit {
  background: transparent;
  font: inherit;
  text-align: left;
  color: inherit;
  padding: 0;
  border: 0;
  cursor: pointer;
  .q-icon { color: var(--bo-muted); margin-left: 4px; }
  &:hover, &:focus-visible { color: var(--q-primary); }
}
.heading,
.label,
.attachment {
  break-after: avoid;
}
.heading {
  margin: 16px 0 8px;
  font-size: 1.16em;
  font-weight: 700;
}
.heading:first-child {
  margin-top: 0;
}
.attachment {
  font-size: 1.2em;
  text-align: left;
  padding: 7px 14px;
  background: #edf3fa;
  border-width: 2px;
}
.label {
  margin: 14px 0 7px 1em;
  font-weight: 700;
}
.purpose {
  margin: 4px 0 4px 2em;
}
.note,
.stamp {
  font-size: 0.84em;
  margin-top: 8px;
}
.stamp {
  text-align: right;
  border-top: 1px solid #bcc4d1;
  margin-top: 20px;
  padding-top: 7px;
  color: #444b5b;
}
.grid-wrap {
  margin-top: 10px;
}
table {
  width: 100%;
  table-layout: fixed;
  border-collapse: collapse;
  font-size: 0.85em;
  line-height: 1.45;
}
tr {
  break-inside: avoid;
}
th,
td {
  padding: 7px 8px;
  text-align: center;
  border: 1px solid #32363b;
  vertical-align: middle;
  white-space: pre-line;
}
th {
  background: #d5d7d9;
  font-weight: 700;
  padding-block: 4px;
}
td.prose {
  text-align: left;
}
.report-section:has(.report-prefix) {
  display: grid;
  grid-template-columns: auto minmax(0, 1fr);
}
.report-suffix {
  display: block;
  grid-column: 1 / -1;
  white-space: pre-line;
  margin-top: 0.25em;
}
.report-prefix {
  white-space: pre;
}
.services td,
.roles td,
.tasks td {
  padding-block: 14px;
}
.sign td {
  height: 35px;
}
.comparison tr:first-child {
  break-after: avoid;
}
.comparison td {
  height: 68px;
}
.comparison img {
  display: block;
  margin: 6px auto 0;
  max-width: 100%;
  max-height: 92mm;
}
.scores td {
  padding-block: 5px;
}
@media screen and (max-width: 760px) {
  .paper {
    padding: 18px 14px;
  }
  .deployment-sheet {
    font-size: 14px;
  }
  h2,
  .attachment {
    font-size: 17px;
  }
  .label,
  .purpose {
    margin-left: 0;
  }
  .grid-wrap {
    overflow-x: auto;
  }
  table {
    min-width: 490px;
    font-size: 13px;
  }
  table.comparison {
    min-width: 0;
  }
}
@media print {
  .deployment-sheet {
    print-color-adjust: exact;
    font-size: 12pt;
    line-height: 1.45;
    color: #000;
  }
  .paper {
    border: none;
    padding: 0;
    box-shadow: none;
  }
  .paper + .paper {
    margin: 0;
    break-before: page;
  }
  .deployment-sheet[data-kind='RESULT'] {
    page: deployment-result;
    .paper {
      // Repeat the inset even when a long service table spans several printed pages.
      padding: 20mm 15mm;
      box-decoration-break: clone;
    }
    .comparison {
      break-inside: avoid;
    }
    .stamp {
      display: none;
    }
  }
  h2 {
    font-size: 20pt;
  }
  td,
  th {
    font-size: 10pt;
    padding: 4pt 5pt;
  }
  .scores td,
  .scores th {
    padding: 3pt 4pt;
    font-size: 9pt;
  }
  .services td,
  .roles td,
  .tasks td {
    padding-block: 10pt;
  }
  .sign td {
    height: 23pt;
  }
}
</style>

<style>
.deployment-print {
  display: none;
}
@media print {
  @page {
    size: A4;
    margin: 20mm 15mm;
  }
  /* Leave no page margin for the browser's title and URL on result reports. */
  @page deployment-result {
    margin: 0;
  }
  body:has(> .deployment-print) {
    overflow: visible !important;
    height: auto !important;
    background: white !important;
  }
  body:has(> .deployment-print) > :not(.deployment-print) {
    display: none !important;
  }
  .deployment-print {
    display: block;
  }
}
</style>
