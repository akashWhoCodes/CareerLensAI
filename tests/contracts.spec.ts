import { expect, test } from "@playwright/test";
import { MockWorkspace } from "@/lib/mock/workspace";

test("each turn snapshots its selected sources and requires the active ready resume", async () => {
  const mock = new MockWorkspace();
  try {
    const loaded = await mock.loadSamples();
    const resume = loaded.find(({ kind }) => kind === "resume");
    const jobs = loaded.filter(({ kind }) => kind === "job");
    expect(resume).toBeDefined();
    expect(jobs).toHaveLength(2);

    const chat = mock.createConversation();
    const missingResume = await mock.sendTurn(chat.id, {
      question: "What experience should I highlight?",
      resumeSourceVersionId: "missing-resume",
      jobDescriptionSourceVersionIds: [],
    }, false);
    expect(missingResume).toHaveProperty("error");

    const resumeOnly = await mock.sendTurn(chat.id, {
      question: "What experience should I highlight?",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: [],
    }, false);
    expect(resumeOnly.value?.turns[0]?.sourceVersionIds).toEqual([resume!.id]);

    const frontendTurn = await mock.sendTurn(chat.id, {
      question: "Assess my fit",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: [jobs[0]!.id],
    }, false);

    const designTurn = await mock.sendTurn(chat.id, {
      question: "Assess my fit",
      resumeSourceVersionId: resume!.id,
      jobDescriptionSourceVersionIds: [jobs[1]!.id],
    }, false);

    const turns = designTurn.value?.turns;
    expect(frontendTurn.value?.turns[1]?.sourceVersionIds).toEqual([resume!.id, jobs[0]!.id]);
    expect(turns).toHaveLength(3);
    expect(turns?.map(({ sourceVersionIds }) => sourceVersionIds)).toEqual([
      [resume!.id],
      [resume!.id, jobs[0]!.id],
      [resume!.id, jobs[1]!.id],
    ]);
    expect(turns?.[1]?.answer.kind === "fit" && turns[1].answer.assessment.jobVersionId).toBe(jobs[0]!.id);
    expect(turns?.[2]?.answer.kind === "fit" && turns[2].answer.assessment.jobVersionId).toBe(jobs[1]!.id);

    const replacement = await mock.addFile({
      kind: "resume",
      file: new File(["%PDF-1.7 synthetic replacement"], "Replacement.pdf", { type: "application/pdf" }),
      replaceActiveResume: true,
    });
    expect(replacement.value).toBeDefined();
    await mock.processSource(replacement.value!.id);
    const afterReplacement = await mock.sendTurn(chat.id, {
      question: "What should I emphasize next?",
      resumeSourceVersionId: replacement.value!.id,
      jobDescriptionSourceVersionIds: [jobs[1]!.id],
    }, false);
    expect(afterReplacement.value?.turns.map(({ sourceVersionIds }) => sourceVersionIds)).toEqual([
      [resume!.id],
      [resume!.id, jobs[0]!.id],
      [resume!.id, jobs[1]!.id],
      [replacement.value!.id, jobs[1]!.id],
    ]);
    const priorFit = afterReplacement.value!.turns[1]!.answer;
    expect(priorFit.kind).toBe("fit");
    if (priorFit.kind === "fit") {
      expect(priorFit.assessment.findings[0]?.citations.some(({ sourceId }) => sourceId === resume!.id)).toBe(true);
    }

    await mock.removeSource(replacement.value!.id);
    const missingActiveResume = await mock.sendTurn(chat.id, {
      question: "Continue without an active resume",
      resumeSourceVersionId: replacement.value!.id,
      jobDescriptionSourceVersionIds: [],
    }, false);
    expect(missingActiveResume).toHaveProperty("error");
  } finally {
    mock.dispose();
  }
});
