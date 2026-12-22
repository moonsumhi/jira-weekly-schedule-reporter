<template>
  <div v-if="entryId && links.length" class="q-px-md q-py-sm">
    <div class="text-caption text-weight-bold">연결된 배포 회차</div>
    <div v-for="l in links" :key="l.id || l.scheduled" class="q-my-xs">
      <router-link
        v-if="l.id"
        :to="{ path: deploymentPath + '/' + l.id, query: { tab: 'items' } }"
        class="text-primary text-weight-medium"
        @click="emit('navigate')"
        >{{ roundName(l.id) }}</router-link
      >
      <span> · {{ l.numbers?.join(', ') }}</span>
    </div>
  </div>
  <q-item v-else-if="srId && links.length" class="deployment-schedule">
    <slot />
    <q-item-section top>
      <div v-for="l in links" :key="l.id || l.scheduled" class="deployment-round">
        <div v-if="!l.removed">{{ displayTime(l.scheduled) }}</div>
        <router-link
          v-if="l.id"
          class="deployment-link"
          :to="{ path: deploymentPath + '/' + l.id, query: { tab: 'items' } }"
          @click="emit('navigate')"
        >
          {{ roundName(l.id) }}
          <span v-if="l.phase" class="deployment-meta">· {{ l.removed ? '연결 해제' : stages[l.phase] }}</span>
          <q-icon name="chevron_right" size="16px" />
        </router-link>
        <router-link v-if="l.to" class="deployment-link" :to="deploymentPath + '/' + l.to">
          <q-icon name="arrow_forward" size="14px" />
          {{ roundName(l.to) }}
        </router-link>
        <div v-if="l.reports?.length" class="deployment-reports">
          <router-link
            v-for="r in l.reports"
            :key="r.kind + r.edition"
            class="deployment-link"
            :to="{ path: deploymentPath + '/' + l.id, query: { tab: r.kind, edition: r.edition } }"
          >
            <q-icon name="description" size="14px" />
            {{ labels[r.kind] }}
            <span class="deployment-meta">{{ r.edition }}판{{ r.final ? '' : ' 초안' }}</span>
          </router-link>
        </div>
      </div>
    </q-item-section>
  </q-item>
</template>
<script setup lang="ts">
import { ref, watch } from 'vue';
import { useAuthStore } from 'src/stores/auth';
import { api } from 'src/boot/axios';
import {
  deploymentPath,
  displayTime,
  labels,
  roundName,
  srDeploymentApi,
  stages,
  type Edition,
  type Round,
} from 'src/services/srDeployments';
const props = defineProps<{ srId?: string; entryId?: string }>();
const emit = defineEmits<{ navigate: [] }>();
const auth = useAuthStore();
type Link = {
  id?: string;
  phase?: Round['phase'];
  scheduled?: string;
  removed?: boolean;
  to?: string;
  reports?: Edition[];
  numbers?: string[];
};
const links = ref<Link[]>([]);
watch(
  () => [props.srId, props.entryId, auth.me],
  async (_, __, onCleanup) => {
    let stale = false;
    onCleanup(() => {
      stale = true;
    });
    links.value = [];
    const me = auth.me,
      permissions = me?.permissions || [];
    if (
      !me ||
      (!me.isAdmin &&
        (!permissions.includes('sr') ||
          (props.entryId &&
            !(
              permissions.includes('job') &&
              permissions.some((p) => p === 'sr_operator' || p === 'sr_manager')
            ))))
    )
      return;
    if (!props.srId && !props.entryId) return;
    const path = props.entryId ? '/documents/' + props.entryId : '/sr/' + props.srId;
    try {
      const { data } = await api.get<Link[]>(srDeploymentApi + path);
      if (!stale) links.value = data;
    } catch {
      /* Optional links do not block viewing the original document. */
    }
  },
  { immediate: true },
);
</script>
<style scoped>
.deployment-schedule {
  padding-block: 5px;
}
.deployment-round + .deployment-round {
  border-top: 1px solid var(--bo-border);
  margin-top: 8px;
  padding-top: 8px;
}
.deployment-reports {
  display: flex;
  flex-wrap: wrap;
  column-gap: 12px;
}
.deployment-link {
  display: inline-flex;
  align-items: center;
  gap: 4px;
  min-height: 26px;
  margin-inline: -4px;
  padding-inline: 4px;
  border-radius: 4px;
  font-size: 13px;
  font-weight: 500;
  color: var(--bo-accent-ink);
  text-decoration: none;
}
.deployment-link:hover,
.deployment-link:focus-visible {
  background-color: var(--bo-accent-soft);
}
.deployment-link:focus-visible {
  outline-offset: 0;
}
.deployment-meta {
  font-size: 12px;
  font-weight: 400;
  color: var(--bo-muted);
}
@media (pointer: coarse) {
  .deployment-link {
    min-height: 40px;
  }
}
</style>
