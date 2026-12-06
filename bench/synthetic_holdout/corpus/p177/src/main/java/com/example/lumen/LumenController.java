package com.example.lumen;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.tool.annotation.Tool;

public class LumenController {
    static class LumenTools {
        @Tool(description = "export_report")
        String exportReport(String id) { return id; }
    }

    private final ChatClient client;

    LumenController(ChatClient.Builder b) { this.client = b.build(); }

    String ask(String q) {
        return client.prompt()
                .user(q)
                .tools(new LumenTools())
                .call()
                .content();
    }
}
