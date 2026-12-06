package com.example.quarry;

import com.google.adk.agents.LlmAgent;
import com.google.adk.tools.FunctionTool;

public final class QuarryAgent {
    public static String fetchShipment(String id) { return id; }

    public static LlmAgent build() {
        return LlmAgent.builder()
                .name("quarry")
                .model("gemini-3.5-flash")
                .instruction("Handle quarry.")
                .tools(FunctionTool.create(QuarryAgent.class, "fetchShipment"))
                .build();
    }
}
