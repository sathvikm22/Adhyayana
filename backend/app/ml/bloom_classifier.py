"""app/ml/bloom_classifier.py — Bloom's Taxonomy Question Classifier + Generator"""
from __future__ import annotations
from typing import Optional
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.output_parsers import StrOutputParser
from app.rag.basic_rag import get_llm

BLOOM_LABELS = {
    1: "Remember",   2: "Understand", 3: "Apply",
    4: "Analyze",    5: "Evaluate",   6: "Create"
}

CLASSIFY_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """Classify the Bloom's taxonomy level of this exam question (1-6):
1=Remember, 2=Understand, 3=Apply, 4=Analyze, 5=Evaluate, 6=Create
Output ONLY the number 1-6."""),
    ("human", "Question: {question}"),
])

GENERATE_PROMPTS = {
    1: (
        "Generate {n} MCQs testing DIRECT RECALL from the text. "
        "Each has 4 options (A-D). One correct answer marked with ✓."
    ),
    2: (
        "Generate {n} short-answer questions asking for EXPLANATION of concepts in the text. "
        "Keep them mostly conceptual, with at most 1 simple numerical check if relevant."
    ),
    3: (
        "Generate {n} JEE/NEET-style NUMERICAL / APPLICATION problems that require USING formulas "
        "from this chapter to calculate values (currents, voltages, fields, energies, etc.). "
        "At least half of the questions MUST be full numerical problems with given data and a numeric answer."
    ),
    4: (
        "Generate {n} questions that ANALYZE or COMPARE concepts AND include quantitative reasoning. "
        "Mix conceptual analysis with numerical subparts (for example: first explain, then compute)."
    ),
    5: (
        "Generate {n} evaluation questions asking students to JUDGE or ASSESS scientific claims, "
        "including at least a couple of questions where they must check a claim by doing a calculation."
    ),
    6: (
        "Generate {n} higher-order questions asking students to DESIGN or CREATE something (experimental setups, "
        "circuits, study plans) and, where appropriate, include numerical parameters they must work with."
    ),
}

QUESTION_GEN_PROMPT = ChatPromptTemplate.from_messages([
    ("system", """You are an expert {exam} question paper setter. {instruction}

STRICT RULES:
- Use ONLY the information in the provided source content.
- Stay STRICTLY within the specified chapter: "{chapter}" for {exam}. Do NOT mix in topics from other chapters.
- Questions must be syllabus-aligned JEE/NEET style for this chapter only.
- For higher Bloom levels (L3 and above), include NUMERICAL / PROBLEM-SOLVING questions that require calculations and application of formulas from this chapter.

Formatting:
- Format each question clearly.
- For MCQs include options A) B) C) D) with the single correct answer marked ✓.
- Include [BLOOM: L{level}][DIFFICULTY: {difficulty}] tags on each question.

Exam: {exam} | Chapter: {chapter}"""),
    ("human", "Source content (chapter-specific):\n{content}\n\nGenerate exactly {n} questions."),
])

def classify_bloom_level(question: str) -> int:
    try:
        llm = get_llm()
        raw = (CLASSIFY_PROMPT | llm | StrOutputParser()).invoke({"question": question}).strip()
        level = int(raw[0]) if raw and raw[0].isdigit() else 1
        return max(1, min(6, level))
    except Exception:
        return 1

def generate_questions(content: str, exam: str, bloom_level: int = 1,
                       n: int = 5, difficulty: str = "medium",
                       chapter: str = "") -> str:
    llm = get_llm()
    inst = GENERATE_PROMPTS.get(bloom_level, GENERATE_PROMPTS[1]).format(n=n)
    return (QUESTION_GEN_PROMPT | llm | StrOutputParser()).invoke({
        "exam": exam, "instruction": inst, "level": bloom_level,
        "difficulty": difficulty, "chapter": chapter,
        "content": content[:4000], "n": n,
    })
