import { English } from "@/app/lib/site";
import Accuracy from "./Accuracy";

export const metadata = { title: "How accurate is it?", description: "Verification of Varsha on the monsoons 2021 to 2026: reliability, skill by week, failed sowings and the record of every advice." };

export default function Page() {
  return (
    <English>
      <Accuracy />
    </English>
  );
}
