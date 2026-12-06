package com.example.mosaic;

import org.springframework.ai.chat.client.ChatClient;
import org.springframework.ai.tool.annotation.Tool;

public class MosaicController {
    static class MosaicTools {
        @Tool(description = "geocode_address")
        String geocodeAddress(String id) { return id; }
    }

    private final ChatClient client;

    MosaicController(ChatClient.Builder b) { this.client = b.build(); }

    String ask(String q) {
        return client.prompt()
                .user(q)
                .tools(new MosaicTools())
                .call()
                .content();
    }
}
