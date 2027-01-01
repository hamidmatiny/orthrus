package com.acme.providers;

import dev.langchain4j.model.openai.OpenAiChatModel;
import dev.langchain4j.service.AiServices;

/** ADR-0050 nearest negative: "minimax" here is the game-tree search its tool runs, not the vendor. */
public class GameAssistant {

    interface Assistant {
        String chat(String message);
    }

    public static Assistant build() {
        OpenAiChatModel model = OpenAiChatModel.builder()
                .apiKey(System.getenv("GAME_OPENAI_KEY"))
                .modelName("gpt-6.2-sol")
                .build();
        return AiServices.builder(Assistant.class)
                .chatModel(model)
                .tools(new MinimaxTools())
                .build();
    }
}
