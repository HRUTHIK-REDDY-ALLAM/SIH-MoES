import Bulletin from "./Bulletin";

export const metadata = { title: "District bulletins", description: "Agro-weather bulletin for each of the 33 districts of Telangana, mandal by mandal, ready to print or share." };

export default function Page() {
  return <Bulletin />;
}
