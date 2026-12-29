import type { ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { useCitizen } from "../utils/useCitizen";

/** Shows a page only to a citizen who proved their phone number; anyone else logs in first and then comes back. */
export function RequireCitizen({ children }: { children: ReactNode }) {
  const at = useLocation();
  return useCitizen() ? children : <Navigate to={`/login?next=${encodeURIComponent(at.pathname)}`} state={at.state} replace />;
}
