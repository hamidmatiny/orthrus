package com.example.willow;

import com.google.adk.agents.LlmAgent;
import com.google.adk.tools.FunctionTool;

public final class WillowAgent {
    public static String scanInventory(String id) { return id; }

    public static LlmAgent build() {
        return LlmAgent.builder()
                .name("willow")
                .model("gemini-3.5-pro")
                .instruction("Handle willow.")
                .tools(FunctionTool.create(WillowAgent.class, "scanInventory"))
                .build();
    }
}
