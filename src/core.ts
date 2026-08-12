import { loadFeedback, scoreSentiment, aggregate } from "./activities/index.js";

function normalizeInput(input: string): { feedbacks: string[]; scale: number } {
  let feedbacks: string[] = [];
  let scale = 5;
  try {
    const parsed = JSON.parse(input);
    if (Array.isArray(parsed)) feedbacks = parsed.map(String);
    else {
      feedbacks = parsed.feedbacks ? (Array.isArray(parsed.feedbacks) ? parsed.feedbacks.map(String) : String(parsed.feedbacks).split("\n").map((s: string) => s.trim()).filter(Boolean)) : [];
      scale = Number(parsed.scale) || 5;
    }
  } catch {
    feedbacks = input.split("\n").map((s: string) => s.trim()).filter(Boolean);
  }
  return { feedbacks, scale };
}

function buildDistribution(scores: number[]): Record<number, number> {
  const dist: Record<number, number> = {};
  for (const s of scores) dist[s] = (dist[s] || 0) + 1;
  return dist;
}

function percentile(sorted: number[], p: number): number {
  const idx = Math.ceil((p / 100) * sorted.length) - 1;
  return sorted[Math.max(0, idx)];
}

function computeStats(scores: number[], scale: number): any {
  const sorted = [...scores].sort((a, b) => a - b);
  const avg = scores.reduce((a, b) => a + b, 0) / scores.length;
  const variance = scores.reduce((sum, s) => sum + (s - avg) ** 2, 0) / scores.length;
  const stddev = Math.sqrt(variance);
  const median = sorted.length % 2 === 0
    ? (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2
    : sorted[Math.floor(sorted.length / 2)];
  const normalizedAvg = Math.round((avg / scale) * 100) / 100;
  const npsLike = Math.round(((scores.filter(s => s >= scale * 0.8).length - scores.filter(s => s <= scale * 0.4).length) / scores.length) * 100);
  return {
    avgScore: Math.round(avg * 100) / 100,
    median: Math.round(median * 100) / 100,
    stddev: Math.round(stddev * 100) / 100,
    min: sorted[0],
    max: sorted[sorted.length - 1],
    p25: percentile(sorted, 25),
    p75: percentile(sorted, 75),
    npsLikeScore: npsLike,
    normalizedAvg,
    distribution: buildDistribution(scores),
  };
}

function categorizeCsat(avg: number, scale: number): string {
  const pct = avg / scale;
  if (pct >= 0.8) return "Excellent";
  if (pct >= 0.6) return "Good";
  if (pct >= 0.4) return "Neutral";
  if (pct >= 0.2) return "Poor";
  return "Critical";
}

export async function processItem(input: string, params: any = {}): Promise<any> {
  const { feedbacks, scale } = normalizeInput(input);
  if (feedbacks.length === 0) {
    return { status: "completed", input, error: "No feedback provided", predictedCsat: 0, count: 0 };
  }
  const scores: number[] = [];
  for (const fb of feedbacks) {
    scores.push(await scoreSentiment(fb));
  }
  const agg = aggregate(scores, scale);
  const stats = computeStats(scores, scale);
  const category = categorizeCsat(stats.avgScore, scale);
  const negativeThreshold = scale * 0.4;
  const negatives = feedbacks.filter((_, i) => scores[i] <= negativeThreshold);
  return {
    status: "completed",
    input,
    predictedCsat: stats.normalizedAvg,
    category,
    count: feedbacks.length,
    stats,
    negatives,
    timestamp: new Date().toISOString(),
  };
}