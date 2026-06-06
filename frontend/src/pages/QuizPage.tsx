import { useState } from "react";
import { ChevronDown, ChevronUp, Copy, Download, Loader2, AlertTriangle, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useStore } from "@/store/useStore";
import { useGenerateQuestions, useGeneratePaper, useSubmitQuiz } from "@/api/hooks";

const bloomLevels = ["Remember", "Understand", "Apply", "Analyze", "Evaluate", "Create"];
const bloomToLevel: Record<string, number> = { Remember: 1, Understand: 2, Apply: 3, Analyze: 4, Evaluate: 5, Create: 6 };
const bloomColors: Record<string, string> = {
  Remember: "bg-examai-yellow text-examai-black",
  Understand: "bg-examai-purple text-white",
  Apply: "bg-blue-card text-examai-black",
  Analyze: "bg-examai-orange text-white",
  Evaluate: "bg-green-card text-examai-black",
  Create: "bg-examai-black text-white",
};

export default function QuizPage() {
  const { activeExam } = useStore();
  const genQ = useGenerateQuestions();
  const genP = useGeneratePaper();
  const submitQuiz = useSubmitQuiz();

  const [tab, setTab] = useState<"questions" | "paper">("questions");
  const [qForm, setQForm] = useState({ bloom: "Remember", count: "5", difficulty: "medium", subject: "", chapter: "" });
  const [pForm, setPForm] = useState({ count: "30", type: "MCQ", subject: "" });
  const [expanded, setExpanded] = useState<number | null>(null);
  const [questionsZoomOpen, setQuestionsZoomOpen] = useState(false);
  const [paperZoomOpen, setPaperZoomOpen] = useState(false);
  const [selfEval, setSelfEval] = useState({ correct: "0", total: "10", avgTime: "60", chapter: "", topic: "" });

  const questionsRaw = genQ.data?.questions_text ?? "";
  const questions = Array.isArray(genQ.data?.questions) ? genQ.data.questions : (questionsRaw ? questionsRaw.split(/\n(?=\d+\.|\d+\)|\*)/).map((t, i) => ({ question: t.trim(), type: "factual" })).filter((q: { question: string }) => q.question) : []);
  const paper = genP.data?.paper || genP.data?.content || "";

  return (
    <div className="flex flex-col h-full min-h-0 gap-6">
      <div className="flex-shrink-0">
        <h1 className="text-[28px] font-bold text-examai-black">Quiz Generator</h1>
        <p className="text-sm text-examai-muted">Dashboard / Quiz</p>
      </div>

      {/* Tabs */}
      <div className="flex-shrink-0 flex gap-2">
        <Button variant={tab === "questions" ? "pill" : "pill-inactive"} size="sm" onClick={() => setTab("questions")}>Generate Questions</Button>
        <Button variant={tab === "paper" ? "pill" : "pill-inactive"} size="sm" onClick={() => setTab("paper")}>Full Mock Paper</Button>
      </div>

      {tab === "questions" && (
        <>
          <div className="flex-shrink-0 bg-white rounded-3xl p-6">
            <p className="text-xs text-examai-muted mb-3">Use the same <strong>Subject</strong> as when you uploaded (e.g. Physics). Match the exam pill (JEE/NEET) to your uploads. Leave <strong>Chapter</strong> empty for chapterwise or single-topic PDFs.</p>
            <div className="grid grid-cols-3 gap-3 mb-3">
              <select className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none" value={qForm.bloom} onChange={e => setQForm(p => ({ ...p, bloom: e.target.value }))}>
                {bloomLevels.map(b => <option key={b}>{b}</option>)}
              </select>
              <input type="number" min={1} max={50} placeholder="No. of Questions" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={qForm.count} onChange={e => setQForm(p => ({ ...p, count: e.target.value }))} />
              <select className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none" value={qForm.difficulty} onChange={e => setQForm(p => ({ ...p, difficulty: e.target.value }))}>
                <option value="easy">Easy</option>
                <option value="medium">Medium</option>
                <option value="hard">Hard</option>
              </select>
            </div>
            <div className="grid grid-cols-2 gap-3 mb-4">
              <input placeholder="Subject (e.g. Physics)" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={qForm.subject} onChange={e => setQForm(p => ({ ...p, subject: e.target.value }))} />
              <input placeholder="Chapter (e.g. Motion in a Plane)" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={qForm.chapter} onChange={e => setQForm(p => ({ ...p, chapter: e.target.value }))} />
            </div>
            <Button className="w-full" disabled={genQ.isPending} onClick={() => genQ.mutate({ exam: activeExam, bloom_level: bloomToLevel[qForm.bloom] ?? 1, n_questions: parseInt(qForm.count, 10), difficulty: qForm.difficulty, subject: qForm.subject, chapter: qForm.chapter })}>
              {genQ.isPending ? <><Loader2 size={16} className="animate-spin" /> Generating...</> : "Generate Questions"}
            </Button>
            {genQ.isError && <p className="text-sm text-red-600 mt-2">{String(genQ.error?.message)}</p>}
          </div>

          {(questions.length > 0 || questionsRaw) && (
            <div className="flex-1 min-h-0 bg-white rounded-3xl overflow-hidden flex flex-col">
              <div className="flex-shrink-0 flex items-center justify-between gap-3 p-6 pb-0">
                <h2 className="text-lg font-semibold text-examai-black">Generated Questions</h2>
                <button
                  type="button"
                  onClick={() => setQuestionsZoomOpen(true)}
                  className="p-2 rounded-xl text-examai-muted hover:text-examai-orange hover:bg-examai-cream transition-colors"
                  aria-label="Expand questions view"
                >
                  <ZoomIn size={20} />
                </button>
              </div>
              <div className="overflow-y-auto flex-1 min-h-0 p-6 pt-4 space-y-2 pr-2">
                {questions.length > 0 ? questions.map((q: any, i: number) => (
                  <div key={i} className="border border-examai-border rounded-2xl">
                    <button className="w-full flex items-center justify-between p-4 text-left" onClick={() => setExpanded(expanded === i ? null : i)}>
                      <div className="flex items-center gap-3">
                        <span className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${bloomColors[q.bloom_level] || "bg-examai-border"}`}>{i + 1}</span>
                        <p className="text-sm text-examai-black font-medium">{typeof q === "string" ? q : q.question}</p>
                      </div>
                      {expanded === i ? <ChevronUp size={16} /> : <ChevronDown size={16} />}
                    </button>
                    {expanded === i && (q.options || q.explanation) && (
                      <div className="px-4 pb-4 pl-12 space-y-1.5">
                        {(q.options || []).map((opt: string, j: number) => (
                          <p key={j} className="text-sm text-examai-black/70">{String.fromCharCode(65 + j)}. {opt}</p>
                        ))}
                        {q.explanation && <p className="text-xs text-examai-muted mt-2">{q.explanation}</p>}
                      </div>
                    )}
                  </div>
                )) : (
                  <pre className="bg-examai-cream rounded-2xl p-4 text-sm whitespace-pre-wrap">{questionsRaw}</pre>
                )}
              </div>
            </div>
          )}

          {/* Questions zoom popup */}
          {questionsZoomOpen && (questions.length > 0 || questionsRaw) && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50"
              onClick={() => setQuestionsZoomOpen(false)}
            >
              <div
                className="bg-white rounded-3xl shadow-2xl w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex-shrink-0 flex items-center justify-between p-6 border-b border-examai-border">
                  <h2 className="text-lg font-semibold text-examai-black">Generated Questions</h2>
                  <button
                    type="button"
                    onClick={() => setQuestionsZoomOpen(false)}
                    className="p-2 rounded-xl text-examai-muted hover:text-examai-orange hover:bg-examai-cream transition-colors"
                    aria-label="Close expanded view"
                  >
                    <ZoomOut size={20} />
                  </button>
                </div>
                <div className="flex-1 min-h-0 overflow-y-auto p-6 space-y-3 text-base">
                  {questions.length > 0 ? questions.map((q: any, i: number) => (
                    <div key={i} className="border border-examai-border rounded-2xl p-5 bg-examai-cream/30">
                      <div className="flex items-start gap-3">
                        <span className={`rounded-full px-3 py-1 text-sm font-medium shrink-0 ${bloomColors[q.bloom_level] || "bg-examai-border"}`}>{i + 1}</span>
                        <div className="min-w-0">
                          <p className="text-examai-black font-medium">{typeof q === "string" ? q : q.question}</p>
                          {(q.options || []).length > 0 && (
                            <ul className="mt-2 space-y-1 text-examai-black/80">
                              {(q.options || []).map((opt: string, j: number) => (
                                <li key={j}>{String.fromCharCode(65 + j)}. {opt}</li>
                              ))}
                            </ul>
                          )}
                          {q.explanation && <p className="text-sm text-examai-muted mt-2">{q.explanation}</p>}
                        </div>
                      </div>
                    </div>
                  )) : (
                    <pre className="bg-examai-cream rounded-2xl p-6 text-base whitespace-pre-wrap">{questionsRaw}</pre>
                  )}
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {tab === "paper" && (
        <>
          <div className="flex-shrink-0 bg-white rounded-3xl p-6 space-y-4">
            <p className="text-xs text-examai-muted">Enter the subject for which you uploaded documents (e.g. Physics). The mock paper will use only that subject&apos;s content.</p>
            <div className="grid grid-cols-3 gap-3">
              <input type="number" placeholder="No. of Questions" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={pForm.count} onChange={e => setPForm(p => ({ ...p, count: e.target.value }))} />
              <select className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none" value={pForm.type} onChange={e => setPForm(p => ({ ...p, type: e.target.value }))}>
                <option>MCQ</option>
                <option>Subjective</option>
                <option>Mixed</option>
              </select>
              <input placeholder="Subject (required, e.g. Physics)" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={pForm.subject} onChange={e => setPForm(p => ({ ...p, subject: e.target.value }))} />
            </div>
            <div className="bg-yellow-card rounded-2xl p-3 flex items-center gap-2 text-sm text-yellow-700">
              <AlertTriangle size={16} /> ⏳ Long-Context RAG — 1-3 minutes
            </div>
            <Button className="w-full" disabled={genP.isPending} onClick={() => genP.mutate({ exam: activeExam, n_questions: parseInt(pForm.count, 10), task_type: pForm.type, subject: pForm.subject })}>
              {genP.isPending ? <><Loader2 size={16} className="animate-spin" /> Generating...</> : "Generate Paper"}
            </Button>
            {genP.isError && <p className="text-sm text-red-600 mt-2">{String(genP.error?.message)}</p>}
          </div>
          {paper && (
            <div className="flex-1 min-h-0 bg-white rounded-3xl overflow-hidden flex flex-col">
              <div className="flex-shrink-0 flex items-center justify-between gap-3 p-6 pb-0">
                <h2 className="text-lg font-semibold text-examai-black">Mock Paper</h2>
                <button
                  type="button"
                  onClick={() => setPaperZoomOpen(true)}
                  className="p-2 rounded-xl text-examai-muted hover:text-examai-orange hover:bg-examai-cream transition-colors"
                  aria-label="Expand paper view"
                >
                  <ZoomIn size={20} />
                </button>
              </div>
              <div className="flex-1 min-h-0 p-6 pt-4 overflow-hidden flex flex-col">
                <pre className="flex-1 min-h-0 bg-examai-cream rounded-2xl p-4 text-sm whitespace-pre-wrap overflow-auto">{paper}</pre>
                <div className="flex gap-2 mt-3 flex-shrink-0">
                  <Button variant="secondary" size="sm" onClick={() => navigator.clipboard.writeText(paper)}><Copy size={14} /> Copy</Button>
                  <Button variant="secondary" size="sm" onClick={() => { const b = new Blob([paper], { type: "text/plain" }); const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "mock_paper.txt"; a.click(); }}><Download size={14} /> Download</Button>
                </div>
              </div>
            </div>
          )}

          {/* Mock paper zoom popup */}
          {paperZoomOpen && paper && (
            <div
              className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50"
              onClick={() => setPaperZoomOpen(false)}
            >
              <div
                className="bg-white rounded-3xl shadow-2xl w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden"
                onClick={(e) => e.stopPropagation()}
              >
                <div className="flex-shrink-0 flex items-center justify-between p-6 border-b border-examai-border">
                  <h2 className="text-lg font-semibold text-examai-black">Mock Paper</h2>
                  <button
                    type="button"
                    onClick={() => setPaperZoomOpen(false)}
                    className="p-2 rounded-xl text-examai-muted hover:text-examai-orange hover:bg-examai-cream transition-colors"
                    aria-label="Close expanded view"
                  >
                    <ZoomOut size={20} />
                  </button>
                </div>
                <div className="flex-1 min-h-0 overflow-y-auto p-6">
                  <pre className="bg-examai-cream rounded-2xl p-6 text-base whitespace-pre-wrap">{paper}</pre>
                  <div className="flex gap-2 mt-4">
                    <Button variant="secondary" size="sm" onClick={() => navigator.clipboard.writeText(paper)}><Copy size={14} /> Copy</Button>
                    <Button variant="secondary" size="sm" onClick={() => { const b = new Blob([paper], { type: "text/plain" }); const a = document.createElement("a"); a.href = URL.createObjectURL(b); a.download = "mock_paper.txt"; a.click(); }}><Download size={14} /> Download</Button>
                  </div>
                </div>
              </div>
            </div>
          )}
        </>
      )}

      {/* Log a Quiz Attempt — below generated content so questions/paper have room */}
      <div className="flex-shrink-0 bg-white rounded-3xl p-6 space-y-4">
        <h2 className="text-lg font-semibold text-examai-black">Log a Quiz Attempt</h2>
        <p className="text-xs text-examai-muted">
          Record how you performed on any quiz or mock test to update your analytics and adaptive study plan.
        </p>
        <div className="grid grid-cols-4 gap-3">
          <input
            type="number"
            min={0}
            className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none"
            placeholder="Correct"
            value={selfEval.correct}
            onChange={e => setSelfEval(p => ({ ...p, correct: e.target.value }))}
          />
          <input
            type="number"
            min={1}
            className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none"
            placeholder="Total"
            value={selfEval.total}
            onChange={e => setSelfEval(p => ({ ...p, total: e.target.value }))}
          />
          <input
            type="number"
            min={1}
            className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none"
            placeholder="Avg time (s)"
            value={selfEval.avgTime}
            onChange={e => setSelfEval(p => ({ ...p, avgTime: e.target.value }))}
          />
          <input
            className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]"
            placeholder="Chapter / Topic"
            value={selfEval.chapter}
            onChange={e => setSelfEval(p => ({ ...p, chapter: e.target.value, topic: e.target.value }))}
          />
        </div>
        <div className="flex justify-end">
          <Button
            size="sm"
            disabled={submitQuiz.isPending}
            onClick={() => {
              const total = Math.max(1, parseInt(selfEval.total || "0", 10) || 0);
              const correct = Math.min(total, Math.max(0, parseInt(selfEval.correct || "0", 10) || 0));
              const avgTime = Math.max(1, parseFloat(selfEval.avgTime || "60") || 60);
              const responses = Array.from({ length: total }).map((_, idx) => ({
                correct: idx < correct,
                time_taken: avgTime,
                irt_difficulty: 0.0,
                chapter: selfEval.chapter || "",
                topic: selfEval.topic || "",
              }));
              submitQuiz.mutate({ responses });
            }}
          >
            {submitQuiz.isPending ? <><Loader2 size={14} className="animate-spin" /> Saving...</> : "Save Attempt"}
          </Button>
        </div>
      </div>
    </div>
  );
}
