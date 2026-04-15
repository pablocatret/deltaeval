type LoadingSkeletonProps = {
  rows?: number;
  label?: string;
};

export function LoadingSkeleton({ rows = 4, label = "Loading" }: LoadingSkeletonProps) {
  return (
    <div className="loadingSkeleton" aria-label={label} role="status">
      {Array.from({ length: rows }).map((_, index) => (
        <span key={index} style={{ width: `${92 - index * 9}%` }} />
      ))}
    </div>
  );
}
