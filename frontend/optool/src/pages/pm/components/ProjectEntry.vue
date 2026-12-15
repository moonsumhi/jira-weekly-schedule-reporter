<template>
  <article class="project-entry" :class="{ accessible: project.hasAccess, grid }"
    @click="project.hasAccess && emit('open', project)">
    <div class="project-tools">
      <q-icon v-if="project.isFavorite && !searching" class="drag-handle" name="drag_indicator" size="18px" @click.stop />
      <q-btn v-if="project.hasAccess" flat dense round size="sm" :class="{ starred: project.isFavorite }"
        :icon="project.isFavorite ? 'star' : 'star_border'" :aria-pressed="project.isFavorite"
        :aria-label="project.name + ' 즐겨찾기'" @click.stop="emit('favorite', project)">
        <q-tooltip>{{ project.isFavorite ? '즐겨찾기 해제' : '즐겨찾기' }}</q-tooltip>
      </q-btn>
      <q-icon v-else name="lock_outline" size="16px" aria-label="접근 권한 없음" />
    </div>
    <span class="project-key ellipsis" :title="project.key">{{ project.key }}</span>
    <div class="project-details">
      <div class="project-name">
        <button v-if="project.hasAccess" type="button" @click.stop="emit('open', project)">{{ project.name }}</button>
        <span v-else>{{ project.name }}</span>
        <q-badge v-if="project.isSrDefault" color="green-6" label="SR 기본" />
        <q-badge v-if="project.pendingAccessRequestCount" color="red-6" :label="'접근 신청 ' + project.pendingAccessRequestCount + '건'" />
      </div>
      <p v-if="!project.hasAccess">접근 권한 없음</p>
      <p v-else-if="project.description" class="ellipsis" :title="project.description">{{ project.description }}</p>
    </div>
    <div class="project-actions">
      <template v-if="project.hasAccess">
        <q-btn flat dense icon="view_kanban" label="보드" @click.stop="emit('board', project)" />
        <q-btn flat dense icon="format_list_bulleted" label="백로그" @click.stop="emit('backlog', project)" />
      </template>
      <q-btn v-else flat dense color="primary" :label="pending ? '승인 대기 중' : '권한 신청하기'"
        :disable="pending || requesting" :loading="requesting" @click.stop="emit('request', project)" />
    </div>
  </article>
</template>

<script setup lang="ts">
import { computed } from 'vue'
import type { Project } from 'src/services/pm/project'

const props = defineProps<{ project: Project; searching: boolean; grid: boolean; requesting: boolean }>()
const emit = defineEmits<{
  open: [Project]; board: [Project]; backlog: [Project]; favorite: [Project]; request: [Project]
}>()
const pending = computed(() => props.project.accessRequestStatus === 'PENDING')
</script>

<style scoped>
.project-entry {
  display: grid;
  grid-template-columns: 48px 84px minmax(0, 1fr) auto;
  gap: 14px;
  align-items: center;
  padding: 12px 16px;
  color: var(--bo-secondary);
  min-height: 70px;
}
.project-entry + .project-entry { border-top: 1px solid var(--bo-border); }
.accessible { cursor: pointer; }
.accessible:hover { background: var(--bo-surface-subtle); }
.project-tools, .project-name, .project-actions { display: flex; align-items: center; justify-content: flex-end; }
.project-tools { color: var(--bo-muted); }
.project-tools > .q-icon:only-child { margin: 0 6px; }
.drag-handle { cursor: grab; }
.starred { color: #ac6700; }
body.body--dark .starred { color: #ffd17a; }
.project-key { color: var(--bo-accent-ink); font-size: 13px; font-weight: 650; }
.project-name { justify-content: flex-start; flex-wrap: wrap; gap: 6px; font-size: 15px; font-weight: 650; color: var(--bo-text); overflow-wrap: anywhere; }
.project-name button { padding: 0; border: 0; color: inherit; background: none; font: inherit; cursor: pointer; text-align: left; }
.project-name button:hover { text-decoration: underline; text-underline-offset: 3px; }
.project-details p { color: var(--bo-muted); font-size: 13px; margin: 2px 0 0; }
.project-actions { gap: 6px; }
.grid {
  grid-template-columns: minmax(0, 1fr) auto;
  gap: 6px;
  padding: 14px 16px;
  border: 1px solid var(--bo-border);
  border-radius: var(--bo-radius);
  background: var(--bo-surface);
}
.grid .project-details { grid-column: 1 / -1; min-width: 0; }
.grid .project-actions { grid-column: 1 / -1; align-self: end; margin-top: 6px; }
.grid .project-tools { grid-column: 2; grid-row: 1; }
@media (max-width: 720px) {
  .project-entry { grid-template-columns: minmax(0, 1fr) auto; gap: 6px; padding: 12px 14px; }
  .project-details, .project-actions { grid-column: 1 / -1; min-width: 0; }
  .project-tools { grid-column: 2; grid-row: 1; }
  .project-actions .q-btn { min-height: 36px; }
}
</style>
