import { useState, useCallback, useMemo } from "react";
import { Upload, Trash2, FileText, Loader2, ZoomIn, ZoomOut } from "lucide-react";
import { Button } from "@/components/ui/button";
import ExamPills from "@/components/shared/ExamPills";
import ProgressBar from "@/components/shared/ProgressBar";
import { useStore } from "@/store/useStore";
import { useDocuments, useUploadDocument, useDeleteDocument } from "@/api/hooks";

const EXAM_BG: Record<string, string> = {
  NEET: "bg-yellow-card",
  JEE: "bg-purple-card",
  UPSC: "bg-blue-card",
  GATE: "bg-green-card",
};

export default function DashboardPage() {
  const { activeExam } = useStore();
  const { data: documents } = useDocuments();
  const upload = useUploadDocument();
  const deleteMut = useDeleteDocument();

  const [dragOver, setDragOver] = useState(false);
  const [form, setForm] = useState({ subject: "", docType: "textbook", year: "", chapter: "" });
  const [selectedFiles, setSelectedFiles] = useState<File[]>([]);
  const [libraryPopupOpen, setLibraryPopupOpen] = useState(false);

  const handleFileSelect = useCallback((files: FileList | null) => {
    if (!files?.length) return;
    const pdfs = Array.from(files).filter((f) => f.name.toLowerCase().endsWith(".pdf"));
    if (!pdfs.length) return;
    setSelectedFiles((prev) => [...prev, ...pdfs]);
  }, []);

  const handleUpload = useCallback(() => {
    if (!selectedFiles.length) return;
    selectedFiles.forEach((file) => {
      const fd = new FormData();
      fd.append("file", file);
      fd.append("exam", activeExam);
      if (form.subject.trim()) fd.append("subject", form.subject.trim());
      fd.append("doc_type", form.docType);
      if (form.year.trim()) fd.append("year", form.year.trim());
      if (form.chapter.trim()) fd.append("chapter", form.chapter.trim());
      upload.mutate(fd);
    });
    setSelectedFiles([]);
  }, [activeExam, form, upload, selectedFiles]);

  const docs = Array.isArray(documents) ? documents : [];

  const examStats = useMemo(() => {
    const m: Record<string, { exam: string; docs: number; chunks: number }> = {};
    const exams = ["NEET", "JEE", "UPSC"];
    exams.forEach((ex) => {
      m[ex] = { exam: ex, docs: 0, chunks: 0 };
    });
    for (const d of docs) {
      const ex = d.exam || "NEET";
      if (!m[ex]) m[ex] = { exam: ex, docs: 0, chunks: 0 };
      m[ex].docs += 1;
      m[ex].chunks += Number(d.chunk_count) || 0;
    }
    return Object.values(m);
  }, [docs]);

  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden gap-6">
      {/* Header */}
      <div className="flex-shrink-0 flex items-center justify-between">
        <h1 className="text-[28px] font-bold text-examai-black">My Documents</h1>
        <ExamPills showAll />
      </div>

      {/* Exam summary cards — real data only */}
      <div className="flex-shrink-0 grid grid-cols-3 gap-4">
        {examStats.map((c) => (
          <div key={c.exam} className={`${EXAM_BG[c.exam] || "bg-yellow-card"} rounded-3xl p-6 relative`}>
            <span className="bg-examai-black text-white rounded-full px-3 py-1 text-xs font-medium">{c.exam}</span>
            <h3 className="text-xl font-bold text-examai-black mt-3">{c.docs} document{c.docs !== 1 ? "s" : ""} uploaded</h3>
            <div className="mt-4 space-y-2">
              <ProgressBar value={c.chunks} max={Math.max(c.chunks, 1)} />
              <div className="flex justify-between text-sm text-examai-muted">
                <span>Indexed</span>
                <span>{c.chunks} chunks</span>
              </div>
            </div>
          </div>
        ))}
      </div>

      {/* Upload Section */}
      <div className="flex-shrink-0 bg-white rounded-3xl p-6">
        <h2 className="text-lg font-semibold text-examai-black mb-4">Upload New Document</h2>
        <div className="grid grid-cols-4 gap-3 mb-4">
          <input placeholder="Subject" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={form.subject} onChange={(e) => setForm(p => ({ ...p, subject: e.target.value }))} />
          <select className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none" value={form.docType} onChange={(e) => setForm(p => ({ ...p, docType: e.target.value }))}>
            <option value="textbook">Textbook</option>
            <option value="notes">Notes</option>
            <option value="pyq">PYQ</option>
          </select>
          <input placeholder="Year" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={form.year} onChange={(e) => setForm(p => ({ ...p, year: e.target.value }))} />
          <input placeholder="Chapter" className="bg-white border border-examai-border rounded-2xl px-4 py-3 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]" value={form.chapter} onChange={(e) => setForm(p => ({ ...p, chapter: e.target.value }))} />
        </div>

        <div
          className={`border-2 border-dashed rounded-2xl p-6 text-center transition-colors cursor-pointer ${dragOver ? "border-examai-orange bg-orange-50" : "border-examai-border bg-examai-cream"}`}
          onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
          onDragLeave={() => setDragOver(false)}
          onDrop={(e) => { e.preventDefault(); setDragOver(false); handleFileSelect(e.dataTransfer.files); }}
          onClick={() => { const inp = document.createElement("input"); inp.type = "file"; inp.accept = ".pdf"; inp.multiple = true; inp.onchange = () => handleFileSelect(inp.files); inp.click(); }}
        >
          <Upload size={36} className="mx-auto text-[#cccccc] mb-2" />
          <p className="text-sm text-examai-muted">Drag PDF here or click to browse</p>
          {selectedFiles.length > 0 && (
            <p className="text-sm text-examai-orange font-medium mt-2">{selectedFiles.length} PDF{selectedFiles.length !== 1 ? "s" : ""} selected — click &quot;Upload Document&quot; below</p>
          )}
        </div>

        <Button
          className="mt-4 w-full"
          disabled={upload.isPending || selectedFiles.length === 0}
          onClick={() => handleUpload()}
        >
          {upload.isPending ? <><Loader2 size={16} className="animate-spin" /> Uploading...</> : selectedFiles.length > 0 ? `Upload Document (${selectedFiles.length})` : "Upload Document"}
        </Button>
      </div>

      {/* Document Library — scrollable only here */}
      <div className="flex-1 min-h-0 flex flex-col bg-white rounded-3xl overflow-hidden">
        <div className="flex-shrink-0 flex items-center justify-between gap-3 p-6 pb-0">
          <div className="flex items-center gap-3">
            <h2 className="text-lg font-semibold text-examai-black">Document Library</h2>
            <span className="bg-examai-black text-white rounded-full px-2.5 py-0.5 text-xs font-medium">{docs.length}</span>
          </div>
          <button
            type="button"
            onClick={() => setLibraryPopupOpen(true)}
            className="p-2 rounded-xl text-examai-muted hover:text-examai-orange hover:bg-examai-cream transition-colors"
            aria-label="Expand document library"
          >
            <ZoomIn size={20} />
          </button>
        </div>

        <div className="flex-1 min-h-0 overflow-y-auto p-6 pt-4">
        {docs.length === 0 ? (
          <div className="text-center py-16">
            <FileText size={48} className="mx-auto text-[#cccccc] mb-3" />
            <p className="text-sm text-examai-muted">No documents yet. Upload your first PDF.</p>
          </div>
        ) : (
          <table className="w-full text-sm text-left">
            <thead>
              <tr className="text-examai-muted text-xs font-medium tracking-wide">
                <th className="pb-3">Document</th>
                <th className="pb-3">Exam</th>
                <th className="pb-3">Subject</th>
                <th className="pb-3">Chunks</th>
                <th className="pb-3">Status</th>
                <th className="pb-3">Action</th>
              </tr>
            </thead>
            <tbody>
              {docs.map((doc: any) => (
                <tr key={doc.id} className="border-b border-examai-border hover:bg-examai-cream h-14">
                  <td className="font-medium text-examai-black">{doc.filename}</td>
                  <td>{doc.exam}</td>
                  <td>{doc.subject}</td>
              <td>{doc.chunk_count ?? doc.chunks ?? "—"}</td>
                  <td>
                    <span className={doc.status === "done" ? "rounded-full px-3 py-1 text-xs font-medium bg-green-card text-green-700" : doc.status === "processing" ? "rounded-full px-3 py-1 text-xs font-medium bg-yellow-card text-yellow-700" : "rounded-full px-3 py-1 text-xs font-medium bg-[#ffe8e8] text-red-700"}>
                      {doc.status === "processing" && <Loader2 size={10} className="inline animate-spin mr-1" />}
                      {doc.status}
                    </span>
                  </td>
                  <td>
                    <button onClick={() => deleteMut.mutate(doc.id)} className="text-examai-muted hover:text-examai-orange transition-colors">
                      <Trash2 size={16} />
                    </button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        </div>
      </div>

      {/* Document Library popup (zoom in) */}
      {libraryPopupOpen && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50"
          onClick={() => setLibraryPopupOpen(false)}
        >
          <div
            className="bg-white rounded-3xl shadow-2xl w-full max-w-4xl max-h-[85vh] flex flex-col overflow-hidden"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex-shrink-0 flex items-center justify-between p-6 border-b border-examai-border">
              <div className="flex items-center gap-3">
                <h2 className="text-lg font-semibold text-examai-black">Document Library</h2>
                <span className="bg-examai-black text-white rounded-full px-2.5 py-0.5 text-xs font-medium">{docs.length}</span>
              </div>
              <button
                type="button"
                onClick={() => setLibraryPopupOpen(false)}
                className="p-2 rounded-xl text-examai-muted hover:text-examai-orange hover:bg-examai-cream transition-colors"
                aria-label="Close expanded view"
              >
                <ZoomOut size={20} />
              </button>
            </div>
            <div className="flex-1 min-h-0 overflow-y-auto p-6">
              {docs.length === 0 ? (
                <div className="text-center py-16">
                  <FileText size={48} className="mx-auto text-[#cccccc] mb-3" />
                  <p className="text-sm text-examai-muted">No documents yet. Upload your first PDF.</p>
                </div>
              ) : (
                <table className="w-full text-sm text-left">
                  <thead>
                    <tr className="text-examai-muted text-xs font-medium tracking-wide">
                      <th className="pb-3">Document</th>
                      <th className="pb-3">Exam</th>
                      <th className="pb-3">Subject</th>
                      <th className="pb-3">Chunks</th>
                      <th className="pb-3">Status</th>
                      <th className="pb-3">Action</th>
                    </tr>
                  </thead>
                  <tbody>
                    {docs.map((doc: any) => (
                      <tr key={doc.id} className="border-b border-examai-border hover:bg-examai-cream h-14">
                        <td className="font-medium text-examai-black">{doc.filename}</td>
                        <td>{doc.exam}</td>
                        <td>{doc.subject}</td>
                        <td>{doc.chunk_count ?? doc.chunks ?? "—"}</td>
                        <td>
                          <span className={doc.status === "done" ? "rounded-full px-3 py-1 text-xs font-medium bg-green-card text-green-700" : doc.status === "processing" ? "rounded-full px-3 py-1 text-xs font-medium bg-yellow-card text-yellow-700" : "rounded-full px-3 py-1 text-xs font-medium bg-[#ffe8e8] text-red-700"}>
                            {doc.status === "processing" && <Loader2 size={10} className="inline animate-spin mr-1" />}
                            {doc.status}
                          </span>
                        </td>
                        <td>
                          <button onClick={() => deleteMut.mutate(doc.id)} className="text-examai-muted hover:text-examai-orange transition-colors">
                            <Trash2 size={16} />
                          </button>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
