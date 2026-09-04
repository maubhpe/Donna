"use client";

import type { ReactNode } from "react";

export function RailBtn({
  icon,
  label,
  title,
  on,
  onClick,
}: {
  icon?: ReactNode;
  label: string;
  title?: string;
  on: boolean;
  onClick: () => void;
}) {
  return (
    <button
      className={on ? "rail-item on" : "rail-item"}
      type="button"
      title={title}
      onClick={onClick}
    >
      {icon}
      <span>{label}</span>
    </button>
  );
}
