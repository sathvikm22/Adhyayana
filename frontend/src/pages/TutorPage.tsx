import { useState, useRef, useEffect, KeyboardEvent } from "react";
import { Send } from "lucide-react";
import StrategyBadge from "@/components/shared/StrategyBadge";
import { useStore } from "@/store/useStore";
import { useChatMutation, useChatHistory } from "@/api/hooks";

interface Message {
  role: "user" | "ai";
  content: string;
  strategy?: string;
  queryType?: string;
  sources?: { chapter: string; pages: string }[];
  createdAt?: string;
}

export default function TutorPage() {
  const { activeExam, studentId, sessionId } = useStore();
  const chat = useChatMutation();
  const { data: history } = useChatHistory(sessionId);
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [thinking, setThinking] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);

  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, thinking]);

  // Hydrate chat from backend history on first load so conversations persist across refresh/login.
  useEffect(() => {
    if (!history || !Array.isArray(history) || history.length === 0) return;
    if (messages.length > 0) return;
    const sorted = [...history].sort((a: any, b: any) =>
      new Date(a.created_at ?? a.createdAt ?? 0).getTime() -
      new Date(b.created_at ?? b.createdAt ?? 0).getTime()
    );
    const initialMessages: Message[] = sorted.map((m: any) => ({
      role: m.role === "assistant" ? "ai" : "user",
      content: m.content,
      createdAt: m.created_at ?? m.createdAt,
    }));
    setMessages(initialMessages);
  }, [history, messages.length]);

  const sendMessage = (text: string) => {
    if (!text.trim()) return;
    const userMsg: Message = { role: "user", content: text };
    setMessages(prev => [...prev, userMsg]);
    setInput("");
    setThinking(true);

    chat.mutate(
      { question: text, exam: activeExam, student_id: studentId, session_id: sessionId },
      {
        onSuccess: (data: any) => {
          setThinking(false);
          setMessages(prev => [...prev, {
            role: "ai",
            content: data.answer || data.response || "No response received.",
            strategy: data.rag_strategy_used || data.strategy,
            queryType: data.query_type,
            sources: (data.sources || []).map((s: { chapter?: string; page_start?: number; page_end?: number; pages?: string }) => ({
              chapter: s.chapter,
              pages: s.pages ?? (s.page_start != null && s.page_end != null ? `${s.page_start}-${s.page_end}` : ""),
            })),
          }]);
        },
        onError: () => {
          setThinking(false);
          setMessages(prev => [...prev, { role: "ai", content: "Sorry, something went wrong. Please try again." }]);
        },
      }
    );
  };

  const handleKey = (e: KeyboardEvent) => {
    if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); sendMessage(input); }
  };

  return (
    <div className="flex gap-4 h-full min-h-0">
      {/* Chat Area */}
      <div className="flex-1 flex flex-col min-h-0">
        <div className="flex-1 min-h-0 overflow-y-auto space-y-4 pr-2 pb-4">
          {messages.length === 0 && !thinking && (
            <div className="flex flex-col items-center justify-center h-full">
              <p className="text-xl text-examai-black font-semibold">Welcome back, ready to go</p>
            </div>
          )}

          {messages.map((msg, i) => (
            <div key={i} className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}>
              <div className={`max-w-[75%] ${
                msg.role === "user"
                  ? "bg-examai-black text-white rounded-3xl rounded-br-sm px-5 py-3"
                  : "bg-white rounded-3xl rounded-bl-sm px-5 py-4 border border-examai-border"
              }`}>
                {msg.role === "ai" && (msg.strategy || msg.queryType) && (
                  <div className="flex gap-2 mb-2">
                    {msg.strategy && <StrategyBadge type={msg.strategy} />}
                    {msg.queryType && <StrategyBadge type={msg.queryType} />}
                  </div>
                )}
                <p className="text-sm leading-relaxed whitespace-pre-wrap">{msg.content}</p>
                {msg.role === "ai" && msg.sources && msg.sources.length > 0 && (
                  <details className="mt-3">
                    <summary className="text-xs text-examai-orange font-medium cursor-pointer">{msg.sources.length} sources</summary>
                    <div className="flex flex-wrap gap-1 mt-2">
                      {msg.sources.map((s, j) => (
                        <span key={j} className="bg-examai-cream rounded-full px-2.5 py-1 text-xs text-examai-black">{s.chapter} p.{s.pages}</span>
                      ))}
                    </div>
                  </details>
                )}
              </div>
            </div>
          ))}

          {thinking && (
            <div className="flex justify-start">
              <div className="bg-white rounded-3xl rounded-bl-sm px-5 py-4 border border-examai-border">
                <div className="flex gap-1.5">
                  {[0, 1, 2].map(i => (
                    <span key={i} className="w-2 h-2 bg-examai-muted rounded-full animate-pulse-dot" style={{ animationDelay: `${i * 0.16}s` }} />
                  ))}
                </div>
              </div>
            </div>
          )}
          <div ref={endRef} />
        </div>

        {/* Input */}
        <div className="mt-6 mb-2 bg-white rounded-3xl border border-examai-border flex items-end p-2 gap-2 shrink-0">
          <textarea
            className="flex-1 resize-none text-sm bg-transparent outline-none placeholder:text-[#aaaaaa] py-2 max-h-32"
            placeholder="What’s your query today?"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKey}
            rows={1}
          />
          <button
            className="bg-examai-orange rounded-full w-10 h-10 flex items-center justify-center text-white hover:bg-[#e04a2a] transition-colors shrink-0"
            onClick={() => sendMessage(input)}
            disabled={!input.trim()}
          >
            <Send size={16} />
          </button>
        </div>
      </div>

      {/* History Panel */}
      <div className="w-72 space-y-4 shrink-0">
        <div className="bg-white rounded-3xl p-5 max-h-full overflow-y-auto">
          <h3 className="text-sm font-semibold text-examai-black mb-3">Chat history</h3>
          {history && Array.isArray(history) && history.length > 0 ? (
            <div className="space-y-3">
              {[...history]
                .sort((a: any, b: any) =>
                  new Date(b.created_at ?? b.createdAt ?? 0).getTime() -
                  new Date(a.created_at ?? a.createdAt ?? 0).getTime()
                )
                .map((m: any) => (
                  <div key={m.id} className="text-xs">
                    <div className="flex justify-between gap-2">
                      <span className="font-medium text-examai-black">
                        {m.role === "assistant" ? "AI" : "You"}
                      </span>
                      {m.created_at && (
                        <span className="text-[10px] text-examai-muted">
                          {new Date(m.created_at).toLocaleTimeString()}
                        </span>
                      )}
                    </div>
                    <button
                      type="button"
                      className="w-full text-left text-examai-muted hover:text-examai-black truncate mt-0.5"
                      onClick={() =>
                        setMessages(prev => [
                          ...prev,
                          { role: m.role === "assistant" ? "ai" : "user", content: m.content, createdAt: m.created_at },
                        ])
                      }
                    >
                      {m.content}
                    </button>
                  </div>
                ))}
            </div>
          ) : (
            <p className="text-xs text-examai-muted">
              Your conversation history will appear here with timestamps after you start chatting.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
