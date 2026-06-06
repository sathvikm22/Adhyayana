import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { useStore } from "@/store/useStore";
import { useAuthStore } from "@/store/authStore";

const API = import.meta.env.VITE_API_URL ?? "";

function getAuthHeaders(): Record<string, string> {
  const token = useAuthStore.getState().token;
  if (!token) return {};
  return { Authorization: `Bearer ${token}` };
}

async function apiFetch(url: string, options?: RequestInit) {
  const headers = new Headers(options?.headers);
  Object.entries(getAuthHeaders()).forEach(([k, v]) => headers.set(k, v));
  const res = await fetch(`${API}${url}`, { ...options, headers });
  if (!res.ok) {
    let message = `API error: ${res.status}`;
    try {
      const body = await res.json();
      const detail = body?.detail;
      if (typeof detail === "string") message = detail;
      else if (Array.isArray(detail)) message = detail.map((d: any) => d?.msg ?? d).join("; ");
      else if (detail?.msg) message = detail.msg;
    } catch {
      const text = await res.text();
      if (text) message = text.slice(0, 200);
    }
    throw new Error(message);
  }
  return res.json();
}

// Documents
export function useDocuments() {
  const exam = useStore((s) => s.activeExam);
  return useQuery({
    queryKey: ["documents", exam],
    queryFn: () => apiFetch(`/api/documents?exam=${exam}`),
    refetchInterval: (query) => {
      const data = query.state.data as any[];
      return data?.some((d: any) => d.status === "processing") ? 3000 : false;
    },
  });
}

export function useUploadDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (formData: FormData) => {
      const r = await fetch(`${API}/api/upload`, {
        method: "POST",
        body: formData,
        headers: getAuthHeaders(),
      });
      if (!r.ok) {
        throw new Error(await parseErrorResponse(r));
      }
      return r.json();
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
  });
}

export function useDeleteDocument() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) =>
      fetch(`${API}/api/documents/${id}`, {
        method: "DELETE",
        headers: getAuthHeaders(),
      }).then((r) => r.json()),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["documents"] }),
  });
}

// Chat
export function useChatMutation() {
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch("/api/chat", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
}

// Quiz
export function useGenerateQuestions() {
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch("/api/quiz/generate-questions", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
}

export function useGeneratePaper() {
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch("/api/quiz/generate-paper", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
  });
}

export function useSubmitQuiz() {
  const { studentId, activeExam } = useStore();
  return useMutation({
    mutationFn: (body: { responses: Array<Record<string, unknown>> }) =>
      apiFetch(`/api/quiz/submit?student_id=${encodeURIComponent(studentId)}&exam=${encodeURIComponent(activeExam)}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ responses: body.responses }),
      }),
  });
}

export function useBuildGraph() {
  return useMutation({
    mutationFn: (params: { exam: string; subject: string }) => apiFetch(`/api/quiz/build-graph?exam=${params.exam}&subject=${params.subject}`, { method: "POST" }),
  });
}

export function useVersionCompare() {
  return useMutation({
    mutationFn: (body: Record<string, unknown>) => apiFetch("/api/quiz/version-compare", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        exam: body.exam,
        old_year: body.year1 ?? body.old_year,
        new_year: body.year2 ?? body.new_year,
        subject: body.subject,
      }),
    }),
  });
}

export function useTopicHeatmap() {
  const exam = useStore((s) => s.activeExam);
  return useQuery({ queryKey: ["heatmap", exam], queryFn: () => apiFetch(`/api/quiz/topic-heatmap?exam=${exam}`), enabled: false });
}

// Study Plan
export function useGeneratePlan() {
  return useMutation({
    mutationFn: (params: { studentId: string; exam: string; examDate: string; hoursPerDay: number }) =>
      apiFetch(`/api/study-plan/generate?student_id=${params.studentId}&exam=${params.exam}&exam_date=${params.examDate}&hours_per_day=${params.hoursPerDay}`, { method: "POST" }),
  });
}

export function useStudyPlan() {
  const { studentId, activeExam } = useStore();
  return useQuery({
    queryKey: ["plan", studentId, activeExam],
    queryFn: async () => {
      const res = await apiFetch(`/api/study-plan/${studentId}?exam=${activeExam}`);
      return res?.plan ? { ...res, ...res.plan } : res;
    },
    enabled: !!studentId && !!activeExam,
  });
}

// Analytics
export function useAnalytics() {
  const { studentId, activeExam } = useStore();
  return useQuery({
    queryKey: ["analytics", studentId, activeExam],
    queryFn: () => apiFetch(`/api/analytics/${studentId}?exam=${activeExam}`),
    enabled: !!studentId && !!activeExam,
  });
}

export function useMastery() {
  const { studentId, activeExam } = useStore();
  return useQuery({
    queryKey: ["mastery", studentId, activeExam],
    queryFn: () => apiFetch(`/api/analytics/${studentId}/mastery?exam=${activeExam}`),
    enabled: !!studentId && !!activeExam,
  });
}

export function useReviewQueue() {
  const { studentId, activeExam } = useStore();
  return useQuery({
    queryKey: ["review", studentId, activeExam],
    queryFn: () => apiFetch(`/api/analytics/${studentId}/review-queue?exam=${activeExam}`),
    enabled: !!studentId && !!activeExam,
  });
}

// Chat history
export function useChatHistory(sessionId?: string) {
  return useQuery({
    queryKey: ["chat-history", sessionId],
    queryFn: () => apiFetch(`/api/chat/history${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ""}`),
    enabled: true,
  });
}

// Agents
export function useAgentStatus() {
  return useQuery({ queryKey: ["agents"], queryFn: () => apiFetch("/api/agents/status") });
}

export function useGraphViz() {
  return useQuery({ queryKey: ["graphviz"], queryFn: () => apiFetch("/api/agents/graph-viz") });
}

export function useRunEval() {
  return useMutation({
    mutationFn: (params: { exam: string; n_questions: number }) => apiFetch(`/api/agents/run-eval?exam=${params.exam}&n_questions=${params.n_questions}`, { method: "POST" }),
  });
}

export function useAgentCard() {
  return useQuery({ queryKey: ["agentcard"], queryFn: () => apiFetch("/api/agent-card") });
}

async function parseErrorResponse(r: Response): Promise<string> {
  const ct = r.headers.get("content-type") || "";
  if (ct.includes("application/json")) {
    try {
      const d = await r.json();
      return typeof d.detail === "string" ? d.detail : Array.isArray(d.detail) ? d.detail.map((x: { msg?: string }) => x.msg).filter(Boolean).join(", ") || "Request failed" : "Request failed";
    } catch {
      return `${r.status} ${r.statusText}`;
    }
  }
  const text = await r.text();
  return text || `${r.status} ${r.statusText}`;
}

// Auth
export function useLogin() {
  const setAuth = useAuthStore((s) => s.setAuth);
  return useMutation({
    mutationFn: async (body: { email: string; password: string }) => {
      const r = await fetch(`${API}/api/auth/login`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error(await parseErrorResponse(r));
      return r.json();
    },
    onSuccess: (data: { access_token: string; student_id: string; email: string; name?: string; exam?: string }) => {
      setAuth(data.access_token, {
        studentId: data.student_id,
        email: data.email,
        name: data.name ?? null,
        exam: data.exam ?? null,
      });
      useStore.getState().setStudentId(data.student_id);
    },
  });
}

export function useSignup() {
  const setAuth = useAuthStore((s) => s.setAuth);
  return useMutation({
    mutationFn: async (body: { name: string; email: string; password: string; exam?: string }) => {
      const r = await fetch(`${API}/api/auth/signup`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!r.ok) throw new Error(await parseErrorResponse(r));
      return r.json();
    },
    onSuccess: (data: { access_token: string; student_id: string; email: string; name?: string; exam?: string }) => {
      setAuth(data.access_token, {
        studentId: data.student_id,
        email: data.email,
        name: data.name ?? null,
        exam: data.exam ?? null,
      });
      useStore.getState().setStudentId(data.student_id);
    },
  });
}
