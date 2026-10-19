"use client";

/**
 * Shared Library checklist (one checkbox per firm Library).
 * Used by the Assistant's Use Library menu and by Review Tables column Library choice.
 */
export type LibraryOption = { key: string; name: string };

export function LibraryChecklist({
  collections,
  selected,
  onToggle,
}: {
  collections: LibraryOption[];
  selected: string[];
  onToggle: (key: string) => void;
}) {
  if (!collections.length) {
    return <p className="la-library-option muted">No Libraries yet</p>;
  }
  return (
    <>
      {collections.map((c) => {
        const checked = selected.includes(c.key);
        return (
          <label key={c.key} className="la-library-option">
            <input type="checkbox" checked={checked} onChange={() => onToggle(c.key)} />
            <span>{c.name || c.key}</span>
          </label>
        );
      })}
    </>
  );
}
