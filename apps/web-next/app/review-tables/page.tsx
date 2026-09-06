"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function ReviewTablesRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/?pane=review-tables");
  }, [router]);
  return <p className="muted">Opening Review Tables…</p>;
}
