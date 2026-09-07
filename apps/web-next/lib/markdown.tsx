"use client";

import { useEffect, useState, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "./cn";

type CodeProps = ComponentPropsWithoutRef<"code"> & { inline?: boolean };

/** Module cache so remount / re-render does not flash plain→highlighted. */
const shikiCache = new Map<string, string>();

function cacheKey(lang: string, code: string): string {
  return `${lang}\0${code}`;
}

function ShikiCode({ className, children, inline, ...props }: CodeProps) {
  const match = /language-(\w+)/.exec(className || "");
  const lang = match?.[1] || "text";
  const code = String(children ?? "").replace(/\n$/, "");
  const isBlock = !inline && (Boolean(match) || code.includes("\n"));
  const key = cacheKey(lang, code);
  const [html, setHtml] = useState<string | null>(() => (isBlock ? shikiCache.get(key) ?? null : null));

  useEffect(() => {
    if (!isBlock) return;
    const hit = shikiCache.get(key);
    if (hit) {
      setHtml(hit);
      return;
    }
    let cancelled = false;
    void (async () => {
      try {
        const { codeToHtml } = await import("shiki");
        const out = await codeToHtml(code, {
          lang: lang === "text" || lang === "plaintext" ? "plaintext" : lang,
          theme: "github-dark",
        });
        shikiCache.set(key, out);
        if (!cancelled) setHtml(out);
      } catch {
        if (!cancelled) setHtml(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [code, lang, isBlock, key]);

  if (!isBlock) {
    return (
      <code className={cn("chat-md-inline-code", className)} {...props}>
        {children}
      </code>
    );
  }

  // Stable outer shell: same class whether pending or highlighted (no layout flash).
  if (html) {
    return <div className="chat-md-code chat-md-code--ready" dangerouslySetInnerHTML={{ __html: html }} />;
  }

  return (
    <div className="chat-md-code chat-md-code--pending">
      <pre className="chat-md-pre">
        <code className={className}>{code}</code>
      </pre>
    </div>
  );
}

/** Lawyer-facing markdown: GFM tables/lists + Shiki for fenced code (MIT stack). */
export function AssistantMarkdown({ content, className }: { content: string; className?: string }) {
  return (
    <div className={cn("chat-md", className)}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm]}
        components={{
          code: ShikiCode,
          table: ({ children }) => (
            <div className="chat-md-table-wrap">
              <table>{children}</table>
            </div>
          ),
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noreferrer noopener">
              {children}
            </a>
          ),
        }}
      >
        {content}
      </ReactMarkdown>
    </div>
  );
}
