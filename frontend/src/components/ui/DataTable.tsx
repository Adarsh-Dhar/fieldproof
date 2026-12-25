import type { ReactNode } from "react";

/** Minimal generic table wrapper with consistent chrome. For bespoke
 *  tables, plain <table> markup inside a Card is still fine. */
export default function DataTable({ head, children }: {
  head: ReactNode[]; children: ReactNode;
}) {
  return (
    <div className="table-scroll">
      <table>
        <thead><tr>{head.map((h, i) => <th key={i}>{h}</th>)}</tr></thead>
        <tbody>{children}</tbody>
      </table>
    </div>
  );
}
