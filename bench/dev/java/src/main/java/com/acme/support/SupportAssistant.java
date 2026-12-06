package com.acme.support;

import dev.langchain4j.model.openai.OpenAiChatModel;
import dev.langchain4j.service.AiServices;

public class SupportAssistant {

    interface Assistant {
        String chat(String message);
    }

    public static Assistant build() {
        OpenAiChatModel model = OpenAiChatModel.builder()
                .apiKey(System.getenv("SUPPORT_OPENAI_KEY"))
                .modelName("gpt-6.2-sol")
                .build();
        return AiServices.builder(Assistant.class)
                .chatModel(model)
                .tools(new OrderTools())
                .build();
    }
}
