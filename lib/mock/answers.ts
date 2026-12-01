// Copyright (C) 2026 Akash Srikanth
// SPDX-License-Identifier: AGPL-3.0-only
import { getFixture } from "./fixtures";
import type { Answer, RoleAssessment, SourceVersion } from "./types";

function assess(job: SourceVersion, resume?: SourceVersion): RoleAssessment {
  const evidence = getFixture(job.fixture)?.evidence ?? [];
  return {
    jobVersionId: job.id,
    findings: evidence.map(({ resumePage, ...finding }) => ({
      ...finding,
      citations: [
        ...(resume && resumePage ? [{ sourceId: resume.id, page: resumePage }] : []),
        { sourceId: job.id, page: 1 },
      ],
    })),
  };
}

export function getAnswer(question: string, sources: readonly SourceVersion[]): Answer {
  const resume = sources.find(({ kind }) => kind === "resume");
  const jobs = sources.filter(({ kind }) => kind === "job");
  const prompt = question.toLowerCase();

  if (sources.some(({ fixture }) => !fixture)) {
    return {
      kind: "text",
      heading: "Your PDF is ready to preview",
      intro: "Mock answers use the sample PDFs. This conversation includes a local upload, which stays in your browser and is available in Sources for preview.",
    };
  }

  if (/compar|versus|\bvs\b/.test(prompt)) {
    if (jobs.length < 2 || !resume) {
      return {
        kind: "text",
        heading: "Select a resume and two roles",
        intro: "Select at least two ready job descriptions in Sources to see a side-by-side assessment.",
      };
    }
    return {
      kind: "comparison",
      heading: "Compare selected roles",
      intro: "Both roles value accessible React work. They ask for different kinds of ownership, which the sample resume only partly supports.",
      assessments: jobs.map((job) => assess(job, resume)),
    };
  }

  if (/interview|prepar|follow.up/.test(prompt) && resume) {
    return {
      kind: "text",
      heading: "Interview preparation",
      intro: "Build two interview examples around evidence in the sample resume.",
      steps: [
        "Describe a keyboard accessibility issue, the component you changed, and how you validated the fix.",
        "Explain how you added Playwright coverage and clarify which parts of continuous integration you maintained.",
      ],
      citations: [{ sourceId: resume.id, page: 1 }, { sourceId: resume.id, page: 2 }],
    };
  }

  if (/fit|gap|match|strength|evidence/.test(prompt)) {
    const job = jobs.find(({ name }) => prompt.includes(name.toLowerCase())) ?? jobs[0];
    if (!job || !resume) {
      return {
        kind: "text",
        heading: "Select a resume and a job description",
        intro: "Select a ready job description in Sources to map the role requirements to resume evidence.",
      };
    }
    return {
      kind: "fit",
      heading: `Fit for ${job.name}`,
      intro: "Accessible React and TypeScript work is the clearest match. The remaining findings show where the role calls for broader ownership or the resume is silent.",
      assessment: assess(job, resume),
    };
  }

  return {
    kind: "text",
    heading: resume ? "Highlights from the sample resume" : "Highlights from the selected roles",
    intro: resume
      ? "The sample resume describes accessible React components and browser testing. Ask about fit, gaps, or interview preparation to explore specific evidence."
      : "The sample job descriptions describe the team's responsibilities. Select the sample resume in a new chat to assess fit.",
    citations: resume ? [{ sourceId: resume.id, page: 1 }, { sourceId: resume.id, page: 2 }]
      : jobs.map(({ id }) => ({ sourceId: id, page: 1 })),
  };
}
