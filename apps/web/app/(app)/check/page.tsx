import { CaseWorklist } from "@/components/case-list";

export default function CheckPage() {
  return (
    <CaseWorklist
      step="check"
      title="To check"
      intro="Players you have watched, with a question about their record still open."
      empty="Every question is answered."
    />
  );
}
