"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function TabularReviewRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/?pane=tabular-review");
  }, [router]);
  return <p className="muted">Opening Tabular Review…</p>;
}
