package com.example.lumen;

import dev.langchain4j.agent.tool.Tool;
import dev.langchain4j.model.openai.OpenAiChatModel;

public class LumenService {

    interface Helper { String chat(String m); }

    static class Tools {
        @Tool("draft_reply")
        public String draftReply(String id) { return id; }
    }

    public static Helper create() {
        var model = OpenAiChatModel.builder().apiKey(System.getenv("LUMEN_OPENAI_KEY")).modelName("gpt-6.2-sol").build();
        Object toolbox = new Tools();
        return dev.langchain4j.service.AiServices.builder(Helper.class)
                .chatModel(model)
                .tools(toolbox)
                .build();
    }
}
