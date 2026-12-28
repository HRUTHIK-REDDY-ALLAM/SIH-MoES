import Link from "next/link";
import { Band, PageTitle } from "./components/Basics";

export const metadata = { title: "Page not found" };

export default function NotFound() {
  return (
    <>
      <PageTitle title="Page not found" text="There is no page at this address. It may have moved." />
      <Band>
        <div className="row">
          <Link href="/" className="button solid">
            Home
          </Link>
          <Link href="/farmer/" className="button">
            My village
          </Link>
          <Link href="/sitemap/" className="button">
            Sitemap
          </Link>
        </div>
      </Band>
    </>
  );
}
