package com.example.harbor;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.tool.annotation.Tool;

public class HarborController {
    static class HarborTools {
        @Tool(description = "translate_text")
        String translateText(String id) { return id; }
    }

    private final ChatClient client;

    HarborController(ChatClient.Builder b) { this.client = b.build(); }

    String ask(String q) {
        return client.prompt()
                .user(q)
                .tools(new HarborTools())
                .call()
                .content();
    }
}
