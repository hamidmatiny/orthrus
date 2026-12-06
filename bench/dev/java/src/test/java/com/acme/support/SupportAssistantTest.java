package com.acme.support;

import dev.langchain4j.model.chat.mock.ChatModelMock;
import dev.langchain4j.service.AiServices;
import org.junit.jupiter.api.Test;

class SupportAssistantTest {

    interface Assistant {
        String chat(String message);
    }

    @Test
    void answersWithTools() {
        Assistant assistant = AiServices.builder(Assistant.class)
                .chatModel(ChatModelMock.thatAlwaysResponds("ok"))
                .tools(new OrderTools())
                .build();
        assistant.chat("status of 1");
    }
}
