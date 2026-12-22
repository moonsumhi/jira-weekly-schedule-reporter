"""Write the deployment report as editable Hancom paragraphs and tables."""
from io import BytesIO
import re

from PIL import Image

from app.services.sr.deployment_markdown import formatted_lines


def add_image(document, paragraph, src):
    from app.services.work_documents import local_image

    # The fragment is presentation metadata for this occurrence only.
    path, _, percent = src.partition('#width=')
    try:
        with Image.open(BytesIO(local_image(path))) as photo:
            photo.thumbnail((1450, 2100))
            output = BytesIO()
            photo.convert('RGB').save(output, format='PNG')
            width = min(83, 100 * photo.width / photo.height) * int(percent or 100) / 100
            height = width * photo.height / photo.width
    except (ValueError, OSError, Image.DecompressionBombError):
        paragraph.add_run('(이미지 확인 불가)')
        return
    pic = document.add_picture(output.getvalue(), 'png', width_mm=width, height_mm=height)
    run = pic.element.getparent()
    holder = run.getparent()
    paragraph.element.append(run)
    holder.getparent().remove(holder)


def export(pages):
    from hwpx import HwpxDocument

    doc = HwpxDocument.new()
    doc.page.setup(margins_mm={'left': 15, 'right': 15, 'top': 10, 'bottom': 10, 'header': 10, 'footer': 10})
    doc.styles.apply_paragraph_format(paragraph_index=0, alignment='CENTER', line_spacing_percent=135)
    centered = doc.paragraphs[0].para_pr_id_ref
    styles = {}

    def write(p, text, size, bold=False, marks=()):
        key = (size, bold, marks)
        if key not in styles:
            font = 'Consolas' if 'code' in marks else '맑은 고딕' if bold else '함초롬바탕'
            styles[key] = doc.styles.ensure_run(bold=bold or 'strong' in marks, italic='em' in marks,
                                                strike='s' in marks, size=size, font=font)
        p.add_run(re.sub(r'[\x00-\x08\x0b-\x1f]', ' ', text), char_pr_id_ref=styles[key])

    def grid(paragraph, block):
        rows, style = block['rows'], block['style']
        height = {'title': 3600, 'scores': 1970, 'services': 3300, 'sign': 2550,
                  'roles': 3000, 'tasks': 3400, 'comparison': 3000}.get(style, 2300)
        tab = paragraph.add_table(rows=len(rows), cols=len(block['widths']), width=51000, height=height * len(rows))
        tab.set_column_widths(block['widths'])
        tab.element.set('repeatHeader', '1')
        pos = tab.element.find('{*}pos')
        pos.attrib.update({'treatAsChar': '0', 'flowWithText': '1', 'allowOverlap': '0',
                           'vertRelTo': 'PARA', 'horzRelTo': 'COLUMN', 'horzAlign': 'LEFT'})
        for r, values in enumerate(rows):
            for c, value in enumerate(values):
                cell = tab.cell(r, c)
                head = r == 0
                if head:
                    cell.element.set('header', '1')
                    tab.set_cell_shading(r, c, 'DAF3FF' if style == 'title' else 'D5D5D5')
                size = 17 if style == 'title' else 9 if style == 'scores' else 10
                segments = block.get('markdown', {}).get(r, {}).get(c)
                lines = formatted_lines(segments) if segments else ([(line, ())] for line in value.split('\n'))
                for n, runs in enumerate(lines):
                    target = cell.add_paragraph('') if n else cell.paragraphs[0]
                    if head or c == 0 or style in ('roles', 'sign') or (style == 'scores' and c == len(values) - 1):
                        target.para_pr_id_ref = centered
                    for text, marks in runs:
                        if marks == ('image',):
                            add_image(doc, target, text)
                        else:
                            write(target, text, size, head, marks)
                for src in block.get('images', {}).get(r, {}).get(c, ()):
                    add_image(doc, cell.add_paragraph(''), src)
        for r, c, rs, cs in block['merges']:
            tab.merge_cells(r, c, r + rs - 1, c + cs - 1)

    sizes = {'attachment': 16, 'heading': 14, 'label': 12, 'purpose': 11, 'byline': 10, 'note': 10, 'stamp': 9}
    for page_no, blocks in enumerate(pages):
        for i, block in enumerate(blocks):
            p = doc.paragraphs[0] if not (page_no or i) else doc.add_paragraph('')
            if page_no and i == 0:
                p.element.set('pageBreak', '1')
            kind = block['type']
            if kind == 'title':
                grid(p, dict(rows=[[block['text']]], widths=[100], style='title', merges=[]))
            elif kind == 'table':
                grid(p, block)
            else:
                emphasis = kind in ('attachment', 'heading', 'label')
                doc.styles.apply_paragraph_format(
                    paragraph_index=len(doc.paragraphs) - 1,
                    alignment='RIGHT' if kind in ('byline', 'stamp') else 'LEFT',
                    spacing_before_pt=8 if emphasis else 3, spacing_after_pt=4 if emphasis else 0,
                    indent_left_mm={'label': 5, 'purpose': 10}.get(kind, 0),
                    keep_with_next=emphasis, line_spacing_percent=140)
                write(p, block['text'], sizes[kind], emphasis)
    return doc.to_bytes()
