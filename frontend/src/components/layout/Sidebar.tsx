import { useLocation, Link, useNavigate } from "react-router-dom";
import { LayoutDashboard, MessageCircle, Brain, Calendar, BarChart2, GitBranch, LogOut, BookOpen } from "lucide-react";
import { cn } from "@/lib/utils";
import { useAuthStore } from "@/store/authStore";

const navItems = [
  { icon: LayoutDashboard, path: "/", label: "Upload" },
  { icon: MessageCircle, path: "/tutor", label: "Tutor" },
  { icon: GitBranch, path: "/mind-map", label: "Mind maps" },
  { icon: Brain, path: "/quiz", label: "Quiz" },
  { icon: BarChart2, path: "/analytics", label: "Analytics" },
];

export default function Sidebar() {
  const { pathname } = useLocation();
  const navigate = useNavigate();
  const logout = useAuthStore((s) => s.logout);

  const handleLogout = () => {
    logout();
    navigate("/login", { replace: true });
  };

  return (
    <aside className="w-[72px] bg-examai-black flex flex-col items-center py-6 shrink-0">
      {/* Logo */}
      <div className="w-10 h-10 bg-examai-orange rounded-xl flex items-center justify-center mb-8 text-white">
        <BookOpen size={22} />
      </div>

      {/* Nav */}
      <nav className="flex-1 flex flex-col items-center gap-2">
        {navItems.map(({ icon: Icon, path }) => {
          const active = path === "/" ? pathname === "/" : pathname.startsWith(path);
          return (
            <Link
              key={path}
              to={path}
              className={cn(
                "w-11 h-11 flex items-center justify-center rounded-2xl transition-colors",
                active ? "bg-examai-yellow text-examai-black" : "text-[#666666] hover:text-white"
              )}
            >
              <Icon size={20} />
            </Link>
          );
        })}
      </nav>

      {/* Bottom */}
      <div className="flex flex-col items-center gap-2">
        <button onClick={handleLogout} className="w-11 h-11 flex items-center justify-center rounded-2xl text-[#666666] hover:text-white transition-colors" aria-label="Log out">
          <LogOut size={20} />
        </button>
      </div>
    </aside>
  );
}
