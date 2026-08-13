const POSITIVE_WORDS: Record<string, number> = {
  "excellent": 5, "amazing": 5, "outstanding": 5, "perfect": 5, "fantastic": 5,
  "great": 4, "good": 3.5, "nice": 3, "fine": 3, "satisfied": 3.5,
  "helpful": 3.5, "love": 4.5, "loved": 4.5, "happy": 4, "pleased": 4,
  "awesome": 4.5, "wonderful": 4.5, "impressed": 4, "recommend": 4,
  "fast": 3, "quick": 3, "easy": 3, "smooth": 3.5, "intuitive": 3.5,
  "reliable": 3.5, "solid": 3.5, "superb": 4.5, "brilliant": 4.5,
  "exceptional": 5, "remarkable": 4, "stellar": 4.5, "delight": 4.5,
};

const NEGATIVE_WORDS: Record<string, number> = {
  "terrible": 1, "awful": 1, "horrible": 1, "worst": 1, "hate": 1,
  "bad": 2, "poor": 1.5, "disappointing": 2, "disappointed": 2, "frustrated": 1.5,
  "broken": 1, "buggy": 1.5, "confusing": 2, "difficult": 2,
  "unreliable": 1.5, "annoying": 2, "useless": 1, "waste": 1.5, "fail": 1,
  "failed": 1, "crash": 1, "error": 2, "problem": 2, "issue": 2,
  "ugly": 2, "clunky": 2, "laggy": 2, "complicated": 2,
  "mediocre": 2.5, "underwhelming": 2, "lacking": 2,
};

const NEGATORS = new Set([
  "not", "no", "never", "neither", "nobody", "nothing",
  "nowhere", "nor", "cannot", "can't", "don't", "doesn't", "didn't",
  "won't", "wouldn't", "shouldn't", "couldn't", "isn't", "aren't", "wasn't", "weren't",
]);

const INTENSIFIERS: Record<string, number> = {
  "very": 1.3, "extremely": 1.5, "incredibly": 1.5, "absolutely": 1.4,
  "really": 1.2, "totally": 1.3, "completely": 1.3, "utterly": 1.5,
  "quite": 1.1, "somewhat": 0.8, "barely": 0.5, "hardly": 0.5,
};

function tokenize(text: string): string[] {
  return text.toLowerCase()
    .replace(/[^a-z0-9\s'-]/g, " ")
    .split(/\s+/)
    .filter(t => t.length > 1);
}

function scoreSentimentRaw(text: string): number {
  const tokens = tokenize(text);
  let totalScore = 0;
  let scoredWords = 0;
  let negate = false;
  let intensifier = 1;

  for (const token of tokens) {
    if (NEGATORS.has(token)) {
      negate = true;
      continue;
    }
    if (INTENSIFIERS[token]) {
      intensifier = INTENSIFIERS[token];
      continue;
    }
    let score: number | undefined;
    if (POSITIVE_WORDS[token]) score = POSITIVE_WORDS[token];
    else if (NEGATIVE_WORDS[token]) score = NEGATIVE_WORDS[token];

    if (score !== undefined) {
      if (negate) {
        score = 6 - score;
        negate = false;
      }
      totalScore += score * intensifier;
      scoredWords++;
      intensifier = 1;
    }
  }
  return scoredWords === 0 ? 3 : Math.max(1, Math.min(5, totalScore / scoredWords));
}

function computeScore(text: string): number {
  let score = scoreSentimentRaw(text);
  const exclaims = (text.match(/!/g) || []).length;
  if (exclaims > 2) score += 0.3;
  else if (exclaims > 0) score += 0.15;

  const words = text.split(/\s+/);
  const capsRatio = words.filter(w => w.length > 1 && w === w.toUpperCase() && /[A-Z]/.test(w)).length / Math.max(words.length, 1);
  if (capsRatio > 0.3) score -= 0.3;
  else if (capsRatio > 0.1) score -= 0.15;

  const emojiCount = (text.match(/[\u{1F600}-\u{1F64F}\u{1F300}-\u{1F5FF}\u{1F680}-\u{1F6FF}\u{1F900}-\u{1F9FF}]/gu) || []).length;
  score += Math.min(emojiCount * 0.1, 0.3);

  return Math.max(1, Math.min(5, Math.round(score * 2) / 2));
}

function categorizeCsat(avg: number): string {
  if (avg >= 4.5) return "Excellent";
  if (avg >= 3.5) return "Good";
  if (avg >= 2.5) return "Neutral";
  if (avg >= 1.5) return "Poor";
  return "Critical";
}

function computeTrends(scores: number[], windowSize: number = 3): { direction: string; slope: number; rollingAvg: number[] } {
  if (scores.length < 2) return { direction: "stable", slope: 0, rollingAvg: scores };

  const rollingAvg: number[] = [];
  for (let i = 0; i < scores.length; i++) {
    const start = Math.max(0, i - windowSize + 1);
    const window = scores.slice(start, i + 1);
    rollingAvg.push(window.reduce((a, b) => a + b, 0) / window.length);
  }

  const n = rollingAvg.length;
  const xMean = (n - 1) / 2;
  const yMean = rollingAvg.reduce((a, b) => a + b, 0) / n;
  let num = 0, den = 0;
  for (let i = 0; i < n; i++) {
    num += (i - xMean) * (rollingAvg[i] - yMean);
    den += (i - xMean) * (i - xMean);
  }
  const slope = den === 0 ? 0 : num / den;

  let direction = "stable";
  if (slope > 0.15) direction = "improving";
  else if (slope < -0.15) direction = "declining";

  return { direction, slope: Math.round(slope * 1000) / 1000, rollingAvg };
}

function analyzeSegments(feedbacks: string[], scores: number[]): Record<string, { avg: number; count: number; topIssues: string[] }> {
  const categoryKeywords: Record<string, string[]> = {
    "product": ["product", "feature", "functionality", "tool", "software", "app", "interface"],
    "support": ["support", "help", "service", "team", "staff", "agent"],
    "pricing": ["price", "cost", "expensive", "cheap", "value", "worth", "money", "billing"],
    "performance": ["speed", "fast", "slow", "performance", "lag", "loading", "responsive"],
    "usability": ["easy", "simple", "intuitive", "confusing", "complicated", "user-friendly", "ux"],
    "reliability": ["reliable", "stable", "crash", "bug", "error", "broken", "downtime"],
  };

  const categories: Record<string, { texts: string[]; scores: number[] }> = {};

  for (let i = 0; i < feedbacks.length; i++) {
    const lower = feedbacks[i].toLowerCase();
    let assigned = false;
    for (const [cat, keywords] of Object.entries(categoryKeywords)) {
      if (keywords.some(kw => lower.includes(kw))) {
        if (!categories[cat]) categories[cat] = { texts: [], scores: [] };
        categories[cat].texts.push(feedbacks[i]);
        categories[cat].scores.push(scores[i]);
        assigned = true;
        break;
      }
    }
    if (!assigned) {
      if (!categories.general) categories.general = { texts: [], scores: [] };
      categories.general.texts.push(feedbacks[i]);
      categories.general.scores.push(scores[i]);
    }
  }

  const segments: Record<string, { avg: number; count: number; topIssues: string[] }> = {};
  for (const [cat, data] of Object.entries(categories)) {
    const avg = data.scores.reduce((a, b) => a + b, 0) / data.scores.length;
    const issues = data.texts.filter((_, i) => data.scores[i] <= 2).slice(0, 3);
    segments[cat] = { avg: Math.round(avg * 100) / 100, count: data.scores.length, topIssues: issues };
  }
  return segments;
}

function generateRecommendations(
  avgScore: number,
  segments: Record<string, { avg: number; count: number }>,
  trend: { direction: string; slope: number }
): string[] {
  const recs: string[] = [];
  if (avgScore < 3) recs.push("Overall satisfaction is low - prioritize immediate UX improvements");
  if (avgScore < 2) recs.push("Critical: CSAT below 2 - urgent intervention needed");

  const sorted = Object.entries(segments).sort(([, a], [, b]) => a.avg - b.avg);
  for (const [cat, data] of sorted.slice(0, 3)) {
    if (data.avg < 3) recs.push(`Address "${cat}" area (avg: ${data.avg}) - most problematic segment`);
  }

  if (trend.direction === "declining") {
    recs.push(`Satisfaction declining (slope: ${trend.slope}) - investigate recent changes`);
  } else if (trend.direction === "improving") {
    recs.push(`Positive trend (slope: ${trend.slope}) - continue current strategy`);
  }
  if (recs.length === 0) recs.push("Satisfaction is healthy - focus on maintaining quality");
  return recs;
}

export async function processItem(input: string, params: any = {}): Promise<any> {
  let feedbacks: string[] = [];
  let scale = 5;

  try {
    const parsed = JSON.parse(input);
    if (Array.isArray(parsed)) {
      feedbacks = parsed.map(String);
    } else {
      feedbacks = parsed.feedbacks
        ? (Array.isArray(parsed.feedbacks) ? parsed.feedbacks.map(String) : String(parsed.feedbacks).split("\n").map((s: string) => s.trim()).filter(Boolean))
        : [];
      scale = Number(parsed.scale) || 5;
    }
  } catch {
    feedbacks = input.split("\n").map((s: string) => s.trim()).filter(Boolean);
  }

  if (feedbacks.length === 0) {
    return {
      status: "completed", input, predictedCsat: 0,
      sentimentDistribution: { positive: 0, neutral: 0, negative: 0 },
      trends: { direction: "stable", slope: 0, rollingAvg: [] },
      segments: {}, recommendations: ["No feedback data to analyze"],
    };
  }

  const scores = feedbacks.map(f => computeScore(f));
  const avgScore = scores.reduce((a, b) => a + b, 0) / scores.length;
  const normalizedAvg = Math.round((avgScore / scale) * 100) / 100;

  const dist = { positive: 0, neutral: 0, negative: 0 };
  for (const s of scores) {
    if (s >= 3.5) dist.positive++;
    else if (s >= 2.5) dist.neutral++;
    else dist.negative++;
  }

  const sorted = [...scores].sort((a, b) => a - b);
  const median = sorted.length % 2 === 0
    ? (sorted[sorted.length / 2 - 1] + sorted[sorted.length / 2]) / 2
    : sorted[Math.floor(sorted.length / 2)];
  const variance = scores.reduce((sum, s) => sum + (s - avgScore) ** 2, 0) / scores.length;

  const trends = computeTrends(scores, params.windowSize || 3);
  const segments = analyzeSegments(feedbacks, scores);
  const recommendations = generateRecommendations(avgScore, segments, trends);

  const percentile = (p: number) => {
    const idx = Math.ceil((p / 100) * sorted.length) - 1;
    return sorted[Math.max(0, idx)];
  };

  return {
    status: "completed", input,
    predictedCsat: normalizedAvg,
    category: categorizeCsat(avgScore),
    sentimentDistribution: dist,
    stats: {
      avg: Math.round(avgScore * 100) / 100,
      median: Math.round(median * 100) / 100,
      stddev: Math.round(Math.sqrt(variance) * 100) / 100,
      min: sorted[0], max: sorted[sorted.length - 1],
      p25: percentile(25), p75: percentile(75),
    },
    trends, segments, recommendations,
    count: feedbacks.length,
    timestamp: new Date().toISOString(),
  };
}
