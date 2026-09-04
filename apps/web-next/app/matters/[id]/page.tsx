"use client";

import { Suspense, useEffect, useState } from "react";
import { useParams, useRouter } from "next/navigation";
import { api, type DonnaUser } from "@/lib/api";
import { AppShell } from "@/lib/shell";
import { MatterHome } from "@/lib/matter-home";

function MatterRouteInner() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  const [me, setMe] = useState<DonnaUser | null>(null);
  const matterId = String(params?.id || "");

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
  return (
    <AppShell me={me} />
  );
}

export default function MatterPage() {
  return (
    <Suspense fallback={null}>
      <MatterRouteInner />
    </Suspense>
  );
}
