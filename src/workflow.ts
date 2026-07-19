import { llm, configured } from "./llm.js";
import { loadFeedback, scoreSentiment, aggregate } from "./activities/index.js";

export async function run(args: any): Promise<any> {
  const feedbacks = await loadFeedback(args.feedbacks);
  const scale = Number(args.scale) || 5;
  const scores = [];
  for (const f of feedbacks) scores.push(await scoreSentiment(f));
  const result = await aggregate(scores, scale);
  return { configured: configured(), feedbackCount: feedbacks.length, ...result };
}
