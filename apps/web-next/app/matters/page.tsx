"use client";

import { useEffect } from "react";
import { useRouter } from "next/navigation";

export default function MattersRedirect() {
  const router = useRouter();
  useEffect(() => {
    router.replace("/?pane=matters");
  }, [router]);
  return null;
}
