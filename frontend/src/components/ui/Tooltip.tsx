import type { ReactNode } from "react";

/** Lightweight tooltip via the title attribute + consistent styling.
 *  Wrap any element; renders a span so it works inline. */
export default function Tooltip({ content, children }: {
  content: string; children: ReactNode;
}) {
  return <span className="ui-tooltip" title={content}>{children}</span>;
}
