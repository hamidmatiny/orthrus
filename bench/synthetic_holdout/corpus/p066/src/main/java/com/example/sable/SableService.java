package com.example.sable;

import dev.langchain4j.agent.tool.Tool;
import dev.langchain4j.model.openai.OpenAiChatModel;

public class SableService {

    interface Helper { String chat(String m); }

    static class Tools {
        @Tool("scan_inventory")
        public String scanInventory(String id) { return id; }
    }

    public static Helper create() {
        var model = OpenAiChatModel.builder().apiKey(System.getenv("SABLE_OPENAI_KEY")).modelName("gpt-6.2-sol").build();
        Object toolbox = new Tools();
        return dev.langchain4j.service.AiServices.builder(Helper.class)
                .chatModel(model)
                .tools(toolbox)
                .build();
    }
}
