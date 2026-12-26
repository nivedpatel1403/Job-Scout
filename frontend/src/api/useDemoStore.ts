import { useEffect, useState } from "react";
import { subscribeDemoState } from "./client";

export function useDemoRevision(): number {
  const [rev, setRev] = useState(0);
  useEffect(() => {
    return subscribeDemoState(() => setRev((n) => n + 1));
  }, []);
  return rev;
}
