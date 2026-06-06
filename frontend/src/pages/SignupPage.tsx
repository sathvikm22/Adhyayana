import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useSignup } from "@/api/hooks";

export default function SignupPage() {
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [exam, setExam] = useState("NEET");
  const [error, setError] = useState("");
  const signup = useSignup();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    if (password.length < 6) {
      setError("Password must be at least 6 characters");
      return;
    }
    signup.mutate(
      { name, email, password, exam },
      {
        onSuccess: () => navigate("/", { replace: true }),
        onError: (err: Error) => setError(err.message),
      }
    );
  };

  return (
    <div className="min-h-screen flex items-center justify-center p-4 bg-examai-outer" style={{ minHeight: "100vh" }}>
      <div
        className="w-full max-w-[420px] rounded-3xl shadow-2xl p-8 text-examai-black"
        style={{ backgroundColor: "#f7f7f5" }}
      >
        <div className="w-12 h-12 bg-examai-orange rounded-xl flex items-center justify-center mb-6">
          <span className="text-white font-bold text-xl">E</span>
        </div>
        <h1 className="text-2xl font-bold text-examai-black mb-1">Create account</h1>
        <p className="text-sm text-examai-muted mb-6">Join ExamAI to upload docs and practice</p>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <Label htmlFor="name" className="text-examai-black">Name</Label>
            <Input
              id="name"
              type="text"
              placeholder="Your name"
              value={name}
              onChange={(e) => setName(e.target.value)}
              className="mt-1.5 bg-white border-examai-border rounded-2xl h-11"
              required
            />
          </div>
          <div>
            <Label htmlFor="email" className="text-examai-black">Email</Label>
            <Input
              id="email"
              type="email"
              placeholder="you@example.com"
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              className="mt-1.5 bg-white border-examai-border rounded-2xl h-11"
              required
            />
          </div>
          <div>
            <Label htmlFor="password" className="text-examai-black">Password</Label>
            <Input
              id="password"
              type="password"
              placeholder="At least 6 characters"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1.5 bg-white border-examai-border rounded-2xl h-11"
              required
              minLength={6}
            />
          </div>
          <div>
            <Label htmlFor="exam" className="text-examai-black">Exam</Label>
            <select
              id="exam"
              value={exam}
              onChange={(e) => setExam(e.target.value)}
              className="mt-1.5 w-full h-11 rounded-2xl border border-examai-border bg-white px-4 text-sm text-examai-black focus:outline-none focus:border-examai-black"
            >
              <option value="NEET">NEET</option>
              <option value="JEE">JEE</option>
              <option value="UPSC">UPSC</option>
              <option value="GATE">GATE</option>
            </select>
          </div>
          {error && (
            <p className="text-sm text-red-600 bg-red-50 rounded-xl px-3 py-2">{error}</p>
          )}
          <Button
            type="submit"
            className="w-full h-11 rounded-2xl bg-examai-orange hover:bg-examai-orange/90 text-white font-medium"
            disabled={signup.isPending}
          >
            {signup.isPending ? "Creating account…" : "Sign up"}
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-examai-muted">
          Already have an account?{" "}
          <Link to="/login" className="font-medium text-examai-orange hover:underline">
            Sign in
          </Link>
        </p>
      </div>
    </div>
  );
}
