import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { useLogin } from "@/api/hooks";

export default function LoginPage() {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const login = useLogin();
  const navigate = useNavigate();

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    login.mutate(
      { email, password },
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
        <h1 className="text-2xl font-bold text-examai-black mb-1">Welcome back</h1>
        <p className="text-sm text-examai-muted mb-6">Sign in to your ExamAI account</p>

        <form onSubmit={handleSubmit} className="space-y-4">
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
              placeholder="••••••••"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1.5 bg-white border-examai-border rounded-2xl h-11"
              required
            />
          </div>
          {error && (
            <p className="text-sm text-red-600 bg-red-50 rounded-xl px-3 py-2">{error}</p>
          )}
          <Button
            type="submit"
            className="w-full h-11 rounded-2xl bg-examai-orange hover:bg-examai-orange/90 text-white font-medium"
            disabled={login.isPending}
          >
            {login.isPending ? "Signing in…" : "Sign in"}
          </Button>
        </form>

        <p className="mt-6 text-center text-sm text-examai-muted">
          Don’t have an account?{" "}
          <Link to="/signup" className="font-medium text-examai-orange hover:underline">
            Sign up
          </Link>
        </p>
      </div>
    </div>
  );
}
