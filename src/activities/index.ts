import { llm, configured } from "./llm.js";

export async function loadFeedback(feedbacks: string): Promise<string[]> {
  try {
    const arr = JSON.parse(feedbacks);
    if (!Array.isArray(arr)) throw new Error();
    return arr.map(String);
  } catch {
    return feedbacks.split("\n").map((s) => s.trim()).filter(Boolean);
  }
}

export async function scoreSentiment(text: string): Promise<number> {
  if (!configured()) return text.toLowerCase().includes("great") || text.toLowerCase().includes("love") ? 5 : 2;
  const out = await llm(
    `Rate satisfaction 1-5 for this feedback. Reply with a single integer.\nFeedback: ${text}`,
    "You are a CX analyst. Output only a number 1-5."
  );
  const m = out.match(/\d/);
  return m ? parseInt(m[0], 10) : 3;
}

export async function aggregate(scores: number[], scale = 5): Promise<{ predictedCsat: number; count: number; distribution: Record<number, number> }> {
  const dist: Record<number, number> = {};
  for (const s of scores) dist[s] = (dist[s] || 0) + 1;
  const avg = scores.reduce((a, b) => a + b, 0) / (scores.length || 1);
  return { predictedCsat: Math.round((avg / scale) * 100) / 100, count: scores.length, distribution: dist };
}
