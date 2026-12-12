export interface DemoAccountOption {
  id: "requester" | "reviewer" | "admin";
  label: string;
  email: string;
  password: string;
  description: string;
}

const DEMO_ACCOUNTS: readonly DemoAccountOption[] = [
  {
    id: "requester",
    label: "Demo Requester (Priya)",
    email: "priya@example.com",
    password: "UserDemoPassword123!",
    description: "Submit requests and inspect your own workflow runs.",
  },
  {
    id: "reviewer",
    label: "Demo Reviewer (Jordan)",
    email: "reviewer@example.com",
    password: "ReviewerDemoPassword123!",
    description: "Approve, edit, reject, or retry runs waiting for review.",
  },
  {
    id: "admin",
    label: "Demo Admin (Alex)",
    email: "admin@example.com",
    password: "AdminDemoPassword123!",
    description: "Full reviewer powers + high-value credits & global audit log.",
  },
];

export function getDemoAccountOptions(): readonly DemoAccountOption[] {
  return DEMO_ACCOUNTS;
}
