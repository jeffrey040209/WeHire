import { cookies } from "next/headers";
import { redirect } from "next/navigation";
import { Suspense } from "react";

/** The standalone Documents page was removed; uploads now live in each vacancy's Project context. */
async function Moved(): Promise<null> {
  await cookies(); // request-time only, matching the other staff pages
  redirect("/staff/vacancies");
}

export default function DocumentsMoved() {
  return <Suspense fallback={null}><Moved /></Suspense>;
}
