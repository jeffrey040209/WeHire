import type { Metadata } from "next";
import { WelcomeScreen } from "@/components/welcome-screen";

export const metadata: Metadata = { title: "Welcome" };

/** First page: the WeHire brand moment, leading to sign-in or candidate sign-up. */
export default function Home() {
  return <WelcomeScreen />;
}
