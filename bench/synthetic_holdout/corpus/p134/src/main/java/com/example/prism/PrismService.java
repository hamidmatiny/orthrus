package com.example.prism;

import dev.langchain4j.service.AiServices;
import dev.langchain4j.agent.tool.Tool;
import dev.langchain4j.model.openai.OpenAiChatModel;

public class PrismService {

    interface Helper { String chat(String m); }

    static class Tools {
        @Tool("geocode_address")
        public String geocodeAddress(String id) { return id; }
    }

    public static Helper create() {
        var model = OpenAiChatModel.builder().apiKey(System.getenv("PRISM_OPENAI_KEY")).modelName("gpt-6.2-sol").build();
        Object toolbox = new Tools();
        return AiServices.builder(Helper.class)
                .chatModel(model)
                .tools(toolbox)
                .build();
    }
}
