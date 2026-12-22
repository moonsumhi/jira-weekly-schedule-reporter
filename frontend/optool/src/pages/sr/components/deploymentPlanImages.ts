import { ref, shallowRef, type InjectionKey } from 'vue';
import type { Node } from 'prosemirror-model';
import type { EditorView } from 'prosemirror-view';
import { useQuasar } from 'quasar';
import type { ReportField } from './deploymentReportFields';
import {
  dataUrlToBlob,
  htmlImageSources,
  useEditorImageUploads,
} from 'src/composables/useEditorImageUploads';

export const imageTypes = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];
// Match the file names issued by /pm/uploads and accepted by the HWPX exporter.
const imagePath =
  /^\/api\/uploads\/pm\/[a-f0-9]{32}\.(?:png|jpe?g|webp|gif)(?:#width=([1-9][0-9]|100))?$/;
export const isPlanImage = (url: string) => imagePath.test(url);
export function planImageWidth(url: string) {
  const percent = imagePath.exec(url)?.[1];
  return percent ? Number(percent) : null;
}

export function sizedPlanImage(url: string, width: number | null) {
  const base = url.split('#')[0]!;
  return width === null ? base : base + '#width=' + width;
}

// A pasted image can be used more than once in the same field.
export function resizeInlineImage(
  text: string,
  url: string,
  occurrence: number,
  width: number | null | 'remove',
) {
  const pattern = /(!\[(?:\\.|[^\]\\])*\]\(\s*<?)([^\s)>]+)(>?(?:\s+["'][^)\n]*["'])?\s*\))/g;
  return text.replace(pattern, (match, start: string, src: string, end: string) => {
    if (src !== url || occurrence-- !== 0) return match;
    return width === 'remove' ? '' : start + sizedPlanImage(src, width) + end;
  });
}

export interface ImageSizeTarget {
  url: string;
  apply: (width: number | null) => void;
  remove: () => void;
}

export const planImagesKey: InjectionKey<ReturnType<typeof usePlanImages>> = Symbol('planImages');
type Insert = (url: string) => void;

export function usePlanImages() {
  const q = useQuasar();
  const uploading = ref(false);
  const sizing = shallowRef<ImageSizeTarget | null>(null);
  const imageChanges = ref<Record<string, string[]>>({});
  function toggleLinkedImage(field: ReportField, src: string) {
    const { key, linkedImages, savedExcluded } = field;
    const excluded = new Set(imageChanges.value[key] ?? savedExcluded);
    if (excluded.has(src)) excluded.delete(src);
    else excluded.add(src);
    const next = linkedImages.filter((path) => excluded.has(path));
    if (JSON.stringify(next) === JSON.stringify(savedExcluded)) delete imageChanges.value[key];
    else imageChanges.value[key] = next;
  }
  const upload = useEditorImageUploads((pending) => (uploading.value = pending));
  const warn = (message: string) => q.notify({ type: 'warning', message });

  async function add(files: (Blob | string)[], insert: Insert) {
    for (const file of files) {
      if (typeof file === 'string') {
        if (isPlanImage(file)) insert(file);
        else warn('이미지를 복사하거나 파일로 선택해 주세요.');
        continue;
      }
      if (!imageTypes.includes(file.type)) {
        warn('PNG, JPG, GIF, WebP 이미지를 선택해 주세요.');
        continue;
      }
      // Screenshots from the clipboard may have no file name or extension.
      const url = await upload(
        new File([file], 'image.' + file.type.slice(6), { type: file.type }),
      );
      if (url && isPlanImage(url)) insert(url);
      else warn('이미지를 올리지 못했습니다. 다시 시도해 주세요.');
    }
  }

  function paste(event: ClipboardEvent, insert: Insert) {
    const data = event.clipboardData;
    if (!data) return;
    const files = Array.from(data.files).filter((f) => f.type.startsWith('image/'));
    const sources = files.length ? [] : htmlImageSources(data.getData('text/html'));
    if (!files.length && !sources.length) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    try {
      const images = sources.map((src) => {
        if (src.startsWith('data:')) return dataUrlToBlob(src);
        const url = new URL(src, window.location.origin);
        return url.origin === window.location.origin ? url.pathname + url.hash : '';
      });
      void add(files.length ? files : images, insert);
    } catch {
      warn('이미지를 읽을 수 없습니다. 파일로 선택해 주세요.');
    }
  }
  // Use an editor transaction to keep the image's position, marks and undo history.
  function image(node: Node, view: EditorView, getPos: () => number | undefined) {
    const dom = document.createElement('img');
    const url = String(node.attrs.imageUrl);
    dom.alt = String(node.attrs.altText || '세부사항 이미지');
    if (!isPlanImage(url)) return { dom };
    dom.src = url;
    const width = planImageWidth(url);
    if (width) {
      dom.style.width = width + '%';
      dom.style.maxHeight = (420 * width) / 100 + 'px';
    }
    dom.title = '이미지 크기 조절 및 삭제';
    dom.setAttribute('role', 'button');
    dom.setAttribute('aria-label', dom.title);
    dom.tabIndex = 0;
    dom.onclick = () => {
      if (uploading.value) return;
      sizing.value = {
        url,
        apply(percent) {
          const pos = getPos();
          if (pos == null || view.state.doc.nodeAt(pos) !== node) return;
          const imageUrl = sizedPlanImage(url, percent);
          view.dispatch(view.state.tr.setNodeMarkup(pos, undefined, { ...node.attrs, imageUrl }));
        },
        remove() {
          const pos = getPos();
          if (pos == null || view.state.doc.nodeAt(pos) !== node) return;
          view.dispatch(view.state.tr.delete(pos, pos + node.nodeSize));
        },
      };
    };
    dom.onkeydown = (event) => {
      if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        dom.click();
      }
    };
    return { dom, stopEvent: (event: Event) => event.type === 'keydown' };
  }
  const editorPlugin = () => ({ wysiwygNodeViews: { image } });
  return { uploading, add, paste, sizing, editorPlugin, imageChanges, toggleLinkedImage };
}
