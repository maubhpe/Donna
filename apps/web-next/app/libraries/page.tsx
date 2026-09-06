"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function LibrariesRedirectPage() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/?pane=libraries");
  }, [router]);
  return <p className="muted">Opening Libraries…</p>;
}
