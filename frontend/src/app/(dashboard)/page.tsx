import { redirect } from "next/navigation";

/** The home page is the market. */
export default function Home() {
  redirect("/market");
}
