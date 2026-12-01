import { Bricolage_Grotesque, Inter, Lalezar, Vazirmatn } from "next/font/google";

/* The design system's four faces, self-hosted at build time (no request to Google from visitors' browsers).
   Each exposes a CSS variable that tokens.css uses in the family stacks (scripts/build-tokens.mjs). */
const lalezar = Lalezar({ weight: "400", subsets: ["arabic", "latin"], variable: "--nf-lalezar", display: "swap" });
const vazirmatn = Vazirmatn({ weight: ["400", "500", "600", "700", "800"], subsets: ["arabic", "latin"], variable: "--nf-vazirmatn", display: "swap" });
const inter = Inter({ weight: ["400", "500", "600", "700"], subsets: ["latin"], variable: "--nf-inter", display: "swap" });
const bricolage = Bricolage_Grotesque({ weight: ["500", "600", "700", "800"], subsets: ["latin"], variable: "--nf-bricolage", display: "swap" });

export const fontVariables = [lalezar.variable, vazirmatn.variable, inter.variable, bricolage.variable].join(" ");
