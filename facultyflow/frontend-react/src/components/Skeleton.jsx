export function Skeleton({ className = "h-4 w-full", rounded = "rounded-lg" }) {
  return <div aria-hidden="true" className={`skeleton-shimmer ${rounded} ${className}`} />;
}

export function CardSkeleton({ lines = 3, className = "" }) {
  return (
    <div className={`editorial-card p-5 space-y-3 ${className}`} aria-hidden="true">
      <div className="flex items-center justify-between gap-3">
        <Skeleton className="h-4 w-1/3" />
        <Skeleton className="h-5 w-16" rounded="rounded-full" />
      </div>
      <div className="space-y-2">
        {Array.from({ length: lines }).map((_, idx) => (
          <Skeleton key={idx} className={`h-3.5 ${idx === lines - 1 ? "w-2/3" : "w-full"}`} />
        ))}
      </div>
    </div>
  );
}

export function TableSkeleton({ rows = 5 }) {
  return (
    <div className="editorial-card p-5 space-y-3" aria-hidden="true">
      <div className="flex items-center justify-between gap-3 pb-2 border-b border-[var(--border)]">
        <Skeleton className="h-4 w-40" />
        <Skeleton className="h-8 w-44" rounded="rounded-full" />
      </div>
      <div className="space-y-2.5">
        {Array.from({ length: rows }).map((_, idx) => (
          <div key={idx} className="grid grid-cols-12 gap-3 items-center">
            <Skeleton className="h-3.5 col-span-3" />
            <Skeleton className="h-3.5 col-span-4" />
            <Skeleton className="h-3.5 col-span-3" />
            <Skeleton className="h-6 col-span-2" rounded="rounded-full" />
          </div>
        ))}
      </div>
    </div>
  );
}

export function PageSkeleton() {
  return (
    <div className="space-y-6 animate-reveal min-w-0" role="status" aria-label="Loading workspace view">
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-2 w-64 max-w-full">
          <Skeleton className="h-7 w-56" />
          <Skeleton className="h-3.5 w-40" />
        </div>
        <div className="flex gap-2">
          <Skeleton className="h-10 w-32" rounded="rounded-full" />
          <Skeleton className="h-10 w-32" rounded="rounded-full" />
        </div>
      </div>
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        {[1, 2, 3, 4].map((i) => (
          <CardSkeleton key={i} lines={2} />
        ))}
      </div>
      <TableSkeleton rows={4} />
      <span className="sr-only">Loading...</span>
    </div>
  );
}
