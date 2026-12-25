// Deterministic node-link view of the evidence trace graph. Nodes are
// grouped into columns by kind and stacked vertically — predictable and
// testable, unlike a force-directed layout.
import { useMemo } from "react";
import type { TraceData } from "../api/client";
import { KIND_LABELS, NODE_KINDS, nodeIndex }
  from "../api/traceUtils";

const COL_W = 190;
const ROW_H = 30;
const NODE_W = 176;
const NODE_H = 24;
const PAD_X = 20;
const PAD_Y = 30;

interface Placed {
  id: string;
  kind: string;
  label: string;
  x: number;
  y: number;
  ghost?: boolean;
}

export default function TraceGraph({ trace, selectedId, setSelectedId }: {
  trace: TraceData;
  selectedId: string;
  setSelectedId: (id: string) => void;
}) {
  const { placed, edges, width, height } = useMemo(() => {
    const idx = nodeIndex(trace);
    // Column order follows the canonical kind order, then any extras.
    const kinds = [...new Set(trace.nodes.map((n) => n.kind))]
      .sort((a, b) => {
        const ia = NODE_KINDS.indexOf(a as any);
        const ib = NODE_KINDS.indexOf(b as any);
        return (ia < 0 ? 99 : ia) - (ib < 0 ? 99 : ib) || a.localeCompare(b);
      });
    const colOf = new Map(kinds.map((k, i) => [k, i]));
    const rows = new Map<string, number>();
    const nodes: Placed[] = trace.nodes.map((n) => {
      const col = colOf.get(n.kind) ?? kinds.length - 1;
      const row = rows.get(n.kind) ?? 0;
      rows.set(n.kind, row + 1);
      return {
        id: n.id, kind: n.kind,
        label: n.label || n.id,
        x: PAD_X + col * COL_W,
        y: PAD_Y + row * ROW_H,
      };
    });
    const pos = new Map(nodes.map((n) => [n.id, n]));

    // Ghost nodes for dangling references, in a final column.
    const ghostCol = kinds.length;
    let ghostRow = 0;
    const ghosts = new Map<string, Placed>();
    for (const d of trace.dangling ?? []) {
      const gid = `dangling:${d.from}->${d.ref}`;
      if (ghosts.has(gid)) continue;
      ghosts.set(gid, {
        id: gid, kind: "dangling", label: d.ref,
        x: PAD_X + ghostCol * COL_W,
        y: PAD_Y + ghostRow++ * ROW_H,
        ghost: true,
      });
    }
    for (const g of ghosts.values()) {
      nodes.push(g);
      pos.set(g.id, g);
    }

    const edges: { x1: number; y1: number; x2: number; y2: number;
                   rel: string; missing: boolean }[] = [];
    const maxRow = Math.max(0, ...rows.values());
    const ghostRows = ghosts.size;
    for (const l of trace.links ?? []) {
      const a = pos.get(l.from);
      const b = pos.get(l.to);
      if (!a || !b) continue;
      edges.push({
        x1: a.x + NODE_W, y1: a.y + NODE_H / 2,
        x2: b.x, y2: b.y + NODE_H / 2,
        rel: l.rel, missing: !!l.missing,
      });
    }
    for (const d of trace.dangling ?? []) {
      const a = pos.get(d.from);
      const g = ghosts.get(`dangling:${d.from}->${d.ref}`);
      if (!a || !g) continue;
      edges.push({
        x1: a.x + NODE_W, y1: a.y + NODE_H / 2,
        x2: g.x, y2: g.y + NODE_H / 2,
        rel: d.rel, missing: true,
      });
    }
    const width = PAD_X * 2 + (kinds.length + (ghosts.size ? 1 : 0)) * COL_W;
    const height = PAD_Y * 2 +
      Math.max(maxRow, ghostRows) * ROW_H + NODE_H;
    return { placed: nodes, edges, width, height };
  }, [trace]);

  const hasGhosts = placed.some((n) => n.ghost);

  return (
    <div className="card trace-graph">
      <div className="trace-graph-scroll">
      <svg width={width} height={height}
           style={{ display: "block", minWidth: "100%" }}
           role="img" aria-label="Evidence traceability graph">
        {edges.map((e, i) => (
          <line key={i}
                x1={e.x1} y1={e.y1} x2={e.x2} y2={e.y2}
                className={e.missing ? "trace-edge missing" : "trace-edge"}
                strokeDasharray={e.missing ? "4 3" : undefined} />
        ))}
        {placed.map((n) => {
          const selected = n.id === selectedId;
          return (
            <g key={n.id}
               className={`trace-node${selected ? " active" : ""}${n.ghost ? " ghost" : ""}`}
               onClick={() => !n.ghost && setSelectedId(n.id)}
               onKeyDown={(event) => {
                 if (!n.ghost && (event.key === "Enter" || event.key === " ")) {
                   event.preventDefault();
                   setSelectedId(n.id);
                 }
               }}
               role={n.ghost ? undefined : "button"}
               tabIndex={n.ghost ? undefined : 0}
               aria-label={n.ghost ? undefined : `${n.kind}: ${n.label}`}
               style={{ cursor: n.ghost ? "default" : "pointer" }}>
              <rect x={n.x} y={n.y} width={NODE_W} height={NODE_H}
                    rx={4}
                    className={n.ghost ? "trace-node-rect ghost"
                                        : "trace-node-rect"} />
              <text x={n.x + 6} y={n.y + NODE_H / 2 + 4}
                    className="trace-node-label">
                {n.label.length > 26 ? `${n.label.slice(0, 25)}…` : n.label}
              </text>
              <text x={n.x + NODE_W - 6} y={n.y + NODE_H / 2 + 4}
                    textAnchor="end" className="trace-node-kind">
                {n.ghost ? "unresolved" : (KIND_LABELS[n.kind] ?? n.kind)}
              </text>
            </g>
          );
        })}
      </svg>
      </div>
      {hasGhosts && (
        <p className="hint">Dashed links lead to unresolved references —
          citations pointing at records not present in this audit
          snapshot.</p>
      )}
    </div>
  );
}
