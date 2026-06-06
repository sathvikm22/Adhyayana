import { ExternalLink, Loader2, CheckCircle } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useAgentStatus, useGraphViz, useRunEval, useAgentCard } from "@/api/hooks";

const agentList = [
  { name: "Query Router", desc: "Classifies questions by Bloom's taxonomy and routes to optimal RAG strategy", role: "Router", bg: "bg-yellow-card" },
  { name: "Retriever Agent", desc: "Multi-strategy retrieval with hybrid search, cross-encoder reranking", role: "Retrieval", bg: "bg-purple-card" },
  { name: "Generator Agent", desc: "Produces answers with citations using exam-specific prompts", role: "Generation", bg: "bg-blue-card" },
  { name: "Quiz Master", desc: "Generates Bloom-leveled questions with IRT difficulty estimation", role: "Assessment", bg: "bg-green-card" },
  { name: "Study Planner", desc: "Creates adaptive schedules using DKT mastery + SM-2 spaced repetition", role: "Planning", bg: "bg-yellow-card" },
  { name: "Analytics Engine", desc: "Tracks IRT ability, chapter mastery, and identifies weak areas", role: "Analytics", bg: "bg-purple-card" },
  { name: "Knowledge Graph", desc: "Builds and queries topic prerequisite graphs for curriculum mapping", role: "Knowledge", bg: "bg-blue-card" },
  { name: "Evaluator", desc: "Runs RAGAS evaluation pipeline with MLflow experiment tracking", role: "Evaluation", bg: "bg-green-card" },
];

const strategyTable = [
  { type: "factual", strategy: "Semantic Search + BM25", when: "Direct recall questions (What, When, Who)" },
  { type: "conceptual", strategy: "Multi-Hop RAG + Knowledge Graph", when: "Explain, Compare, Describe mechanisms" },
  { type: "numerical", strategy: "Step-by-step CoT + Formula Retrieval", when: "Calculate, Derive, Solve" },
  { type: "multi_hop", strategy: "Iterative Retrieval + Cross-doc Linking", when: "Questions spanning multiple chapters" },
  { type: "visual", strategy: "Diagram Description + Spatial Reasoning", when: "Diagram-based or figure questions" },
];

const monitoringLinks = [
  { name: "LangSmith", desc: "Trace agent executions", url: "#" },
  { name: "MLflow", desc: "Experiment tracking", url: "#" },
  { name: "Grafana", desc: "System metrics", url: "#" },
  { name: "Qdrant", desc: "Vector DB dashboard", url: "#" },
];

const strategyColors: Record<string, string> = {
  factual: "bg-examai-yellow text-examai-black",
  conceptual: "bg-examai-purple text-white",
  numerical: "bg-blue-card text-examai-black",
  multi_hop: "bg-examai-orange text-white",
  visual: "bg-green-card text-examai-black",
};

export default function AgentsPage() {
  const { data: status } = useAgentStatus();
  const { data: graphViz } = useGraphViz();
  const runEval = useRunEval();
  const { data: agentCard } = useAgentCard();

  return (
    <div className="space-y-6 min-h-[calc(100vh-180px)]">
      <div className="flex items-center gap-3">
        <h1 className="text-[28px] font-bold text-examai-black">Agent System</h1>
        <span className="w-2.5 h-2.5 bg-green-500 rounded-full" />
        <span className="text-sm text-examai-muted">Phase 5-6 — Operational</span>
      </div>

      {/* Agent Grid */}
      <div className="grid grid-cols-3 gap-4">
        {agentList.map((a) => (
          <div key={a.name} className={`${a.bg} rounded-3xl p-5 relative`}>
            <span className="bg-examai-black text-white rounded-full px-3 py-1 text-xs font-medium">{a.name}</span>
            <p className="text-sm text-examai-black mt-3 leading-relaxed">{a.desc}</p>
            <span className="absolute bottom-4 right-4 bg-white/80 rounded-full px-2.5 py-0.5 text-xs font-medium text-examai-black">{a.role}</span>
          </div>
        ))}
      </div>

      {/* RAG Strategy Table */}
      <div className="bg-white rounded-3xl p-6">
        <h2 className="text-lg font-semibold text-examai-black mb-4">Query Routing Map</h2>
        <table className="w-full text-sm text-left">
          <thead>
            <tr className="text-examai-muted text-xs font-medium tracking-wide">
              <th className="pb-3">Query Type</th>
              <th className="pb-3">Primary Strategy</th>
              <th className="pb-3">When Used</th>
            </tr>
          </thead>
          <tbody>
            {strategyTable.map((r) => (
              <tr key={r.type} className="border-b border-examai-border hover:bg-examai-cream h-14">
                <td><span className={`rounded-full px-3 py-1 text-xs font-medium ${strategyColors[r.type]}`}>{r.type.replace("_", " ")}</span></td>
                <td className="text-examai-black font-medium">{r.strategy}</td>
                <td className="text-examai-muted">{r.when}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {/* LangGraph Flow */}
      <div className="bg-white rounded-3xl p-6">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-examai-black">Flow Diagram</h2>
          <a href="https://mermaid.live" target="_blank" rel="noopener noreferrer" className="text-sm text-examai-orange font-medium hover:underline flex items-center gap-1">
            Open in mermaid.live <ExternalLink size={14} />
          </a>
        </div>
        <pre className="bg-examai-cream rounded-2xl p-4 text-xs font-mono whitespace-pre-wrap overflow-auto max-h-60">
          {graphViz?.mermaid || `graph TD
    A[User Query] --> B[Query Router]
    B --> C{Query Type}
    C -->|Factual| D[Semantic + BM25]
    C -->|Conceptual| E[Multi-Hop RAG]
    C -->|Numerical| F[CoT + Formula]
    C -->|Multi-hop| G[Iterative Retrieval]
    C -->|Visual| H[Diagram RAG]
    D --> I[Generator]
    E --> I
    F --> I
    G --> I
    H --> I
    I --> J[Response + Citations]`}
        </pre>
      </div>

      {/* RAGAS Evaluation */}
      <div className="bg-examai-black rounded-3xl p-6 text-white">
        <h2 className="text-lg font-semibold mb-2">Run Evaluation</h2>
        <p className="text-sm text-white/60 mb-4">Run RAGAS evaluation pipeline with MLflow tracking</p>
        <div className="flex gap-3">
          <Button disabled={runEval.isPending} onClick={() => runEval.mutate({ exam: "NEET", n_questions: 5 })}>
            {runEval.isPending ? <Loader2 size={14} className="animate-spin" /> : null} NEET (5 Qs)
          </Button>
          <Button disabled={runEval.isPending} onClick={() => runEval.mutate({ exam: "JEE", n_questions: 5 })}>
            JEE (5 Qs)
          </Button>
        </div>
        {runEval.isSuccess && (
          <div className="mt-3 flex items-center gap-2 text-green-400 text-sm">
            <CheckCircle size={16} /> Evaluation complete — <a href="#" className="text-examai-orange hover:underline">View in MLflow</a>
          </div>
        )}
      </div>

      {/* A2A Card */}
      <div className="bg-white rounded-3xl p-6">
        <h2 className="text-lg font-semibold text-examai-black mb-3">Agent-to-Agent Card</h2>
        <div className="grid grid-cols-2 gap-4 text-sm">
          <div><span className="text-examai-muted">Agent ID:</span> <span className="font-medium">{agentCard?.agent_id || "examai-engine-v1"}</span></div>
          <div><span className="text-examai-muted">Supported Exams:</span> <span className="font-medium">{agentCard?.supported_exams?.join(", ") || "NEET, JEE, UPSC, GATE"}</span></div>
          <div><span className="text-examai-muted">Tools:</span> <span className="font-medium">{agentCard?.tools?.join(", ") || "rag, quiz, planner, analytics"}</span></div>
          <div><span className="text-examai-muted">MCP Endpoint:</span> <span className="font-mono text-xs">{agentCard?.mcp_endpoint || "/api/mcp"}</span></div>
        </div>
      </div>

      {/* Monitoring */}
      <div className="grid grid-cols-4 gap-4">
        {monitoringLinks.map((m) => (
          <a key={m.name} href={m.url} target="_blank" rel="noopener noreferrer" className="bg-white rounded-3xl p-5 hover:bg-examai-cream transition-colors group">
            <div className="flex items-center justify-between mb-1">
              <h3 className="text-sm font-semibold text-examai-black">{m.name}</h3>
              <ExternalLink size={14} className="text-examai-muted group-hover:text-examai-orange transition-colors" />
            </div>
            <p className="text-xs text-examai-muted">{m.desc}</p>
          </a>
        ))}
      </div>
    </div>
  );
}
