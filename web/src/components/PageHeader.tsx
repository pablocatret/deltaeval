import type { PropsWithChildren, ReactNode } from "react";

type PageHeaderProps = PropsWithChildren<{
  eyebrow: string;
  title: string;
  detail: string;
  aside?: ReactNode;
}>;

export function PageHeader({ eyebrow, title, detail, aside, children }: PageHeaderProps) {
  return (
    <header className="pageHeader" data-tour="page-header">
      <div>
        <span className="pageHeader__eyebrow">{eyebrow}</span>
        <h2>{title}</h2>
        <p>{detail}</p>
        {children}
      </div>
      {aside ? <div className="pageHeader__aside">{aside}</div> : null}
    </header>
  );
}
