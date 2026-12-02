"use client";

import { usePathname, useRouter } from "next/navigation";
import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";

import { useI18n } from "@/i18n/client";

import { api, ApiError, type User } from "./api";

type SessionState = {
  user: User;
  can: (perm: string) => boolean;
  refresh: () => Promise<void>;
  setUser: (u: User) => void;
};

const Ctx = createContext<SessionState | null>(null);

export function useSession(): SessionState {
  const s = useContext(Ctx);
  if (!s) throw new Error("useSession outside SessionProvider");
  return s;
}

/** Loads the signed-in account. Guests go to sign-in; unconfirmed addresses to the confirmation page; an account
 *  without `need` sees a "no access" message. The server enforces all of this again on every request. */
export function SessionProvider({ children, need, loading, denied }: { children: ReactNode; need?: string; loading: ReactNode; denied: ReactNode }) {
  const router = useRouter();
  const pathname = usePathname();
  const { locale } = useI18n();
  const [user, setUser] = useState<User | null>(null);
  const [failed, setFailed] = useState<unknown>(null);

  const load = useCallback(async () => {
    try {
      const me = await api.get<User>("/me");
      if (!me.is_verified) {
        router.replace(`/${locale}/verify-email?email=${encodeURIComponent(me.email)}`);
        return;
      }
      if (me.mfa_pending && need === "admin.access") {
        router.replace(`/${locale}/sign-in/code?next=${encodeURIComponent(pathname)}`);
        return;
      }
      setUser(me);
    } catch (e) {
      if (e instanceof ApiError && (e.status === 401 || e.code === "account_suspended")) {
        router.replace(`/${locale}/sign-in?next=${encodeURIComponent(pathname)}${e.code === "account_suspended" ? "&suspended=1" : ""}`);
      } else setFailed(e);
    }
  }, [router, pathname, locale, need]);

  useEffect(() => {
    void load();
  }, [load]);

  if (failed) throw failed;
  if (!user) return <>{loading}</>;
  const can = (perm: string) => user.permissions.includes(perm);
  if (need && !can(need)) return <>{denied}</>;
  return <Ctx.Provider value={{ user, can, refresh: load, setUser }}>{children}</Ctx.Provider>;
}

/** The account's display name for a role, in the interface language. */
export function roleName(r: { key: string; name_en: string; name_fa: string; is_system: boolean }, locale: "fa" | "en", t: (k: string) => string) {
  if (r.is_system) return t(`role.${r.key}`);
  return locale === "fa" ? r.name_fa || r.name_en : r.name_en || r.name_fa;
}
