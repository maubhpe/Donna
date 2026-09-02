"use client";

import { Suspense, useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { api, type DonnaUser } from "@/lib/api";
import { AppShell } from "@/lib/shell";

function HomeInner() {
  const router = useRouter();
  const [me, setMe] = useState<DonnaUser | null>(null);

  useEffect(() => {
    let cancelled = false;
    api<{ user: DonnaUser }>("/auth/me")
      .then((r) => {
        if (!cancelled) setMe(r.user);
      })
      .catch(() => {
        if (!cancelled) router.replace("/login");
      });
    return () => {
      cancelled = true;
    };
  }, [router]);

  if (!me) return null;
  return <AppShell me={me} />;
}

export default function HomePage() {
  return (
    <Suspense fallback={null}>
      <HomeInner />
    </Suspense>
  );
}