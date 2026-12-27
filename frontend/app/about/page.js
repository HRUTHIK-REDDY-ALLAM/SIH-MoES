import { English } from "@/app/lib/site";
import About from "./About";

export const metadata = { title: "About", description: "How the Varsha monsoon forecast is made, its definitions, data sources, limits and the team behind it." };

export default function Page() {
  return (
    <English>
      <About />
    </English>
  );
}
