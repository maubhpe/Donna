import type { Pane } from "../panes/types";

export type MatterSurface = "docs" | "assistant" | "review" | "artifacts" | "runs" | "memory";

export type VaultFile = {
  id: string;
  filename: string;
  byte_size?: number;
  mime?: string;
  matter_id?: string;
  matter_title?: string;
};

export type RunRow = {
  id: string;
  title?: string;
  playbook_key?: string | null;
  status?: string;
  created_at?: string;
};

export type ConvoMini = { id: string; title?: string; model_name?: string };

export type OutputRow = {
  id: string;
  filename: string;
  mime?: string;
  byte_size?: number;
  object_key?: string;
  text_body?: string;
};

export type OpenMatter = (id: string, title?: string) => void;

export type GoFn = (pane: Pane, extra?: { matter?: string; q?: string; convo?: string }) => void;

export type DocPinTarget = {
  fileId: string;
  locator?: string;
  quote?: string;
  label?: string;
};

export function formatBytes(n?: number): string {
  if (n == null || Number.isNaN(n)) return "—";
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / (1024 * 1024)).toFixed(1)} MB`;
}
