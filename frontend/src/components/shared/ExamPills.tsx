import { Button } from "@/components/ui/button";
import { useStore } from "@/store/useStore";

const exams = ["NEET", "JEE", "UPSC", "GATE", "CAT", "GRE"] as const;

export default function ExamPills({ showAll = false }: { showAll?: boolean }) {
  const { activeExam, setActiveExam } = useStore();

  const items = showAll ? ["All" as const, ...exams] : exams;

  return (
    <div className="flex gap-2 flex-wrap">
      {items.map((exam) => (
        <Button
          key={exam}
          variant={
            exam === "All"
              ? activeExam === "NEET" ? "pill" : "pill-inactive"
              : activeExam === exam ? "pill" : "pill-inactive"
          }
          size="sm"
          onClick={() => exam !== "All" && setActiveExam(exam)}
        >
          {exam}
        </Button>
      ))}
    </div>
  );
}
