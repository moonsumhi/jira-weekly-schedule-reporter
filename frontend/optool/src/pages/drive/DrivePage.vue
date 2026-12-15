<template>
  <q-page class="bo-page q-pa-md">
    <div class="row items-center q-gutter-sm q-mb-md">
      <div>
        <div class="text-h6 text-weight-bold">협업관리</div>
        <div class="text-caption text-grey-7">내 문서를 보관하고 필요한 사람과 함께 편집하세요.</div>
      </div>
      <q-space />
      <q-btn flat icon="hub" label="지식 그래프" @click="showGraph" />
      <q-btn flat icon="delete_sweep" :label="auth.me?.isAdmin ? '삭제 요청 관리' : '내 삭제 요청'" @click="showDeletionRequests">
        <q-badge v-if="auth.me?.isAdmin && pendingDeletionCount" color="negative" floating>{{ pendingDeletionCount }}</q-badge>
      </q-btn>
      <q-btn outline color="primary" icon="upload_file" label="문서 업로드" @click="importOpen = true" />
      <q-btn color="primary" icon="add" label="신규">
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
          </q-list>
        </q-menu>
      </q-btn>
    </div>

    <div class="row q-gutter-sm q-mb-md">
      <q-btn-toggle v-model="filter" unelevated toggle-color="primary" :options="filterOptions" />
      <q-select v-model="kindFilter" dense outlined emit-value map-options :options="kindFilterOptions"
        label="파일 유형" class="drive-type-filter" />
      <q-input v-model="search" dense outlined clearable placeholder="제목·내용·태그·문서 유형 검색" class="col-12 col-sm-4">
        <template #prepend><q-icon name="search" /></template>
      </q-input>
    </div>

    <div class="row items-center q-gutter-xs q-mb-sm">
      <q-btn flat dense no-caps icon="home" label="협업관리" :disable="!currentFolderId" @click="currentFolderId = null" />
      <template v-for="folder in folderTrail" :key="folder.id">
        <q-icon name="chevron_right" color="grey-6" />
        <q-btn flat dense no-caps :label="folder.title" :disable="folder.id === currentFolderId" @click="currentFolderId = folder.id" />
      </template>
    </div>

    <q-card flat bordered>
      <q-list separator>
        <q-item v-if="loading"><q-item-section><q-spinner size="24px" /></q-item-section></q-item>
        <q-item v-else-if="filteredItemCount === 0"><q-item-section class="text-grey-6 q-py-md">표시할 항목이 없습니다.</q-item-section></q-item>
        <q-item v-for="folder in pagedFolders" :key="`folder-${folder.id}`" clickable @click="currentFolderId = folder.id">
          <q-item-section avatar><q-icon name="folder" color="amber-8" /></q-item-section>
          <q-item-section>
            <q-item-label class="text-weight-medium">{{ folder.title }}</q-item-label>
            <q-item-label caption>폴더 · {{ folder.ownerName }} · {{ formatDate(folder.updatedAt) }}</q-item-label>
          </q-item-section>
          <q-item-section side class="row items-center no-wrap q-gutter-xs">
            <q-chip dense :color="folder.isShared ? 'blue-1' : 'grey-3'" :text-color="folder.isShared ? 'blue-9' : 'grey-9'">{{ folder.isShared ? '공유' : '개인' }}</q-chip>
            <q-btn flat round dense icon="delete_outline" color="negative" aria-label="폴더 삭제 요청" :loading="folderDeletingId === folder.id" @click.stop="requestFolderDeletion(folder)">
              <q-tooltip>{{ auth.me?.isAdmin ? '폴더 삭제' : '삭제 요청' }}</q-tooltip>
            </q-btn>
          </q-item-section>
        </q-item>
        <q-item v-for="doc in pagedDocuments" :key="doc.id" clickable @click="open(doc)">
          <q-item-section avatar><q-icon :name="iconFor(doc.kind)" color="primary" /></q-item-section>
          <q-item-section>
            <q-item-label class="text-weight-medium"><q-icon v-if="doc.parentId" name="subdirectory_arrow_right" />{{ doc.title }}</q-item-label>
            <q-item-label caption>파일 유형: {{ kindLabel(doc.kind) }}<template v-if="doc.kind === 'post'"> · 문서 분류: {{ documentTypeLabel(doc.docType) }}</template> · {{ doc.ownerName }} · {{ formatDate(doc.updatedAt) }}<span v-if="parentTitle(doc)"> · 상위 문서: {{ parentTitle(doc) }}</span></q-item-label>
            <q-item-label v-if="matchingExcerpt(doc)" caption>{{ matchingExcerpt(doc) }}</q-item-label>
            <q-item-label v-if="doc.tags?.length" caption><q-chip v-for="tag in doc.tags" :key="tag" dense size="sm" color="primary" text-color="white">{{ tag }}</q-chip></q-item-label>
          </q-item-section>
          <q-item-section side class="row items-center no-wrap q-gutter-xs">
            <q-chip dense :color="doc.isShared ? 'blue-1' : 'grey-3'" :text-color="doc.isShared ? 'blue-9' : 'grey-9'">{{ doc.isShared ? '공유' : '개인' }}</q-chip>
            <q-btn v-if="doc.ownerId === String(auth.me?.id)" flat round dense icon="drive_file_move" aria-label="폴더 이동" @click.stop="openMoveDialog(doc)">
              <q-tooltip>폴더 이동</q-tooltip>
            </q-btn>
          </q-item-section>
        </q-item>
      </q-list>
      <div v-if="filteredItemCount" class="drive-pagination row items-center justify-between q-pa-sm">
        <div class="text-caption text-grey-7">
          {{ pageStart }}–{{ pageEnd }} / {{ filteredItemCount }}개
        </div>
        <div class="row items-center q-gutter-sm">
          <q-select
            v-model="rowsPerPage"
            dense
            outlined
            emit-value
            map-options
            :options="rowsPerPageOptions"
            label="페이지당"
            style="min-width: 118px"
          />
          <q-pagination
            v-if="pageCount > 1"
            v-model="listPage"
            :max="pageCount"
            :max-pages="7"
            direction-links
            boundary-links
          />
        </div>
      </div>
    </q-card>

    <q-dialog v-model="folderDialogOpen" persistent>
      <q-card style="width: min(520px, 94vw)">
        <q-card-section class="text-h6">폴더 만들기</q-card-section>
        <q-card-section class="q-gutter-md">
          <q-input v-model="folderTitle" outlined autofocus maxlength="200" label="폴더 이름 *" @keyup.enter="createFolder" />
          <q-toggle v-model="folderIsShared" label="공유 폴더" @update:model-value="onFolderShareChange" />
          <q-select v-if="folderIsShared" v-model="folderEditorIds" dense outlined use-input multiple use-chips emit-value map-options
            :options="folderUserOptions" label="함께 볼 사람" input-debounce="250" @filter="filterFolderUsers" />
          <div v-if="currentFolderId" class="text-caption text-grey-7">상위 폴더: {{ currentFolder?.title }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="만들기" :loading="folderSaving" :disable="!folderTitle.trim()" @click="createFolder" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="moveDialogOpen" persistent>
      <q-card style="width: min(520px, 94vw)">
        <q-card-section class="text-h6">문서 폴더 이동</q-card-section>
        <q-card-section>
          <div class="q-mb-md">{{ movingDocument?.title }}</div>
          <q-select v-model="moveTargetFolderId" outlined emit-value map-options :options="moveFolderOptions" label="이동할 폴더" />
          <div v-if="movingDocument?.isShared" class="text-caption text-grey-7 q-mt-sm">공유 문서는 모든 편집자가 접근할 수 있는 공유 폴더로만 이동할 수 있습니다.</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="취소" v-close-popup />
          <q-btn color="primary" label="이동" :loading="moving" :disable="moveTargetFolderId === (movingDocument?.folderId ?? null)" @click="moveDocument" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="deletionRequestsOpen">
      <q-card class="drive-delete-requests" :class="{ 'drive-editor--dark': $q.dark.isActive }">
        <q-card-section class="row items-center">
          <div class="text-h6">{{ auth.me?.isAdmin ? '협업관리 삭제 요청' : '내 삭제 요청' }}</div>
          <q-space />
          <q-btn flat round dense icon="refresh" aria-label="새로고침" :loading="deletionRequestsLoading" @click="loadDeletionRequests" />
          <q-btn flat round dense icon="close" aria-label="닫기" v-close-popup />
        </q-card-section>
        <q-separator />
        <q-card-section class="drive-delete-requests__body">
          <div v-if="deletionRequestsLoading" class="row justify-center q-pa-lg"><q-spinner /></div>
          <q-list v-else-if="deletionRequests.length" separator>
            <q-item v-for="request in deletionRequests" :key="request.id" class="q-py-md">
              <q-item-section>
                <q-item-label class="text-weight-medium">{{ request.targetTitle }}</q-item-label>
                <q-item-label caption>{{ request.targetType === 'folder' ? '폴더' : '문서' }} · {{ request.requesterName }} · {{ formatDate(request.createdAt) }}</q-item-label>
                <q-item-label class="q-mt-sm" style="white-space: pre-wrap">삭제 사유: {{ request.reason }}</q-item-label>
              </q-item-section>
              <q-item-section side top>
                <div class="column items-end q-gutter-xs">
                  <q-chip dense :color="request.status === 'pending' ? 'amber-2' : request.status === 'approved' ? 'green-2' : 'grey-4'" text-color="grey-10">
                    {{ request.status === 'pending' ? '대기' : request.status === 'approved' ? '승인' : '반려' }}
                  </q-chip>
                  <div v-if="auth.me?.isAdmin && request.status === 'pending'" class="row q-gutter-xs">
                    <q-btn dense flat color="positive" label="승인·삭제" :loading="reviewingRequestId === request.id" @click="reviewDeletionRequest(request, 'approve')" />
                    <q-btn dense flat color="negative" label="반려" :loading="reviewingRequestId === request.id" @click="reviewDeletionRequest(request, 'reject')" />
                  </div>
                </div>
              </q-item-section>
            </q-item>
          </q-list>
          <div v-else class="text-grey-6 text-center q-pa-lg">삭제 요청이 없습니다.</div>
        </q-card-section>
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
          <q-chip dense>{{ selected.isShared ? '공유' : '개인' }}</q-chip>
          <q-chip v-for="tag in selected.tags" :key="tag" dense>{{ tag }}</q-chip>
        </q-card-section>
        <q-card-section class="col drive-editor__body">
          <div v-if="selected.kind === 'post'" class="drive-post-view" v-html="safePostContent" />
          <DriveSpreadsheetEditor v-else-if="selected.kind === 'spreadsheet'" :document-id="selected.id" :editable="false" @changed="scheduleLoad" />
          <DriveExcelEditor v-else-if="selected.kind === 'excel'" :document-id="selected.id" :view-only="!canEdit" :auto-open="true" @closed="scheduleLoad" />
          <VisualDocumentEditor v-else :model-value="selected.content" :kind="selected.kind" readonly />
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn flat color="negative" icon="delete_outline" :label="auth.me?.isAdmin ? '삭제' : '삭제 요청'"
            :loading="deleting" @click="remove" />
          <q-btn flat label="닫기" @click="viewerOpen = false" />
          <q-btn v-if="canEdit" color="primary" icon="edit" :label="selected.kind === 'excel' ? '기본정보 수정' : '수정'" @click="editSelected" />
        </q-card-actions>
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
            <span class="text-caption text-grey-7">{{ form.isShared ? '지정한 사람과 함께 수정' : '나만 볼 수 있음' }}</span>
          </div>
          <div v-if="form.isShared" class="col-12">
            <q-select v-model="form.editorIds" dense outlined use-input multiple use-chips emit-value map-options
              :disable="!isOwner" :options="userOptions" label="함께 수정할 사람" input-debounce="250" @filter="filterUsers" />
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
          <VisualDocumentEditor v-else v-model="form.content" :kind="form.kind" />
        </q-card-section>
        <q-separator />
        <q-card-actions align="right" class="q-pa-md">
          <q-btn v-if="selected && (canEdit || auth.me?.isAdmin)" flat color="negative" icon="delete_outline"
            :label="auth.me?.isAdmin ? '삭제' : '삭제 요청'" :loading="deleting" @click="remove" />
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
          <div class="text-h6">문서를 게시물로 업로드</div>
          <div class="text-caption text-grey-7">TXT·HWP·HWPX·DOC·DOCX는 문서로 변환하고 XLSX는 편집 가능한 엑셀 문서로 등록합니다. 일반 문서는 파일당 최대 50MB, 엑셀은 32MB, 한 번에 최대 {{ MAX_IMPORT_FILES }}개</div>
        </q-card-section>
        <q-card-section class="q-pt-none">
          <q-file v-model="importFiles" outlined multiple append use-chips accept=".txt,.hwp,.hwpx,.doc,.docx,.xlsx"
            label="문서 파일 선택" :disable="importing" />
          <div v-if="importFiles.length" class="q-mt-md">
            <div class="row items-center q-mb-xs">
              <span class="text-subtitle2">파일별 공개 범위</span>
              <q-space />
              <q-btn flat dense label="모두 개인" :disable="importing" @click="importSharedFiles = []" />
              <q-btn flat dense label="모두 공유" :disable="importing" @click="importSharedFiles = [...importFiles]" />
            </div>
            <q-list bordered separator class="drive-import-files">
              <q-item v-for="file in importFiles" :key="`${file.name}-${file.size}-${file.lastModified}`" dense>
                <q-item-section>{{ file.name }}</q-item-section>
                <q-item-section side>
                  <q-toggle :model-value="isImportShared(file)" :label="isImportShared(file) ? '공유' : '개인'"
                    :disable="importing" @update:model-value="setImportShared(file, $event)" />
                </q-item-section>
              </q-item>
            </q-list>
          </div>
          <q-select v-if="importFiles.some(isImportShared)" v-model="importEditorIds" outlined dense multiple use-input use-chips emit-value map-options class="q-mt-md"
            :options="importUserOptions" input-debounce="250" label="함께 수정할 사람" :disable="importing" @filter="filterImportUsers" />
          <q-select v-model="importTags" class="q-mt-md" outlined dense multiple use-input use-chips new-value-mode="add-unique"
            label="태그 (선택)" :hint="`업로드하는 모든 게시물에 적용됩니다. 최대 ${MAX_DRIVE_TAGS}개, 각 40자 이내`" :disable="importing" />
          <div v-if="importing" class="text-caption q-mt-sm">{{ importProgress }} / {{ importFiles.length }}개 처리 중</div>
          <div v-for="error in importErrors" :key="error" class="text-negative text-caption q-mt-sm">{{ error }}</div>
        </q-card-section>
        <q-card-actions align="right">
          <q-btn flat label="닫기" :disable="importing" @click="importOpen = false" />
          <q-btn color="primary" label="업로드" :loading="importing" :disable="!importFiles.length" @click="importDocuments" />
        </q-card-actions>
      </q-card>
    </q-dialog>

    <q-dialog v-model="graphOpen" maximized>
      <q-card class="column no-wrap drive-editor" :class="{ 'drive-editor--dark': $q.dark.isActive }">
        <q-card-section class="row items-center q-gutter-sm">
          <q-icon name="hub" color="primary" size="24px" /><div class="text-h6">지식 그래프</div>
          <q-space />
          <q-checkbox dense :model-value="graphSkipAnimation" label="애니메이션 생략" @update:model-value="setGraphSkipAnimation" />
          <q-checkbox dense v-model="graphStructureVisible" label="문서 구조 보기" />
          <q-btn flat round icon="close" aria-label="닫기" @click="graphOpen = false" />
        </q-card-section>
        <q-separator />
        <q-card-section class="row items-center q-gutter-md">
          <q-input v-model="graphSearch" outlined dense clearable label="제목·내용·태그·문서 유형 검색" class="col-12 col-sm-4" />
          <span class="text-caption">상위 문서와 공통 태그로 연결됩니다. 빈 공간을 끌어 이동하고 휠로 확대할 수 있습니다.</span>
          <q-chip v-if="graphSelectedTag" dense removable color="primary" text-color="white" @remove="graphSelectedTag = null">
            #{{ graphSelectedTag }} 태그 강조
          </q-chip>
          <q-space /><q-btn flat icon="center_focus_strong" label="초기화" @click="resetGraphView" />
          <q-btn flat icon="remove" @click="graphZoom = Math.max(0.4, graphZoom - 0.2)" />
          <span>{{ Math.round(graphZoom * 100) }}%</span>
          <q-btn flat icon="add" @click="graphZoom = Math.min(3, graphZoom + 0.2)" />
        </q-card-section>
        <q-card-section class="col drive-graph-layout row no-wrap q-pa-none">
          <aside v-if="graphStructureVisible" class="drive-graph-structure col-auto">
            <div class="q-pa-md">
              <div class="text-subtitle1 text-weight-medium">문서 구조</div>
              <div class="text-caption text-grey-6">폴더 안의 문서를 확인하고 선택할 수 있습니다.</div>
              <q-input v-model="graphStructureSearch" class="q-mt-sm" dense outlined clearable label="폴더·문서 찾기" />
            </div>
            <q-separator />
            <div class="drive-graph-structure__tree">
              <q-tree v-if="graphStructureNodes.length" :nodes="graphStructureNodes" node-key="id" dense default-expand-all
                :filter="graphStructureSearch" :selected="graphStructureSelected" selection="single"
                @update:selected="selectGraphStructureNode" />
              <div v-else class="text-caption text-grey-6 q-pa-md">표시할 폴더와 문서가 없습니다.</div>
            </div>
          </aside>
          <div class="col drive-graph-scroll q-pa-none">
            <div v-if="!graphNodes.length" class="text-center q-pa-xl text-grey-6">표시할 문서가 없습니다.</div>
            <svg v-else class="drive-graph-canvas" :class="{ 'drive-graph-canvas--skip-animation': graphSkipAnimation }" viewBox="0 0 1200 800" role="img" aria-label="협업관리 지식 그래프"
              @pointerdown="startGraphPan" @pointermove="moveGraphPan" @pointerup="endGraphPan" @pointercancel="endGraphPan" @wheel.prevent="zoomGraphWheel">
            <g :transform="graphTransform">
              <line v-for="(edge, index) in graphEdges" :key="`${graphAnimationKey}-${edge.key}`" class="drive-graph-edge"
                :class="{ 'drive-graph-edge--dimmed': edge.dimmed }"
                :x1="edge.x1" :y1="edge.y1" :x2="edge.x2" :y2="edge.y2"
                :stroke="edge.dimmed ? ($q.dark.isActive ? '#566273' : '#c2c8d1') : edge.parent ? ($q.dark.isActive ? '#c0cee2' : '#536781') : graphTagColor(edge.tag || '')" :stroke-width="edge.parent ? 1.8 : 2"
                :stroke-dasharray="edge.parent ? '6 4' : undefined"
                :style="{ '--graph-edge-opacity': edge.dimmed ? 0.1 : edge.parent ? 0.7 : 0.88, '--graph-edge-delay': `${graphNodesAnimationEnd + 1200 + index * graphEdgeStaggerMs}ms` }" />
              <line v-for="(edge, index) in graphEdges" :key="`draw-${graphAnimationKey}-${edge.key}`" class="drive-graph-edge-draw"
                :class="{ 'drive-graph-edge-draw--dimmed': edge.dimmed }"
                pathLength="1" :x1="edge.x1" :y1="edge.y1" :x2="edge.x2" :y2="edge.y2"
                :stroke="edge.dimmed ? ($q.dark.isActive ? '#566273' : '#c2c8d1') : edge.parent ? ($q.dark.isActive ? '#c0cee2' : '#536781') : graphTagColor(edge.tag || '')" :stroke-width="edge.parent ? 1.8 : 2"
                :style="{ '--graph-edge-delay': `${graphNodesAnimationEnd + 1200 + index * graphEdgeStaggerMs}ms` }" />
              <g v-for="(node, index) in graphNodes" :key="`${graphAnimationKey}-${node.id}`" class="drive-graph-flight"
                :transform="graphSkipAnimation ? undefined : `translate(${600 - node.x} ${400 - node.y})`">
                <animateTransform v-if="!graphSkipAnimation" attributeName="transform" attributeType="XML" type="translate"
                  :values="`${600 - node.x} ${400 - node.y}; ${(600 - node.x) * 0.035} ${(400 - node.y) * 0.035}; ${-(600 - node.x) * 0.022} ${-(400 - node.y) * 0.022}; 0 0`"
                  :begin="`${index * graphNodeStaggerMs + graphNodePopMs - 40}ms`" :dur="`${graphNodeTravelMs}ms`"
                  keyTimes="0;0.82;0.93;1" keySplines=".18 .72 .24 1;.55 0 .8 .4;.2 .72 .3 1"
                  calcMode="spline" fill="freeze" />
                <g class="drive-graph-node-pop" :class="{ 'drive-graph-node--dimmed': graphNodeDimmed(node), 'drive-graph-node--tag': node.kind === 'tag', 'drive-graph-node--selected': graphNodeSelected(node) }"
                  :style="{ '--graph-pop-delay': `${index * graphNodeStaggerMs}ms` }"
                  :role="node.kind === 'tag' ? 'button' : undefined"
                  :tabindex="node.kind === 'tag' && !graphNodeDimmed(node) ? 0 : undefined"
                  :aria-label="node.kind === 'tag' ? `${graphNodeTooltip(node)} 태그 문서 강조` : undefined"
                  @pointerdown.stop @click="handleGraphNodeClick(node)" @keydown="handleGraphNodeKeydown($event, node)">
                  <g class="drive-graph-node-impact" :style="{ '--graph-impact-delay': `${index * graphNodeStaggerMs + graphNodePopMs + graphNodeTravelMs - 180}ms` }">
                    <circle :cx="node.x" :cy="node.y" :r="node.radius" :fill="graphNodeDimmed(node) ? ($q.dark.isActive ? '#566273' : '#c2c8d1') : graphNodeColor(node)" :fill-opacity="node.kind === 'tag' ? 0.95 : ($q.dark.isActive ? 0.85 : 0.72)" :stroke="graphNodeDimmed(node) ? ($q.dark.isActive ? '#566273' : '#c2c8d1') : graphNodeColor(node)" :stroke-width="graphNodeSelected(node) ? 4 : 2">
                      <title v-if="!graphNodeDimmed(node)">{{ graphNodeTooltip(node) }}</title>
                    </circle>
                    <text v-if="node.labelVisible" :x="node.labelX" :y="node.labelY" :text-anchor="node.labelAnchor" :fill="graphNodeDimmed(node) ? ($q.dark.isActive ? '#758196' : '#9299a5') : ($q.dark.isActive ? '#e7edf7' : '#243247')">{{ graphNodeLabel(node) }}<title v-if="!graphNodeDimmed(node)">{{ graphNodeTooltip(node) }}</title></text>
                  </g>
                </g>
              </g>
            </g>
            </svg>
          </div>
        </q-card-section>
        <q-card-section class="row items-center q-gutter-md q-py-sm text-caption">
          <span><i class="drive-graph-legend" style="--legend-color:#4f83e6" />게시물</span>
          <span><i class="drive-graph-legend" style="--legend-color:#a475e8" />마인드맵</span>
          <span><i class="drive-graph-legend" style="--legend-color:#e0a340" />다이어그램</span>
          <span v-for="tag in graphTagLegend" :key="`tag-legend-${tag}`"><i class="drive-graph-legend" :style="{ '--legend-color': graphTagColor(tag) }" />{{ tag }}</span>
          <span v-if="graphTagLegendOverflowCount" class="text-grey-6">외 {{ graphTagLegendOverflowCount }}개 태그도 색상으로 구분</span>
          <span class="text-grey-6">실선: 태그와 게시물 연결(태그별 색상) · 점선: 상위 문서</span>
        </q-card-section>
      </q-card>
    </q-dialog>
  </q-page>
</template>

<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import DOMPurify from 'dompurify'
import { marked } from 'marked'
import { useQuasar } from 'quasar'
import { getErrorMessage } from 'src/utils/http/error'
import { api } from 'boot/axios'
import { searchMentionUsers } from 'src/services/mention'
import { driveService, type DriveDeletionRequest, type DriveDocument, type DriveDocumentTypeOption, type DriveFolder, type DriveKind, type DrivePostPreset } from 'src/services/drive'
import { useAuthStore } from 'stores/auth'
import VisualDocumentEditor from 'src/components/drive/VisualDocumentEditor.vue'
import DriveSpreadsheetEditor from 'src/components/drive/DriveSpreadsheetEditor.vue'
import DriveExcelEditor from 'src/components/drive/DriveExcelEditor.vue'
import { createVisualDocument, parseVisualDocument, serializeVisualDocument } from 'src/components/drive/visualDocument'

const $q = useQuasar()
const auth = useAuthStore()
const kinds: { value: DriveKind; label: string; icon: string }[] = [
  { value: 'post', label: '문서', icon: 'article' },
  { value: 'mindmap', label: '마인드맵', icon: 'account_tree' },
  { value: 'diagram', label: '다이어그램', icon: 'schema' },
  { value: 'spreadsheet', label: '공동 편집 표', icon: 'grid_on' },
  { value: 'excel', label: '엑셀', icon: 'table_chart' },
]
const createKinds = kinds.filter((kind) => kind.value !== 'spreadsheet')
const filterOptions = [
  { label: '전체', value: 'all' }, { label: '개인', value: 'personal' }, { label: '공유', value: 'shared' },
]
const kindFilterOptions = [
  { label: '전체', value: 'all' }, { label: '엑셀', value: 'excel' }, { label: '문서', value: 'document' },
  { label: '마인드맵', value: 'mindmap' }, { label: '다이어그램', value: 'diagram' },
]
const documents = ref<DriveDocument[]>([])
const folders = ref<DriveFolder[]>([])
const listPage = ref(1)
const rowsPerPage = ref(15)
const rowsPerPageOptions = [
  { label: '15개', value: 15 },
  { label: '30개', value: 30 },
  { label: '100개', value: 100 },
  { label: '전체', value: 0 },
]
const currentFolderId = ref<string | null>(null)
const folderDialogOpen = ref(false)
const folderSaving = ref(false)
const folderDeletingId = ref<string | null>(null)
const folderTitle = ref('')
const folderIsShared = ref(false)
const folderEditorIds = ref<string[]>([])
const folderUserOptions = ref<{ label: string; value: string }[]>([])
const deletionRequestsOpen = ref(false)
const deletionRequestsLoading = ref(false)
const deletionRequests = ref<DriveDeletionRequest[]>([])
const reviewingRequestId = ref<string | null>(null)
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
const pendingDeletionCount = computed(() => deletionRequests.value.filter((request) => request.status === 'pending').length)
const editorOpen = ref(false)
const viewerOpen = ref(false)
const graphOpen = ref(false)
const graphAnimationKey = ref(0)
const graphSkipAnimation = ref(false)
const graphStructureVisible = ref(false)
const graphPreferenceUserId = computed(() => String(auth.me?.id ?? ''))
watch(graphPreferenceUserId, (userId) => {
  if (!userId) {
    graphSkipAnimation.value = false
    return
  }
  try {
    graphSkipAnimation.value = localStorage.getItem(`drive-graph-skip-animation:${userId}`) === 'true'
  } catch {
    graphSkipAnimation.value = false
  }
}, { immediate: true })
function setGraphSkipAnimation(value: boolean | string | number | null) {
  const skip = value === true
  graphSkipAnimation.value = skip
  const userId = graphPreferenceUserId.value
  if (!userId) return
  try {
    localStorage.setItem(`drive-graph-skip-animation:${userId}`, String(skip))
  } catch {
    // Keep the in-memory preference for this session when browser storage is unavailable.
  }
}
const graphSearch = ref('')
const graphStructureSearch = ref('')
const graphStructureSelected = ref<string | null>(null)
const graphSelectedTag = ref<string | null>(null)
const graphZoom = ref(1)
const graphPan = ref({ x: 0, y: 0 })
const graphPointer = ref<{ id: number; x: number; y: number; panX: number; panY: number } | null>(null)
const graphTransform = computed(() => `translate(${600 + graphPan.value.x} ${400 + graphPan.value.y}) scale(${graphZoom.value}) translate(-600 -400)`)
const importOpen = ref(false)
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
const filter = ref('all')
const search = ref('')
const userOptions = ref<{ label: string; value: string }[]>([])
const form = ref<{ kind: DriveKind; title: string; content: string; docType: string; isShared: boolean; editorIds: string[]; tags: string[]; parentId: string | null }>({ kind: 'post', title: '', content: '', docType: 'none', isShared: false, editorIds: [], tags: [], parentId: null })
const parentOptions = ref<{ label: string; value: string }[]>([])
const personalReferenceId = ref<string | null>(null)
const personalReferenceSearch = ref('')
const personalReferenceOpen = ref(false)
const isOwner = computed(() => !selected.value || selected.value.ownerId === String(auth.me?.id))
const canEdit = computed(() => !!selected.value && (isOwner.value || selected.value.editorIds.includes(String(auth.me?.id))))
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
  if ((doc.folderId ?? null) !== currentFolderId.value) return false
  if (filter.value === 'personal' && doc.isShared) return false
  if (filter.value === 'shared' && !doc.isShared) return false
  if (kindFilter.value === 'excel' && !['excel', 'spreadsheet'].includes(doc.kind)) return false
  if (kindFilter.value === 'document' && doc.kind !== 'post') return false
  if (kindFilter.value === 'mindmap' && doc.kind !== 'mindmap') return false
  if (kindFilter.value === 'diagram' && doc.kind !== 'diagram') return false
  return matchesDocument(doc, normalizeSearch(search.value || ''))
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
  if ((folder.parentId ?? null) !== currentFolderId.value) return false
  if (filter.value === 'personal' && folder.isShared) return false
  if (filter.value === 'shared' && !folder.isShared) return false
  return !normalizeSearch(search.value || '') || normalizeSearch(folder.title).includes(normalizeSearch(search.value))
}))
const filteredItemCount = computed(() => filteredFolders.value.length + filteredDocuments.value.length)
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
watch([filter, kindFilter, search, currentFolderId, rowsPerPage], () => {
  listPage.value = 1
})
watch(pageCount, (maxPage) => {
  if (listPage.value > maxPage) listPage.value = maxPage
})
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
const moveFolderOptions = computed(() => [
  { label: '협업관리(최상위)', value: null as string | null },
  ...folders.value
    .filter((folder) => !movingDocument.value?.isShared || (
      folder.isShared && movingDocument.value.editorIds.every((id) => folder.editorIds.includes(id))
    ))
    .map((folder) => ({ label: folderPath(folder), value: folder.id })),
])
const tagOptions = computed(() => [...new Set(documents.value.flatMap((doc) => doc.tags || []))])
const parentCandidates = computed(() => documents.value.filter((doc) =>
  doc.ownerId === String(auth.me?.id) && doc.id !== selected.value?.id && !isDescendant(doc, selected.value?.id ?? '')
  && (!form.value.isShared || (doc.isShared && form.value.editorIds.every((id) => doc.editorIds.includes(id))))))
type DriveStructureNode = {
  id: string
  label: string
  icon: string
  caption?: string
  children?: DriveStructureNode[]
}
const graphStructureNodes = computed<DriveStructureNode[]>(() => {
  const folderIds = new Set(folders.value.map((folder) => folder.id))
  const foldersByParent = new Map<string | null, DriveFolder[]>()
  const documentsByFolder = new Map<string | null, DriveDocument[]>()
  for (const folder of folders.value) {
    const parentId = folder.parentId && folderIds.has(folder.parentId) ? folder.parentId : null
    const children = foldersByParent.get(parentId) || []
    children.push(folder)
    foldersByParent.set(parentId, children)
  }
  for (const doc of documents.value) {
    const folderId = doc.folderId && folderIds.has(doc.folderId) ? doc.folderId : null
    const children = documentsByFolder.get(folderId) || []
    children.push(doc)
    documentsByFolder.set(folderId, children)
  }
  const processedFolders = new Set<string>()
  const buildFolderNode = (folder: DriveFolder, ancestors = new Set<string>()): DriveStructureNode => {
    processedFolders.add(folder.id)
    if (ancestors.has(folder.id)) return { id: `folder:${folder.id}`, label: folder.title, icon: 'folder', caption: '폴더 연결 오류' }
    const nextAncestors = new Set(ancestors).add(folder.id)
    const childFolders = foldersByParent.get(folder.id) || []
    const folderDocuments = documentsByFolder.get(folder.id) || []
    const children = [
      ...childFolders.map((child) => buildFolderNode(child, nextAncestors)),
      ...folderDocuments.map((doc) => buildDocumentNode(doc)),
    ].sort((a, b) => a.label.localeCompare(b.label, 'ko'))
    return {
      id: `folder:${folder.id}`,
      label: folder.title,
      icon: folder.isShared ? 'folder_shared' : 'folder',
      caption: `${childFolders.length}개 폴더 · ${folderDocuments.length}개 문서`,
      children,
    }
  }
  const buildDocumentNode = (doc: DriveDocument): DriveStructureNode => ({
    id: `document:${doc.id}`,
    label: doc.title,
    icon: iconFor(doc.kind),
    caption: `${kindLabel(doc.kind)} · ${doc.isShared ? '공유' : '개인'}`,
  })
  const rootFolders = (foldersByParent.get(null) || []).map((folder) => buildFolderNode(folder))
  const rootDocuments = documentsByFolder.get(null) || []
  const children: DriveStructureNode[] = [
    ...rootFolders,
    ...rootDocuments.map((doc) => buildDocumentNode(doc)),
  ]
  const unlinkedFolders = folders.value.filter((folder) => !processedFolders.has(folder.id))
  if (unlinkedFolders.length) {
    children.push({
      id: 'folder:unlinked', label: '연결되지 않은 폴더', icon: 'folder_off',
      caption: `${unlinkedFolders.length}개 폴더`,
      children: unlinkedFolders.map((folder) => buildFolderNode(folder)),
    })
  }
  children.sort((a, b) => a.label.localeCompare(b.label, 'ko'))
  return [{
    id: 'drive-root',
    label: '협업관리',
    icon: 'folder_open',
    caption: `${folders.value.length}개 폴더 · ${documents.value.length}개 문서`,
    children,
  }]
})
const graphDocuments = computed(() => {
  const term = normalizeSearch(graphSearch.value || '')
  if (!term) return documents.value.slice(0, 120)
  const matching = documents.value.filter((doc) => matchesDocument(doc, term))
  const visibleMatches = matching.slice(0, 120)
  const matchingIds = new Set(visibleMatches.map((doc) => doc.id))
  const context = documents.value.filter((doc) => !matchingIds.has(doc.id)).slice(0, Math.max(0, 120 - visibleMatches.length))
  return [...visibleMatches, ...context]
})
const allGraphTags = computed(() => [...new Set(graphDocuments.value.flatMap((doc) => doc.tags || []))].sort((a, b) => a.localeCompare(b, 'ko')))
const graphLayoutNodes = computed<GraphNode[]>(() => [
  ...graphDocuments.value.map((doc) => ({ id: graphDocumentNodeId(doc.id), kind: 'document' as const, doc, title: doc.title })),
  ...allGraphTags.value.map((tag) => ({ id: graphTagNodeId(tag), kind: 'tag' as const, tag, title: tag })),
])
const graphTagLegend = computed(() => allGraphTags.value.slice(0, 20))
const graphTagLegendOverflowCount = computed(() => Math.max(0, allGraphTags.value.length - graphTagLegend.value.length))
const graphTagColors = computed(() => {
  const tags = [...new Set(documents.value.flatMap((doc) => doc.tags || []))].sort((a, b) => a.localeCompare(b, 'ko'))
  const usedHues = new Set<number>()
  const colors = new Map<string, string>()
  tags.forEach((tag, index) => {
    let hash = 0
    for (const char of tag) hash = (hash * 31 + char.charCodeAt(0)) | 0
    let hue = (hash >>> 0) % 360
    for (let attempt = 0; usedHues.has(hue) && attempt < 360; attempt++) hue = (hue + 137) % 360
    usedHues.add(hue)
    const lightness = 54 + (Math.floor(index / 360) % 3) * 7
    colors.set(tag, `hsl(${hue} 74% ${lightness}%)`)
  })
  return colors
})
const graphRelations = computed(() => {
  const edges: GraphRelation[] = []
  const visibleIds = new Set(graphDocuments.value.map((doc) => doc.id))
  for (const doc of graphDocuments.value) {
    if (doc.parentId && visibleIds.has(doc.parentId)) {
      edges.push({ key: `p-${doc.id}`, source: graphDocumentNodeId(doc.parentId), target: graphDocumentNodeId(doc.id), parent: true })
    }
    for (const tag of new Set(doc.tags || [])) {
      edges.push({ key: `t-${doc.id}-${tag}`, source: graphTagNodeId(tag), target: graphDocumentNodeId(doc.id), parent: false, tag })
    }
  }
  return edges
})
const graphNodes = computed(() => layoutGraph(graphLayoutNodes.value, graphRelations.value))
const graphNodeStaggerMs = computed(() => Math.max(28, Math.min(90, 4200 / Math.max(1, graphNodes.value.length))))
const graphNodePopMs = 360
const graphNodeTravelMs = 1050
const graphNodesAnimationEnd = computed(() => Math.max(0, graphNodes.value.length - 1) * graphNodeStaggerMs.value + graphNodePopMs + graphNodeTravelMs + 280)
const graphEdges = computed(() => {
  const nodes = new Map(graphNodes.value.map((node) => [node.id, node]))
  return graphRelations.value.flatMap((edge) => {
    const source = nodes.get(edge.source), target = nodes.get(edge.target)
    if (!source || !target) return []
    const term = normalizeSearch(graphSearch.value || '')
    const searchDimmed = !!term && !(graphNodeHighlighted(source) && graphNodeHighlighted(target))
    const tagDimmed = !!graphSelectedTag.value && edge.tag !== graphSelectedTag.value
    const dimmed = searchDimmed || tagDimmed
    return [{ ...edge, dimmed, x1: source.x, y1: source.y, x2: target.x, y2: target.y }]
  })
})
const graphEdgeStaggerMs = computed(() => graphEdges.value.length ? Math.max(100, Math.min(350, 8000 / graphEdges.value.length)) : 0)
type GraphRelation = { key: string; source: string; target: string; parent: boolean; tag?: string }
type GraphNode = { id: string; kind: 'document' | 'tag'; doc?: DriveDocument; tag?: string; title: string }
type PositionedGraphNode = {
  id: string
  kind: GraphNode['kind']
  doc?: DriveDocument
  tag?: string
  title: string
  x: number
  y: number
  radius: number
  labelX: number
  labelY: number
  labelAnchor: 'start' | 'middle' | 'end'
  labelVisible: boolean
}

function layoutGraph(graphItems: GraphNode[], relations: GraphRelation[]): PositionedGraphNode[] {
  const width = 1200, height = 800, centerX = width / 2, centerY = height / 2
  const tagItems = graphItems.filter((item) => item.kind === 'tag')
  const tagRingRadius = tagItems.length <= 1 ? 0 : Math.min(285, 180 + tagItems.length * 10)
  const tagCenters = new Map(tagItems.map((item, index) => {
    const angle = -Math.PI / 2 + (index * Math.PI * 2) / tagItems.length
    return [item.tag || item.title, { x: centerX + Math.cos(angle) * tagRingRadius, y: centerY + Math.sin(angle) * tagRingRadius }] as const
  }))
  const documentsByPrimaryTag = new Map<string, GraphNode[]>()
  for (const item of graphItems) {
    if (item.kind !== 'document' || !item.doc) continue
    const primaryTag = [...new Set(item.doc.tags || [])].sort((a, b) => a.localeCompare(b, 'ko'))[0]
    if (!primaryTag) continue
    const group = documentsByPrimaryTag.get(primaryTag) || []
    group.push(item)
    documentsByPrimaryTag.set(primaryTag, group)
  }
  const taggedDocumentRanks = new Map<string, number>()
  for (const group of documentsByPrimaryTag.values()) group.forEach((item, index) => taggedDocumentRanks.set(item.id, index))
  const untaggedIndex = new Map(graphItems.filter((item) => item.kind === 'document' && !item.doc?.tags?.length).map((item, index) => [item.id, index]))
  const targetPositions = new Map<string, { x: number; y: number }>()
  const positions = graphItems.map((item, index) => {
    let seed = 0
    for (const char of item.id) seed = (seed * 31 + char.charCodeAt(0)) | 0
    const seedAngle = (Math.abs(seed) % 6283) / 1000
    let targetX = centerX, targetY = centerY
    if (item.kind === 'tag') {
      const center = tagCenters.get(item.tag || item.title)
      if (center) { targetX = center.x; targetY = center.y }
    } else if (item.doc?.tags?.length) {
      const tags = [...new Set(item.doc.tags)].sort((a, b) => a.localeCompare(b, 'ko'))
      const centers = tags.map((tag) => tagCenters.get(tag)).filter((center): center is { x: number; y: number } => Boolean(center))
      if (centers.length) {
        const centerXForTags = centers.reduce((sum, center) => sum + center.x, 0) / centers.length
        const centerYForTags = centers.reduce((sum, center) => sum + center.y, 0) / centers.length
        const rank = taggedDocumentRanks.get(item.id) ?? index
        const angle = seedAngle + rank * 2.399963
        const radius = 48 + 17 * Math.sqrt(rank + 1)
        targetX = centerXForTags + Math.cos(angle) * radius
        targetY = centerYForTags + Math.sin(angle) * radius
      }
    } else {
      const rank = untaggedIndex.get(item.id) ?? index
      const angle = seedAngle + rank * 2.399963
      const radius = Math.min(355, 315 + (rank % 4) * 12)
      targetX = centerX + Math.cos(angle) * radius
      targetY = centerY + Math.sin(angle) * radius
    }
    targetX = Math.min(995, Math.max(85, targetX))
    targetY = Math.min(745, Math.max(55, targetY))
    targetPositions.set(item.id, { x: targetX, y: targetY })
    return { ...item, x: targetX, y: targetY }
  })
  const indexById = new Map(positions.map((node, index) => [node.id, index]))
  const linkPairs = new Set<string>()
  const links = relations.flatMap((edge) => {
    const source = indexById.get(edge.source), target = indexById.get(edge.target)
    const pair = [edge.source, edge.target].sort().join(':')
    if (source === undefined || target === undefined || linkPairs.has(pair)) return []
    linkPairs.add(pair)
    return [{ source, target }]
  })
  const degree = new Array(positions.length).fill(0) as number[]
  for (const edge of links) { degree[edge.source] = (degree[edge.source] ?? 0) + 1; degree[edge.target] = (degree[edge.target] ?? 0) + 1 }
  const idealDistance = Math.min(155, Math.max(100, 740 / Math.sqrt(Math.max(1, positions.length))))
  const separation = idealDistance + 30
  const forceCellSize = separation + 1
  for (let iteration = 0; iteration < 110; iteration++) {
    const forces = positions.map(() => ({ x: 0, y: 0 }))
    const buckets = new Map<string, number[]>()
    positions.forEach((node, index) => {
      const key = `${Math.floor(node.x / forceCellSize)}:${Math.floor(node.y / forceCellSize)}`
      const bucket = buckets.get(key) || []
      bucket.push(index)
      buckets.set(key, bucket)
    })
    for (let i = 0; i < positions.length; i++) {
      const a = positions[i]!
      const column = Math.floor(a.x / forceCellSize), row = Math.floor(a.y / forceCellSize)
      for (let columnOffset = -1; columnOffset <= 1; columnOffset++) for (let rowOffset = -1; rowOffset <= 1; rowOffset++) {
        const nearby = buckets.get(`${column + columnOffset}:${row + rowOffset}`) || []
        for (const j of nearby) {
          if (j <= i) continue
          const b = positions[j]!
          const dx = a.x - b.x, dy = a.y - b.y
          const distance = Math.max(1, Math.hypot(dx, dy))
          const pairSeparation = idealDistance + (a.kind === 'tag' || b.kind === 'tag' ? 30 : 18)
          if (distance >= pairSeparation) continue
          const strength = (idealDistance * idealDistance) / distance + (pairSeparation - distance) * 1.5
          const fx = (dx / distance) * strength, fy = (dy / distance) * strength
          forces[i]!.x += fx; forces[i]!.y += fy; forces[j]!.x -= fx; forces[j]!.y -= fy
        }
      }
    }
    for (const edge of links) {
      const a = positions[edge.source]!, b = positions[edge.target]!
      const dx = b.x - a.x, dy = b.y - a.y
      const distance = Math.max(1, Math.hypot(dx, dy))
      const strength = (distance - idealDistance) * 0.012
      const fx = (dx / distance) * strength, fy = (dy / distance) * strength
      forces[edge.source]!.x += fx; forces[edge.source]!.y += fy
      forces[edge.target]!.x -= fx; forces[edge.target]!.y -= fy
    }
    const cooling = 1 - iteration / 125
    for (let i = 0; i < positions.length; i++) {
      const node = positions[i]!, force = forces[i]!
      const target = targetPositions.get(node.id) || { x: centerX, y: centerY }
      force.x += (target.x - node.x) * 0.045
      force.y += (target.y - node.y) * 0.045
      const magnitude = Math.max(1, Math.hypot(force.x, force.y))
      const step = Math.min(9 * cooling, magnitude)
      node.x = Math.min(995, Math.max(85, node.x + (force.x / magnitude) * step))
      node.y = Math.min(745, Math.max(55, node.y + (force.y / magnitude) * step))
    }
  }
  const positioned = positions.map((node, index) => ({ ...node, radius: node.kind === 'tag' ? 8 + Math.min(5, degree[index] ?? 0) * 0.8 : 5 + Math.min(5, degree[index] ?? 0) * 1.1 }))
  return positionGraphLabels(positioned)
}

type GraphLabelRect = { left: number; right: number; top: number; bottom: number }
let graphMeasureCanvas: HTMLCanvasElement | null = null

function graphNodeLabel(node: Pick<GraphNode, 'title' | 'kind'>): string {
  const title = node.kind === 'tag' ? `#${node.title}` : node.title
  const characters = Array.from(title)
  return characters.length > 10 ? `${characters.slice(0, 10).join('')}...` : title
}

function graphNodeTooltip(node: PositionedGraphNode): string {
  if (node.kind === 'tag') return `태그: #${node.tag || node.title}`
  if (!node.doc) return node.title
  return `${node.doc.title} · ${kindLabel(node.doc.kind)}${node.doc.tags?.length ? ` · ${node.doc.tags.join(', ')}` : ''}`
}

function measureGraphLabel(label: string): number {
  if (typeof document !== 'undefined') {
    graphMeasureCanvas ??= document.createElement('canvas')
    const context = graphMeasureCanvas.getContext('2d')
    if (context) {
      context.font = '13px sans-serif'
      return context.measureText(label).width
    }
  }
  return Array.from(label).reduce((sum, char) => sum + (/[\u1100-\u11ff\u3130-\u318f\uac00-\ud7a3]/i.test(char) ? 13 : 8), 0)
}

function positionGraphLabels(nodes: Array<Omit<PositionedGraphNode, 'labelX' | 'labelY' | 'labelAnchor' | 'labelVisible'>>): PositionedGraphNode[] {
  const placed: GraphLabelRect[] = []
  const results = new Map<string, Pick<PositionedGraphNode, 'labelX' | 'labelY' | 'labelAnchor' | 'labelVisible'>>()
  const ordered = [...nodes].sort((a, b) => b.radius - a.radius || Math.hypot(a.x - 600, a.y - 400) - Math.hypot(b.x - 600, b.y - 400))
  const overlaps = (a: GraphLabelRect, b: GraphLabelRect) => a.left < b.right + 10 && a.right + 10 > b.left && a.top < b.bottom + 8 && a.bottom + 8 > b.top

  for (const node of ordered) {
    const label = graphNodeLabel(node)
    const width = measureGraphLabel(label) + 10
    let chosen: { x: number; y: number; anchor: 'start' | 'middle' | 'end'; rect: GraphLabelRect } | undefined

    for (const offset of [node.radius + 12, node.radius + 32, node.radius + 52, node.radius + 72]) {
      for (let step = 0; step < 16 && !chosen; step++) {
        const angle = step * (Math.PI * 2 / 16)
        const dx = Math.cos(angle), dy = Math.sin(angle)
        const anchor = Math.abs(dx) < 0.35 ? 'middle' : dx < 0 ? 'end' : 'start'
        const x = node.x + dx * offset
        const y = node.y + dy * offset + 4
        const left = anchor === 'start' ? x : anchor === 'end' ? x - width : x - width / 2
        const rect = { left, right: left + width, top: y - 14, bottom: y + 4 }
        const inBounds = rect.left >= 4 && rect.right <= 1196 && rect.top >= 4 && rect.bottom <= 796
        const hitsLabel = placed.some((other) => overlaps(rect, other))
        const hitsNode = nodes.some((other) => other.id !== node.id && rect.left < other.x + other.radius + 7 && rect.right > other.x - other.radius - 7 && rect.top < other.y + other.radius + 7 && rect.bottom > other.y - other.radius - 7)
        if (inBounds && !hitsLabel && !hitsNode) chosen = { x, y, anchor, rect }
      }
      if (chosen) break
    }

    if (chosen) {
      placed.push(chosen.rect)
      results.set(node.id, { labelX: chosen.x, labelY: chosen.y, labelAnchor: chosen.anchor, labelVisible: true })
    } else {
      results.set(node.id, { labelX: node.x + node.radius + 8, labelY: node.y + 4, labelAnchor: 'start', labelVisible: false })
    }
  }

  return nodes.map((node) => ({ ...node, ...results.get(node.id)! }))
}

function graphNodeColor(node: PositionedGraphNode) {
  if (node.kind === 'tag') return graphTagColor(node.tag || node.title)
  const kind = node.doc?.kind || 'post'
  return kind === 'mindmap' ? '#a475e8' : kind === 'diagram' ? '#e0a340' : '#4f83e6'
}
function graphTagColor(tag: string): string { return graphTagColors.value.get(tag) || '#8290a5' }
function graphDocumentNodeId(id: string) { return `doc:${id}` }
function graphTagNodeId(tag: string) { return `tag:${tag}` }
function graphNodeHighlighted(node: PositionedGraphNode): boolean {
  const term = normalizeSearch(graphSearch.value || '')
  if (!term) return true
  if (node.kind === 'document') return !!node.doc && !!matchesDocument(node.doc, term)
  return graphDocuments.value.some((doc) => matchesDocument(doc, term) && doc.tags?.includes(node.tag || node.title))
}
function graphNodeDimmed(node: PositionedGraphNode): boolean {
  const term = normalizeSearch(graphSearch.value || '')
  const searchDimmed = !!term && !graphNodeHighlighted(node)
  const selectedTag = graphSelectedTag.value
  const tagDimmed = !!selectedTag && (node.kind === 'tag'
    ? (node.tag || node.title) !== selectedTag
    : !node.doc?.tags?.includes(selectedTag))
  return searchDimmed || tagDimmed
}
function graphNodeSelected(node: PositionedGraphNode): boolean {
  return node.kind === 'tag' && !!graphSelectedTag.value && (node.tag || node.title) === graphSelectedTag.value
}
function selectGraphTag(tag: string) {
  graphSelectedTag.value = graphSelectedTag.value === tag ? null : tag
}
function handleGraphNodeClick(node: PositionedGraphNode) {
  if (graphNodeDimmed(node)) return
  if (node.kind === 'tag') {
    selectGraphTag(node.tag || node.title)
    return
  }
  if (node.doc) openGraphDocument(node.doc)
}
function handleGraphNodeKeydown(event: KeyboardEvent, node: PositionedGraphNode) {
  if (node.kind !== 'tag' || graphNodeDimmed(node) || (event.key !== 'Enter' && event.key !== ' ')) return
  event.preventDefault()
  selectGraphTag(node.tag || node.title)
}
function startGraphPan(event: PointerEvent) {
  const svg = event.currentTarget as SVGSVGElement
  graphPointer.value = { id: event.pointerId, x: event.clientX, y: event.clientY, panX: graphPan.value.x, panY: graphPan.value.y }
  svg.setPointerCapture(event.pointerId)
}
function moveGraphPan(event: PointerEvent) {
  const start = graphPointer.value
  if (!start || start.id !== event.pointerId) return
  const rect = (event.currentTarget as SVGSVGElement).getBoundingClientRect()
  graphPan.value = { x: start.panX + ((event.clientX - start.x) * 1200) / (Math.max(1, rect.width) * graphZoom.value), y: start.panY + ((event.clientY - start.y) * 800) / (Math.max(1, rect.height) * graphZoom.value) }
}
function endGraphPan(event: PointerEvent) { if (graphPointer.value?.id === event.pointerId) graphPointer.value = null }
function zoomGraphWheel(event: WheelEvent) { graphZoom.value = Math.min(3, Math.max(0.4, graphZoom.value - event.deltaY * 0.001)) }
function resetGraphView() { graphZoom.value = 1; graphPan.value = { x: 0, y: 0 } }
function showGraph() {
  graphAnimationKey.value += 1
  graphStructureSelected.value = null
  graphStructureSearch.value = ''
  graphOpen.value = true
}

function kindLabel(kind: DriveKind) { return kinds.find((item) => item.value === kind)?.label ?? '문서' }
function iconFor(kind: DriveKind) { return kinds.find((item) => item.value === kind)?.icon ?? 'description' }
function formatDate(iso: string) {
  const utcIso = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(iso) ? iso : `${iso}Z`
  const date = new Date(utcIso)
  return Number.isNaN(date.getTime()) ? iso : date.toLocaleString('ko-KR', { timeZone: 'Asia/Seoul', hourCycle: 'h23' })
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
function openGraphDocument(doc: DriveDocument) { graphOpen.value = false; open(doc) }
function selectGraphStructureNode(value: string | null) {
  graphStructureSelected.value = value
  if (!value?.startsWith('document:')) return
  const doc = documents.value.find((item) => item.id === value.slice('document:'.length))
  if (doc) openGraphDocument(doc)
}

async function load(silent = false) {
  if (!silent) loading.value = true
  try {
    const [loadedDocuments, loadedFolders] = await Promise.all([driveService.list(), driveService.listFolders()])
    documents.value = loadedDocuments
    folders.value = loadedFolders
    if (currentFolderId.value && !loadedFolders.some((folder) => folder.id === currentFolderId.value)) currentFolderId.value = null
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
  form.value = { kind, title: '', content: kind === 'post' || kind === 'spreadsheet' || kind === 'excel' ? '' : serializeVisualDocument(createVisualDocument(kind)), docType: 'none', isShared: false, editorIds: [], tags: [], parentId: null }
  selectedPresetId.value = null
  personalReferenceId.value = null
  personalReferenceSearch.value = ''
  parentOptions.value = parentCandidates.value.map((doc) => ({ label: doc.title, value: doc.id }))
  userOptions.value = []
  editorOpen.value = true
}

function openCreateFolder() {
  folderTitle.value = ''
  folderIsShared.value = false
  folderEditorIds.value = []
  folderUserOptions.value = []
  folderDialogOpen.value = true
}

function onFolderShareChange(shared: boolean) {
  if (!shared) folderEditorIds.value = []
}

async function createFolder() {
  const title = folderTitle.value.trim()
  if (!title || folderSaving.value) return
  if (folderIsShared.value && !folderEditorIds.value.length) {
    $q.notify({ type: 'warning', message: '공유 폴더에 함께 볼 사람을 선택해 주세요.' })
    return
  }
  folderSaving.value = true
  try {
    const folder = await driveService.createFolder({
      title,
      parent_id: currentFolderId.value,
      is_shared: folderIsShared.value,
      editor_ids: folderIsShared.value ? folderEditorIds.value : [],
    })
    folderDialogOpen.value = false
    await load()
    currentFolderId.value = folder.id
    $q.notify({ type: 'positive', message: '폴더를 만들었습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '폴더를 만들지 못했습니다.') })
  } finally { folderSaving.value = false }
}

function requestFolderDeletion(folder: DriveFolder) {
  if (auth.me?.isAdmin) {
    $q.dialog({ title: '폴더 삭제', message: `‘${folder.title}’ 폴더를 삭제할까요? 폴더가 비어 있어야 합니다.`, cancel: true, persistent: true })
      .onOk(() => { void deleteFolder(folder) })
    return
  }
  $q.dialog({
    title: '폴더 삭제 요청',
    message: `‘${folder.title}’ 폴더의 삭제 사유를 입력해 주세요. 관리자가 확인 후 처리합니다.`,
    prompt: { model: '', type: 'textarea', label: '삭제 사유', isValid: (value: string) => value.trim().length > 0 && value.trim().length <= 5000 },
    cancel: true,
    persistent: true,
  }).onOk((reason: string) => { void submitDeletionRequest('folder', folder.id, reason) })
}

async function deleteFolder(folder: DriveFolder) {
  folderDeletingId.value = folder.id
  try {
    await driveService.removeFolder(folder.id)
    await load()
    if (currentFolderId.value === folder.id) currentFolderId.value = folder.parentId
    $q.notify({ type: 'positive', message: '폴더를 삭제했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '폴더를 삭제하지 못했습니다. 문서와 하위 폴더를 먼저 이동해 주세요.') })
  } finally { folderDeletingId.value = null }
}

async function submitDeletionRequest(targetType: 'document' | 'folder', targetId: string, reason: string) {
  try {
    await driveService.createDeletionRequest(targetType, targetId, reason)
    $q.notify({ type: 'positive', message: '삭제 요청을 관리자에게 보냈습니다.' })
    if (deletionRequestsOpen.value) await loadDeletionRequests()
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '삭제 요청을 제출하지 못했습니다.') })
  }
}

async function showDeletionRequests() {
  deletionRequestsOpen.value = true
  await loadDeletionRequests()
}

async function loadDeletionRequests() {
  deletionRequestsLoading.value = true
  try { deletionRequests.value = await driveService.listDeletionRequests() }
  catch (error) { $q.notify({ type: 'negative', message: getErrorMessage(error, '삭제 요청을 불러오지 못했습니다.') }) }
  finally { deletionRequestsLoading.value = false }
}

async function reviewDeletionRequest(request: DriveDeletionRequest, decision: 'approve' | 'reject') {
  if (!auth.me?.isAdmin || reviewingRequestId.value) return
  reviewingRequestId.value = request.id
  try {
    await driveService.reviewDeletionRequest(request.id, decision)
    await Promise.all([load(), loadDeletionRequests()])
    $q.notify({ type: 'positive', message: decision === 'approve' ? '삭제 요청을 승인하고 삭제했습니다.' : '삭제 요청을 반려했습니다.' })
  } catch (error) {
    $q.notify({ type: 'negative', message: getErrorMessage(error, '삭제 요청을 처리하지 못했습니다. 폴더가 비어 있는지 확인해 주세요.') })
  } finally { reviewingRequestId.value = null }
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

function editSelected() {
  const doc = selected.value
  if (!doc || !canEdit.value) return
  autoInsertedTemplate = null
  form.value = { kind: doc.kind, title: doc.title, content: doc.content, docType: doc.docType || 'none', isShared: doc.isShared, editorIds: [...doc.editorIds], tags: [...(doc.tags || [])], parentId: doc.parentId }
  selectedPresetId.value = null
  personalReferenceId.value = null
  personalReferenceSearch.value = ''
  parentOptions.value = parentCandidates.value.map((item) => ({ label: item.title, value: item.id }))
  userOptions.value = doc.editorIds.map((id) => ({ label: doc.editorNames[id] || id, value: id }))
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
  } catch { update(() => { userOptions.value = [] }) }
}

async function filterFolderUsers(value: string, update: (callback: () => void) => void) {
  try {
    const users = await searchMentionUsers(value, 30)
    update(() => {
      const retained = folderUserOptions.value.filter((option) => folderEditorIds.value.includes(option.value))
      const found = users.filter((user) => user.userId !== String(auth.me?.id))
        .map((user) => ({ label: `${user.displayName} (${user.email})`, value: user.userId }))
      folderUserOptions.value = [...new Map([...retained, ...found].map((option) => [option.value, option])).values()]
    })
  } catch { update(() => { folderUserOptions.value = [] }) }
}

async function filterImportUsers(value: string, update: (callback: () => void) => void) {
  try {
    const users = await searchMentionUsers(value, 30)
    update(() => {
      const retained = importUserOptions.value.filter((option) => importEditorIds.value.includes(option.value))
      const found = users.filter((user) => user.userId !== String(auth.me?.id)).map((user) => ({ label: `${user.displayName} (${user.email})`, value: user.userId }))
      importUserOptions.value = [...new Map([...retained, ...found].map((option) => [option.value, option])).values()]
    })
  } catch { update(() => { importUserOptions.value = [] }) }
}

function escapeHtml(value: string): string {
  return value.replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;').replaceAll("'", '&#39;')
}

function isImportShared(file: File) { return importSharedFiles.value.includes(file) }
function setImportShared(file: File, shared: boolean) {
  importSharedFiles.value = shared
    ? [...importSharedFiles.value.filter((item) => item !== file), file]
    : importSharedFiles.value.filter((item) => item !== file)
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
  if (importFiles.value.some(isImportShared) && !importEditorIds.value.length) {
    $q.notify({ type: 'warning', message: '공유할 편집자를 선택해 주세요.' }); return
  }
  importing.value = true
  importProgress.value = 0
  importErrors.value = []
  const failed: File[] = []
  let created = 0
  let createdExcel = 0
  for (const file of importFiles.value) {
    try {
      const extension = file.name.split('.').pop()?.toLowerCase() || ''
      if (extension === 'xlsx') {
        if (file.size > 32 * 1024 * 1024) throw new Error('엑셀 파일은 32MB 이하만 업로드할 수 있습니다.')
        const doc = await driveService.create({
          kind: 'excel', title: file.name.replace(/\.[^.]+$/, '').slice(0, 200), content: '',
          doc_type: 'none', is_shared: isImportShared(file), editor_ids: isImportShared(file) ? importEditorIds.value : [], tags, parent_id: null, folder_id: currentFolderId.value,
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
      await driveService.create({
        kind: 'post', title: file.name.replace(/\.[^.]+$/, '').slice(0, 200), content,
        doc_type: 'none', is_shared: isImportShared(file), editor_ids: isImportShared(file) ? importEditorIds.value : [], tags, parent_id: null, folder_id: currentFolderId.value,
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
  if (created || createdExcel) {
    await load()
    const summary = [created ? `${created}개 문서` : '', createdExcel ? `${createdExcel}개 엑셀 문서` : ''].filter(Boolean).join(', ')
    $q.notify({ type: 'positive', message: `${summary}를 등록했습니다.` })
  }
  if (!failed.length) importOpen.value = false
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
  if (auth.me?.isAdmin) {
    $q.dialog({ title: '문서 삭제', message: '이 문서를 삭제할까요?', cancel: true, persistent: true }).onOk(() => { void deleteSelected() })
    return
  }
  const doc = selected.value
  $q.dialog({
    title: '문서 삭제 요청',
    message: '삭제 사유를 입력해 주세요. 관리자가 확인 후 처리합니다.',
    prompt: { model: '', type: 'textarea', label: '삭제 사유', isValid: (value: string) => value.trim().length > 0 && value.trim().length <= 5000 },
    cancel: true,
    persistent: true,
  }).onOk((reason: string) => { void submitDeletionRequest('document', doc.id, reason) })
}

async function deleteSelected() {
    if (!selected.value) return
    deleting.value = true
    try {
      await driveService.remove(selected.value.id)
      editorOpen.value = false
      viewerOpen.value = false
      await load()
      $q.notify({ type: 'positive', message: '문서를 삭제했습니다.' })
    } catch (error) { $q.notify({ type: 'negative', message: getErrorMessage(error, '문서를 삭제하지 못했습니다.') }) }
    finally { deleting.value = false }
}

onMounted(() => {
  void load()
  void loadEditorOptions()
  if (auth.me?.isAdmin) void loadDeletionRequests()
})
onUnmounted(() => { searchRefreshTimers.forEach(clearTimeout) })
</script>

<style scoped>
.drive-type-filter { width: 190px; min-width: 190px; }
.drive-pagination { gap: 12px; }
.drive-pagination > .row { flex-wrap: wrap; justify-content: flex-end; }
.drive-editor { background: #fff; color: #182333; }
.drive-editor--dark { background: #192435; color: #e7edf7; }
.drive-delete-requests { width: min(900px, 96vw); max-width: 900px; max-height: 85vh; }
.drive-delete-requests__body { max-height: calc(85vh - 90px); overflow-y: auto; }
.drive-delete-requests.drive-editor--dark { background: #192435; color: #e7edf7; }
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
.drive-graph-layout { min-height: 0; }
.drive-graph-structure { display: flex; flex-direction: column; width: 310px; min-width: 250px; max-width: 34vw; overflow: hidden; border-right: 1px solid rgba(128, 142, 162, .28); }
.drive-graph-structure__tree { flex: 1 1 auto; min-height: 0; overflow: auto; padding: 8px; }
.drive-graph-structure__tree :deep(.q-tree__node-header-content) { min-width: 0; }
.drive-graph-structure__tree :deep(.q-tree__node-header) { min-height: 34px; }
.drive-editor--dark .drive-graph-structure { border-color: rgba(180, 196, 218, .2); }
.drive-graph-scroll { min-height: 0; overflow: hidden; }
.drive-graph-canvas { width: 100%; height: 100%; min-height: 360px; touch-action: none; cursor: grab; }
.drive-graph-canvas:active { cursor: grabbing; }
.drive-graph-canvas--skip-animation .drive-graph-edge { animation: none; opacity: var(--graph-edge-opacity, .88); }
.drive-graph-canvas--skip-animation .drive-graph-edge-draw { display: none; }
.drive-graph-canvas--skip-animation .drive-graph-node-pop,
.drive-graph-canvas--skip-animation .drive-graph-node-impact { animation: none; opacity: 1; transform: none; }
.drive-graph-edge {
  opacity: 0;
  animation: drive-graph-edge-reveal 1ms linear both;
  animation-delay: calc(var(--graph-edge-delay, 0ms) + 420ms);
}
.drive-graph-edge-draw {
  opacity: 0;
  stroke-dasharray: 1 1;
  stroke-dashoffset: 1;
  stroke-linecap: round;
  animation: drive-graph-edge-connect 420ms ease-out both;
  animation-delay: var(--graph-edge-delay, 0ms);
}
.drive-graph-edge-draw--dimmed { animation: none; opacity: .06; stroke-dasharray: none; stroke-dashoffset: 0; }
.drive-graph-node-pop {
  cursor: pointer;
  transform-box: fill-box;
  transform-origin: center;
  animation: drive-graph-pop 360ms cubic-bezier(.2, .85, .35, 1.35) both;
  animation-delay: var(--graph-pop-delay, 0ms);
}
.drive-graph-canvas .drive-graph-node--dimmed { animation: none !important; opacity: .3 !important; pointer-events: none; cursor: default; }
.drive-graph-node--tag { cursor: pointer; }
.drive-graph-node--selected { filter: drop-shadow(0 0 7px rgba(62, 123, 244, .8)); }
.drive-graph-node-impact {
  transform-box: fill-box;
  transform-origin: center;
  animation: drive-graph-impact 280ms cubic-bezier(.2, .75, .3, 1) both;
  animation-delay: var(--graph-impact-delay, 0ms);
}
.drive-graph-node text { font: 13px sans-serif; pointer-events: visiblePainted; }
.drive-graph-legend { display: inline-block; width: 8px; height: 8px; margin: 0 6px 1px 0; border-radius: 50%; background: var(--legend-color); }
.drive-import-card { width: min(620px, 95vw); max-width: 95vw; }
.drive-import-files { max-height: 240px; overflow-y: auto; }

@media (max-width: 700px) {
  .drive-type-filter { width: 100%; min-width: 0; }
  .drive-pagination { align-items: flex-start; flex-direction: column; }
  .drive-pagination > .row { width: 100%; justify-content: space-between; }
  .drive-reference-body { flex-direction: column; }
  .drive-reference-list { width: 100%; min-width: 0; max-height: 34%; }
  .drive-reference-preview { min-height: 0; }
  .drive-graph-layout { flex-direction: column; }
  .drive-graph-structure { width: auto; min-width: 0; max-width: none; max-height: 36%; min-height: 190px; border-right: 0; border-bottom: 1px solid rgba(128, 142, 162, .28); }
  .drive-editor--dark .drive-graph-structure { border-bottom-color: rgba(180, 196, 218, .2); }
  .drive-graph-scroll { flex: 1 1 0; }
}

@keyframes drive-graph-pop {
  0% { opacity: 0; transform: scale(.18) translateY(14px); }
  52% { opacity: 1; transform: scale(1.18) translateY(-3px); }
  74% { transform: scale(.92) translateY(1px); }
  100% { opacity: 1; transform: scale(1) translateY(0); }
}

@keyframes drive-graph-impact {
  0% { transform: scale(1); }
  38% { transform: scale(1.18, .84); }
  72% { transform: scale(.92, 1.1); }
  100% { transform: scale(1); }
}

@keyframes drive-graph-edge-connect {
  0% { opacity: 0; stroke-dashoffset: 1; }
  8% { opacity: .9; }
  82% { opacity: .9; stroke-dashoffset: 0; }
  100% { opacity: 0; stroke-dashoffset: 0; }
}

@keyframes drive-graph-edge-reveal {
  to { opacity: var(--graph-edge-opacity, .88); }
}

@media (prefers-reduced-motion: reduce) {
  .drive-graph-flight { transform: none !important; }
  .drive-graph-flight > animateTransform { display: none; }
  .drive-graph-node-pop { animation: none; opacity: 1; transform: none; }
  .drive-graph-node-impact { animation: none; transform: none; }
  .drive-graph-edge { animation: none; opacity: var(--graph-edge-opacity, .88); }
  .drive-graph-edge-draw { animation: none; opacity: 0; }
}
</style>
