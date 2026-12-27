import { English } from "@/app/lib/site";
import Feedback from "./Feedback";

export const metadata = { title: "Feedback and contact", description: "Tell Team Utkarsh what works and what does not." };

export default function Page() {
  return (
    <English>
      <Feedback />
    </English>
  );
}
