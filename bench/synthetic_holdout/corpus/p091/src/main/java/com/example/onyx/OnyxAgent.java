package com.example.onyx;

import com.google.adk.agents.LlmAgent;
import com.google.adk.tools.FunctionTool;

public final class OnyxAgent {
    public static String scheduleVisit(String id) { return id; }

    public static LlmAgent build() {
        return LlmAgent.builder()
                .name("onyx")
                .model("gemini-3.5-flash")
                .instruction("Handle onyx.")
                .tools(FunctionTool.create(OnyxAgent.class, "scheduleVisit"))
                .build();
    }
}
