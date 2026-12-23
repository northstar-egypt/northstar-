import type { Metadata } from "next";
// Barlow for reading and its condensed italic for headlines, the lettering of number plates and
// match graphics. Cairo supplies the Arabic, heavy enough to stand beside it. All three come from
// npm packages, so neither a visitor nor a build has to reach Google.
import "@fontsource-variable/cairo";
import "@fontsource/barlow/400.css";
import "@fontsource/barlow/500.css";
import "@fontsource/barlow/600.css";
import "@fontsource/barlow/700.css";
import "@fontsource/barlow-condensed/600.css";
import "@fontsource/barlow-condensed/700-italic.css";
import "@fontsource/barlow-condensed/800-italic.css";
import { AuthProvider } from "@/lib/auth";
import "./globals.css";

export const metadata: Metadata = {
  title: "NorthStar",
  description:
    "A national talent database and intelligence platform for Egyptian sports.",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html lang="en">
      <body className="font-sans">
        <AuthProvider>{children}</AuthProvider>
      </body>
    </html>
  );
}
