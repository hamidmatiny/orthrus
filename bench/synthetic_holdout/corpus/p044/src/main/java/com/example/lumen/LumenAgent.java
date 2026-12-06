package com.example.lumen;

import com.google.adk.agents.LlmAgent;
import com.google.adk.tools.FunctionTool;

public final class LumenAgent {
    public static String tagDocument(String id) { return id; }

    public static LlmAgent build() {
        return LlmAgent.builder()
                .name("lumen")
                .model("gemini-3.5-pro")
                .instruction("Handle lumen.")
                .tools(FunctionTool.create(LumenAgent.class, "tagDocument"))
                .build();
    }
}
