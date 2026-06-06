import { useState } from "react";
import { Calendar, Star, Loader2 } from "lucide-react";
import { Button } from "@/components/ui/button";
import { useStore } from "@/store/useStore";
import { useGeneratePlan, useStudyPlan, useReviewQueue } from "@/api/hooks";

const weekColors = ["border-l-examai-orange", "border-l-examai-purple", "border-l-examai-yellow", "border-l-[#4ade80]"];

export default function PlanPage() {
  const { activeExam, studentId } = useStore();
  const genPlan = useGeneratePlan();
  const { data: plan } = useStudyPlan();
  const { data: reviewQueue } = useReviewQueue();
  const [examDate, setExamDate] = useState("");
  const [hours, setHours] = useState("6");

  const weeks = plan?.weeks || plan?.schedule || [];
  const priorityTopics = plan?.priority_topics || [];
  const dueToday = plan?.sm2_due_today ?? reviewQueue?.due_today?.map((d: { concept_id?: string }) => d.concept_id ?? d) ?? [];

  return (
    <div className="space-y-6 min-h-[calc(100vh-180px)]">
      <div>
        <h1 className="text-[28px] font-bold text-examai-black">Adaptive Study Plan</h1>
        <p className="text-sm text-examai-muted">DKT mastery + SM-2 spaced repetition + knowledge graph prerequisites</p>
      </div>

      {/* Config */}
      <div className="bg-white rounded-3xl p-6">
        <div className="flex gap-3 items-end">
          <div className="flex-1">
            <label className="text-xs text-examai-muted font-medium tracking-wide block mb-1.5">EXAM DATE</label>
            <input type="date" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none w-full" value={examDate} onChange={e => setExamDate(e.target.value)} />
          </div>
          <div className="flex-1">
            <label className="text-xs text-examai-muted font-medium tracking-wide block mb-1.5">HOURS / DAY</label>
            <input type="number" min={1} max={16} className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none w-full" value={hours} onChange={e => setHours(e.target.value)} />
          </div>
          <Button disabled={genPlan.isPending || !examDate} onClick={() => genPlan.mutate({ studentId, exam: activeExam, examDate, hoursPerDay: parseInt(hours) })}>
            {genPlan.isPending ? <><Loader2 size={16} className="animate-spin" /> Generating...</> : "Generate Plan"}
          </Button>
        </div>
        <p className="text-xs text-examai-muted mt-3">Uses DKT mastery + SM-2 spaced repetition + knowledge graph prereqs</p>
      </div>

      {/* Empty state */}
      {weeks.length === 0 && !genPlan.isPending && (
        <div className="text-center py-20">
          <Calendar size={48} className="mx-auto text-[#cccccc] mb-3" />
          <p className="text-sm text-examai-muted mb-2">No study plan yet</p>
          <p className="text-xs text-examai-muted max-w-sm mx-auto">Set your exam date and daily study hours, then generate an adaptive plan powered by knowledge tracing.</p>
        </div>
      )}

      {/* Priority Topics */}
      {priorityTopics.length > 0 && (
        <div>
          <h2 className="text-lg font-semibold text-examai-orange mb-3">Priority Topics</h2>
          <div className="flex flex-wrap gap-2">
            {priorityTopics.map((t: any, i: number) => (
              <span key={i} className="bg-[#ffe8e8] text-red-700 rounded-full px-3 py-1 text-xs font-medium">{typeof t === "string" ? t : t.topic}</span>
            ))}
          </div>
        </div>
      )}

      {/* Weeks */}
      {weeks.map((week: any, wi: number) => (
        <div key={wi} className={`bg-white rounded-3xl p-6 border-l-4 ${weekColors[wi % weekColors.length]}`}>
          <h3 className="text-base font-semibold text-examai-black mb-4">Week {wi + 1} — {week.theme || week.title || ""}</h3>
          <table className="w-full text-sm">
            <thead>
              <tr className="text-examai-muted text-xs font-medium tracking-wide">
                <th className="text-left pb-2">Day</th>
                <th className="text-left pb-2">Date</th>
                <th className="text-left pb-2">Topics</th>
                <th className="text-left pb-2">Hours</th>
                <th className="text-left pb-2">Focus</th>
                <th className="text-left pb-2">Type</th>
              </tr>
            </thead>
            <tbody>
              {(week.days || []).map((day: any, di: number) => (
                <tr key={di} className={`border-b border-examai-border h-14 hover:bg-examai-cream ${day.is_mock ? "bg-yellow-card" : ""}`}>
                  <td className="font-medium text-examai-black">{day.day_name || `Day ${di + 1}`}</td>
                  <td className="text-examai-muted">{day.date || "—"}</td>
                  <td className="text-examai-black">{Array.isArray(day.topics) ? day.topics.join(", ") : day.topics || "—"}</td>
                  <td>{day.hours || "—"}</td>
                  <td>{day.focus || "—"}</td>
                  <td className="flex items-center gap-1 h-14">
                    {day.is_mock && <Star size={14} className="text-examai-yellow" />}
                    <span>{day.type || "Study"}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}

      {/* SM-2 Due Today */}
      {dueToday.length > 0 && (
        <div className="bg-examai-black rounded-3xl p-6 text-white">
          <h3 className="text-base font-semibold mb-2">{dueToday.length} concepts due for review today</h3>
          <div className="flex flex-wrap gap-2 mb-4">
            {dueToday.map((c: any, i: number) => (
              <span key={i} className="bg-examai-yellow text-examai-black rounded-full px-3 py-1 text-xs font-medium">{typeof c === "string" ? c : c.concept}</span>
            ))}
          </div>
          <Button>Start Review</Button>
        </div>
      )}
    </div>
  );
}
