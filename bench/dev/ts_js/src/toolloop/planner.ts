// A trip planner that follows a text protocol: the model answers with one JSON step per turn
// (ADR-0044 F17 positive).
import { holdSeat, searchFlights } from "./travel";

type Message = { role: "system" | "user" | "assistant"; content: string };
type Llm = { complete(messages: Message[]): Promise<string> };

const PROTOCOL =
  'Answer with JSON only: {"action": "search_flights" | "hold_seat" | "done", "input": {...}}.';

export async function plan(llm: Llm, goal: string): Promise<string> {
  const messages: Message[] = [
    { role: "system", content: PROTOCOL },
    { role: "user", content: goal },
  ];
  for (let turn = 0; turn < 6; turn++) {
    const text = await llm.complete(messages);
    const step = JSON.parse(text);
    let observation: unknown;
    switch (step.action) {
      case "search_flights":
        observation = await searchFlights(step.input);
        break;
      case "hold_seat":
        observation = await holdSeat(step.input);
        break;
      default:
        return String(step.input?.summary ?? text);
    }
    messages.push({ role: "assistant", content: text });
    messages.push({ role: "user", content: `Observation: ${JSON.stringify(observation)}` });
  }
  return "";
}
