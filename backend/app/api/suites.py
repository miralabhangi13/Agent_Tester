"""CRUD routes for test suites. A suite can be sent as YAML text, a structured JSON object,
or an uploaded .yaml file. It is always validated with the same loader as the CLI."""

import yaml
from fastapi import APIRouter, HTTPException, UploadFile, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.api.deps import SessionDep
from app.api.schemas import CaseOut, SuiteDetail, SuiteIn, SuiteOut, ValidateIn, ValidateOut
from app.core.models import Suite
from app.core.suite_loader import SuiteLoadError, parse_suite
from app.db.models import CaseRow, SuiteRow

router = APIRouter(prefix="/api/suites", tags=["suites"])

MAX_UPLOAD_BYTES = 512 * 1024


def _parse_body(body: SuiteIn) -> tuple[Suite, str]:
    """Return the validated suite and the YAML text we will store."""
    if (body.yaml is None) == (body.suite is None):
        raise HTTPException(422, "Send exactly one of 'yaml' or 'suite'")
    text = body.yaml if body.yaml is not None else yaml.safe_dump(body.suite, sort_keys=False)
    return _parse_text(text), text


def _parse_text(text: str) -> Suite:
    try:
        return parse_suite(text, source="suite")
    except SuiteLoadError as exc:
        raise HTTPException(
            422,
            {"message": exc.message, "errors": exc.errors},
        ) from None


def _case_rows(suite: Suite) -> list[CaseRow]:
    return [
        CaseRow(
            case_key=case.id,
            position=index,
            input=case.input,
            tags=case.tags,
            data=case.model_dump(mode="json", exclude_none=True),
        )
        for index, case in enumerate(suite.cases)
    ]


def _summary(row: SuiteRow, case_count: int) -> SuiteOut:
    return SuiteOut(
        id=row.id,
        name=row.name,
        description=row.description,
        case_count=case_count,
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _detail(row: SuiteRow) -> SuiteDetail:
    cases = [
        CaseOut(
            id=c.case_key,
            input=c.input,
            expected=c.data.get("expected"),
            tags=c.tags,
            checks=c.data.get("checks", []),
        )
        for c in row.cases
    ]
    return SuiteDetail(**_summary(row, len(cases)).model_dump(), yaml=row.yaml_text, cases=cases)


async def _load(session: SessionDep, suite_id: int) -> SuiteRow:
    row = (
        await session.execute(
            select(SuiteRow).where(SuiteRow.id == suite_id).options(selectinload(SuiteRow.cases))
        )
    ).scalar_one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Suite {suite_id} not found")
    return row


async def _save_new(session: SessionDep, suite: Suite, text: str) -> SuiteDetail:
    row = SuiteRow(
        name=suite.name,
        description=suite.description or "",
        yaml_text=text,
        cases=_case_rows(suite),
    )
    session.add(row)
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A suite called {suite.name!r} already exists"
        ) from None
    return _detail(await _load(session, row.id))


@router.get("")
async def list_suites(session: SessionDep) -> list[SuiteOut]:
    counts = (
        select(CaseRow.suite_id, func.count(CaseRow.id).label("n"))
        .group_by(CaseRow.suite_id)
        .subquery()
    )
    rows = await session.execute(
        select(SuiteRow, func.coalesce(counts.c.n, 0))
        .outerjoin(counts, counts.c.suite_id == SuiteRow.id)
        .order_by(SuiteRow.name)
    )
    return [_summary(row, count) for row, count in rows.all()]


@router.post("/validate")
async def validate_suite(body: ValidateIn) -> ValidateOut:
    """Used by the YAML editor: always 200, with `valid` and readable `errors`."""
    try:
        suite = parse_suite(body.yaml, source="suite")
    except SuiteLoadError as exc:
        return ValidateOut(valid=False, message=exc.message, errors=exc.errors)
    checks = sum(len(case.checks) for case in suite.cases)
    return ValidateOut(
        valid=True,
        message=f"'{suite.name}' is valid",
        case_count=len(suite.cases),
        check_count=checks,
    )


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_suite(body: SuiteIn, session: SessionDep) -> SuiteDetail:
    suite, text = _parse_body(body)
    return await _save_new(session, suite, text)


@router.post("/upload", status_code=status.HTTP_201_CREATED)
async def upload_suite(file: UploadFile, session: SessionDep) -> SuiteDetail:
    raw = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Suite file is too large")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(422, "File must be UTF-8 text") from None
    return await _save_new(session, _parse_text(text), text)


@router.get("/{suite_id}")
async def get_suite(suite_id: int, session: SessionDep) -> SuiteDetail:
    return _detail(await _load(session, suite_id))


@router.put("/{suite_id}")
async def update_suite(suite_id: int, body: SuiteIn, session: SessionDep) -> SuiteDetail:
    """Replace the suite. Old runs keep their own snapshot, so they are not affected."""
    suite, text = _parse_body(body)
    row = await _load(session, suite_id)
    row.name, row.description, row.yaml_text = suite.name, suite.description or "", text
    row.cases.clear()
    await session.flush()  # delete old cases before inserting new ones (unique case keys)
    row.cases.extend(_case_rows(suite))
    try:
        await session.commit()
    except IntegrityError:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"A suite called {suite.name!r} already exists"
        ) from None
    session.expire_all()
    return _detail(await _load(session, suite_id))


@router.delete("/{suite_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_suite(suite_id: int, session: SessionDep) -> None:
    """Deletes the suite and all of its runs."""
    row = await _load(session, suite_id)
    await session.delete(row)
    await session.commit()
