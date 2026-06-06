import { useEffect, useMemo, useRef, useState } from "react";
import { Search } from "lucide-react";
import { useQuery } from "@tanstack/react-query";
import axios from "axios";

type MindNode = { id: string; type: string };
type MindEdge = { from: string; to: string; relation: string };

const palette = {
  center: "bg-blue-600 text-white",
  level1: "bg-examai-orange text-white",
  level2: "bg-examai-cream text-examai-black",
};

export default function MindMapPage() {
  const [topic, setTopic] = useState("");
  const trimmed = topic.trim();
  const containerRef = useRef<HTMLDivElement | null>(null);

  // Node positions in percentage space (0-100)
  const [positions, setPositions] = useState<Record<string, { x: number; y: number }>>({});
  const [draggingId, setDraggingId] = useState<string | null>(null);

  // Attach global mouse handlers for dragging
  useEffect(() => {
    function handleMove(e: MouseEvent) {
      if (!draggingId || !containerRef.current) return;
      const rect = containerRef.current.getBoundingClientRect();
      const x = ((e.clientX - rect.left) / rect.width) * 100;
      const y = ((e.clientY - rect.top) / rect.height) * 100;
      setPositions((prev) => ({
        ...prev,
        [draggingId]: {
          x: Math.min(95, Math.max(5, x)),
          y: Math.min(95, Math.max(5, y)),
        },
      }));
    }
    function handleUp() {
      setDraggingId(null);
    }
    window.addEventListener("mousemove", handleMove);
    window.addEventListener("mouseup", handleUp);
    return () => {
      window.removeEventListener("mousemove", handleMove);
      window.removeEventListener("mouseup", handleUp);
    };
  }, [draggingId]);

  const { data, isFetching, refetch, isError, error } = useQuery({
    queryKey: ["mind-map", trimmed],
    queryFn: async () => {
      const res = await axios.get("/api/mind-map", {
        params: { topic: trimmed, exam: "JEE" },
      });
      return res.data as { nodes: MindNode[]; edges: MindEdge[] };
    },
    enabled: false,
  });

  const nodes = data?.nodes ?? [];
  const edges = data?.edges ?? [];

  const centerId = useMemo(() => trimmed || nodes[0]?.id, [trimmed, nodes]);

  // Initialize positions when nodes change
  useEffect(() => {
    if (!nodes.length) return;
    const nonCenter = nodes.filter((n) => n.id !== centerId);
    const next: Record<string, { x: number; y: number }> = {};
    // Center at 50,50
    if (centerId) {
      next[centerId] = { x: 50, y: 50 };
    }
    nonCenter.forEach((n, idx) => {
      const angle = (idx / Math.max(1, nonCenter.length)) * Math.PI * 2;
      const r = 28; // percentage radius
      const x = 50 + r * Math.cos(angle);
      const y = 50 + r * Math.sin(angle);
      next[n.id] = { x, y };
    });
    setPositions((prev) => ({ ...next, ...prev }));
  }, [nodes, centerId]);

  return (
    <div className="space-y-6 min-h-[calc(100vh-180px)]">
      <div className="flex items-center justify-between gap-4">
        <div>
          <h1 className="text-[28px] font-bold text-examai-black">Mind maps</h1>
          <p className="text-sm text-examai-muted">
            Visual knowledge graphs for any topic.
          </p>
        </div>
        <div className="flex items-center gap-2 bg-white rounded-3xl px-4 py-2 border border-examai-border min-w-[320px]">
          <Search size={16} className="text-examai-muted" />
          <input
            className="flex-1 text-sm bg-transparent outline-none placeholder:text-[#aaaaaa]"
            placeholder="Type a topic (e.g. Ray optics)"
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") {
                if (trimmed) refetch();
              }
            }}
          />
          <button
            onClick={() => trimmed && refetch()}
            className="text-xs font-medium text-examai-orange hover:text-examai-black transition-colors"
          >
            {isFetching ? "Loading..." : "Generate"}
          </button>
        </div>
      </div>

      <div className="bg-white rounded-3xl p-6 h-[calc(100vh-260px)] flex items-center justify-center overflow-hidden">
        {isError ? (
          <p className="text-sm text-red-500">
            {(error as any)?.response?.data?.detail || "Could not load mind map for this topic."}
          </p>
        ) : nodes.length === 0 && !isFetching ? (
          <p className="text-sm text-examai-muted">
            Start by typing a topic above to see its mind map from Neo4j.
          </p>
        ) : (
          <div
            ref={containerRef}
            className="relative w-full h-full max-w-4xl max-h-[560px] mx-auto select-none"
          >
            {/* Center node */}
            {centerId && positions[centerId] && (
              <div
                className="absolute flex items-center justify-center z-20"
                style={{
                  left: `${positions[centerId].x}%`,
                  top: `${positions[centerId].y}%`,
                  transform: "translate(-50%, -50%)",
                }}
              >
                <div
                  className={`px-6 py-4 rounded-full shadow-md max-w-sm text-center ${palette.center}`}
                >
                  <span className="text-sm font-semibold">{centerId}</span>
                </div>
              </div>
            )}

            {/* Link spokes (behind nodes) */}
            <div className="absolute inset-0 pointer-events-none z-0">
              <svg className="w-full h-full max-w-4xl max-h-[560px]">
                {nodes
                  .filter((n) => n.id !== centerId)
                  .map((n) => {
                    const pos = positions[n.id];
                    const c = positions[centerId!];
                    if (!pos || !c) return null;
                    return (
                      <line
                        key={n.id}
                        x1={`${c.x}%`}
                        y1={`${c.y}%`}
                        x2={`${pos.x}%`}
                        y2={`${pos.y}%`}
                        stroke="#E5E5E5"
                        strokeWidth="1"
                      />
                    );
                  })}
              </svg>
            </div>

            {/* Draggable outer nodes */}
            {nodes
              .filter((n) => n.id !== centerId)
              .map((n, idx) => {
                const pos = positions[n.id];
                if (!pos) return null;
                const isPrimary = idx % 2 === 0;
                const colorClass = isPrimary ? palette.level1 : palette.level2;
                return (
                  <div
                    key={n.id}
                    className="absolute flex items-center justify-center cursor-grab active:cursor-grabbing z-10"
                    style={{
                      left: `${pos.x}%`,
                      top: `${pos.y}%`,
                      transform: "translate(-50%, -50%)",
                    }}
                    onMouseDown={() => setDraggingId(n.id)}
                  >
                    <div
                      className={`px-4 py-2 rounded-full shadow-sm text-xs font-medium max-w-[200px] text-center truncate hover:whitespace-normal hover:truncate-none ${colorClass}`}
                    >
                      {n.id}
                    </div>
                  </div>
                );
              })}
          </div>
        )}
      </div>
    </div>
  );
}

