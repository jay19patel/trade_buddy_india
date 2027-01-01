import { redirect } from "next/navigation";

/** The app opens on the trade plan: what waits for the owner. */
export default function Home() {
  redirect("/plan");
}
