export function CommunitySkeleton({ count = 4 }: { count?: number }) {
  return (
    <div aria-busy="true" aria-label="Loading posts">
      {Array.from({ length: count }, (_, index) => <div key={index} className="feed-loading" />)}
    </div>
  );
}
