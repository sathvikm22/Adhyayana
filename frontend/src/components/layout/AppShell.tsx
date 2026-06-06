import { Outlet } from "react-router-dom";
import Sidebar from "./Sidebar";
import Header from "./Header";

export default function AppShell() {
  return (
    <div className="h-screen w-full flex overflow-hidden text-examai-black bg-examai-cream">
      <Sidebar />
      <div className="flex-1 flex flex-col min-w-0 h-screen overflow-hidden">
        <Header />
        <main className="flex-1 min-h-0 overflow-y-auto px-8 pb-8 bg-examai-cream flex flex-col">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
