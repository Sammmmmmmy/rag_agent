from __future__ import annotations

from fastapi import APIRouter, Depends, File, HTTPException, Query, Response, UploadFile

from ..container import AppServices
from ..schemas import (
    DeleteResult,
    DocumentDetail,
    DocumentSummary,
    FinalAnswer,
    HealthResponse,
    ImportResult,
    QuestionRequest,
    TraceDetail,
    TraceSummary,
)
from ..services.clients import ExternalServiceError
from ..services.ingestion import (
    DocumentConflictError,
    DocumentNotFoundError,
    DocumentServiceError,
    IncomingFile,
    InvalidDocumentError,
)
from .deps import get_services

router = APIRouter()


@router.get("/health", response_model=HealthResponse)
def health(services: AppServices = Depends(get_services)) -> HealthResponse:
    return HealthResponse(
        snapshot_id=services.db.get_snapshot_id(),
        chunk_count=services.db.count_active_chunks(),
    )


@router.get("/documents", response_model=list[DocumentSummary])
def list_documents(services: AppServices = Depends(get_services)) -> list[DocumentSummary]:
    return services.documents.list_documents()


@router.post("/documents/import", response_model=ImportResult)
def import_documents(
    files: list[UploadFile] = File(...),
    on_conflict: str = Query("reject"),
    services: AppServices = Depends(get_services),
) -> ImportResult:
    incoming: list[IncomingFile] = []
    for upload in files:
        data = upload.file.read()
        if isinstance(data, str):
            data = data.encode("utf-8")
        incoming.append(
            IncomingFile(filename=upload.filename or "unnamed.md", data=data)
        )
    try:
        return services.documents.import_files(incoming, on_conflict=on_conflict)
    except DocumentConflictError as exc:
        raise HTTPException(
            status_code=409,
            detail={
                "code": "NAME_CONFLICT",
                "message": "同名文档已存在，请确认是否替换。",
                "conflicts": exc.conflicts,
            },
        ) from exc
    except InvalidDocumentError as exc:
        raise HTTPException(
            status_code=400,
            detail={"code": "INVALID_DOCUMENT", "message": str(exc)},
        ) from exc
    except ExternalServiceError as exc:
        raise HTTPException(
            status_code=502,
            detail={"code": "EMBEDDING_FAILED", "message": str(exc)},
        ) from exc
    except DocumentServiceError as exc:
        raise HTTPException(
            status_code=500,
            detail={"code": "IMPORT_FAILED", "message": str(exc)},
        ) from exc


@router.get("/documents/{doc_id}", response_model=DocumentDetail)
def get_document(
    doc_id: str,
    services: AppServices = Depends(get_services),
) -> DocumentDetail:
    try:
        return services.documents.get_document(doc_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "DOCUMENT_NOT_FOUND", "message": str(exc)},
        ) from exc


@router.delete("/documents/{doc_id}", response_model=DeleteResult)
def delete_document(
    doc_id: str,
    services: AppServices = Depends(get_services),
) -> DeleteResult:
    try:
        snapshot_id = services.documents.delete_document(doc_id)
        return DeleteResult(snapshot_id=snapshot_id)
    except DocumentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"code": "DOCUMENT_NOT_FOUND", "message": str(exc)},
        ) from exc


@router.post("/qa", response_model=FinalAnswer)
def answer_question(
    request: QuestionRequest,
    services: AppServices = Depends(get_services),
) -> FinalAnswer:
    return services.qa.answer(request.question)


@router.get("/traces", response_model=list[TraceSummary])
def list_traces(
    limit: int = Query(100, ge=1, le=500),
    offset: int = Query(0, ge=0),
    services: AppServices = Depends(get_services),
) -> list[TraceSummary]:
    return services.traces.list(limit=limit, offset=offset)


@router.get("/traces/{trace_id}", response_model=TraceDetail)
def get_trace(
    trace_id: str,
    services: AppServices = Depends(get_services),
) -> TraceDetail:
    trace = services.traces.get(trace_id)
    if trace is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "TRACE_NOT_FOUND", "message": "trace not found"},
        )
    return trace


@router.get("/traces/{trace_id}/export")
def export_trace(
    trace_id: str,
    services: AppServices = Depends(get_services),
) -> Response:
    trace = services.traces.get(trace_id)
    if trace is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "TRACE_NOT_FOUND", "message": "trace not found"},
        )
    payload = trace.model_dump_json(indent=2)
    return Response(
        content=payload,
        media_type="application/json",
        headers={
            "Content-Disposition": f'attachment; filename="trace-{trace_id}.json"'
        },
    )
