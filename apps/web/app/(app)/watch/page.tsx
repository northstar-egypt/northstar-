import { CaseWorklist } from "@/components/case-list";

export default function WatchPage() {
  return (
    <CaseWorklist
      step="watch"
      title="To watch"
      intro="Players to see in action next. Your match report opens the way to a decision."
      empty="Everyone has been watched. Time to find someone new."
    />
  );
}
