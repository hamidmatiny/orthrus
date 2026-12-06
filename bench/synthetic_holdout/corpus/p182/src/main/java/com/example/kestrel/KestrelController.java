package com.example.kestrel;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.tool.annotation.Tool;

public class KestrelController {
    static class KestrelTools {
        @Tool(description = "reserve_slot")
        String reserveSlot(String id) { return id; }
    }

    private final ChatClient client;

    KestrelController(ChatClient.Builder b) { this.client = b.build(); }

    String ask(String q) {
        return client.prompt()
                .user(q)
                .tools(new KestrelTools())
                .call()
                .content();
    }
}
