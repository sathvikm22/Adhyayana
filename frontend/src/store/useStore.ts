import { create } from 'zustand';
import { persist } from 'zustand/middleware';

type Exam = "NEET" | "JEE" | "UPSC" | "GATE" | "CAT" | "GRE";

interface AppState {
  activeExam: Exam;
  activeSubject: string | null;
  studentId: string;
  sessionId: string;
  setActiveExam: (exam: Exam) => void;
  setActiveSubject: (subject: string | null) => void;
  setStudentId: (id: string) => void;
}

const generateId = () => crypto.randomUUID();

export const useStore = create<AppState>()(
  persist(
    (set) => ({
      activeExam: "NEET",
      activeSubject: null,
      studentId: generateId(),
      sessionId: generateId(),
      setActiveExam: (exam) => set({ activeExam: exam, sessionId: generateId() }),
      setActiveSubject: (subject) => set({ activeSubject: subject }),
      setStudentId: (id) => set({ studentId: id }),
    }),
    { name: "examai-store", partialize: (state) => ({ studentId: state.studentId, activeExam: state.activeExam }) }
  )
);
