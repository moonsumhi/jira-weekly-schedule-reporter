"""Form entry CRUD endpoints — stores submitted data for a form template."""

import asyncio
import base64
import glob as glob_module
import io
import json
import logging
import os
import re
import shutil
import subprocess
import tempfile
import uuid
from datetime import datetime, timezone
from typing import Any

logger = logging.getLogger(__name__)
logger.setLevel(logging.DEBUG)

MAX_IMPORT_FILE_SIZE = 50 * 1024 * 1024  # 50 MB
WORK_DOCUMENT_IMPORT_SUFFIXES = {".hwp", ".hwpx", ".doc", ".docx"}

IMAGE_UPLOAD_DIR = "/app/uploads/form_entries"
ORIGINAL_FILE_UPLOAD_DIR = "/app/uploads/form_entries/originals"
_DATA_URL_RE = re.compile(r"^data:image/(?P<ext>[a-zA-Z0-9.+-]+);base64,(?P<b64>.+)$", re.DOTALL)

from bson import ObjectId
from fastapi import APIRouter, Depends, File, Form, HTTPException, Path, Query, UploadFile, status
from fastapi.responses import Response
from app.services.work_documents import DocumentImportError, import_document, markdown_from_data, save_markdown_snapshot, export_hwpx, export_hwp, export_docx, export_markdown_zip
from app.services import work_document_assets

from app.db.mongo import MongoClientManager
from app.models.form_entry import (
    FormEntryCreate, FormEntryOut, FormEntryPatch, FormDocumentExport, FormOriginalFile,
    FormEntryRevisionDetailOut, FormEntryExportHistoryCreate, FormEntryExportHistoryOut,
)
from app.models.user import UserPublic
from app.models.asset_link import AssetCategory
from app.routers.auth import get_current_user
from app.routers.admin import require_admin
from app.utils.mongo import fmt_dt, oid as parse_oid

router = APIRouter()
_MISSING = object()
_MAX_REVISION_DIFF_BYTES = 1_000_000
_MAX_REVISION_DIFF_ITEMS = 500
_MAX_REVISION_VALUE_BYTES = 8_000


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_work_document_import_format(filename: str | None) -> None:
    suffix = os.path.splitext(filename or "")[1].lower()
    if suffix not in WORK_DOCUMENT_IMPORT_SUFFIXES:
        raise HTTPException(
            status_code=415,
            detail="지원하지 않는 파일 형식입니다. HWP, HWPX, DOC, DOCX 파일을 업로드하세요.",
        )


def _bounded_revision_value(value: Any) -> tuple[Any, bool]:
    encoded = json.dumps(value, ensure_ascii=False, default=str)
    if len(encoded.encode("utf-8")) <= _MAX_REVISION_VALUE_BYTES:
        return value, False
    preview = value[:_MAX_REVISION_VALUE_BYTES] if isinstance(value, str) else encoded[:_MAX_REVISION_VALUE_BYTES]
    return {"preview": f"{preview}…", "truncated": True}, True


def _build_revision_changes(before: dict[str, Any], after: dict[str, Any]) -> tuple[list[dict[str, Any]], bool]:
    changes: list[dict[str, Any]] = []
    stored_bytes = 0
    truncated = False

    def add_change(path: str, old_value: Any, new_value: Any) -> None:
        nonlocal stored_bytes, truncated
        before_present = old_value is not _MISSING
        after_present = new_value is not _MISSING
        old_saved, old_truncated = _bounded_revision_value(old_value) if before_present else (None, False)
        new_saved, new_truncated = _bounded_revision_value(new_value) if after_present else (None, False)
        change = {
            "path": path,
            "before": old_saved,
            "after": new_saved,
            "before_present": before_present,
            "after_present": after_present,
        }
        size = len(json.dumps(change, ensure_ascii=False, default=str).encode("utf-8"))
        if len(changes) >= _MAX_REVISION_DIFF_ITEMS or stored_bytes + size > _MAX_REVISION_DIFF_BYTES:
            truncated = True
            return
        changes.append(change)
        stored_bytes += size
        truncated = truncated or old_truncated or new_truncated

    def walk(old_value: Any, new_value: Any, path: str) -> None:
        if old_value is not _MISSING and new_value is not _MISSING and old_value == new_value:
            return
        if (isinstance(old_value, dict) or old_value is _MISSING) and (isinstance(new_value, dict) or new_value is _MISSING):
            old_map = old_value if isinstance(old_value, dict) else {}
            new_map = new_value if isinstance(new_value, dict) else {}
            keys = sorted(set(old_map) | set(new_map), key=str)
            if not keys:
                add_change(path, old_value, new_value)
                return
            for key in keys:
                child = f"{path}.{key}" if path else str(key)
                walk(old_map.get(key, _MISSING), new_map.get(key, _MISSING), child)
            return
        if (isinstance(old_value, list) or old_value is _MISSING) and (isinstance(new_value, list) or new_value is _MISSING):
            old_items = old_value if isinstance(old_value, list) else []
            new_items = new_value if isinstance(new_value, list) else []
            if not old_items and not new_items:
                add_change(path, old_value, new_value)
                return
            for index in range(max(len(old_items), len(new_items))):
                child = f"{path}[{index}]"
                old_item = old_items[index] if index < len(old_items) else _MISSING
                new_item = new_items[index] if index < len(new_items) else _MISSING
                walk(old_item, new_item, child)
            return
        add_change(path, old_value, new_value)

    before_data = before if isinstance(before, dict) else {}
    after_data = after if isinstance(after, dict) else {}
    for section in sorted(set(before_data) | set(after_data), key=str):
        walk(before_data.get(section, _MISSING), after_data.get(section, _MISSING), str(section))
    return changes, truncated


def _entry_history(doc: dict) -> list[dict[str, Any]]:
    history = doc.get("revision_history")
    if not isinstance(history, list) or not history:
        # Older documents predate revision_history. Preserve the creation event
        # and the latest known edit as a useful baseline for the new timeline.
        history = [{
            "version": 1,
            "action": "CREATE",
            "changed_at": doc.get("created_at"),
            "changed_by": doc.get("created_by"),
            "changed_sections": list((doc.get("data") or {}).keys()),
            "has_diff": False,
        }]
        current_version = int(doc.get("version", 1) or 1)
        if current_version > 1:
            history.append({
                "version": current_version,
                "action": "UPDATE",
                "changed_at": doc.get("updated_at"),
                "changed_by": doc.get("updated_by"),
                "changed_sections": [],
                "has_diff": False,
            })
    return [item for item in history if isinstance(item, dict)][-100:]


def _to_out(doc: dict, include_revision_history: bool = True) -> FormEntryOut:
    normalized_history = ([{
        "version": int(item.get("version", 1) or 1),
        "action": item.get("action", "UPDATE"),
        "changed_at": fmt_dt(item.get("changed_at")),
        "changed_by": item.get("changed_by"),
        "changed_sections": item.get("changed_sections", []),
        "has_diff": bool(item.get("has_diff", False)),
    } for item in _entry_history(doc)] if include_revision_history else [])
    return FormEntryOut(
        id=str(doc["_id"]),
        template_id=doc.get("template_id", ""),
        data=doc.get("data", {}),
        linked_assets=doc.get("linked_assets", []),
        original_file=doc.get("original_file"),
        version=doc.get("version", 1),
        is_deleted=doc.get("is_deleted", False),
        created_at=fmt_dt(doc.get("created_at")),
        created_by=doc.get("created_by"),
        updated_at=fmt_dt(doc.get("updated_at")),
        updated_by=doc.get("updated_by"),
        revision_history=normalized_history[-100:],
    )


def _resolve_revision_names(doc: dict, name_map: dict[str, str]) -> None:
    history = doc.get("revision_history")
    if isinstance(history, list):
        for item in history:
            if isinstance(item, dict) and item.get("changed_by"):
                item["changed_by"] = name_map.get(item["changed_by"], item["changed_by"])


def _extract_hwp_images(content: bytes) -> tuple[list[str], dict[str, str]]:
    """HWP BinData에서 이미지를 추출.

    반환: (파일명 정렬 순서 리스트, {bindata_id(10진수 문자열): data URL} 맵).
    맵의 bindata_id는 ===IMG:{bindata-id}=== 마커(_parse_hwp_xml/collect_cell_text에서
    삽입)와 매칭하기 위한 것 — BinData 파일명(BIN0003.jpg 등)의 16진수 4자리를
    10진수로 역산한 값이 XML의 PictureInfo bindata-id 속성과 동일하다.
    """
    SUPPORTED_EXT = {'jpg', 'jpeg', 'png', 'gif', 'bmp', 'tif', 'tiff'}
    BIN_NAME_RE = re.compile(r'^BIN([0-9A-Fa-f]{4})$')
    with tempfile.NamedTemporaryFile(suffix=".hwp", delete=False) as f:
        f.write(content)
        tmppath = f.name
    outdir = tempfile.mkdtemp()
    images: list[str] = []
    id_map: dict[str, str] = {}
    try:
        result = subprocess.run(
            ["hwp5proc", "unpack", tmppath, outdir],
            capture_output=True, timeout=60
        )
        if result.returncode != 0:
            logger.warning("hwp5proc unpack failed: %s", result.stderr.decode(errors="replace")[:200])
            return images, id_map
        bindata_dir = os.path.join(outdir, "BinData")
        if not os.path.isdir(bindata_dir):
            logger.info("HWP: BinData directory not found")
            return images, id_map
        for imgpath in sorted(glob_module.glob(os.path.join(bindata_dir, "*"))):
            ext = os.path.splitext(imgpath)[1].lower().lstrip('.')
            if ext not in SUPPORTED_EXT:
                continue
            with open(imgpath, 'rb') as imgf:
                img_bytes = imgf.read()
            if len(img_bytes) < 1_000:
                continue
            mime = 'jpeg' if ext in ('jpg', 'jpeg') else ext
            b64 = base64.b64encode(img_bytes).decode()
            data_url = f"data:image/{mime};base64,{b64}"
            images.append(data_url)

            stem = os.path.splitext(os.path.basename(imgpath))[0]
            m = BIN_NAME_RE.match(stem)
            if m:
                bindata_id = str(int(m.group(1), 16))
                id_map[bindata_id] = data_url
        logger.info("HWP extracted %d image(s), %d matched to bindata-id", len(images), len(id_map))
    except Exception as e:
        logger.warning("HWP image extraction failed: %s", e)
    finally:
        try:
            os.unlink(tmppath)
        except Exception:
            pass
        shutil.rmtree(outdir, ignore_errors=True)
    return images, id_map


def _parse_hwp_xml(xml_content: str) -> str:
    """hwp5proc xml XML에서 텍스트 추출.
    구조: TableBody → TableRow → TableCell
    TableRow 경계에 ===ROW_END=== 마커를 삽입해 행 구분.
    """
    from lxml import etree as lxml_etree

    xml_bytes = xml_content.encode("utf-8")
    parser_options = {
        "resolve_entities": False,
        "no_network": True,
        "load_dtd": False,
        "huge_tree": False,
    }
    try:
        root = lxml_etree.fromstring(
            xml_bytes,
            lxml_etree.XMLParser(**parser_options),
        )
    except lxml_etree.XMLSyntaxError as e:
        logger.warning("HWP XML parse error: %s — trying lxml recover", e)
        try:
            root = lxml_etree.fromstring(
                xml_bytes,
                lxml_etree.XMLParser(recover=True, **parser_options),
            )
        except Exception as e2:
            logger.warning("lxml recover also failed: %s", e2)
            return ""

    # HWP XML에는 DTD가 필요하지 않습니다. 외부 엔티티는 위 parser 설정으로
    # 네트워크에서 불러오거나 해석하지 않으며, DTD 선언이 있으면 문서 전체를 거부합니다.
    if root.getroottree().docinfo.doctype:
        logger.warning("HWP XML containing a DTD was rejected")
        return ""

    def local_tag(elem) -> str:
        t = elem.tag
        return t.split("}", 1)[1] if "}" in t else t

    def collect_cell_text(elem) -> str:
        """셀 내 텍스트 추출. Paragraph 단위로 줄바꿈 보존.
        셀 안에 그림(ShapePicture)이 있으면 등장 위치에 ===IMG:{bindata-id}=== 마커를
        인라인 삽입 — 이미지가 어느 셀(= 어느 행/필드)에 속했는지 나중에 정확히 매칭하기 위함."""
        lines = []
        for child in elem:
            if local_tag(child) == 'Paragraph':
                tokens = []
                for e in child.iter():
                    lt = local_tag(e)
                    if lt == 'Text' and e.text and e.text.strip():
                        tokens.append(e.text.strip())
                    elif lt == 'PictureInfo':
                        bindata_id = e.get('bindata-id')
                        if bindata_id:
                            tokens.append(f'===IMG:{bindata_id}===')
                para_text = ' '.join(tokens)
                if para_text:
                    lines.append(para_text)
        return '\n'.join(lines)

    parts = []

    def walk(elem, row_state=None):
        """row_state: [첫_행_지남] — TableBody 내 행 경계 추적용."""
        tag = local_tag(elem)

        if tag == 'TableBody':
            # TableCell의 col 속성으로 정확한 열 위치 결정
            # 수직 병합(rowspan)으로 XML에 없는 셀은 EMPTY로 채워 열 밀림 방지
            row_elems = [c for c in elem if local_tag(c) == 'TableRow']
            if not row_elems:
                return

            # 전체 열 수 = max(col + colspan) across all cells
            num_cols = 0
            for row_elem in row_elems:
                for cell_elem in row_elem:
                    if local_tag(cell_elem) == 'TableCell':
                        c_idx = int(cell_elem.get('col', 0))
                        cs = int(cell_elem.get('colspan', 1))
                        num_cols = max(num_cols, c_idx + cs)
            if num_cols == 0:
                num_cols = 1

            first = True
            for row_elem in row_elems:
                if not first:
                    parts.append('===ROW_END===')
                first = False

                # col→텍스트 매핑
                col_text: dict[int, str] = {}
                for cell_elem in row_elem:
                    if local_tag(cell_elem) != 'TableCell':
                        continue
                    c_idx = int(cell_elem.get('col', 0))
                    if c_idx not in col_text:
                        col_text[c_idx] = collect_cell_text(cell_elem)

                # 0..num_cols-1 순서로 emit, 누락(rowspan 병합) 위치는 EMPTY
                # 셀 내부 줄바꿈(Paragraph 경계)은 ===NEWLINE===으로 인코딩
                # → \n은 셀 구분자로만 사용되어 _build_rows 파싱이 안전해짐
                for c in range(num_cols):
                    t = col_text.get(c)
                    if t:
                        t = t.replace('\n', '===NEWLINE===')
                    parts.append(t if t else '===EMPTY===')
            parts.append('===TABLE_END===')
            return

        if tag == 'Paragraph':
            has_cell = any(local_tag(e) == 'TableCell' for e in elem.iter() if e is not elem)
            if has_cell:
                for child in elem:
                    walk(child, row_state)
            else:
                t = collect_cell_text(elem)
                if t:
                    parts.append(t)
            return

        for child in elem:
            walk(child, row_state)

    walk(root)
    return '\n'.join(parts)


async def _extract_hwp_text(content: bytes) -> str:
    with tempfile.NamedTemporaryFile(suffix=".hwp", delete=False) as f:
        f.write(content)
        tmppath = f.name

    # xmllint가 HWP 내 특수문자 속성으로 실패하는 경우를 방지:
    # PATH 앞에 stdin→stdout 통과만 하는 가짜 xmllint를 넣어
    # hwp5proc xml이 raw XML을 그대로 출력하게 함
    fake_dir = tempfile.mkdtemp()
    fake_xmllint = os.path.join(fake_dir, 'xmllint')
    with open(fake_xmllint, 'w') as _f:
        _f.write('#!/bin/sh\ncat\n')
    os.chmod(fake_xmllint, 0o700)
    import stat as _stat
    _env = os.environ.copy()
    _env['PATH'] = fake_dir + ':' + _env.get('PATH', '')

    try:
        # hwp5proc xml — 표 셀 내용까지 포함한 XML 추출 (xmllint 우회)
        proc = await asyncio.create_subprocess_exec(
            "hwp5proc", "xml", tmppath,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            env=_env,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
        if stderr:
            logger.warning("hwp5proc stderr: %s", stderr.decode("utf-8", errors="replace")[:300])
        if stdout:
            xml_content = stdout.decode("utf-8", errors="replace")
            text = _parse_hwp_xml(xml_content)
            if text.strip():
                logger.info("hwp5proc xmldump text length: %d", len(text))
                logger.info("hwp5proc full text: %s", text[:1000])
                return text
        logger.warning("hwp5proc xmldump returned empty, falling back to hwp5txt")

        # fallback: hwp5txt (표 내용 제외)
        proc2 = await asyncio.create_subprocess_exec(
            "hwp5txt", tmppath,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout2, _ = await asyncio.wait_for(proc2.communicate(), timeout=120)
        text2 = stdout2.decode("utf-8", errors="replace")
        logger.info("hwp5txt fallback text length: %d", len(text2))
        return text2
    except Exception as e:
        logger.error("HWP extraction failed: %s", e)
        return ""
    finally:
        try:
            os.unlink(tmppath)
        except OSError:
            pass
        try:
            import shutil
            shutil.rmtree(fake_dir, ignore_errors=True)
        except Exception:
            pass


def _normalize_text(text: str) -> str:
    """HWP 추출 텍스트 정규화."""
    # 2자 이상 단독 한글 글자 간격 패턴 제거 (예: "작 업 명" → "작업명", "직 책" → "직책")
    # 정상 단어 경계 공백은 유지 (예: "작업 일시", "서비스 명" 유지)
    text = re.sub(
        r'(?<![가-힣])([가-힣] ){1,}[가-힣](?![가-힣])',
        lambda m: m.group(0).replace(' ', ''),
        text,
    )
    # " / " → "/" (예: "성함 / 직책" → "성함/직책")
    text = re.sub(r' / ', '/', text)
    return text


def _flexible_label_pattern(label: str) -> str:
    """라벨 글자 사이 공백 유무에 관계없이 매칭되는 정규식 패턴 생성.

    문서마다 "서비스명"/"서비스 명"처럼 공백 표기가 들쭉날쭉하므로,
    라벨의 공백을 제거한 뒤 각 글자 사이에 \\s*를 끼워 유연하게 매칭한다.
    """
    chars = [c for c in label if not c.isspace()]
    return r'\s*'.join(re.escape(c) for c in chars)


def _extract_form_data(text: str, sections: list) -> tuple[dict, list[dict]]:
    """추출된 텍스트에서 폼 필드 값을 파싱."""
    text = _normalize_text(text)

    all_skipped: list[dict] = []

    all_labels: list[str] = [
        f.get("label", "")
        for s in sections
        for f in s.get("fields", [])
        if f.get("label")
    ]
    all_titles = [s.get("title", "") for s in sections]

    def sec_pattern(title: str) -> str:
        # HWP 변환 결과의 "[\n작업 개요\n]" 표기까지 함께 매칭한다.
        # 본문 예시/명령어 안의 "[ 개발 내용 ]"은 섹션 경계가 아니므로
        # 닫는 대괄호 뒤가 줄 또는 구조 마커인 경우만 실제 경계로 인정한다.
        return (
            r'(?<![가-힣A-Za-z0-9_])\[\s*'
            + re.escape(title)
            + r'\s*\](?=\s*(?:===NEWLINE===|===ROW_END===|===TABLE_END===|\r?\n|$))'
        )

    def _section_scope_bounds(title: str) -> tuple[int, int] | None:
        """섹션 마커 위치를 찾아 (start, end) 반환. 없으면 None."""
        m = re.search(sec_pattern(title), text, re.DOTALL)
        if not m:
            nk = norm_key(title)
            if nk != title:
                m = re.search(sec_pattern(nk), text, re.DOTALL)
        if not m:
            return None
        start = m.end()
        end = len(text)
        for other in all_titles:
            if other == title:
                continue
            om = re.search(sec_pattern(other), text[start:], re.DOTALL)
            if om and start + om.start() < end:
                end = start + om.start()
        km = re.search(
            r'(?<![가-힣A-Za-z0-9_])\[\s*[가-힣][가-힣\s]*[가-힣]\s*\]'
            r'(?=\s*(?:===NEWLINE===|===ROW_END===|===TABLE_END===|\r?\n|$))',
            text[start:],
        )
        if km and start + km.start() < end:
            end = start + km.start()
        return start, end

    def get_section_text(title: str) -> str:
        """[title] 마커 기준으로 섹션 텍스트 추출."""
        bounds = _section_scope_bounds(title)
        if bounds:
            return text[bounds[0]:bounds[1]]
        # 마커 없음: 직전 섹션의 scope 시작부터 전체 범위를 제공
        # → ===TABLE_END=== 분리로 최적 표를 선택하므로 넓은 범위여도 안전
        idx = all_titles.index(title) if title in all_titles else -1
        if idx > 0:
            for prev in reversed(all_titles[:idx]):
                pb = _section_scope_bounds(prev)
                if pb:
                    return text[pb[0]:]
        return text  # 직전 섹션도 없으면 전체 텍스트

    def find_value(label: str, scope: str, is_textarea: bool = False) -> str:
        m = re.search(re.escape(label), scope) or re.search(_flexible_label_pattern(label), scope)
        if not m:
            logger.info("Field not found: [%s]", label)
            return ""
        start = m.end()
        window = 2000 if is_textarea else 500
        raw = scope[start:start + window]

        if is_textarea:
            # textarea: ROW_END → 개행, EMPTY 제거 후 TABLE_END 경계에서 중단
            # all_labels 경계는 미적용 (본문이 레이블 단어를 포함할 수 있음)
            raw = re.sub(r'===ROW_END===', '\n', raw)
            raw = re.sub(r'===NEWLINE===', '\n', raw)
            raw = re.sub(r'===EMPTY===', '', raw)
            rest = re.sub(r"^[\s:：]+", "", raw)
            end = len(rest)
            table_end_m = re.search(r'===TABLE_END===', rest)
            if table_end_m and table_end_m.start() < end:
                end = table_end_m.start()
            chunk = rest[:end]
            # 줄바꿈은 보존, 같은 줄 내 연속 공백만 축약
            chunk = re.sub(r'===[A-Z_]+===', '', chunk)
            lines_out = [re.sub(r'[ \t]+', ' ', ln).strip() for ln in chunk.splitlines()]
            value = '\n'.join(ln for ln in lines_out if ln)
            logger.info("Field [%s] → [%s]", label, value[:120] if value else "(empty)")
            return value

        rest = re.sub(r"^[\s:：]+", "", raw)
        end = len(rest)
        # ===ROW_END=== 마커를 값 경계로 처리
        row_end_m = re.search(r'===ROW_END===', rest)
        if row_end_m and row_end_m.start() < end:
            end = row_end_m.start()
        # 짧은 한글 레이블처럼 보이는 줄에서 중단 (인라인 label|value|label|value 구조)
        label_line_m = re.search(r'\n[가-힣][가-힣/\s]{0,14}\n', rest)
        if label_line_m and label_line_m.start() < end:
            end = label_line_m.start()
        for other in all_labels:
            if other == label:
                continue
            om = re.search(re.escape(other), rest)
            if om and om.start() < end:
                end = om.start()
        value = re.sub(r"\s+", " ", rest[:end]).strip()
        # 내부 마커 제거 (열 위치 보존/표 경계용 마커가 값에 노출되지 않도록)
        value = re.sub(r'\s*===[A-Z_]+===\s*', ' ', value).strip()

        # 체크박스 스타일 필드 처리: 값이 □/■ 등 마커뿐이거나 포함된 경우
        # 같은 행 전체(ROW_END까지)에서 채워진(■/●) 마커 뒤 텍스트를 추출
        _FILLED = re.compile(r'^[■●▣◉✔✓]$')
        _ANY_MARKER = re.compile(r'^[■●▣◉✔✓□○◎☐☑]$')
        if _ANY_MARKER.match(value):
            row_end_pos = re.search(r'===ROW_END===', scope[m.end():m.end() + 600])
            row_raw = scope[m.end(): m.end() + (row_end_pos.start() if row_end_pos else 600)]
            row_raw = re.sub(r'===\w+===', '', row_raw)
            lines = [l.strip() for l in row_raw.split('\n') if l.strip()]
            selected = []
            for i, line in enumerate(lines):
                if _FILLED.match(line) and i + 1 < len(lines):
                    selected.append(lines[i + 1])
            if selected:
                value = ', '.join(selected)

        logger.info("Field [%s] → [%s]", label, value[:80] if value else "(empty)")
        return value

    def norm_key(s: str) -> str:
        """공백 제거 (레이블-셀 매칭 비교 전용)"""
        return re.sub(r'\s+', '', s)

    def extract_table_rows(title: str, fields: list, scope: str) -> list[dict]:
        """표 섹션: 행 마커 기반(HWP) 또는 레거시 폴백으로 데이터 행을 추출한다."""
        labels = [f.get("label", "") for f in fields]
        # 공백 제거 정규화: HWP 개별 글자 공백 제거 후에도 매칭되도록
        labels_norm = {norm_key(lbl): lbl for lbl in labels}

        # HWP 헤더 셀 → 템플릿 레이블 별칭 (예: "회사명" → "소속")
        CELL_ALIASES: dict[str, str] = {
            "회사명": "소속",
        }

        def cell_matches_label(cell: str) -> str | None:
            """셀이 레이블과 일치하면 원본 레이블 반환, 아니면 None"""
            if cell in labels:
                return cell
            alias = CELL_ALIASES.get(cell) or CELL_ALIASES.get(norm_key(cell))
            if alias and alias in labels:
                return alias
            cn = norm_key(cell)
            if cn in labels_norm:
                return labels_norm[cn]
            # 단어 포함 매칭: 셀 텍스트가 레이블의 일부인 경우 (예: "시작" → "작업 시작 시간")
            # 단, 유일하게 하나의 레이블에만 포함될 때만 매칭
            if len(cn) >= 2:
                sub_matches = [lbl for lbl in labels if cn in norm_key(lbl)]
                if len(sub_matches) == 1:
                    return sub_matches[0]
            return None

        if '===ROW_END===' in scope:
            # HWP row-marker 방식: 헤더 행 감지 후 컬럼 인덱스로 매핑
            # ===TABLE_END=== 마커로 표 경계 분리 → 섹션 스코프에 복수 표가 포함될 때
            # (예: [담당자]~[세부 작업 절차] 사이에 개발 내용 표가 포함되는 경우)
            # 레이블 매칭 수가 가장 높은 표만 사용
            def _build_rows(text_chunk: str) -> list[list[str]]:
                segs = [s.strip() for s in text_chunk.split('===ROW_END===')]
                return [
                    ['' if c == '===EMPTY===' else c.replace('===NEWLINE===', '\n')
                     for c in seg.split('\n') if c.strip()]
                    for seg in segs if seg.strip()
                ]

            if '===TABLE_END===' in scope:
                chunks = scope.split('===TABLE_END===')
                chunk_rows_with_scores: list[tuple[list[list[str]], int]] = []
                for chunk in chunks:
                    if not chunk.strip():
                        continue
                    chunk_rows = _build_rows(chunk)
                    if not chunk_rows:
                        continue
                    score = max(
                        sum(1 for c in row if cell_matches_label(c) is not None)
                        for row in chunk_rows
                    )
                    chunk_rows_with_scores.append((chunk_rows, score))

                best_rows: list[list[str]] = []
                best_score = -1
                best_chunk_idx = -1
                for idx, (chunk_rows, score) in enumerate(chunk_rows_with_scores):
                    if score > best_score:
                        best_score = score
                        best_rows = chunk_rows
                        best_chunk_idx = idx

                # HWP can split one visual table into several TableBody nodes when
                # it crosses a page or contains nested tables. The continuation
                # body has only data rows (no repeated header), so it used to be
                # discarded when the highest-scoring chunk was selected. Append
                # subsequent numeric rows with the same column shape while
                # stopping at the next top-level table header.
                if best_chunk_idx >= 0 and best_rows and best_score > 0:
                    header_probe = max(
                        best_rows,
                        key=lambda row: sum(1 for c in row if cell_matches_label(c) is not None),
                    )
                    expected_len = len(header_probe)
                    for continuation_rows, _ in chunk_rows_with_scores[best_chunk_idx + 1:]:
                        first = next((row for row in continuation_rows if any(cell.strip() for cell in row)), [])
                        if not first:
                            continue
                        first_cell = first[0].strip() if first else ''
                        if re.fullmatch(r'\d+\.?', first_cell) and len(first) >= max(2, expected_len - 1):
                            best_rows.extend(continuation_rows)
                            continue
                        # A No./번호 header marks the next top-level table. Do
                        # not scan past it, otherwise its numeric rows could be
                        # mistaken for continuations of this section.
                        if re.fullmatch(r'no\.?|번호|n', first_cell, re.IGNORECASE) or any(
                            cell_matches_label(c) is not None for c in first
                        ):
                            break
                rows_as_cells = best_rows
            else:
                rows_as_cells = _build_rows(scope)

            # 템플릿 레이블을 가장 많이 포함하는 행을 헤더로 선택 (정규화 매칭 포함)
            header_idx, best_match = 0, -1
            for i, cells in enumerate(rows_as_cells):
                cnt = sum(1 for c in cells if cell_matches_label(c) is not None)
                if cnt > best_match:
                    best_match, header_idx = cnt, i

            logger.info("Table [%s] rows_as_cells: %s", title, rows_as_cells[:4])
            if best_match > 0:
                header_cells = rows_as_cells[header_idx]

                # 레이블-값 교대 배치 감지 (예: 작업 개요처럼 같은 행에 레이블|값|레이블|값)
                # 모든 행의 짝수 인덱스 셀에 레이블이 하나 이상 있어야 interleaved로 판정
                # (데이터 행에 레이블이 없으면 top-header 테이블로 간주)
                def is_interleaved(rows):
                    if not rows:
                        return False
                    return all(
                        any(cell_matches_label(row[i]) is not None for i in range(0, len(row), 2) if i < len(row))
                        for row in rows
                    )

                if is_interleaved(rows_as_cells):
                    # 레이블|값 교대 방식: 각 행에서 짝수=레이블, 홀수=값으로 추출
                    kv = {}
                    for row_cells in rows_as_cells:
                        for i in range(0, len(row_cells) - 1, 2):
                            matched_lbl = cell_matches_label(row_cells[i])
                            val = row_cells[i + 1] if i + 1 < len(row_cells) else ''
                            if matched_lbl is not None:
                                kv[matched_lbl] = val
                    result = [{lbl: kv.get(lbl, '') for lbl in labels}]
                    logger.info("Table [%s]: 1 row(s) (interleaved kv)", title)
                    return result

                # 일반 top-header 방식 (정규화 매칭으로 label_to_col 구성)
                label_to_col = {}
                for i, cell in enumerate(header_cells):
                    matched_lbl = cell_matches_label(cell)
                    if matched_lbl is not None:
                        label_to_col[matched_lbl] = i

                # 서브헤더 감지: 헤더 다음 행의 모든 셀이 미매핑 레이블과 매칭되면 서브헤더로 처리
                # (예: "작업 시간" 병합셀 아래 "시작" / "종료" 서브헤더)
                data_from = header_idx + 1
                sub_header_adjusted = False  # 병합셀 보정 여부
                no_pat = re.compile(r'^no\.?$|^번호$|^n$', re.IGNORECASE)
                if data_from < len(rows_as_cells):
                    sub_row = rows_as_cells[data_from]
                    unmatched = set(labels) - set(label_to_col.keys())
                    sub_mapped = [(cell_matches_label(c), idx) for idx, c in enumerate(sub_row)]
                    valid_sub = [(lbl, idx) for lbl, idx in sub_mapped
                                 if lbl is not None and lbl in unmatched]
                    # col-based: 빈 셀(rowspan 병합)도 포함될 수 있으므로
                    # 비어있지 않은 셀이 모두 레이블과 매칭되면 서브헤더로 판정
                    all_match_or_empty = all(
                        cell_matches_label(c) is not None or not c.strip()
                        for c in sub_row
                    )
                    if valid_sub and all_match_or_empty:
                        # 병합 헤더 셀 위치 탐색: No./번호 패턴이 아닌 첫 번째 미매핑 헤더 셀
                        parent_col = None
                        for i, cell in enumerate(header_cells):
                            if cell_matches_label(cell) is None and not no_pat.match(cell.strip()):
                                parent_col = i
                                break
                        if parent_col is not None and len(valid_sub) > 1:
                            # col-based: XML col 속성 기반 인덱스를 직접 사용 (확장 불필요)
                            for lbl, idx in valid_sub:
                                label_to_col[lbl] = idx
                            sub_header_adjusted = True
                        else:
                            for lbl, col in valid_sub:
                                label_to_col[lbl] = col
                        data_from = header_idx + 2  # 서브헤더 행 스킵

                # 복합 헤더 처리: "성함/직책" → 같은 컬럼의 값을 "/" 기준으로 분리
                # split_cols: {col_idx: [lbl1, lbl2, ...]} (순서대로 분리)
                split_cols: dict[int, list[str]] = {}
                for i, cell in enumerate(header_cells):
                    if '/' in cell:
                        parts = [p.strip() for p in cell.split('/')]
                        matched = [m for p in parts for m in [cell_matches_label(p)] if m is not None]
                        unassigned = [lbl for lbl in matched if lbl not in label_to_col]
                        if unassigned:
                            split_cols[i] = unassigned
                            for lbl in unassigned:
                                label_to_col[lbl] = i
                    elif cell_matches_label(cell) is None:
                        # 직접 매칭 안 되는 셀: 셀 텍스트 안에 레이블이 포함된 경우 처리
                        # 예: '테스트 데이터 비고' → '테스트 데이터', '비고' 각각 매핑
                        cell_norm = norm_key(cell)
                        if len(cell_norm) >= 2:
                            contained = [lbl for lbl in labels
                                         if len(norm_key(lbl)) >= 2 and norm_key(lbl) in cell_norm
                                         and lbl not in label_to_col]
                            for lbl in contained:
                                label_to_col[lbl] = i

                # HWP 페이지 분리 반복 헤더 셀 제거용 최대 열 수 계산
                no_in_header = bool(header_cells and no_pat.match(header_cells[0].strip()))
                if sub_header_adjusted:
                    # 서브헤더 확장 후 최대 컬럼 인덱스 + 1
                    max_data_len = (max(label_to_col.values()) + 1) if label_to_col else len(header_cells)
                else:
                    # No.가 헤더에 있으면 정확히 헤더 길이, 없으면 +1(No. 컬럼 여유)
                    max_data_len = len(header_cells) if no_in_header else len(header_cells) + 1

                result = []
                for data_cells in rows_as_cells[data_from:]:
                    # 반복 헤더 셀 제거 (HWP 페이지 분리 시 헤더가 직전 행에 합쳐지는 현상)
                    data_cells = data_cells[:max_data_len]
                    # No.(행번호) 컬럼: 병합셀 보정이 없고, 헤더보다 셀이 많고 첫 셀이 숫자면 오프셋 적용
                    offset = 0
                    if (not sub_header_adjusted
                            and len(data_cells) > len(header_cells)
                            and data_cells and re.match(r'^\d+$', data_cells[0])):
                        offset = 1
                    row_dict = {}
                    for lbl in labels:
                        col = label_to_col.get(lbl)
                        if col is not None:
                            idx = col + offset
                            raw_val = data_cells[idx] if idx < len(data_cells) else ''
                            if col in split_cols and lbl in split_cols[col]:
                                parts = [p.strip() for p in raw_val.split('/')]
                                lbl_idx = split_cols[col].index(lbl)
                                row_dict[lbl] = parts[lbl_idx] if lbl_idx < len(parts) else raw_val
                            else:
                                row_dict[lbl] = raw_val
                        else:
                            row_dict[lbl] = ''
                    result.append(row_dict)
                # 모든 값이 빈 행 제거 (HWP 서식용 빈 행 필터링)
                # any(r.values())만으로는 '\n' 등 공백·줄바꿈 셀이 truthy로 통과되므로 .strip() 적용
                filtered = []
                for _i, _r in enumerate(result):
                    if any(
                        v.strip() if isinstance(v, str) else bool(v)
                        for v in _r.values()
                    ):
                        filtered.append(_r)
                    else:
                        all_skipped.append({
                            "section": title,
                            "row": _i + 1,
                            "reason": "모든 필드가 비어 있음 (서식용 빈 행)",
                        })
                result = filtered
                logger.info("Table [%s]: %d row(s) (row-marker) label_to_col=%s", title, len(result), label_to_col)
                logger.info("Table [%s] rows: %s", title, result[:3])
                return result or [dict.fromkeys(labels, "")]

        # 레거시: 마지막 레이블 이후 줄 단위로 n개씩 묶기
        last_end = 0
        for label in labels:
            m = re.search(re.escape(label), scope)
            if m and m.end() > last_end:
                last_end = m.end()
        if last_end == 0:
            return [dict.fromkeys(labels, "")]
        lines = [
            l.strip()
            for l in scope[last_end:].split('\n')
            if l.strip() and not re.match(r'^\d+$', l) and '===ROW_END===' not in l
        ]
        n = len(labels)
        rows = [
            {labels[j]: lines[i + j] if i + j < len(lines) else "" for j in range(n)}
            for i in range(0, len(lines), n)
        ]
        logger.info("Table [%s]: %d row(s) (legacy)", title, len(rows))
        return rows or [dict.fromkeys(labels, "")]

    def parse_work_period(value: str) -> tuple[str, str]:
        """'작업 일시' 값을 시작/종료 datetime 문자열로 분리.
        예: "2026.04.02. 17:00-17:30"          → ("2026-04-02T17:00", "2026-04-02T17:30")
            "2026.04.02. 17:00 ~ 2026.04.03. 09:00" → ("2026-04-02T17:00", "2026-04-03T09:00")
            "02.05(목) 17:00 ~ 17:30"           → ("YYYY-02-05T17:00", "YYYY-02-05T17:30")
        """
        time_pat = r'(\d{1,2}):(\d{2})'
        full_date_pat = r'(\d{4})[./](\d{1,2})[./](\d{1,2})'
        short_date_pat = r'(\d{1,2})[./](\d{1,2})'  # MM.DD (연도 없음)

        cur_year = str(datetime.now(timezone.utc).year)

        # 시작: 4자리 연도 우선, 없으면 MM.DD 시도
        m_start = re.search(full_date_pat + r'[^:\d]*' + time_pat, value)
        if m_start:
            sy, smo, sd, sh, smi = m_start.groups()
        else:
            m_start = re.search(short_date_pat + r'[^:\d]*' + time_pat, value)
            if not m_start:
                return "", ""
            smo, sd, sh, smi = m_start.groups()
            sy = cur_year

        start_str = f"{sy}-{smo.zfill(2)}-{sd.zfill(2)}T{sh.zfill(2)}:{smi}"

        # 구분자(-/~) 이후 부분에서 종료 파싱
        after = value[m_start.end():]
        after = re.sub(r'^[\s\-~]+', '', after)

        m_end_dt = re.search(full_date_pat + r'[.\s]*' + time_pat, after)
        if m_end_dt:
            ey, emo, ed, eh, emi = m_end_dt.groups()
            end_str = f"{ey}-{emo.zfill(2)}-{ed.zfill(2)}T{eh.zfill(2)}:{emi}"
        else:
            m_end_t = re.search(time_pat, after)
            if m_end_t:
                eh, emi = m_end_t.groups()
                end_str = f"{sy}-{smo.zfill(2)}-{sd.zfill(2)}T{eh.zfill(2)}:{emi}"
            else:
                end_str = ""

        logger.info("parse_work_period [%s] → start=%s end=%s", value[:60], start_str, end_str)
        return start_str, end_str

    _CHECK_MARKS = re.compile(r'[√✓✔vVoOxX●■▣◉]')

    def _parse_checkbox_selection(value: str, options: list[str]) -> str:
        """"[  ] 개인 [ √ ] 공공기관 [  ] 비영리법인" 형태의 인라인 체크박스 목록에서
        체크 표시가 붙은 옵션만 골라낸다. 옵션 라벨 바로 앞 대괄호 안의 표시로 판단."""
        selected = [
            opt for opt in options
            if (m := re.search(r'\[([^\[\]]*)\]\s*' + re.escape(opt), value)) and _CHECK_MARKS.search(m.group(1))
        ]
        return ', '.join(selected)

    def convert_field_value(value: str, field_type: str, options: list[str] | None = None) -> str:
        """date/datetime 필드 값을 HTML input 형식으로 변환, select 필드는 체크된 옵션만 추출"""
        if not value:
            return value
        if field_type == 'select' and options:
            selected = _parse_checkbox_selection(value, options)
            if selected:
                return selected
        if field_type == 'date':
            m = re.search(r'(\d{4})[./\-](\d{2})[./\-](\d{2})', value)
            if m:
                return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        if field_type == 'datetime':
            m = re.search(r'(\d{4})[./\-](\d{1,2})[./\-](\d{1,2})[^:\d]*(\d{1,2}):(\d{2})', value)
            if m:
                return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}T{m.group(4).zfill(2)}:{m.group(5)}"
            # HWP 표에서는 날짜를 ``2026년 9월 16일(수) 08:39``처럼
            # 한글 단위와 요일을 포함해 내보내는 경우가 있다.
            m = re.search(r'(\d{4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일(?:\s*\([^)]*\))?\s*(\d{1,2}):(\d{2})', value)
            if m:
                return f"{m.group(1)}-{m.group(2).zfill(2)}-{m.group(3).zfill(2)}T{m.group(4).zfill(2)}:{m.group(5)}"
        if field_type == 'time':
            m = re.search(r'(\d{1,2}):(\d{2})', value)
            if m:
                return f"{m.group(1).zfill(2)}:{m.group(2)}"
        return value

    all_markers = re.findall(r'\[\s*[가-힣][가-힣\s]*[가-힣]\s*\]', text)
    logger.info("HWP section markers found: %s", all_markers)

    result = {}
    for section in sections:
        title = section.get("title", "")
        fields = section.get("fields", [])
        scope = get_section_text(title)
        logger.info("Section [%s] scope len=%d", title, len(scope))
        if section.get("multiple"):
            result[title] = extract_table_rows(title, fields, scope)
        else:
            # find_value 우선 시도
            vals = {
                f.get("label", ""): convert_field_value(
                    find_value(f.get("label", ""), scope, is_textarea=f.get("type") == "textarea"),
                    f.get("type", ""),
                    f.get("options"),
                )
                for f in fields
            }
            # 복합 레이블(예: "회사명/성함/직책") 처리
            # 복합 레이블 처리: "회사명/성함/직책" 또는 "회사명 성함 직책" 형태로
            # 여러 레이블이 한 셀에 합쳐진 경우 데이터를 분리하여 각 필드에 재할당
            field_labels = [f.get('label', '') for f in fields]
            lbl_pat = '|'.join(re.escape(l) for l in field_labels if l)
            # "/" 구분 패턴 우선, 없으면 공백 구분 패턴 탐색
            combo_m = re.search(r'(?:' + lbl_pat + r')(?:/(?:' + lbl_pat + r'))+', scope)
            if not combo_m:
                combo_m = re.search(r'(?:' + lbl_pat + r')(?:\s+(?:' + lbl_pat + r'))+', scope)
            if combo_m:
                raw_combo = combo_m.group(0)
                combo_parts = [p.strip() for p in re.split(r'[/\s]+', raw_combo) if p.strip()]
                # 모든 부분이 실제 필드 레이블과 매칭되는지 검증
                matched_lbls = [
                    next((l for l in field_labels if norm_key(l) == norm_key(p)), None)
                    for p in combo_parts
                ]
                if len(matched_lbls) >= 2 and all(m is not None for m in matched_lbls):
                    after = re.sub(r'===\w+===', '', scope[combo_m.end():combo_m.end()+200])
                    data_lines = [l.strip() for l in after.split('\n') if l.strip()]
                    # 레이블 조합 줄(예: 두 번째 "회사명/성함/직책") 건너뜀
                    field_labels_norm = {norm_key(l) for l in field_labels if l}
                    def _is_label_combo(line: str) -> bool:
                        parts = [p.strip() for p in line.split('/') if p.strip()]
                        return len(parts) >= 2 and all(norm_key(p) in field_labels_norm for p in parts)
                    actual_data_lines = [dl for dl in data_lines if not _is_label_combo(dl)]
                    if actual_data_lines:
                        if '/' in actual_data_lines[0]:
                            # 값이 한 셀에 "/" 구분으로 합쳐진 경우: "홍길동/홍/팀장"
                            data_parts = [p.strip() for p in actual_data_lines[0].split('/')]
                        else:
                            # 값이 각각 다른 셀(다른 줄)에 있는 경우: 줄마다 하나씩
                            data_parts = [l.strip() for l in actual_data_lines[:len(matched_lbls)]]
                        for i, matched in enumerate(matched_lbls):
                            if matched and i < len(data_parts) and data_parts[i]:
                                vals[matched] = data_parts[i]

            # 같은 필드에 여러 값이 있는 경우 모두 수집
            # 패턴 1: 레이블 이후 같은 행에 값 셀이 여러 개 (col 방향)
            # 패턴 2: 레이블이 행마다 반복 등장
            # 패턴 3: 첫 행 레이블 이후 행들이 ===EMPTY=== (병합 셀 rowspan)
            if '===ROW_END===' in scope:
                _lbl_norm_set = {norm_key(l) for l in field_labels if l}

                def _collect_val_cells(cells: list[str]) -> list[str]:
                    """레이블이 아닌 값 셀 수집. 다음 레이블을 만나면 중단."""
                    result = []
                    for c in cells:
                        if not c or c == '===EMPTY===':
                            continue
                        if norm_key(c) in _lbl_norm_set:
                            break  # 다음 필드 레이블에서 중단
                        v = re.sub(r'===\w+===', '', c).strip()
                        if v:
                            result.append(v)
                    return result

                for _f in fields:
                    _lbl = _f.get('label', '')
                    if not _lbl or _f.get('type') == 'textarea':
                        continue
                    _m = re.search(re.escape(_lbl), scope)
                    if not _m:
                        continue
                    _after = scope[_m.end():]
                    _re1 = re.search(r'===ROW_END===', _after)
                    if not _re1:
                        continue
                    # 레이블과 같은 행: 레이블 이후 모든 값 셀 수집
                    _first_cells = [c.strip() for c in _after[:_re1.start()].split('\n')]
                    # "/" 포함 복합 레이블(예: 회사명/성함/직책)만 같은 행 다중 값 수집
                    # 일반 레이블은 첫 번째 값 셀만 사용 (인터리브드 KV 테이블 오염 방지)
                    if '/' in _lbl:
                        _all_vals = _collect_val_cells(_first_cells)
                    else:
                        _fv = next(
                            (re.sub(r'===\w+===', '', c).strip()
                             for c in _first_cells
                             if c and c != '===EMPTY===' and norm_key(c) not in _lbl_norm_set),
                            ''
                        )
                        _all_vals = [_fv] if _fv else []
                    if not _all_vals:
                        continue
                    # 체크박스 패턴(■/□ 등 또는 "[ ] 개인 [√] 공공기관" 인라인 형태)이 포함된 경우
                    # find_value/convert_field_value의 체크박스 처리 결과를 그대로 유지 (재수집으로 덮어쓰지 않음)
                    _CB = re.compile(r'^[■●▣◉✔✓□○◎☐☑]')
                    _BRACKET_CB = re.compile(r'\[[^\[\]]*\]')
                    if any(_CB.match(v) or (_f.get('type') == 'select' and _BRACKET_CB.search(v)) for v in _all_vals):
                        continue
                    # 이후 행: ===EMPTY=== 또는 레이블 반복이면 추가 수집
                    _pos = _m.end() + _re1.end()
                    while _pos < len(scope):
                        _ne = re.search(r'===ROW_END===|===TABLE_END===', scope[_pos:])
                        _row = scope[_pos: _pos + (_ne.start() if _ne else len(scope) - _pos)]
                        _cells = [c.strip() for c in _row.split('\n')]
                        _fc = _cells[0] if _cells else ''
                        if _fc == '===EMPTY===' or norm_key(_fc) == norm_key(_lbl):
                            _extra = _collect_val_cells(_cells[1:] if norm_key(_fc) == norm_key(_lbl) else _cells[1:])
                            _all_vals.extend(_extra)
                        else:
                            break
                        if not _ne or scope[_pos + _ne.start():_pos + _ne.start() + 14] == '===TABLE_END===':
                            break
                        _pos = _pos + _ne.end()
                    if _all_vals:
                        vals[_lbl] = '\n'.join(_all_vals)

            # 작업 일시 → 작업 기간 (시작) / (종료) 자동 분리
            START_LBL, END_LBL, PERIOD_LBL = "작업 기간 (시작)", "작업 기간 (종료)", "작업 일시"
            if START_LBL in vals and END_LBL in vals:
                if not vals[START_LBL] and not vals[END_LBL]:
                    jil_raw = find_value(PERIOD_LBL, scope)
                    if jil_raw:
                        s, e = parse_work_period(jil_raw)
                        fields_map = {f.get("label", ""): f for f in fields}
                        if s:
                            vals[START_LBL] = convert_field_value(s, fields_map.get(START_LBL, {}).get("type", "datetime"))
                        if e:
                            vals[END_LBL] = convert_field_value(e, fields_map.get(END_LBL, {}).get("type", "datetime"))
            if not any(vals.values()) and '===ROW_END===' in scope:
                # 모든 값이 비어있고 테이블 구조면 top-header 방식으로 재시도 (예: 개발 내용)
                rows = extract_table_rows(title, fields, scope)
                if not rows:
                    result[title] = vals
                elif len(rows) == 1:
                    result[title] = rows[0]
                else:
                    # 여러 행은 필드별로 합쳐서 단일 값으로 반환
                    merged = {}
                    for f in fields:
                        lbl = f.get("label", "")
                        col_vals = [r.get(lbl, '') for r in rows if r.get(lbl, '')]
                        merged[lbl] = '\n'.join(col_vals)
                    result[title] = merged
            else:
                result[title] = vals

    logger.info("Parsed sections: %s", list(result.keys()))
    logger.info("Skipped rows: %d", len(all_skipped))
    return result, all_skipped


_IMG_MARKER_RE = re.compile(r'===IMG:(\d+)===')
_STRUCTURAL_MARKER_RE = re.compile(r'===(?:ROW_END|TABLE_END|EMPTY|NEWLINE)===')


def _extract_hwp_image_groups(text: str) -> list[list[str]]:
    """추출된 텍스트에서 연속으로 등장하는 ===IMG:N=== 마커들을 그룹으로 묶는다.

    HWP 작업계획서/결과서류는 사진 여러 장을 나란히 배치하려고 표 셀 안에 중첩 표를
    또 넣는 경우가 흔한데, 이 중첩 표는 outer table의 행/열 구조와 연결되지 않은 채
    별도 구간으로 추출된다. 그래서 "어느 셀에 속했는지"는 알 수 없지만, 두 이미지
    마커 사이에 (구조 마커 제외) 실제 텍스트가 전혀 없다면 같은 사진 묶음(같은 행에
    나란히 배치하려던 것)일 가능성이 높다는 점을 이용해 묶는다.
    """
    matches = list(_IMG_MARKER_RE.finditer(text))
    if not matches:
        return []
    groups: list[list[str]] = []
    current: list[str] = [matches[0].group(1)]
    for prev, cur in zip(matches, matches[1:]):
        between = _STRUCTURAL_MARKER_RE.sub('', text[prev.end():cur.start()]).strip()
        if between:
            groups.append(current)
            current = []
        current.append(cur.group(1))
    groups.append(current)
    return groups


def _extract_hwp_image_group_captions(text: str, id_groups: list[list[str]]) -> list[str]:
    """각 이미지 그룹의 캡션 후보 텍스트를 구조 마커를 제거해 반환.

    "사진 첨부" 부록처럼 이미지가 본문 표와 분리된 별도 영역에 있을 때, 실제
    문서에서 확인한 전형적 구조는:
        (이미지 행) ===ROW_END=== (캡션 행) ===EMPTY=== ===ROW_END/TABLE_END===
    즉 캡션은 이미지 그룹 자신의 행이 끝나는 ROW_END 바로 다음 행에 온다 —
    그래서 "그룹 자신의 ROW_END"를 하나 건너뛴 다음, 그 다음 경계(EMPTY/ROW_END/
    TABLE_END)까지를 캡션으로 취한다. 뒤에 아무 것도 못 찾으면 대칭적으로 앞쪽도
    같은 방식으로 시도한다(문서에 따라 캡션이 이미지보다 먼저 나올 수도 있으므로).
    """
    start_pos: dict[str, int] = {}
    end_pos: dict[str, int] = {}
    for m in _IMG_MARKER_RE.finditer(text):
        start_pos.setdefault(m.group(1), m.start())
        end_pos.setdefault(m.group(1), m.end())

    boundary_re = re.compile(r'===(?:ROW_END|TABLE_END|EMPTY)===')
    leading_junk_re = re.compile(r'^(?:\s*===(?:ROW_END|TABLE_END|EMPTY)===\s*)+')
    trailing_junk_re = re.compile(r'(?:\s*===(?:ROW_END|TABLE_END|EMPTY)===\s*)+$')

    def take_after(window: str) -> str:
        """window 맨 앞에 연속된 경계 마커(그룹 자신의 행 끝 + 옆 빈 셀 등)를 전부
        건너뛰고, 실제 내용이 시작되는 지점부터 다음 경계까지를 반환."""
        rest = leading_junk_re.sub('', window)
        nm = boundary_re.search(rest)
        return rest[:nm.start()] if nm else rest

    def take_before(window: str) -> str:
        """window 맨 뒤에 연속된 경계 마커(그룹 자신의 행 시작 + 옆 빈 셀 등)를 전부
        건너뛰고, 그 앞의 마지막 경계 이후(=실제 내용이 끝나는 지점)까지를 반환."""
        rest = trailing_junk_re.sub('', window)
        last = None
        for last in boundary_re.finditer(rest):
            pass
        return rest[last.end():] if last else rest

    captions = []
    for g in id_groups:
        sp, ep = start_pos.get(g[0]), end_pos.get(g[-1])
        if sp is None or ep is None:
            captions.append('')
            continue
        chosen = take_after(text[ep:ep + 500])
        if not chosen.strip():
            chosen = take_before(text[max(0, sp - 500):sp])
        cleaned = _STRUCTURAL_MARKER_RE.sub(' ', chosen).replace('\n', ' ')
        captions.append(re.sub(r'\s+', ' ', cleaned).strip())
    return captions


def _section_scope(text: str, all_titles: list[str], title: str) -> str:
    """섹션 제목 마커([제목]) 기준으로 스코프 텍스트를 잘라 반환.
    _extract_form_data 내부의 동일 로직(마커 없으면 이전 섹션 시작부터 전체 반환)을
    컬럼 기반 이미지 자동 배치 전용으로 재사용하기 위해 독립 함수로 둔다."""
    def sec_pattern(t: str) -> str:
        return (
            r'(?<![가-힣A-Za-z0-9_])\[\s*'
            + re.escape(t)
            + r'\s*\](?=\s*(?:===NEWLINE===|===ROW_END===|===TABLE_END===|\r?\n|$))'
        )

    def bounds(t: str) -> tuple[int, int] | None:
        m = re.search(sec_pattern(t), text, re.DOTALL)
        if not m:
            return None
        start = m.end()
        end = len(text)
        for other in all_titles:
            if other == t:
                continue
            om = re.search(sec_pattern(other), text[start:], re.DOTALL)
            if om and start + om.start() < end:
                end = start + om.start()
        km = re.search(
            r'(?<![가-힣A-Za-z0-9_])\[\s*[가-힣][가-힣\s]*[가-힣]\s*\]'
            r'(?=\s*(?:===NEWLINE===|===ROW_END===|===TABLE_END===|\r?\n|$))',
            text[start:],
        )
        if km and start + km.start() < end:
            end = start + km.start()
        return start, end

    b = bounds(title)
    if b:
        return text[b[0]:b[1]]
    idx = all_titles.index(title) if title in all_titles else -1
    if idx > 0:
        for prev in reversed(all_titles[:idx]):
            pb = bounds(prev)
            if pb:
                return text[pb[0]:]
    return text


def _extract_multicolumn_image_tables(scope: str) -> list[list[list[str]]]:
    """스코프 내 ===TABLE_END===로 구분된 표들 중 이미지가 포함된 표를 문서 순서대로
    찾아, 각 표를 컬럼 인덱스별 이미지 bindata-id 리스트로 변환해 반환.

    "작업 전/작업 후 사진"처럼 좌우 컬럼으로 사진을 나눠 배치하는 결과보고서 표는
    캡션 문구가 문서마다 달라 텍스트 매칭으로는 신뢰할 수 없지만, 컬럼 위치는 HWP
    표 객체 자체의 구조 정보(_parse_hwp_xml에서 채운 col 순서)라 문서와 무관하게
    안정적이다 — ===ROW_END===로 나뉜 각 행 안에서 줄바꿈(\n) 순서가 곧 컬럼 인덱스.
    """
    chunks = scope.split('===TABLE_END===')
    tables: list[list[list[str]]] = []
    for chunk in chunks:
        if '===IMG:' not in chunk:
            continue
        rows = [r for r in chunk.split('===ROW_END===') if r.strip()]
        col_images: dict[int, list[str]] = {}
        max_cols = 0
        for row in rows:
            cells = [c for c in row.split('\n') if c.strip()]
            max_cols = max(max_cols, len(cells))
            for c_idx, cell in enumerate(cells):
                ids = _IMG_MARKER_RE.findall(cell)
                if ids:
                    col_images.setdefault(c_idx, []).extend(ids)
        if not col_images:
            continue
        tables.append([col_images.get(c, []) for c in range(max_cols)])
    return tables


def _pull_inline_row_images(rows: list[dict], image_fields: list[str], hwp_bindata_map: dict[str, str]) -> set[str]:
    """사진 전용 컬럼이 없는 표(예: "세부 작업 내용"처럼 스크린샷이 본문 텍스트 셀
    안에 인라인으로 섞여 있는 경우)에서, 각 행의 텍스트 필드 값에 남아있는
    ===IMG:N=== 마커를 찾아 같은 행의 이미지 타입 필드로 옮긴다.

    _extract_form_data가 이미 행 단위로 셀을 정확히 매칭해뒀기 때문에, 마커가 어느
    행의 텍스트에 있었는지는 이미 확정된 사실이다 — 문서 전체를 훑어 캡션이나 순서로
    "이 이미지가 어느 행 것인지" 추정할 필요가 없어 이전에 실패했던 방식과 다르다.
    """
    placed: set[str] = set()
    if not image_fields:
        return placed
    for row in rows:
        found_ids: list[str] = []
        for key in list(row.keys()):
            if key in image_fields:
                continue
            val = row.get(key)
            if not isinstance(val, str) or '===IMG:' not in val:
                continue
            ids = _IMG_MARKER_RE.findall(val)
            if not ids:
                continue
            found_ids.extend(ids)
            cleaned = _IMG_MARKER_RE.sub('', val)
            row[key] = re.sub(r'\n{3,}', '\n\n', cleaned).strip()
        if not found_ids:
            continue
        urls = [hwp_bindata_map[i] for i in found_ids if i in hwp_bindata_map]
        if not urls:
            continue
        for f in image_fields:
            if not row.get(f):
                row[f] = urls
                placed.update(found_ids)
                break
    return placed


def _strip_image_markers(extracted: dict) -> dict:
    """자동 배치를 포기하고 수동 배치만 지원하기로 함에 따라, ===IMG:N=== 마커는
    어느 필드에도 채워 넣지 않고 텍스트에서 제거만 한다 (사용자에게 마커 원문이
    노출되지 않도록). 실제 이미지는 image_groups로 캡션과 함께 반환해 수동 배치
    패널에서 사용자가 직접 배치하게 한다."""
    def clean(val: Any) -> Any:
        if isinstance(val, str) and '===IMG:' in val:
            return re.sub(r'\s*===IMG:\d+===\s*', ' ', val).strip()
        return val

    for key, val in list(extracted.items()):
        if isinstance(val, list):
            for row in val:
                if isinstance(row, dict):
                    for k in list(row.keys()):
                        row[k] = clean(row[k])
        elif isinstance(val, dict):
            for k in list(val.keys()):
                val[k] = clean(val[k])
    return extracted


@router.post("/import")
async def import_entry_from_file(
    file: UploadFile = File(...),
    template_id: str = Form(...),
    current_user: UserPublic = Depends(get_current_user),
) -> dict:
    """Parse a HWP file and extract form data."""
    tmpl_col = MongoClientManager.get_form_templates_collection()
    try:
        tmpl_oid = ObjectId(template_id)
    except Exception:
        raise HTTPException(status_code=400, detail="잘못된 template_id입니다.")
    tmpl = await tmpl_col.find_one({"_id": tmpl_oid})
    if not tmpl:
        raise HTTPException(status_code=404, detail="템플릿을 찾을 수 없습니다.")

    content = await file.read()
    if len(content) > MAX_IMPORT_FILE_SIZE:
        raise HTTPException(status_code=413, detail="파일 크기가 50MB를 초과합니다.")

    filename = (file.filename or "").lower()

    images: list[str] = []
    hwp_bindata_map: dict[str, str] = {}
    if filename.endswith(".hwp"):
        text = await _extract_hwp_text(content)
        images, hwp_bindata_map = _extract_hwp_images(content)
    else:
        raise HTTPException(status_code=415, detail="지원하지 않는 파일 형식입니다. HWP 파일을 업로드하세요.")

    if not text.strip():
        raise HTTPException(status_code=422, detail="파일에서 텍스트를 추출할 수 없습니다.")

    extracted, skipped = _extract_form_data(text, tmpl.get("sections", []))

    # 좌우 컬럼(예: 작업 전/작업 후, 개발서버/운영서버)으로 사진을 나눠 배치하는 표는
    # 컬럼 위치가 HWP 표 객체 자체의 구조 정보라 문서마다 다른 캡션 문구에 기대지
    # 않고도 신뢰할 수 있다 — "multiple" 섹션에 이미지 타입 필드가 있으면 이 방식으로
    # 우선 자동 배치를 시도한다. 배치된 이미지는 아래 캡션 묶음 후보에서 제외한다.
    auto_placed_ids: set[str] = set()
    if hwp_bindata_map:
        all_titles = [s.get("title", "") for s in tmpl.get("sections", [])]
        for section in tmpl.get("sections", []):
            if not section.get("multiple"):
                continue
            image_fields = [f.get("label", "") for f in section.get("fields", []) if f.get("type") == "image"]
            if not image_fields:
                continue
            title = section.get("title", "")
            scope = _section_scope(text, all_titles, title)
            photo_tables = _extract_multicolumn_image_tables(scope)
            # 섹션 스코프가 겹칠 수 있어(브라켓 마커 없는 문서는 전체 텍스트로 폴백됨)
            # 컬럼 수가 이 섹션의 이미지 필드 개수와 정확히 일치하는 표만 신뢰한다.
            # 그래야 "서명"처럼 이미지 필드가 1개뿐인 무관한 섹션이 2컬럼 사진표를
            # 잘못 가져가는 것을 막을 수 있다.
            photo_tables = [t for t in photo_tables if len(t) == len(image_fields)]

            if photo_tables:
                existing_rows = extracted.get(title) or []
                blank_row = {f.get("label", ""): "" for f in section.get("fields", [])}
                existing_has_content = any(
                    any(str(v).strip() for v in row.values()) for row in existing_rows
                )
                # photo_tables[i]가 existing_rows[i]와 같은 항목이라는 보장은 인덱스만으론
                # 없다 — 텍스트 행 추출(레거시 줄 단위 묶기 폴백 포함)과 사진 표 스캔은
                # 서로 다른 방식으로 행을 센다. 개수가 안 맞는데도 그냥 붙이면 사진 없는
                # 항목이 있을 때 사진이 죄다 맨 위 행으로 쏠리는 오배치가 난다. 그래서:
                #  - 텍스트 추출이 아예 실패해 빈 행뿐이면(원래 신뢰할 정보가 없었으므로)
                #    사진 표 구조를 그대로 행으로 쓴다.
                #  - 텍스트 추출이 뭔가 찾았는데 행 개수가 사진 표 개수와 다르면, 어느
                #    행 것인지 확신할 수 없으므로 자동 배치를 포기하고(사진은 아래
                #    수동 배치 패널로 넘어감) 텍스트 행은 그대로 둔다.
                if not existing_has_content:
                    new_rows = []
                    for cols in photo_tables:
                        row = dict(blank_row)
                        for f_idx, field_label in enumerate(image_fields):
                            ids = cols[f_idx] if f_idx < len(cols) else []
                            urls = [hwp_bindata_map[bid] for bid in ids if bid in hwp_bindata_map]
                            if urls:
                                row[field_label] = urls
                                auto_placed_ids.update(ids)
                        new_rows.append(row)
                    extracted[title] = new_rows
                elif len(existing_rows) == len(photo_tables):
                    new_rows = []
                    for i, cols in enumerate(photo_tables):
                        row = dict(existing_rows[i])
                        for f_idx, field_label in enumerate(image_fields):
                            ids = cols[f_idx] if f_idx < len(cols) else []
                            urls = [hwp_bindata_map[bid] for bid in ids if bid in hwp_bindata_map]
                            if urls:
                                row[field_label] = urls
                                auto_placed_ids.update(ids)
                        new_rows.append(row)
                    extracted[title] = new_rows
                # else: 개수 불일치 — 자동 배치하지 않음 (auto_placed_ids에 추가 안 하므로
                # 아래에서 캡션 묶음으로 수동 배치 패널에 남는다)
            else:
                # 사진 전용 컬럼 구조가 아니면(예: "세부 작업 내용"처럼 스크린샷이
                # 본문 텍스트 셀 안에 인라인으로 섞여 있는 경우), 같은 행의 텍스트
                # 필드에 남아있는 마커를 그 행의 이미지 필드로 옮긴다. 행 매칭은
                # _extract_form_data가 이미 확정해뒀으므로 추가 추정이 필요 없다.
                rows = extracted.get(title) or []
                auto_placed_ids |= _pull_inline_row_images(rows, image_fields, hwp_bindata_map)

    # 위 두 방식으로도 배치되지 않고 남은 이미지는 어느 필드/행에 자동 배치할지
    # 신뢰할 수 있는 방법이 없어(문서마다 사진-본문 연관 관습이 달라 순서/캡션 매칭
    # 모두 실제 문서에서 어긋남을 확인) 자동 배치를 하지 않는다. 대신 캡션과 함께
    # 묶어서 반환해 사용자가 수동 배치 패널에서 직접 드래그해 넣도록 한다.
    image_groups: list[dict[str, Any]] = []
    if hwp_bindata_map:
        extracted = _strip_image_markers(extracted)
        id_groups = _extract_hwp_image_groups(text)
        captions = _extract_hwp_image_group_captions(text, id_groups)
        for g, cap in zip(id_groups, captions):
            g_remaining = [i for i in g if i not in auto_placed_ids]
            imgs = [hwp_bindata_map[i] for i in g_remaining if i in hwp_bindata_map]
            if imgs:
                image_groups.append({"caption": cap, "images": imgs})
        images = [img for grp in image_groups for img in grp["images"]]

    original_file = _save_original_file(content, file.filename or "", file.content_type)
    return {
        "data": extracted,
        "skipped": skipped,
        "images": images,
        "image_groups": image_groups,
        "original_file": original_file,
    }


async def _email_to_name_map() -> dict[str, str]:
    """이메일 → 이름 변환 맵 (full_name 없으면 email 그대로)"""
    users_col = MongoClientManager.get_users_collection()
    return {
        doc["email"]: doc.get("full_name") or doc["email"]
        async for doc in users_col.find({}, {"email": 1, "full_name": 1})
    }


def _strip_images(data: Any) -> Any:
    """목록 조회 시 base64 이미지 값을 빈 문자열로 대체해 응답 크기를 줄입니다."""
    if isinstance(data, str):
        return "" if data.startswith("data:image/") else data
    if isinstance(data, list):
        return [_strip_images(v) for v in data]
    if isinstance(data, dict):
        return {k: _strip_images(v) for k, v in data.items()}
    return data


IMAGE_MAX_DIMENSION = 1600  # 긴 변 기준 — 화면 표시에는 충분하고 파일 크기를 크게 줄임
IMAGE_JPEG_QUALITY = 85


def _persist_image_value(value: str) -> str:
    """base64 data URL이면 디스크에 파일로 저장하고 정적 서빙 URL로 대체.
    이미 URL(기존 저장된 값을 그대로 재제출한 경우)이면 그대로 둔다.

    HWP에서 추출한 스크린샷은 BMP(무압축)인 경우가 흔해 원본 그대로 저장하면
    상세 화면을 열 때 이미지 로딩만으로 체감 지연이 생긴다(수 MB짜리가 여러 장).
    SVG를 제외한 래스터 이미지는 JPEG로 재인코딩하고 큰 변을 축소해 저장한다."""
    m = _DATA_URL_RE.match(value)
    if not m:
        return value
    ext = m.group("ext").split("+")[0].lower()  # e.g. svg+xml -> svg
    try:
        raw = base64.b64decode(m.group("b64"))
    except Exception:
        logger.warning("Failed to decode base64 image value; leaving as-is")
        return value

    os.makedirs(IMAGE_UPLOAD_DIR, exist_ok=True)

    stored_bytes, stored_ext = raw, ext
    if ext != "svg":
        try:
            from PIL import Image
            img = Image.open(io.BytesIO(raw))
            img.load()
            if img.mode not in ("RGB", "L"):
                img = img.convert("RGB")
            if max(img.size) > IMAGE_MAX_DIMENSION:
                img.thumbnail((IMAGE_MAX_DIMENSION, IMAGE_MAX_DIMENSION), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, format="JPEG", quality=IMAGE_JPEG_QUALITY, optimize=True)
            stored_bytes, stored_ext = buf.getvalue(), "jpg"
        except Exception as e:
            logger.warning("이미지 재인코딩 실패, 원본 형식으로 저장: %s", e)

    filename = f"{uuid.uuid4().hex}.{stored_ext}"
    path = os.path.join(IMAGE_UPLOAD_DIR, filename)
    with open(path, "wb") as f:
        f.write(stored_bytes)
    return f"/api/uploads/form_entries/{filename}"


def _persist_images(data: Any) -> Any:
    """제출된 data를 재귀 순회하며 base64 이미지 값을 디스크 파일로 externalize.
    MongoDB 16MB 문서 크기 제한을 피하기 위해 create/patch 시 반드시 거쳐야 한다."""
    if isinstance(data, str):
        return _persist_image_value(data)
    if isinstance(data, list):
        return [_persist_images(v) for v in data]
    if isinstance(data, dict):
        return {k: _persist_images(v) for k, v in data.items()}
    return data


def _save_original_file(content: bytes, filename: str, content_type: str | None) -> dict[str, Any]:
    """Persist the uploaded source document so an imported entry can download it later."""
    os.makedirs(ORIGINAL_FILE_UPLOAD_DIR, exist_ok=True)
    original_name = os.path.basename(filename).strip() or "original-document"
    suffix = os.path.splitext(original_name)[1].lower()
    if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
        suffix = ""
    stored_name = f"{uuid.uuid4().hex}{suffix}"
    with open(os.path.join(ORIGINAL_FILE_UPLOAD_DIR, stored_name), "wb") as stream:
        stream.write(content)
    return FormOriginalFile(
        url=f"/api/uploads/form_entries/originals/{stored_name}",
        original_name=original_name,
        content_type=content_type or "application/octet-stream",
        size=len(content),
    ).model_dump()



@router.get('/asset-options')
async def work_document_asset_options(search: str = Query('', max_length=200),
                                      category: AssetCategory | None = None,
                                      current_user: UserPublic = Depends(get_current_user)):
    work_document_assets.require_job(current_user)
    return await work_document_assets.search_assets(search, category)


@router.get('/by-asset/{asset_id}')
async def work_documents_for_asset(asset_id: str, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100),
                                   current_user: UserPublic = Depends(get_current_user)):
    work_document_assets.require_job(current_user)
    return await work_document_assets.asset_history(asset_id, offset, limit)


async def _require_entry_access(template_id, user: UserPublic):
    if user.is_admin or 'job' in (user.permissions or []) or not ObjectId.is_valid(template_id):
        return
    template = await MongoClientManager.get_form_templates_collection().find_one(
        {'_id': ObjectId(template_id)}, {'menu': 1})
    if template and work_document_assets.is_work_document(template):
        work_document_assets.require_job(user)


@router.get("", response_model=list[FormEntryOut])
async def list_entries(
    template_id: str = Query(...),
    include_deleted: bool = Query(False),
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_form_entries_collection()
    await _require_entry_access(template_id, current_user)
    query: dict = {"template_id": template_id}
    if not include_deleted:
        query["is_deleted"] = {"$ne": True}
    docs = [doc async for doc in col.find(query).sort("created_at", -1)]

    name_map = await _email_to_name_map()

    def resolve(val: str | None) -> str | None:
        if val is None:
            return None
        return name_map.get(val, val)

    for doc in docs:
        doc["created_by"] = resolve(doc.get("created_by"))
        doc["updated_by"] = resolve(doc.get("updated_by"))
        doc["data"] = _strip_images(doc.get("data", {}))

    await work_document_assets.hydrate(docs)
    return [_to_out(doc, include_revision_history=False) for doc in docs]


@router.post("/import-markdown")
async def import_markdown_file(
    file: UploadFile = File(...),
    current_user: UserPublic = Depends(get_current_user),
):
    _ensure_work_document_import_format(file.filename)
    content = await file.read(MAX_IMPORT_FILE_SIZE + 1)
    if len(content) > MAX_IMPORT_FILE_SIZE:
        raise HTTPException(status_code=413, detail="파일 크기가 50MB를 초과합니다.")
    try:
        markdown, warnings = await asyncio.to_thread(import_document, content, file.filename or '')
    except DocumentImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning('Markdown import failed: %s', type(exc).__name__)
        raise HTTPException(status_code=422, detail="문서 변환에 실패했습니다. HWP, HWPX, DOC, DOCX 파일을 확인해 주세요.") from exc
    if not markdown.strip():
        raise HTTPException(status_code=422, detail="문서에서 내용을 추출하지 못했습니다.")
    return {"markdown": markdown, "warnings": warnings}


@router.post('/import-form')
async def import_original_form(file: UploadFile = File(...), template_id: str = Form(...), current_user: UserPublic = Depends(get_current_user)):
    from app.services.work_form_import import map_document
    template = await MongoClientManager.get_form_templates_collection().find_one({'_id': parse_oid(template_id)})
    if not template:
        raise HTTPException(status_code=404, detail='양식을 찾을 수 없습니다.')
    _ensure_work_document_import_format(file.filename)
    content = await file.read()
    if len(content) > MAX_IMPORT_FILE_SIZE:
        raise HTTPException(status_code=413, detail='파일 크기가 50MB를 초과합니다.')
    try:
        markdown, warnings = await asyncio.to_thread(import_document, content, file.filename or '')
        data, mapping_warnings = await asyncio.to_thread(
            map_document,
            markdown,
            template.get('sections', []),
        )
    except DocumentImportError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning('Original form import failed: %s', type(exc).__name__)
        raise HTTPException(status_code=422, detail='양식 변환에 실패했습니다. 파일을 확인해 주세요.') from exc
    final_warnings = warnings + mapping_warnings
    original_file = _save_original_file(content, file.filename or "", file.content_type)
    return {
        'data': data,
        'warnings': final_warnings,
        'mapping_warnings': mapping_warnings,
        'original_file': original_file,
    }


@router.post('/export-document')
async def export_document(payload: FormDocumentExport, current_user: UserPublic = Depends(get_current_user)):
    entry_oid = None
    if payload.entry_id:
        if not payload.reason or not payload.reason.strip():
            raise HTTPException(status_code=422, detail="내보내기 사유를 입력해 주세요.")
        entry_oid = parse_oid(payload.entry_id, "잘못된 작업 문서 ID입니다.")
        entry = await MongoClientManager.get_form_entries_collection().find_one(
            {"_id": entry_oid}, {"_id": 1, "is_deleted": 1}
        )
        if not entry or entry.get("is_deleted"):
            raise HTTPException(status_code=404, detail="작업 문서를 찾을 수 없습니다.")
    elif payload.reason:
        raise HTTPException(status_code=422, detail="이력을 남기려면 작업 문서 ID가 필요합니다.")

    try:
        if payload.format == 'md-zip':
            content = await asyncio.to_thread(export_markdown_zip, payload.markdown, payload.markdown_filename)
        else:
            from app.services.work_form_export import original_form_markup
            markup = original_form_markup(payload.original_form.model_dump()) if payload.original_form else payload.markdown
            content = await asyncio.to_thread(export_hwp if payload.format == 'hwp' else export_docx, markup)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except Exception as exc:
        logger.warning('Document export failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail='문서 변환에 실패했습니다. 잠시 후 다시 시도해 주세요.') from exc
    if entry_oid is not None:
        try:
            await MongoClientManager.get_form_entry_export_history_collection().insert_one({
                "entry_id": str(entry_oid),
                "format": payload.format,
                "reason": payload.reason.strip(),
                "exported_at": _now(),
                "exported_by": current_user.email,
            })
        except Exception as exc:
            logger.exception("Work document export history save failed: entry=%s", entry_oid)
            raise HTTPException(status_code=503, detail="내보내기 이력을 저장하지 못했습니다. 다시 시도해 주세요.") from exc

    mime = 'application/zip' if payload.format == 'md-zip' else ('application/x-hwp' if payload.format == 'hwp' else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')
    extension = 'zip' if payload.format == 'md-zip' else payload.format
    return Response(content, media_type=mime, headers={'Content-Disposition': f'attachment; filename="work-document.{extension}"'})


# Legacy helpers retained for recovery; the UI uses export-document.
async def export_entry_hwpx(entry_id: str, current_user: UserPublic = Depends(get_current_user)):
    doc = await MongoClientManager.get_form_entries_collection().find_one({"_id": parse_oid(entry_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    markdown = markdown_from_data(doc.get('data', {}))
    if markdown is None:
        raise HTTPException(status_code=422, detail="수정 화면에서 Markdown 문서로 저장한 후 내보내 주세요.")
    try:
        content = await asyncio.to_thread(export_hwpx, markdown)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return Response(content, media_type='application/hwp+zip', headers={
        'Content-Disposition': f'attachment; filename="work-document-{entry_id}.hwpx"',
    })


async def export_entry_hwp(entry_id: str, current_user: UserPublic = Depends(get_current_user)):
    doc = await MongoClientManager.get_form_entries_collection().find_one({"_id": parse_oid(entry_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="문서를 찾을 수 없습니다.")
    markdown = markdown_from_data(doc.get('data', {}))
    if markdown is None:
        raise HTTPException(status_code=422, detail="수정 화면에서 Markdown 문서로 저장한 후 내보내 주세요.")
    try:
        content = await asyncio.to_thread(export_hwp, markdown)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except (FileNotFoundError, subprocess.SubprocessError) as exc:
        logger.warning('HWP export failed: %s', type(exc).__name__)
        raise HTTPException(status_code=503, detail="한글 문서 변환에 실패했습니다. 잠시 후 다시 시도해 주세요.") from exc
    return Response(content, media_type='application/x-hwp', headers={
        'Content-Disposition': f'attachment; filename="work-document-{entry_id}.hwp"',
    })


@router.get("/{entry_id}", response_model=FormEntryOut)
async def get_entry(
    entry_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_form_entries_collection()
    doc = await col.find_one({"_id": parse_oid(entry_id)})
    if not doc:
        raise HTTPException(status_code=404, detail="찾을 수 없습니다.")

    await _require_entry_access(doc.get("template_id"), current_user)
    name_map = await _email_to_name_map()
    doc["created_by"] = name_map.get(doc.get("created_by", ""), doc.get("created_by"))
    doc["updated_by"] = name_map.get(doc.get("updated_by", ""), doc.get("updated_by"))
    _resolve_revision_names(doc, name_map)
    await work_document_assets.hydrate([doc])
    return _to_out(doc)


@router.get("/{entry_id}/history/{version}", response_model=FormEntryRevisionDetailOut)
async def get_entry_revision(
    entry_id: str,
    version: int = Path(..., ge=1),
    current_user: UserPublic = Depends(get_current_user),
):
    entry_oid = parse_oid(entry_id)
    entry = await MongoClientManager.get_form_entries_collection().find_one({"_id": entry_oid}, {"template_id": 1})
    if not entry:
        raise HTTPException(status_code=404, detail="작업 문서를 찾을 수 없습니다.")
    await _require_entry_access(entry.get("template_id"), current_user)
    revision = await MongoClientManager.get_form_entry_revisions_collection().find_one(
        {"entry_id": str(entry_oid), "version": version}
    )
    if not revision:
        raise HTTPException(
            status_code=404,
            detail="이 수정 이력은 비교 자료가 저장되기 전에 생성되어 Before/After를 표시할 수 없습니다.",
        )
    name_map = await _email_to_name_map()
    changed_by = revision.get("changed_by")
    return FormEntryRevisionDetailOut(
        version=revision["version"],
        changed_at=fmt_dt(revision.get("changed_at")),
        changed_by=name_map.get(changed_by, changed_by) if changed_by else None,
        changed_sections=revision.get("changed_sections", []),
        changes=revision.get("changes", []),
        changes_truncated=revision.get("changes_truncated", False),
    )


@router.get("/{entry_id}/export-history", response_model=list[FormEntryExportHistoryOut])
async def get_entry_export_history(
    entry_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    entry_oid = parse_oid(entry_id, "잘못된 작업 문서 ID입니다.")
    entry = await MongoClientManager.get_form_entries_collection().find_one(
        {"_id": entry_oid}, {"template_id": 1}
    )
    if not entry:
        raise HTTPException(status_code=404, detail="작업 문서를 찾을 수 없습니다.")

    await _require_entry_access(entry.get("template_id"), current_user)
    name_map = await _email_to_name_map()
    history = MongoClientManager.get_form_entry_export_history_collection()
    records = history.find({"entry_id": str(entry_oid)}).sort("exported_at", -1).limit(500)
    return [
        FormEntryExportHistoryOut(
            id=str(record["_id"]),
            format=record.get("format", "md-zip"),
            reason=record.get("reason", ""),
            exported_at=fmt_dt(record.get("exported_at")),
            exported_by=name_map.get(record.get("exported_by", ""), record.get("exported_by")),
        )
        async for record in records
    ]


@router.post(
    "/{entry_id}/export-history",
    response_model=FormEntryExportHistoryOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_entry_export_history(
    entry_id: str,
    payload: FormEntryExportHistoryCreate,
    current_user: UserPublic = Depends(get_current_user),
):
    entry_oid = parse_oid(entry_id, "잘못된 작업 문서 ID입니다.")
    entry = await MongoClientManager.get_form_entries_collection().find_one(
        {"_id": entry_oid}, {"_id": 1, "is_deleted": 1, "original_file": 1}
    )
    if not entry or entry.get("is_deleted"):
        raise HTTPException(status_code=404, detail="작업 문서를 찾을 수 없습니다.")
    if payload.format == "original" and not entry.get("original_file"):
        raise HTTPException(status_code=422, detail="다운로드할 원본 파일이 없습니다.")

    reason = payload.reason.strip()
    if not reason:
        raise HTTPException(status_code=422, detail="내보내기 사유를 입력해 주세요.")
    exported_at = _now()
    result = await MongoClientManager.get_form_entry_export_history_collection().insert_one({
        "entry_id": str(entry_oid),
        "format": payload.format,
        "reason": reason,
        "exported_at": exported_at,
        "exported_by": current_user.email,
    })
    return FormEntryExportHistoryOut(
        id=str(result.inserted_id),
        format=payload.format,
        reason=reason,
        exported_at=fmt_dt(exported_at),
        exported_by=current_user.full_name or current_user.email,
    )


@router.post("", response_model=FormEntryOut, status_code=status.HTTP_201_CREATED)
async def create_entry(
    payload: FormEntryCreate,
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_form_entries_collection()
    linked_assets = []
    if payload.asset_ids:
        work_document_assets.require_job(current_user)
        linked_assets = await work_document_assets.selected_assets(payload.template_id, payload.asset_ids)
    now = _now()
    actor = current_user.full_name or current_user.email
    doc = {
        "template_id": payload.template_id,
        "asset_ids": payload.asset_ids,
        "linked_assets": linked_assets,
        "data": _persist_images(payload.data),
        **save_markdown_snapshot(payload.data),
        "version": 1,
        "is_deleted": False,
        "created_at": now,
        "created_by": actor,
        "updated_at": now,
        "updated_by": actor,
        "revision_history": [{
            "version": 1,
            "action": "CREATE",
            "changed_at": now,
            "changed_by": actor,
            "changed_sections": list(payload.data.keys()),
            "has_diff": False,
        }],
    }
    if payload.original_file is not None:
        doc["original_file"] = payload.original_file.model_dump()
    result = await col.insert_one(doc)
    doc["_id"] = result.inserted_id
    return _to_out(doc)


@router.patch("/{entry_id}", response_model=FormEntryOut)
async def patch_entry(
    entry_id: str,
    payload: FormEntryPatch,
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_form_entries_collection()
    entry_oid = parse_oid(entry_id, "잘못된 항목 ID입니다.")

    previous = await col.find_one({'_id': entry_oid})
    if not previous:
        raise HTTPException(404, '항목을 찾을 수 없습니다.')
    current_version = int(previous.get('version', 1) or 1)
    if previous.get('is_deleted') or current_version != payload.version:
        raise HTTPException(409, '다른 사용자가 먼저 수정하여 버전 충돌이 발생했습니다.')

    linked_assets = None
    if 'asset_ids' in payload.model_fields_set:
        work_document_assets.require_job(current_user)
        linked_assets = await work_document_assets.selected_assets(previous['template_id'], payload.asset_ids, previous)

    now = _now()
    actor = current_user.full_name or current_user.email
    persisted_data = _persist_images(payload.data)
    revision_changes, changes_truncated = _build_revision_changes(previous.get('data', {}), persisted_data)
    changed_sections = sorted({
        key for key in set((previous.get('data') or {}).keys()) | set(persisted_data.keys())
        if (previous.get('data') or {}).get(key) != persisted_data.get(key)
    })
    if linked_assets is not None and previous.get('asset_ids', []) != payload.asset_ids:
        changed_sections.append('연결 자산')
    if 'original_file' in payload.model_fields_set and previous.get('original_file') != (
        payload.original_file.model_dump() if payload.original_file else None
    ):
        changed_sections.append('원본 파일')
    next_version = current_version + 1
    revision_history = _entry_history(previous)
    revision_history.append({
        "version": next_version,
        "action": "UPDATE",
        "changed_at": now,
        "changed_by": actor,
        "changed_sections": changed_sections,
        "has_diff": False,
    })
    set_fields: dict[str, Any] = {
        "data": persisted_data,
        **save_markdown_snapshot(payload.data),
        "updated_at": now,
        "updated_by": actor,
        "version": next_version,
        "revision_history": revision_history[-100:],
    }
    if "original_file" in payload.model_fields_set:
        set_fields["original_file"] = payload.original_file.model_dump() if payload.original_file else None
    if linked_assets is not None:
        set_fields.update(asset_ids=payload.asset_ids, linked_assets=linked_assets)
    version_guard = (
        {"version": previous.get("version")}
        if "version" in previous
        else {"version": {"$exists": False}}
    )
    result = await col.find_one_and_update(
        {"_id": entry_oid, **version_guard, "is_deleted": {"$ne": True}},
        {"$set": set_fields},
        return_document=True,
    )
    if result is None:
        doc = await col.find_one({"_id": entry_oid})
        if doc is None:
            raise HTTPException(status_code=404, detail="항목을 찾을 수 없습니다.")
        raise HTTPException(status_code=409, detail="다른 사용자가 먼저 수정하여 버전 충돌이 발생했습니다.")

    revision_col = MongoClientManager.get_form_entry_revisions_collection()
    try:
        await revision_col.insert_one({
            "entry_id": str(entry_oid),
            "version": next_version,
            "changed_at": now,
            "changed_by": actor,
            "changed_sections": changed_sections,
            "changes": revision_changes,
            "changes_truncated": changes_truncated,
        })
        await col.update_one(
            {"_id": entry_oid},
            {"$set": {"revision_history.$[revision].has_diff": True}},
            array_filters=[{"revision.version": next_version}],
        )
        refreshed = await col.find_one({"_id": entry_oid})
        if refreshed:
            result = refreshed
    except Exception:
        # The document save has already succeeded. Keep that result and log
        # the failure so an optional diff write never makes a completed save
        # appear to have failed to the user.
        logger.exception("작업 문서 수정 비교 이력 저장 실패: entry=%s version=%s", entry_id, next_version)

    try:
        await revision_col.delete_many({"entry_id": str(entry_oid), "version": {"$lte": next_version - 100}})
    except Exception:
        logger.warning("오래된 작업 문서 비교 이력 정리 실패: entry=%s", entry_id, exc_info=True)
    _resolve_revision_names(result, await _email_to_name_map())
    await work_document_assets.hydrate([result])
    return _to_out(result)


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_entry(
    entry_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    col = MongoClientManager.get_form_entries_collection()
    entry_oid = parse_oid(entry_id, "잘못된 항목 ID입니다.")

    now = _now()
    actor = current_user.full_name or current_user.email
    result = await col.update_one(
        {"_id": entry_oid, "is_deleted": {"$ne": True}},
        {"$set": {
            "is_deleted": True,
            "deleted_at": now,
            "deleted_by": actor,
            "updated_at": now,
            "updated_by": actor,
        }, "$inc": {"version": 1}},
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="항목을 찾을 수 없습니다.")

@router.post("/{entry_id}/restore", response_model=FormEntryOut)
async def restore_entry(
    entry_id: str,
    current_user: UserPublic = Depends(get_current_user),
):
    """Restore a soft-deleted work document from the trash."""
    work_document_assets.require_job(current_user)
    col = MongoClientManager.get_form_entries_collection()
    entry_oid = parse_oid(entry_id, "Invalid form entry id")
    now = _now()
    actor = current_user.full_name or current_user.email
    result = await col.update_one(
        {"_id": entry_oid, "is_deleted": True},
        {
            "$set": {"is_deleted": False, "updated_at": now, "updated_by": actor},
            "$unset": {"deleted_at": "", "deleted_by": ""},
            "$inc": {"version": 1},
        },
    )
    if result.matched_count == 0:
        raise HTTPException(status_code=404, detail="Deleted form entry was not found")
    doc = await col.find_one({"_id": entry_oid})
    if not doc:
        raise HTTPException(status_code=404, detail="Form entry was not found")
    await work_document_assets.hydrate([doc])
    return _to_out(doc)


@router.delete("/{entry_id}/purge", status_code=status.HTTP_204_NO_CONTENT)
async def purge_entry(
    entry_id: str,
    current_user: UserPublic = Depends(require_admin),
):
    """Permanently delete a work document from the trash."""
    col = MongoClientManager.get_form_entries_collection()
    entry_oid = parse_oid(entry_id, "Invalid form entry id")
    result = await col.delete_one({"_id": entry_oid, "is_deleted": True})
    if result.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Deleted form entry was not found")
