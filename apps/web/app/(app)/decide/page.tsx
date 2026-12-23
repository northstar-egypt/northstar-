import { CaseWorklist } from "@/components/case-list";

export default function DecidePage() {
  return (
    <CaseWorklist
      step="decide"
      title="To decide"
      intro="Players who are watched and checked. Sign, keep watching or drop, in their file."
      empty="Nobody is waiting for a decision."
    />
  );
}
