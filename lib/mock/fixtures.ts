// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import type { SourceKind } from "./types";

type Evidence = {
  criterion: string;
  status: "Matched" | "Partial" | "Not evidenced";
  explanation: string;
  resumePage?: number;
};

interface Fixture {
  key: string;
  name: string;
  kind: SourceKind;
  detail: string;
  pages: readonly (readonly string[])[];
  evidence?: readonly Evidence[];
}

export const fixtures: readonly Fixture[] = [
  {
    key: "maya-chen-resume",
    name: "Maya Chen – Resume",
    kind: "resume",
    detail: "Resume, sample PDF",
    pages: [
      [
        "Design system components",
        "Built accessible React and TypeScript components at Northwind Studio.",
        "Documented component variants and audited keyboard interactions.",
        "Collaborated with designers to replace duplicate interfaces.",
      ],
      [
        "Delivery and testing",
        "Added Playwright coverage for checkout and account navigation.",
        "Helped maintain pull request checks in GitHub Actions.",
        "Coordinated releases with engineering leads.",
      ],
    ],
  },
  {
    key: "frontend-engineer",
    name: "Frontend Engineer",
    kind: "job",
    detail: "Harbor Labs, sample PDF",
    pages: [[
      "What you'll do",
      "Build accessible product interfaces with React and TypeScript.",
      "Own continuous integration pipelines for browser test suites.",
      "Lead on-call incident response and write incident reviews.",
    ]],
    evidence: [
      {
        criterion: "Accessible React interfaces",
        status: "Matched",
        explanation: "The resume shows React and TypeScript component work and keyboard accessibility audits.",
        resumePage: 1,
      },
      {
        criterion: "Own browser test pipelines",
        status: "Partial",
        explanation: "The resume shows Playwright coverage and help with GitHub Actions. It does not show ownership of the full pipeline.",
        resumePage: 2,
      },
      {
        criterion: "Lead incident response",
        status: "Not evidenced",
        explanation: "The job asks for on-call leadership and incident reviews. Those responsibilities are not described in the sample resume.",
      },
    ],
  },
  {
    key: "design-systems-engineer",
    name: "Design Systems Engineer",
    kind: "job",
    detail: "Juniper Works, sample PDF",
    pages: [[
      "What you'll do",
      "Maintain accessible React components and component documentation.",
      "Govern design tokens across multiple product teams.",
      "Report design system adoption using telemetry.",
    ]],
    evidence: [
      {
        criterion: "Build and document components",
        status: "Matched",
        explanation: "The resume describes accessible React components and documentation of component variants.",
        resumePage: 1,
      },
      {
        criterion: "Govern shared design tokens",
        status: "Partial",
        explanation: "The resume shows collaboration on a shared interface library. Governance of design tokens across teams is not described.",
        resumePage: 1,
      },
      {
        criterion: "Measure adoption with telemetry",
        status: "Not evidenced",
        explanation: "The job asks for adoption reporting. The sample resume does not mention adoption metrics or instrumentation.",
      },
    ],
  },
];

export function getFixture(key?: string) {
  return fixtures.find((fixture) => fixture.key === key);
}
