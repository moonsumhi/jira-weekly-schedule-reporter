<template>
  <q-page class="bo-page q-pa-md drive-page" :class="{ night: $q.dark.isActive }">
    <div class="drive-layout">
      <aside class="drive-sidebar">
        <div class="drive-brand"><q-icon name="folder_special" size="31px" color="primary" />협업관리</div>
        <q-btn class="drive-create-btn" unelevated no-caps icon="add" label="신규" :disable="filter === 'trash' || !canCreateInCurrentFolder">
          <q-menu>
            <DriveNewMenu :create-kinds="createKinds" @folder="openCreateFolder" @create="create" @files="openFileImport" @folders="openFolderImport" />
          </q-menu>
        </q-btn>

        <q-list class="drive-sidebar-nav" padding>
          <template v-for="nav in navigation" :key="nav.value">
          <q-item clickable :active="filter === nav.value" active-class="drive-sidebar-nav__active" @click="setDriveFilter(nav.value)">
            <q-item-section v-if="nav.value === 'personal' || nav.value === 'shared'" side class="tree-chevron">
              <q-btn dense round flat size="sm" :icon="expanded.includes(nav.value) ? 'arrow_drop_down' : 'arrow_right'"
                :aria-label="nav.label + ' 폴더 트리'" :aria-expanded="expanded.includes(nav.value)" @click.stop="toggleTree(nav.value)" />
            </q-item-section>
            <q-item-section avatar><q-icon :name="nav.icon" /></q-item-section>
            <q-item-section>{{ nav.label }}</q-item-section>
            <q-item-section v-if="nav.value === 'trash' && trashEntries.length" side><q-badge rounded color="grey-7">{{ trashEntries.length }}</q-badge></q-item-section>
          </q-item>
          <div v-if="(nav.value === 'personal' || nav.value === 'shared') && expanded.includes(nav.value)" class="folder-tree">
            <div v-for="node in folderTrees[nav.value]" :key="node.folder.id" class="tree-node" :class="{here: currentFolderId === node.folder.id}" :style="{paddingLeft: (12 + Math.min(node.depth,5)*12) + 'px'}">
              <q-btn v-if="node.hasChildren" dense flat round size="sm" :aria-label="node.folder.title + ' 하위 폴더'" :aria-expanded="expanded.includes(node.folder.id)"
                :icon="expanded.includes(node.folder.id) ? 'arrow_drop_down' : 'arrow_right'" @click="toggleTree(node.folder.id)" />
              <span v-else style="width:24px;flex:none" />
              <button class="ellipsis" :title="node.folder.title" @click="openTreeFolder(node.folder)"><q-icon name="folder" size="17px" /> {{ node.folder.title }}</button>
            </div>
            <div v-if="!folderTrees[nav.value].length" class="meta q-pl-lg q-py-sm">폴더가 없습니다.</div>
          </div>
          </template>
        </q-list>

        <q-separator />
        <div class="drive-sharing-note text-caption text-grey-7">
          공유 문서는 모든 사용자가 볼 수 있습니다. 함께 수정할 사람으로 지정된 사용자에게 편집 권한이 주어집니다.
        </div>
      </aside>

      <main class="drive-content">
        <div class="drive-toolbar">
          <q-input :model-value="search" @update:model-value="search = String($event ?? '')" borderless clearable
            :placeholder="filter === 'trash' ? '휴지통 검색' : '드라이브에서 검색'" class="drive-search">
            <template #prepend><q-icon name="search" /></template>
            <template v-if="filter !== 'trash'" #append>
              <q-btn flat round dense icon="tune" aria-label="상세 검색" @click.stop="advanced = !advanced" :aria-expanded="advanced">
                <q-tooltip>상세 검색</q-tooltip>
              </q-btn>
            </template>
          </q-input>
        </div>
        <section class="drive-surface" @contextmenu.self="blankContext">
        <div class="drive-path">
          <div class="row items-center drive-breadcrumbs">
          <template v-if="filter === 'trash'">휴지통</template>
          <template v-else-if="search.trim() || nameFilter.trim()">
            <q-btn flat dense no-caps icon="arrow_back" label="검색 결과" @click="search = ''; nameFilter = ''" />
            <span class="text-caption">{{ filteredItemCount }}개</span>
          </template>
          <template v-else>
            <q-btn v-if="currentFolderId" flat round dense icon="arrow_upward" aria-label="상위 폴더" @click="navigateToFolder(currentFolder?.parentId ?? null)" />
            <button class="path-link" @click="navigateToFolder(null)">{{ navigation.find(n => n.value === filter)?.label }}</button>
            <template v-for="folder in folderTrail" :key="folder.id">
              <q-icon name="chevron_right" size="20px" />
              <button class="path-link ellipsis" @click="navigateToFolder(folder.id)">{{ folder.title }}</button>
            </template>
          </template>
          </div>
          <div v-if="filter !== 'trash'" class="view-switch">
            <q-btn v-for="v in viewOptions" :key="v.value" flat dense :icon="v.icon" :aria-label="v.label" :aria-pressed="viewMode === v.value"
              @click="viewMode = v.value"><q-tooltip>{{ v.label }}</q-tooltip></q-btn>
          </div>
        </div>
        <div v-if="filter !== 'trash' && activeEntry" class="drive-actions">
          <q-btn flat dense round icon="close" aria-label="선택 해제" @click="activeId = ''" />
          <span class="ellipsis">1개 선택됨</span>
          <q-btn flat dense round icon="open_in_new" aria-label="열기" @click="enterEntry(activeEntry)"><q-tooltip>열기</q-tooltip></q-btn>
          <template v-if="activeEntry.type === 'document'">
            <q-btn flat dense round icon="link" aria-label="링크 복사" @click="copyDocumentLink(activeEntry.item)"><q-tooltip>링크 복사</q-tooltip></q-btn>
            <q-btn flat dense round icon="history" aria-label="파일 이력" @click="openDocumentHistory(activeEntry.item)"><q-tooltip>파일 이력</q-tooltip></q-btn>
            <q-btn v-if="activeEntry.item.ownerId === String(auth.me?.id)" flat dense round icon="drive_file_move" aria-label="이동" @click="openMoveDialog(activeEntry.item)"><q-tooltip>이동</q-tooltip></q-btn>
            <q-btn v-if="activeEntry.item.ownerId === String(auth.me?.id) || auth.me?.isAdmin" flat dense round icon="delete_outline" aria-label="휴지통으로 이동" @click="moveDocumentToTrash(activeEntry.item)"><q-tooltip>휴지통으로 이동</q-tooltip></q-btn>
          </template>
          <template v-else-if="canManageFolder(activeEntry.item)">
            <q-btn flat dense round icon="drive_file_rename_outline" aria-label="이름 변경" @click="openRenameFolder(activeEntry.item)"><q-tooltip>이름 변경</q-tooltip></q-btn>
            <q-btn flat dense round icon="drive_file_move" aria-label="이동" @click="openMoveFolderDialog(activeEntry.item)"><q-tooltip>이동</q-tooltip></q-btn>
            <q-btn flat dense round icon="delete_outline" aria-label="휴지통으로 이동" @click="moveFolderToTrash(activeEntry.item)"><q-tooltip>휴지통으로 이동</q-tooltip></q-btn>
          </template>
        </div>
        <div v-else-if="filter !== 'trash'" class="drive-filters">
          <q-select v-model="kindFilter" dense outlined emit-value map-options :options="kindFilterOptions" aria-label="유형" :display-value="kindFilter === 'all' ? '유형' : undefined" />
          <q-select v-model="ownerFilter" dense outlined emit-value map-options :options="owners" aria-label="소유자" />
          <q-select v-model="ageFilter" dense outlined emit-value map-options :options="periods" aria-label="수정한 날짜" />
          <q-btn v-if="kindFilter !== 'all' || ownerFilter || ageFilter || nameFilter" flat no-caps color="primary" label="필터 초기화" @click="resetFilters" />
          <q-space />
          <q-btn v-if="viewMode === 'grid'" flat no-caps :label="sortLabel" :icon-right="ascending ? 'arrow_upward' : 'arrow_downward'">
            <q-menu><q-list><q-item v-for="field in sortFields" :key="field.key" clickable v-close-popup @click="sortBy(field.key)"><q-item-section>{{ field.label }}</q-item-section></q-item></q-list></q-menu>
          </q-btn>
        </div>
        <div v-if="advanced && filter !== 'trash'" class="advanced-search">
          <q-input v-model="nameFilter" outlined dense label="파일 또는 폴더 이름" @keyup.enter="advanced = false" />
          <q-input v-model="search" outlined dense label="제목·내용·태그 포함 단어" @keyup.enter="advanced = false" />
          <q-btn flat color="primary" label="초기화" @click="resetFilters(); search = ''" />
          <q-btn unelevated rounded color="primary" label="완료" @click="advanced = false" />
        </div>
        <q-card flat class="drive-file-browser" @click="activeId = ''">
          <q-menu v-if="filter !== 'trash' && canCreateInCurrentFolder" ref="blankMenu" no-parent-event touch-position>
            <DriveNewMenu :create-kinds="createKinds" @folder="openCreateFolder" @create="create" @files="openFileImport" @folders="openFolderImport" />
          </q-menu>
          <q-list v-if="filter === 'trash'" separator>
            <q-item v-if="trashLoading"><q-item-section><q-spinner size="24px" /></q-item-section></q-item>
            <q-item v-else-if="!pagedTrashEntries.length"><q-item-section class="text-grey-6 q-py-md">휴지통이 비어 있습니다.</q-item-section></q-item>
            <q-item v-for="entry in pagedTrashEntries" :key="`${entry.type}-${entry.item.id}`">
              <q-item-section avatar>
                <q-icon :name="entry.type === 'folder' ? 'folder' : iconFor(entry.item.kind)" color="grey-7" />
              </q-item-section>
              <q-item-section>
                <q-item-label class="text-weight-medium">{{ entry.item.title }}</q-item-label>
                <q-item-label caption>
                  {{ entry.type === 'folder' ? '폴더' : kindLabel(entry.item.kind) }} · {{ entry.item.ownerName }}
                  <template v-if="entry.item.deletedAt"> · 삭제 {{ formatDate(entry.item.deletedAt) }}</template>
                  <template v-if="entry.item.deletedBy"> · 처리자 {{ entry.item.deletedBy }}</template>
                </q-item-label>
              </q-item-section>
              <q-item-section side>
                <div class="row items-center no-wrap q-gutter-xs">
                  <q-btn v-if="entry.type === 'document'" flat round dense color="grey-7" icon="history"
                    aria-label="파일 이력 보기" @click="openDocumentHistory(entry.item)">
                    <q-tooltip>파일 이력</q-tooltip>
                  </q-btn>
                  <q-btn flat dense color="primary" icon="restore" label="복원"
                    :loading="restoreLoadingId === `${entry.type}-${entry.item.id}`" @click="restoreTrashEntry(entry)" />
                  <q-btn flat round dense color="negative" icon="delete_forever" aria-label="영구 삭제"
                    :loading="permanentDeleteLoadingId === `${entry.type}-${entry.item.id}`" @click="confirmPermanentDelete(entry)">
                    <q-tooltip>영구 삭제</q-tooltip>
                  </q-btn>
                </div>
              </q-item-section>
            </q-item>
          </q-list>

          <div v-else :class="['entries', { tiles: viewMode === 'grid' }]" @contextmenu="blankContext" @click.self="activeId = ''" @keydown.esc="activeId = ''">
            <div v-if="viewMode === 'list'" class="entry headings" @contextmenu.stop>
              <button v-for="field in sortFields" :key="field.key" :class="field.key" @click="sortBy(field.key)">
                {{ field.label }} <q-icon v-if="sortKey === field.key" :name="ascending ? 'arrow_upward' : 'arrow_downward'" />
              </button>
            </div>
            <div v-if="loading" class="drive-grid-empty"><q-spinner size="24px" /></div>
            <div v-else-if="!filteredItemCount" class="drive-grid-empty">
              <q-icon name="folder_open" size="50px" />
              {{ search || nameFilter || kindFilter !== 'all' || ageFilter || ownerFilter ? '검색 조건에 맞는 항목이 없습니다.' : '표시할 항목이 없습니다.' }}
            </div>
            <div v-for="entry in pageEntries" :key="entry.item.id" class="entry file-row" tabindex="0"
              :class="{ picked: activeId === entry.item.id }" :aria-label="entry.item.title"
              @click.stop="activeId = entry.item.id; $q.platform.is.mobile && enterEntry(entry)"
              @dblclick.stop="!$q.platform.is.mobile && enterEntry(entry)"
              @keydown.enter.self.prevent="enterEntry(entry)" @keydown.space.self.prevent="activeId = entry.item.id"
              @contextmenu.stop="activeId = entry.item.id">
              <div class="entry-name">
                <q-icon size="23px" :name="entry.type === 'folder' ? 'folder' : iconFor(entry.item.kind)"
                  :class="entry.type === 'folder' ? 'folder-icon' : entry.item.kind" />
                <div class="col">
                  <div class="ellipsis" :title="entry.item.title">{{ entry.item.title }}
                    <q-icon v-if="entry.item.isShared" name="group" size="16px"><q-tooltip>공유</q-tooltip></q-icon>
                    <q-icon v-if="stars.includes(entry.item.id)" name="star" color="amber-8" />
                  </div>
                  <div v-if="entry.type === 'document'" class="compact-size meta">{{ formatFileSize(entry.item.fileSize) }}</div>
                  <template v-if="entry.type === 'document' && viewMode === 'list'">
                    <div v-if="entry.item.tags?.length || entry.item.parentId || (entry.item.kind === 'post' && entry.item.docType !== 'none')" class="ellipsis meta">
                      {{ entry.item.kind === 'post' && entry.item.docType !== 'none' ? documentTypeLabel(entry.item.docType) : '' }}
                      {{ parentTitle(entry.item) }} {{ entry.item.tags?.map(t => '#' + t).join(' ') }}
                    </div>
                    <div v-if="matchingExcerpt(entry.item)" class="ellipsis meta">{{ matchingExcerpt(entry.item) }}</div>
                  </template>
                </div>
              </div>
              <DriveThumbnail :key="entry.item.updatedAt" v-if="viewMode === 'grid' && entry.type === 'document'" :doc="entry.item"
                :text="searchableDocuments.get(entry.item.id)?.body || ''" />
              <div class="ownerName ellipsis"><span class="avatar">{{ entry.item.ownerName?.slice(0,1) }}</span>{{ entry.item.ownerName }}</div>
              <div class="updatedAt ellipsis" :title="formatDate(entry.item.updatedAt)">{{ shortDate(entry.item.updatedAt) }}</div>
              <div class="fileSize ellipsis">{{ entry.type === 'document' ? formatFileSize(entry.item.fileSize) : '—' }}</div>
              <DriveMenus :label="entry.type === 'folder' ? '폴더 메뉴' : '파일 메뉴'" @select="activeId = entry.item.id">
                <q-list dense class="q-pa-xs" style="min-width:210px">
                  <q-item clickable v-close-popup @click.stop="enterEntry(entry)"><q-item-section avatar><q-icon name="open_in_new" /></q-item-section><q-item-section>열기</q-item-section></q-item>
                  <q-item clickable v-close-popup @click.stop="toggleStar(entry.item.id)"><q-item-section avatar><q-icon name="star_outline" /></q-item-section><q-item-section>{{ stars.includes(entry.item.id) ? '중요 문서함에서 삭제' : '중요 문서함에 추가' }}</q-item-section></q-item>
                  <q-item v-if="entry.type === 'document'" clickable v-close-popup @click.stop="openDocumentHistory(entry.item)"><q-item-section avatar><q-icon name="history" /></q-item-section><q-item-section>파일 이력</q-item-section></q-item>
                </q-list>
                <DriveFolderActions v-if="entry.type === 'folder' && canManageFolder(entry.item)" @rename="openRenameFolder(entry.item)" @move="openMoveFolderDialog(entry.item)" @remove="moveFolderToTrash(entry.item)" />
                <DriveDocumentActions v-if="entry.type === 'document'" :can-move="entry.item.ownerId === String(auth.me?.id)" :can-remove="entry.item.ownerId === String(auth.me?.id) || !!auth.me?.isAdmin" :duplicating="duplicatingId === entry.item.id"
                  @duplicate="duplicateDocument(entry.item)" @copy-link="copyDocumentLink(entry.item)" @move="openMoveDialog(entry.item)" @remove="moveDocumentToTrash(entry.item)" />
              </DriveMenus>
            </div>
          </div>

          <div v-if="filteredItemCount" @contextmenu.stop class="drive-pagination row items-center justify-between q-pa-sm">
            <div class="text-caption text-grey-7">{{ pageStart }}–{{ pageEnd }} / {{ filteredItemCount }}개</div>
            <div class="row items-center q-gutter-sm">
              <q-select v-model="rowsPerPage" dense outlined emit-value map-options :options="rowsPerPageOptions" label="페이지당" style="min-width: 118px" />
              <q-pagination v-if="pageCount > 1" v-model="listPage" :max="pageCount" :max-pages="7" direction-links boundary-links />
            </div>
          </div>
        </q-card>
        </section>
      </main>
    </div>

    <q-dialog v-model="folderDialogOpen" persistent>
      <q-card style="width: min(520px, 94vw)">
        <q-card-section class="text-h6">{{ folderDialogMode === 'rename' ? '폴더 이름 변경' : '폴더 만들기' }}</q-card-section>
        <q-card-section class="q-gutter-md">
          <q-input v-model="folderTitle" outlined autofocus maxlength="200" label="폴더 이름 *" @keyup.enter="saveFolder" />
          <template v-if="folderDialogMode === 'create'">
            <q-toggle v-model="folderIsShared" label="공유 폴더" />
            <div v-if="folderIsShared" class="text-caption text-grey-7">모든 사용자가 볼 수 있습니다. 편집 권한은 문서별로 지정합니다.</div>
            <div v-if="currentFolderId" class="text-caption text-grey-7">상위 폴더: {{ currentFolder?.title }}</div>
          </template>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" :label="folderDialogMode === 'rename' ? '저장' : '만들기'" :loading="folderSaving" :disable="!folderTitle.trim()" @click="saveFolder" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="folderMoveDialogOpen" persistent>
      <q-card style="width: min(520px, 94vw)">
        <q-card-section class="text-h6">폴더 이동</q-card-section>
        <q-card-section class="q-gutter-sm">
          <div>{{ movingFolder?.title }}</div>
          <q-select v-model="folderMoveTargetId" outlined emit-value map-options :options="folderMoveOptions" label="이동할 상위 폴더" />
          <div class="text-caption text-grey-7">폴더 안의 문서와 하위 폴더도 함께 이동합니다.</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="이동" :loading="folderMoving" :disable="folderMoveTargetId === movingFolder?.parentId" @click="moveFolder" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="moveDialogOpen" persistent>
      <q-card style="width: min(520px, 94vw)">
        <q-card-section class="text-h6">문서 폴더 이동</q-card-section>
        <q-card-section>
          <div class="q-mb-md">{{ movingDocument?.title }}</div>
          <q-select v-model="moveTargetFolderId" outlined emit-value map-options :options="moveFolderOptions" label="이동할 폴더" />
          <div v-if="movingDocument?.isShared" class="text-caption text-grey-7 q-mt-sm">공유 문서는 누구나 볼 수 있는 공유 폴더로만 이동할 수 있습니다.</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="이동" :loading="moving" :disable="moveTargetFolderId === (movingDocument?.folderId ?? null)" @click="moveDocument" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="viewerOpen" maximized>
      <q-card v-if="selected" class="column no-wrap drive-editor" :class="{ 'drive-editor--dark': $q.dark.isActive }">
        <q-card-section class="row items-center q-gutter-sm">
          <q-icon :name="iconFor(selected.kind)" size="22px" color="primary" />
          <div class="text-h6">{{ selected.title }}</div>
          <q-space />
          <q-btn flat round icon="close" aria-label="닫기" @click="viewerOpen = false" />
        </q-card-section>
        <q-separator />
        <q-card-section class="row items-center q-gutter-sm text-caption text-grey-7">
          <span>파일 유형: {{ kindLabel(selected.kind) }}<template v-if="selected.kind === 'post'"> · 문서 분류: {{ documentTypeLabel(selected.docType) }}</template> · {{ selected.ownerName }} · {{ formatDate(selected.updatedAt) }}</span>
          <q-badge v-if="selected.kind === 'excel' && selected.lastSavedAt" color="grey-7"
            :label="`마지막 저장: ${selected.lastSavedBy || '사용자'} · ${formatDate(selected.lastSavedAt)}`" />
          <q-chip dense>{{ selected.isShared ? '공유' : '개인' }}</q-chip>
          <q-chip v-for="tag in selected.tags" :key="tag" dense>{{ tag }}</q-chip>
        </q-card-section>
        <q-card-section class="col drive-editor__body">
          <div v-if="selected.kind === 'post'" class="drive-post-view" v-html="safePostContent" />
          <DriveSpreadsheetEditor v-else-if="selected.kind === 'spreadsheet'" :document-id="selected.id" :editable="false" @changed="scheduleLoad" />
          <DriveExcelEditor v-else-if="selected.kind === 'excel'" :document-id="selected.id" :view-only="!canEdit" :auto-open="true" @closed="scheduleLoad" />
          <div v-else-if="selected.kind === 'archive'" class="q-pa-lg text-center">
            <q-icon name="folder_zip" size="64px" color="primary" />
            <div class="text-subtitle1 q-mt-md">{{ selected.fileName }}</div>
            <div class="text-caption text-grey-7">{{ formatFileSize(selected.fileSize) }}</div>
            <q-btn class="q-mt-lg" color="primary" icon="download" label="원본 다운로드" @click="downloadArchive(selected)" />
          </div>
          <VisualDocumentEditor v-else :model-value="selected.content" :kind="selected.kind" readonly />
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat color="grey-8" icon="history" label="파일 이력" @click="openDocumentHistory(selected)" />
          <q-btn v-if="isOwner || auth.me?.isAdmin" flat color="negative" icon="delete_outline" label="휴지통으로 이동"
            :loading="deleting" @click="remove" />
          <q-btn flat label="닫기" @click="viewerOpen = false" />
          <q-btn v-if="selected.kind === 'archive'" outline color="primary" icon="download" label="다운로드" @click="downloadArchive(selected)" />
          <q-btn v-if="canEdit" color="primary" icon="edit" :label="selected.kind === 'excel' ? '기본정보 수정' : '수정'" @click="editSelected" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <ExcelHistoryPreview v-if="historyDialogOpen && historyPreview?.excelGrid"
      :grid="historyPreview.excelGrid" :title="historyPreview.title" :version="historyPreview.versionNumber"
      :stamp="previewStamp" @close="historyPreview = null; historyPreviewVersionId = null" />
    <q-dialog v-model="historyDialogOpen" @hide="historyPreviewVersionId = null; historyPreview = null">
      <q-card class="drive-history-dialog" style="width: min(640px, 92vw); max-width: 92vw">
        <q-card-section class="row items-center q-gutter-sm">
          <q-icon name="history" color="primary" />
          <div>
            <div class="text-h6">파일 이력</div>
            <div class="text-caption text-grey-7">{{ historyDocumentTitle }}</div>
          </div>
          <q-space />
          <q-btn flat round dense icon="close" aria-label="닫기" @click="historyDialogOpen = false" />
        </q-card-section>
        <q-separator />
        <q-card-section class="q-pa-none">
          <q-list separator>
            <q-item v-if="historyLoading"><q-item-section><q-spinner size="24px" /></q-item-section></q-item>
            <q-item v-else-if="!documentHistory.length"><q-item-section class="text-grey-6 q-py-md">등록된 이력이 없습니다.</q-item-section></q-item>
            <template v-for="entry in documentHistory" :key="entry.id">
            <q-item>
              <q-item-section avatar><q-icon name="radio_button_checked" size="18px" color="primary" /></q-item-section>
              <q-item-section>
                <q-item-label class="text-weight-medium">{{ entry.action }}</q-item-label>
                <q-item-label caption>{{ entry.actorName || '알 수 없음' }} · {{ formatDate(entry.occurredAt) }}<template v-if="entry.snapshotVersion || entry.version"> · v{{ entry.snapshotVersion ?? entry.version }}</template></q-item-label>
                <q-item-label v-if="historyDetailsText(entry)" caption class="q-mt-xs">{{ historyDetailsText(entry) }}</q-item-label>
              </q-item-section>
              <q-item-section side v-if="entry.versionId">
                <div class="row no-wrap items-center q-gutter-xs">
                    <q-badge v-if="entry.matchesCurrent" color="grey-7" label="현재 내용과 같음" />
                  <q-btn flat dense :color="$q.dark.isActive ? 'teal-3' : 'teal-8'" :icon="historyIsExcel ? 'open_in_full' : historyPreviewVersionId === entry.versionId ? 'visibility_off' : 'visibility'"
                    :label="historyIsExcel ? '크게 보기' : historyPreviewVersionId === entry.versionId ? '내용 닫기' : '내용 보기'"
                    :loading="historyPreviewLoadingId === entry.versionId" @click="toggleHistoryPreview(entry)" />
                  <q-btn v-if="historyCanAdopt" outline dense color="primary" icon="restore" label="이 버전 채택"
                    :disable="entry.matchesCurrent === true || historyPreviewFor(entry)?.matchesCurrent === true"
                    :loading="adoptingVersionId === entry.versionId" @click="confirmAdoptVersion(entry)" />
                </div>
              </q-item-section>
            </q-item>
            <q-card v-if="historyPreviewFor(entry) && !historyPreview?.excelGrid" flat bordered class="q-mx-md q-mb-md">
              <q-card-section class="q-py-sm">
                <div class="row items-center q-gutter-sm q-mb-sm">
                  <div class="text-subtitle2">v{{ historyPreviewFor(entry)?.versionNumber }} 내용</div>
                  <q-badge v-if="historyPreviewFor(entry)?.matchesCurrent" color="grey-7" label="현재 내용과 같음" />
                </div>
                <div class="text-caption text-grey-7 q-mb-xs">
                  {{ kindLabel(historyPreviewFor(entry)?.kind || 'post') }}<template v-if="historyPreviewFor(entry)?.fileName"> · {{ historyPreviewFor(entry)?.fileName }}</template>
                  <template v-if="typeof historyPreviewFor(entry)?.fileSize === 'number'"> · {{ formatFileSize(historyPreviewFor(entry)?.fileSize ?? 0) }}</template>
                </div>
                <div v-if="historyPreviewFor(entry)?.tags.length" class="row q-gutter-xs q-mb-sm">
                  <q-badge v-for="tag in historyPreviewFor(entry)?.tags" :key="tag" outline color="primary" :label="tag" />
                </div>
                <pre class="drive-history-preview">{{ historyPreviewFor(entry)?.contentPreview || '내용이 비어 있습니다.' }}</pre>
                <div v-if="historyPreviewFor(entry)?.truncated" class="text-caption text-grey-7 q-mt-xs">
                  미리보기는 용량을 줄이기 위해 일부 내용만 표시합니다.
                </div>
              </q-card-section>
            </q-card>
            <q-item v-else-if="historyPreviewLoadingId === entry.versionId" dense class="q-px-md q-pb-md">
              <q-item-section><q-spinner size="20px" /> 버전 내용을 불러오는 중입니다.</q-item-section>
            </q-item>
            </template>
          </q-list>
        </q-card-section>
        <q-card-actions align="right"><q-btn flat label="닫기" @click="historyDialogOpen = false" /></q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="editorOpen" persistent maximized>
      <q-card class="column no-wrap drive-editor" :class="{ 'drive-editor--dark': $q.dark.isActive }">
        <q-card-section class="row items-center q-gutter-sm">
          <q-icon :name="iconFor(form.kind)" size="22px" color="primary" />
          <div class="text-h6">{{ selected?.kind === 'excel' ? '문서 기본 정보 수정' : selected ? `${kindLabel(form.kind)} 수정` : `${kindLabel(form.kind)} 만들기` }}</div>
          <q-space />
          <q-btn flat round icon="close" aria-label="닫기" @click="editorOpen = false" />
        </q-card-section>
        <q-separator />
        <q-card-section class="row q-col-gutter-md items-start">
          <div class="col-12 col-md-7"><q-input v-model="form.title" dense outlined label="제목 *" maxlength="200" /></div>
          <div class="col-12 col-md-5 row items-center q-gutter-sm">
            <q-toggle v-model="form.isShared" :disable="!isOwner" label="공유" @update:model-value="onShareChange" />
            <span class="text-caption text-grey-7">{{ form.isShared ? '모든 사용자가 볼 수 있고, 지정한 사람은 수정할 수 있음' : '나만 볼 수 있음' }}</span>
          </div>
          <div v-if="form.isShared" class="col-12">
            <q-select v-model="form.editorIds" dense outlined use-input multiple use-chips emit-value map-options
              option-label="label" option-value="value"
              :disable="!isOwner" :options="userOptions" label="함께 수정할 사람" input-debounce="250" @filter="filterUsers" />
            <div class="text-caption text-grey-7 q-mt-xs">공유 문서는 모든 사용자가 볼 수 있고, 여기서 지정한 사용자만 수정할 수 있습니다.</div>
          </div>
          <div v-if="form.kind === 'post'" class="col-12 row items-center q-col-gutter-sm">
            <q-select v-model="form.docType" dense outlined emit-value map-options :options="documentTypeOptions"
              label="문서 유형" class="col-12 col-md-5" @update:model-value="() => applyDocumentTypeTemplate()" />
            <q-btn flat color="primary" icon="description" label="템플릿 다시 적용" :disable="!selectedDocumentTypeTemplate"
              @click="applyDocumentTypeTemplate(true)" />
            <span class="text-caption text-grey-7">‘없음’은 빈 본문으로 시작합니다.</span>
          </div>
          <div v-if="form.kind === 'post'" class="col-12 row items-center q-col-gutter-sm">
            <q-select v-model="selectedPresetId" dense outlined clearable emit-value map-options :options="presetOptions"
              label="내 프리셋" class="col-12 col-md-5" />
            <q-btn outline color="primary" icon="task_alt" label="프리셋 적용" :disable="!selectedPreset" @click="confirmApplyPreset" />
            <q-btn flat color="primary" icon="bookmark_add" label="프리셋 저장" @click="promptSavePreset" />
            <q-btn v-if="selectedPreset" flat color="negative" icon="delete_outline" label="프리셋 삭제" @click="confirmDeletePreset" />
          </div>
          <div class="col-12 col-md-6">
            <q-select v-model="form.tags" outlined dense multiple use-chips use-input new-value-mode="add-unique"
              :options="tagOptions" label="태그" :hint="`태그를 입력하고 Enter를 누르세요. 최대 ${MAX_DRIVE_TAGS}개입니다.`" />
          </div>
          <div class="col-12 col-md-6">
            <q-select v-model="form.parentId" outlined dense clearable emit-value map-options use-input input-debounce="0"
              :disable="!isOwner" :options="parentOptions" label="상위 문서" hint="선택한 문서 아래에 연결됩니다."
              @filter="filterParents" />
          </div>
          <div v-if="form.kind === 'post' && form.isShared" class="col-12 row items-center q-gutter-sm">
            <q-btn outline color="blue-grey-8" icon="lock_open" label="개인 게시판에서 참고" @click="openPersonalReference" />
            <span class="text-caption text-grey-7">개인 게시물을 미리 보고 제목과 본문을 현재 글에 넣을 수 있습니다.</span>
          </div>
        </q-card-section>
        <q-card-section class="col q-pt-none drive-editor__body" :class="{ 'drive-editor__body--post': form.kind === 'post' }">
          <q-editor v-if="form.kind === 'post'" v-model="form.content" class="drive-post-editor" />
          <DriveSpreadsheetEditor v-else-if="form.kind === 'spreadsheet' && selected" :document-id="selected.id" :editable="canEdit" @changed="scheduleLoad" />
          <div v-else-if="form.kind === 'excel' && selected" class="text-grey-7 q-pa-lg">
            엑셀 내용은 상세 화면의 엑셀 편집에서 수정할 수 있습니다.
          </div>
          <div v-else-if="form.kind === 'spreadsheet'" class="text-grey-7 q-pa-lg">제목과 공유 설정을 저장하면 스프레드시트 편집기가 열립니다.</div>
          <div v-else-if="form.kind === 'excel'" class="text-grey-7 q-pa-lg">제목과 공유 설정을 저장하면 엑셀 편집기가 열립니다.</div>
          <div v-else-if="form.kind === 'archive'" class="text-grey-7 q-pa-lg">원본 파일은 그대로 보관됩니다. 제목·태그·공유 설정을 수정할 수 있습니다.</div>
          <VisualDocumentEditor v-else v-model="form.content" :kind="form.kind" />
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn v-if="selected && (isOwner || auth.me?.isAdmin)" flat color="negative" icon="delete_outline"
            label="휴지통으로 이동" :loading="deleting" @click="remove" />
          <q-space />
          <q-btn flat label="취소" @click="editorOpen = false" />
          <q-btn color="primary" label="저장" :loading="saving" :disable="!form.title.trim()" @click="save" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="personalReferenceOpen" position="right">
      <q-card class="column no-wrap drive-reference-dialog" :class="{ 'drive-reference-dialog--dark': $q.dark.isActive }">
        <q-card-section class="row items-center q-pb-sm">
          <div>
            <div class="text-h6">개인 게시판 문서 참고</div>
            <div class="text-caption text-grey-7">원본은 비공개로 유지됩니다. 선택한 제목과 본문만 현재 글에 복사됩니다.</div>
          </div>
          <q-space />
          <q-btn flat round dense icon="close" aria-label="닫기" @click="personalReferenceOpen = false" />
        </q-card-section>
        <q-separator />
        <div class="row no-wrap drive-reference-body">
          <section class="drive-reference-list">
            <q-input v-model="personalReferenceSearch" dense outlined clearable placeholder="개인 문서 검색" class="q-ma-sm">
              <template #prepend><q-icon name="search" /></template>
            </q-input>
            <q-list separator>
              <q-item v-for="doc in filteredPersonalReferenceDocuments" :key="doc.id" clickable
                :active="personalReference?.id === doc.id" active-class="drive-reference-item--active"
                @click="personalReferenceId = doc.id">
                <q-item-section>
                  <q-item-label>{{ doc.title }}</q-item-label>
                  <q-item-label caption>{{ documentTypeLabel(doc.docType) }} · v{{ doc.version }} · {{ formatDate(doc.updatedAt) }}</q-item-label>
                </q-item-section>
              </q-item>
              <q-item v-if="filteredPersonalReferenceDocuments.length === 0">
                <q-item-section class="text-grey-6">{{ personalReferenceDocuments.length ? '검색 결과가 없습니다.' : '참고할 개인 게시물이 없습니다.' }}</q-item-section>
              </q-item>
            </q-list>
          </section>
          <q-separator vertical />
          <section class="drive-reference-preview">
            <template v-if="personalReference">
              <div class="text-h6 q-mb-sm">{{ personalReference.title }}</div>
              <div class="text-caption text-grey-7 q-mb-md">{{ documentTypeLabel(personalReference.docType) }} · v{{ personalReference.version }} · {{ formatDate(personalReference.updatedAt) }}</div>
              <div class="drive-reference-content" v-html="safePersonalReferenceContent" />
            </template>
            <div v-else class="text-grey-6">참고할 문서를 선택해 주세요.</div>
          </section>
        </div>
        <q-separator />
        <q-card-actions align="right">
          <q-btn flat label="닫기" @click="personalReferenceOpen = false" />
          <q-btn color="primary" icon="content_paste" label="제목과 본문을 현재 글에 추가"
            :disable="!personalReference" @click="copyPersonalReference" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="importOpen" persistent>
      <q-card class="drive-import-card" :class="{ 'drive-editor--dark': $q.dark.isActive }">
        <q-card-section>
          <div class="text-h6">{{ importMode === 'folder' ? '폴더 업로드' : '파일 업로드' }}</div>
          <div class="text-caption text-grey-7">TXT·HWP·HWPX·DOC·DOCX는 문서로 변환하고 XLSX·CSV는 엑셀 문서로 등록합니다. ZIP·7Z·RAR·TAR·GZ는 원본 그대로 보관합니다. 폴더 구조와 태그도 유지됩니다. 일반 문서 50MB, 엑셀·CSV 32MB, 압축파일 2GB, 한 번에 최대 {{ MAX_IMPORT_FILES }}개</div>
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-file v-if="importMode === 'files'" v-model="importFiles" outlined multiple append use-chips accept=".txt,.hwp,.hwpx,.doc,.docx,.xlsx,.csv,.zip,.7z,.rar,.tar,.gz,.tgz"
            label="문서 파일 선택" :disable="importing" />
          <div v-else class="text-body2">{{ importFiles.length }}개 파일을 {{ selectedFolderName || '선택한 폴더' }}에서 가져옵니다.</div>
          <div v-if="importFiles.length" class="q-mt-md">
            <div class="row items-center q-mb-xs">
              <span class="text-subtitle2">파일별 공개 범위</span>
              <q-space />
              <q-btn flat dense label="모두 개인" :disable="importing" @click="importSharedFiles = []" />
              <q-btn flat dense label="모두 공유" :disable="importing || !canShareInCurrentFolder" @click="importSharedFiles = [...importFiles]" />
            </div>
            <q-list bordered separator class="drive-import-files">
              <q-item v-for="file in importFiles" :key="`${file.name}-${file.size}-${file.lastModified}`" dense>
                <q-item-section>{{ importDisplayName(file) }}</q-item-section>
                <q-item-section side>
                  <q-toggle :model-value="isImportShared(file)" :label="isImportShared(file) ? '공유' : '개인'"
                    :disable="importing || (!canShareInCurrentFolder && !isImportShared(file))" @update:model-value="setImportShared(file, $event)" />
                </q-item-section>
              </q-item>
            </q-list>
          </div>
          <q-select v-if="importFiles.some(isImportShared)" v-model="importEditorIds" outlined dense multiple use-input use-chips emit-value map-options class="q-mt-md"
            option-label="label" option-value="value"
            :options="importUserOptions" input-debounce="250" label="함께 수정할 사람" :disable="importing" @filter="filterImportUsers" />
          <q-select v-model="importTags" class="q-mt-md" outlined dense multiple use-input use-chips new-value-mode="add-unique"
            label="태그 (선택)" :hint="`업로드하는 모든 파일에 적용됩니다. 최대 ${MAX_DRIVE_TAGS}개, 각 40자 이내`" :disable="importing" />
          <div v-if="importing" class="text-caption q-mt-sm">{{ importProgress }} / {{ importFiles.length }}개 처리 중</div>
          <div v-for="error in importErrors" :key="error" class="text-negative text-caption q-mt-sm">{{ error }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="닫기" :disable="importing" @click="importOpen = false" />
          <q-btn color="primary" label="업로드" :loading="importing" :disable="!importFiles.length" @click="importDocuments" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <input ref="folderInput" hidden type="file" webkitdirectory directory multiple @change="handleFolderSelected" />


  </q-page>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { useQuasar } from 'quasar'
import { useRoute, useRouter } from 'vue-router'
import { getErrorMessage } from 'src/utils/http/error'
import { api } from 'boot/axios'
import { searchMentionUsers } from 'src/services/mention'
import { driveService, type DriveDocument, type DriveDocumentHistory, type DriveDocumentTypeOption, type DriveFolder, type DriveKind, type DrivePostPreset } from 'src/services/drive'
import { useAuthStore } from 'stores/auth'
import VisualDocumentEditor from 'src/components/drive/VisualDocumentEditor.vue'
import DriveSpreadsheetEditor from 'src/components/drive/DriveSpreadsheetEditor.vue'
import ExcelHistoryPreview from 'src/components/drive/ExcelHistoryPreview.vue'
import DriveExcelEditor from 'src/components/drive/DriveExcelEditor.vue'
import DriveDocumentActions from 'src/components/drive/DriveDocumentActions.vue'
import DriveNewMenu from 'src/components/drive/DriveNewMenu.vue'
import DriveMenus from 'src/components/drive/DriveMenus.vue'
import DriveThumbnail from 'src/components/drive/DriveThumbnail.vue'
import DriveFolderActions from 'src/components/drive/DriveFolderActions.vue'
import { createVisualDocument, parseVisualDocument, serializeVisualDocument } from 'src/components/drive/visualDocument'

const $q = useQuasar()
const route = useRoute()
const router = useRouter()
const auth = useAuthStore()
const kinds: { value: DriveKind; label: string; icon: string }[] = [
  { value: 'post', label: '문서', icon: 'article' },
  { value: 'mindmap', label: '마인드맵', icon: 'account_tree' },
  { value: 'diagram', label: '다이어그램', icon: 'schema' },
  { value: 'spreadsheet', label: '공동 편집 표', icon: 'grid_on' },
  { value: 'excel', label: '엑셀', icon: 'table_chart' },
  { value: 'archive', label: '압축파일', icon: 'folder_zip' },
]
const createKinds = kinds.filter((kind) => kind.value !== 'spreadsheet' && kind.value !== 'archive')
const viewOptions = [
  { label: '목록 보기', value: 'list', icon: 'view_list' },
  { label: '그리드 보기', value: 'grid', icon: 'grid_view' },
] as const
const kindFilterOptions = [
  { label: '전체', value: 'all' }, { label: '폴더', value: 'folder' }, { label: '엑셀', value: 'excel' }, { label: '문서', value: 'document' },
  { label: '마인드맵', value: 'mindmap' }, { label: '다이어그램', value: 'diagram' },
  { label: '압축파일', value: 'archive' },
]
const documents = ref<DriveDocument[]>([])
const folders = ref<DriveFolder[]>([])
const trashDocuments = ref<DriveDocument[]>([])
const trashFolders = ref<DriveFolder[]>([])
const trashLoading = ref(false)
const restoreLoadingId = ref<string | null>(null)
const permanentDeleteLoadingId = ref<string | null>(null)
const historyDialogOpen = ref(false)
const historyLoading = ref(false)
const historyDocumentTitle = ref('')
const historyIsExcel = ref(false)
const previewStamp = computed(() => {
  const entry = documentHistory.value.find(row => row.versionId === historyPreviewVersionId.value)
  return entry ? [entry.actorName, formatDate(entry.occurredAt)].join(' · ') : ''
})
const historyDocumentId = ref<string | null>(null)
const adoptingVersionId = ref<string | null>(null)
const historyPreviewVersionId = ref<string | null>(null)
const historyPreviewLoadingId = ref<string | null>(null)
const historyPreview = ref<Awaited<ReturnType<typeof driveService.previewVersion>> | null>(null)
const documentHistory = ref<DriveDocumentHistory[]>([])
const listPage = ref(1)
const rowsPerPage = ref(15)
const rowsPerPageOptions = [
  { label: '15개', value: 15 },
  { label: '30개', value: 30 },
  { label: '100개', value: 100 },
  { label: '전체', value: 0 },
]
const currentFolderId = ref<string | null>(typeof route.query.folder === 'string' ? route.query.folder : null)
const folderDialogOpen = ref(false)
const folderSaving = ref(false)
const folderDeletingId = ref<string | null>(null)
const folderTitle = ref('')
const folderIsShared = ref(false)
const folderDialogMode = ref<'create' | 'rename'>('create')
const editingFolder = ref<DriveFolder | null>(null)
const folderMoveDialogOpen = ref(false)
const folderMoving = ref(false)
const movingFolder = ref<DriveFolder | null>(null)
const folderMoveTargetId = ref<string | null>(null)
const moveDialogOpen = ref(false)
const moving = ref(false)
const movingDocument = ref<DriveDocument | null>(null)
const moveTargetFolderId = ref<string | null>(null)
const documentTypes = ref<DriveDocumentTypeOption[]>([{ label: '없음', value: 'none', isActive: true, template: '' }])
const kindFilter = ref('all')
const presets = ref<DrivePostPreset[]>([])
const selectedPresetId = ref<string | null>(null)
const loading = ref(false)
let searchRefreshTimers: ReturnType<typeof setTimeout>[] = []
const saving = ref(false)
const deleting = ref(false)
const duplicatingId = ref<string | null>(null)
const editorOpen = ref(false)
const viewerOpen = ref(false)
const importOpen = ref(false)
const importMode = ref<'files' | 'folder'>('files')
const folderInput = ref<HTMLInputElement | null>(null)
const selectedFolderName = ref('')
const MAX_IMPORT_FILES = 100
const MAX_DRIVE_TAGS = 50
const importFiles = ref<File[]>([])
const importing = ref(false)
const importProgress = ref(0)
const importErrors = ref<string[]>([])
const importSharedFiles = ref<File[]>([])
const importEditorIds = ref<string[]>([])
const importUserOptions = ref<{ label: string; value: string }[]>([])
const importTags = ref<string[]>([])
const selected = ref<DriveDocument | null>(null)
const navigation = [
  { value: 'all', label: '홈', icon: 'home' },
  { value: 'personal', label: '내 드라이브', icon: 'folder_open' },
  { value: 'shared', label: '공유 문서함', icon: 'people_alt' },
  { value: 'recent', label: '최근 문서함', icon: 'schedule' },
  { value: 'starred', label: '중요 문서함', icon: 'star_outline' },
  { value: 'trash', label: '휴지통', icon: 'delete_outline' },
] as const
type Section = typeof navigation[number]['value']
const filter = ref<Section>('all')
const stars = ref<string[]>([])
const recent = ref<string[]>([])
const preferenceKey = computed(() => 'drive-browser:' + String(auth.me?.id ?? ''))
watch(preferenceKey, key => {
  stars.value = []
  recent.value = []
  try {
    const prefs = JSON.parse(localStorage.getItem(key) || '{}')
    if (Array.isArray(prefs.stars)) stars.value = prefs.stars
    if (Array.isArray(prefs.recent)) recent.value = prefs.recent
  } catch { /* Storage may be disabled. */ }
}, { immediate: true })
function savePreferences() {
  if (!auth.me?.id) return
  try { localStorage.setItem(preferenceKey.value, JSON.stringify({stars: stars.value, recent: recent.value})) }
  catch { $q.notify('이 브라우저에서는 목록을 저장할 수 없습니다.') }
}
function toggleStar(id: string) {
  stars.value = stars.value.includes(id) ? stars.value.filter(x => x !== id) : [...stars.value,id]
  savePreferences()
}
const expanded = ref<string[]>([])
function toggleTree(id: string) {
  expanded.value = expanded.value.includes(id) ? expanded.value.filter(x => x !== id) : [...expanded.value,id]
}
function treeRows(shared: boolean) {
  const items = folders.value.filter(f => f.isShared === shared).sort((a,b) => collator.compare(a.title,b.title))
  const ids = new Set(items.map(f => f.id))
  const children = new Map<string,DriveFolder[]>()
  for (const f of items) {
    const key = f.parentId && ids.has(f.parentId) ? f.parentId : ''
    if (!children.has(key)) children.set(key,[])
    children.get(key)?.push(f)
  }
  const rows: {folder:DriveFolder;depth:number;hasChildren:boolean}[] = []
  function walk(parent: string, depth: number) {
    for (const folder of children.get(parent) || []) {
      rows.push({folder,depth,hasChildren:children.has(folder.id)})
      if (expanded.value.includes(folder.id)) walk(folder.id,depth+1)
    }
  }
  walk('',0)
  return rows
}
const folderTrees = computed(() => ({ personal: treeRows(false), shared: treeRows(true) }))
function openTreeFolder(folder: DriveFolder) {
  filter.value = folder.isShared ? 'shared' : 'personal'
  advanced.value = false
  enterEntry({type:'folder',item:folder})
}
const activeId = ref('')
const advanced = ref(false)
const nameFilter = ref('')
const ownerFilter = ref('')
const ageFilter = ref(0)
const periods = [{label:'수정한 날짜',value:0},{label:'지난 7일',value:7},{label:'지난 30일',value:30},{label:'지난 1년',value:365}]
const owners = computed(() => [
  { label: '소유자', value: '' },
  ...Array.from(new Map([...folders.value,...documents.value].map(i=>[i.ownerId,i.ownerName])), ([value,label])=>({value,label})),
])
function resetFilters() {
  nameFilter.value = ''
  ownerFilter.value = ''
  ageFilter.value = 0
  kindFilter.value = 'all'
}
function timestamp(value: string) {
  return Date.parse(/(?:Z|[+-]\d{2}:?\d{2})$/i.test(value) ? value : value + 'Z')
}
const dateFormatter = new Intl.DateTimeFormat('ko-KR',{timeZone:'Asia/Seoul',year:'numeric',month:'short',day:'numeric'})
function shortDate(value: string) {
  const ms = timestamp(value)
  return Number.isFinite(ms) ? dateFormatter.format(ms) : value
}
function matchesFilters(item: DriveFolder | DriveDocument) {
  if (filter.value === 'starred' && !stars.value.includes(item.id)) return false
  if (filter.value === 'recent' && !recent.value.includes(item.id)) return false
  if (ownerFilter.value && ownerFilter.value !== item.ownerId) return false
  if (ageFilter.value && timestamp(item.updatedAt) < Date.now() - ageFilter.value * 86400000) return false
  return normalizeSearch(item.title).includes(normalizeSearch(nameFilter.value))
}
const sortFields = [{key:'title',label:'이름'},{key:'ownerName',label:'소유자'},{key:'updatedAt',label:'수정한 날짜'},{key:'fileSize',label:'파일 크기'}] as const
type SortKey = typeof sortFields[number]['key'] | 'recent'
const sortKey = ref<SortKey>('updatedAt')
const ascending = ref(false)
const sortLabel = computed(() => sortFields.find(f=>f.key === sortKey.value)?.label || '최근 열어본 순')
function sortBy(key: SortKey) {
  ascending.value = sortKey.value === key ? !ascending.value : key !== 'updatedAt'
  sortKey.value = key
  listPage.value = 1
}
const collator = new Intl.Collator('ko',{numeric:true})
function compareItems(a: DriveDocument | DriveFolder,b: DriveDocument | DriveFolder) {
  const key = sortKey.value
  if (key === 'recent') return recent.value.indexOf(a.id) - recent.value.indexOf(b.id)
  const result = key === 'updatedAt' ? timestamp(a.updatedAt)-timestamp(b.updatedAt)
    : key === 'fileSize' ? (('fileSize' in a && a.fileSize) || 0) - (('fileSize' in b && b.fileSize) || 0)
    : collator.compare(a[key],b[key])
  return (ascending.value ? result : -result) || collator.compare(a.title,b.title)
}
const acrossFolders = computed(() => !!(search.value.trim() || nameFilter.value.trim() || filter.value === 'starred' || filter.value === 'recent'))

const viewMode = ref<'list' | 'grid'>('list')
const search = ref('')
const userOptions = ref<{ label: string; value: string }[]>([])
const form = ref<{ kind: DriveKind; title: string; content: string; docType: string; isShared: boolean; editorIds: string[]; tags: string[]; parentId: string | null }>({ kind: 'post', title: '', content: '', docType: 'none', isShared: false, editorIds: [], tags: [], parentId: null })
const parentOptions = ref<{ label: string; value: string }[]>([])
const personalReferenceId = ref<string | null>(null)
const personalReferenceSearch = ref('')
const personalReferenceOpen = ref(false)
const isOwner = computed(() => !selected.value || selected.value.ownerId === String(auth.me?.id))
const canEdit = computed(() => !!selected.value && (isOwner.value || selected.value.editorIds.includes(String(auth.me?.id))))
const historyCanAdopt = computed(() => {
  const document = documents.value.find((item) => item.id === historyDocumentId.value)
  const userId = String(auth.me?.id ?? '')
  return !!document && (document.ownerId === userId || document.editorIds.includes(userId))
})
const canCreateInCurrentFolder = computed(() => {
  if (!currentFolderId.value) return true
  const folder = folders.value.find((item) => item.id === currentFolderId.value)
  const userId = String(auth.me?.id)
  return !!folder && (folder.ownerId === userId || folder.editorIds.includes(userId))
})
const canShareInCurrentFolder = computed(() => {
  if (!currentFolderId.value) return true
  return !!folders.value.find((folder) => folder.id === currentFolderId.value)?.isShared
})
const safePostContent = computed(() => DOMPurify.sanitize(selected.value?.content || ''))
const personalReferenceDocuments = computed(() => documents.value.filter((doc) =>
  doc.kind === 'post' && !doc.isShared && doc.ownerId === String(auth.me?.id)))
const filteredPersonalReferenceDocuments = computed(() => {
  const term = normalizeSearch(personalReferenceSearch.value)
  return personalReferenceDocuments.value
    .filter((doc) => !term || matchesDocument(doc, term))
    .sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
})
const personalReference = computed(() => personalReferenceDocuments.value.find((doc) => doc.id === personalReferenceId.value) ?? null)
const safePersonalReferenceContent = computed(() => DOMPurify.sanitize(personalReference.value?.content || ''))
const documentTypeOptions = computed(() => documentTypes.value
  .filter((type) => type.isActive || type.value === form.value.docType)
  .map((type) => ({ label: type.label, value: type.value, disable: !type.isActive && type.value !== form.value.docType })))
const selectedDocumentTypeTemplate = computed(() => documentTypes.value.find((type) => type.value === form.value.docType)?.template || '')
const presetOptions = computed(() => presets.value.map((preset) => ({ label: preset.name, value: preset.id })))
const selectedPreset = computed(() => presets.value.find((preset) => preset.id === selectedPresetId.value) ?? null)
const normalizeSearch = (value: string) => value.normalize('NFKC').toLocaleLowerCase().replace(/\s+/g, ' ').trim()
const documentText = (doc: DriveDocument) => {
  if (doc.kind === 'archive') return doc.fileName || ''
  if (doc.kind === 'spreadsheet' || doc.kind === 'excel') return doc.searchText || ''
  const visual = parseVisualDocument(doc.content)
  if (visual) return visual.nodes.map((node) => node.text).join(' ')
  const html = doc.content.replace(/<\/?(?:br|p|div|li|h[1-6])\b[^>]*>/gi, ' ')
  return new DOMParser().parseFromString(html, 'text/html').body.textContent?.replace(/\s+/g, ' ').trim() || ''
}
const searchableDocuments = computed(() => new Map(documents.value.map((doc) => {
  const body = documentText(doc)
  const documentType = doc.kind === 'post' ? `${doc.docType} ${documentTypeLabel(doc.docType)}` : ''
  return [doc.id, { body, text: normalizeSearch(`${doc.title} ${doc.tags?.join(' ') || ''} ${documentType} ${body}`) }] as const
})))
const matchesDocument = (doc: DriveDocument, term: string) => !term || searchableDocuments.value.get(doc.id)?.text.includes(term)
const matchingExcerpt = (doc: DriveDocument) => {
  const term = normalizeSearch(search.value || '')
  const body = searchableDocuments.value.get(doc.id)?.body || ''
  if (!term) return ''
  const position = normalizeSearch(body).indexOf(term)
  if (position < 0) return ''
  const start = Math.max(0, position - 35)
  return `${start ? '…' : ''}${body.slice(start, start + 110)}${start + 110 < body.length ? '…' : ''}`
}
const filteredDocuments = computed(() => documents.value.filter((doc) => {
  const term = normalizeSearch(search.value || '')
  if (!matchesFilters(doc) || kindFilter.value === 'folder') return false
  if (!acrossFolders.value && (doc.folderId ?? null) !== currentFolderId.value) return false
  if (filter.value === 'personal' && doc.isShared) return false
  if (filter.value === 'shared' && !doc.isShared) return false
  if (kindFilter.value === 'excel' && !['excel', 'spreadsheet'].includes(doc.kind)) return false
  if (kindFilter.value === 'document' && doc.kind !== 'post') return false
  if (kindFilter.value === 'mindmap' && doc.kind !== 'mindmap') return false
  if (kindFilter.value === 'diagram' && doc.kind !== 'diagram') return false
  if (kindFilter.value === 'archive' && doc.kind !== 'archive') return false
  return matchesDocument(doc, term)
}))
const currentFolder = computed(() => folders.value.find((folder) => folder.id === currentFolderId.value) ?? null)
const folderTrail = computed(() => {
  const trail: DriveFolder[] = []
  const seen = new Set<string>()
  let folder = currentFolder.value
  while (folder && !seen.has(folder.id)) {
    trail.unshift(folder)
    seen.add(folder.id)
    folder = folders.value.find((item) => item.id === folder?.parentId) ?? null
  }
  return trail
})
const filteredFolders = computed(() => folders.value.filter((folder) => {
  const term = normalizeSearch(search.value || '')
  if (!matchesFilters(folder) || !['all','folder'].includes(kindFilter.value)) return false
  if (!acrossFolders.value && (folder.parentId ?? null) !== currentFolderId.value) return false
  if (filter.value === 'personal' && folder.isShared) return false
  if (filter.value === 'shared' && !folder.isShared) return false
  return !term || normalizeSearch(folder.title).includes(term)
}))
const trashEntries = computed(() => {
  const term = normalizeSearch(search.value || '')
  return [
    ...trashFolders.value.map((item) => ({ type: 'folder' as const, item })),
    ...trashDocuments.value.map((item) => ({ type: 'document' as const, item })),
  ].filter((entry) => !term || normalizeSearch(entry.item.title).includes(term))
})
const filteredItemCount = computed(() => filter.value === 'trash'
  ? trashEntries.value.length
  : filteredFolders.value.length + filteredDocuments.value.length)
const pageCount = computed(() => rowsPerPage.value === 0
  ? 1
  : Math.max(1, Math.ceil(filteredItemCount.value / rowsPerPage.value)))
const pageStart = computed(() => filteredItemCount.value === 0
  ? 0
  : rowsPerPage.value === 0 ? 1 : (listPage.value - 1) * rowsPerPage.value + 1)
const pageEnd = computed(() => rowsPerPage.value === 0
  ? filteredItemCount.value
  : Math.min(listPage.value * rowsPerPage.value, filteredItemCount.value))
const pageEntries = computed(() => {
  if (filter.value === 'trash') return []
  const entries = [
    ...filteredFolders.value.slice().sort(compareItems).map((item) => ({ type: 'folder' as const, item })),
    ...filteredDocuments.value.slice().sort(compareItems).map((item) => ({ type: 'document' as const, item })),
  ]
  if (rowsPerPage.value === 0) return entries
  const start = (listPage.value - 1) * rowsPerPage.value
  return entries.slice(start, start + rowsPerPage.value)
})
type Entry = typeof pageEntries.value[number]
const activeEntry = computed(() => pageEntries.value.find(e => e.item.id === activeId.value))
const blankMenu = ref<{ show: (event: Event) => void }>()
function blankContext(event: MouseEvent) {
  if (filter.value === 'trash' || !canCreateInCurrentFolder.value) return
  event.preventDefault()
  activeId.value = ''
  blankMenu.value?.show(event)
}
function enterEntry(entry: Entry) {
  activeId.value = ''
  if (entry.type === 'document') return open(entry.item)
  if (filter.value === 'starred' || filter.value === 'recent') filter.value = 'all'
  if (sortKey.value === 'recent') sortKey.value = 'updatedAt'
  search.value = ''
  resetFilters()
  if (!expanded.value.includes(entry.item.id)) toggleTree(entry.item.id)
  navigateToFolder(entry.item.id)
}
const pagedTrashEntries = computed(() => rowsPerPage.value === 0
  ? trashEntries.value
  : trashEntries.value.slice((listPage.value - 1) * rowsPerPage.value, listPage.value * rowsPerPage.value))
watch([listPage, viewMode, advanced], () => { activeId.value = '' })
watch([filter, kindFilter, search, currentFolderId, rowsPerPage, ownerFilter, nameFilter, ageFilter], () => {
  activeId.value = ''
  listPage.value = 1
})
watch(pageCount, (maxPage) => {
  if (listPage.value > maxPage) listPage.value = maxPage
})
function setDriveFilter(value: Section) {
  resetFilters()
  advanced.value = false
  sortKey.value = value === 'recent' ? 'recent' : 'updatedAt'
  ascending.value = false
  filter.value = value
  navigateToFolder(null, true)
  search.value = ''
  if (value === 'trash') void loadTrash()
}
function folderPath(folder: DriveFolder): string {
  const parts = [folder.title]
  const seen = new Set([folder.id])
  let parentId = folder.parentId
  while (parentId && !seen.has(parentId)) {
    seen.add(parentId)
    const parent = folders.value.find((item) => item.id === parentId)
    if (!parent) break
    parts.unshift(parent.title)
    parentId = parent.parentId
  }
  return parts.join(' / ')
}
function canManageFolder(folder: DriveFolder) {
  return !!auth.me?.isAdmin || folder.ownerId === String(auth.me?.id)
}
function isFolderDescendant(candidate: DriveFolder, ancestorId: string) {
  const seen = new Set<string>()
  let parentId = candidate.parentId
  while (parentId && !seen.has(parentId)) {
    if (parentId === ancestorId) return true
    seen.add(parentId)
    parentId = folders.value.find((folder) => folder.id === parentId)?.parentId || null
  }
  return false
}
function navigateToFolder(folderId: string | null, replace = false) {
  const routeFolderId = typeof route.query.folder === 'string' ? route.query.folder : null
  if (folderId === currentFolderId.value && routeFolderId === folderId) return
  currentFolderId.value = folderId
  const query = { ...route.query }
  if (folderId) query.folder = folderId
  else delete query.folder
  const location = { path: route.path, query, hash: route.hash }
  if (replace) void router.replace(location)
  else void router.push(location)
}
const moveFolderOptions = computed(() => [
  { label: '협업관리(최상위)', value: null as string | null },
  ...folders.value
    .filter((folder) => {
      const userId = String(auth.me?.id)
      const canAddDocuments = folder.ownerId === userId || folder.editorIds.includes(userId)
      return canAddDocuments && (!movingDocument.value?.isShared || folder.isShared)
    })
    .map((folder) => ({ label: folderPath(folder), value: folder.id })),
])
const folderMoveOptions = computed(() => [
  { label: '협업관리(최상위)', value: null as string | null },
  ...folders.value
    .filter((folder) => {
      const movingFolderItem = movingFolder.value
      const userId = String(auth.me?.id)
      const canAddFolder = folder.ownerId === userId || folder.editorIds.includes(userId) || !!auth.me?.isAdmin
      return !!movingFolderItem && canAddFolder && folder.id !== movingFolderItem.id
        && !isFolderDescendant(folder, movingFolderItem.id)
        && (!movingFolderItem.isShared || folder.isShared)
    })
    .map((folder) => ({ label: folderPath(folder), value: folder.id })),
])
const tagOptions = computed(() => [...new Set(documents.value.flatMap((doc) => doc.tags || []))])
const parentCandidates = computed(() => documents.value.filter((doc) =>
  doc.ownerId === String(auth.me?.id) && doc.id !== selected.value?.id && !isDescendant(doc, selected.value?.id ?? '')
  && (!form.value.isShared || doc.isShared)))
function kindLabel(kind: DriveKind) { return kinds.find((item) => item.value === kind)?.label ?? '문서' }
function iconFor(kind: DriveKind) { return kinds.find((item) => item.value === kind)?.icon ?? 'description' }
function formatDate(iso: string) {
  const utcIso = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`
  const date = new Date(utcIso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', hourCycle: 'h23' })
}
function formatFileSize(size: number | null | undefined) {
  if (typeof size !== 'number' || !Number.isFinite(size) || size < 0) return '크기 정보 없음'
  if (size === 0) return '0 B'
  if (size < 1024) return `${Math.ceil(size)} B`
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`
  if (size < 1024 * 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} MB`
  return `${(size / 1024 / 1024 / 1024).toFixed(1)} GB`
}
function parentTitle(doc: DriveDocument) { return documents.value.find((item) => item.id === doc.parentId)?.title || '' }
function isDescendant(candidate: DriveDocument, documentId: string) {
  const seen = new Set<string>()
  let parentId = candidate.parentId
  while (parentId && !seen.has(parentId)) {
    if (parentId === documentId) return true
    seen.add(parentId)
    parentId = documents.value.find((item) => item.id === parentId)?.parentId || null
  }
  return false
}
function filterParents(value: string, update: (callback: () => void) => void) {
  update(() => { parentOptions.value = parentCandidates.value.filter((doc) => doc.title.toLocaleLowerCase().includes(value.toLocaleLowerCase())).map((doc) => ({ label: doc.title, value: doc.id })) })
}
async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const [loadedDocuments, loadedFolders] = await Promise.all([driveService.list(), driveService.listFolders()])
    documents.value = loadedDocuments
    folders.value = loadedFolders
    if (currentFolderId.value && !loadedFolders.some((folder) => folder.id === currentFolderId.value)) navigateToFolder(null, true)
  }
  catch (error) { $q.notify({ type: 'negative', message: getErrorMessage(error, '문서를 불러오지 못했습니다.') }) }
  finally { if (!silent) loading.value = false }
}

function scheduleLoad() {
  searchRefreshTimers.forEach(clearTimeout)
  // ONLYOFFICE may finish saving after the editor closes.
  searchRefreshTimers = [700, 5000, 15000].map((delay) => setTimeout(() => { void load(true) }, delay))
}

function documentTypeLabel(value: string | null | undefined) {
  return documentTypes.value.find((type) => type.value === value)?.label || '없음'
}

async function loadEditorOptions() {
  const results = await Promise.allSettled([driveService.listDocumentTypes(), driveService.listPresets()])
  const typesResult = results[0]
  if (typesResult.status === 'fulfilled') {
    documentTypes.value = typesResult.value.length
      ? typesResult.value
      : [{ label: '없음', value: 'none', isActive: true, template: '' }]
    if (!documentTypes.value.some((type) => type.value === 'none')) {
      documentTypes.value.unshift({ label: '없음', value: 'none', isActive: true, template: '' })
    }
  }
  const presetsResult = results[1]
  if (presetsResult.status === 'fulfilled') presets.value = presetsResult.value
  else $q.notify({ type: 'warning', message: '내 프리셋을 불러오지 못했습니다.' })
}

function create(kind: DriveKind) {
  selected.value = null
  autoInsertedTemplate = null
  form.value = { kind, title: '', content: kind === 'mindmap' || kind === 'diagram' ? serializeVisualDocument(createVisualDocument(kind)) : '', docType: 'none', isShared: false, editorIds: [], tags: [], parentId: null }
  selectedPresetId.value = null
  personalReferenceId.value = null
  personalReferenceSearch.value = ''
  parentOptions.value = parentCandidates.value.map((doc) => ({ label: doc.title, value: doc.id }))
  userOptions.value = []
  editorOpen.value = true
}

function openCreateFolder() {
  folderDialogMode.value = 'create'
  editingFolder.value = null
  folderTitle.value = ''
  folderIsShared.value = false
  folderDialogOpen.value = true
}

function openRenameFolder(folder: DriveFolder) {
  folderDialogMode.value = 'rename'
  editingFolder.value = folder
  folderTitle.value = folder.title
  folderDialogOpen.value = true
}

async function saveFolder() {
  const title = folderTitle.value.trim()
  if (!title || folderSaving.value) return
  folderSaving.value = true
  try {
    if (folderDialogMode.value === 'rename' && editingFolder.value) {
      await driveService.renameFolder(editingFolder.value.id, title)
      folderDialogOpen.value = false
      await load()
      $q.notify({ type: 'positive', message: '폴더 이름을 변경했습니다.' })
      return
    }
    const folder = await driveService.createFolder({
      title,
      parent_id: currentFolderId.value,
      is_shared: folderIsShared.value,
      editor_ids: [],
    })
    folderDialogOpen.value = false
    await load()
    navigateToFolder(folder.id)
    $q.notify({ type: 'positive', message: '폴더를 만들었습니다.' })
  } catch (error) {
    const fallback = folderDialogMode.value === 'rename' ? '폴더 이름을 변경하지 못했습니다.' : '폴더를 만들지 못했습니다.'
    $q.notify({ type: 'negative', message: getErrorMessage(error, fallback) })
  } finally { folderSaving.value = false }
}

function openMoveFolderDialog(folder: DriveFolder) {
  movingFolder.value = folder
  folderMoveTargetId.value = folder.parentId
  folderMoveDialogOpen.value = true
}

async function moveFolder() {
  const folder = movingFolder.value
  if (!folder || folderMoving.value || folderMoveTargetId.value === folder.parentId) return
  folderMoving.value = true
  try {
    await driveService.moveFolder(folder.id, folderMoveTargetId.value)
    folderMoveDialogOpen.value = false
    await load()
    $q.notify({ type: 'positive', message: '폴더를 이동했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '폴더를 이동하지 못했습니다.') })
  } finally { folderMoving.value = false }
}

function moveFolderToTrash(folder: DriveFolder) {
  $q.dialog({ title: '휴지통으로 이동', message: `‘${folder.title}’ 폴더를 휴지통으로 이동할까요? 폴더가 비어 있어야 합니다.`, cancel: true, persistent: true })
    .onOk(() => { void deleteFolder(folder) })
}

async function deleteFolder(folder: DriveFolder) {
  folderDeletingId.value = folder.id
  try {
    await driveService.removeFolder(folder.id)
    if (currentFolderId.value === folder.id) navigateToFolder(folder.parentId, true)
    await Promise.all([load(), loadTrash()])
    $q.notify({ type: 'positive', message: '폴더를 휴지통으로 이동했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '폴더를 삭제하지 못했습니다. 문서와 하위 폴더를 먼저 이동해 주세요.') })
  } finally { folderDeletingId.value = null }
}

async function loadTrash() {
  trashLoading.value = true
  try {
    const result = await driveService.listTrash()
    trashDocuments.value = result.documents
    trashFolders.value = result.folders
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '휴지통을 불러오지 못했습니다.') })
  } finally { trashLoading.value = false }
}

async function restoreTrashEntry(entry: (typeof trashEntries.value)[number]) {
  const key = `${entry.type}-${entry.item.id}`
  if (restoreLoadingId.value) return
  restoreLoadingId.value = key
  try {
    if (entry.type === 'document') await driveService.restoreDocument(entry.item.id)
    else await driveService.restoreFolder(entry.item.id)
    await Promise.all([load(), loadTrash()])
    $q.notify({ type: 'positive', message: '항목을 복원했습니다. 전체 문서에서 확인할 수 있습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '항목을 복원하지 못했습니다. 상위 문서나 폴더를 먼저 복원해 주세요.') })
  } finally { restoreLoadingId.value = null }
}

async function openDocumentHistory(doc: DriveDocument) {
  historyIsExcel.value = doc.kind === 'excel'
  historyDocumentId.value = doc.id
  historyDocumentTitle.value = doc.title
  documentHistory.value = []
  historyPreviewVersionId.value = null
  historyPreview.value = null
  historyDialogOpen.value = true
  historyLoading.value = true
  try {
    documentHistory.value = await driveService.listHistory(doc.id)
  } catch (error) {
    historyDialogOpen.value = false
    $q.notify({ type: 'negative', message: getErrorMessage(error, '파일 이력을 불러오지 못했습니다.') })
  } finally { historyLoading.value = false }
}

function historyPreviewFor(entry: DriveDocumentHistory) {
  return entry.versionId && historyPreviewVersionId.value === entry.versionId ? historyPreview.value : null
}

async function toggleHistoryPreview(entry: DriveDocumentHistory) {
  if (!entry.versionId || !historyDocumentId.value || historyPreviewLoadingId.value) return
  if (historyPreviewVersionId.value === entry.versionId) {
    historyPreviewVersionId.value = null
    historyPreview.value = null
    return
  }
  historyPreviewVersionId.value = entry.versionId
  historyPreview.value = null
  historyPreviewLoadingId.value = entry.versionId
  try {
    const preview = await driveService.previewVersion(historyDocumentId.value, entry.versionId)
    if (historyPreviewVersionId.value === entry.versionId) historyPreview.value = preview
  } catch (error) {
    historyPreviewVersionId.value = null
    $q.notify({ type: 'negative', message: getErrorMessage(error, '버전 내용을 불러오지 못했습니다.') })
  } finally { historyPreviewLoadingId.value = null }
}

function confirmAdoptVersion(entry: DriveDocumentHistory) {
  if (!entry.versionId || !historyDocumentId.value) return
  $q.dialog({
    title: '버전 채택',
    message: `파일 내용을 v${entry.snapshotVersion ?? ''} 버전으로 바꿉니다. 이 작업도 새 버전 이력으로 남습니다. 계속할까요?`,
    cancel: true,
    persistent: true,
    ok: { label: '이 버전 채택', color: 'primary', unelevated: true },
  }).onOk(() => { void adoptDocumentVersion(entry) })
}

async function adoptDocumentVersion(entry: DriveDocumentHistory) {
  if (!entry.versionId || !historyDocumentId.value || adoptingVersionId.value) return
  adoptingVersionId.value = entry.versionId
  try {
    const updated = await driveService.adoptVersion(historyDocumentId.value, entry.versionId)
    await load()
    const refreshed = documents.value.find((item) => item.id === updated.id) ?? updated
    if (selected.value?.id === updated.id) selected.value = refreshed
    historyDocumentTitle.value = refreshed.title
    documentHistory.value = await driveService.listHistory(updated.id)
    historyPreviewVersionId.value = null
    historyPreview.value = null
    $q.notify({ type: 'positive', message: `v${entry.snapshotVersion ?? ''} 버전을 적용하고 새 이력으로 저장했습니다.` })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '선택한 버전을 적용하지 못했습니다.') })
  } finally { adoptingVersionId.value = null }
}

function historyDetailsText(entry: DriveDocumentHistory) {
  const details = entry.details || {}
  const values: string[] = []
  if (details.sourceDocumentTitle) values.push(`원본 파일: ${details.sourceDocumentTitle}`)
  if (details.copyDocumentTitle) values.push(`복제 파일: ${details.copyDocumentTitle}`)
  if (details.changedFields?.length) values.push(`변경 항목: ${details.changedFields.join(', ')}`)
  if (details.fromFolderTitle || details.toFolderTitle) {
    values.push(`${details.fromFolderTitle || '내 드라이브'} → ${details.toFolderTitle || '내 드라이브'}`)
  }
  if (details.fileName) values.push(`파일: ${details.fileName}`)
  if (typeof details.fileSize === 'number') values.push(`크기: ${formatFileSize(details.fileSize)}`)
  if (typeof details.changedCells === 'number') values.push(`변경 셀: ${details.changedCells}개`)
  if (details.sheetName || details.sheet) values.push(`시트: ${details.sheetName || details.sheet}`)
  if (details.cell) values.push(`셀: ${details.cell}`)
  if (details.dimension) values.push(`변경: ${details.dimension === 'rows' ? '행' : '열'} 추가`)
  return values.join(' · ')
}

function confirmPermanentDelete(entry: (typeof trashEntries.value)[number]) {
  $q.dialog({
    title: '영구 삭제',
    message: `‘${entry.item.title}’ ${entry.type === 'folder' ? '폴더' : '파일'}을 영구 삭제할까요? 이 작업은 되돌릴 수 없습니다.`,
    cancel: true,
    persistent: true,
    ok: { label: '영구 삭제', color: 'negative', unelevated: true },
  }).onOk(() => { void permanentlyDeleteTrashEntry(entry) })
}

async function permanentlyDeleteTrashEntry(entry: (typeof trashEntries.value)[number]) {
  const key = `${entry.type}-${entry.item.id}`
  if (permanentDeleteLoadingId.value) return
  permanentDeleteLoadingId.value = key
  try {
    if (entry.type === 'document') await driveService.permanentlyDeleteDocument(entry.item.id)
    else await driveService.permanentlyDeleteFolder(entry.item.id)
    await loadTrash()
    $q.notify({ type: 'positive', message: '항목을 영구 삭제했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '항목을 영구 삭제하지 못했습니다.') })
  } finally { permanentDeleteLoadingId.value = null }
}

function openMoveDialog(doc: DriveDocument) {
  movingDocument.value = doc
  moveTargetFolderId.value = doc.folderId ?? null
  moveDialogOpen.value = true
}

async function moveDocument() {
  const doc = movingDocument.value
  if (!doc || moving.value || moveTargetFolderId.value === (doc.folderId ?? null)) return
  moving.value = true
  try {
    await driveService.moveDocument(doc.id, moveTargetFolderId.value, doc.version)
    moveDialogOpen.value = false
    movingDocument.value = null
    await load()
    $q.notify({ type: 'positive', message: '문서를 이동했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '문서를 이동하지 못했습니다.') })
  } finally { moving.value = false }
}

function open(doc: DriveDocument) {
  recent.value = [doc.id, ...recent.value.filter(id => id !== doc.id)].slice(0,100)
  savePreferences()
  selected.value = doc
  viewerOpen.value = true
}

async function downloadArchive(doc: DriveDocument) {
  try {
    const blob = await driveService.downloadArchive(doc.id)
    const url = URL.createObjectURL(blob)
    const link = document.createElement('a')
    link.href = url
    link.download = doc.fileName || doc.title
    document.body.appendChild(link)
    link.click()
    link.remove()
    setTimeout(() => URL.revokeObjectURL(url), 1000)
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '파일을 내려받지 못했습니다.') })
  }
}

function openLinkedDocument() {
  const documentId = route.query.document
  if (typeof documentId !== 'string') return
  const doc = documents.value.find((item) => item.id === documentId)
  if (doc) open(doc)
  else $q.notify({ type: 'warning', message: '문서를 찾을 수 없거나 접근 권한이 없습니다.' })
}

async function copyDocumentLink(doc: DriveDocument) {
  const href = router.resolve({ path: '/drive', query: { document: doc.id } }).href
  const link = new URL(href, window.location.href).href
  try {
    if (navigator.clipboard?.writeText) await navigator.clipboard.writeText(link)
    else {
      const input = document.createElement('textarea')
      input.value = link
      input.style.position = 'fixed'
      input.style.opacity = '0'
      document.body.appendChild(input)
      input.select()
      const copied = document.execCommand('copy')
      input.remove()
      if (!copied) throw new Error('복사 실패')
    }
    $q.notify({ type: 'positive', message: '파일 링크를 복사했습니다.' })
  } catch {
    $q.notify({ type: 'negative', message: '링크를 복사하지 못했습니다.' })
  }
}

async function duplicateDocument(doc: DriveDocument) {
  if (duplicatingId.value) return
  duplicatingId.value = doc.id
  try {
    const duplicated = await driveService.duplicate(doc.id)
    await load()
    search.value = ''
    kindFilter.value = 'all'
    filter.value = 'personal'
    navigateToFolder(null, true)
    listPage.value = 1
    $q.notify({ type: 'positive', message: `‘${duplicated.title}’ 파일을 개인 문서에 복제했습니다.` })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '파일을 복제하지 못했습니다.') })
  } finally { duplicatingId.value = null }
}

function moveDocumentToTrash(doc: DriveDocument) {
  $q.dialog({ title: '휴지통으로 이동', message: `‘${doc.title}’ 파일을 휴지통으로 이동할까요?`, cancel: true, persistent: true })
    .onOk(() => { void deleteDocument(doc) })
}

async function deleteDocument(doc: DriveDocument) {
  deleting.value = true
  try {
    await driveService.remove(doc.id)
    if (selected.value?.id === doc.id) {
      editorOpen.value = false
      viewerOpen.value = false
      selected.value = null
    }
    await Promise.all([load(), loadTrash()])
    $q.notify({ type: 'positive', message: '문서를 휴지통으로 이동했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '문서를 삭제하지 못했습니다.') })
  } finally { deleting.value = false }
}

function editSelected() {
  const doc = selected.value
  if (!doc || !canEdit.value) return
  autoInsertedTemplate = null
  form.value = { kind: doc.kind, title: doc.title, content: doc.content, docType: doc.docType || 'none', isShared: doc.isShared, editorIds: [...doc.editorIds], tags: [...(doc.tags || [])], parentId: doc.parentId }
  selectedPresetId.value = null
  personalReferenceId.value = null
  personalReferenceSearch.value = ''
  parentOptions.value = parentCandidates.value.map((item) => ({ label: item.title, value: item.id }))
  userOptions.value = doc.editorIds.map((id) => ({ label: doc.editorNames[id] || '사용자 정보 없음', value: id }))
  viewerOpen.value = false
  editorOpen.value = true
}

let autoInsertedTemplate: string | null = null

function applyDocumentTypeTemplate(force = false) {
  if (form.value.kind !== 'post' || (selected.value && !force)) return
  if (!force && form.value.content.trim() && form.value.content !== autoInsertedTemplate) return
  const markdown = selectedDocumentTypeTemplate.value
  const html = markdown ? DOMPurify.sanitize(marked(markdown, { breaks: true })) : ''
  form.value.content = html
  autoInsertedTemplate = html || null
}

function promptSavePreset() {
  $q.dialog({
    title: '프리셋 저장',
    message: '현재 제목, 본문, 문서 유형과 태그를 내 프리셋으로 저장합니다.',
    prompt: { model: '', type: 'text', label: '프리셋 이름', isValid: (value: string) => value.trim().length > 0 && value.trim().length <= 80 },
    cancel: true,
    persistent: true,
  }).onOk((name: string) => { void savePreset(name.trim()) })
}

async function savePreset(name: string) {
  try {
    const preset = await driveService.createPreset({
      name, title: form.value.title, content: form.value.content, tags: [...form.value.tags], docType: form.value.docType,
    })
    presets.value.unshift(preset)
    selectedPresetId.value = preset.id
    $q.notify({ type: 'positive', message: '프리셋을 저장했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '프리셋을 저장하지 못했습니다. 이름이 중복되었는지 확인해 주세요.') })
  }
}

function confirmApplyPreset() {
  const preset = selectedPreset.value
  if (!preset) return
  if (form.value.title.trim() || form.value.content.trim()) {
    $q.dialog({ title: '프리셋 적용', message: '현재 제목과 본문을 선택한 프리셋으로 바꿀까요?', cancel: true, persistent: true })
      .onOk(() => applyPreset(preset))
  } else applyPreset(preset)
}

function applyPreset(preset: DrivePostPreset) {
  form.value.title = preset.title
  form.value.content = preset.content
  form.value.tags = [...preset.tags]
  form.value.docType = documentTypeOptions.value.some((type) => type.value === preset.docType) ? preset.docType : 'none'
  autoInsertedTemplate = null
  $q.notify({ type: 'positive', message: '프리셋을 적용했습니다.' })
}

function confirmDeletePreset() {
  const preset = selectedPreset.value
  if (!preset) return
  $q.dialog({ title: '프리셋 삭제', message: `“${preset.name}” 프리셋을 삭제할까요?`, cancel: true, persistent: true })
    .onOk(() => { void deletePreset(preset.id) })
}

async function deletePreset(id: string) {
  try {
    await driveService.deletePreset(id)
    presets.value = presets.value.filter((preset) => preset.id !== id)
    selectedPresetId.value = null
    $q.notify({ type: 'positive', message: '프리셋을 삭제했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '프리셋을 삭제하지 못했습니다.') })
  }
}

function onShareChange(shared: boolean) {
  if (!shared) {
    form.value.editorIds = []
    personalReferenceId.value = null
    personalReferenceSearch.value = ''
    personalReferenceOpen.value = false
  }
}

function openPersonalReference() {
  personalReferenceSearch.value = ''
  if (!personalReferenceDocuments.value.some((doc) => doc.id === personalReferenceId.value)) {
    personalReferenceId.value = filteredPersonalReferenceDocuments.value[0]?.id ?? null
  }
  personalReferenceOpen.value = true
}

function copyPersonalReference() {
  const doc = personalReference.value
  if (!doc) return
  const htmlEntities: Record<string, string> = {
    '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;',
  }
  const escapedTitle = doc.title.replace(/[&<>"']/g, (character) => htmlEntities[character] ?? character)
  const copiedContent = DOMPurify.sanitize(doc.content || '')
  const referenceHtml = `<hr><h3>참고: ${escapedTitle}</h3>${copiedContent}`
  form.value.content = [form.value.content.trim(), referenceHtml].filter(Boolean).join('')
  personalReferenceOpen.value = false
  $q.notify({ type: 'positive', message: '개인 게시물 내용을 본문에 복사했습니다.' })
}

async function filterUsers(value: string, update: (callback: () => void) => void) {
  try {
    const users = await searchMentionUsers(value, 30)
    update(() => {
      const retained = userOptions.value.filter((option) => form.value.editorIds.includes(option.value))
      userOptions.value = [...retained, ...users.filter((user) => user.userId !== String(auth.me?.id)).map((user) => ({ label: `${user.displayName} (${user.email})`, value: user.userId }))]
    })
  } catch { update(() => undefined) }
}

async function filterImportUsers(value: string, update: (callback: () => void) => void) {
  try {
    const users = await searchMentionUsers(value, 30)
    update(() => {
      const retained = importUserOptions.value.filter((option) => importEditorIds.value.includes(option.value))
      const found = users.filter((user) => user.userId !== String(auth.me?.id)).map((user) => ({ label: `${user.displayName} (${user.email})`, value: user.userId }))
      importUserOptions.value = [...new Map([...retained, ...found].map((option) => [option.value, option])).values()]
    })
  } catch { update(() => undefined) }
}

function escapeHtml(value: string): string {
  return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

function isImportShared(file: File) { return importSharedFiles.value.includes(file) }
function importDisplayName(file: File) {
  return importMode.value === 'folder'
    ? ((file as File & { webkitRelativePath?: string }).webkitRelativePath || file.name)
    : file.name
}
function setImportShared(file: File, shared: boolean) {
  importSharedFiles.value = shared
    ? [...importSharedFiles.value.filter((item) => item !== file), file]
    : importSharedFiles.value.filter((item) => item !== file)
}

function openFileImport() {
  importMode.value = 'files'
  selectedFolderName.value = ''
  importFiles.value = []
  importSharedFiles.value = []
  importOpen.value = true
}

function openFolderImport() {
  if (!canCreateInCurrentFolder.value) return
  if (folderInput.value) {
    folderInput.value.value = ''
    folderInput.value.click()
  }
}

function handleFolderSelected(event: Event) {
  const input = event.target as HTMLInputElement
  const files = Array.from(input.files || [])
  if (!files.length) return
  importMode.value = 'folder'
  selectedFolderName.value = (files[0] as File & { webkitRelativePath?: string }).webkitRelativePath?.split('/')[0] || '선택한 폴더'
  importFiles.value = files
  importSharedFiles.value = []
  importOpen.value = true
}

function importFolderSegments(file: File): string[] {
  if (importMode.value !== 'folder') return []
  const relativePath = (file as File & { webkitRelativePath?: string }).webkitRelativePath || ''
  return relativePath.split('/').filter(Boolean).slice(0, -1)
}

async function ensureImportFolder(file: File, folderIds: Map<string, string | null>, sharedPaths: Set<string>): Promise<string | null> {
  let parentId = currentFolderId.value
  let path = ''
  for (const title of importFolderSegments(file)) {
    path = `${path}/${title}`
    if (!folderIds.has(path)) {
      const isShared = sharedPaths.has(path)
      const folder = await driveService.createFolder({
        title,
        parent_id: parentId,
        is_shared: isShared,
        editor_ids: isShared ? importEditorIds.value : [],
      })
      folderIds.set(path, folder.id)
      folders.value.push(folder)
    }
    parentId = folderIds.get(path) ?? null
  }
  return parentId
}

async function extractDocument(file: File): Promise<string> {
  const extension = file.name.split('.').pop()?.toLowerCase() || ''
  if (!['txt', 'hwp', 'hwpx', 'doc', 'docx'].includes(extension)) throw new Error('지원하지 않는 파일 형식입니다.')
  if (file.size > 50 * 1024 * 1024) throw new Error('50MB를 초과합니다.')
  if (extension === 'txt') {
    const bytes = await file.arrayBuffer()
    try { return new TextDecoder('utf-8', { fatal: true }).decode(bytes).replace(/^\uFEFF/, '') }
    catch { return new TextDecoder('euc-kr').decode(bytes).replace(/^\uFEFF/, '') }
  }
  const payload = new FormData()
  payload.append('file', file)
  const response = await api.post<{ markdown: string }>('/form-entries/import-markdown', payload)
  return response.data.markdown
}

async function importDocuments() {
  if (importing.value || !importFiles.value.length) return
  if (importFiles.value.length > MAX_IMPORT_FILES) { $q.notify({ type: 'warning', message: `한 번에 최대 ${MAX_IMPORT_FILES}개 파일을 선택해 주세요.` }); return }
  const tags = [...new Set(importTags.value.map((tag) => tag.trim()).filter(Boolean))]
  if (tags.length > MAX_DRIVE_TAGS || tags.some((tag) => tag.length > 40)) {
    $q.notify({ type: 'warning', message: `태그는 ${MAX_DRIVE_TAGS}개까지, 각 40자 이내로 입력해 주세요.` }); return
  }
  importing.value = true
  importProgress.value = 0
  importErrors.value = []
  const failed: File[] = []
  let created = 0
  let createdExcel = 0
  let createdArchives = 0
  const importedFolderIds = new Map<string, string | null>()
  const sharedFolderPaths = new Set<string>()
  if (importMode.value === 'folder') {
    for (const file of importFiles.value) {
      if (!isImportShared(file)) continue
      let path = ''
      for (const segment of importFolderSegments(file)) {
        path = `${path}/${segment}`
        sharedFolderPaths.add(path)
      }
    }
  }
  for (const file of importFiles.value) {
    try {
      const extension = file.name.split('.').pop()?.toLowerCase() || ''
      const isArchive = ['zip', '7z', 'rar', 'tar', 'gz', 'tgz'].includes(extension)
      if (!['txt', 'hwp', 'hwpx', 'doc', 'docx', 'xlsx', 'csv'].includes(extension) && !isArchive) throw new Error('지원하지 않는 파일 형식입니다.')
      if (extension === 'xlsx' || extension === 'csv') {
        if (file.size > 32 * 1024 * 1024) throw new Error('엑셀 및 CSV 파일은 32MB 이하만 업로드할 수 있습니다.')
      } else if (isArchive) {
        if (file.size > 2 * 1024 * 1024 * 1024) throw new Error('압축파일은 2GB 이하만 업로드할 수 있습니다.')
      } else if (file.size > 50 * 1024 * 1024) {
        throw new Error('일반 문서는 50MB 이하만 업로드할 수 있습니다.')
      }
      if (isImportShared(file) && !canShareInCurrentFolder.value) throw new Error('공유 문서는 공유 폴더 안에 업로드해 주세요.')
      if (isArchive) {
        const folderId = await ensureImportFolder(file, importedFolderIds, sharedFolderPaths)
        await driveService.uploadArchive(file, {
          isShared: isImportShared(file), editorIds: isImportShared(file) ? importEditorIds.value : [], tags, folderId,
        })
        createdArchives++
        importProgress.value++
        continue
      }
      if (extension === 'xlsx' || extension === 'csv') {
        const folderId = await ensureImportFolder(file, importedFolderIds, sharedFolderPaths)
        const doc = await driveService.create({
          kind: 'excel', title: file.name.replace(/\.[^.]+$/, '').slice(0, 200), content: '',
          doc_type: 'none', is_shared: isImportShared(file), editor_ids: isImportShared(file) ? importEditorIds.value : [], tags, parent_id: null, folder_id: folderId,
        })
        try { await driveService.uploadExcel(doc.id, file) }
        catch (error) { await driveService.remove(doc.id).catch(() => undefined); throw error }
        createdExcel++
        importProgress.value++
        continue
      }
      const text = await extractDocument(file)
      if (!text.trim()) throw new Error('문서에서 내용을 추출하지 못했습니다.')
      const content = `<div style="white-space:pre-wrap">${escapeHtml(text)}</div>`
      if (content.length > 200000) throw new Error('변환한 내용이 게시물 용량을 초과합니다.')
      const folderId = await ensureImportFolder(file, importedFolderIds, sharedFolderPaths)
      await driveService.create({
        kind: 'post', title: file.name.replace(/\.[^.]+$/, '').slice(0, 200), content,
        doc_type: 'none', is_shared: isImportShared(file), editor_ids: isImportShared(file) ? importEditorIds.value : [], tags, parent_id: null, folder_id: folderId,
      })
      created++
    } catch (error) {
      importErrors.value.push(`${file.name}: ${getErrorMessage(error, error instanceof Error ? error.message : '업로드에 실패했습니다.')}`)
      failed.push(file)
    }
    importProgress.value++
  }
  importFiles.value = failed
  importSharedFiles.value = importSharedFiles.value.filter((file) => failed.includes(file))
  importing.value = false
  if (created || createdExcel || createdArchives) {
    await load()
    const summary = [created ? `${created}개 문서` : '', createdExcel ? `${createdExcel}개 엑셀 문서` : '', createdArchives ? `${createdArchives}개 압축파일` : ''].filter(Boolean).join(', ')
    $q.notify({ type: 'positive', message: `${summary}를 등록했습니다.` })
  }
  if (!failed.length) {
    importOpen.value = false
    selectedFolderName.value = ''
  }
}

async function save() {
  if (!form.value.title.trim()) return
  const tags = [...new Set(form.value.tags.map((tag) => tag.trim()).filter(Boolean))]
  if (tags.length > MAX_DRIVE_TAGS || tags.some((tag) => tag.length > 40)) {
    $q.notify({ type: 'warning', message: `태그는 ${MAX_DRIVE_TAGS}개까지, 각 40자 이내로 입력해 주세요.` })
    return
  }
  saving.value = true
  const payload = {
    kind: form.value.kind, title: form.value.title.trim(), content: form.value.content,
    doc_type: form.value.kind === 'post' ? form.value.docType : 'none',
    is_shared: form.value.isShared, editor_ids: form.value.isShared ? form.value.editorIds : [],
    tags, parent_id: form.value.parentId, folder_id: selected.value ? selected.value.folderId : currentFolderId.value,
    ...(selected.value ? { expected_version: selected.value.version } : {}),
  }
  try {
    const wasNew = !selected.value
    const savedDocument = selected.value
      ? await driveService.update(selected.value.id, payload)
      : await driveService.create(payload)
    editorOpen.value = false
    await load()
    if (wasNew && (savedDocument.kind === 'spreadsheet' || savedDocument.kind === 'excel')) {
      selected.value = savedDocument
      editSelected()
    }
    $q.notify({ type: 'positive', message: '문서를 저장했습니다.' })
  } catch (error) { $q.notify({ type: 'negative', message: getErrorMessage(error, '문서를 저장하지 못했습니다.') }) }
  finally { saving.value = false }
}

function remove() {
  if (!selected.value) return
  $q.dialog({ title: '휴지통으로 이동', message: '이 문서를 휴지통으로 이동할까요?', cancel: true, persistent: true }).onOk(() => { void deleteSelected() })
}

async function deleteSelected() {
    if (!selected.value) return
    deleting.value = true
    try {
      await driveService.remove(selected.value.id)
      editorOpen.value = false
      viewerOpen.value = false
      selected.value = null
      await Promise.all([load(), loadTrash()])
      $q.notify({ type: 'positive', message: '문서를 휴지통으로 이동했습니다.' })
    } catch (error) { $q.notify({ type: 'negative', message: getErrorMessage(error, '문서를 삭제하지 못했습니다.') }) }
    finally { deleting.value = false }
}

onMounted(() => {
  void load().then(openLinkedDocument)
  void loadEditorOptions()
})
watch(() => route.query.folder, (value) => {
  currentFolderId.value = typeof value === 'string' ? value : null
})
watch(() => route.query.document, () => { void load().then(openLinkedDocument) })
onUnmounted(() => { searchRefreshTimers.forEach(clearTimeout) })
</script>

<style scoped>
.drive-history-preview {
  max-height: 280px;
  overflow: auto;
  white-space: pre-wrap;
  overflow-wrap: anywhere;
  margin: 0;
  padding: 12px;
  border-radius: 6px;
  background: rgba(127, 127, 127, 0.08);
  font: inherit;
  font-size: 12px;
}
</style>

<style scoped>
.drive-page { --paper:#fff;--canvas:#f5f8fd;--tint:#eaf1fb;--chosen:#c5e0ff;--rule:#dce2ea;--ink:#202b3a;--muted:#536276;background:var(--canvas);color:var(--ink) }
.drive-page.night {--paper:#1c2432;--canvas:#121a26;--tint:#28374a;--chosen:#234878;--rule:#39485c;--ink:#e7eef8;--muted:#bac9df}
.drive-layout {display:grid;grid-template-columns:212px minmax(0,1fr);gap:18px;align-items:start}
.drive-sidebar {position:sticky;top:65px;min-width:0}
.drive-sidebar-nav {max-height:calc(100vh - 290px);overflow:auto}
.tree-chevron {position:absolute;left:-5px;padding:0}
.tree-node {display:flex;align-items:center;min-height:34px;border-radius:20px}
.tree-node.here,.tree-node:hover {background:var(--tint)}
.tree-node button.ellipsis {background:none;color:inherit;cursor:pointer;border:none;text-align:left;padding:5px;font-size:13px;flex:1}
.tree-node button.ellipsis .q-icon {margin-right:5px}
.drive-brand {height:56px;display:flex;align-items:center;gap:11px;font-size:21px;padding-left:12px}
.drive-create-btn {margin:16px 0 10px 6px;padding:0 21px;height:54px;font-size:15px;background:var(--paper);border-radius:16px;box-shadow:0 2px 5px #172e5030}
.drive-sidebar-nav :deep(.q-item) {border-radius:28px;min-height:40px;padding:6px 16px;margin-bottom:2px}
.drive-sidebar-nav :deep(.q-item__section--avatar) {min-width:36px}
.drive-sidebar-nav :deep(.q-icon) {font-size:21px}
.drive-sidebar-nav :deep(.q-item:nth-child(3)),.drive-sidebar-nav :deep(.q-item:last-child){margin-top:14px}
.drive-sidebar-nav :deep(.drive-sidebar-nav__active) {background:var(--chosen);color:var(--ink);font-weight:600}
.drive-sharing-note {padding:14px;line-height:1.6;color:var(--muted)!important}
.drive-content {min-width:0;container-type:inline-size}
.drive-search {padding:0 18px;border-radius:30px;background:var(--tint);max-width:740px;font-size:16px}
.drive-search:focus-within {background:var(--paper);box-shadow:0 2px 9px #172e5030}
.drive-surface {background:var(--paper);border-radius:22px;padding:14px 20px 0;margin-top:14px;min-height:calc(100vh - 178px)}
.drive-path,.drive-filters,.drive-actions,.advanced-search,.drive-breadcrumbs,.view-switch,.entry-name {display:flex;align-items:center;gap:10px;min-width:0}
.drive-path {justify-content:space-between;min-height:44px;margin-bottom:10px}
.drive-breadcrumbs {font-size:21px;gap:4px}
.path-link,.headings button {cursor:pointer;background:none;color:inherit;border:0;border-radius:8px;max-width:100%;padding:5px;text-align:left}
.path-link:hover,.headings button:hover {background:var(--tint)}
.view-switch {border-radius:22px;border:1px solid var(--muted);gap:0;overflow:hidden;flex-shrink:0}
.view-switch :deep(.q-btn) {width:50px;border-radius:0}
.view-switch :deep(.q-btn[aria-pressed=true]) {background:var(--chosen)}
.drive-filters,.drive-actions {min-height:44px;margin-bottom:8px;flex-wrap:wrap;gap:8px}
.drive-filters :deep(.q-field) {max-width:180px;font-size:13px}
.drive-filters :deep(.q-field__control),.drive-filters :deep(.q-field__marginal) {height:34px;min-height:34px;border-radius:9px}
.drive-actions,.advanced-search {background:var(--tint);border-radius:24px;padding:4px 10px}
.advanced-search {padding:14px;margin-bottom:12px;flex-wrap:wrap;border-radius:12px}
.advanced-search :deep(.q-field) {flex:1 1 200px}
.drive-file-browser {background:var(--paper);color:var(--ink);min-width:0;box-shadow:none}
.entries {min-height:calc(100vh - 375px);padding-bottom:70px}
.entry {display:grid;grid-template-columns:minmax(0,1fr) 18% 19% 12% 36px;gap:8px;align-items:center;padding:5px 8px;border-bottom:1px solid var(--rule);font-size:13px;min-height:50px}
.headings {font-weight:600;min-height:40px}
.file-row {cursor:default;user-select:none}
.file-row:hover {background:var(--tint)}
.file-row:focus-visible {outline:2px solid var(--q-primary);outline-offset:-2px}
.entry-name {font-size:14px;font-weight:500}
.entry-name .col {min-width:0}
.folder-icon {color:var(--muted)}
.entry-name .post {color:#4285ef}
.entry-name .excel,.entry-name .spreadsheet {color:#21a577}
.entry-name .mindmap,.entry-name .diagram {color:#a478ed}
.entry-name .archive {color:#da9524}
.avatar {display:inline-grid;place-items:center;background:#366c9e;color:white;width:24px;height:24px;border-radius:50%;margin-right:7px;font-size:12px}
.file-row .ownerName,.file-row .fileSize,.file-row .updatedAt,.meta {color:var(--muted);font-size:12px}
.tiles {display:grid;grid-template-columns:repeat(auto-fill,minmax(min(230px,100%),1fr));gap:14px;align-content:start;align-items:start;padding-top:10px}
.tiles .entry {grid-template-columns:minmax(0,1fr) 34px;border:0;background:var(--tint);padding:8px 10px;border-radius:14px;gap:8px}
.tiles .entry:has(.folder-icon) {grid-column:auto}
.tiles .entry:has(.folder-icon) + .entry:not(:has(.folder-icon)) {grid-column-start:1}
.tiles .entry :deep(.q-btn) {grid-column:2;grid-row:1}
.compact-size,.tiles .ownerName,.tiles .fileSize,.tiles .updatedAt {display:none}
.tiles .compact-size {display:block}
.tiles .entry:hover {box-shadow:inset 0 0 0 2px var(--chosen);filter:brightness(.97)}
.file-row.picked,.tiles .picked {background:var(--chosen)}
.drive-grid-empty {grid-column:1/-1;min-height:240px;display:grid;place-content:center;justify-items:center;color:var(--muted);gap:12px}
.drive-pagination {gap:12px}
.drive-pagination > .row {flex-wrap:wrap;justify-content:flex-end}
@container (max-width:760px) {
  .entry {grid-template-columns:minmax(0,1fr) 25% 36px}
  .entry .ownerName,.entry .fileSize {display:none}
  .compact-size {display:block}
}
@container (max-width:500px) {
  .entry {grid-template-columns:minmax(0,1fr) 36px}
  .entry .updatedAt {display:none}
  .drive-surface {padding:10px}
  .drive-breadcrumbs {font-size:17px}
  .drive-filters {gap:4px}
  .drive-filters :deep(.q-field) {max-width:100%;font-size:12px}
}
@media(max-width:1000px){
  .drive-layout {display:block}
  .drive-sidebar {position:static;display:flex;align-items:center;gap:10px;margin-bottom:7px}
  .folder-tree,.tree-chevron,.drive-brand,.drive-sharing-note,.drive-sidebar :deep(.q-separator) {display:none}
  .drive-create-btn {margin:0;min-width:84px;padding:0;height:42px}
  .drive-sidebar-nav {display:flex;overflow:auto;white-space:nowrap;padding:0}
  .drive-sidebar-nav :deep(.q-item) {margin:0!important;flex:none;padding:4px 12px}
}
.drive-editor { background: #fff; color: #182333; }
.drive-editor--dark { background: #192435; color: #e7edf7; }
.drive-editor__body { min-height: 0; overflow: auto; }
.drive-editor__body--post { overflow: hidden; }
.drive-post-editor { display: flex; flex-direction: column; height: 100%; min-height: 0; overflow: hidden; }
.drive-post-editor :deep(.q-editor__content) { flex: 1 1 auto; min-height: 0 !important; overflow-y: auto; }
.drive-post-view { overflow-wrap: anywhere; }
.drive-reference-dialog { width: min(760px, 100vw); height: 100vh; max-height: 100vh; border-radius: 0; background: #fff; color: #182333; }
.drive-reference-dialog--dark { background: #192435; color: #e7edf7; }
.drive-reference-body { flex: 1; min-height: 0; }
.drive-reference-list { width: 34%; min-width: 240px; overflow-y: auto; }
.drive-reference-preview { position: relative; flex: 1; min-width: 0; overflow-y: auto; padding: 20px; overflow-wrap: anywhere; }
.drive-reference-preview :deep(img) { max-width: 100%; height: auto; }
.drive-reference-dialog--dark .drive-reference-item--active { background: #263c5c; }
.drive-reference-content :deep(img) { max-width: 100%; height: auto; }
.drive-reference-content :deep(pre) { max-width: 100%; overflow-x: auto; }
.drive-import-card { width: min(620px, 95vw); max-width: 95vw; }
.drive-import-files { max-height: 240px; overflow-y: auto; }

@media (max-width: 700px) {
  .drive-pagination { align-items: flex-start; flex-direction: column; }
  .drive-pagination > .row { width: 100%; justify-content: space-between; }
  .drive-reference-body { flex-direction: column; }
  .drive-reference-list { width: 100%; min-width: 0; max-height: 34%; }
  .drive-reference-preview { min-height: 0; }
}

</style>
