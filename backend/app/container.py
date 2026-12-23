from __future__ import annotations

from dataclasses import dataclass

from .config import Settings, get_settings
from .db import Database
from .prompt_store import PromptStore
from .services.clients import (
    ChatClient,
    DeepSeekChatClient,
    EmbeddingClient,
    RerankClient,
    ZhipuEmbeddingClient,
    ZhipuRerankClient,
)
from .services.ingestion import DocumentService
from .services.qa import QAPipeline
from .services.retrieval import RetrievalService
from .services.tracing import TraceService


@dataclass
class AppServices:
    settings: Settings
    db: Database
    chat: ChatClient
    embedder: EmbeddingClient
    reranker: RerankClient
    prompts: PromptStore
    retrieval: RetrievalService
    documents: DocumentService
    traces: TraceService
    qa: QAPipeline


def build_services(
    settings: Settings | None = None,
    *,
    chat_client: ChatClient | None = None,
    embedding_client: EmbeddingClient | None = None,
    rerank_client: RerankClient | None = None,
) -> AppServices:
    settings = settings or get_settings()
    db = Database(settings.resolved_database_path)
    db.initialize()
    chat = chat_client or DeepSeekChatClient(settings)
    embedder = embedding_client or ZhipuEmbeddingClient(settings)
    reranker = rerank_client or ZhipuRerankClient(settings)
    prompts = PromptStore.load(settings.prompts_dir)
    retrieval = RetrievalService(db, embedder, reranker, settings)
    documents = DocumentService(
        db,
        embedder,
        settings,
        on_changed=retrieval.reload,
    )
    retrieval.reload()
    traces = TraceService(db)
    qa = QAPipeline(retrieval, traces, chat, prompts, settings)
    return AppServices(
        settings=settings,
        db=db,
        chat=chat,
        embedder=embedder,
        reranker=reranker,
        prompts=prompts,
        retrieval=retrieval,
        documents=documents,
        traces=traces,
        qa=qa,
    )
