/**
 * React keys for the composer chip menus (Prompts, Playbook, Workflow).
 *
 * Each menu is remounted after a pick (its counter goes up) so it shows its placeholder
 * again. The three menus are siblings in one row, so their keys must never be equal:
 * bare counters ("0", "1", …) collide whenever two counters match, and React then keeps
 * stale copies of a menu next to the new one — the "ghost chips" (LA-CHIP-GHOSTS, 0.5.7).
 * Prefixing each key with its menu name keeps them unique.
 */
export type ChipMenu = "prompts" | "playbook" | "workflow";

export function chipMenuKey(menu: ChipMenu, n: number): string {
  return `${menu}-menu-${n}`;
}
