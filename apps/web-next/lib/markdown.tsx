"use client";

import { useEffect, useState, type ComponentPropsWithoutRef } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { cn } from "./cn";

type CodeProps = ComponentPropsWithoutRef<"code"> & { inline?: boolean };

function ShikiCode({ className, children, inline, ...props }: CodeProps) {
  const match = /language-(\w+)/.exec(className || "");
  const lang = match?.[1] || "text";
  const code = String(children ?? "").replace(/\n$/, "");
  const isBlock = !inline && (Boolean(match) || code.includes("\n"));
  const [html, setHtml] = useState<string | null>(null);

  useEffect(() => {
    if (!isBlock) return;
    let cancelled = false;
    void (async () => {
      try {
        const { codeToHtml } = await import("shiki");
        const out = await codeToHtml(code, {
          lang: lang === "text" || lang === "plaintext" ? "plaintext" : lang,
          theme: "github-dark",
        });
        if (!cancelled) setHtml(out);
      } catch {
        if (!cancelled) setHtml(null);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [code, lang, isBlock]);

  if (!isBlock) {
    return (
      <code className={cn("chat-md-inline-code", className)} {...props}>
        {children}
      </code>
    );
  }

  if (html) {
    return <div className="chat-md-code" dangerouslySetInnerHTML={{ __html: html }} />;
  }

  return (
    <pre className="chat-md-pre">
      <code className={className}>{code}</code>
    </pre>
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
