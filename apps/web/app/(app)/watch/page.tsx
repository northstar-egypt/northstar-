import { CaseWorklist } from "@/components/case-list";

export default function WatchPage() {
  return (
    <CaseWorklist
      step="watch"
      title="To watch"
      intro="Players who need a match report before anyone can judge them."
      empty="Nobody is waiting to be watched."
    />
  );
}
