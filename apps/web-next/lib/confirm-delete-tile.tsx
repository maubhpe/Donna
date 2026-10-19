"use client";

import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

/** The in-app delete confirmation used by Matters and Libraries. */
export function ConfirmDeleteTile({
  name,
  pending,
  onConfirm,
  onCancel,
}: {
  name: string;
  pending: boolean;
  onConfirm: () => void;
  onCancel: () => void;
}) {
  return (
    <Card className="matter-confirm border-none shadow-soft" role="alertdialog" aria-label="Confirm delete">
      <CardContent className="flex flex-col gap-2 p-0 pt-0">
        <p className="empty-title" style={{ fontSize: "1.05rem" }}>
          Delete {name}?
        </p>
        <p className="muted">This cannot be undone.</p>
        <div className="row matters-toolbar">
          <Button variant="destructive" type="button" disabled={pending} onClick={onConfirm}>
            {pending ? "Deleting…" : "Delete"}
          </Button>
          <Button variant="secondary" type="button" disabled={pending} onClick={onCancel}>
            Cancel
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
