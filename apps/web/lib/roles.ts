/**
 * Each role's light identity: which of the three kits its home wears, how it is greeted, and the
 * words of its job. One product, so the components, colours and layout are shared.
 */

import type { Kit } from "@/components/brand";
import type { UserRole } from "./types";

export interface RoleIdentity {
  /** What the role is called on screen. */
  title: string;
  /** The home's heading, given the user's first name (or null). */
  greeting: (firstName: string | null) => string;
  /** One line under the greeting: what this home is for. */
  tagline: string;
  /** The strip the role's home wears (globals.css, "The three strips"). */
  kit: Kit;
}

export const ROLE_IDENTITY: Record<UserRole, RoleIdentity> = {
  scout: {
    title: "Scout",
    greeting: (name) => (name ? `Good hunting, ${name}` : "Good hunting"),
    tagline: "Who needs watching, checking or a decision, and who is new.",
    kit: "away",
  },
  coach: {
    title: "Coach",
    greeting: (name) => (name ? `Your squad, coach ${name}` : "Your squad"),
    tagline: "What your players are good at, and who needs you.",
    kit: "home",
  },
  federation: {
    title: "Federation",
    greeting: (name) => (name ? `The national picture, ${name}` : "The national picture"),
    tagline: "Talent across the country, and what needs a decision.",
    kit: "third",
  },
  player: {
    title: "Player",
    greeting: (name) => (name ? `Your journey, ${name}` : "Your journey"),
    tagline: "Your progress, your record, and who can see it.",
    kit: "home",
  },
  admin: {
    title: "Admin",
    greeting: () => "Administration",
    tagline: "Accounts and the integrity board.",
    kit: "third",
  },
};
