import { English } from "@/app/lib/site";
import Season from "./Season";

export const metadata = { title: "Past seasons, replayed", description: "Every Varsha forecast of the monsoons 2021 to 2026 next to what really happened, map by map." };

export default function Page() {
  return (
    <English>
      <Season />
    </English>
  );
}
