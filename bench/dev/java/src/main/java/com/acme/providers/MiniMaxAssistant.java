package com.acme.providers;

import dev.langchain4j.model.openai.OpenAiChatModel;
import dev.langchain4j.service.AiServices;

/** ADR-0050 fixture: a LangChain4j assistant on MiniMax through its OpenAI-compatible API. */
public class MiniMaxAssistant {

    interface Assistant {
        String chat(String message);
    }

    public static Assistant build() {
        OpenAiChatModel model = OpenAiChatModel.builder()
                .baseUrl("https://api.minimax.io/v1")
                .apiKey(System.getenv("MINIMAX_API_KEY"))
                .modelName("MiniMax-M4")
                .build();
        return AiServices.builder(Assistant.class)
                .chatModel(model)
                .tools(new TicketTools())
                .build();
    }
}
