"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function SkillsRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/?pane=skills");
  }, [router]);
  return <p className="muted">Opening Skills…</p>;
}
