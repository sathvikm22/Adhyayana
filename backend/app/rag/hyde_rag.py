"""app/rag/hyde_rag.py — RAG #8: HyDE (Hypothetical Document Embeddings). HyDE uses local/small LLM (Ollama mistral or Groq) to reduce API calls."""
from __future__ import annotations
from typing import Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from langchain_core.runnables import RunnablePassthrough
from loguru import logger
from app.rag.basic_rag import (
    RetrievedChunk, RAGResult, expand_to_parent,
    _format_context, EXAM_RAG_PROMPT, get_llm, get_hyde_llm,
)
from app.rag.hybrid_rag import hybrid_retrieve
from app.ingestion.indexer import get_qdrant_client

HYDE_PROMPT = ChatPromptTemplate.from_messages([
    ("system", "You are an expert {exam} tutor. Write a detailed 3-5 sentence textbook answer to the following question. Be specific, use technical terminology. This is used only for document retrieval, NOT shown to the student."),
    ("human", "Question: {question}\nSubject: {subject}"),
])

def generate_hypothesis(question: str, exam: str, subject: str) -> str:
    llm = get_hyde_llm()
    chain = HYDE_PROMPT | llm | StrOutputParser()
    return chain.invoke({"question": question, "exam": exam, "subject": subject or "General"})


def hyde_retrieve(question: str, exam: Optional[str] = None,
                  subject: Optional[str] = None, top_k: int = 10) -> tuple[list[RetrievedChunk], str]:
    hypothesis = generate_hypothesis(question, exam or "NEET", subject or "General")
    logger.debug(f"HyDE hypothesis: {hypothesis[:100]}")
    # Use hypothesis text to retrieve
    client = get_qdrant_client()
    chunks = hybrid_retrieve(hypothesis, exam=exam, subject=subject, top_k=top_k, client=client)
    return chunks, hypothesis


def hyde_rag(question: str, exam: str = "NEET",
             subject: Optional[str] = None, top_k: int = 10) -> RAGResult:
    client = get_qdrant_client()
    chunks, hypothesis = hyde_retrieve(question, exam=exam, subject=subject, top_k=top_k)
    if not chunks:
        return RAGResult(question=question, answer="No relevant content found.",
                         sources=[], rag_strategy="hyde_rag")
    chunks = expand_to_parent(chunks, client, top_n=3)[:5]
    context = _format_context(chunks)
    llm = get_llm()
    chain = ({"context": lambda _: context, "question": RunnablePassthrough(),
              "exam": lambda _: exam, "subject": lambda _: subject or "General"}
             | EXAM_RAG_PROMPT | llm | StrOutputParser())
    answer = chain.invoke(question)
    return RAGResult(question=question, answer=answer, sources=chunks, rag_strategy="hyde_rag",
                     extra={"hypothesis_preview": hypothesis[:150]})
