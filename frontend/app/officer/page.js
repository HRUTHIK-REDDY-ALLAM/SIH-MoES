import { English } from "@/app/lib/site";
import Console from "./Console";

export const metadata = { title: "Officers", description: "Sign-in for agriculture extension officers: review and send the advice of your mandals.", robots: { index: false } };

export default function Page() {
  return (
    <English>
      <Console />
    </English>
  );
}
