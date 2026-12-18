"""Shared report Markdown parsing and standalone Markdown file export."""
from base64 import b64encode
from html import escape
from io import BytesIO
import re

from PIL import Image
from markdown_it import MarkdownIt


_markdown = MarkdownIt('commonmark', {'html': False}).enable('strikethrough')
_plan_image = re.compile(r'/api/uploads/pm/[a-f0-9]{32}\.(?:png|jpe?g|webp|gif)(?:#width=(?:[1-9][0-9]|100))?')


def formatted_lines(segments):
    """Start a new Markdown context for each SR and keep result status text literal."""
    for segment in segments:
        prefix = segment.get('prefix', '')
        lists = []
        quote = ''
        heading = False
        for token in _markdown.parse(segment['text']):
            kind = token.type
            if kind in ('ordered_list_open', 'bullet_list_open'):
                lists.append(int(token.attrGet('start') or 1) if kind == 'ordered_list_open' else None)
            elif kind in ('ordered_list_close', 'bullet_list_close'):
                lists.pop()
            elif kind == 'list_item_open':
                number = lists[-1]
                prefix += '  ' * (len(lists) - 1) + ('- ' if number is None else f'{number}. ')
                if number is not None:
                    lists[-1] += 1
            elif kind == 'blockquote_open':
                quote += '│ '
            elif kind == 'blockquote_close':
                quote = quote[:-2]
            elif kind in ('heading_open', 'heading_close'):
                heading = kind == 'heading_open'
            elif kind in ('code_block', 'fence', 'hr'):
                for line in (token.content.rstrip('\n') if kind != 'hr' else '────').split('\n'):
                    yield [(quote + prefix + line, ('code',))]
                    prefix = ''
            elif kind == 'inline':
                runs = [(quote + prefix, ())] if quote or prefix else []
                prefix = ''
                styles = ['strong'] if heading else []
                for child in token.children or []:
                    if child.type in ('strong_open', 'em_open', 's_open'):
                        styles.append(child.tag)
                    elif child.type in ('strong_close', 'em_close', 's_close'):
                        styles.pop()
                    elif child.type in ('hardbreak', 'softbreak'):
                        if runs:
                            yield runs
                        runs = [(quote, ())] if quote else []
                    elif (child.type == 'image' and segment.get('field') in ('detail', 'before', 'after')
                          and _plan_image.fullmatch(child.attrGet('src') or '')):
                        if runs:
                            yield runs
                        yield [(child.attrGet('src'), ('image',))]
                        runs = []
                    elif child.type == 'code_inline':
                        runs.append((child.content, (*styles, 'code')))
                    elif child.content:
                        marks = tuple(styles)
                        if runs and runs[-1][1] == marks:
                            runs[-1] = (runs[-1][0] + child.content, marks)
                        else:
                            runs.append((child.content, marks))
                if runs:
                    yield runs
        if segment.get('suffix'):
            for line in segment['suffix'].lstrip('\n').split('\n'):
                yield [(line, ())]


def _plain(text):
    # Escape literal values before inserting our own line breaks and formatting.
    text = re.sub(r'([\\|\[\]*_`~])', r'\\\1', escape(text, quote=False))
    return re.sub(r'\r\n?|\n', '<br>', text)


def _styled(text, marks):
    if 'code' in marks:
        fence = '`' * (1 + max((len(t) for t in re.findall(r'`+', text)), default=0))
        if text.startswith('`') or text.endswith('`'):
            text = ' ' + text + ' '
        value = fence + text.replace('|', r'\|') + fence
    else:
        value = _plain(text)
    for mark in reversed(marks):
        marker = {'strong': '**', 'em': '*', 's': '~~'}.get(mark, '')
        value = marker + value + marker
    return value


def _image(src, label, images):
    from app.services.work_documents import local_image

    # Only validated upload paths from formatted_lines and work_summary reach this point.
    # Keep large data URLs in reference definitions, outside the editable tables.
    if src not in images:
        path, _, percent = src.partition('#width=')
        try:
            with Image.open(BytesIO(local_image(path))) as photo:
                photo.thumbnail((1450, 2100))
                if percent:
                    scale = int(percent) / 100
                    photo.thumbnail((max(1, round(photo.width * scale)), max(1, round(photo.height * scale))))
                output = BytesIO()
                photo.convert('RGBA' if photo.has_transparency_data else 'RGB').save(output, 'PNG')
        except (ValueError, OSError, Image.DecompressionBombError):
            return '(이미지 확인 불가)'
        images[src] = (f'image-{len(images) + 1}', b64encode(output.getvalue()).decode('ascii'))
    return f'![{label}][{images[src][0]}]'


def _table(block, images):
    rows = [row.copy() for row in block['rows']]
    style = block['style']
    # Keep continuation rows of each system blank in the result tables.
    if style in ('roles', 'scores'):
        for r, c, height, _ in block['merges']:
            for i in range(r + 1, r + height):
                rows[i][c] = rows[r][c]
    if style == 'roles':
        rows[0][2:] = ['서비스', '담당자']
        if len(rows) > 1 and rows[1][0] == '총괄 담당자':
            rows[1][2], rows[1][3] = '', rows[1][2]
    elif style == 'scores' and len(rows[0]) == 4:
        rows[0][1] = '세부 분류'

    lines = []
    for r in range(len(rows)):
        cells = []
        for c, text in enumerate(rows[r]):
            segments = block.get('markdown', {}).get(r, {}).get(c)
            if segments:
                label = ('작업 전' if c == 0 else '작업 후') if style == 'comparison' else '세부사항 이미지'
                parts = [''.join(_image(value, label, images) if marks == ('image',)
                                 else _styled(value, marks) for value, marks in runs)
                         for runs in formatted_lines(segments)]
            else:
                parts = [_plain(text)] if text else []
            for src in block.get('images', {}).get(r, {}).get(c, ()):
                parts.append(_image(src, '작업 전' if c == 0 else '작업 후', images))
            cells.append('<br>'.join(parts))
        lines.append('| ' + ' | '.join(cells) + ' |')
        if r == 0:
            lines.append('| ' + ' | '.join(['---'] * len(cells)) + ' |')
    return '\n'.join(lines)


def export(pages):
    images = {}
    sections = []
    for page in pages:
        for block in page:
            kind = block['type']
            if kind == 'table':
                sections.append(_table(block, images))
            elif kind in ('title', 'heading', 'attachment'):
                prefix = '# ' if kind == 'title' else '## '
                sections.append(prefix + _plain(block['text'].removeprefix('❏ ')))
            elif kind == 'label':
                sections.append('### ' + _plain(block['text'].removeprefix('○ ').removeprefix('· ')))
            elif block['text']:
                sections.append(_plain(block['text']))
    sections.extend(f'[{key}]: data:image/png;base64,{data}' for key, data in images.values())
    return '\n\n'.join(sections) + '\n'
