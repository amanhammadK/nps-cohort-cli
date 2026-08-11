# csat-predictor-workflow

Customer satisfaction prediction from feedback data with sentiment analysis

## Quick Start

```bash
npm install
cp .env.example .env
# Edit .env with your credentials
npm run dev
```

## Environment Variables

| Variable | Required |
|----------|----------|
| `OPENAI_API_KEY` | Required |

Copy `.env.example` to `.env` and fill in values.


## Tools

- **predict_csat** — Predict CSAT score from feedback text
- **aggregate_scores** — Aggregate satisfaction scores across channels

## Docker

```bash
docker build -t csat-predictor-workflow .
docker run -p 8080:8080 --env-file .env csat-predictor-workflow
```

## Health Check

```bash
curl http://localhost:8080/health
```

## API

Connect via MCP protocol:
- **SSE endpoint:** `http://localhost:8080/sse`
- **Message endpoint:** `http://localhost:8080/message`

## License

MIT
