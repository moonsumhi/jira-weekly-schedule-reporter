<template>
  <q-page class="bo-page q-pa-md drive-page">
    <div class="row items-center q-gutter-sm q-mb-md">
      <div>
        <div class="text-h6 text-weight-bold">협업관리</div>
        <div class="text-caption text-grey-7">내 문서를 보관하고 필요한 사람과 함께 편집하세요.</div>
      </div>
      <q-space />
    </div>

    <div class="drive-layout">
      <aside class="drive-sidebar">
        <q-btn class="drive-create-btn" color="primary" unelevated no-caps icon="add" label="신규 만들기" :disable="filter === 'trash' || !canCreateInCurrentFolder">
          <q-menu>
            <q-list style="min-width: 190px">
              <q-item clickable v-close-popup @click="openCreateFolder">
                <q-item-section avatar><q-icon name="create_new_folder" /></q-item-section>
                <q-item-section>폴더 만들기</q-item-section>
              </q-item>
              <q-separator />
              <q-item v-for="kind in createKinds" :key="kind.value" clickable v-close-popup @click="create(kind.value)">
                <q-item-section avatar><q-icon :name="kind.icon" /></q-item-section>
                <q-item-section>{{ kind.label }}</q-item-section>
              </q-item>
              <q-separator />
              <q-item clickable v-close-popup @click="openFileImport">
                <q-item-section avatar><q-icon name="upload_file" /></q-item-section>
                <q-item-section>파일 업로드</q-item-section>
              </q-item>
              <q-item clickable v-close-popup @click="openFolderImport">
                <q-item-section avatar><q-icon name="drive_folder_upload" /></q-item-section>
                <q-item-section>폴더 업로드</q-item-section>
              </q-item>
            </q-list>
          </q-menu>
        </q-btn>

        <q-list class="drive-sidebar-nav" padding>
          <q-item clickable :active="filter === 'all'" active-class="drive-sidebar-nav__active" @click="setDriveFilter('all')">
            <q-item-section avatar><q-icon name="folder_copy" /></q-item-section>
            <q-item-section>전체 문서</q-item-section>
          </q-item>
          <q-item clickable :active="filter === 'personal'" active-class="drive-sidebar-nav__active" @click="setDriveFilter('personal')">
            <q-item-section avatar><q-icon name="folder_open" /></q-item-section>
            <q-item-section>개인 문서</q-item-section>
          </q-item>
          <q-item clickable :active="filter === 'shared'" active-class="drive-sidebar-nav__active" @click="setDriveFilter('shared')">
            <q-item-section avatar><q-icon name="people_alt" /></q-item-section>
            <q-item-section>공유 문서함</q-item-section>
          </q-item>
          <q-item clickable :active="filter === 'trash'" active-class="drive-sidebar-nav__active" @click="setDriveFilter('trash')">
            <q-item-section avatar><q-icon name="delete_outline" /></q-item-section>
            <q-item-section>휴지통</q-item-section>
            <q-item-section side v-if="trashEntries.length"><q-badge color="grey-6">{{ trashEntries.length }}</q-badge></q-item-section>
          </q-item>
        </q-list>

        <q-separator />
        <div class="drive-sharing-note text-caption text-grey-7">
          공유 문서는 모든 사용자가 볼 수 있습니다. 함께 수정할 사람으로 지정된 사용자에게 편집 권한이 주어집니다.
        </div>
      </aside>

      <main class="drive-content">
        <div class="row items-center q-gutter-sm q-mb-md drive-toolbar">
          <q-input v-model="search" dense outlined clearable :placeholder="filter === 'trash' ? '휴지통 검색' : '제목·내용·태그 검색'" class="drive-search">
            <template #prepend><q-icon name="search" /></template>
          </q-input>
          <q-select v-if="filter !== 'trash'" v-model="kindFilter" dense outlined emit-value map-options :options="kindFilterOptions"
            label="문서 유형" class="drive-type-filter" />
          <q-space />
          <q-btn-toggle v-model="viewMode" dense unelevated toggle-color="primary" :options="viewOptions" aria-label="보기 방식" />
        </div>

        <div class="row items-center q-gutter-xs q-mb-sm drive-breadcrumbs">
          <template v-if="filter === 'trash'">
            <q-icon name="delete_outline" color="grey-7" />
            <span class="text-weight-medium">휴지통</span>
          </template>
          <template v-else-if="search.trim()">
            <q-btn flat dense no-caps icon="search" label="검색 결과" @click="search = ''" />
            <span class="text-caption text-grey-7">‘{{ search }}’</span>
          </template>
          <template v-else>
            <q-btn v-if="currentFolderId" flat dense no-caps icon="arrow_upward" label="상위 폴더" @click="navigateToFolder(currentFolder?.parentId ?? null)" />
            <q-btn flat dense no-caps icon="home" label="협업관리" :disable="!currentFolderId" @click="navigateToFolder(null)" />
            <template v-for="folder in folderTrail" :key="folder.id">
              <q-icon name="chevron_right" color="grey-6" />
              <q-btn flat dense no-caps :label="folder.title" :disable="folder.id === currentFolderId" @click="navigateToFolder(folder.id)" />
            </template>
          </template>
        </div>

        <q-card flat bordered class="drive-file-browser">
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

          <q-list v-else-if="viewMode === 'list'" separator>
            <q-item v-if="loading"><q-item-section><q-spinner size="24px" /></q-item-section></q-item>
            <q-item v-else-if="filteredItemCount === 0"><q-item-section class="text-grey-6 q-py-md">표시할 항목이 없습니다.</q-item-section></q-item>
            <q-item v-for="folder in pagedFolders" :key="`folder-${folder.id}`" clickable @click="search = ''; navigateToFolder(folder.id)">
              <q-menu v-if="canManageFolder(folder)" context-menu>
                <DriveFolderActions @rename="openRenameFolder(folder)" @move="openMoveFolderDialog(folder)" @remove="moveFolderToTrash(folder)" />
              </q-menu>
              <q-item-section avatar><q-icon name="folder" color="amber-8" /></q-item-section>
              <q-item-section>
                <q-item-label class="text-weight-medium">{{ folder.title }}</q-item-label>
                <q-item-label caption>폴더 · {{ folder.ownerName }} · {{ formatDate(folder.updatedAt) }}</q-item-label>
              </q-item-section>
              <q-item-section side class="row items-center no-wrap q-gutter-xs">
                <q-chip dense :color="folder.isShared ? 'blue-1' : 'grey-3'" :text-color="folder.isShared ? 'blue-9' : 'grey-9'">{{ folder.isShared ? '공유' : '개인' }}</q-chip>
                <q-btn v-if="canManageFolder(folder)" flat round dense icon="more_vert" aria-label="폴더 메뉴" @click.stop>
                  <q-menu><DriveFolderActions @rename="openRenameFolder(folder)" @move="openMoveFolderDialog(folder)" @remove="moveFolderToTrash(folder)" /></q-menu>
                </q-btn>
              </q-item-section>
            </q-item>
            <q-item v-for="doc in pagedDocuments" :key="doc.id" clickable @click="open(doc)">
              <q-menu context-menu>
                <DriveDocumentActions :can-move="doc.ownerId === String(auth.me?.id)" :can-remove="doc.ownerId === String(auth.me?.id) || !!auth.me?.isAdmin" :duplicating="duplicatingId === doc.id"
                  @duplicate="duplicateDocument(doc)" @copy-link="copyDocumentLink(doc)" @move="openMoveDialog(doc)" @remove="moveDocumentToTrash(doc)" />
              </q-menu>
              <q-item-section avatar><q-icon :name="iconFor(doc.kind)" color="primary" /></q-item-section>
              <q-item-section>
                <q-item-label class="text-weight-medium"><q-icon v-if="doc.parentId" name="subdirectory_arrow_right" />{{ doc.title }}</q-item-label>
                <q-item-label caption>파일 유형: {{ kindLabel(doc.kind) }}<template v-if="doc.kind === 'post'"> · 문서 분류: {{ documentTypeLabel(doc.docType) }}</template> · {{ doc.ownerName }} · {{ formatDate(doc.updatedAt) }}<span v-if="parentTitle(doc)"> · 상위 문서: {{ parentTitle(doc) }}</span></q-item-label>
                <q-item-label v-if="matchingExcerpt(doc)" caption>{{ matchingExcerpt(doc) }}</q-item-label>
                <q-item-label v-if="doc.tags?.length" caption><q-chip v-for="tag in doc.tags" :key="tag" dense size="sm" color="primary" text-color="white">{{ tag }}</q-chip></q-item-label>
              </q-item-section>
              <q-item-section side class="row items-center no-wrap q-gutter-xs">
                <q-chip dense :color="doc.isShared ? 'blue-1' : 'grey-3'" :text-color="doc.isShared ? 'blue-9' : 'grey-9'">{{ doc.isShared ? '공유' : '개인' }}</q-chip>
                <q-btn flat round dense icon="more_vert" aria-label="파일 메뉴" @click.stop>
                  <q-menu>
                    <DriveDocumentActions :can-move="doc.ownerId === String(auth.me?.id)" :can-remove="doc.ownerId === String(auth.me?.id) || !!auth.me?.isAdmin" :duplicating="duplicatingId === doc.id"
                      @duplicate="duplicateDocument(doc)" @copy-link="copyDocumentLink(doc)" @move="openMoveDialog(doc)" @remove="moveDocumentToTrash(doc)" />
                  </q-menu>
                </q-btn>
              </q-item-section>
            </q-item>
          </q-list>

          <div v-else class="drive-grid">
            <div v-if="loading" class="drive-grid-empty"><q-spinner size="24px" /></div>
            <div v-else-if="filteredItemCount === 0" class="drive-grid-empty text-grey-6">표시할 항목이 없습니다.</div>
            <q-card v-for="folder in pagedFolders" :key="`grid-folder-${folder.id}`" flat bordered class="drive-grid-card" clickable @click="search = ''; navigateToFolder(folder.id)">
              <q-menu v-if="canManageFolder(folder)" context-menu>
                <DriveFolderActions @rename="openRenameFolder(folder)" @move="openMoveFolderDialog(folder)" @remove="moveFolderToTrash(folder)" />
              </q-menu>
              <q-card-section class="row items-center no-wrap q-gutter-sm">
                <q-icon name="folder" color="amber-8" size="24px" />
                <div class="ellipsis text-weight-medium">{{ folder.title }}</div>
                <q-space />
                <q-btn v-if="canManageFolder(folder)" flat round dense icon="more_vert" aria-label="폴더 메뉴" @click.stop>
                  <q-menu><DriveFolderActions @rename="openRenameFolder(folder)" @move="openMoveFolderDialog(folder)" @remove="moveFolderToTrash(folder)" /></q-menu>
                </q-btn>
              </q-card-section>
              <q-card-section class="drive-grid-card__meta text-caption text-grey-7">
                <div>폴더 · {{ folder.ownerName }}</div><div>{{ formatDate(folder.updatedAt) }}</div>
                <q-chip dense size="sm" :color="folder.isShared ? 'blue-1' : 'grey-3'" :text-color="folder.isShared ? 'blue-9' : 'grey-9'">{{ folder.isShared ? '공유' : '개인' }}</q-chip>
              </q-card-section>
            </q-card>
            <q-card v-for="doc in pagedDocuments" :key="`grid-doc-${doc.id}`" flat bordered class="drive-grid-card" clickable @click="open(doc)">
              <q-menu context-menu>
                <DriveDocumentActions :can-move="doc.ownerId === String(auth.me?.id)" :can-remove="doc.ownerId === String(auth.me?.id) || !!auth.me?.isAdmin" :duplicating="duplicatingId === doc.id"
                  @duplicate="duplicateDocument(doc)" @copy-link="copyDocumentLink(doc)" @move="openMoveDialog(doc)" @remove="moveDocumentToTrash(doc)" />
              </q-menu>
              <q-card-section class="row items-center no-wrap q-gutter-sm">
                <q-icon :name="iconFor(doc.kind)" color="primary" size="24px" />
                <div class="ellipsis text-weight-medium">{{ doc.title }}</div>
                <q-space />
                <q-btn flat round dense icon="more_vert" aria-label="문서 메뉴" @click.stop>
                  <q-menu>
                    <DriveDocumentActions :can-move="doc.ownerId === String(auth.me?.id)" :can-remove="doc.ownerId === String(auth.me?.id) || !!auth.me?.isAdmin" :duplicating="duplicatingId === doc.id"
                      @duplicate="duplicateDocument(doc)" @copy-link="copyDocumentLink(doc)" @move="openMoveDialog(doc)" @remove="moveDocumentToTrash(doc)" />
                  </q-menu>
                </q-btn>
              </q-card-section>
              <q-card-section class="drive-grid-card__meta text-caption text-grey-7">
                <div>{{ kindLabel(doc.kind) }} · {{ doc.ownerName }}</div><div>{{ formatDate(doc.updatedAt) }}</div>
                <q-chip dense size="sm" :color="doc.isShared ? 'blue-1' : 'grey-3'" :text-color="doc.isShared ? 'blue-9' : 'grey-9'">{{ doc.isShared ? '공유' : '개인' }}</q-chip>
                <div v-if="matchingExcerpt(doc)" class="drive-grid-card__excerpt">{{ matchingExcerpt(doc) }}</div>
              </q-card-section>
            </q-card>
          </div>

          <div v-if="filteredItemCount" class="drive-pagination row items-center justify-between q-pa-sm">
            <div class="text-caption text-grey-7">{{ pageStart }}–{{ pageEnd }} / {{ filteredItemCount }}개</div>
            <div class="row items-center q-gutter-sm">
              <q-select v-model="rowsPerPage" dense outlined emit-value map-options :options="rowsPerPageOptions" label="페이지당" style="min-width: 118px" />
              <q-pagination v-if="pageCount > 1" v-model="listPage" :max="pageCount" :max-pages="7" direction-links boundary-links />
            </div>
          </div>
        </q-card>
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
]
const kindFilterOptions = [
  { label: '전체', value: 'all' }, { label: '엑셀', value: 'excel' }, { label: '문서', value: 'document' },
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
const filter = ref<'all' | 'personal' | 'shared' | 'trash'>('all')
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
  if (!term && (doc.folderId ?? null) !== currentFolderId.value) return false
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
  if (!term && (folder.parentId ?? null) !== currentFolderId.value) return false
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
    ...filteredFolders.value.map((item) => ({ type: 'folder' as const, item })),
    ...filteredDocuments.value.map((item) => ({ type: 'document' as const, item })),
  ]
  if (rowsPerPage.value === 0) return entries
  const start = (listPage.value - 1) * rowsPerPage.value
  return entries.slice(start, start + rowsPerPage.value)
})
const pagedFolders = computed(() => pageEntries.value
  .filter((entry): entry is Extract<(typeof pageEntries.value)[number], { type: 'folder' }> => entry.type === 'folder')
  .map((entry) => entry.item))
const pagedDocuments = computed(() => pageEntries.value
  .filter((entry): entry is Extract<(typeof pageEntries.value)[number], { type: 'document' }> => entry.type === 'document')
  .map((entry) => entry.item))
const pagedTrashEntries = computed(() => rowsPerPage.value === 0
  ? trashEntries.value
  : trashEntries.value.slice((listPage.value - 1) * rowsPerPage.value, listPage.value * rowsPerPage.value))
watch([filter, kindFilter, search, currentFolderId, rowsPerPage], () => {
  listPage.value = 1
})
watch(pageCount, (maxPage) => {
  if (listPage.value > maxPage) listPage.value = maxPage
})
function setDriveFilter(value: 'all' | 'personal' | 'shared' | 'trash') {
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
.drive-layout { display: grid; grid-template-columns: 224px minmax(0, 1fr); gap: 20px; align-items: start; }
.drive-sidebar { position: sticky; top: 16px; min-width: 0; padding: 10px; border: 1px solid rgba(128, 142, 162, .22); border-radius: 18px; }
.drive-create-btn { width: 100%; min-height: 48px; justify-content: flex-start; border-radius: 14px; padding-inline: 16px; }
.drive-sidebar-nav { padding-inline: 0; }
.drive-sidebar-nav :deep(.q-item) { min-height: 44px; border-radius: 12px; margin-block: 3px; }
.drive-sidebar-nav :deep(.drive-sidebar-nav__active) { background: color-mix(in srgb, var(--q-primary) 13%, transparent); color: var(--q-primary); font-weight: 600; }
.drive-sharing-note { padding: 14px 8px 6px; line-height: 1.55; }
.drive-content { min-width: 0; }
.drive-toolbar { flex-wrap: nowrap; }
.drive-search { flex: 1 1 420px; min-width: 160px; max-width: 720px; }
.drive-breadcrumbs { min-height: 40px; }
.drive-file-browser { min-width: 0; overflow: hidden; border-radius: 16px; }
.drive-grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); gap: 12px; padding: 16px; }
.drive-grid-card { min-width: 0; min-height: 142px; overflow: hidden; border-radius: 12px; transition: border-color .15s ease, box-shadow .15s ease, transform .15s ease; }
.drive-grid-card:hover { border-color: var(--q-primary); box-shadow: 0 3px 12px rgba(40, 70, 110, .12); transform: translateY(-1px); }
.drive-grid-card__meta { display: flex; flex-direction: column; align-items: flex-start; gap: 5px; padding-top: 0; }
.drive-grid-card__excerpt { display: -webkit-box; overflow: hidden; -webkit-box-orient: vertical; -webkit-line-clamp: 2; }
.drive-grid-empty { grid-column: 1 / -1; min-height: 100px; display: grid; place-items: center; }
.drive-type-filter { width: 190px; min-width: 190px; }
.drive-pagination { gap: 12px; }
.drive-pagination > .row { flex-wrap: wrap; justify-content: flex-end; }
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
  .drive-layout { display: block; }
  .drive-sidebar { position: static; display: grid; grid-template-columns: 1fr; gap: 6px; margin-bottom: 14px; padding: 8px; }
  .drive-create-btn { width: auto; }
  .drive-sidebar-nav { display: flex; gap: 4px; padding: 0; }
  .drive-sidebar-nav :deep(.q-item) { flex: 1; justify-content: center; padding-inline: 8px; }
  .drive-sidebar-nav :deep(.q-item__section--main) { flex: 0 1 auto; }
  .drive-sharing-note { display: none; }
  .drive-toolbar { flex-wrap: wrap; }
  .drive-search { flex: 1 1 100%; max-width: none; }
  .drive-grid { grid-template-columns: repeat(auto-fill, minmax(170px, 1fr)); gap: 8px; padding: 10px; }
  .drive-grid-card { min-height: 130px; }
  .drive-type-filter { width: 100%; min-width: 0; }
  .drive-pagination { align-items: flex-start; flex-direction: column; }
  .drive-pagination > .row { width: 100%; justify-content: space-between; }
  .drive-reference-body { flex-direction: column; }
  .drive-reference-list { width: 100%; min-width: 0; max-height: 34%; }
  .drive-reference-preview { min-height: 0; }
}

</style>
