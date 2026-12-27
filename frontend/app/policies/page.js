import { English } from "@/app/lib/site";
import Policies from "./Policies";

export const metadata = { title: "Website policies", description: "Privacy, terms of use, copyright and accessibility of the Varsha website." };

export default function Page() {
  return (
    <English>
      <Policies />
    </English>
  );
}
