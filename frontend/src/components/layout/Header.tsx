import { Search } from "lucide-react";
import { useAuthStore } from "@/store/authStore";

export default function Header() {
  const user = useAuthStore((s) => s.user);
  const initial = user?.name?.[0] ?? user?.email?.[0] ?? "S";

  return (
    <header className="flex items-center justify-between px-8 py-4">
      {/* Left */}
      <div className="text-lg font-bold text-examai-orange">
        Adhyayana
      </div>

      {/* Search */}
      <div className="flex-1 max-w-md mx-8">
        <div className="relative">
          <input
            type="text"
            placeholder="Search documents, topics..."
            className="w-full bg-white border border-examai-border rounded-full pl-5 pr-12 py-2.5 text-sm focus:border-examai-black outline-none placeholder:text-[#aaaaaa]"
          />
          <button className="absolute right-1.5 top-1/2 -translate-y-1/2 bg-examai-orange rounded-full p-2 text-white hover:bg-[#e04a2a] transition-colors">
            <Search size={14} />
          </button>
        </div>
      </div>

      {/* Right */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-3">
          <div className="w-9 h-9 rounded-full bg-examai-yellow flex items-center justify-center text-examai-black font-bold text-sm uppercase">
            {initial}
          </div>
          <div className="hidden sm:block">
            <p className="text-sm font-semibold text-examai-black leading-tight">
              {user?.name ?? "Student"}
            </p>
            <p className="text-xs text-examai-muted truncate max-w-[140px]">{user?.email}</p>
          </div>
        </div>
      </div>
    </header>
  );
}
