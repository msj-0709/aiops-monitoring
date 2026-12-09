"""원인 분석 레포트를 Word(.docx) 보고서 양식으로 만듭니다."""
import io

import pandas as pd
from docx import Document
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor

FONT = "맑은 고딕"
INK = RGBColor(0x0F, 0x1B, 0x2A)
MUTED = RGBColor(0x5F, 0x6B, 0x7A)
RED = RGBColor(0xD9, 0x15, 0x15)
GREEN = RGBColor(0x03, 0x7F, 0x0C)
HEAD_FILL = "EEF1F4"


def _font(run, size=10.5, bold=False, color=INK):
    run.font.name = FONT
    run._element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    run.font.size = Pt(size)
    run.font.bold = bold
    run.font.color.rgb = color
    return run


def _text(container, text, size=10.5, bold=False, color=INK, align=None, after=4):
    paragraph = container.add_paragraph()
    paragraph.paragraph_format.space_after = Pt(after)
    paragraph.paragraph_format.space_before = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.25
    if align is not None:
        paragraph.alignment = align
    _font(paragraph.add_run(str(text)), size, bold, color)
    return paragraph


def _heading(document, number, text):
    paragraph = document.add_paragraph()
    paragraph.paragraph_format.space_before = Pt(14)
    paragraph.paragraph_format.space_after = Pt(6)
    paragraph.paragraph_format.keep_with_next = True
    _font(paragraph.add_run(f"{number}. {text}"), 13, True)
    # 제목 아래 가는 선
    borders = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("w:val", "single"), ("w:sz", "6"), ("w:space", "3"), ("w:color", "9AA5B1")):
        bottom.set(qn(key), value)
    borders.append(bottom)
    paragraph._p.get_or_add_pPr().append(borders)


def _bullet(document, text, label=None):
    paragraph = document.add_paragraph(style="List Bullet")
    paragraph.paragraph_format.space_after = Pt(2)
    paragraph.paragraph_format.line_spacing = 1.25
    if label:
        _font(paragraph.add_run(f"{label}: "), 10.5, True)
    _font(paragraph.add_run(str(text)))


def _cell(cell, text, bold=False, fill=None, color=INK, size=10, align=None):
    cell.text = ""
    paragraph = cell.paragraphs[0]
    paragraph.paragraph_format.space_after = Pt(0)
    paragraph.paragraph_format.line_spacing = 1.2
    if align is not None:
        paragraph.alignment = align
    _font(paragraph.add_run(str(text)), size, bold, color)
    if fill:
        shading = OxmlElement("w:shd")
        shading.set(qn("w:val"), "clear")
        shading.set(qn("w:color"), "auto")
        shading.set(qn("w:fill"), fill)
        cell._tc.get_or_add_tcPr().append(shading)


def _fix_widths(table, widths_cm):
    """열 너비를 고정 (Word와 다른 프로그램에서 모두 같은 너비로 보이게)."""
    properties = table._tbl.tblPr
    layout = OxmlElement("w:tblLayout")
    layout.set(qn("w:type"), "fixed")
    properties.append(layout)
    for index, width in enumerate(widths_cm):
        table.columns[index].width = Cm(width)
        for cell in table.columns[index].cells:
            cell.width = Cm(width)


def _table(document, widths_cm, rows, header=None):
    """rows: 문자열 목록의 목록. header가 있으면 첫 줄을 회색 머리줄로."""
    table = document.add_table(rows=0, cols=len(widths_cm))
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for line_index, line in enumerate(([header] if header else []) + rows):
        cells = table.add_row().cells
        for index, (cell, value) in enumerate(zip(cells, line)):
            cell.width = Cm(widths_cm[index])
            is_head = header is not None and line_index == 0
            _cell(cell, value, bold=is_head, fill=HEAD_FILL if is_head else None)
    _fix_widths(table, widths_cm)
    return table


def _key_table(document, pairs, label_cm=3.2, value_cm=5.3):
    """이름과 값이 번갈아 나오는 4열 표 (한 줄에 두 쌍)."""
    table = document.add_table(rows=0, cols=4)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.autofit = False
    for i in range(0, len(pairs), 2):
        cells = table.add_row().cells
        for j, (label, value) in enumerate(pairs[i:i + 2]):
            cells[2 * j].width = Cm(label_cm)
            cells[2 * j + 1].width = Cm(value_cm)
            _cell(cells[2 * j], label, bold=True, fill=HEAD_FILL)
            _cell(cells[2 * j + 1], value)
        if len(pairs[i:i + 2]) == 1:
            cells[2].width, cells[3].width = Cm(label_cm), Cm(value_cm)
            _cell(cells[2], "", fill=HEAD_FILL)
            _cell(cells[3], "")
    _fix_widths(table, [label_cm, value_cm, label_cm, value_cm])
    return table


def build_report_docx(payload):
    """payload: 경보, 수치, AI 레포트, 로그, 검증 결과를 담은 dict. Word 파일의 바이트를 돌려줌."""
    report = payload["report"]
    document = Document()
    section = document.sections[0]
    section.page_width, section.page_height = Cm(21.0), Cm(29.7)
    section.left_margin = section.right_margin = Cm(2.0)
    section.top_margin = section.bottom_margin = Cm(2.2)
    normal = document.styles["Normal"]
    normal.font.name = FONT
    normal.element.rPr.rFonts.set(qn("w:eastAsia"), FONT)
    normal.font.size = Pt(10.5)

    _text(document, "이상 원인 분석 보고서", 20, True, align=WD_ALIGN_PARAGRAPH.CENTER, after=2)
    _text(document, payload.get("title", ""), 12, False, MUTED, align=WD_ALIGN_PARAGRAPH.CENTER, after=12)

    _key_table(document, [
        ("경보 번호", payload.get("problem_id", "")), ("작성 일시", payload.get("created", "")),
        ("서비스", payload["service"]), ("심각도", payload.get("severity", "")),
        ("탐지 시각", payload.get("detected_at", "")), ("지속 시간", payload.get("duration", "")),
        ("탐지 기준", payload.get("criteria", "")), ("분석 모델", payload.get("model", "")),
    ])

    _heading(document, 1, "개요")
    _text(document, report.get("summary") or "요약이 없습니다.")
    if report.get("insufficient_evidence"):
        _text(document, "근거가 부족해 원인 판단을 보류했습니다.", bold=True, color=RED)

    _heading(document, 2, "수치")
    rows = []
    for line in payload.get("metric_lines", []):
        name, rest = line.split(":", 1)
        state = "기준 초과" if "기준 초과" in rest else "기준 이내"
        rows.append([name.strip(), rest.rsplit("(", 1)[0].strip(), state])
    table = _table(document, [3.2, 11.0, 2.8], rows, header=["지표", "측정값", "판정"])
    for row in table.rows[1:]:
        over = row.cells[2].text == "기준 초과"
        for run in row.cells[2].paragraphs[0].runs:
            run.font.color.rgb = RED if over else GREEN
            run.font.bold = True

    _heading(document, 3, "원인 분석")
    candidates = report.get("cause_candidates") or []
    if not candidates:
        _text(document, "제시된 원인 후보가 없습니다.")
    for index, candidate in enumerate(candidates, start=1):
        label = "원인 후보" if index == 1 else f"다른 후보 {index - 1}"
        _text(document, f"{label}: {candidate.get('cause', '')}", 11.5, True, after=3)
        _text(document, f"확신도: {candidate.get('confidence', '') or '–'}", color=MUTED, after=3)
        _text(document, "판단 근거", bold=True, after=2)
        for evidence in candidate.get("evidence", []) or []:
            source = f"로그 {evidence.get('log_id')}" if evidence.get("type") == "log" else "수치"
            _bullet(document, evidence.get("quote", ""), source)

    _heading(document, 4, "권장 조치")
    actions = report.get("recommended_actions") or []
    if actions:
        for action in actions:
            _bullet(document, action)
    else:
        _text(document, "제시된 조치가 없습니다.")

    _heading(document, 5, "검증")
    checks = payload.get("checks", [])
    if checks:
        table = _table(document, [3.2, 2.6, 11.2], [[c["항목"], c["결과"], c["내용"]] for c in checks], header=["항목", "결과", "내용"])
        colors = {"확인됨": GREEN, "불일치": RED}
        for row in table.rows[1:]:
            for run in row.cells[1].paragraphs[0].runs:
                run.font.color.rgb = colors.get(row.cells[1].text, MUTED)
                run.font.bold = True
    _text(document, "AI가 쓴 설명을 그대로 믿지 않도록, 인용한 로그가 실제 입력에 있는지와 기록된 장애 유형과 맞는지를 따로 확인했습니다.", 9.5, color=MUTED, after=0)

    _heading(document, 6, "처리 내역")
    handling = payload.get("handling", {})
    _key_table(document, [("처리 상태", handling.get("status", "열림")), ("담당자", handling.get("assignee") or "–")])
    memo = _table(document, [3.2, 13.8], [["메모", handling.get("note") or "–"]])
    _cell(memo.rows[0].cells[0], "메모", bold=True, fill=HEAD_FILL)

    _heading(document, 7, "근거 로그")
    logs = payload.get("logs", [])
    if logs:
        _table(document, [1.2, 2.0, 2.9, 2.0, 8.9],
               [[row["log_id"], row["time"], row["service"], row["level"], row["content"] + (f" (같은 유형 {row['count']}건)" if row.get("count", 1) > 1 else "")]
                for row in logs], header=["ID", "시각", "서비스", "수준", "내용"])
    else:
        _text(document, "이 시간대에 수집된 로그가 없습니다.")
    _text(document, "", after=0)
    _text(document, "이 보고서의 원인 분석은 AI가 위 수치와 로그만 근거로 작성했습니다. 조치 전에 담당자의 확인이 필요합니다.", 9.5, color=MUTED)

    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def make_payload(event, context, report, logs, citations, comparison, consistency_text, criteria, model, problem_id, title, severity, minutes, handling):
    """화면의 값들을 보고서용 dict로 정리 (저장소에 그대로 넣을 수 있는 형태)."""
    checks = []
    if len(citations):
        ok = int(citations["원문과 일치"].sum())
        checks.append({"항목": "인용 검증", "결과": "확인됨" if ok == len(citations) else "불일치",
                       "내용": f"로그 인용 {len(citations)}건 중 {ok}건이 실제 입력 로그와 일치"})
    else:
        checks.append({"항목": "인용 검증", "결과": "해당 없음", "내용": "AI가 인용한 로그가 없음"})
    if comparison:
        checks.append({"항목": "정답 비교", "결과": "확인됨" if comparison["일치"] else "불일치",
                       "내용": f"기록된 장애 유형 {comparison['실제 장애 유형']}, AI의 1순위 분류 {comparison['AI 1순위 분류']}"})
    else:
        checks.append({"항목": "정답 비교", "결과": "해당 없음", "내용": "이 구간에 기록된 장애 유형이 없음"})
    if consistency_text:
        checks.append({"항목": "반복 일관성", "결과": "확인됨" if consistency_text.startswith("일치") else "불일치", "내용": consistency_text})
    return {
        "title": title, "problem_id": problem_id, "service": event["service"], "severity": severity,
        "created": pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M UTC"),
        "detected_at": f"{pd.Timestamp(event['start']):%Y-%m-%d %H:%M} UTC", "duration": f"{int(event['points']) * minutes}분",
        "criteria": criteria, "model": model, "metric_lines": context["metric_lines"], "report": report, "checks": checks,
        "handling": {"status": handling.get("status", "열림"), "assignee": handling.get("assignee", ""), "note": handling.get("note", "")},
        "logs": [{"log_id": r.log_id, "time": f"{pd.Timestamp(r.time):%H:%M:%S}", "service": str(r.service), "level": str(r.level),
                  "content": str(r.content), "count": int(r.count)} for r in logs.itertuples()],
    }
