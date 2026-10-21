"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function WorkflowsRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/?pane=workflows");
  }, [router]);
  return <p className="muted">Opening Workflows…</p>;
}
