"""A single-column US Letter résumé with tab-aligned dates."""
import re
from io import BytesIO
from docx import Document
from docx.shared import Pt, Inches, RGBColor
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn

NAVY, TEAL, GRAY = '112D44', '09675F', '425769'


def render(text):
    d = Document()
    page = d.sections[0]
    page.page_width, page.page_height = Inches(8.5), Inches(11)
    page.left_margin = page.right_margin = Inches(.67)
    page.top_margin = page.bottom_margin = Inches(.57)
    normal = d.styles['Normal']
    normal.font.name = 'Calibri'
    normal.font.size = Pt(11)
    normal.font.color.rgb = RGBColor.from_string('223440')
    d.core_properties.author = ''
    d.core_properties.comments = ''

    def para(before=0, after=0, height=14.5):
        p = d.add_paragraph()
        f = p.paragraph_format
        f.space_before, f.space_after = Pt(before), Pt(after)
        f.line_spacing = Pt(height)
        f.tab_stops.add_tab_stop(Inches(7.16), WD_TAB_ALIGNMENT.RIGHT)
        return p

    def run(p, s, size=11, color=NAVY, bold=False, italic=False):
        r = p.add_run(s)
        r.bold, r.italic = bold, italic
        r.font.size = Pt(size)
        r.font.color.rgb = RGBColor.from_string(color)
        return r

    def rule(p):
        border = OxmlElement('w:pBdr')
        line = OxmlElement('w:bottom')
        for k, v in dict(val='single', sz='5', space='2', color='8EBAB7').items():
            line.set(qn('w:' + k), v)
        border.append(line)
        p._p.get_or_add_pPr().insert(0, border)

    lines = [x.strip() for x in text.splitlines() if x.strip()]
    section = ''
    for i, s in enumerate(lines):
        dated = re.fullmatch(r'(.+?) ([A-Z][a-z]{2} 20\d\d) - (Present|[A-Z][a-z]{2} 20\d\d)', s)
        if not i:
            p = para(height=33)
            p.alignment = 1
            run(p, s.title(), 28, NAVY, True).font.name = 'Cambria'
        elif i == 1 and '@' in s:
            p = para(2, 9, 15)
            p.alignment = 1
            for n, item in enumerate(s.split('|')):
                if n:
                    run(p, '     |     ', 10, TEAL)
                run(p, item.strip(), 10.5, GRAY)
        elif s in ('EDUCATION','EXPERIENCE','SKILLS','PROJECTS'):
            section = s
            p = para(12, 6, 15)
            r = run(p, s, 11, TEAL, True)
            sp = OxmlElement('w:spacing')
            sp.set(qn('w:val'), '25')
            r._r.get_or_add_rPr().append(sp)
            rule(p)
        elif dated:
            p = para(0 if lines[i-1] == section else 7, 1, 16)
            org, _, city = dated[1].partition(', ')
            run(p, org, 12, NAVY, True)
            if city:
                run(p, '   '+city, 10.5, GRAY)
            run(p, '\t'+dated[2]+' – '+dated[3], 10.5, GRAY)
        elif s.startswith('•'):
            p = para(3)
            f = p.paragraph_format
            f.left_indent = Inches(.17)
            f.first_line_indent = Inches(-.17)
            f.tab_stops.add_tab_stop(Inches(.17))
            run(p,'•\t',10,TEAL)
            p.add_run(s[1:].strip())
        elif section == 'SKILLS' and ':' in s:
            label, items = s.split(':',1)
            p = para(3)
            run(p, label+':', 10.5, NAVY, True)
            run(p, items, 10.5, GRAY)
        elif section in ('EXPERIENCE','EDUCATION'):
            p = para(height=14)
            role, sep, rest = s.partition(' | ')
            run(p, role, 11, TEAL if section=='EXPERIENCE' else NAVY, False, True)
            if sep:
                run(p, sep+rest, 10.5, GRAY)
        else:
            para().add_run(s)
    stream = BytesIO()
    d.save(stream)
    return stream.getvalue()
