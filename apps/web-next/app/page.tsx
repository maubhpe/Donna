"use client";

import { Suspense, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { api, type DonnaUser } from "@/lib/api";
import { queryKeys } from "@/lib/query";
import { AppShell } from "@/lib/shell";

function HomeInner() {
  const router = useRouter();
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

export default function HomePage() {
  return (
    <Suspense fallback={null}>
      <HomeInner />
    </Suspense>
  );
}
