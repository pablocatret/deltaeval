import type { TraceNode } from "../types/api";
import { formatLabel, formatScore } from "../lib/format";

type TraceTreeProps = {
  nodes: TraceNode[];
  selectedId: string | null;
  onSelect: (node: TraceNode) => void;
};

export function TraceTree({ nodes, selectedId, onSelect }: TraceTreeProps) {
  return (
    <div className="traceTree">
      {nodes.map((node) => (
        <TraceBranch key={node.id} node={node} selectedId={selectedId} onSelect={onSelect} depth={0} />
      ))}
    </div>
  );
}

function TraceBranch({
  node,
  selectedId,
  onSelect,
  depth
}: {
  node: TraceNode;
  selectedId: string | null;
  onSelect: (node: TraceNode) => void;
  depth: number;
}) {
  return (
    <div>
      <button
        type="button"
        className={`traceTree__node${selectedId === node.id ? " traceTree__node--selected" : ""}`}
        style={{ paddingLeft: `${depth * 18 + 16}px` }}
        onClick={() => onSelect(node)}
      >
        <span className="traceTree__kind">{formatLabel(node.kind)}</span>
        <strong>{node.name}</strong>
        <span>{node.status}</span>
        <span>{formatScore(node.cost)}</span>
      </button>
      {node.children.map((child) => (
        <TraceBranch key={child.id} node={child} selectedId={selectedId} onSelect={onSelect} depth={depth + 1} />
      ))}
    </div>
  );
}

