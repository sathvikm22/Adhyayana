import { FileText, TrendingDown, TrendingUp, CalendarCheck, BarChart3 } from "lucide-react";
import { useAnalytics, useMastery, useReviewQueue } from "@/api/hooks";
import { BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell } from "recharts";

// Bar color by accuracy: red < 50%, amber 50–75%, green > 75%
function getBarColor(accuracy: number) {
  if (accuracy < 50) return "#ef4444";   // red
  if (accuracy < 75) return "#f59e0b";   // amber
  return "#22c55e";                      // green
}

const CustomTooltip = ({ active, payload }: { active?: boolean; payload?: Array<{ payload: { chapter: string; accuracy: number } }> }) => {
  if (!active || !payload?.length) return null;
  const { chapter, accuracy } = payload[0].payload;
  return (
    <div className="bg-examai-black text-white rounded-xl px-3 py-2 shadow-lg text-sm font-medium">
      {chapter}: <span className="text-examai-yellow">{Math.round(accuracy)}%</span>
    </div>
  );
};

export default function AnalyticsPage() {
  const { data: analytics } = useAnalytics();
  const { data: mastery } = useMastery();
  const { data: reviewQueue } = useReviewQueue();

  const byChapter = analytics?.by_chapter ?? {};
  const chapterData = Object.entries(byChapter).map(([chapter, accuracy]) => ({
    chapter,
    accuracy: typeof accuracy === "number" ? Math.round(accuracy * 100) : 0,
  }));
  const masteryMap = mastery?.mastery ?? {};
  const weakTopics = analytics?.weak_topics || [];
  const strongTopics = analytics?.strong_topics || [];
  const dueTodayList = reviewQueue?.due_today || [];

  const isEmpty = !analytics;

  return (
    <div className="space-y-6 min-h-[calc(100vh-180px)]">
      <h1 className="text-[28px] font-bold text-examai-black">My Performance</h1>

      {isEmpty ? (
        <div className="text-center py-20">
          <FileText size={48} className="mx-auto text-[#cccccc] mb-3" />
          <p className="text-sm text-examai-muted">Answer questions to build your profile</p>
        </div>
      ) : (
        <div className="grid grid-cols-2 gap-6 min-h-[440px]">
          {/* Chapter Performance */}
          <div className="bg-white rounded-3xl p-6 h-full shadow-sm border border-examai-border/60 flex flex-col">
            <div className="flex items-center gap-2 mb-4">
              <div className="w-9 h-9 rounded-xl bg-examai-orange/15 flex items-center justify-center">
                <BarChart3 className="w-4 h-4 text-examai-orange" />
              </div>
              <h3 className="text-lg font-semibold text-examai-black">Chapter Performance</h3>
            </div>
            <div className="flex-1 min-h-[320px]">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={chapterData} layout="vertical" margin={{ top: 4, right: 16, left: 4, bottom: 4 }}>
                  <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11, fill: "#737373" }} tickFormatter={(v) => `${v}%`} />
                  <YAxis type="category" dataKey="chapter" tick={{ fontSize: 12, fill: "#262626" }} width={120} tickLine={false} />
                  <Tooltip content={<CustomTooltip />} cursor={{ fill: "rgba(0,0,0,0.04)" }} />
                  <Bar dataKey="accuracy" radius={[0, 8, 8, 0]} barSize={20} maxBarSize={28}>
                    {chapterData.map((entry, index) => (
                      <Cell key={index} fill={getBarColor(entry.accuracy)} />
                    ))}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          </div>

          {/* Focus Areas */}
          <div className="bg-white rounded-3xl p-6 h-full shadow-sm border border-examai-border/60 flex flex-col">
            <h3 className="text-lg font-semibold text-examai-black mb-5">Focus Areas</h3>
            <div className="flex-1 flex flex-col gap-5">
              {/* Weak */}
              <div className="flex-1 min-h-0 rounded-2xl bg-gradient-to-br from-red-50 to-rose-50/80 border border-red-100 p-4">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-8 h-8 rounded-lg bg-red-500/15 flex items-center justify-center">
                    <TrendingDown className="w-4 h-4 text-red-600" />
                  </div>
                  <span className="text-xs font-semibold uppercase tracking-wider text-red-700/90">Need practice</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {weakTopics.length > 0 ? weakTopics.map((t: string, i: number) => (
                    <span key={i} className="inline-flex items-center rounded-full bg-white/90 text-red-700 px-3 py-1.5 text-sm font-medium shadow-sm border border-red-100">
                      {t}
                    </span>
                  )) : (
                    <span className="text-sm text-red-600/70 italic">None yet — keep practicing to see weak spots</span>
                  )}
                </div>
              </div>

              {/* Strong */}
              <div className="flex-1 min-h-0 rounded-2xl bg-gradient-to-br from-emerald-50 to-green-50/80 border border-emerald-100 p-4">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-8 h-8 rounded-lg bg-emerald-500/15 flex items-center justify-center">
                    <TrendingUp className="w-4 h-4 text-emerald-600" />
                  </div>
                  <span className="text-xs font-semibold uppercase tracking-wider text-emerald-700/90">Strong</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {strongTopics.length > 0 ? strongTopics.map((t: string, i: number) => (
                    <span key={i} className="inline-flex items-center rounded-full bg-white/90 text-emerald-800 px-3 py-1.5 text-sm font-medium shadow-sm border border-emerald-100">
                      {t}
                    </span>
                  )) : (
                    <span className="text-sm text-emerald-600/70 italic">None yet</span>
                  )}
                </div>
              </div>

              {/* Due today */}
              <div className="rounded-2xl bg-gradient-to-br from-amber-50 to-yellow-50/80 border border-amber-100 p-4">
                <div className="flex items-center gap-2 mb-3">
                  <div className="w-8 h-8 rounded-lg bg-amber-500/15 flex items-center justify-center">
                    <CalendarCheck className="w-4 h-4 text-amber-600" />
                  </div>
                  <span className="text-xs font-semibold uppercase tracking-wider text-amber-700/90">Due today</span>
                </div>
                <div className="flex flex-wrap gap-2">
                  {dueTodayList.length > 0 ? dueTodayList.map((t: any, i: number) => (
                    <span key={i} className="inline-flex items-center rounded-full bg-white/90 text-amber-800 px-3 py-1.5 text-sm font-medium shadow-sm border border-amber-100">
                      {typeof t === "string" ? t : t.concept}
                    </span>
                  )) : (
                    <span className="text-sm text-amber-600/70 italic">None</span>
                  )}
                </div>
              </div>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}


