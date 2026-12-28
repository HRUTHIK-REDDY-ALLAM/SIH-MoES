import { English } from "@/app/lib/site";
import DataStatus from "./DataStatus";

export const metadata = { title: "Data status and open data", description: "When each source of the Varsha forecast was last updated, and all forecast files for free use." };

export default function Page() {
  return (
    <English>
      <DataStatus />
    </English>
  );
}
