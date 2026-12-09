"""라우터들이 같이 쓰는 도우미."""
from urllib.parse import quote

from fastapi import Response

from ..deps import Container, get_container
from ..services.settings import Detection


def container() -> Container:
    return get_container()


def attachment(content, filename, media_type):
    """내려받는 파일 응답. 한글 파일 이름은 RFC 5987 형식으로 넣습니다."""
    headers = {"Content-Disposition": f"attachment; filename*=UTF-8''{quote(filename)}"}
    return Response(content=content, media_type=media_type, headers=headers)


def csv_file(text, filename):
    return attachment("﻿" + text, filename, "text/csv; charset=utf-8")  # BOM: 엑셀에서 한글이 깨지지 않게


def split(value):
    return [v.strip() for v in (value or "").split(",") if v.strip()]


def to_detection(body):
    return Detection.from_dict(body.model_dump())
