<script setup lang="ts">
import LoadFailure from '@/components/shared/LoadFailure.vue'
import { useRefreshFeedback } from '@/composables/useStudioFeedback'
import EmptyState from '@/components/shared/EmptyState.vue'
import { useIntersectionObserver } from '@vueuse/core'
import { ref, computed } from 'vue'
import { useRouter } from 'vue-router'
import { ElInput, ElSelect, ElOption, ElPagination, ElCheckbox } from 'element-plus'
import { IconFolderPlus, IconSearch, IconPinFilled } from '@tabler/icons-vue'
import { useProjects } from '@/composables/useProjects'
import { projectStatusLabels } from '@/utils/projects'
import ProjectCard from '@/components/projects/ProjectCard.vue'
import CreateProjectDialog from '@/components/projects/CreateProjectDialog.vue'
import SidebarProjectActions from '@/components/projects/SidebarProjectActions.vue'
import Button from '@/components/ui/Button.vue'
const props = defineProps<{ home?: boolean }>()
const { loadMore, hasMore, appendError, rows, loading, error, total, page, search, status, hidden, pinned, collectionId, load, applyFilters, canCreate } =
  useProjects(props.home)
const more = ref<HTMLElement>()
useIntersectionObserver(more, ([entry]) => {
  if (entry?.isIntersecting && entry.target === more.value && !appendError.value) void loadMore()
}, { rootMargin: '0px 0px 240px 0px' })
useRefreshFeedback(error, () => rows.value.length > 0)
const open = ref(false),
  router = useRouter()
const hasFilters = computed(() => Boolean(search.value || status.value || hidden.value || pinned.value || collectionId.value))
function created(id: string) {
  void router.push({ name: 'project-detail', params: { id }, query: props.home ? { tab: 'creation' } : {} })
}
</script>
<template>
  <section :class="home ? 'projects-section' : 'projects-page'">
    <div class="project-page-heading">
      <div>
        <component :is="home ? 'h2' : 'h1'">我参与的项目 <small v-if="total" class="project-count">{{ total }}</small></component>
        <p v-if="!home" class="muted">组织你的故事、素材与团队。</p>
      </div>
      <Button v-if="canCreate" @click="open = true"><IconFolderPlus :size="18" />新建项目</Button>
    </div>
    <div class="project-toolbar">
      <ElCheckbox v-model="hidden" @change="applyFilters()">查看已隐藏</ElCheckbox>
      <ElCheckbox v-model="pinned" @change="applyFilters()">仅置顶</ElCheckbox>
      <div class="project-filter">
        <span class="project-filter-label">项目状态</span
        ><ElSelect
          v-model="status"
          placeholder="全部项目"
          aria-label="项目状态"
          @change="applyFilters()"
          ><ElOption label="全部项目" value="" /><ElOption
            v-for="(label, value) in projectStatusLabels"
            :key="value"
            :label="label"
            :value="value"
        /></ElSelect>
      </div>
      <div class="project-search">
        <ElInput
          v-model="search"
          placeholder="搜索项目名称"
          maxlength="200"
          clearable
          aria-label="搜索项目名称"
          @keyup.enter="applyFilters()"
          @clear="applyFilters()"
          ><template #prefix><IconSearch :size="16" /></template></ElInput
        ><Button variant="ghost" @click="applyFilters()">搜索</Button>
      </div>
    </div>
    <LoadFailure v-if="error && !rows.length" title="项目加载失败" :message="error" @retry="load" />
    <div v-else-if="loading && !rows.length" class="project-loading" role="status">正在加载项目…</div>
    <template v-else
      ><div class="project-grid">
        <div v-for="project in rows" :key="project.id" class="project-with-preferences">
          <ProjectCard :project="project" />
          <IconPinFilled v-if="project.preference?.isPinned" class="project-pin" :size="16" aria-label="已置顶" />
          <SidebarProjectActions v-if="hidden" :project="project" restore-only />
        </div>
      </div>
      <EmptyState v-if="!rows.length">
        <h2>{{ hasFilters ? '没有匹配的项目' : '暂无可显示的项目' }}</h2>
        <p>
          {{
            hasFilters
              ? '试试其他关键词、状态或个人导航筛选。'
              : canCreate
                ? '新建一个项目，或勾选“查看已隐藏”找回隐藏的项目。'
                : '可勾选“查看已隐藏”找回项目，或联系负责人添加成员权限。'
          }}
        </p>
      </EmptyState>
      <div v-if="home && rows.length" class="project-more">
        <div v-if="appendError || error" role="alert">
          {{ appendError || error }}
          <Button variant="ghost" @click="appendError ? loadMore() : load()">重试</Button>
        </div>
        <span v-else-if="loading" role="status">正在加载项目…</span>
        <div v-else-if="hasMore" ref="more" :key="page">
          <Button variant="ghost" @click="loadMore()">加载更多项目</Button>
        </div>
      </div>
      <ElPagination
        v-else-if="!home && total > 20"
        :current-page="page"
        :page-size="20"
        :total="total"
        layout="prev, pager, next, total"
        @current-change="applyFilters" /></template
    ><CreateProjectDialog v-model="open" @created="created" />
  </section>
</template>
<style scoped>
.projects-section .project-page-heading { align-items:center; margin-bottom:16px; flex-wrap:wrap; gap:10px; }
.project-page-heading h2 { font-size:16px; margin:0; }
.project-count { margin-left:6px; color:var(--muted-foreground); font-size:13px; font-weight:500; }
.project-pin { position:absolute; top:14px; left:14px; pointer-events:none; color:var(--foreground); }
.project-more { text-align:center; margin-top:20px; font-size:13px; color:var(--muted-foreground); }
@media (max-width:760px) {
  .project-search { flex:1 0 100%; max-width:none; }
}
.project-with-preferences { position:relative; min-width: 0; display: flex; flex-direction: column; gap: 8px; }
.project-with-preferences > .project-card { flex: 1; }
</style>
