"use client";

import { Suspense, useEffect } from "react";
import { useParams, useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api, type DonnaUser } from "@/lib/api";
import { queryKeys } from "@/lib/query";
import { AppShell } from "@/lib/shell";

function MatterRouteInner() {
  const params = useParams<{ id: string }>();
  const router = useRouter();
  void params;

  const meQuery = useQuery({
    queryKey: queryKeys.auth.me,
    queryFn: async () => {
      const r = await api<{ user: DonnaUser }>("/auth/me");
      return r.user;
    },
    retry: false,
  });

  useEffect(() => {
    if (meQuery.isError) router.replace("/login");
  }, [meQuery.isError, router]);

  if (!meQuery.data) return null;
  return <AppShell me={meQuery.data} />;
}

export default function MatterPage() {
  return (
    <Suspense fallback={null}>
      <MatterRouteInner />
    </Suspense>
  );
}
