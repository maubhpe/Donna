"use client";

import Link from "next/link";
import { FormEvent, useState } from "react";
import { useRouter } from "next/navigation";
import { Button } from "@/components/ui/button";
import { api } from "./api";

type Mode = "login" | "register";

export function AuthScreen({ mode }: { mode: Mode }) {
  const router = useRouter();
  const [error, setError] = useState("");
  const [pending, setPending] = useState(false);
  const sub = mode === "login" ? "Log in to continue to Donna." : "Register to continue to Donna";
  const path = mode === "login" ? "/auth/login" : "/auth/register";

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");
    setPending(true);
    const fd = new FormData(event.currentTarget);
    try {
      await api(path, {
        method: "POST",
        body: JSON.stringify({
          email: String(fd.get("email") || ""),
          password: String(fd.get("password") || ""),
        }),
      });
      router.replace("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "failed");
    } finally {
      setPending(false);
    }
  }

  return (
    <main className="auth">
      <p className="auth-d">D</p>
      <h1 className="auth-welcome">Welcome</h1>
      <p className="auth-sub">{sub}</p>
      <form className="auth-form" onSubmit={onSubmit}>
        <label className="field">
          Email address*
          <input name="email" type="email" required autoComplete="username" />
        </label>
        <label className="field">
          Password*
          <input name="password" type="password" required autoComplete={mode === "login" ? "current-password" : "new-password"} minLength={8} />
        </label>
        {error ? (
          <p className="danger" role="alert">
            {error}
          </p>
        ) : null}
        <Button className="auth-btn" type="submit" disabled={pending}>
          Continue
        </Button>
      </form>
      {mode === "login" ? (
        <p className="auth-foot">
          No Account yet?{" "}
          <Link href="/register" className="auth-link">
            Register here
          </Link>
        </p>
      ) : null}
    </main>
  );
}
