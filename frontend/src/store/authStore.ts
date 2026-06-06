import { create } from "zustand";
import { persist } from "zustand/middleware";

export interface AuthUser {
  studentId: string;
  email: string;
  name: string | null;
  exam: string | null;
}

interface AuthState {
  token: string | null;
  user: AuthUser | null;
  setAuth: (token: string, user: AuthUser) => void;
  logout: () => void;
  isLoggedIn: () => boolean;
}

export const useAuthStore = create<AuthState>()(
  persist(
    (set, get) => ({
      token: null,
      user: null,
      setAuth: (token, user) => set({ token, user }),
      logout: () => set({ token: null, user: null }),
      isLoggedIn: () => !!get().token,
    }),
    { name: "examai-auth", partialize: (s) => ({ token: s.token, user: s.user }) }
  )
);
