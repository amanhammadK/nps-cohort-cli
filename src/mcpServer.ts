import { Server } from "@modelcontextprotocol/sdk/server/index.js";
import { run } from "./workflow.js";

export const server = new Server(
  { name: "csat-predictor-workflow", version: "1.0.0" },
  { capabilities: { tools: {} } }
);

server.setRequestHandler("list_tools", async () => ({
  tools: [
    {
      name: "predict_csat",
      description: "Predict customer satisfaction (CSAT) from feedback texts",
      inputSchema: { type: "object", properties: {          feedbacks: { type: "string", description: "JSON array of feedback strings" },
          scale: { type: "number", description: "CSAT scale max (default 5)" },
      }, required: ["feedbacks"] },
    },
  ],
}));

server.setRequestHandler("call_tool", async (request) => {
  const { name, arguments: args } = request.params;
  if (name === "predict_csat") {
    const result = await run(args);
    return { content: [{ type: "text", text: JSON.stringify(result, null, 2) }] };
  }
  throw new Error("Unknown tool");
});
