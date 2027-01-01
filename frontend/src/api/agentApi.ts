import { apiRequest } from "./client";

export interface ChatTurn {
  role: "user" | "assistant";
  content: string;
}

export interface ChatReply {
  reply: string;
  conversation_id: string;
  tools_used: string[];
}

/** Sends one customer message to the booking assistant of the business `slug`. */
export function sendChat(
  slug: string,
  body: { message: string; conversation_id?: string | null; history?: ChatTurn[] },
  signal?: AbortSignal,
): Promise<ChatReply> {
  return apiRequest<ChatReply>("/v1/agent/chat", {
    method: "POST",
    query: { tenant_slug: slug },
    body,
    signal,
  });
}
