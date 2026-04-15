import { Link } from "react-router-dom";
import { CopyCommand } from "./CopyCommand";

type EmptyStateProps = {
  title: string;
  detail: string;
  command?: string;
  action?: { label: string; to: string };
};

export function EmptyState({ title, detail, command, action }: EmptyStateProps) {
  return (
    <div className="emptyState" role="status">
      <strong>{title}</strong>
      <span>{detail}</span>
      {command ? <CopyCommand command={command} /> : null}
      {action ? <Link to={action.to}>{action.label}</Link> : null}
    </div>
  );
}
